import json
import logging

logger = logging.getLogger(__name__)


def run_on_startup(svc) -> None:
    """Scan audit_log for interrupted transactions and replay or complete them."""
    applying = svc.find_rows("audit_log", {"action_status": "applying"})
    for log_row in applying:
        log_id = log_row.get("log_id", "")
        action = log_row.get("action", "")
        entity_type = log_row.get("entity_type", "")

        try:
            new_value = json.loads(log_row.get("new_value") or "{}")
            old_value = json.loads(log_row.get("old_value") or "{}")
        except (json.JSONDecodeError, TypeError):
            logger.warning("Recovery: unparseable values for log %s — skipping", log_id)
            continue

        if action == "trade_approved" and entity_type == "trade":
            _recover_trade(svc, log_id, new_value)
        elif action in ("schedule_published", "schedule_generated"):
            # Schedule rows are already written if we got past the begin_transaction;
            # just stamp complete.
            svc.complete_transaction(log_id)
            logger.info("Recovery: completed log %s (%s)", log_id, action)
        else:
            # Unknown action — flag for manual review rather than silently ignoring
            svc.update_row("audit_log", "log_id", log_id, {"action_status": "needs_review"})
            logger.warning(
                "Recovery: unknown applying action '%s' for log %s — flagged needs_review",
                action, log_id,
            )


def _recover_trade(svc, log_id: str, new_value: dict) -> None:
    """Re-apply swap or complete if already applied."""
    for schedule_id, updates in new_value.items():
        rows = svc.find_rows("schedules", {"schedule_id": schedule_id})
        if not rows:
            continue
        current = rows[0]
        expected = updates.get("employee_id", "")
        if str(current.get("employee_id", "")) != str(expected):
            svc.update_row("schedules", "schedule_id", schedule_id, updates)
            logger.info("Recovery: re-applied trade swap for schedule %s", schedule_id)

    svc.complete_transaction(log_id)
    logger.info("Recovery: completed trade log %s", log_id)
