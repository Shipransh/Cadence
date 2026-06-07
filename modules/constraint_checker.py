from datetime import date, timedelta
from modules.fatigue_scorer import is_safe_to_assign


def _to_h(t: str) -> float:
    try:
        h, m = t.split(":")
        return int(h) + int(m) / 60
    except Exception:
        return 0.0


def _duration(tmpl: dict) -> float:
    s, e = _to_h(tmpl.get("start_time", "08:00")), _to_h(tmpl.get("end_time", "16:00"))
    return (e - s) if e >= s else (24 + e - s)


def _emp_has_skills(employee_id: str, required_str: str, shift_date: date, svc) -> tuple:
    if not required_str:
        return True, []
    required = [x.strip() for x in required_str.split(",") if x.strip()]
    emp_skills = svc.find_rows("employee_skills", {"employee_id": employee_id})
    valid_ids = set()
    for es in emp_skills:
        exp = es.get("expiry_date", "")
        if exp:
            try:
                if date.fromisoformat(exp) < shift_date:
                    continue
            except Exception:
                pass
        valid_ids.add(es["skill_id"])
    missing = [s for s in required if s not in valid_ids]
    return len(missing) == 0, missing


def check_trade_constraints(requester_schedule_id: str, target_schedule_id: str, svc) -> dict:
    violations, warnings = [], []

    req_rows = svc.find_rows("schedules", {"schedule_id": requester_schedule_id})
    tgt_rows = svc.find_rows("schedules", {"schedule_id": target_schedule_id})
    if not req_rows or not tgt_rows:
        violations.append({"rule": "INVALID_SCHEDULE", "detail": "Schedule ID not found."})
        return {"skills_ok": False, "violations": violations, "warnings": warnings}

    req, tgt = req_rows[0], tgt_rows[0]
    tpls = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    req_tmpl = tpls.get(req["shift_id"], {})
    tgt_tmpl = tpls.get(tgt["shift_id"], {})

    try:
        req_date = date.fromisoformat(req["date"])
        tgt_date = date.fromisoformat(tgt["date"])
    except Exception:
        violations.append({"rule": "INVALID_DATE", "detail": "Cannot parse schedule date."})
        return {"skills_ok": False, "violations": violations, "warnings": warnings}

    # Bidirectional skills check
    req_ok, req_miss = _emp_has_skills(req["employee_id"], tgt_tmpl.get("required_skills", ""), tgt_date, svc)
    tgt_ok, tgt_miss = _emp_has_skills(tgt["employee_id"], req_tmpl.get("required_skills", ""), req_date, svc)
    skills_ok = req_ok and tgt_ok

    if not req_ok:
        violations.append({
            "rule": "SKILLS_MISSING",
            "detail": f"{req['employee_id']} lacks skills for {tgt['shift_id']}: {', '.join(req_miss)}",
        })
    if not tgt_ok:
        violations.append({
            "rule": "SKILLS_MISSING",
            "detail": f"{tgt['employee_id']} lacks skills for {req['shift_id']}: {', '.join(tgt_miss)}",
        })

    # OT check
    ot_limit = float(svc.get_config("ot_threshold_weekly", "40"))
    for eid, old_sch_id, new_tmpl, new_date in [
        (req["employee_id"], req["schedule_id"], tgt_tmpl, tgt_date),
        (tgt["employee_id"], tgt["schedule_id"], req_tmpl, req_date),
    ]:
        ws = new_date - timedelta(days=new_date.weekday())
        we = ws + timedelta(days=7)
        total = 0.0
        for s in svc.find_rows("schedules", {"employee_id": eid}):
            if s.get("status") not in ("published", "draft"):
                continue
            if s["schedule_id"] == old_sch_id:
                continue
            try:
                d2 = date.fromisoformat(s["date"])
                if ws <= d2 < we:
                    t2 = tpls.get(s["shift_id"], {})
                    total += _duration(t2)
            except Exception:
                pass
        new_h = _duration(new_tmpl)
        if total + new_h > ot_limit:
            warnings.append({
                "rule": "OT_THRESHOLD",
                "detail": f"{eid} would reach {total + new_h:.1f}h (threshold {ot_limit}h)",
            })

    # PTO overlap
    for eid, new_date in [(req["employee_id"], tgt_date), (tgt["employee_id"], req_date)]:
        for pto in svc.find_rows("pto_requests", {"employee_id": eid, "status": "approved"}):
            try:
                if date.fromisoformat(pto["start_date"]) <= new_date <= date.fromisoformat(pto["end_date"]):
                    warnings.append({
                        "rule": "PTO_OVERLAP",
                        "detail": f"{eid} has approved PTO on {new_date.isoformat()}",
                    })
            except Exception:
                pass

    # Fatigue check (warnings only for trades)
    for eid, new_shift_id, new_date in [
        (req["employee_id"], tgt["shift_id"], tgt_date),
        (tgt["employee_id"], req["shift_id"], req_date),
    ]:
        safe, errs = is_safe_to_assign(eid, new_shift_id, new_date, svc)
        if not safe:
            for e in errs:
                warnings.append({"rule": e["rule"], "detail": e["detail"]})

    return {"skills_ok": skills_ok, "violations": violations, "warnings": warnings}


def check_slot_assignment(employee_id: str, shift_id: str, date_str: str, svc) -> dict:
    violations, warnings = [], []

    try:
        assign_date = date.fromisoformat(date_str)
    except Exception:
        return {"ok": False, "violations": [{"rule": "INVALID_DATE", "detail": "Bad date"}], "warnings": []}

    # PTO
    for pto in svc.find_rows("pto_requests", {"employee_id": employee_id, "status": "approved"}):
        try:
            if date.fromisoformat(pto["start_date"]) <= assign_date <= date.fromisoformat(pto["end_date"]):
                violations.append({"rule": "PTO_CONFLICT", "detail": f"Approved PTO on {date_str}"})
        except Exception:
            pass

    # Skills
    shift_rows = svc.find_rows("shift_templates", {"shift_id": shift_id})
    if shift_rows:
        ok, missing = _emp_has_skills(employee_id, shift_rows[0].get("required_skills", ""), assign_date, svc)
        if not ok:
            violations.append({"rule": "SKILLS_MISSING", "detail": f"Missing: {', '.join(missing)}"})

    # Fatigue hard-stop
    safe, errs = is_safe_to_assign(employee_id, shift_id, assign_date, svc)
    if not safe:
        violations.extend(errs)

    return {"ok": len(violations) == 0, "violations": violations, "warnings": warnings}


def check_week_coverage(week_start: date, svc) -> dict:
    week_end = week_start + timedelta(days=7)
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    slot_map: dict = {}

    for s in svc.read_sheet("schedules"):
        if s.get("status") not in ("published", "draft"):
            continue
        try:
            d = date.fromisoformat(s["date"])
            if not (week_start <= d < week_end):
                continue
            key = (s["date"], s["shift_id"])
            slot_map.setdefault(key, []).append(s)
        except Exception:
            pass

    gaps = []
    for (date_str, sid), rows in slot_map.items():
        tmpl = templates.get(sid, {})
        min_hc = int(tmpl.get("min_headcount", 1) or 1)
        if len(rows) < min_hc:
            gaps.append({
                "date": date_str,
                "shift_id": sid,
                "shift_name": tmpl.get("name", sid),
                "required_headcount": min_hc,
                "actual_headcount": len(rows),
                "gap": min_hc - len(rows),
            })

    return {"gaps": gaps, "total_gaps": len(gaps)}
