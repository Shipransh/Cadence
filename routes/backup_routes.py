from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("backups", __name__)


@bp.route("/manager/backups")
def manager_backups():
    svc = current_app.config["SVC"]
    all_backups = svc.read_sheet("shift_backups")
    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    schedules = {s["schedule_id"]: s for s in svc.read_sheet("schedules")}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    def enrich(b):
        sch = schedules.get(b.get("schedule_id", ""), {})
        tmpl = templates.get(sch.get("shift_id", ""), {})
        emp = employees.get(b.get("employee_id", ""), {})
        return {
            **b,
            "employee_name": emp.get("name", b.get("employee_id", "")),
            "date": sch.get("date", ""),
            "shift_name": tmpl.get("name", sch.get("shift_id", "")),
            "start_time": tmpl.get("start_time", ""),
            "end_time": tmpl.get("end_time", ""),
        }

    pending = sorted(
        [enrich(b) for b in all_backups if b.get("status") == "volunteered"],
        key=lambda x: x.get("date", ""),
    )
    history = sorted(
        [enrich(b) for b in all_backups if b.get("status") != "volunteered"],
        key=lambda x: x.get("assigned_at") or x.get("volunteered_at", ""),
        reverse=True,
    )[:50]

    # For direct manager assignment: upcoming published shifts with no assigned backup
    upcoming_scheds = [
        s for s in svc.read_sheet("schedules")
        if s.get("status") in ("published", "traded")
    ]
    assigned_sch_ids = {b["schedule_id"] for b in all_backups if b.get("status") == "assigned"}
    unbackedup = []
    for s in upcoming_scheds:
        if s["schedule_id"] in assigned_sch_ids:
            continue
        tmpl = templates.get(s.get("shift_id", ""), {})
        emp = employees.get(s.get("employee_id", ""), {})
        unbackedup.append({
            "schedule_id": s["schedule_id"],
            "date": s.get("date", ""),
            "shift_name": tmpl.get("name", s.get("shift_id", "")),
            "employee_name": emp.get("name", s.get("employee_id", "")),
        })
    unbackedup.sort(key=lambda x: x["date"])

    active_employees = [e for e in employees.values() if e.get("active") == "TRUE"]

    return render_template(
        "manager_backups.html",
        pending=pending,
        history=history[:50],
        unbackedup=unbackedup[:30],
        active_employees=active_employees,
    )


@bp.route("/backups/volunteer", methods=["POST"])
def volunteer():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "")
    schedule_id = request.form.get("schedule_id", "")
    if not emp_id or not schedule_id:
        flash("Missing data.", "error")
        return redirect(request.referrer or url_for("portal.portal_home"))

    existing = svc.find_rows("shift_backups", {"schedule_id": schedule_id, "employee_id": emp_id})
    if existing:
        flash("You've already volunteered for this shift.", "warning")
        return redirect(url_for("portal.portal_home", employee_id=emp_id))

    svc.append_row("shift_backups", {
        "schedule_id":   schedule_id,
        "employee_id":   emp_id,
        "status":        "volunteered",
        "volunteered_at": datetime.utcnow().isoformat(timespec="seconds"),
        "assigned_at":   "",
        "assigned_by":   "",
        "notes":         "",
    })
    flash("Backup request submitted. Your manager will confirm.", "success")
    return redirect(url_for("portal.portal_home", employee_id=emp_id))


@bp.route("/backups/<backup_id>/assign", methods=["POST"])
def assign(backup_id):
    svc = current_app.config["SVC"]
    svc.update_row("shift_backups", "backup_id", backup_id, {
        "status":      "assigned",
        "assigned_at": datetime.utcnow().isoformat(timespec="seconds"),
        "assigned_by": "Manager",
    })
    flash("Backup assigned.", "success")
    return redirect(url_for("backups.manager_backups"))


@bp.route("/backups/<backup_id>/decline", methods=["POST"])
def decline(backup_id):
    svc = current_app.config["SVC"]
    manager_notes = request.form.get("notes", "")
    svc.update_row("shift_backups", "backup_id", backup_id, {
        "status": "declined",
        "notes":  manager_notes,
    })
    flash("Backup request declined.", "success")
    return redirect(url_for("backups.manager_backups"))


@bp.route("/backups/assign-direct", methods=["POST"])
def assign_direct():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "")
    schedule_id = request.form.get("schedule_id", "")
    notes = request.form.get("notes", "")
    if not emp_id or not schedule_id:
        flash("Select an employee and a shift.", "error")
        return redirect(url_for("backups.manager_backups"))

    existing = svc.find_rows("shift_backups", {"schedule_id": schedule_id, "employee_id": emp_id,
                                                "status": "assigned"})
    if existing:
        flash("This employee is already assigned as backup for that shift.", "warning")
        return redirect(url_for("backups.manager_backups"))

    now = datetime.utcnow().isoformat(timespec="seconds")
    svc.append_row("shift_backups", {
        "schedule_id":   schedule_id,
        "employee_id":   emp_id,
        "status":        "assigned",
        "volunteered_at": "",
        "assigned_at":   now,
        "assigned_by":   "Manager",
        "notes":         notes,
    })
    flash("Backup assigned directly.", "success")
    return redirect(url_for("backups.manager_backups"))
