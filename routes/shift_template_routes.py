from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("shifts", __name__)


def _classify_shift_type(start: str, end: str) -> str:
    """Auto-classify shift type from HH:MM strings. Returns 'normal'/'early-morning'/'night'/'overnight'."""
    try:
        sh, sm = map(int, start.split(":"))
        eh, em = map(int, end.split(":"))
    except (ValueError, AttributeError):
        return "normal"
    start_mins = sh * 60 + sm
    end_mins = eh * 60 + em
    if end_mins < start_mins:
        return "overnight"
    if start_mins < 7 * 60:
        return "early-morning"
    if end_mins > 22 * 60:
        return "night"
    return "normal"


@bp.route("/shift-templates", methods=["GET"])
def list_templates():
    svc = current_app.config["SVC"]
    templates = svc.read_sheet("shift_templates")
    skills = svc.read_sheet("skills")
    return render_template("shift_templates.html", templates=templates, skills=skills)


@bp.route("/shift-templates", methods=["POST"])
def create_template():
    svc = current_app.config["SVC"]
    name = request.form.get("name", "").strip()
    start = request.form.get("start_time", "").strip()
    end = request.form.get("end_time", "").strip()
    if not name or not start or not end:
        flash("Name, start time and end time are required.", "error")
        return redirect(url_for("shifts.list_templates"))

    shift_type = request.form.get("shift_type", "").strip()
    if not shift_type:
        shift_type = _classify_shift_type(start, end)

    required = ",".join(request.form.getlist("required_skills"))
    preferred = ",".join(request.form.getlist("preferred_skills"))

    days_of_week = ",".join(request.form.getlist("days_of_week")) or "0,1,2,3,4,5,6"
    svc.append_row("shift_templates", {
        "name":             name,
        "start_time":       start,
        "end_time":         end,
        "break_minutes":    request.form.get("break_minutes", "0"),
        "min_headcount":    request.form.get("min_headcount", "1"),
        "max_headcount":    request.form.get("max_headcount", "1"),
        "required_skills":  required,
        "preferred_skills": preferred,
        "shift_type":       shift_type,
        "overlap_minutes":  request.form.get("overlap_minutes", "15"),
        "days_of_week":     days_of_week,
        "active":           "TRUE",
    })
    flash(f"Shift template '{name}' created.", "success")
    return redirect(url_for("shifts.list_templates"))


@bp.route("/shift-templates/<shift_id>", methods=["POST"])
def update_template(shift_id):
    svc = current_app.config["SVC"]
    start = request.form.get("start_time", "").strip()
    end = request.form.get("end_time", "").strip()

    shift_type = request.form.get("shift_type", "").strip()
    if not shift_type:
        shift_type = _classify_shift_type(start, end)

    required = ",".join(request.form.getlist("required_skills"))
    preferred = ",".join(request.form.getlist("preferred_skills"))

    days_of_week = ",".join(request.form.getlist("days_of_week")) or "0,1,2,3,4,5,6"
    svc.update_row("shift_templates", "shift_id", shift_id, {
        "name":             request.form.get("name", ""),
        "start_time":       start,
        "end_time":         end,
        "break_minutes":    request.form.get("break_minutes", "0"),
        "min_headcount":    request.form.get("min_headcount", "1"),
        "max_headcount":    request.form.get("max_headcount", "1"),
        "required_skills":  required,
        "preferred_skills": preferred,
        "shift_type":       shift_type,
        "overlap_minutes":  request.form.get("overlap_minutes", "15"),
        "days_of_week":     days_of_week,
    })
    flash("Shift template updated.", "success")
    return redirect(url_for("shifts.list_templates"))


@bp.route("/shift-templates/<shift_id>/deactivate", methods=["POST"])
def deactivate_template(shift_id):
    svc = current_app.config["SVC"]
    svc.update_row("shift_templates", "shift_id", shift_id, {"active": "FALSE"})
    flash("Template deactivated.", "success")
    return redirect(url_for("shifts.list_templates"))


@bp.route("/shift-templates/<shift_id>/activate", methods=["POST"])
def activate_template(shift_id):
    svc = current_app.config["SVC"]
    svc.update_row("shift_templates", "shift_id", shift_id, {"active": "TRUE"})
    flash("Template activated.", "success")
    return redirect(url_for("shifts.list_templates"))
