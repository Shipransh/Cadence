import json
import os
from datetime import date, datetime, time

from openpyxl import Workbook, load_workbook

SHEET_SCHEMAS = {
    "employees": [
        "id", "name", "email", "role", "employment_type",
        "max_hours_week", "min_hours_week", "hire_date",
        "seniority_level", "active", "ical_stale", "source_row_ref",
    ],
    "skills": ["skill_id", "skill_name", "category", "description", "expires"],
    "employee_skills": ["employee_id", "skill_id", "acquired_date", "expiry_date"],
    "shift_templates": [
        "shift_id", "name", "start_time", "end_time", "break_minutes",
        "min_headcount", "max_headcount", "required_skills", "preferred_skills",
        "shift_type", "overlap_minutes", "days_of_week", "active",
    ],
    "availability": [
        "row_id", "employee_id", "day_of_week", "start_time", "end_time",
        "type", "effective_from", "effective_to",
    ],
    "pto_requests": [
        "request_id", "employee_id", "start_date", "end_date", "status",
        "notes", "submitted_at", "reviewed_by", "reviewed_at",
    ],
    "schedules": [
        "schedule_id", "week_start", "employee_id", "shift_id", "date",
        "status", "override_start", "override_end", "shift_type_tags",
        "created_at", "modified_at",
    ],
    "trade_requests": [
        "trade_id", "requester_schedule_id", "target_schedule_id", "status",
        "submitted_at", "peer_responded_at", "resolved_at", "notes", "manager_notes",
    ],
    "shift_backups": [
        "backup_id", "schedule_id", "employee_id", "status",
        "volunteered_at", "assigned_at", "assigned_by", "notes",
    ],
    "oncall_pool": ["employee_id", "queue_position", "weeks_served", "last_served_week"],
    "oncall_schedule": ["week_start", "primary_id", "secondary_id", "notes"],
    "oncall_availability": ["row_id", "employee_id", "week_start", "available"],
    "holidays": ["holiday_id", "date", "name", "type", "coverage_multiplier", "notes"],
    "equity_ledger": [
        "entry_id", "employee_id", "week_start", "shift_type",
        "count", "weight", "weighted_count",
    ],
    "config": ["key", "value", "category", "description"],
    "audit_log": [
        "log_id", "timestamp", "action", "entity_type", "entity_id",
        "old_value", "new_value", "user", "action_status",
    ],
}

# Which column is the primary-key for each sheet
_ID_COL = {
    "employees":        "id",
    "shift_backups":    "backup_id",
    "skills":           "skill_id",
    "shift_templates":  "shift_id",
    "availability":     "row_id",
    "pto_requests":     "request_id",
    "schedules":        "schedule_id",
    "trade_requests":   "trade_id",
    "oncall_availability": "row_id",
    "holidays":         "holiday_id",
    "equity_ledger":    "entry_id",
    "audit_log":        "log_id",
}

_ID_PREFIX = {
    "shift_backups":    "BKP",
    "skills":           "SKL",
    "shift_templates":  "SHT",
    "availability":     "AVL",
    "pto_requests":     "PTO",
    "schedules":        "SCH",
    "trade_requests":   "TRD",
    "oncall_availability": "OCA",
    "holidays":         "HOL",
    "equity_ledger":    "EQL",
    "audit_log":        "LOG",
}

CONFIG_DEFAULTS = [
    # Identity — written once by setup wizard
    ("setup_complete",               "FALSE",    "scheduling", "Set TRUE after setup wizard completes. App gates on this."),
    ("employee_id_source_column",    "",         "scheduling", "Column header in source roster used as employee ID."),
    ("employee_id_fallback_prefix",  "",         "scheduling", "Prefix for auto-generated IDs. E.g. 'EMP-' → EMP-1, EMP-2."),
    ("roster_id_description",        "",         "scheduling", "Free-text note about the ID format. Display only."),
    ("roster_column_mapping",        "",         "scheduling", "JSON mapping of source columns to app fields."),
    # Scheduling
    ("team_name",                    "My Team",  "scheduling", "Display name on PPTX and portal"),
    ("coverage_hours_start",         "08:00",    "scheduling", "Earliest any shift can start"),
    ("coverage_hours_end",           "20:00",    "scheduling", "Latest any shift can end"),
    ("min_overlap_minutes",          "15",       "scheduling", "Minimum overlap between adjacent shifts"),
    ("max_overlap_minutes",          "30",       "scheduling", "Maximum overlap between adjacent shifts"),
    ("rotation_block_weeks",         "13",       "scheduling", "Weeks per rotation block"),
    ("rotation_direction",           "forward",  "scheduling", "Always forward"),
    ("default_seed",                 "",         "scheduling", "Blank = random each run"),
    ("schedule_publish_advance_days","7",        "scheduling", "Days in advance schedule must be posted"),
    ("manager_contact",              "",         "scheduling", "Shown in iCal event descriptions"),
    # Compliance
    ("min_rest_hours",               "8",        "compliance", "Minimum hours between consecutive shifts"),
    ("max_consecutive_days",         "6",        "compliance", "Max days in a row without a day off"),
    ("ot_threshold_weekly",          "40",       "compliance", "Weekly hours before overtime triggers"),
    # Equity
    ("equity_weight_weekend",        "1.0",      "equity",     "Weight for Saturday/Sunday shifts"),
    ("equity_weight_holiday",        "2.0",      "equity",     "Weight for public holiday shifts"),
    ("equity_weight_early_morning",  "0.5",      "equity",     "Weight for shifts starting before 07:00"),
    ("equity_weight_night",          "0.5",      "equity",     "Weight for shifts ending after 22:00"),
    ("equity_weight_overnight",      "1.5",      "equity",     "Weight for overnight shifts"),
    ("equity_rolling_weeks",         "13",       "equity",     "Look-back window for equity scoring"),
    ("early_morning_cutoff",         "07:00",    "equity",     "Start time threshold for early-morning classification"),
    ("late_night_cutoff",            "22:00",    "equity",     "End time threshold for night classification"),
    # Fatigue
    ("clopening_warning_hours",      "10",       "fatigue",    "Gap threshold that triggers a clopening warning"),
    ("max_consecutive_nights",       "4",        "fatigue",    "Consecutive night shifts before warning"),
    ("allow_back_to_back_shifts",    "FALSE",    "fatigue",    "Allow consecutive shifts with no rest gap (e.g. night shift immediately followed by a morning shift). When FALSE, back-to-back is a hard error. When TRUE, it is allowed but still logged as a warning."),
    # On-call
    ("oncall_secondary_queue_back",  "0.5",      "scheduling", "Fraction of queue length secondary moves back after serving"),
    # Auth — hashed passwords (werkzeug pbkdf2). Change via /admin only.
    ("password_manager",  "", "auth", "Hashed password for Manager persona. Set on first login."),
    ("password_planner",  "", "auth", "Hashed password for Business Planner persona."),
    ("password_admin",    "", "auth", "Hashed password for Admin persona."),
]

# Identity keys that are read-only in the config UI (or hidden entirely)
_IDENTITY_KEYS = {
    "setup_complete", "employee_id_source_column",
    "employee_id_fallback_prefix", "roster_id_description", "roster_column_mapping",
    "password_manager", "password_planner", "password_admin",
}


def _to_str(v) -> str:
    """Normalise an openpyxl cell value to a plain string."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, time):
        return v.strftime("%H:%M")
    return str(v)


class ExcelService:
    def __init__(self, filepath: str):
        self.filepath = filepath
        self._wb = None

    # ------------------------------------------------------------------
    # Workbook lifecycle
    # ------------------------------------------------------------------

    def _load(self):
        if os.path.exists(self.filepath):
            self._wb = load_workbook(self.filepath)
        else:
            self._wb = Workbook()
            default = self._wb.active
            if default is not None:
                self._wb.remove(default)
        return self._wb

    def _save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.filepath)), exist_ok=True)
        self._wb.save(self.filepath)
        self._wb = None

    def initialize_workbook(self):
        wb = self._load()
        for sheet_name, columns in SHEET_SCHEMAS.items():
            if sheet_name not in wb.sheetnames:
                ws = wb.create_sheet(sheet_name)
                ws.append(columns)
        self._save()
        for key, value, category, description in CONFIG_DEFAULTS:
            if not self._config_exists(key):
                self.append_row("config", {
                    "key": key, "value": value,
                    "category": category, "description": description,
                })

    # ------------------------------------------------------------------
    # Generic CRUD
    # ------------------------------------------------------------------

    def read_sheet(self, sheet_name: str) -> list[dict]:
        wb = self._load()
        if sheet_name not in wb.sheetnames:
            return []
        ws = wb[sheet_name]
        rows = list(ws.iter_rows())
        if not rows:
            return []
        headers = [c.value for c in rows[0]]
        result = []
        for row in rows[1:]:
            d = {headers[i]: _to_str(row[i].value) for i in range(len(headers)) if headers[i]}
            result.append(d)
        return result

    def append_row(self, sheet_name: str, row: dict) -> str:
        # Compute ID first (calls _load internally); must happen before the
        # main _load below so that _next_id's read cycle doesn't clobber the
        # workbook reference we're about to append into.
        id_col = _ID_COL.get(sheet_name)
        if id_col and not row.get(id_col):
            row = {**row, id_col: self._next_id(sheet_name)}

        wb = self._load()
        if sheet_name not in wb.sheetnames:
            return ""
        ws = wb[sheet_name]
        headers = [c.value for c in ws[1]]
        ws.append([row.get(h, "") for h in headers])
        self._save()
        return str(row.get(id_col, "")) if id_col else ""

    def update_row(self, sheet_name: str, id_col: str, id_val: str, updates: dict) -> None:
        wb = self._load()
        if sheet_name not in wb.sheetnames:
            return
        ws = wb[sheet_name]
        headers = [c.value for c in ws[1]]
        if id_col not in headers:
            return
        id_idx = headers.index(id_col)
        for row in ws.iter_rows(min_row=2):
            if _to_str(row[id_idx].value) == str(id_val):
                for col, val in updates.items():
                    if col in headers:
                        row[headers.index(col)].value = val
                break
        self._save()

    def delete_row(self, sheet_name: str, id_col: str, id_val: str) -> None:
        wb = self._load()
        if sheet_name not in wb.sheetnames:
            return
        ws = wb[sheet_name]
        headers = [c.value for c in ws[1]]
        if id_col not in headers:
            return
        id_idx = headers.index(id_col)
        for i, row in enumerate(ws.iter_rows(min_row=2), start=2):
            if _to_str(row[id_idx].value) == str(id_val):
                ws.delete_rows(i)
                break
        self._save()

    def find_rows(self, sheet_name: str, filters: dict) -> list[dict]:
        return [
            r for r in self.read_sheet(sheet_name)
            if all(str(r.get(k, "")) == str(v) for k, v in filters.items())
        ]

    def delete_where(self, sheet_name: str, filters: dict) -> int:
        """Delete all rows matching every filter key=value. Returns count deleted."""
        wb = self._load()
        if sheet_name not in wb.sheetnames:
            return 0
        ws = wb[sheet_name]
        headers = [c.value for c in ws[1]]
        indices_to_delete = []
        for i, row in enumerate(ws.iter_rows(min_row=2), start=2):
            row_dict = {headers[j]: _to_str(row[j].value) for j in range(len(headers)) if headers[j]}
            if all(str(row_dict.get(k, "")) == str(v) for k, v in filters.items()):
                indices_to_delete.append(i)
        for idx in reversed(indices_to_delete):
            ws.delete_rows(idx)
        if indices_to_delete:
            self._save()
        return len(indices_to_delete)

    # ------------------------------------------------------------------
    # Config helpers
    # ------------------------------------------------------------------

    def _config_exists(self, key: str) -> bool:
        wb = self._load()
        if "config" not in wb.sheetnames:
            return False
        ws = wb["config"]
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row and str(row[0]) == key:
                return True
        return False

    def get_config(self, key: str, default=None):
        rows = self.find_rows("config", {"key": key})
        return rows[0]["value"] if rows else default

    def set_config(self, key: str, value: str) -> None:
        if self._config_exists(key):
            self.update_row("config", "key", key, {"value": str(value)})
        else:
            self.append_row("config", {"key": key, "value": str(value),
                                       "category": "scheduling", "description": ""})

    def is_identity_key(self, key: str) -> bool:
        return key in _IDENTITY_KEYS

    # ------------------------------------------------------------------
    # Crash-safe transaction support
    # ------------------------------------------------------------------

    def begin_transaction(self, action: str, entity_type: str, entity_id: str,
                          old_value: dict, new_value: dict, user: str) -> str:
        """Write audit_log row with action_status='applying'. Must precede all data mutations."""
        log_id = self.append_row("audit_log", {
            "timestamp":     datetime.utcnow().isoformat(timespec="seconds"),
            "action":        action,
            "entity_type":   entity_type,
            "entity_id":     entity_id,
            "old_value":     json.dumps(old_value),
            "new_value":     json.dumps(new_value),
            "user":          user,
            "action_status": "applying",
        })
        return log_id

    def complete_transaction(self, log_id: str) -> None:
        """Stamp audit_log row as 'complete' after all mutations succeed."""
        self.update_row("audit_log", "log_id", log_id, {"action_status": "complete"})

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _next_id(self, sheet_name: str) -> str:
        prefix = _ID_PREFIX.get(sheet_name, "ROW")
        id_col = _ID_COL.get(sheet_name)
        if not id_col:
            import uuid
            return str(uuid.uuid4())
        max_n = 0
        for row in self.read_sheet(sheet_name):
            val = str(row.get(id_col, ""))
            if val.startswith(prefix + "-"):
                try:
                    n = int(val[len(prefix) + 1:])
                    max_n = max(max_n, n)
                except ValueError:
                    pass
        return f"{prefix}-{max_n + 1:03d}"
