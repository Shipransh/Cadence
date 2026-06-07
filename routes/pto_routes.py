import io
from datetime import datetime

import pandas as pd
from flask import (
    Blueprint, current_app, flash,
    redirect, render_template, request, url_for,
)

bp = Blueprint("pto", __name__)


@bp.route("/pto", methods=["GET"])
def list_pto():
    svc = current_app.config["SVC"]
    pto = sorted(svc.read_sheet("pto_requests"),
                 key=lambda r: r.get("submitted_at", ""), reverse=True)
    employees = {e["id"]: e["name"] for e in svc.read_sheet("employees")}
    return render_template("pto.html", pto=pto, employees=employees)


@bp.route("/pto", methods=["POST"])
def create_pto():
    svc = current_app.config["SVC"]
    emp_id = request.form.get("employee_id", "").strip()
    start = request.form.get("start_date", "").strip()
    end = request.form.get("end_date", "").strip()
    if not emp_id or not start or not end:
        flash("Employee, start date and end date are required.", "error")
        return redirect(url_for("pto.list_pto"))

    svc.append_row("pto_requests", {
        "employee_id":  emp_id,
        "start_date":   start,
        "end_date":     end,
        "status":       "pending",
        "notes":        request.form.get("notes", ""),
        "submitted_at": datetime.utcnow().isoformat(timespec="seconds"),
        "reviewed_by":  "",
        "reviewed_at":  "",
    })
    flash("PTO request submitted.", "success")
    return redirect(url_for("pto.list_pto"))


@bp.route("/pto/<request_id>/approve", methods=["POST"])
def approve_pto(request_id):
    svc = current_app.config["SVC"]
    svc.update_row("pto_requests", "request_id", request_id, {
        "status":      "approved",
        "reviewed_by": "Manager",
        "reviewed_at": datetime.utcnow().isoformat(timespec="seconds"),
    })
    # Mark ical stale for affected employee
    rows = svc.find_rows("pto_requests", {"request_id": request_id})
    if rows:
        svc.update_row("employees", "id", rows[0]["employee_id"], {"ical_stale": "TRUE"})
    flash("PTO approved.", "success")
    return redirect(url_for("pto.list_pto"))


@bp.route("/pto/<request_id>/deny", methods=["POST"])
def deny_pto(request_id):
    svc = current_app.config["SVC"]
    svc.update_row("pto_requests", "request_id", request_id, {
        "status":      "denied",
        "reviewed_by": "Manager",
        "reviewed_at": datetime.utcnow().isoformat(timespec="seconds"),
    })
    flash("PTO denied.", "success")
    return redirect(url_for("pto.list_pto"))


@bp.route("/pto/<request_id>/delete", methods=["POST"])
def delete_pto(request_id):
    svc = current_app.config["SVC"]
    rows = svc.find_rows("pto_requests", {"request_id": request_id})
    if rows and rows[0].get("status") == "pending":
        flash("Cannot delete a pending request. Approve or deny it first.", "error")
        return redirect(url_for("pto.list_pto"))
    svc.delete_row("pto_requests", "request_id", request_id)
    flash("PTO record deleted.", "success")
    return redirect(url_for("pto.list_pto"))


@bp.route("/pto/import", methods=["POST"])
def import_pto():
    svc = current_app.config["SVC"]
    if "file" not in request.files or not request.files["file"].filename:
        flash("No file selected.", "error")
        return redirect(url_for("pto.list_pto"))

    f = request.files["file"]
    name = f.filename.lower()
    try:
        df = pd.read_csv(io.BytesIO(f.read())) if name.endswith(".csv") \
            else pd.read_excel(io.BytesIO(f.read()))
    except Exception as e:
        flash(f"Could not read file: {e}", "error")
        return redirect(url_for("pto.list_pto"))

    df = df.fillna("").astype(str)
    df.columns = [c.lower().strip() for c in df.columns]
    existing_ids = {e["id"] for e in svc.read_sheet("employees")}
    now = datetime.utcnow().isoformat(timespec="seconds")
    added = 0

    for _, row in df.iterrows():
        emp_id = str(row.get("employee_id", "")).strip()
        start = str(row.get("start_date", "")).strip()
        end = str(row.get("end_date", "")).strip()
        if not emp_id or not start or not end:
            continue
        if emp_id not in existing_ids:
            continue
        svc.append_row("pto_requests", {
            "employee_id":  emp_id,
            "start_date":   start,
            "end_date":     end,
            "status":       "pending",
            "notes":        str(row.get("notes", "")).strip(),
            "submitted_at": now,
        })
        added += 1

    flash(f"{added} PTO request(s) imported.", "success")
    return redirect(url_for("pto.list_pto"))
