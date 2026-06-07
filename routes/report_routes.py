from datetime import date, timedelta

from flask import Blueprint, current_app, render_template, request

bp = Blueprint("reports", __name__)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


@bp.route("/reports/equity")
def equity():
    svc = current_app.config["SVC"]
    rolling = int(svc.get_config("equity_rolling_weeks", "13"))
    cutoff = date.today() - timedelta(weeks=rolling)

    active = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    ledger = svc.read_sheet("equity_ledger")

    shift_types = ["normal", "early-morning", "night", "overnight", "weekend", "holiday"]

    def _total(eid, stype):
        return sum(
            float(r.get("weighted_count", 0))
            for r in ledger
            if r.get("employee_id") == eid and r.get("shift_type") == stype
            and _safe_date(r.get("week_start", "")) >= cutoff
        )

    def _safe_date(s):
        try:
            return date.fromisoformat(s)
        except Exception:
            return date(2000, 1, 1)

    rows = []
    for emp in sorted(active, key=lambda e: e.get("name", "")):
        row = {"id": emp["id"], "name": emp.get("name", emp["id"])}
        for st in shift_types:
            row[st] = round(_total(emp["id"], st), 2)
        row["total"] = round(sum(row[st] for st in shift_types), 2)
        rows.append(row)

    return render_template("reports_equity.html", rows=rows, shift_types=shift_types, rolling=rolling)


@bp.route("/reports/fatigue")
def fatigue():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    prev_week = week_start - timedelta(weeks=1)
    next_week = week_start + timedelta(weeks=1)

    active = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]
    from modules.fatigue_scorer import score_employee_week

    results = []
    for emp in sorted(active, key=lambda e: e.get("name", "")):
        flags = score_employee_week(emp["id"], week_start, svc)
        errors = [f for f in flags if f["severity"] == "error"]
        warnings = [f for f in flags if f["severity"] == "warning"]
        results.append({
            "id": emp["id"],
            "name": emp.get("name", emp["id"]),
            "flags": flags,
            "error_count": len(errors),
            "warning_count": len(warnings),
        })

    results.sort(key=lambda r: (-r["error_count"], -r["warning_count"]))

    return render_template("reports_fatigue.html",
                           results=results,
                           week_start=week_start.isoformat(),
                           week_label=week_start.strftime("%b %d, %Y"),
                           prev_week=prev_week.isoformat(),
                           next_week=next_week.isoformat())


@bp.route("/reports/health")
def health():
    svc = current_app.config["SVC"]
    week_str = request.args.get("week", "")
    try:
        week_start = _monday(date.fromisoformat(week_str))
    except Exception:
        week_start = _monday(date.today())

    from modules.constraint_checker import check_week_coverage
    from modules.fatigue_scorer import score_employee_week

    coverage = check_week_coverage(week_start, svc)
    active = [e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"]

    all_flags = []
    for emp in active:
        flags = score_employee_week(emp["id"], week_start, svc)
        for f in flags:
            all_flags.append({**f, "emp_name": emp.get("name", emp["id"])})

    error_flags = [f for f in all_flags if f["severity"] == "error"]
    warning_flags = [f for f in all_flags if f["severity"] == "warning"]

    pending_trades = len(svc.find_rows("trade_requests", {"status": "pending_approval"}))
    pending_pto = len(svc.find_rows("pto_requests", {"status": "pending"}))

    ot_threshold = float(svc.get_config("ot_threshold_weekly", "40"))
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    week_end = week_start + timedelta(days=7)

    ot_risks = []
    for emp in active:
        total = 0.0
        for s in svc.find_rows("schedules", {"employee_id": emp["id"]}):
            if s.get("status") not in ("published", "draft"):
                continue
            try:
                d = date.fromisoformat(s["date"])
                if week_start <= d < week_end:
                    t2 = templates.get(s["shift_id"], {})
                    def h(t):
                        try:
                            a, b = t.split(":")
                            return int(a) + int(b) / 60
                        except Exception:
                            return 0.0
                    s_h = h(t2.get("start_time", "08:00"))
                    e_h = h(t2.get("end_time", "16:00"))
                    dur = (e_h - s_h) if e_h >= s_h else (24 + e_h - s_h)
                    total += dur
            except Exception:
                pass
        pct = (total / ot_threshold * 100) if ot_threshold > 0 else 0
        if pct >= 90:
            ot_risks.append({
                "name": emp.get("name", emp["id"]),
                "hours": round(total, 1),
                "pct": round(pct, 0),
            })

    checklist = [
        {"label": "Coverage gaps", "ok": coverage["total_gaps"] == 0,
         "detail": f"{coverage['total_gaps']} slot(s) understaffed"},
        {"label": "Fatigue errors", "ok": len(error_flags) == 0,
         "detail": f"{len(error_flags)} hard violation(s)"},
        {"label": "Fatigue warnings", "ok": len(warning_flags) == 0,
         "detail": f"{len(warning_flags)} warning(s)"},
        {"label": "Pending trades", "ok": pending_trades == 0,
         "detail": f"{pending_trades} awaiting approval"},
        {"label": "Pending PTO", "ok": pending_pto == 0,
         "detail": f"{pending_pto} awaiting review"},
        {"label": "OT risks", "ok": len(ot_risks) == 0,
         "detail": f"{len(ot_risks)} employee(s) near/over threshold"},
    ]

    return render_template("reports_health.html",
                           week_start=week_start.isoformat(),
                           week_label=week_start.strftime("%b %d, %Y"),
                           checklist=checklist,
                           coverage=coverage,
                           error_flags=error_flags,
                           warning_flags=warning_flags,
                           ot_risks=ot_risks,
                           pending_trades=pending_trades,
                           pending_pto=pending_pto)
