from datetime import date, datetime, timedelta
from math import floor


def generate_oncall_week(week_start: date, svc) -> dict:
    pool = sorted(svc.read_sheet("oncall_pool"), key=lambda r: int(r.get("queue_position", 0) or 0))
    if len(pool) < 2:
        return {"ok": False, "error": "On-call pool needs at least 2 members"}

    avail_map = {
        r["employee_id"]: r.get("available", "Y")
        for r in svc.find_rows("oncall_availability", {"week_start": week_start.isoformat()})
    }

    available = [p for p in pool if avail_map.get(p["employee_id"], "Y") == "Y"]
    if len(available) < 2:
        return {"ok": False, "error": "Fewer than 2 on-call pool members available this week"}

    primary = available[0]
    secondary = available[1]

    # Check for existing assignment
    existing = svc.find_rows("oncall_schedule", {"week_start": week_start.isoformat()})
    if existing:
        svc.update_row("oncall_schedule", "week_start", week_start.isoformat(), {
            "primary_id":   primary["employee_id"],
            "secondary_id": secondary["employee_id"],
        })
    else:
        svc.append_row("oncall_schedule", {
            "week_start":   week_start.isoformat(),
            "primary_id":   primary["employee_id"],
            "secondary_id": secondary["employee_id"],
            "notes":        "",
        })

    # Advance queue: primary goes to end, secondary moves back floor(len/2)
    n = len(pool)
    new_positions = {}
    for p in pool:
        pos = int(p.get("queue_position", 0) or 0)
        if p["employee_id"] == primary["employee_id"]:
            new_positions[p["employee_id"]] = n  # back of queue
        elif p["employee_id"] == secondary["employee_id"]:
            back = min(pos + floor(n / 2), n - 1)
            new_positions[p["employee_id"]] = back
        else:
            new_positions[p["employee_id"]] = max(0, pos - 1)

    for eid, pos in new_positions.items():
        svc.update_row("oncall_pool", "employee_id", eid, {"queue_position": str(pos)})

    svc.update_row("oncall_pool", "employee_id", primary["employee_id"], {
        "weeks_served":    str(int(primary.get("weeks_served", "0") or "0") + 1),
        "last_served_week": week_start.isoformat(),
    })

    return {
        "ok": True,
        "primary_id": primary["employee_id"],
        "secondary_id": secondary["employee_id"],
    }


def mark_availability(employee_id: str, week_start: date, available: bool, svc) -> None:
    val = "Y" if available else "N"
    existing = svc.find_rows("oncall_availability", {
        "employee_id": employee_id,
        "week_start":  week_start.isoformat(),
    })
    if existing:
        svc.update_row("oncall_availability", "row_id", existing[0]["row_id"], {"available": val})
    else:
        svc.append_row("oncall_availability", {
            "employee_id": employee_id,
            "week_start":  week_start.isoformat(),
            "available":   val,
        })


def get_upcoming_oncall(svc, weeks: int = 8) -> list:
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    emp_map = {e["id"]: e["name"] for e in svc.read_sheet("employees")}

    result = []
    for i in range(weeks):
        ws = week_start + timedelta(weeks=i)
        rows = svc.find_rows("oncall_schedule", {"week_start": ws.isoformat()})
        if rows:
            r = rows[0]
            result.append({
                "week_start": ws.isoformat(),
                "primary_id":   r.get("primary_id", ""),
                "primary_name": emp_map.get(r.get("primary_id", ""), r.get("primary_id", "")),
                "secondary_id":   r.get("secondary_id", ""),
                "secondary_name": emp_map.get(r.get("secondary_id", ""), r.get("secondary_id", "")),
                "notes": r.get("notes", ""),
            })
        else:
            result.append({
                "week_start": ws.isoformat(),
                "primary_id": "", "primary_name": "—",
                "secondary_id": "", "secondary_name": "—",
                "notes": "",
            })
    return result


def add_to_pool(employee_id: str, svc) -> None:
    existing = svc.find_rows("oncall_pool", {"employee_id": employee_id})
    if existing:
        return
    pool = svc.read_sheet("oncall_pool")
    max_pos = max((int(p.get("queue_position", 0) or 0) for p in pool), default=-1)
    svc.append_row("oncall_pool", {
        "employee_id":    employee_id,
        "queue_position": str(max_pos + 1),
        "weeks_served":   "0",
        "last_served_week": "",
    })


def remove_from_pool(employee_id: str, svc) -> None:
    svc.delete_row("oncall_pool", "employee_id", employee_id)
