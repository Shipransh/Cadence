from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("availability", __name__)

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@bp.route("/availability", methods=["GET"])
def list_availability():
    svc = current_app.config["SVC"]
    employees = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    availability = svc.read_sheet("availability")
    return render_template(
        "availability.html",
        employees=employees,
        availability=availability,
        days=DAYS,
    )


@bp.route("/availability", methods=["POST"])
def create_availability():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "").strip()
    dow = request.form.get("day_of_week", "").strip()
    start = request.form.get("start_time", "").strip()
    end = request.form.get("end_time", "").strip()

    if not emp_id or not dow or not start or not end:
        flash("Employee, day, start and end are required.", "error")
        return redirect(url_for("availability.list_availability"))

    svc.append_row("availability", {
        "employee_id":   emp_id,
        "day_of_week":   dow,
        "start_time":    start,
        "end_time":      end,
        "type":          request.form.get("type", "regular"),
        "effective_from": request.form.get("effective_from", ""),
        "effective_to":   request.form.get("effective_to", ""),
    })
    flash("Availability window added.", "success")
    return redirect(url_for("availability.list_availability"))


@bp.route("/availability/<row_id>/delete", methods=["POST"])
def delete_availability(row_id):
    svc = current_app.config["SVC"]
    svc.delete_row("availability", "row_id", row_id)
    flash("Availability window removed.", "success")
    return redirect(url_for("availability.list_availability"))
