from datetime import date, timedelta

from flask import Blueprint, current_app, render_template

bp = Blueprint("dashboard", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/manager")
def index():
    svc = current_app.config["SVC"]
    today      = date.today()
    week_start = _monday(today)

    employees      = svc.read_sheet("employees")
    active_emps    = [e for e in employees if e.get("active") == "TRUE"]
    pending_pto    = svc.find_rows("pto_requests",   {"status": "pending"})
    pending_trades = svc.find_rows("trade_requests", {"status": "pending_approval"})
    pending_backups= svc.find_rows("shift_backups",  {"status": "volunteered"})

    schedules_this_week = [
        s for s in svc.read_sheet("schedules")
        if s.get("week_start") == week_start.isoformat()
        and s.get("status") in ("published", "draft", "traded")
    ]

    from modules.constraint_checker import check_week_coverage
    coverage = check_week_coverage(week_start, svc)

    from modules.oncall_manager import get_upcoming_oncall
    oncall_preview = get_upcoming_oncall(svc, weeks=4)

    from modules.hours_tracker import week_hours_rag
    hours_rag = week_hours_rag(week_start, svc)

    stale_ical = [e for e in active_emps if e.get("ical_stale") == "TRUE"]
    total_pending = len(pending_pto) + len(pending_trades) + len(pending_backups)

    return render_template(
        "dashboard.html",
        active_employees=len(active_emps),
        total_employees=len(employees),
        coverage_gaps=coverage["total_gaps"],
        total_pending=total_pending,
        pending_pto_count=len(pending_pto),
        pending_trades_count=len(pending_trades),
        pending_backups_count=len(pending_backups),
        shifts_this_week=len(schedules_this_week),
        week_start=week_start.isoformat(),
        week_label=week_start.strftime("%b %d, %Y"),
        oncall_preview=oncall_preview[:4],
        hours_rag=hours_rag,
        stale_ical_count=len(stale_ical),
    )
