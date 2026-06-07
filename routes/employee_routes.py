import io
import json
import uuid

import pandas as pd
from flask import (
    Blueprint, current_app, flash, jsonify,
    redirect, render_template, request, url_for,
)

bp = Blueprint("employees", __name__)

# Shared import session store
_sessions: dict = {}


# ──────────────────────────────────────────────
# Import routes (must be declared before /<id>)
# ──────────────────────────────────────────────

@bp.route("/employees/import", methods=["GET"])
def import_page():
    svc = current_app.config["SVC"]
    saved_mapping = {}
    raw = svc.get_config("roster_column_mapping", "")
    if raw:
        try:
            saved_mapping = json.loads(raw)
        except json.JSONDecodeError:
            pass
    return render_template("employee_import.html", saved_mapping=saved_mapping)


@bp.route("/employees/import/upload", methods=["POST"])
def import_upload():
    if "file" not in request.files or not request.files["file"].filename:
        return jsonify({"error": "No file provided"}), 400
    f = request.files["file"]
    name = f.filename.lower()
    try:
        if name.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(f.read()))
        elif name.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(f.read()))
        else:
            return jsonify({"error": "Only .xlsx and .csv are supported"}), 400
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400

    df = df.fillna("").astype(str)
    token = str(uuid.uuid4())
    _sessions[token] = {"rows": df.to_dict(orient="records"), "columns": list(df.columns)}

    svc = current_app.config["SVC"]
    saved_mapping = {}
    raw = svc.get_config("roster_column_mapping", "")
    if raw:
        try:
            saved_mapping = json.loads(raw)
        except json.JSONDecodeError:
            pass

    return jsonify({
        "token": token,
        "columns": list(df.columns),
        "row_count": len(df),
        "preview": df.head(3).to_dict(orient="records"),
        "saved_mapping": saved_mapping,
    })


@bp.route("/employees/import/preview", methods=["POST"])
def import_preview():
    body = request.get_json(force=True) or {}
    token = body.get("token", "")
    mapping = body.get("mapping", {})
    id_mode = body.get("id_mode", "column")
    fallback_prefix = body.get("fallback_prefix", "")

    session = _sessions.get(token)
    if not session:
        return jsonify({"error": "Upload session expired — please re-upload"}), 400

    svc = current_app.config["SVC"]
    existing_ids = {r["id"] for r in svc.read_sheet("employees")}
    rows = session["rows"]
    errors, warnings = [], []
    to_insert, to_update, skipped_count = 0, 0, 0

    for i, src in enumerate(rows, start=2):
        if id_mode == "generate":
            emp_id = f"{fallback_prefix}{i - 1}"
        else:
            id_col = mapping.get("id", "")
            emp_id = str(src.get(id_col, "")).strip() if id_col else ""

        if not emp_id:
            errors.append({"row": i, "field": "id", "message": "Blank ID — row will be skipped"})
            skipped_count += 1
            continue

        name_col = mapping.get("name", "")
        name = str(src.get(name_col, "")).strip() if name_col else ""
        if not name:
            errors.append({"row": i, "field": "name", "message": "Blank name — row will be skipped"})
            skipped_count += 1
            continue

        mh_col = mapping.get("max_hours_week", "")
        mh = str(src.get(mh_col, "")).strip() if mh_col else ""
        if mh:
            try:
                if float(mh) <= 0:
                    raise ValueError
            except ValueError:
                warnings.append({"row": i, "field": "max_hours_week",
                                  "message": f"Invalid value '{mh}' — defaulting to 40"})

        et_col = mapping.get("employment_type", "")
        et = str(src.get(et_col, "")).strip().lower() if et_col else ""
        if et and et not in ("full-time", "part-time", "contractor"):
            warnings.append({"row": i, "field": "employment_type",
                              "message": f"'{et}' not recognised — defaulting to full-time"})

        if emp_id in existing_ids:
            to_update += 1
        else:
            to_insert += 1

    return jsonify({
        "total_rows": len(rows),
        "to_insert": to_insert,
        "to_update": to_update,
        "skipped": skipped_count,
        "errors": errors,
        "warnings": warnings,
    })


@bp.route("/employees/import/confirm", methods=["POST"])
def import_confirm():
    body = request.get_json(force=True) or {}
    token = body.get("token", "")
    mapping = body.get("mapping", {})
    id_mode = body.get("id_mode", "column")
    fallback_prefix = body.get("fallback_prefix", "")
    deactivate_missing = body.get("deactivate_missing", False)

    session = _sessions.get(token)
    if not session:
        return jsonify({"error": "Upload session expired — please re-upload"}), 400

    svc = current_app.config["SVC"]
    rows = session["rows"]
    existing = {r["id"]: r for r in svc.read_sheet("employees")}

    log_id = svc.begin_transaction(
        action="roster_import", entity_type="employees",
        entity_id="bulk", old_value={}, new_value={"count": len(rows)},
        user="Manager",
    )

    imported_ids = set()
    imported = 0
    for i, src in enumerate(rows, start=2):
        if id_mode == "generate":
            emp_id = f"{fallback_prefix}{i - 1}"
        else:
            id_col = mapping.get("id", "")
            emp_id = str(src.get(id_col, "")).strip() if id_col else ""

        if not emp_id:
            continue

        name_col = mapping.get("name", "")
        name = str(src.get(name_col, "")).strip() if name_col else ""
        if not name:
            continue

        def _get(field):
            col = mapping.get(field, "")
            return str(src.get(col, "")).strip() if col else ""

        et = _get("employment_type").lower() or "full-time"
        if et not in ("full-time", "part-time", "contractor"):
            et = "full-time"
        mh = _get("max_hours_week")
        try:
            mh = str(float(mh)) if mh and float(mh) > 0 else "40"
        except ValueError:
            mh = "40"

        record = {
            "name": name, "email": _get("email"), "role": _get("role"),
            "employment_type": et, "max_hours_week": mh,
            "min_hours_week": _get("min_hours_week") or "0",
            "hire_date": _get("hire_date"),
            "seniority_level": _get("seniority_level") or "1",
            "active": "TRUE", "ical_stale": "FALSE",
            "source_row_ref": str(i),
        }

        if emp_id in existing:
            svc.update_row("employees", "id", emp_id, record)
        else:
            record["id"] = emp_id
            svc.append_row("employees", record)

        imported_ids.add(emp_id)
        imported += 1

    if deactivate_missing:
        for eid in existing:
            if eid not in imported_ids:
                svc.update_row("employees", "id", eid, {"active": "FALSE"})

    svc.complete_transaction(log_id)
    svc.set_config("roster_column_mapping", json.dumps(mapping))
    if id_mode == "column":
        svc.set_config("employee_id_source_column", mapping.get("id", ""))
        svc.set_config("employee_id_fallback_prefix", "")
    else:
        svc.set_config("employee_id_source_column", "")
        svc.set_config("employee_id_fallback_prefix", fallback_prefix)

    _sessions.pop(token, None)
    return jsonify({"success": True, "imported": imported})


# ──────────────────────────────────────────────
# CRUD routes
# ──────────────────────────────────────────────

@bp.route("/employees", methods=["GET"])
def list_employees():
    svc = current_app.config["SVC"]
    employees = svc.read_sheet("employees")
    return render_template("employees.html", employees=employees)


@bp.route("/employees", methods=["POST"])
def create_employee():
    svc = current_app.config["SVC"]
    name = request.form.get("name", "").strip()
    if not name:
        flash("Name is required.", "error")
        return redirect(url_for("employees.list_employees"))

    emp_id = request.form.get("id", "").strip()
    if not emp_id:
        prefix = svc.get_config("employee_id_fallback_prefix", "")
        n = len(svc.read_sheet("employees")) + 1
        emp_id = f"{prefix}{n}" if prefix else str(n)

    svc.append_row("employees", {
        "id":               emp_id,
        "name":             name,
        "email":            request.form.get("email", ""),
        "role":             request.form.get("role", ""),
        "employment_type":  request.form.get("employment_type", "full-time"),
        "max_hours_week":   request.form.get("max_hours_week", "40"),
        "min_hours_week":   request.form.get("min_hours_week", "0"),
        "hire_date":        request.form.get("hire_date", ""),
        "seniority_level":  request.form.get("seniority_level", "1"),
        "active":           "TRUE",
        "ical_stale":       "FALSE",
    })
    flash(f"Employee '{name}' added.", "success")
    return redirect(url_for("employees.list_employees"))


@bp.route("/employees/<emp_id>", methods=["GET"])
def employee_detail(emp_id):
    svc = current_app.config["SVC"]
    rows = svc.find_rows("employees", {"id": emp_id})
    if not rows:
        flash("Employee not found.", "error")
        return redirect(url_for("employees.list_employees"))

    employee = rows[0]
    all_skills = svc.read_sheet("skills")
    emp_skills = svc.find_rows("employee_skills", {"employee_id": emp_id})
    assigned_skill_ids = {s["skill_id"] for s in emp_skills}

    # ── Health card data ──────────────────────────────────────────────
    from datetime import date, timedelta

    today = date.today()
    rolling_weeks = 13

    # Shift history: last 13 weeks
    week_starts = [
        (today - timedelta(weeks=rolling_weeks - 1 - i)) - timedelta(days=(today - timedelta(weeks=rolling_weeks - 1 - i)).weekday())
        for i in range(rolling_weeks)
    ]
    templates_map = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    all_schedules = [
        s for s in svc.find_rows("schedules", {"employee_id": emp_id})
        if s.get("status") in ("published", "traded")
    ]
    shift_history = []
    for ws in week_starts:
        we = ws + timedelta(days=7)
        week_scheds = [s for s in all_schedules if ws.isoformat() <= s.get("date", "") < we.isoformat()]
        types = {}
        for s in week_scheds:
            st = templates_map.get(s.get("shift_id", ""), {}).get("shift_type", "normal") or "normal"
            types[st] = types.get(st, 0) + 1
        shift_history.append({"week": ws.strftime("%b %-d"), "types": types, "count": len(week_scheds)})

    # Equity score
    from modules.equity_tracker import equity_score
    equity_data = {}
    try:
        for shift_type in ("normal", "early-morning", "night", "overnight"):
            score = equity_score(emp_id, shift_type, svc)
            equity_data[shift_type] = round(score, 2)
    except Exception:
        pass

    # Fatigue flags (current week)
    fatigue_flags = []
    try:
        from modules.fatigue_scorer import score_employee_week
        week_start_now = today - timedelta(days=today.weekday())
        fatigue_flags = score_employee_week(emp_id, week_start_now, svc)
    except Exception:
        pass

    # PTO history
    my_pto = sorted(
        svc.find_rows("pto_requests", {"employee_id": emp_id}),
        key=lambda p: p.get("submitted_at", ""),
        reverse=True,
    )

    # On-call history
    oncall_pool_rows = svc.find_rows("oncall_pool", {"employee_id": emp_id})
    oncall_in_pool = bool(oncall_pool_rows)
    oncall_weeks_served = int(oncall_pool_rows[0].get("weeks_served", 0)) if oncall_pool_rows else 0
    oncall_last_served = oncall_pool_rows[0].get("last_served_week", "") if oncall_pool_rows else ""
    oncall_as_secondary = sum(
        1 for r in svc.read_sheet("oncall_schedule")
        if r.get("secondary_id") == emp_id
    )

    return render_template(
        "employee_detail.html",
        employee=employee,
        all_skills=all_skills,
        emp_skills=emp_skills,
        assigned_skill_ids=assigned_skill_ids,
        shift_history=shift_history,
        equity_data=equity_data,
        fatigue_flags=fatigue_flags,
        my_pto=my_pto[:10],
        oncall_in_pool=oncall_in_pool,
        oncall_weeks_served=oncall_weeks_served,
        oncall_last_served=oncall_last_served,
        oncall_as_secondary=oncall_as_secondary,
    )


@bp.route("/employees/<emp_id>", methods=["POST"])
def update_employee(emp_id):
    svc = current_app.config["SVC"]
    svc.update_row("employees", "id", emp_id, {
        "name":            request.form.get("name", ""),
        "email":           request.form.get("email", ""),
        "role":            request.form.get("role", ""),
        "employment_type": request.form.get("employment_type", "full-time"),
        "max_hours_week":  request.form.get("max_hours_week", "40"),
        "min_hours_week":  request.form.get("min_hours_week", "0"),
        "hire_date":       request.form.get("hire_date", ""),
        "seniority_level": request.form.get("seniority_level", "1"),
    })
    flash("Employee updated.", "success")
    return redirect(url_for("employees.employee_detail", emp_id=emp_id))


@bp.route("/employees/<emp_id>/deactivate", methods=["POST"])
def deactivate_employee(emp_id):
    svc = current_app.config["SVC"]
    svc.update_row("employees", "id", emp_id, {"active": "FALSE"})
    flash("Employee deactivated.", "success")
    return redirect(url_for("employees.list_employees"))


@bp.route("/employees/<emp_id>/reactivate", methods=["POST"])
def reactivate_employee(emp_id):
    svc = current_app.config["SVC"]
    svc.update_row("employees", "id", emp_id, {"active": "TRUE"})
    flash("Employee reactivated.", "success")
    return redirect(url_for("employees.employee_detail", emp_id=emp_id))


@bp.route("/employees/<emp_id>/skills", methods=["POST"])
def add_skill(emp_id):
    svc = current_app.config["SVC"]
    skill_id = request.form.get("skill_id", "").strip()
    if not skill_id:
        flash("Select a skill.", "error")
        return redirect(url_for("employees.employee_detail", emp_id=emp_id))

    existing = svc.find_rows("employee_skills", {"employee_id": emp_id, "skill_id": skill_id})
    if existing:
        flash("Skill already assigned.", "warning")
        return redirect(url_for("employees.employee_detail", emp_id=emp_id))

    svc.append_row("employee_skills", {
        "employee_id":   emp_id,
        "skill_id":      skill_id,
        "acquired_date": request.form.get("acquired_date", ""),
        "expiry_date":   request.form.get("expiry_date", ""),
    })
    flash("Skill added.", "success")
    return redirect(url_for("employees.employee_detail", emp_id=emp_id))


@bp.route("/employees/<emp_id>/skills/<skill_id>/delete", methods=["POST"])
def remove_skill(emp_id, skill_id):
    svc = current_app.config["SVC"]
    svc.delete_where("employee_skills", {"employee_id": emp_id, "skill_id": skill_id})
    flash("Skill removed.", "success")
    return redirect(url_for("employees.employee_detail", emp_id=emp_id))
