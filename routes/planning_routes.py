from flask import Blueprint, current_app, render_template, request, jsonify

bp = Blueprint("planning", __name__)


def _float(val, default):
    try:
        return float(val)
    except Exception:
        return default


@bp.route("/planning")
def index():
    svc = current_app.config["SVC"]

    # Read params from query string (form submission via GET)
    attrition = _float(request.args.get("attrition", ""), 15.0)
    pto       = _float(request.args.get("pto",       ""), 10.0)
    coverage  = _float(request.args.get("coverage",  ""), 100.0)
    work_days = _float(request.args.get("work_days", ""), 5.0)
    weeks_cov = int(request.args.get("weeks_cov",    4))

    from modules.planner import (
        headcount_plan,
        coverage_analysis,
        skills_gap,
        holiday_impact,
        generate_recommendations,
    )

    plan     = headcount_plan(svc, attrition, pto, coverage, work_days)
    coverage_data = coverage_analysis(svc, min(weeks_cov, 8))
    skills   = skills_gap(svc)
    holidays = holiday_impact(svc, months_ahead=6)
    recs     = generate_recommendations(svc, plan, skills, holidays)

    return render_template(
        "planning.html",
        plan=plan,
        coverage_data=coverage_data,
        skills=skills,
        holidays=holidays,
        recs=recs,
        # form values
        attrition=attrition,
        pto=pto,
        coverage=coverage,
        work_days=work_days,
        weeks_cov=weeks_cov,
    )


@bp.route("/planning/api/headcount")
def api_headcount():
    """AJAX endpoint for the headcount slider simulation."""
    svc       = current_app.config["SVC"]
    attrition = _float(request.args.get("attrition", ""), 15.0)
    pto       = _float(request.args.get("pto",       ""), 10.0)
    coverage  = _float(request.args.get("coverage",  ""), 100.0)
    work_days = _float(request.args.get("work_days", ""), 5.0)

    from modules.planner import headcount_plan
    plan = headcount_plan(svc, attrition, pto, coverage, work_days)
    return jsonify(plan)
