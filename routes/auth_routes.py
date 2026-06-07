from flask import (Blueprint, current_app, flash, redirect,
                   render_template, request, session, url_for)

from modules.auth import verify_password, set_password, current_role, is_admin

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login_page():
    role = request.args.get("role") or request.form.get("role", "manager")
    next_url = request.args.get("next") or request.form.get("next", "/manager")

    if request.method == "POST":
        svc = current_app.config["SVC"]
        password = request.form.get("password", "")
        if verify_password(role, password, svc):
            session["role"] = role
            session.permanent = True
            return redirect(next_url)
        flash("Incorrect password.", "error")

    return render_template("login.html", role=role, next_url=next_url)


@bp.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@bp.route("/admin", methods=["GET", "POST"])
def admin_page():
    if not is_admin():
        return redirect(url_for("auth.login_page", role="admin", next="/admin"))

    svc = current_app.config["SVC"]
    saved = False

    if request.method == "POST":
        for role in ("manager", "planner", "admin"):
            new_pw = request.form.get(f"pw_{role}", "").strip()
            confirm = request.form.get(f"pw_{role}_confirm", "").strip()
            if new_pw:
                if new_pw != confirm:
                    flash(f"Passwords for {role} do not match.", "error")
                elif len(new_pw) < 6:
                    flash(f"Password for {role} must be at least 6 characters.", "error")
                else:
                    set_password(role, new_pw, svc)
                    saved = True
        if saved:
            flash("Password(s) updated.", "success")

    return render_template("admin.html")
