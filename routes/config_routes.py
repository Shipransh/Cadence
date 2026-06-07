from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("config_bp", __name__)

_READONLY_AFTER_SETUP = {
    "setup_complete", "employee_id_source_column",
    "employee_id_fallback_prefix", "roster_id_description", "roster_column_mapping",
}

_CATEGORY_ORDER = ["scheduling", "compliance", "equity", "fatigue"]


@bp.route("/config", methods=["GET"])
def config_page():
    svc = current_app.config["SVC"]
    all_rows = svc.read_sheet("config")
    setup_done = svc.get_config("setup_complete") == "TRUE"

    grouped = {cat: [] for cat in _CATEGORY_ORDER}
    for row in all_rows:
        cat = row.get("category", "scheduling")
        if cat not in grouped:
            grouped[cat] = []
        grouped[cat].append(row)

    return render_template(
        "config.html",
        grouped=grouped,
        category_order=_CATEGORY_ORDER,
        readonly_keys=_READONLY_AFTER_SETUP if setup_done else set(),
    )


@bp.route("/config", methods=["POST"])
def save_config():
    svc = current_app.config["SVC"]
    setup_done = svc.get_config("setup_complete") == "TRUE"

    all_rows = svc.read_sheet("config")
    for row in all_rows:
        key = row["key"]
        if setup_done and key in _READONLY_AFTER_SETUP:
            continue
        if key in request.form:
            svc.set_config(key, request.form[key].strip())

    flash("Configuration saved.", "success")
    return redirect(url_for("config_bp.config_page"))
