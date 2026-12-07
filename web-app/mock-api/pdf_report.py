from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import (
    Circle,
    Drawing,
    Line,
    Polygon,
    PolyLine,
    Rect,
    String,
)
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Palette aligned with TRIDENT Command Centre
SLATE_950 = colors.HexColor("#0f172a")
SLATE_800 = colors.HexColor("#1e293b")
SLATE_600 = colors.HexColor("#475569")
SLATE_400 = colors.HexColor("#94a3b8")
SLATE_200 = colors.HexColor("#e2e8f0")
SLATE_100 = colors.HexColor("#f1f5f9")
SLATE_50 = colors.HexColor("#f8fafc")
EMERALD_600 = colors.HexColor("#059669")
BLUE_600 = colors.HexColor("#2563eb")
AMBER_600 = colors.HexColor("#d97706")
ORANGE_600 = colors.HexColor("#ea580c")
RED_600 = colors.HexColor("#dc2626")
INDIGO_600 = colors.HexColor("#4f46e5")
TEAL_600 = colors.HexColor("#0d9488")


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "")), style)


def _short_time(iso: str) -> str:
    if not iso:
        return ""
    if "T" in iso:
        part = iso.split("T", 1)[1]
        return part.replace("Z", "")[:8]
    return iso[:19]


def _extract_metrics(report: Dict[str, Any]) -> Dict[str, Any]:
    milestones = report.get("milestones", [])
    timeline = report.get("timeline", [])
    alerts = report.get("security_alerts", [])
    recovered = report.get("recovered_errors", [])
    blocked_actions = report.get("blocked_actions", [])

    m_counts = {"done": 0, "active": 0, "pending": 0, "failed": 0, "skipped": 0}
    for m in milestones:
        st = m.get("state", "pending")
        if st in m_counts:
            m_counts[st] += 1

    action_events = [e for e in timeline if e.get("type") == "action_logged"]
    decisions = {"ALLOW": 0, "APPROVAL_REQUIRED": 0, "BLOCK": 0}
    types = {"navigate": 0, "read": 0, "fill": 0, "attach": 0, "click": 0}
    sources = {"SENTINEL": 0, "AEGIS": 0}

    for evt in action_events:
        d = evt.get("data", {})
        dec = d.get("decision", "ALLOW")
        if dec in decisions:
            decisions[dec] += 1
        at = d.get("action_type", "read")
        if at in types:
            types[at] += 1
        src = evt.get("source", "")
        if src in sources:
            sources[src] += 1

    resolve_ops = m_counts["done"] + m_counts["active"] + len(recovered)
    aegis_ops = sources["AEGIS"] + len(alerts)
    sentinel_ops = sources["SENTINEL"]

    # Build line graph timeline points
    base_by_type = {
        "read": 36,
        "navigate": 52,
        "fill": 66,
        "attach": 74,
        "click": 82,
    }
    pts: List[Dict[str, Any]] = []
    for evt in timeline:
        etype = evt.get("type")
        d = evt.get("data", {})
        if etype == "action_logged":
            dec = d.get("decision", "ALLOW")
            out = d.get("outcome", "success")
            at = d.get("action_type", "read")
            h = base_by_type.get(at, 55)
            col = BLUE_600
            if dec == "BLOCK" or out == "blocked":
                h = 98
                col = RED_600
            elif dec == "APPROVAL_REQUIRED":
                h = 90
                col = AMBER_600
            elif out == "failed":
                h = 78
                col = RED_600
            elif out == "success":
                col = EMERALD_600
            pts.append({"seq": evt.get("seq", 0), "height": h, "color": col})
        elif etype == "security_alert":
            sev = d.get("severity", "info")
            h = 100 if sev == "critical" else 74 if sev == "warning" else 24
            col = RED_600 if sev == "critical" else AMBER_600 if sev == "warning" else SLATE_400
            pts.append({"seq": evt.get("seq", 0), "height": h, "color": col})
        elif etype == "error_recovered":
            pts.append({"seq": evt.get("seq", 0), "height": 86, "color": ORANGE_600})

    # Collect unique screenshots
    screenshots: List[Dict[str, str]] = []
    seen_scr = set()
    for evt in timeline:
        etype = evt.get("type")
        d = evt.get("data", {})
        if etype == "browser_frame":
            sid = d.get("screenshot_id")
            if sid and sid not in seen_scr:
                seen_scr.add(sid)
                screenshots.append(
                    {
                        "screenshot_id": sid,
                        "title": d.get("title") or "Browser Frame",
                        "url": d.get("url") or "",
                    }
                )
        elif etype == "claim_verified":
            sid = d.get("evidence_screenshot_id")
            if sid and sid not in seen_scr:
                seen_scr.add(sid)
                screenshots.append(
                    {
                        "screenshot_id": sid,
                        "title": f"Evidence Confirmation ({d.get('claim_reference') or 'Claim'})",
                        "url": "",
                    }
                )

    return {
        "m_counts": m_counts,
        "m_total": len(milestones),
        "decisions": decisions,
        "types": types,
        "action_count": len(action_events),
        "blocked_count": len(blocked_actions),
        "alert_count": len(alerts),
        "recovered_count": len(recovered),
        "sentinel_ops": sentinel_ops,
        "aegis_ops": aegis_ops,
        "resolve_ops": resolve_ops,
        "timeline_points": pts,
        "screenshots": screenshots,
    }


def _draw_milestone_donut(metrics: Dict[str, Any], width: float = 248, height: float = 155) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(String(12, height - 18, "Milestone Progress", fontName="Helvetica-Bold", fontSize=9.5, fillColor=SLATE_950))

    mc = metrics["m_counts"]
    total = max(1, metrics["m_total"])
    pct = int(round((mc["done"] / total) * 100)) if metrics["m_total"] > 0 else 0

    segments = [
        ("Done", mc["done"], EMERALD_600),
        ("Active", mc["active"], BLUE_600),
        ("Pending", mc["pending"], colors.HexColor("#cbd5e1")),
        ("Failed", mc["failed"], RED_600),
        ("Skipped", mc["skipped"], SLATE_400),
    ]
    non_zero = [(lbl, val, col) for lbl, val, col in segments if val > 0]
    if not non_zero:
        non_zero = [("None", 1, SLATE_200)]

    pie = Pie()
    pie.x = 22
    pie.y = 22
    pie.width = 96
    pie.height = 96
    pie.data = [v for _, v, _ in non_zero]
    pie.innerRadiusFraction = 0.58
    pie.simpleLabels = 0
    pie.slices.strokeWidth = 1
    pie.slices.strokeColor = colors.white
    for idx, (_, _, col) in enumerate(non_zero):
        pie.slices[idx].fillColor = col
    d.add(pie)

    # Center dial label
    d.add(Circle(70, 70, 26, fillColor=SLATE_50, strokeColor=SLATE_200, strokeWidth=0.5))
    d.add(String(70, 72, f"{pct}%", textAnchor="middle", fontName="Helvetica-Bold", fontSize=12, fillColor=SLATE_950))
    d.add(String(70, 60, "DONE", textAnchor="middle", fontName="Helvetica-Bold", fontSize=6.5, fillColor=SLATE_600))

    # Legend
    ly = 104
    for lbl, val, col in segments:
        d.add(Rect(136, ly, 7, 7, rx=2, ry=2, fillColor=col, strokeColor=None))
        d.add(String(148, ly + 1, lbl, fontName="Helvetica", fontSize=8, fillColor=SLATE_800))
        d.add(String(width - 14, ly + 1, str(val), textAnchor="end", fontName="Helvetica-Bold", fontSize=8, fillColor=SLATE_950))
        ly -= 18

    return d


def _draw_safety_bars(metrics: Dict[str, Any], width: float = 248, height: float = 155) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(String(12, height - 18, "Safety & Outcome Bars", fontName="Helvetica-Bold", fontSize=9.5, fillColor=SLATE_950))

    dec = metrics["decisions"]
    mc = metrics["m_counts"]
    items = [
        ("Allow", dec["ALLOW"], EMERALD_600),
        ("Appr.", dec["APPROVAL_REQUIRED"], AMBER_600),
        ("Block", dec["BLOCK"], RED_600),
        ("Alerts", metrics["alert_count"], SLATE_800),
        ("Recov.", metrics["recovered_count"], ORANGE_600),
        ("Done", mc["done"], BLUE_600),
    ]
    max_val = max(1, *(v for _, v, _ in items))

    base_y = 30
    max_h = 84
    d.add(Line(14, base_y, width - 14, base_y, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(Line(14, base_y + max_h * 0.5, width - 14, base_y + max_h * 0.5, strokeColor=SLATE_100, strokeDashArray=[2, 2]))
    d.add(Line(14, base_y + max_h, width - 14, base_y + max_h, strokeColor=SLATE_100, strokeDashArray=[2, 2]))

    slot_w = (width - 28) / len(items)
    bar_w = 18
    for idx, (lbl, val, col) in enumerate(items):
        x = 14 + idx * slot_w + (slot_w - bar_w) / 2
        bh = max(4, (val / max_val) * max_h) if val > 0 else 3
        fill = col if val > 0 else SLATE_200
        d.add(Rect(x, base_y, bar_w, bh, rx=4, ry=4, fillColor=fill, strokeColor=None))
        # Flat straight bottom cover to match curved-top/flat-bottom bar style
        if bh > 5:
            d.add(Rect(x, base_y, bar_w, 4, fillColor=fill, strokeColor=None))
        d.add(String(x + bar_w / 2, base_y + bh + 4, str(val), textAnchor="middle", fontName="Helvetica-Bold", fontSize=8, fillColor=SLATE_950))
        d.add(String(x + bar_w / 2, 16, lbl, textAnchor="middle", fontName="Helvetica", fontSize=7.5, fillColor=SLATE_600))

    return d


def _draw_policy_breakdown(metrics: Dict[str, Any], width: float = 248, height: float = 165) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(String(12, height - 18, "Policy & Action Breakdown", fontName="Helvetica-Bold", fontSize=9.5, fillColor=SLATE_950))

    dec = metrics["decisions"]
    tp = metrics["types"]
    rows = [
        ("Allow", dec["ALLOW"], EMERALD_600),
        ("Approval Req.", dec["APPROVAL_REQUIRED"], AMBER_600),
        ("Blocked", dec["BLOCK"], RED_600),
        ("Navigate", tp["navigate"], SLATE_800),
        ("Read", tp["read"], SLATE_600),
        ("Fill", tp["fill"], INDIGO_600),
        ("Attach", tp["attach"], TEAL_600),
        ("Click", tp["click"], ORANGE_600),
    ]
    max_val = max(1, *(v for _, v, _ in rows))

    y = height - 38
    bar_x = 84
    bar_max_w = width - 118
    for lbl, val, col in rows:
        d.add(String(12, y + 1, lbl, fontName="Helvetica", fontSize=7.5, fillColor=SLATE_800))
        d.add(Rect(bar_x, y, bar_max_w, 7, rx=3.5, ry=3.5, fillColor=SLATE_100, strokeColor=None))
        if val > 0:
            bw = max(8, (val / max_val) * bar_max_w)
            d.add(Rect(bar_x, y, bw, 7, rx=3.5, ry=3.5, fillColor=col, strokeColor=None))
        d.add(String(width - 12, y + 1, str(val), textAnchor="end", fontName="Helvetica-Bold", fontSize=7.5, fillColor=SLATE_950))
        y -= 16

    return d


def _draw_module_activity(metrics: Dict[str, Any], width: float = 248, height: float = 165) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(String(12, height - 18, "Agent Activity by Module", fontName="Helvetica-Bold", fontSize=9.5, fillColor=SLATE_950))

    total = max(1, metrics["sentinel_ops"] + metrics["aegis_ops"] + metrics["resolve_ops"])
    modules = [
        ("SENTINEL", "Execution", metrics["sentinel_ops"], BLUE_600),
        ("AEGIS", "Security & Policy", metrics["aegis_ops"], RED_600),
        ("RESOLVE", "Plan & Recovery", metrics["resolve_ops"], EMERALD_600),
    ]

    y = height - 46
    bar_w = width - 28
    for name, role, cnt, col in modules:
        pct = int(round((cnt / total) * 100))
        d.add(Circle(16, y + 13, 3.5, fillColor=col, strokeColor=None))
        d.add(String(24, y + 10, f"{name} ({role})", fontName="Helvetica-Bold", fontSize=8, fillColor=SLATE_950))
        d.add(String(width - 14, y + 10, f"{cnt} ({pct}%)", textAnchor="end", fontName="Helvetica-Bold", fontSize=8, fillColor=SLATE_800))
        d.add(Rect(14, y, bar_w, 7, rx=3.5, ry=3.5, fillColor=SLATE_100, strokeColor=None))
        if cnt > 0:
            fill_w = max(8, (pct / 100) * bar_w)
            d.add(Rect(14, y, fill_w, 7, rx=3.5, ry=3.5, fillColor=col, strokeColor=None))
        y -= 32

    dec = metrics["decisions"]
    total_act = max(1, metrics["action_count"])
    cov = int(round(((dec["ALLOW"] + dec["BLOCK"] + dec["APPROVAL_REQUIRED"]) / total_act) * 100)) if metrics["action_count"] > 0 else 100
    d.add(Rect(12, 10, width - 24, 22, rx=6, ry=6, fillColor=SLATE_50, strokeColor=SLATE_200, strokeWidth=0.6))
    d.add(String(20, 18, "AEGIS Policy Coverage", fontName="Helvetica-Bold", fontSize=7.5, fillColor=SLATE_800))
    d.add(String(width - 20, 18, f"{cov}% checked", textAnchor="end", fontName="Helvetica-Bold", fontSize=7.5, fillColor=SLATE_950))

    return d


def _draw_timeline_line_graph(metrics: Dict[str, Any], width: float = 510, height: float = 155) -> Drawing:
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, rx=8, ry=8, fillColor=colors.white, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(String(12, height - 18, "Activity & Risk Timeline (Sequence Graph)", fontName="Helvetica-Bold", fontSize=9.5, fillColor=SLATE_950))

    pts = metrics["timeline_points"][-24:]
    base_y = 28
    top_y = height - 32
    d.add(Line(18, base_y, width - 18, base_y, strokeColor=SLATE_200, strokeWidth=0.8))
    d.add(Line(18, (base_y + top_y) / 2, width - 18, (base_y + top_y) / 2, strokeColor=SLATE_100, strokeDashArray=[3, 3]))
    d.add(Line(18, top_y, width - 18, top_y, strokeColor=SLATE_100, strokeDashArray=[3, 3]))

    if not pts:
        d.add(String(width / 2, height / 2 - 4, "No timeline events recorded.", textAnchor="middle", fontName="Helvetica", fontSize=8.5, fillColor=SLATE_600))
        return d

    span_w = width - 48
    coords = []
    for idx, pt in enumerate(pts):
        x = width / 2 if len(pts) == 1 else 24 + (idx / (len(pts) - 1)) * span_w
        y = base_y + (pt["height"] / 100.0) * (top_y - base_y)
        coords.append((x, y, pt))

    if len(coords) >= 2:
        poly_pts: List[float] = [coords[0][0], base_y]
        line_pts: List[float] = []
        for x, y, _ in coords:
            poly_pts.extend([x, y])
            line_pts.extend([x, y])
        poly_pts.extend([coords[-1][0], base_y])
        d.add(Polygon(poly_pts, fillColor=colors.HexColor("#e2e8f0"), strokeColor=None))
        d.add(PolyLine(line_pts, strokeColor=SLATE_800, strokeWidth=2.0))

    for x, y, pt in coords:
        d.add(Circle(x, y, 4.2, fillColor=pt["color"], strokeColor=colors.white, strokeWidth=1.4))
        d.add(String(x, 12, f"#{pt['seq']}", textAnchor="middle", fontName="Helvetica", fontSize=6.8, fillColor=SLATE_600))

    return d


def build_task_pdf_report(report: Dict[str, Any], screenshots_dir: Path) -> bytes:
    """Render a multi-page, chart-rich redacted PDF report for a TRIDENT task."""
    buf = BytesIO()
    task = report.get("task", {})
    task_id = str(task.get("id", ""))
    short_id = task_id[:8]
    status = str(task.get("status", "UNKNOWN"))

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=22 * mm,
        bottomMargin=16 * mm,
        title=f"TRIDENT Report {short_id}",
        author="TRIDENT Command Centre",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TridentTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        textColor=SLATE_950,
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "TridentH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=SLATE_950,
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "TridentBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=SLATE_800,
    )
    small_muted = ParagraphStyle(
        "TridentMuted",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=SLATE_600,
    )
    cell_bold = ParagraphStyle(
        "TridentCellBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10.5,
        textColor=SLATE_950,
    )

    def draw_page_chrome(canvas_obj: Any, doc_obj: Any) -> None:
        canvas_obj.saveState()
        page_w, page_h = A4
        # Top banner bar
        canvas_obj.setFillColor(SLATE_950)
        canvas_obj.rect(0, page_h - 16 * mm, page_w, 16 * mm, fill=1, stroke=0)
        canvas_obj.setFillColor(colors.white)
        canvas_obj.setFont("Helvetica-Bold", 11)
        canvas_obj.drawString(14 * mm, page_h - 9.5 * mm, "TRIDENT")
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#cbd5e1"))
        canvas_obj.drawString(
            36 * mm,
            page_h - 9.5 * mm,
            "Think. Act. Protect.  |  Task Execution & Security Report",
        )
        canvas_obj.setFillColor(colors.white)
        canvas_obj.setFont("Helvetica-Bold", 8.5)
        canvas_obj.drawRightString(
            page_w - 14 * mm,
            page_h - 9.5 * mm,
            f"Task #{short_id}  ({status})",
        )

        # Footer
        canvas_obj.setStrokeColor(SLATE_200)
        canvas_obj.line(14 * mm, 12 * mm, page_w - 14 * mm, 12 * mm)
        canvas_obj.setFont("Helvetica", 7.5)
        canvas_obj.setFillColor(SLATE_600)
        canvas_obj.drawString(
            14 * mm,
            7.5 * mm,
            "Redacted Export  |  A submitted claim is not the same as an approved refund.",
        )
        canvas_obj.drawRightString(
            page_w - 14 * mm,
            7.5 * mm,
            f"Page {doc_obj.page}",
        )
        canvas_obj.restoreState()

    metrics = _extract_metrics(report)
    story: List[Any] = []

    # 1. Executive Summary
    story.append(_p(f"Warranty Claim Execution Report — #{short_id}", title_style))
    story.append(
        _p(
            f"Generated: {report.get('generated_at', '')}   |   Full Task ID: {task_id}",
            small_muted,
        )
    )
    story.append(Spacer(1, 6))

    outcome = report.get("outcome") or "Pending / Not Submitted"
    claim_ref = report.get("claim_reference") or "None (not submitted)"
    invoice_id = task.get("invoice_file_id") or "None attached"

    summary_rows = [
        [
            _p("Task Status", cell_bold),
            _p(status, body_style),
            _p("Outcome", cell_bold),
            _p(str(outcome), body_style),
        ],
        [
            _p("Claim Reference", cell_bold),
            _p(str(claim_ref), body_style),
            _p("Invoice File ID", cell_bold),
            _p(str(invoice_id), body_style),
        ],
        [
            _p("Created (UTC)", cell_bold),
            _p(str(task.get("created_at", "")), body_style),
            _p("Updated (UTC)", cell_bold),
            _p(str(task.get("updated_at", "")), body_style),
        ],
        [
            _p("Grievance (Redacted)", cell_bold),
            _p(str(task.get("grievance", "")), body_style),
            "",
            "",
        ],
        [
            _p("Notice", cell_bold),
            _p(str(report.get("notice", "A submitted claim is not the same as an approved refund.")), body_style),
            "",
            "",
        ],
    ]
    summary_table = Table(
        summary_rows,
        colWidths=[32 * mm, 64 * mm, 30 * mm, 56 * mm],
    )
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.8, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("SPAN", (1, 3), (3, 3)),
                ("SPAN", (1, 4), (3, 4)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(summary_table)
    story.append(Spacer(1, 8))

    # 2. 4 KPI Stat Cards
    mc = metrics["m_counts"]
    kpi_data = [
        [
            _p("Blocked Actions", small_muted),
            _p("Security Alerts", small_muted),
            _p("Recovered Errors", small_muted),
            _p("Milestones Done", small_muted),
        ],
        [
            _p(str(metrics["blocked_count"]), ParagraphStyle("k1", parent=title_style, fontSize=14, textColor=RED_600 if metrics["blocked_count"] > 0 else SLATE_950)),
            _p(str(metrics["alert_count"]), ParagraphStyle("k2", parent=title_style, fontSize=14, textColor=AMBER_600 if metrics["alert_count"] > 0 else SLATE_950)),
            _p(str(metrics["recovered_count"]), ParagraphStyle("k3", parent=title_style, fontSize=14, textColor=BLUE_600 if metrics["recovered_count"] > 0 else SLATE_950)),
            _p(f"{mc['done']}/{metrics['m_total']}", ParagraphStyle("k4", parent=title_style, fontSize=14, textColor=EMERALD_600)),
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[45.5 * mm] * 4)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.8, SLATE_200),
                ("LINEBEFORE", (1, 0), (-1, -1), 0.6, SLATE_200),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 10))

    # 3. Visual Charts & Graphs
    story.append(_p("Visual Analytics & Telemetry", h2_style))

    row1_charts = Table(
        [[_draw_milestone_donut(metrics), _draw_safety_bars(metrics)]],
        colWidths=[91 * mm, 91 * mm],
    )
    row1_charts.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    story.append(row1_charts)

    row2_charts = Table(
        [[_draw_policy_breakdown(metrics), _draw_module_activity(metrics)]],
        colWidths=[91 * mm, 91 * mm],
    )
    row2_charts.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    story.append(row2_charts)
    story.append(_draw_timeline_line_graph(metrics))
    story.append(Spacer(1, 10))

    # 4. Plan Milestones Table
    story.append(_p("Plan Milestones (RESOLVE)", h2_style))
    milestones = report.get("milestones", [])
    if milestones:
        m_rows = [[_p("#", cell_bold), _p("Milestone", cell_bold), _p("State", cell_bold)]]
        for idx, m in enumerate(milestones, start=1):
            m_rows.append(
                [
                    _p(str(idx), body_style),
                    _p(str(m.get("title", "")), body_style),
                    _p(str(m.get("state", "")).upper(), cell_bold),
                ]
            )
        m_table = Table(m_rows, colWidths=[12 * mm, 136 * mm, 34 * mm], repeatRows=1)
        m_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), SLATE_100),
                    ("BOX", (0, 0), (-1, -1), 0.7, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(m_table)
    else:
        story.append(_p("No milestones recorded for this task.", small_muted))

    # 5. Security Alerts & Blocked Actions
    story.append(_p("Security Alerts & Intercepted Actions (AEGIS)", h2_style))
    alerts = report.get("security_alerts", [])
    blocked = report.get("blocked_actions", [])
    if alerts or blocked:
        sec_rows = [[_p("Type / Severity", cell_bold), _p("Summary & Reason (Redacted)", cell_bold)]]
        for al in alerts:
            sec_rows.append(
                [
                    _p(f"ALERT ({str(al.get('severity', 'info')).upper()})", cell_bold),
                    _p(f"{al.get('title', '')}: {al.get('reason', '')}", body_style),
                ]
            )
        for blk in blocked:
            sec_rows.append(
                [
                    _p(f"BLOCKED ({blk.get('action_type', '')})", cell_bold),
                    _p(f"Target: {blk.get('target', '')} — {blk.get('reason') or blk.get('summary', '')}", body_style),
                ]
            )
        sec_table = Table(sec_rows, colWidths=[38 * mm, 144 * mm], repeatRows=1)
        sec_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), SLATE_100),
                    ("BOX", (0, 0), (-1, -1), 0.7, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(sec_table)
    else:
        story.append(_p("No security alerts or blocked actions recorded.", small_muted))

    # 6. Recovered Errors
    recovered = report.get("recovered_errors", [])
    if recovered:
        story.append(_p("Recovered Errors", h2_style))
        rec_rows = [[_p("Error Summary", cell_bold), _p("Recovery Action", cell_bold)]]
        for err in recovered:
            rec_rows.append(
                [
                    _p(str(err.get("summary", "")), body_style),
                    _p(str(err.get("recovery_summary", "")), body_style),
                ]
            )
        rec_table = Table(rec_rows, colWidths=[70 * mm, 112 * mm], repeatRows=1)
        rec_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), SLATE_100),
                    ("BOX", (0, 0), (-1, -1), 0.7, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(rec_table)

    # 7. Captured Browser Evidence Screenshots
    valid_shots = []
    for shot in metrics["screenshots"]:
        img_path = (screenshots_dir / f"{shot['screenshot_id']}.png").resolve()
        if img_path.is_file() and img_path.parent == screenshots_dir.resolve():
            valid_shots.append((shot, img_path))

    if valid_shots:
        story.append(_p("Sanitized Browser Evidence Frames", h2_style))
        shot_rows = []
        pair: List[Any] = []
        for shot, img_path in valid_shots:
            cell_content = [
                RLImage(str(img_path), width=84 * mm, height=47.25 * mm),
                Spacer(1, 3),
                _p(str(shot["title"]), cell_bold),
            ]
            if shot["url"]:
                cell_content.append(_p(str(shot["url"]), small_muted))
            pair.append(cell_content)
            if len(pair) == 2:
                shot_rows.append(pair)
                pair = []
        if pair:
            pair.append([_p("", body_style)])
            shot_rows.append(pair)

        shot_table = Table(shot_rows, colWidths=[91 * mm, 91 * mm])
        shot_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(shot_table)

    # 8. Full Action & Event Timeline (auto-flows across unlimited pages)
    story.append(_p("Complete Redacted Event & Action Timeline", h2_style))
    timeline = report.get("timeline", [])
    if timeline:
        tl_rows = [
            [
                _p("Seq", cell_bold),
                _p("Time", cell_bold),
                _p("Source", cell_bold),
                _p("Event", cell_bold),
                _p("Details (Redacted)", cell_bold),
            ]
        ]
        for evt in timeline:
            d = evt.get("data", {})
            etype = str(evt.get("type", ""))
            detail_parts = []
            if etype == "action_logged":
                detail_parts.append(f"[{d.get('action_type', '')} | {d.get('decision', '')} -> {d.get('outcome', '')}]")
                if d.get("target"):
                    detail_parts.append(f"Target: {d.get('target')}")
                if d.get("summary"):
                    detail_parts.append(str(d.get("summary")))
                if d.get("reason"):
                    detail_parts.append(f"Reason: {d.get('reason')}")
            elif etype == "status_changed":
                detail_parts.append(f"Status -> {d.get('status', '')}")
                if d.get("message"):
                    detail_parts.append(str(d.get("message")))
            elif etype == "milestone_updated":
                detail_parts.append(f"{d.get('title', '')} -> {d.get('state', '')}")
            elif etype == "security_alert":
                detail_parts.append(f"[{str(d.get('severity', '')).upper()}] {d.get('title', '')} — {d.get('reason', '')}")
            elif etype == "approval_requested":
                detail_parts.append(f"{d.get('title', '')} (Destination: {d.get('destination', '')})")
            elif etype == "approval_resolved":
                detail_parts.append(f"Decision: {d.get('decision', '')}")
            elif etype == "error_recovered":
                detail_parts.append(f"{d.get('summary', '')} -> {d.get('recovery_summary', '')}")
            elif etype == "claim_verified":
                detail_parts.append(f"Ref: {d.get('claim_reference', '')} ({d.get('outcome', '')}) — {d.get('notes', '')}")
            elif etype == "browser_frame":
                detail_parts.append(f"{d.get('title', '')} ({d.get('url', '')})")
            else:
                detail_parts.append(str(d.get("note") or d.get("message") or etype))

            tl_rows.append(
                [
                    _p(f"#{evt.get('seq', '')}", body_style),
                    _p(_short_time(str(evt.get("timestamp", ""))), body_style),
                    _p(str(evt.get("source", "")), cell_bold),
                    _p(etype, body_style),
                    _p(" ".join(detail_parts), body_style),
                ]
            )

        tl_table = Table(
            tl_rows,
            colWidths=[12 * mm, 20 * mm, 22 * mm, 32 * mm, 96 * mm],
            repeatRows=1,
        )
        tl_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), SLATE_100),
                    ("BOX", (0, 0), (-1, -1), 0.7, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(tl_table)
    else:
        story.append(_p("No events recorded yet.", small_muted))

    doc.build(story, onFirstPage=draw_page_chrome, onLaterPages=draw_page_chrome)
    return buf.getvalue()
