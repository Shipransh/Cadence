import io

import pandas as pd
from flask import (
    Blueprint, current_app, flash, jsonify,
    redirect, render_template, request, url_for,
)

bp = Blueprint("holidays", __name__)


@bp.route("/holidays", methods=["GET"])
def list_holidays():
    svc = current_app.config["SVC"]
    holidays = sorted(svc.read_sheet("holidays"), key=lambda h: h.get("date", ""))
    return render_template("holidays.html", holidays=holidays)


@bp.route("/holidays", methods=["POST"])
def create_holiday():
    svc = current_app.config["SVC"]
    date_val = request.form.get("date", "").strip()
    name = request.form.get("name", "").strip()
    if not date_val or not name:
        flash("Date and name are required.", "error")
        return redirect(url_for("holidays.list_holidays"))

    mult = request.form.get("coverage_multiplier", "1.0").strip()
    try:
        float(mult)
    except ValueError:
        mult = "1.0"

    svc.append_row("holidays", {
        "date":                date_val,
        "name":                name,
        "type":                request.form.get("type", "public"),
        "coverage_multiplier": mult,
        "notes":               request.form.get("notes", ""),
    })
    flash(f"Holiday '{name}' added.", "success")
    return redirect(url_for("holidays.list_holidays"))


@bp.route("/holidays/<holiday_id>/delete", methods=["POST"])
def delete_holiday(holiday_id):
    svc = current_app.config["SVC"]
    svc.delete_row("holidays", "holiday_id", holiday_id)
    flash("Holiday removed.", "success")
    return redirect(url_for("holidays.list_holidays"))


@bp.route("/holidays/import", methods=["POST"])
def import_holidays():
    svc = current_app.config["SVC"]
    if "file" not in request.files or not request.files["file"].filename:
        flash("No file selected.", "error")
        return redirect(url_for("holidays.list_holidays"))

    f = request.files["file"]
    name = f.filename.lower()
    try:
        if name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(f.read()))
        else:
            df = pd.read_excel(io.BytesIO(f.read()))
    except Exception as e:
        flash(f"Could not read file: {e}", "error")
        return redirect(url_for("holidays.list_holidays"))

    df = df.fillna("").astype(str)
    required = {"date", "name"}
    missing = required - {c.lower() for c in df.columns}
    if missing:
        flash(f"File is missing columns: {', '.join(missing)}", "error")
        return redirect(url_for("holidays.list_holidays"))

    df.columns = [c.lower().strip() for c in df.columns]
    added = 0
    for _, row in df.iterrows():
        date_val = str(row.get("date", "")).strip()
        hname = str(row.get("name", "")).strip()
        if not date_val or not hname:
            continue
        svc.append_row("holidays", {
            "date":                date_val,
            "name":                hname,
            "type":                str(row.get("type", "public")).strip() or "public",
            "coverage_multiplier": str(row.get("coverage_multiplier", "1.0")).strip() or "1.0",
            "notes":               str(row.get("notes", "")).strip(),
        })
        added += 1

    flash(f"{added} holiday(s) imported.", "success")
    return redirect(url_for("holidays.list_holidays"))
