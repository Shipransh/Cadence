import os
from datetime import date, datetime, timedelta

from icalendar import Calendar, Event
from utils.paths import exports_path


def export_employee_ical(employee_id: str, svc, weeks_ahead: int = 4) -> str:
    os.makedirs(exports_path(), exist_ok=True)
    today = date.today()
    cutoff = today + timedelta(weeks=weeks_ahead)
    team_name = svc.get_config("team_name", "My Team")
    manager_contact = svc.get_config("manager_contact", "")

    emp_rows = svc.find_rows("employees", {"id": employee_id})
    emp_name = emp_rows[0]["name"] if emp_rows else employee_id

    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    schedules = [
        s for s in svc.find_rows("schedules", {"employee_id": employee_id})
        if s.get("status") in ("published", "draft")
    ]

    cal = Calendar()
    cal.add("prodid", f"-//Shift Scheduler//{team_name}//EN")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("x-wr-calname", f"{emp_name} – {team_name} Shifts")

    for s in schedules:
        try:
            shift_date = date.fromisoformat(s["date"])
            if not (today <= shift_date <= cutoff):
                continue
            tmpl = templates.get(s["shift_id"], {})
            start_t = tmpl.get("start_time") or s.get("override_start") or "08:00"
            end_t = tmpl.get("end_time") or s.get("override_end") or "16:00"

            def parse_time(t):
                h, m = t.split(":")
                return int(h), int(m)

            sh, sm = parse_time(start_t)
            eh, em = parse_time(end_t)
            dt_start = datetime(shift_date.year, shift_date.month, shift_date.day, sh, sm)
            dt_end = datetime(shift_date.year, shift_date.month, shift_date.day, eh, em)
            if dt_end <= dt_start:  # overnight
                dt_end = dt_end + timedelta(days=1)

            event = Event()
            event.add("uid", f"{s['schedule_id']}@shift-scheduler")
            event.add("summary", tmpl.get("name") or s["shift_id"])
            event.add("dtstart", dt_start)
            event.add("dtend", dt_end)
            desc_parts = [f"Team: {team_name}", f"Shift: {s['shift_id']}"]
            if manager_contact:
                desc_parts.append(f"Contact: {manager_contact}")
            event.add("description", "\n".join(desc_parts))
            event.add("status", "CONFIRMED")
            cal.add_component(event)
        except Exception:
            pass

    safe_id = employee_id.replace("/", "_").replace("\\", "_")
    path = exports_path(f"ical_{safe_id}.ics")
    with open(path, "wb") as f:
        f.write(cal.to_ical())

    svc.update_row("employees", "id", employee_id, {"ical_stale": "FALSE"})
    return path
