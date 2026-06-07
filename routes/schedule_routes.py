import json
from datetime import date, datetime, timedelta

from flask import (Blueprint, current_app, flash, jsonify,
                   redirect, render_template, request, url_for)

bp = Blueprint("schedule", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _current_week() -> date:
    return _monday(date.today())


@bp.route("/schedule")
def view():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = date.fromisoformat(week_str)
        week_start = _monday(week_start)
    except Exception:
        week_start = _current_week()

    prev_week = week_start - timedelta(weeks=1)
    next_week = week_start + timedelta(weeks=1)

    pending_trades = len(svc.find_rows("trade_requests", {"status": "pending_approval"}))
    pending_pto    = len(svc.find_rows("pto_requests",   {"status": "pending"}))

    from modules.hours_tracker import week_hours_rag
    hours_rag = week_hours_rag(week_start, svc)

    return render_template("schedule.html",
                           week_start=week_start.isoformat(),
                           week_label=week_start.strftime("%b %d, %Y"),
                           prev_week=prev_week.isoformat(),
                           next_week=next_week.isoformat(),
                           pending_trades=pending_trades,
                           pending_pto=pending_pto,
                           hours_rag=hours_rag)


@bp.route("/schedule/generate", methods=["POST"])
def generate():
    svc = current_app.config["SVC"]
    week_str = request.form.get("week_start") or request.json.get("week_start", "") if request.is_json else request.form.get("week_start", "")
    seed_raw = request.form.get("seed", "") if not request.is_json else request.json.get("seed", "")

    try:
        week_start = date.fromisoformat(week_str)
        week_start = _monday(week_start)
    except Exception:
        flash("Invalid week date.", "error")
        return redirect(url_for("schedule.view"))

    seed = None
    if seed_raw:
        try:
            seed = int(seed_raw)
        except Exception:
            pass

    from modules.scheduler import generate_week
    result = generate_week(week_start, svc, seed=seed)

    # Store preview in session-like config key
    preview_key = f"schedule_preview_{week_start.isoformat()}"
    svc.set_config(preview_key, json.dumps({
        "schedule": result["schedule"],
        "health":   result["health"],
        "unassigned": result["unassigned_slots"],
        "generated_at": datetime.utcnow().isoformat(timespec="seconds"),
    }))

    flash(f"Schedule generated: {len(result['schedule'])} slots, "
          f"{result['health']['coverage_gaps']} gap(s).", "success")
    return redirect(url_for("schedule.preview", week=week_start.isoformat()))


@bp.route("/schedule/preview")
def preview():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = date.fromisoformat(week_str)
    except Exception:
        return redirect(url_for("schedule.view"))

    key = f"schedule_preview_{week_start.isoformat()}"
    raw = svc.get_config(key, "")
    preview_data = json.loads(raw) if raw else None

    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    return render_template("schedule_preview.html",
                           week_start=week_start.isoformat(),
                           week_label=week_start.strftime("%b %d, %Y"),
                           preview=preview_data,
                           employees=employees,
                           templates=templates)


@bp.route("/schedule/publish", methods=["POST"])
def publish():
    svc = current_app.config["SVC"]
    week_str = request.form.get("week_start", "")
    try:
        week_start = date.fromisoformat(week_str)
    except Exception:
        flash("Invalid week date.", "error")
        return redirect(url_for("schedule.view"))

    key = f"schedule_preview_{week_start.isoformat()}"
    raw = svc.get_config(key, "")
    if not raw:
        flash("No generated schedule found. Please generate first.", "error")
        return redirect(url_for("schedule.view", week=week_start.isoformat()))

    preview_data = json.loads(raw)
    rows = preview_data["schedule"]

    now = datetime.utcnow().isoformat(timespec="seconds")
    log_id = svc.begin_transaction(
        action="schedule_published",
        entity_type="schedule",
        entity_id=week_start.isoformat(),
        old_value={},
        new_value={"week_start": week_start.isoformat(), "slot_count": len(rows)},
        user="Manager",
    )

    # Delete any existing draft schedules for this week
    for existing in svc.find_rows("schedules", {"week_start": week_start.isoformat(), "status": "draft"}):
        svc.delete_row("schedules", "schedule_id", existing["schedule_id"])

    for row in rows:
        row["status"] = "published"
        row["created_at"] = now
        row["modified_at"] = now
        svc.append_row("schedules", row)

    svc.complete_transaction(log_id)

    from modules.equity_tracker import update_ledger_for_week
    update_ledger_for_week(week_start, svc)

    # Mark iCal stale for all assigned employees
    assigned_ids = {r["employee_id"] for r in rows}
    for eid in assigned_ids:
        svc.update_row("employees", "id", eid, {"ical_stale": "TRUE"})

    # Clean up preview
    svc.set_config(key, "")

    flash(f"Schedule published: {len(rows)} shifts for week of {week_start}.", "success")
    return redirect(url_for("schedule.view", week=week_start.isoformat()))


@bp.route("/schedule/<schedule_id>/cancel", methods=["POST"])
def cancel_shift(schedule_id):
    svc = current_app.config["SVC"]
    week_str = request.form.get("week_start", "")
    rows = svc.find_rows("schedules", {"schedule_id": schedule_id})
    if rows:
        eid = rows[0]["employee_id"]
        svc.update_row("schedules", "schedule_id", schedule_id, {
            "status": "cancelled",
            "modified_at": datetime.utcnow().isoformat(timespec="seconds"),
        })
        svc.update_row("employees", "id", eid, {"ical_stale": "TRUE"})
        flash("Shift cancelled.", "success")
    return redirect(url_for("schedule.view", week=week_str))
