from datetime import date, datetime, timedelta


def _to_h(t: str) -> float:
    if not t:
        return 0.0
    try:
        h, m = t.split(":")
        return int(h) + int(m) / 60
    except Exception:
        return 0.0


def _start_dt(d: date, start: str) -> datetime:
    return datetime(d.year, d.month, d.day) + timedelta(hours=_to_h(start))


def _end_dt(d: date, start: str, end: str) -> datetime:
    s, e = _to_h(start), _to_h(end)
    base = datetime(d.year, d.month, d.day) + timedelta(hours=e)
    if e < s:
        base += timedelta(days=1)
    return base


def score_employee_week(employee_id: str, week_start: date, svc) -> list:
    min_rest = float(svc.get_config("min_rest_hours", "8"))
    clopening = float(svc.get_config("clopening_warning_hours", "10"))
    max_consec = int(svc.get_config("max_consecutive_days", "6"))
    max_nights = int(svc.get_config("max_consecutive_nights", "4"))
    allow_b2b = svc.get_config("allow_back_to_back_shifts", "FALSE").upper() == "TRUE"

    window_start = week_start - timedelta(days=7)
    window_end = week_start + timedelta(days=14)

    all_schedules = svc.find_rows("schedules", {"employee_id": employee_id})
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    shifts = []
    for s in all_schedules:
        if s.get("status") not in ("published", "draft"):
            continue
        try:
            d = date.fromisoformat(s["date"])
            if not (window_start <= d < window_end):
                continue
            tmpl = templates.get(s["shift_id"], {})
            st = tmpl.get("start_time", "08:00")
            et = tmpl.get("end_time", "16:00")
            shifts.append({
                "date": d,
                "start_dt": _start_dt(d, st),
                "end_dt": _end_dt(d, st, et),
                "shift_type": tmpl.get("shift_type", "normal"),
                "schedule_id": s["schedule_id"],
            })
        except Exception:
            pass

    shifts.sort(key=lambda x: x["start_dt"])
    flags = []

    # MIN_REST and CLOPENING
    for i in range(1, len(shifts)):
        prev, curr = shifts[i - 1], shifts[i]
        gap = (curr["start_dt"] - prev["end_dt"]).total_seconds() / 3600
        if gap < min_rest:
            if allow_b2b:
                flags.append({
                    "severity": "warning", "rule": "BACK_TO_BACK",
                    "detail": f"Back-to-back shift — only {gap:.1f}h rest (allowed by config)",
                    "schedule_ids": [prev["schedule_id"], curr["schedule_id"]],
                })
            else:
                flags.append({
                    "severity": "error", "rule": "MIN_REST",
                    "detail": f"Only {gap:.1f}h rest (min {min_rest}h)",
                    "schedule_ids": [prev["schedule_id"], curr["schedule_id"]],
                })
        elif gap < clopening:
            flags.append({
                "severity": "warning", "rule": "CLOPENING",
                "detail": f"Only {gap:.1f}h between shifts (clopening threshold {clopening}h)",
                "schedule_ids": [prev["schedule_id"], curr["schedule_id"]],
            })

    # CONSECUTIVE_DAYS
    work_dates = sorted({s["date"] for s in shifts})
    if work_dates:
        run = max_run = 1
        for i in range(1, len(work_dates)):
            if (work_dates[i] - work_dates[i - 1]).days == 1:
                run += 1
                max_run = max(max_run, run)
            else:
                run = 1
        if max_run > max_consec:
            flags.append({
                "severity": "error", "rule": "CONSECUTIVE_DAYS",
                "detail": f"{max_run} consecutive working days (max {max_consec})",
                "schedule_ids": [],
            })
        elif max_run == max_consec:
            flags.append({
                "severity": "warning", "rule": "CONSECUTIVE_DAYS",
                "detail": f"{max_run} consecutive working days (at limit {max_consec})",
                "schedule_ids": [],
            })

    # CONSECUTIVE_NIGHTS
    night_types = {"night", "overnight"}
    run = max_run = 0
    for s in shifts:
        if s["shift_type"] in night_types:
            run += 1
            max_run = max(max_run, run)
        else:
            run = 0
    if max_run > max_nights:
        flags.append({
            "severity": "warning", "rule": "CONSECUTIVE_NIGHTS",
            "detail": f"{max_run} consecutive night/overnight shifts (max {max_nights})",
            "schedule_ids": [],
        })

    # NIGHT_TO_DAY
    for i in range(1, len(shifts)):
        prev, curr = shifts[i - 1], shifts[i]
        if prev["shift_type"] in night_types and curr["shift_type"] == "early-morning":
            gap = (curr["start_dt"] - prev["end_dt"]).total_seconds() / 3600
            if gap < min_rest:
                flags.append({
                    "severity": "warning", "rule": "NIGHT_TO_DAY",
                    "detail": f"Night→early-morning with only {gap:.1f}h rest",
                    "schedule_ids": [prev["schedule_id"], curr["schedule_id"]],
                })

    return flags


def is_safe_to_assign(employee_id: str, shift_id: str, assign_date: date, svc) -> tuple:
    min_rest = float(svc.get_config("min_rest_hours", "8"))
    allow_b2b = svc.get_config("allow_back_to_back_shifts", "FALSE").upper() == "TRUE"
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    tmpl = templates.get(shift_id, {})
    if not tmpl:
        return True, []

    st, et = tmpl.get("start_time", "08:00"), tmpl.get("end_time", "16:00")
    new_start = _start_dt(assign_date, st)
    new_end = _end_dt(assign_date, st, et)

    window_start = assign_date - timedelta(days=2)
    window_end = assign_date + timedelta(days=3)

    errors = []
    for s in svc.find_rows("schedules", {"employee_id": employee_id}):
        if s.get("status") not in ("published", "draft"):
            continue
        try:
            d = date.fromisoformat(s["date"])
            if not (window_start <= d <= window_end):
                continue
            t2 = templates.get(s["shift_id"], {})
            e_start = _start_dt(d, t2.get("start_time", "08:00"))
            e_end = _end_dt(d, t2.get("start_time", "08:00"), t2.get("end_time", "16:00"))
            if new_start >= e_end:
                gap = (new_start - e_end).total_seconds() / 3600
            elif e_start >= new_end:
                gap = (e_start - new_end).total_seconds() / 3600
            else:
                gap = 0.0
            if gap < min_rest and not allow_b2b:
                errors.append({
                    "rule": "MIN_REST",
                    "detail": f"Only {gap:.1f}h rest from shift on {d.isoformat()} (min {min_rest}h)",
                })
        except Exception:
            pass

    return len(errors) == 0, errors
