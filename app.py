from datetime import timedelta

from flask import Flask, redirect, session, url_for, request
from flask_cors import CORS


def create_app():
    app = Flask(__name__)
    app.secret_key = "shift-scheduler-local-key-change-me"
    app.permanent_session_lifetime = timedelta(hours=12)
    CORS(app)

    from modules.excel_service import ExcelService
    from modules.recovery import run_on_startup
    from modules.trade_manager import expire_stale_trades
    from modules.auth import ensure_default_passwords

    from utils.paths import data_path
    svc = ExcelService(data_path())
    svc.initialize_workbook()
    run_on_startup(svc)
    expire_stale_trades(svc)
    ensure_default_passwords(svc)
    app.config["SVC"] = svc

    # ── Auth gates ───────────────────────────────────────────────────────
    MANAGER_PREFIXES  = ("/manager", "/schedule", "/trades", "/oncall", "/export",
                         "/employees", "/skills", "/availability", "/pto", "/holidays",
                         "/shift-templates", "/reports", "/config", "/backups", "/help",
                         "/api/schedule/move", "/api/whatif")
    PLANNER_PREFIXES  = ("/planning",)
    ADMIN_PREFIXES    = ("/admin",)
    PUBLIC_PREFIXES   = ("/", "/portal", "/setup", "/static", "/login", "/logout",
                         "/api/employee/events", "/api/schedule/events", "/api/trades/pending",
                         "/api/dashboard/stats")

    @app.before_request
    def auth_gate():
        path = request.path

        # Always allow public paths
        for p in PUBLIC_PREFIXES:
            if path == p or (p not in ("/",) and path.startswith(p)):
                return

        # Setup gate for non-public paths
        if svc.get_config("setup_complete") != "TRUE":
            if not path.startswith("/setup"):
                return redirect(url_for("setup.wizard"))

        role = session.get("role", "")

        # Admin paths
        for p in ADMIN_PREFIXES:
            if path.startswith(p):
                if role != "admin":
                    return redirect(url_for("auth.login_page", role="admin",
                                            next=path))
                return

        # Planner paths
        for p in PLANNER_PREFIXES:
            if path.startswith(p):
                if role not in ("planner", "manager", "admin"):
                    return redirect(url_for("auth.login_page", role="planner",
                                            next=path))
                return

        # Manager paths
        for p in MANAGER_PREFIXES:
            if path.startswith(p):
                if role not in ("manager", "admin"):
                    return redirect(url_for("auth.login_page", role="manager",
                                            next=path))
                return

    # ── Context processor ────────────────────────────────────────────────
    @app.context_processor
    def inject_globals():
        pending_trades  = len(svc.find_rows("trade_requests", {"status": "pending_approval"}))
        pending_backups = len(svc.find_rows("shift_backups",  {"status": "volunteered"}))
        return {
            "team_name":       svc.get_config("team_name", "My Team"),
            "current_path":    request.path,
            "pending_trades":  pending_trades,
            "pending_backups": pending_backups,
            "current_role":    session.get("role", ""),
        }

    # ── Blueprints ───────────────────────────────────────────────────────
    from routes.auth_routes import bp as auth_bp
    from routes.setup_routes import bp as setup_bp
    from routes.config_routes import bp as config_bp
    from routes.employee_routes import bp as employee_bp
    from routes.skill_routes import bp as skill_bp
    from routes.shift_template_routes import bp as shift_bp
    from routes.holiday_routes import bp as holiday_bp
    from routes.pto_routes import bp as pto_bp
    from routes.availability_routes import bp as availability_bp
    from routes.dashboard_routes import bp as dashboard_bp
    from routes.team_routes import bp as team_bp
    from routes.backup_routes import bp as backup_bp
    from routes.help_routes import bp as help_bp
    from routes.schedule_routes import bp as schedule_bp
    from routes.api_routes import bp as api_bp
    from routes.trade_routes import bp as trade_bp
    from routes.oncall_routes import bp as oncall_bp
    from routes.export_routes import bp as export_bp
    from routes.report_routes import bp as report_bp
    from routes.portal_routes import bp as portal_bp
    from routes.planning_routes import bp as planning_bp

    for blueprint in (
        auth_bp, setup_bp, config_bp, employee_bp, skill_bp,
        shift_bp, holiday_bp, pto_bp, availability_bp, dashboard_bp,
        team_bp, backup_bp, help_bp, schedule_bp, api_bp, trade_bp,
        oncall_bp, export_bp, report_bp, portal_bp, planning_bp,
    ):
        app.register_blueprint(blueprint)

    @app.route("/dashboard")
    def old_dashboard():
        return redirect(url_for("dashboard.index"))

    return app
