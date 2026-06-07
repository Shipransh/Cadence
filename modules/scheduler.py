import random
from datetime import date, timedelta
from math import ceil

from modules.fatigue_scorer import is_safe_to_assign
from modules.equity_tracker import equity_score

SHIFT_COLORS = {
    "normal":        "#185FA5",
    "early-morning": "#BA7517",
    "night":         "#534AB7",
    "overnight":     "#A32D2D",
    "on-call":       "#0F6E56",
    "pto":           "#888780",
}


def classify_shift_type(start: str, end: str) -> str:
    def h(t):
        try:
            a, b = t.split(":")
            return int(a) + int(b) / 60
        except Exception:
            return 8.0
    s, e = h(start), h(end)
    if e < s:
        return "overnight"
    if s < 7.0:
        return "early-morning"
    if e > 22.0:
        return "night"
    return "normal"


def _duration(tmpl: dict) -> float:
    def h(t):
        try:
            a, b = t.split(":")
            return int(a) + int(b) / 60
        except Exception:
            return 0.0
    s, e = h(tmpl.get("start_time", "08:00")), h(tmpl.get("end_time", "16:00"))
    return (e - s) if e >= s else (24 + e - s)


def generate_week(week_start: date, svc, seed=None, config_overrides=None):
    """
    Returns {schedule: list[dict], health: dict, unassigned_slots: list}.
    Does NOT write to Excel.
    """
    if seed is not None:
        random.seed(seed)
    else:
        ds = svc.get_config("default_seed", "")
        if ds:
            try:
                random.seed(int(ds))
            except Exception:
                pass

    week_end = week_start + timedelta(days=7)
    ot_limit = float(svc.get_config("ot_threshold_weekly", "40"))

    active_emps = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    templates = [t for t in svc.read_sheet("shift_templates") if t.get("active") == "TRUE"]
    holidays_map = {h["date"]: h for h in svc.read_sheet("holidays") if h.get("type") == "public"}

    # PTO blocks: {emp_id: set of date strings}
    pto_blocks: dict = {}
    for pto in svc.read_sheet("pto_requests"):
        if pto.get("status") != "approved":
            continue
        try:
            ps = date.fromisoformat(pto["start_date"])
            pe = date.fromisoformat(pto["end_date"])
            eid = pto["employee_id"]
            d = max(ps, week_start)
            while d <= min(pe, week_end - timedelta(days=1)):
                pto_blocks.setdefault(eid, set()).add(d.isoformat())
                d += timedelta(days=1)
        except Exception:
            pass

    # Skills map: {emp_id: {skill_id: expiry_str}}
    skills_map: dict = {}
    for es in svc.read_sheet("employee_skills"):
        skills_map.setdefault(es["employee_id"], {})[es["skill_id"]] = es.get("expiry_date", "")

    # Availability: {(emp_id, dow): [windows]}
    avail_map: dict = {}
    for av in svc.read_sheet("availability"):
        try:
            key = (av["employee_id"], int(av["day_of_week"]))
            avail_map.setdefault(key, []).append(av)
        except Exception:
            pass

    def h(t):
        try:
            a, b = t.split(":")
            return int(a) + int(b) / 60
        except Exception:
            return 0.0

    def _has_skills(eid, required_str, day):
        if not required_str:
            return True
        required = [x.strip() for x in required_str.split(",") if x.strip()]
        emp_sk = skills_map.get(eid, {})
        for sid in required:
            if sid not in emp_sk:
                return False
            exp = emp_sk[sid]
            if exp:
                try:
                    if date.fromisoformat(exp) < day:
                        return False
                except Exception:
                    pass
        return True

    def _avail_covers(eid, dow, shift_start, shift_end):
        windows = avail_map.get((eid, dow), [])
        if not windows:
            return True  # no constraint defined → always available
        for av in windows:
            av_s = h(av.get("start_time", "00:00"))
            av_e = h(av.get("end_time", "23:59"))
            if av_s <= shift_start and av_e >= shift_end:
                return True
        return False

    # Build slot list
    days = [week_start + timedelta(days=i) for i in range(7)]
    slots = []
    for tmpl in templates:
        dow_str = tmpl.get("days_of_week", "") or "0,1,2,3,4,5,6"
        try:
            allowed = {int(x.strip()) for x in dow_str.split(",") if x.strip()}
        except Exception:
            allowed = set(range(7))
        for day in days:
            if day.weekday() not in allowed:
                continue
            req_count = len([s for s in (tmpl.get("required_skills", "") or "").split(",") if s.strip()])
            min_hc = int(tmpl.get("min_headcount", 1) or 1)
            hol = holidays_map.get(day.isoformat())
            if hol:
                min_hc = ceil(min_hc * float(hol.get("coverage_multiplier", "1.0") or "1.0"))
            slots.append({
                "tmpl": tmpl,
                "day": day,
                "day_str": day.isoformat(),
                "min_hc": max(min_hc, 0),
                "req_count": req_count,
                "is_holiday": day.isoformat() in holidays_map,
            })

    slots.sort(key=lambda s: (s["req_count"], s["min_hc"]), reverse=True)

    assigned_hours = {e["id"]: 0.0 for e in active_emps}
    schedule_rows = []
    unassigned = []

    for slot in slots:
        tmpl = slot["tmpl"]
        day = slot["day"]
        day_str = slot["day_str"]
        min_hc = slot["min_hc"]

        st, et = tmpl.get("start_time", "08:00"), tmpl.get("end_time", "16:00")
        shift_start_h = h(st)
        shift_end_h = h(et)
        dur = _duration(tmpl)
        stype = tmpl.get("shift_type") or classify_shift_type(st, et)
        req_str = tmpl.get("required_skills", "") or ""

        eligible = []
        for emp in active_emps:
            eid = emp["id"]
            max_h = float(emp.get("max_hours_week", "40") or "40")

            if eid in pto_blocks and day_str in pto_blocks[eid]:
                continue
            if assigned_hours.get(eid, 0) + dur > min(max_h, ot_limit):
                continue
            if not _avail_covers(eid, day.weekday(), shift_start_h, shift_end_h):
                continue
            if not _has_skills(eid, req_str, day):
                continue
            safe, _ = is_safe_to_assign(eid, tmpl["shift_id"], day, svc)
            if not safe:
                continue

            eq = equity_score(eid, stype, svc)
            seniority = int(emp.get("seniority_level", "1") or "1")
            eligible.append({"emp": emp, "eq": eq, "sen": seniority, "r": random.random()})

        eligible.sort(key=lambda x: (x["eq"], -x["sen"], x["r"]))

        assigned_count = 0
        for cand in eligible[:min_hc]:
            eid = cand["emp"]["id"]
            tags = []
            if day.weekday() >= 5:
                tags.append("weekend")
            if slot["is_holiday"]:
                tags.append("holiday")
            schedule_rows.append({
                "week_start":      week_start.isoformat(),
                "employee_id":     eid,
                "shift_id":        tmpl["shift_id"],
                "date":            day_str,
                "status":          "draft",
                "override_start":  "",
                "override_end":    "",
                "shift_type_tags": ",".join(tags),
                "created_at":      "",
                "modified_at":     "",
            })
            assigned_hours[eid] = assigned_hours.get(eid, 0) + dur
            assigned_count += 1

        if assigned_count < min_hc:
            unassigned.append({
                "date": day_str,
                "shift_id": tmpl["shift_id"],
                "shift_name": tmpl.get("name", tmpl["shift_id"]),
                "needed": min_hc,
                "assigned": assigned_count,
                "gap": min_hc - assigned_count,
            })

    health = {
        "total_slots": len(schedule_rows),
        "unassigned_slots": unassigned,
        "coverage_gaps": len(unassigned),
        "fatigue_flags": [],
    }

    return {"schedule": schedule_rows, "health": health, "unassigned_slots": unassigned}
