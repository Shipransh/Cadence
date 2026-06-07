from datetime import date, timedelta

_WEIGHT_KEYS = {
    "weekend":       "equity_weight_weekend",
    "holiday":       "equity_weight_holiday",
    "early-morning": "equity_weight_early_morning",
    "night":         "equity_weight_night",
    "overnight":     "equity_weight_overnight",
}


def _weight(shift_type: str, svc) -> float:
    key = _WEIGHT_KEYS.get(shift_type, "")
    return float(svc.get_config(key, "1.0")) if key else 1.0


def equity_score(employee_id: str, shift_type: str, svc) -> float:
    rolling_weeks = int(svc.get_config("equity_rolling_weeks", "13"))
    cutoff = date.today() - timedelta(weeks=rolling_weeks)

    active_ids = {e["id"] for e in svc.read_sheet("employees") if e.get("active") == "TRUE"}
    n = len(active_ids)
    if n == 0:
        return 1.0

    ledger = [
        r for r in svc.read_sheet("equity_ledger")
        if r.get("shift_type") == shift_type
    ]

    def _total(eid):
        t = 0.0
        for r in ledger:
            if r.get("employee_id") != eid:
                continue
            try:
                if date.fromisoformat(r["week_start"]) >= cutoff:
                    t += float(r.get("weighted_count", 0))
            except Exception:
                pass
        return t

    personal = _total(employee_id)
    team_avg = sum(_total(eid) for eid in active_ids) / n
    return (personal / team_avg) if team_avg > 0 else 1.0


def update_ledger_for_week(week_start: date, svc) -> None:
    week_end = week_start + timedelta(days=7)
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    holidays_set = {h["date"] for h in svc.read_sheet("holidays") if h.get("type") == "public"}

    counts: dict = {}
    for s in svc.read_sheet("schedules"):
        if s.get("status") != "published":
            continue
        try:
            d = date.fromisoformat(s["date"])
            if not (week_start <= d < week_end):
                continue
        except Exception:
            continue

        tmpl = templates.get(s["shift_id"], {})
        base_type = tmpl.get("shift_type", "normal")
        eid = s["employee_id"]

        type_tags = {base_type}
        if d.weekday() >= 5:
            type_tags.add("weekend")
        if s["date"] in holidays_set:
            type_tags.add("holiday")

        for t in type_tags:
            counts[(eid, t)] = counts.get((eid, t), 0) + 1

    # Remove old entries for this week then write fresh ones
    for r in svc.find_rows("equity_ledger", {"week_start": week_start.isoformat()}):
        svc.delete_row("equity_ledger", "entry_id", r["entry_id"])

    for (eid, stype), cnt in counts.items():
        w = _weight(stype, svc)
        svc.append_row("equity_ledger", {
            "employee_id":    eid,
            "week_start":     week_start.isoformat(),
            "shift_type":     stype,
            "count":          str(cnt),
            "weight":         str(w),
            "weighted_count": str(cnt * w),
        })


def update_ledger_for_trade(requester_id: str, target_id: str,
                             old_type: str, new_type: str,
                             week_start: date, svc) -> None:
    if old_type == new_type:
        return
    for eid, lose, gain in [(requester_id, old_type, new_type), (target_id, new_type, old_type)]:
        for stype, delta in [(lose, -1), (gain, 1)]:
            w = _weight(stype, svc)
            svc.append_row("equity_ledger", {
                "employee_id":    eid,
                "week_start":     week_start.isoformat(),
                "shift_type":     stype,
                "count":          str(delta),
                "weight":         str(w),
                "weighted_count": str(delta * w),
            })


def annual_holiday_preassign(year: int, svc) -> dict:
    holidays = sorted(
        [h for h in svc.read_sheet("holidays")
         if h.get("type") == "public" and h.get("date", "").startswith(str(year))],
        key=lambda h: h["date"],
    )
    active = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    if not active or not holidays:
        return {}

    ranked = sorted(active, key=lambda e: equity_score(e["id"], "holiday", svc))
    return {h["holiday_id"]: ranked[i % len(ranked)]["id"] for i, h in enumerate(holidays)}
