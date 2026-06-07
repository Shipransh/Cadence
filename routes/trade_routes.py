from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("trades", __name__)


@bp.route("/trades")
def list_trades():
    svc = current_app.config["SVC"]
    trades = svc.read_sheet("trade_requests")
    trades.sort(key=lambda t: t.get("submitted_at", ""), reverse=True)

    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    schedules = {s["schedule_id"]: s for s in svc.read_sheet("schedules")}

    def _enrich(trade):
        req_sch = schedules.get(trade.get("requester_schedule_id", ""), {})
        tgt_sch = schedules.get(trade.get("target_schedule_id", ""), {})
        return {
            **trade,
            "requester_name": employees.get(req_sch.get("employee_id", ""), {}).get("name", "?"),
            "target_name":    employees.get(tgt_sch.get("employee_id", ""), {}).get("name", "?"),
            "req_date":       req_sch.get("date", ""),
            "tgt_date":       tgt_sch.get("date", ""),
            "req_shift_name": templates.get(req_sch.get("shift_id", ""), {}).get("name", "?"),
            "tgt_shift_name": templates.get(tgt_sch.get("shift_id", ""), {}).get("name", "?"),
        }

    pending = [_enrich(t) for t in trades if t.get("status") in ("pending_approval", "pending_acceptance")]
    history = [_enrich(t) for t in trades if t.get("status") not in ("pending_approval", "pending_acceptance")]

    return render_template("trades.html", pending=pending, history=history[:50])


@bp.route("/trades/initiate", methods=["POST"])
def initiate():
    svc = current_app.config["SVC"]
    req_id = request.form.get("requester_schedule_id", "")
    tgt_id = request.form.get("target_schedule_id", "")

    if not req_id or not tgt_id:
        flash("Both schedule IDs are required.", "error")
        return redirect(url_for("trades.list_trades"))

    from modules.trade_manager import initiate_trade
    result = initiate_trade(req_id, tgt_id, svc)
    if result["ok"]:
        flash(f"Trade request {result['trade_id']} submitted.", "success")
    else:
        flash(f"Trade rejected: {result.get('error', 'Unknown error')}", "error")
    return redirect(url_for("trades.list_trades"))


@bp.route("/trades/<trade_id>/approve", methods=["POST"])
def approve(trade_id):
    svc = current_app.config["SVC"]
    manager = request.form.get("manager_name", "Manager")
    from modules.trade_manager import approve_trade
    result = approve_trade(trade_id, manager, svc)
    if result["ok"]:
        flash("Trade approved and schedule updated.", "success")
    else:
        flash(f"Approval failed: {result.get('error', '')}", "error")
    return redirect(url_for("trades.list_trades"))


@bp.route("/trades/<trade_id>/reject", methods=["POST"])
def reject(trade_id):
    svc = current_app.config["SVC"]
    notes = request.form.get("notes", "")
    manager = request.form.get("manager_name", "Manager")
    from modules.trade_manager import manager_reject
    manager_reject(trade_id, manager, notes, svc)
    flash("Trade request rejected.", "success")
    return redirect(url_for("trades.list_trades"))


@bp.route("/trades/<trade_id>/accept", methods=["POST"])
def accept(trade_id):
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    from modules.trade_manager import peer_accept
    result = peer_accept(trade_id, employee_id, svc)
    if result["ok"]:
        flash("Trade accepted — awaiting manager approval.", "success")
    else:
        flash(f"Could not accept: {result.get('error', '')}", "error")
    return redirect(url_for("portal.portal_home") if "/portal" in request.referrer else url_for("trades.list_trades"))


@bp.route("/trades/<trade_id>/decline", methods=["POST"])
def decline(trade_id):
    svc = current_app.config["SVC"]
    employee_id = request.form.get("employee_id", "")
    from modules.trade_manager import peer_decline
    peer_decline(trade_id, employee_id, svc)
    flash("Trade request declined.", "success")
    return redirect(url_for("trades.list_trades"))
