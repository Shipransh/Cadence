import os
from datetime import date, timedelta
from utils.paths import exports_path

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

SHIFT_COLORS = {
    "normal":        RGBColor(24, 95, 165),
    "early-morning": RGBColor(186, 117, 23),
    "night":         RGBColor(83, 74, 183),
    "overnight":     RGBColor(163, 45, 45),
    "on-call":       RGBColor(15, 110, 86),
    "pto":           RGBColor(136, 135, 128),
}
WHITE = RGBColor(255, 255, 255)
BLACK = RGBColor(30, 30, 30)
LIGHT_GRAY = RGBColor(245, 245, 245)
MED_GRAY = RGBColor(200, 200, 200)
RED = RGBColor(220, 38, 38)
AMBER = RGBColor(180, 117, 23)

W = Inches(13.33)
H = Inches(7.5)


def _slide(prs: Presentation):
    layout = prs.slide_layouts[6]  # blank
    return prs.slides.add_slide(layout)


def _txt(slide, text, left, top, width, height, size=14, bold=False,
         color=BLACK, align=PP_ALIGN.LEFT, wrap=True):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = str(text)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def _rect(slide, left, top, width, height, fill: RGBColor, line=None):
    shape = slide.shapes.add_shape(1, left, top, width, height)  # MSO_SHAPE_TYPE.RECTANGLE=1
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line:
        shape.line.color.rgb = line
        shape.line.width = Pt(0.5)
    else:
        shape.line.fill.background()
    return shape


def generate_weekly_deck(week_start: date, svc) -> str:
    os.makedirs(exports_path(), exist_ok=True)
    team_name = svc.get_config("team_name", "My Team")
    week_end = week_start + timedelta(days=6)
    fname = exports_path(f"schedule_{week_start.isoformat()}.pptx")

    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H

    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    schedules = [s for s in svc.read_sheet("schedules")
                 if s.get("status") in ("published", "draft")
                 and s.get("week_start") == week_start.isoformat()]
    pto_approved = [p for p in svc.read_sheet("pto_requests") if p.get("status") == "approved"]
    oncall_rows = svc.find_rows("oncall_schedule", {"week_start": week_start.isoformat()})
    oncall = oncall_rows[0] if oncall_rows else {}

    days = [week_start + timedelta(days=i) for i in range(7)]
    day_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    # --- Slide 1: Title ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, H, RGBColor(26, 29, 32))
    mon_str = week_start.strftime("%d %b")
    sun_str = week_end.strftime("%d %b %Y")
    _txt(sl, f"Week of {mon_str} – {sun_str}", Inches(1), Inches(2.5), Inches(11), Inches(1.2),
         size=36, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    _txt(sl, team_name, Inches(1), Inches(3.8), Inches(11), Inches(0.6),
         size=20, color=RGBColor(180, 180, 180), align=PP_ALIGN.CENTER)
    from datetime import datetime
    _txt(sl, f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}",
         Inches(1), Inches(4.5), Inches(11), Inches(0.5),
         size=12, color=RGBColor(120, 120, 120), align=PP_ALIGN.CENTER)

    # --- Slide 2: Team Grid ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "Team Schedule Grid", Inches(0.3), Inches(0.1), Inches(8), Inches(0.5),
         size=18, bold=True, color=WHITE)

    # Header row
    col_w = Inches(1.6)
    row_h = Inches(0.45)
    left0 = Inches(0.2)
    top0 = Inches(0.75)
    name_w = Inches(2.0)

    _rect(sl, left0, top0, name_w, row_h, RGBColor(240, 240, 240), MED_GRAY)
    _txt(sl, "Employee", left0 + Emu(50000), top0, name_w, row_h, size=9, bold=True)
    for i, (day, label) in enumerate(zip(days, day_labels)):
        cx = left0 + name_w + col_w * i
        _rect(sl, cx, top0, col_w, row_h, RGBColor(240, 240, 240), MED_GRAY)
        day_label = f"{label}\n{day.strftime('%d')}"
        _txt(sl, day_label, cx + Emu(30000), top0, col_w, row_h, size=8, bold=True, align=PP_ALIGN.CENTER)

    # Employee rows
    sorted_emps = sorted(employees.values(), key=lambda e: e.get("name", ""))
    active_emps = [e for e in sorted_emps if e.get("active") == "TRUE"]

    # Build schedule lookup
    sched_by_emp_day: dict = {}
    for s in schedules:
        key = (s["employee_id"], s["date"])
        sched_by_emp_day.setdefault(key, []).append(s)

    pto_by_emp_day: set = set()
    for pto in pto_approved:
        try:
            ps = date.fromisoformat(pto["start_date"])
            pe = date.fromisoformat(pto["end_date"])
            eid = pto["employee_id"]
            d = ps
            while d <= pe:
                pto_by_emp_day.add((eid, d.isoformat()))
                d += timedelta(days=1)
        except Exception:
            pass

    max_rows = min(len(active_emps), 12)
    for ri, emp in enumerate(active_emps[:max_rows]):
        eid = emp["id"]
        ry = top0 + row_h * (ri + 1)
        bg = LIGHT_GRAY if ri % 2 == 0 else WHITE
        _rect(sl, left0, ry, name_w, row_h, bg, MED_GRAY)
        _txt(sl, emp.get("name", eid)[:22], left0 + Emu(40000), ry + Emu(50000), name_w, row_h, size=8)

        for ci, day in enumerate(days):
            cx = left0 + name_w + col_w * ci
            day_str = day.isoformat()
            if (eid, day_str) in pto_by_emp_day:
                _rect(sl, cx, ry, col_w, row_h, SHIFT_COLORS["pto"], MED_GRAY)
                _txt(sl, "PTO", cx + Emu(30000), ry + Emu(50000), col_w, row_h,
                     size=7, color=WHITE, align=PP_ALIGN.CENTER)
            elif (eid, day_str) in sched_by_emp_day:
                for s in sched_by_emp_day[(eid, day_str)]:
                    tmpl = templates.get(s["shift_id"], {})
                    stype = tmpl.get("shift_type", "normal")
                    color = SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"])
                    _rect(sl, cx, ry, col_w, row_h, color, MED_GRAY)
                    label = (tmpl.get("name") or stype)[:12]
                    _txt(sl, label, cx + Emu(20000), ry + Emu(50000), col_w, row_h,
                         size=7, color=WHITE, align=PP_ALIGN.CENTER)
                    break
            else:
                _rect(sl, cx, ry, col_w, row_h, bg, MED_GRAY)

    if len(active_emps) > max_rows:
        _txt(sl, f"…and {len(active_emps) - max_rows} more employees",
             left0, top0 + row_h * (max_rows + 1), Inches(8), row_h, size=8, color=MED_GRAY)

    # --- Slide 3: Calendar Grid (time-based) ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.65), RGBColor(26, 29, 32))
    _txt(sl, "Weekly Calendar", Inches(0.3), Inches(0.08), Inches(10), Inches(0.5),
         size=18, bold=True, color=WHITE)

    # Layout constants
    cal_left  = Inches(1.1)           # left margin (time labels use 0..cal_left)
    cal_top   = Inches(0.75)
    cal_w     = W - cal_left - Inches(0.15)
    cal_h     = Inches(6.55)
    col_w     = cal_w / 7
    hour_span = 16                    # show 06:00 – 22:00
    hour_start= 6
    px_per_hr = cal_h / hour_span

    # Column headers (day names)
    for ci, (day, lbl) in enumerate(zip(days, day_labels)):
        cx = cal_left + col_w * ci
        hdr_bg = RGBColor(24, 95, 165) if day == date.today() else RGBColor(50, 54, 58)
        _rect(sl, cx, cal_top, col_w, Inches(0.35), hdr_bg)
        _txt(sl, f"{lbl} {day.strftime('%-d')}", cx, cal_top, col_w, Inches(0.35),
             size=8, bold=True, color=WHITE, align=PP_ALIGN.CENTER)

    body_top = cal_top + Inches(0.35)

    # Hour grid lines + labels
    for hr in range(hour_start, hour_start + hour_span + 1):
        ry = body_top + (hr - hour_start) * px_per_hr
        # horizontal rule
        rule = sl.shapes.add_shape(1, cal_left, ry, cal_w, Emu(2000))
        rule.fill.solid(); rule.fill.fore_color.rgb = MED_GRAY; rule.line.fill.background()
        if hr < hour_start + hour_span:
            _txt(sl, f"{hr:02d}:00", Inches(0.05), ry - Emu(60000), cal_left - Emu(50000),
                 Inches(0.3), size=6, color=MED_GRAY)

    # Column separators
    for ci in range(8):
        cx = cal_left + col_w * ci
        sep = sl.shapes.add_shape(1, cx, body_top, Emu(2000), cal_h - Inches(0.35))
        sep.fill.solid(); sep.fill.fore_color.rgb = MED_GRAY; sep.line.fill.background()

    # Draw shift blocks
    drawn: dict = {}  # (ci, shift_id) -> list of employee names (for stacking)
    for s in schedules:
        try:
            d = date.fromisoformat(s["date"])
            ci = days.index(d) if d in days else -1
            if ci < 0:
                continue
        except Exception:
            continue

        tmpl  = templates.get(s.get("shift_id", ""), {})
        stype = tmpl.get("shift_type", "normal") or "normal"
        color = SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"])
        emp   = employees.get(s.get("employee_id", ""), {})

        def to_hr(t):
            try:
                h, m = map(int, t.split(":"))
                return h + m / 60
            except Exception:
                return 8.0

        st = to_hr(tmpl.get("start_time", "08:00") or "08:00")
        et = to_hr(tmpl.get("end_time",   "16:00") or "16:00")
        if et <= st:
            et += 24  # overnight

        # Clamp to visible range
        vis_st = max(st, hour_start)
        vis_et = min(et, hour_start + hour_span)
        if vis_et <= vis_st:
            continue

        block_top  = body_top + (vis_st - hour_start) * px_per_hr
        block_h    = max((vis_et - vis_st) * px_per_hr, Inches(0.18))

        # Stack same-shift employees within the column
        key = (ci, s.get("shift_id", ""))
        slot = drawn.get(key, 0)
        sub_w  = col_w / max(3, 1)
        bx     = cal_left + col_w * ci + sub_w * (slot % 3)
        bw     = sub_w - Emu(15000)

        _rect(sl, bx, block_top, bw, block_h, color)
        name_short = (emp.get("name", "") or "")[:10]
        if block_h > Inches(0.22):
            _txt(sl, name_short, bx + Emu(20000), block_top + Emu(15000),
                 bw, block_h, size=5, color=WHITE)
        drawn[key] = slot + 1

    # --- Slide 4: Individual Schedules ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "Individual Schedules", Inches(0.3), Inches(0.1), Inches(8), Inches(0.5),
         size=18, bold=True, color=WHITE)

    col_count = 3
    box_w = Inches(4.2)
    box_h = Inches(1.6)
    gap = Inches(0.12)

    for i, emp in enumerate(active_emps[:18]):
        eid = emp["id"]
        col = i % col_count
        row = i // col_count
        bx = Inches(0.2) + (box_w + gap) * col
        by = Inches(0.8) + (box_h + gap) * row
        _rect(sl, bx, by, box_w, box_h, LIGHT_GRAY, MED_GRAY)
        _txt(sl, emp.get("name", eid), bx + Emu(60000), by + Emu(30000),
             box_w - Emu(60000), Inches(0.3), size=9, bold=True)
        lines = []
        for day in days:
            day_str = day.isoformat()
            if (eid, day_str) in pto_by_emp_day:
                lines.append(f"{day.strftime('%a')}: PTO")
            elif (eid, day_str) in sched_by_emp_day:
                for s in sched_by_emp_day[(eid, day_str)]:
                    tmpl = templates.get(s["shift_id"], {})
                    lines.append(f"{day.strftime('%a')}: {tmpl.get('name', s['shift_id'])} "
                                 f"({tmpl.get('start_time', '')}–{tmpl.get('end_time', '')})")
                    break
        _txt(sl, "\n".join(lines[:6]) if lines else "Off all week",
             bx + Emu(60000), by + Emu(180000), box_w - Emu(120000), box_h - Emu(200000),
             size=7, color=RGBColor(60, 60, 60))

    # --- Slide 5: PTO & On-Call ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "PTO & On-Call Roster", Inches(0.3), Inches(0.1), Inches(8), Inches(0.5),
         size=18, bold=True, color=WHITE)

    # On-call box
    _rect(sl, Inches(0.3), Inches(0.85), Inches(4), Inches(1.5), RGBColor(230, 245, 238), MED_GRAY)
    _txt(sl, "On-Call This Week", Inches(0.5), Inches(0.9), Inches(3.6), Inches(0.4),
         size=11, bold=True, color=SHIFT_COLORS["on-call"])
    pname = employees.get(oncall.get("primary_id", ""), {}).get("name", oncall.get("primary_id", "—"))
    sname = employees.get(oncall.get("secondary_id", ""), {}).get("name", oncall.get("secondary_id", "—"))
    _txt(sl, f"Primary:    {pname}", Inches(0.5), Inches(1.35), Inches(3.6), Inches(0.35), size=10)
    _txt(sl, f"Secondary: {sname}", Inches(0.5), Inches(1.7), Inches(3.6), Inches(0.35), size=10)

    # PTO table
    week_pto = []
    for pto in pto_approved:
        try:
            ps = date.fromisoformat(pto["start_date"])
            pe = date.fromisoformat(pto["end_date"])
            if not (pe < week_start or ps > week_end):
                emp = employees.get(pto["employee_id"], {})
                week_pto.append({
                    "name": emp.get("name", pto["employee_id"]),
                    "dates": f"{ps.strftime('%b %d')} – {pe.strftime('%b %d')}",
                    "notes": pto.get("notes", ""),
                })
        except Exception:
            pass

    _txt(sl, f"PTO This Week ({len(week_pto)} requests)", Inches(0.3), Inches(2.5),
         Inches(12), Inches(0.4), size=12, bold=True)
    if week_pto:
        headers = ["Employee", "Dates", "Notes"]
        col_widths = [Inches(2.5), Inches(2.5), Inches(7.0)]
        ty = Inches(3.0)
        th = Inches(0.35)
        lx = Inches(0.3)
        for ci, (hdr, cw) in enumerate(zip(headers, col_widths)):
            cx = lx + sum(col_widths[:ci])
            _rect(sl, cx, ty, cw, th, RGBColor(240, 240, 240), MED_GRAY)
            _txt(sl, hdr, cx + Emu(40000), ty, cw, th, size=9, bold=True)
        for ri, row in enumerate(week_pto[:10]):
            ry = ty + th * (ri + 1)
            bg = LIGHT_GRAY if ri % 2 == 0 else WHITE
            for ci, (val, cw) in enumerate(zip(
                [row["name"], row["dates"], row["notes"]], col_widths
            )):
                cx = lx + sum(col_widths[:ci])
                _rect(sl, cx, ry, cw, th, bg, MED_GRAY)
                _txt(sl, str(val)[:50], cx + Emu(40000), ry, cw, th, size=8)
    else:
        _txt(sl, "No PTO this week", Inches(0.3), Inches(3.0), Inches(12), Inches(0.4),
             size=10, color=MED_GRAY)

    # --- Slide 6: Health Alerts ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "Health Alerts", Inches(0.3), Inches(0.1), Inches(8), Inches(0.5),
         size=18, bold=True, color=WHITE)

    from modules.constraint_checker import check_week_coverage
    from modules.fatigue_scorer import score_employee_week

    coverage = check_week_coverage(week_start, svc)
    all_flags = []
    for emp in active_emps:
        flags = score_employee_week(emp["id"], week_start, svc)
        for f in flags:
            all_flags.append({**f, "emp_name": emp.get("name", emp["id"])})

    all_flags.sort(key=lambda f: 0 if f["severity"] == "error" else 1)
    top_flags = all_flags[:10]
    remaining = len(all_flags) - len(top_flags)

    ty = Inches(0.85)
    th = Inches(0.42)
    for i, flag in enumerate(top_flags):
        ry = ty + th * i
        color = RED if flag["severity"] == "error" else AMBER
        _rect(sl, Inches(0.3), ry, Inches(0.08), th, color)
        emp_n = flag.get("emp_name", "")
        _txt(sl, f"[{flag['rule']}] {emp_n}: {flag['detail']}",
             Inches(0.5), ry, Inches(12.5), th, size=9)

    if not top_flags and coverage["total_gaps"] == 0:
        _txt(sl, "✓ No health issues found this week",
             Inches(0.3), ty, Inches(12), th, size=14, color=SHIFT_COLORS["on-call"])

    if coverage["total_gaps"] > 0:
        cy = ty + th * (len(top_flags) + 1)
        _txt(sl, f"Coverage gaps: {coverage['total_gaps']} slot(s) understaffed",
             Inches(0.3), cy, Inches(12), Inches(0.4), size=10, bold=True, color=RED)

    if remaining > 0:
        _txt(sl, f"…and {remaining} more alerts (see fatigue report for full list)",
             Inches(0.3), Inches(7.0), Inches(12), Inches(0.35), size=9, color=MED_GRAY)

    # --- Slide 7: Next Week Preview ---
    sl = _slide(prs)
    next_week = week_start + timedelta(days=7)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, f"Next Week Preview  ({next_week.strftime('%d %b')})",
         Inches(0.3), Inches(0.1), Inches(10), Inches(0.5), size=18, bold=True, color=WHITE)

    next_schedules = [s for s in svc.read_sheet("schedules")
                      if s.get("week_start") == next_week.isoformat()
                      and s.get("status") in ("draft", "published")]
    if next_schedules:
        _txt(sl, f"{len(next_schedules)} slots already planned for next week.",
             Inches(0.3), Inches(0.85), Inches(12), Inches(0.4), size=12)
        next_days = [next_week + timedelta(days=i) for i in range(7)]
        col_w2 = Inches(1.6)
        left0 = Inches(0.5)
        top0 = Inches(1.4)
        name_w2 = Inches(2.2)
        _rect(sl, left0, top0, name_w2, Inches(0.4), RGBColor(240, 240, 240), MED_GRAY)
        _txt(sl, "Employee", left0 + Emu(40000), top0, name_w2, Inches(0.4), size=8, bold=True)
        for ci, (nd, lbl) in enumerate(zip(next_days, day_labels)):
            cx = left0 + name_w2 + col_w2 * ci
            _rect(sl, cx, top0, col_w2, Inches(0.4), RGBColor(240, 240, 240), MED_GRAY)
            _txt(sl, f"{lbl} {nd.strftime('%d')}", cx + Emu(20000), top0, col_w2, Inches(0.4),
                 size=7, bold=True, align=PP_ALIGN.CENTER)
        next_by_emp_day: dict = {}
        for s in next_schedules:
            next_by_emp_day.setdefault((s["employee_id"], s["date"]), []).append(s)
        next_emps = sorted({s["employee_id"] for s in next_schedules})
        for ri, eid in enumerate(next_emps[:12]):
            emp = employees.get(eid, {"name": eid})
            ry = top0 + Inches(0.4) * (ri + 1)
            _rect(sl, left0, ry, name_w2, Inches(0.38), LIGHT_GRAY, MED_GRAY)
            _txt(sl, emp.get("name", eid)[:20], left0 + Emu(40000), ry, name_w2, Inches(0.38), size=7)
            for ci, nd in enumerate(next_days):
                cx = left0 + name_w2 + col_w2 * ci
                nd_str = nd.isoformat()
                if (eid, nd_str) in next_by_emp_day:
                    tmpl = templates.get(next_by_emp_day[(eid, nd_str)][0]["shift_id"], {})
                    stype = tmpl.get("shift_type", "normal")
                    _rect(sl, cx, ry, col_w2, Inches(0.38), SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"]), MED_GRAY)
                    _txt(sl, (tmpl.get("name") or stype)[:10], cx + Emu(20000), ry, col_w2, Inches(0.38),
                         size=6, color=WHITE, align=PP_ALIGN.CENTER)
                else:
                    _rect(sl, cx, ry, col_w2, Inches(0.38), WHITE, MED_GRAY)
    else:
        _txt(sl, "No shifts scheduled for next week yet.",
             Inches(0.3), Inches(0.85), Inches(12), Inches(0.4), size=12, color=MED_GRAY)

    # --- Slide 8: Coverage Heatmap ---
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "Coverage Heatmap", Inches(0.3), Inches(0.1), Inches(8), Inches(0.5),
         size=18, bold=True, color=WHITE)

    hour_labels = [f"{h:02d}:00" for h in range(7, 23)]
    cell_w = Inches(1.5)
    cell_h = Inches(0.36)
    left0 = Inches(1.0)
    top0 = Inches(0.8)
    lbl_w = Inches(0.9)

    # Column headers
    for ci, (day, lbl) in enumerate(zip(days, day_labels)):
        cx = left0 + cell_w * ci
        _rect(sl, cx, top0, cell_w, Inches(0.35), RGBColor(240, 240, 240), MED_GRAY)
        _txt(sl, f"{lbl}\n{day.strftime('%d')}", cx, top0, cell_w, Inches(0.35),
             size=7, bold=True, align=PP_ALIGN.CENTER)

    # Count headcount by (day, hour)
    hc_grid: dict = {}
    for s in schedules:
        tmpl = templates.get(s["shift_id"], {})
        try:
            def hf(t):
                a, b = t.split(":")
                return int(a) + int(b) / 60
            st = hf(tmpl.get("start_time", "08:00"))
            et = hf(tmpl.get("end_time", "16:00"))
            if et < st:
                et += 24
            for hr in range(7, 23):
                if st <= hr < et:
                    key = (s["date"], hr)
                    hc_grid[key] = hc_grid.get(key, 0) + 1
        except Exception:
            pass

    max_hc = max(hc_grid.values(), default=1)

    for ri, hr in enumerate(range(7, 23)):
        ry = top0 + Inches(0.35) + cell_h * ri
        _txt(sl, f"{hr:02d}:00", Inches(0.05), ry, lbl_w, cell_h, size=7, color=MED_GRAY)
        for ci, day in enumerate(days):
            cx = left0 + cell_w * ci
            hc = hc_grid.get((day.isoformat(), hr), 0)
            intensity = min(int(hc / max_hc * 200), 200) if max_hc > 0 else 0
            fill = RGBColor(24 + intensity, 95 + intensity // 2, 165 - intensity // 3) if hc > 0 else LIGHT_GRAY
            _rect(sl, cx, ry, cell_w, cell_h, fill, MED_GRAY)
            if hc > 0:
                _txt(sl, str(hc), cx, ry, cell_w, cell_h, size=7, color=WHITE, align=PP_ALIGN.CENTER)

    # --- Appendix slide ---
    _add_appendix_slide(prs)

    prs.save(fname)
    return fname


APPENDIX_DEFS = [
    ("Normal Shift",         "A standard shift within regular coverage hours (07:00–22:00)."),
    ("Early-Morning Shift",  "A shift that starts before 07:00."),
    ("Night Shift",          "A shift that ends after 22:00."),
    ("Overnight Shift",      "A shift where the end time is before the start time (crosses midnight)."),
    ("On-Call",              "An employee designated as first contact for issues outside scheduled shifts."),
    ("PTO",                  "Paid Time Off — approved absence from the schedule."),
    ("Equity Score",         "Weighted shift burden relative to the team average over the last 13 weeks. "
                             "< 1.0 = under-assigned; > 1.0 = over-assigned."),
    ("Fatigue Flag",         "A warning or hard error when rest rules are violated: "
                             "minimum rest between shifts, clopenings, or consecutive-day limits."),
    ("Coverage Gap",         "A shift slot where the actual headcount is below the required minimum."),
    ("Backup",               "An employee assigned to cover a shift if the primary person is unavailable. "
                             "Employees can volunteer; manager confirms."),
    ("Trade",                "A shift swap initiated by one employee, accepted by a peer, and approved by the manager."),
    ("Health Score",         "An overall checklist: coverage gaps, fatigue errors, pending PTO/trades, "
                             "and OT risk — used to assess schedule readiness."),
    ("RAG Status",           "Red / Amber / Green status: Red = error or hard violation; "
                             "Amber = warning; Green = OK."),
]


def _add_appendix_slide(prs: Presentation):
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, "Appendix — Definitions", Inches(0.3), Inches(0.1), Inches(12), Inches(0.5),
         size=18, bold=True, color=WHITE)
    th = Inches(0.4)
    for i, (term, defn) in enumerate(APPENDIX_DEFS):
        ry = Inches(0.8) + th * i
        bg = LIGHT_GRAY if i % 2 == 0 else WHITE
        _rect(sl, Inches(0.2), ry, W - Inches(0.4), th, bg, MED_GRAY)
        _txt(sl, term, Inches(0.3), ry, Inches(2.5), th, size=8, bold=True)
        _txt(sl, defn, Inches(2.9), ry, Inches(10.0), th, size=8)


def generate_daily_deck(target_date: date, svc) -> str:
    os.makedirs(exports_path(), exist_ok=True)
    team_name = svc.get_config("team_name", "My Team")
    fname = exports_path(f"daily_{target_date.isoformat()}.pptx")

    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H

    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    employees = {e["id"]: e for e in svc.read_sheet("employees")}
    backups_all = svc.read_sheet("shift_backups")
    backup_by_sch = {}
    for b in backups_all:
        if b.get("status") == "assigned":
            backup_by_sch.setdefault(b["schedule_id"], []).append(b["employee_id"])

    date_str = target_date.isoformat()
    day_schedules = [
        s for s in svc.read_sheet("schedules")
        if s.get("date") == date_str and s.get("status") in ("published", "traded")
    ]

    # Slide 1: Title
    sl = _slide(prs)
    _rect(sl, 0, 0, W, H, RGBColor(26, 29, 32))
    _txt(sl, target_date.strftime("%A, %B %d, %Y"),
         Inches(1), Inches(2.5), Inches(11), Inches(1.2),
         size=36, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    _txt(sl, team_name, Inches(1), Inches(3.8), Inches(11), Inches(0.6),
         size=20, color=RGBColor(180, 180, 180), align=PP_ALIGN.CENTER)
    _txt(sl, "Daily Shift Roster",
         Inches(1), Inches(4.4), Inches(11), Inches(0.5),
         size=14, color=RGBColor(130, 130, 130), align=PP_ALIGN.CENTER)

    # Slide 2: Roster
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, f"Shifts — {target_date.strftime('%A %d %b')}",
         Inches(0.3), Inches(0.1), Inches(12), Inches(0.5),
         size=18, bold=True, color=WHITE)

    sorted_scheds = sorted(day_schedules,
                           key=lambda s: templates.get(s.get("shift_id", ""), {}).get("start_time", ""))
    row_h = Inches(0.55)
    ty = Inches(0.8)
    col_widths = [Inches(2.8), Inches(2.0), Inches(2.0), Inches(5.0)]
    headers = ["Employee", "Shift", "Time", "Backup(s)"]
    for ci, (hdr, cw) in enumerate(zip(headers, col_widths)):
        cx = Inches(0.2) + sum(col_widths[:ci])
        _rect(sl, cx, ty, cw, row_h, RGBColor(40, 40, 40), None)
        _txt(sl, hdr, cx + Emu(50000), ty, cw, row_h, size=9, bold=True, color=WHITE)
    for ri, s in enumerate(sorted_scheds[:12]):
        ry = ty + row_h * (ri + 1)
        bg = LIGHT_GRAY if ri % 2 == 0 else WHITE
        tmpl = templates.get(s.get("shift_id", ""), {})
        emp = employees.get(s.get("employee_id", ""), {})
        backup_names = [employees.get(bid, {}).get("name", bid)
                        for bid in backup_by_sch.get(s["schedule_id"], [])]
        vals = [
            emp.get("name", s.get("employee_id", "")),
            tmpl.get("name", s.get("shift_id", "")),
            f"{tmpl.get('start_time', '')} – {tmpl.get('end_time', '')}",
            ", ".join(backup_names) if backup_names else "None assigned",
        ]
        for ci, (val, cw) in enumerate(zip(vals, col_widths)):
            cx = Inches(0.2) + sum(col_widths[:ci])
            stype = tmpl.get("shift_type", "normal")
            row_bg = SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"]) if ci == 1 else bg
            row_color = WHITE if ci == 1 else BLACK
            _rect(sl, cx, ry, cw, row_h, row_bg, MED_GRAY)
            _txt(sl, str(val)[:40], cx + Emu(50000), ry, cw, row_h, size=8, color=row_color)

    if not sorted_scheds:
        _txt(sl, "No shifts scheduled for this date.", Inches(0.3), Inches(1.2),
             Inches(12), Inches(0.5), size=14, color=MED_GRAY)

    _add_appendix_slide(prs)
    prs.save(fname)
    return fname


def generate_monthly_bundle(year: int, month: int, svc) -> str:
    import calendar as cal_mod
    os.makedirs(exports_path(), exist_ok=True)
    team_name = svc.get_config("team_name", "My Team")
    fname = exports_path(f"monthly_{year}_{month:02d}.pptx")

    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H

    employees_all = {e["id"]: e for e in svc.read_sheet("employees") if e.get("active") == "TRUE"}
    templates = {t["shift_id"]: t for t in svc.read_sheet("shift_templates")}
    all_schedules = svc.read_sheet("schedules")
    all_trades = svc.read_sheet("trade_requests")
    all_pto = svc.read_sheet("pto_requests")
    oncall_scheds = svc.read_sheet("oncall_schedule")

    month_name = date(year, month, 1).strftime("%B %Y")
    _, days_in_month = cal_mod.monthrange(year, month)
    month_start = date(year, month, 1)
    month_end = date(year, month, days_in_month)

    month_schedules = [
        s for s in all_schedules
        if s.get("status") in ("published", "traded")
        and month_start.isoformat() <= s.get("date", "") <= month_end.isoformat()
    ]

    # Slide 1: Title
    sl = _slide(prs)
    _rect(sl, 0, 0, W, H, RGBColor(26, 29, 32))
    _txt(sl, month_name, Inches(1), Inches(2.5), Inches(11), Inches(1.2),
         size=40, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    _txt(sl, team_name, Inches(1), Inches(3.8), Inches(11), Inches(0.6),
         size=20, color=RGBColor(180, 180, 180), align=PP_ALIGN.CENTER)
    _txt(sl, "Monthly Schedule Bundle",
         Inches(1), Inches(4.4), Inches(11), Inches(0.5),
         size=14, color=RGBColor(130, 130, 130), align=PP_ALIGN.CENTER)

    # Slide 2: Summary Stats
    sl = _slide(prs)
    _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
    _txt(sl, f"Monthly Summary — {month_name}", Inches(0.3), Inches(0.1), Inches(12), Inches(0.5),
         size=18, bold=True, color=WHITE)

    total_shifts = len(month_schedules)
    pto_this_month = [
        p for p in all_pto if p.get("status") == "approved"
        and p.get("start_date", "") >= month_start.isoformat()
        and p.get("end_date", "") <= month_end.isoformat()
    ]
    trades_approved = [t for t in all_trades if t.get("status") == "approved"
                       and (t.get("resolved_at") or "")[:7] == f"{year}-{month:02d}"]
    oncall_this_month = [
        r for r in oncall_scheds
        if month_start.isoformat() <= r.get("week_start", "") <= month_end.isoformat()
    ]

    stats = [
        ("Total Shifts Worked", str(total_shifts)),
        ("Active Employees",    str(len(employees_all))),
        ("PTO Days Approved",   str(len(pto_this_month))),
        ("Trades Approved",     str(len(trades_approved))),
        ("On-Call Rotations",   str(len(oncall_this_month))),
    ]
    box_w = Inches(2.3)
    box_h = Inches(1.5)
    for i, (label, val) in enumerate(stats):
        bx = Inches(0.4) + (box_w + Inches(0.15)) * i
        _rect(sl, bx, Inches(1.0), box_w, box_h, LIGHT_GRAY, MED_GRAY)
        _txt(sl, val, bx, Inches(1.1), box_w, Inches(0.9),
             size=28, bold=True, color=RGBColor(24, 95, 165), align=PP_ALIGN.CENTER)
        _txt(sl, label, bx, Inches(2.0), box_w, Inches(0.5),
             size=9, color=MED_GRAY, align=PP_ALIGN.CENTER)

    # Slides 3+: Per-employee stats
    from modules.equity_tracker import equity_score
    emp_list = sorted(employees_all.values(), key=lambda e: e.get("name", ""))
    for emp_chunk_start in range(0, min(len(emp_list), 20), 4):
        sl = _slide(prs)
        _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
        _txt(sl, f"Employee Stats — {month_name}", Inches(0.3), Inches(0.1), Inches(12), Inches(0.5),
             size=18, bold=True, color=WHITE)
        for sub_i, emp in enumerate(emp_list[emp_chunk_start:emp_chunk_start + 4]):
            eid = emp["id"]
            bx = Inches(0.2) + Inches(3.25) * sub_i
            bh = Inches(6.5)
            _rect(sl, bx, Inches(0.8), Inches(3.1), bh, LIGHT_GRAY, MED_GRAY)
            _txt(sl, emp.get("name", eid)[:22], bx + Emu(50000), Inches(0.85),
                 Inches(3.0), Inches(0.4), size=11, bold=True)

            emp_scheds = [s for s in month_schedules if s.get("employee_id") == eid]
            type_counts: dict = {}
            for s in emp_scheds:
                st = templates.get(s.get("shift_id", ""), {}).get("shift_type", "normal") or "normal"
                type_counts[st] = type_counts.get(st, 0) + 1
            emp_pto = [p for p in pto_this_month if p.get("employee_id") == eid]

            lines = [f"Total shifts: {len(emp_scheds)}"]
            for st, cnt in type_counts.items():
                lines.append(f"  {st}: {cnt}")
            lines.append(f"PTO days: {len(emp_pto)}")
            try:
                eq = equity_score(eid, "normal", svc)
                lines.append(f"Equity score: {round(eq, 2)}")
            except Exception:
                pass
            _txt(sl, "\n".join(lines), bx + Emu(50000), Inches(1.35),
                 Inches(3.0), bh - Inches(0.7), size=8, color=RGBColor(50, 50, 50))

    # Weekly grid slides
    first_monday = month_start - timedelta(days=month_start.weekday())
    week_starts = []
    w = first_monday
    while w <= month_end:
        if w + timedelta(days=6) >= month_start:
            week_starts.append(w)
        w += timedelta(days=7)

    for ws in week_starts[:5]:
        we = ws + timedelta(days=6)
        week_scheds = [s for s in all_schedules
                       if s.get("status") in ("published", "traded")
                       and ws.isoformat() <= s.get("date", "") <= we.isoformat()]
        sl = _slide(prs)
        _rect(sl, 0, 0, W, Inches(0.7), RGBColor(26, 29, 32))
        _txt(sl, f"Week of {ws.strftime('%d %b')} – {we.strftime('%d %b')}",
             Inches(0.3), Inches(0.1), Inches(12), Inches(0.5), size=16, bold=True, color=WHITE)

        days_w = [ws + timedelta(days=i) for i in range(7)]
        day_labels_w = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        col_w = Inches(1.6)
        row_h = Inches(0.4)
        name_w = Inches(2.0)
        left0 = Inches(0.2)
        top0 = Inches(0.75)

        _rect(sl, left0, top0, name_w, row_h, RGBColor(240, 240, 240), MED_GRAY)
        _txt(sl, "Employee", left0 + Emu(40000), top0, name_w, row_h, size=8, bold=True)
        for ci, (d, lbl) in enumerate(zip(days_w, day_labels_w)):
            cx = left0 + name_w + col_w * ci
            _rect(sl, cx, top0, col_w, row_h, RGBColor(240, 240, 240), MED_GRAY)
            _txt(sl, f"{lbl}\n{d.strftime('%d')}", cx + Emu(30000), top0, col_w, row_h,
                 size=7, bold=True, align=PP_ALIGN.CENTER)

        sched_by_emp_day: dict = {}
        for s in week_scheds:
            sched_by_emp_day.setdefault((s["employee_id"], s["date"]), []).append(s)

        active_emps_sorted = sorted(employees_all.values(), key=lambda e: e.get("name", ""))
        for ri, emp in enumerate(active_emps_sorted[:12]):
            eid = emp["id"]
            ry = top0 + row_h * (ri + 1)
            bg = LIGHT_GRAY if ri % 2 == 0 else WHITE
            _rect(sl, left0, ry, name_w, row_h, bg, MED_GRAY)
            _txt(sl, emp.get("name", eid)[:20], left0 + Emu(40000), ry, name_w, row_h, size=7)
            for ci, d in enumerate(days_w):
                cx = left0 + name_w + col_w * ci
                key = (eid, d.isoformat())
                if key in sched_by_emp_day:
                    tmpl = templates.get(sched_by_emp_day[key][0]["shift_id"], {})
                    stype = tmpl.get("shift_type", "normal")
                    _rect(sl, cx, ry, col_w, row_h, SHIFT_COLORS.get(stype, SHIFT_COLORS["normal"]), MED_GRAY)
                    _txt(sl, (tmpl.get("name") or stype)[:10], cx + Emu(20000), ry, col_w, row_h,
                         size=6, color=WHITE, align=PP_ALIGN.CENTER)
                else:
                    _rect(sl, cx, ry, col_w, row_h, bg, MED_GRAY)

    _add_appendix_slide(prs)
    prs.save(fname)
    return fname
