from datetime import date, datetime, timedelta

from modules.constraint_checker import check_trade_constraints
from modules.equity_tracker import update_ledger_for_trade


def initiate_trade(requester_schedule_id: str, target_schedule_id: str, svc) -> dict:
    result = check_trade_constraints(requester_schedule_id, target_schedule_id, svc)
    if not result["skills_ok"]:
        return {"ok": False, "error": "Skills check failed", "violations": result["violations"]}

    trade_id = svc.append_row("trade_requests", {
        "requester_schedule_id": requester_schedule_id,
        "target_schedule_id":    target_schedule_id,
        "status":                "pending_acceptance",
        "submitted_at":          datetime.utcnow().isoformat(timespec="seconds"),
        "peer_responded_at":     "",
        "resolved_at":           "",
        "notes":                 "",
        "manager_notes":         "",
    })
    return {"ok": True, "trade_id": trade_id}


def peer_accept(trade_id: str, employee_id: str, svc) -> dict:
    rows = svc.find_rows("trade_requests", {"trade_id": trade_id})
    if not rows:
        return {"ok": False, "error": "Trade not found"}
    trade = rows[0]
    if trade["status"] != "pending_acceptance":
        return {"ok": False, "error": f"Trade is {trade['status']}, not pending_acceptance"}

    # Verify the responding employee owns the target schedule
    tgt_rows = svc.find_rows("schedules", {"schedule_id": trade["target_schedule_id"]})
    if not tgt_rows or tgt_rows[0]["employee_id"] != employee_id:
        return {"ok": False, "error": "You are not the target of this trade"}

    result = check_trade_constraints(trade["requester_schedule_id"], trade["target_schedule_id"], svc)
    svc.update_row("trade_requests", "trade_id", trade_id, {
        "status":            "pending_approval",
        "peer_responded_at": datetime.utcnow().isoformat(timespec="seconds"),
    })
    return {"ok": True, "warnings": result.get("warnings", [])}


def peer_decline(trade_id: str, employee_id: str, svc) -> dict:
    svc.update_row("trade_requests", "trade_id", trade_id, {
        "status":            "declined_peer",
        "peer_responded_at": datetime.utcnow().isoformat(timespec="seconds"),
    })
    return {"ok": True}


def manager_reject(trade_id: str, manager_name: str, notes: str, svc) -> dict:
    svc.update_row("trade_requests", "trade_id", trade_id, {
        "status":       "declined_manager",
        "resolved_at":  datetime.utcnow().isoformat(timespec="seconds"),
        "manager_notes": notes,
    })
    return {"ok": True}


def approve_trade(trade_id: str, manager_name: str, svc) -> dict:
    rows = svc.find_rows("trade_requests", {"trade_id": trade_id})
    if not rows:
        return {"ok": False, "error": "Trade not found"}
    trade = rows[0]

    req_sch_rows = svc.find_rows("schedules", {"schedule_id": trade["requester_schedule_id"]})
    tgt_sch_rows = svc.find_rows("schedules", {"schedule_id": trade["target_schedule_id"]})
    if not req_sch_rows or not tgt_sch_rows:
        return {"ok": False, "error": "Schedule rows not found"}

    req_sch, tgt_sch = req_sch_rows[0], tgt_sch_rows[0]
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    req_tmpl = templates.get(req_sch["shift_id"], {})
    tgt_tmpl = templates.get(tgt_sch["shift_id"], {})

    # Step 1 — snapshot
    old_value = {
        req_sch["schedule_id"]: {"employee_id": req_sch["employee_id"]},
        tgt_sch["schedule_id"]: {"employee_id": tgt_sch["employee_id"]},
    }
    new_value = {
        req_sch["schedule_id"]: {"employee_id": tgt_sch["employee_id"]},
        tgt_sch["schedule_id"]: {"employee_id": req_sch["employee_id"]},
    }

    # Step 2 — begin transaction
    log_id = svc.begin_transaction(
        action="trade_approved",
        entity_type="trade",
        entity_id=trade_id,
        old_value=old_value,
        new_value=new_value,
        user=manager_name,
    )

    now = datetime.utcnow().isoformat(timespec="seconds")

    # Step 3 — swap employee_ids
    svc.update_row("schedules", "schedule_id", req_sch["schedule_id"], {
        "employee_id": tgt_sch["employee_id"],
        "status":      "traded",
        "modified_at": now,
    })
    svc.update_row("schedules", "schedule_id", tgt_sch["schedule_id"], {
        "employee_id": req_sch["employee_id"],
        "status":      "traded",
        "modified_at": now,
    })

    # Step 4 — update trade record
    svc.update_row("trade_requests", "trade_id", trade_id, {
        "status":       "approved",
        "resolved_at":  now,
        "manager_notes": manager_name,
    })

    # Step 5 — equity ledger update if shift types differ
    try:
        req_date = date.fromisoformat(req_sch["date"])
        week_start = req_date - timedelta(days=req_date.weekday())
        old_type = req_tmpl.get("shift_type", "normal")
        new_type = tgt_tmpl.get("shift_type", "normal")
        update_ledger_for_trade(
            req_sch["employee_id"], tgt_sch["employee_id"],
            old_type, new_type,
            week_start, svc,
        )
    except Exception:
        pass

    # Step 6 — complete transaction
    svc.complete_transaction(log_id)

    # Mark iCal stale
    for eid in (req_sch["employee_id"], tgt_sch["employee_id"]):
        svc.update_row("employees", "id", eid, {"ical_stale": "TRUE"})

    return {"ok": True}


def expire_stale_trades(svc, hours: int = 48) -> int:
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    count = 0
    for trade in svc.read_sheet("trade_requests"):
        if trade.get("status") not in ("pending_acceptance", "proposed"):
            continue
        try:
            submitted = datetime.fromisoformat(trade["submitted_at"])
            if submitted < cutoff:
                svc.update_row("trade_requests", "trade_id", trade["trade_id"], {
                    "status": "expired",
                    "resolved_at": datetime.utcnow().isoformat(timespec="seconds"),
                })
                count += 1
        except Exception:
            pass
    return count
