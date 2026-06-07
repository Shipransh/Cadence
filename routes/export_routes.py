import os
from datetime import date, timedelta

from flask import (Blueprint, current_app, flash, redirect,
                   render_template, request, send_file, url_for)
from utils.paths import exports_path

bp = Blueprint("export", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/export")
def hub():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    employees = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    stale = [e for e in employees if e.get("ical_stale") == "TRUE"]

    prev_pptx = []
    ep = exports_path()
    if os.path.isdir(ep):
        for fn in sorted(os.listdir(ep), reverse=True):
            if fn.endswith(".pptx"):
                prev_pptx.append(fn)

    return render_template("export.html",
                           week_start=week_start.isoformat(),
                           week_label=week_start.strftime("%b %d, %Y"),
                           prev_week=(week_start - timedelta(weeks=1)).isoformat(),
                           next_week=(week_start + timedelta(weeks=1)).isoformat(),
                           today=date.today().isoformat(),
                           employees=employees,
                           stale_employees=stale,
                           prev_pptx=prev_pptx[:10])


@bp.route("/export/pptx")
def export_pptx():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    from modules.pptx_exporter import generate_weekly_deck
    try:
        path = generate_weekly_deck(week_start, svc)
        return send_file(
            os.path.abspath(path),
            as_attachment=True,
            download_name=os.path.basename(path),
            mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )
    except Exception as e:
        flash(f"PPTX generation failed: {e}", "error")
        return redirect(url_for("export.hub"))


@bp.route("/export/ical/<employee_id>")
def export_ical(employee_id):
    svc = current_app.config["SVC"]
    from modules.ical_exporter import export_employee_ical
    try:
        path = export_employee_ical(employee_id, svc)
        return send_file(
            os.path.abspath(path),
            as_attachment=True,
            download_name=os.path.basename(path),
            mimetype="text/calendar",
        )
    except Exception as e:
        flash(f"iCal export failed: {e}", "error")
        return redirect(url_for("export.hub"))


@bp.route("/export/ical/bulk", methods=["POST"])
def export_ical_bulk():
    svc = current_app.config["SVC"]
    from modules.ical_exporter import export_employee_ical
    employees = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    count = 0
    for emp in employees:
        try:
            export_employee_ical(emp["id"], svc)
            count += 1
        except Exception:
            pass
    flash(f"Exported iCal for {count} employees.", "success")
    return redirect(url_for("export.hub"))


@bp.route("/export/pptx/daily")
def export_pptx_daily():
    svc = current_app.config["SVC"]
    date_str = request.args.get("date", "")
    try:
        target_date = date.fromisoformat(date_str)
    except Exception:
        target_date = date.today()
    from modules.pptx_exporter import generate_daily_deck
    try:
        path = generate_daily_deck(target_date, svc)
        return send_file(os.path.abspath(path), as_attachment=True,
                         download_name=os.path.basename(path),
                         mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    except Exception as e:
        flash(f"Daily PPTX failed: {e}", "error")
        return redirect(url_for("export.hub"))


@bp.route("/export/pptx/monthly")
def export_pptx_monthly():
    svc = current_app.config["SVC"]
    try:
        year = int(request.args.get("year", date.today().year))
        month = int(request.args.get("month", date.today().month))
    except Exception:
        year, month = date.today().year, date.today().month
    from modules.pptx_exporter import generate_monthly_bundle
    try:
        path = generate_monthly_bundle(year, month, svc)
        return send_file(os.path.abspath(path), as_attachment=True,
                         download_name=os.path.basename(path),
                         mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    except Exception as e:
        flash(f"Monthly PPTX failed: {e}", "error")
        return redirect(url_for("export.hub"))


@bp.route("/export/trades/csv")
def export_trades_csv():
    import csv
    import io
    from flask import Response

    svc = current_app.config["SVC"]
    trades = svc.read_sheet("trade_requests")
    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    schedules = {s["schedule_id"]: s for s in svc.read_sheet("schedules")}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=[
        "trade_id", "status", "submitted_at", "resolved_at",
        "requester", "requester_date", "requester_shift",
        "target", "target_date", "target_shift",
        "notes", "manager_notes",
    ])
    writer.writeheader()
    for t in sorted(trades, key=lambda x: x.get("submitted_at", ""), reverse=True):
        req_sch = schedules.get(t.get("requester_schedule_id", ""), {})
        tgt_sch = schedules.get(t.get("target_schedule_id", ""), {})
        writer.writerow({
            "trade_id":     t.get("trade_id", ""),
            "status":       t.get("status", ""),
            "submitted_at": t.get("submitted_at", ""),
            "resolved_at":  t.get("resolved_at", ""),
            "requester":    employees.get(req_sch.get("employee_id", ""), {}).get("name", ""),
            "requester_date": req_sch.get("date", ""),
            "requester_shift": templates.get(req_sch.get("shift_id", ""), {}).get("name", ""),
            "target":       employees.get(tgt_sch.get("employee_id", ""), {}).get("name", ""),
            "target_date":  tgt_sch.get("date", ""),
            "target_shift": templates.get(tgt_sch.get("shift_id", ""), {}).get("name", ""),
            "notes":        t.get("notes", ""),
            "manager_notes": t.get("manager_notes", ""),
        })

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=trade_history.csv"},
    )
