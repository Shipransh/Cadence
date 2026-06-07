"""
Compute scheduled hours per employee per week and compare to their weekly hour limit.

RAG thresholds (relative to max_hours_week):
  GREEN  — within ±5%   (95 – 105 % of target)
  YELLOW — within ±10%  (90 – 95 % or 105 – 110 %)
  RED    — beyond ±10%  (< 90 % or > 110 %)
"""

from datetime import date, timedelta


def _shift_duration_hours(tmpl: dict) -> float:
    try:
        def hm(t):
            h, m = map(int, t.split(":"))
            return h * 60 + m
        start = hm(tmpl.get("start_time", "08:00") or "08:00")
        end   = hm(tmpl.get("end_time",   "16:00") or "16:00")
        brk   = int(tmpl.get("break_minutes", 0) or 0)
        dur   = (end - start) if end > start else (end - start + 1440)  # overnight
        return max(0.0, (dur - brk) / 60)
    except Exception:
        return 0.0


def rag(actual: float, target: float) -> str:
    """Return 'green', 'yellow', or 'red'."""
    if target <= 0:
        return "green"
    pct = actual / target
    if 0.95 <= pct <= 1.05:
        return "green"
    if 0.90 <= pct <= 1.10:
        return "yellow"
    return "red"


def week_hours_rag(week_start: date, svc) -> list[dict]:
    """
    Return one dict per active employee for the given week:
      id, name, target_hours, scheduled_hours, rag
    """
    employees  = {e["id"]: e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"}
    templates  = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    week_end   = (week_start + timedelta(days=6)).isoformat()

    schedules = [
        s for s in svc.read_sheet("schedules")
        if s.get("status") in ("published", "draft", "traded")
        and week_start.isoformat() <= s.get("date", "") <= week_end
    ]

    hours_by_emp: dict[str, float] = {}
    for s in schedules:
        eid  = s.get("employee_id", "")
        tmpl = templates.get(s.get("shift_id", ""), {})
        hours_by_emp[eid] = hours_by_emp.get(eid, 0.0) + _shift_duration_hours(tmpl)

    result = []
    for emp in sorted(employees.values(), key=lambda e: e.get("name", "")):
        eid    = emp["id"]
        target = float(emp.get("max_hours_week", 0) or 0)
        actual = hours_by_emp.get(eid, 0.0)
        result.append({
            "id":    eid,
            "name":  emp.get("name", eid),
            "target_hours":    target,
            "scheduled_hours": round(actual, 1),
            "rag":   rag(actual, target),
        })
    return result
