import io
import json
import os
import tempfile
import uuid

import pandas as pd
from flask import (
    Blueprint, current_app, jsonify, redirect,
    render_template, request, url_for,
)

bp = Blueprint("setup", __name__)

# In-memory session store: token → {"rows": [...], "columns": [...]}
_sessions: dict = {}

APP_FIELDS = ["id", "name", "email", "role", "employment_type",
              "max_hours_week", "min_hours_week", "hire_date", "seniority_level"]

FIELD_DEFAULTS = {
    "email": "",
    "role": "",
    "employment_type": "full-time",
    "max_hours_week": "40",
    "min_hours_week": "0",
    "hire_date": "",
    "seniority_level": "1",
}


@bp.route("/setup")
def wizard():
    return render_template("setup.html")


@bp.route("/setup/validate", methods=["POST"])
def validate():
    """Step 1 of import: parse uploaded file, return columns + preview rows."""
    if "file" not in request.files or not request.files["file"].filename:
        return jsonify({"error": "No file provided"}), 400

    f = request.files["file"]
    name = f.filename.lower()
    try:
        if name.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(f.read()))
        elif name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(f.read()))
        else:
            return jsonify({"error": "Only .xlsx and .csv are supported"}), 400
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400

    df = df.fillna("").astype(str)
    columns = list(df.columns)
    token = str(uuid.uuid4())
    _sessions[token] = {"rows": df.to_dict(orient="records"), "columns": columns}

    svc = current_app.config["SVC"]
    saved_mapping = {}
    raw = svc.get_config("roster_column_mapping", "")
    if raw:
        try:
            saved_mapping = json.loads(raw)
        except json.JSONDecodeError:
            pass

    return jsonify({
        "token": token,
        "columns": columns,
        "row_count": len(df),
        "preview": df.head(3).to_dict(orient="records"),
        "saved_mapping": saved_mapping,
    })


@bp.route("/setup/preview", methods=["POST"])
def preview():
    """Step 2: given token + column mapping, validate all rows and return summary."""
    body = request.get_json(force=True) or {}
    token = body.get("token", "")
    mapping = body.get("mapping", {})     # {app_field: source_column}
    id_mode = body.get("id_mode", "column")   # "column" | "generate"
    fallback_prefix = body.get("fallback_prefix", "")

    session = _sessions.get(token)
    if not session:
        return jsonify({"error": "Upload session expired — please re-upload"}), 400

    rows = session["rows"]
    svc = current_app.config["SVC"]
    existing_ids = {r["id"] for r in svc.read_sheet("employees")}

    errors, warnings = [], []
    to_insert, to_update, skipped = [], [], []

    for i, src in enumerate(rows, start=2):
        row_errors = []

        # Resolve ID
        if id_mode == "generate":
            emp_id = f"{fallback_prefix}{i - 1}"
        else:
            id_col = mapping.get("id", "")
            emp_id = str(src.get(id_col, "")).strip() if id_col else ""

        if not emp_id:
            errors.append({"row": i, "field": "id", "message": "Blank ID — row will be skipped"})
            skipped.append(i)
            continue

        # Name
        name_col = mapping.get("name", "")
        name = str(src.get(name_col, "")).strip() if name_col else ""
        if not name:
            errors.append({"row": i, "field": "name", "message": "Blank name — row will be skipped"})
            skipped.append(i)
            continue

        # max_hours_week
        mh_col = mapping.get("max_hours_week", "")
        mh = str(src.get(mh_col, "")).strip() if mh_col else ""
        if mh:
            try:
                val = float(mh)
                if val <= 0:
                    raise ValueError
            except ValueError:
                warnings.append({"row": i, "field": "max_hours_week",
                                  "message": f"Invalid value '{mh}' — defaulting to 40"})

        # employment_type
        et_col = mapping.get("employment_type", "")
        et = str(src.get(et_col, "")).strip().lower() if et_col else ""
        if et and et not in ("full-time", "part-time", "contractor"):
            warnings.append({"row": i, "field": "employment_type",
                              "message": f"Value '{et}' not recognised — defaulting to full-time"})

        if emp_id in existing_ids:
            to_update.append({"row": i, "id": emp_id, "name": name})
        else:
            to_insert.append({"row": i, "id": emp_id, "name": name})

    return jsonify({
        "total_rows": len(rows),
        "to_insert": len(to_insert),
        "to_update": len(to_update),
        "skipped": len(skipped),
        "errors": errors,
        "warnings": warnings,
    })


@bp.route("/setup/confirm", methods=["POST"])
def confirm():
    """Step 3: write employees + save mapping + set setup_complete=TRUE."""
    body = request.get_json(force=True) or {}
    token = body.get("token", "")
    mapping = body.get("mapping", {})
    id_mode = body.get("id_mode", "column")
    fallback_prefix = body.get("fallback_prefix", "")
    deactivate_missing = body.get("deactivate_missing", False)
    team_name = body.get("team_name", "").strip()
    roster_id_description = body.get("roster_id_description", "").strip()
    skip_roster = body.get("skip_roster", False)

    svc = current_app.config["SVC"]

    if team_name:
        svc.set_config("team_name", team_name)

    if skip_roster:
        svc.set_config("setup_complete", "TRUE")
        return jsonify({"success": True, "imported": 0})

    session = _sessions.get(token)
    if not session:
        return jsonify({"error": "Upload session expired — please re-upload"}), 400

    rows = session["rows"]
    existing = {r["id"]: r for r in svc.read_sheet("employees")}

    imported_ids = set()
    log_id = svc.begin_transaction(
        action="roster_import",
        entity_type="employees",
        entity_id="bulk",
        old_value={},
        new_value={"count": len(rows)},
        user="Setup Wizard",
    )

    imported = 0
    for i, src in enumerate(rows, start=2):
        if id_mode == "generate":
            emp_id = f"{fallback_prefix}{i - 1}"
        else:
            id_col = mapping.get("id", "")
            emp_id = str(src.get(id_col, "")).strip() if id_col else ""

        if not emp_id:
            continue

        name_col = mapping.get("name", "")
        name = str(src.get(name_col, "")).strip() if name_col else ""
        if not name:
            continue

        def _get(field):
            col = mapping.get(field, "")
            return str(src.get(col, "")).strip() if col else ""

        et = _get("employment_type").lower() or "full-time"
        if et not in ("full-time", "part-time", "contractor"):
            et = "full-time"
        mh = _get("max_hours_week")
        try:
            mh = str(float(mh)) if mh and float(mh) > 0 else "40"
        except ValueError:
            mh = "40"

        record = {
            "name": name,
            "email": _get("email"),
            "role": _get("role"),
            "employment_type": et,
            "max_hours_week": mh,
            "min_hours_week": _get("min_hours_week") or "0",
            "hire_date": _get("hire_date"),
            "seniority_level": _get("seniority_level") or "1",
            "active": "TRUE",
            "ical_stale": "FALSE",
            "source_row_ref": str(i),
        }

        if emp_id in existing:
            svc.update_row("employees", "id", emp_id, record)
        else:
            record["id"] = emp_id
            svc.append_row("employees", record)

        imported_ids.add(emp_id)
        imported += 1

    if deactivate_missing:
        for eid in existing:
            if eid not in imported_ids:
                svc.update_row("employees", "id", eid, {"active": "FALSE"})

    svc.complete_transaction(log_id)

    # Save mapping + identity config
    svc.set_config("roster_column_mapping", json.dumps(mapping))
    if id_mode == "column":
        svc.set_config("employee_id_source_column", mapping.get("id", ""))
        svc.set_config("employee_id_fallback_prefix", "")
    else:
        svc.set_config("employee_id_source_column", "")
        svc.set_config("employee_id_fallback_prefix", fallback_prefix)
    if roster_id_description:
        svc.set_config("roster_id_description", roster_id_description)
    svc.set_config("setup_complete", "TRUE")

    _sessions.pop(token, None)
    return jsonify({"success": True, "imported": imported})
