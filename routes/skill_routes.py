from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

bp = Blueprint("skills", __name__)

CATEGORIES = ["Certification", "Equipment", "Role Access", "Other"]


@bp.route("/skills", methods=["GET"])
def list_skills():
    svc = current_app.config["SVC"]
    skills = svc.read_sheet("skills")
    return render_template("skills.html", skills=skills, categories=CATEGORIES)


@bp.route("/skills", methods=["POST"])
def create_skill():
    svc = current_app.config["SVC"]
    name = request.form.get("skill_name", "").strip()
    if not name:
        flash("Skill name is required.", "error")
        return redirect(url_for("skills.list_skills"))

    svc.append_row("skills", {
        "skill_name":  name,
        "category":    request.form.get("category", "Other"),
        "description": request.form.get("description", ""),
        "expires":     "TRUE" if request.form.get("expires") else "FALSE",
    })
    flash(f"Skill '{name}' added.", "success")
    return redirect(url_for("skills.list_skills"))


@bp.route("/skills/<skill_id>/delete", methods=["POST"])
def delete_skill(skill_id):
    svc = current_app.config["SVC"]
    # Remove all employee associations first
    svc.delete_where("employee_skills", {"skill_id": skill_id})
    svc.delete_row("skills", "skill_id", skill_id)
    flash("Skill deleted.", "success")
    return redirect(url_for("skills.list_skills"))
