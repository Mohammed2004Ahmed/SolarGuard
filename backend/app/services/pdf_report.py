"""PDF of a stored report snapshot (spec §9.6, Session 8). ReportLab, A4 portrait, English, tables only.

The PDF is rendered from the snapshot payload alone: nothing is fetched or recalculated here, so the file always
shows exactly the report that was on screen. Every value is formatted by app.core.formatting, which mirrors the
frontend formatting utility, so the screen and the PDF show the same text. No charts of any kind.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any, Sequence
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Flowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core import texts
from app.core.formatting import (
    NA,
    difference_direction,
    fmt_count,
    fmt_kwh,
    fmt_local_datetime,
    fmt_long_date,
    fmt_loss_jod,
    fmt_pct,
    fmt_signed_kwh,
    fmt_signed_pct,
    rounded2,
)

# SolarGuard colours: navy, white, yellow and green; red only for negative values and critical indicators.
NAVY = colors.HexColor("#0B2A5B")
NAVY_SOFT = colors.HexColor("#E8EEF8")
YELLOW = colors.HexColor("#F6B71C")
YELLOW_SOFT = colors.HexColor("#FFF6DB")
GREEN = colors.HexColor("#237F3C")
GREEN_SOFT = colors.HexColor("#E3F4E8")
RED = colors.HexColor("#C62A20")
RED_SOFT = colors.HexColor("#FDE6E3")
AMBER = colors.HexColor("#8A5700")
AMBER_SOFT = colors.HexColor("#FFF1D0")
INK = colors.HexColor("#1B2333")
MUTED = colors.HexColor("#5B6475")
RULE = colors.HexColor("#D5DCE8")
ZEBRA = colors.HexColor("#F5F7FB")

TITLE = "Solar Energy System Report"
SUBTITLE = "System Performance and Analysis"
BRAND = "SolarGuard"
TAGLINE = "Solar Panel Monitoring System"

PAGE_W, PAGE_H = A4
MARGIN_X = 18 * mm
MARGIN_TOP = 16 * mm
MARGIN_BOTTOM = 22 * mm
FIRST_BAND_H = 27 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

_STATUS_STYLE = {
    "Normal": (GREEN, GREEN_SOFT),
    "Warning": (AMBER, AMBER_SOFT),
    "Critical": (RED, RED_SOFT),
}

_BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=10.5, leading=14, textColor=INK, alignment=TA_LEFT)
_CELL = ParagraphStyle("cell", parent=_BASE)
_CELL_BOLD = ParagraphStyle("cellBold", parent=_BASE, fontName="Helvetica-Bold")
_HEAD = ParagraphStyle("head", parent=_BASE, fontName="Helvetica-Bold", fontSize=10, textColor=colors.white)
_TITLE = ParagraphStyle("title", parent=_BASE, fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=NAVY)
_SUBTITLE = ParagraphStyle("subtitle", parent=_BASE, fontSize=12.5, leading=16, textColor=MUTED)
_NOTE = ParagraphStyle("note", parent=_BASE, fontSize=9, leading=12, textColor=MUTED)


def _p(text: str, style: ParagraphStyle = _CELL, color: colors.Color | None = None) -> Paragraph:
    body = escape(text)
    if color is not None:
        body = f'<font color="{color.hexval()}">{body}</font>'
    return Paragraph(body, style)


# --- logo (vector copy of the web logo: sun, tilted solar panel, green arc) -------------------------------------

def _draw_logo(c: rl_canvas.Canvas, x: float, y: float, height: float) -> None:
    """Draw the SolarGuard emblem with its bottom-left corner at (x, y). Geometry from Logo.jsx (230 x 125)."""
    import math

    s = height / 125.0

    def pt(px: float, py: float) -> tuple[float, float]:
        return x + px * s, y + (125 - py) * s

    def poly(points: Sequence[tuple[float, float]], fill: colors.Color) -> None:
        path = c.beginPath()
        first = pt(*points[0])
        path.moveTo(*first)
        for p in points[1:]:
            path.lineTo(*pt(*p))
        path.close()
        c.setFillColor(fill)
        c.drawPath(path, stroke=0, fill=1)

    # sun with rays
    cx, cy, r = 160, 52, 24
    for deg in (-160, -125, -90, -55, -20, 15):
        a = math.radians(deg)
        tip = (cx + math.cos(a) * (r + 16), cy + math.sin(a) * (r + 16))
        b1 = (cx + math.cos(a - 0.17) * (r + 4), cy + math.sin(a - 0.17) * (r + 4))
        b2 = (cx + math.cos(a + 0.17) * (r + 4), cy + math.sin(a + 0.17) * (r + 4))
        poly([tip, b1, b2], colors.HexColor("#F8B31C"))
    c.setFillColor(colors.HexColor("#F59E0B"))
    c.circle(*pt(cx, cy), r * s, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#FFD84A"))
    c.circle(*pt(cx - 4, cy - 4), r * s * 0.72, stroke=0, fill=1)

    # tilted panel and its 5 x 2 cells
    bl, br, tr, tl = (22, 112), (122, 98), (150, 50), (62, 62)
    poly([(20, 114), (124, 100), (153, 48), (60, 60)], colors.HexColor("#0F2F7A"))

    def lerp(a, b, t):
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

    def at(u, v):
        return lerp(lerp(bl, br, u), lerp(tl, tr, u), v)

    cols, rows, gap = 5, 2, 0.06
    for ci in range(cols):
        for ri in range(rows):
            u0, u1 = (ci + gap / 2) / cols, (ci + 1 - gap / 2) / cols
            v0, v1 = (ri + gap) / rows, (ri + 1 - gap) / rows
            poly([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)], colors.HexColor("#1F5FD6"))

    # green arc: quadratic M118 104 Q168 46 222 88 as a cubic
    p0, q, p3 = (118, 104), (168, 46), (222, 88)
    p1 = (p0[0] + 2 * (q[0] - p0[0]) / 3, p0[1] + 2 * (q[1] - p0[1]) / 3)
    p2 = (p3[0] + 2 * (q[0] - p3[0]) / 3, p3[1] + 2 * (q[1] - p3[1]) / 3)
    c.setStrokeColor(colors.HexColor("#2E8B3A"))
    c.setLineWidth(7 * s)
    c.setLineCap(1)
    path = c.beginPath()
    path.moveTo(*pt(*p0))
    path.curveTo(*pt(*p1), *pt(*p2), *pt(*p3))
    c.drawPath(path, stroke=1, fill=0)


# --- page decoration ------------------------------------------------------------------------------------------

class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas: the footer knows the total page count ("Page X of Y")."""

    footer_date = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []

    def showPage(self):  # noqa: N802 - ReportLab API
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        y = MARGIN_BOTTOM - 9 * mm
        self.setStrokeColor(NAVY)
        self.setLineWidth(0.8)
        self.line(MARGIN_X, y + 5 * mm, PAGE_W - MARGIN_X, y + 5 * mm)
        self.setFont("Helvetica-Bold", 8.5)
        self.setFillColor(NAVY)
        self.drawString(MARGIN_X, y, BRAND)
        self.setFont("Helvetica", 8.5)
        self.setFillColor(MUTED)
        self.drawString(MARGIN_X + self.stringWidth(BRAND + " ", "Helvetica-Bold", 8.5), y, f"| {TAGLINE}")
        self.drawCentredString(PAGE_W / 2, y, f"Generated {self.footer_date}")
        self.drawRightString(PAGE_W - MARGIN_X, y, f"Page {self._pageNumber} of {total}")


def _first_page(c: rl_canvas.Canvas, _doc) -> None:
    """Navy brand band with the logo on a white badge."""
    c.saveState()
    top = PAGE_H
    c.setFillColor(NAVY)
    c.rect(0, top - FIRST_BAND_H, PAGE_W, FIRST_BAND_H, stroke=0, fill=1)
    c.setFillColor(YELLOW)
    c.rect(0, top - FIRST_BAND_H - 1.6 * mm, PAGE_W, 1.6 * mm, stroke=0, fill=1)
    badge_h = 19 * mm
    badge_w = badge_h * 1.55
    bx, by = MARGIN_X, top - FIRST_BAND_H / 2 - badge_h / 2
    c.setFillColor(colors.white)
    c.roundRect(bx, by, badge_w, badge_h, 3 * mm, stroke=0, fill=1)
    logo_h = badge_h * 0.82
    _draw_logo(c, bx + (badge_w - logo_h * 230 / 125) / 2, by + (badge_h - logo_h) / 2, logo_h)
    tx = bx + badge_w + 6 * mm
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(tx, top - FIRST_BAND_H / 2 + 1 * mm, BRAND)
    c.setFillColor(YELLOW)
    c.setFont("Helvetica", 11)
    c.drawString(tx, top - FIRST_BAND_H / 2 - 5.5 * mm, TAGLINE)
    c.restoreState()


def _later_pages(c: rl_canvas.Canvas, _doc) -> None:
    c.saveState()
    y = PAGE_H - MARGIN_TOP + 4 * mm
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(NAVY)
    c.drawString(MARGIN_X, y, BRAND)
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawRightString(PAGE_W - MARGIN_X, y, TITLE)
    c.setStrokeColor(YELLOW)
    c.setLineWidth(1.2)
    c.line(MARGIN_X, y - 2.5 * mm, PAGE_W - MARGIN_X, y - 2.5 * mm)
    c.restoreState()


# --- building blocks ------------------------------------------------------------------------------------------

class SectionHeading(Flowable):
    """Section title with a yellow accent bar; kept with the table that follows."""

    def __init__(self, text: str):
        super().__init__()
        self.text = text
        self.height = 10 * mm
        self.keepWithNext = True

    def wrap(self, avail_w, avail_h):
        self.width = avail_w
        return avail_w, self.height

    def draw(self):
        c = self.canv
        c.setFillColor(YELLOW)
        c.rect(0, 2.0 * mm, 1.6 * mm, 5.6 * mm, stroke=0, fill=1)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 13.5)
        c.drawString(4 * mm, 3.1 * mm, self.text)


def data_table(header: Sequence[str], rows: list[list[Any]], col_widths: Sequence[float],
               extra_styles: Sequence[tuple] = (), right_align_col: int | None = None) -> Table:
    """A report table: navy header row repeated on every page, zebra rows, rows never cut (split by row)."""
    data = [[_p(h, _HEAD) for h in header]] + [
        [cell if isinstance(cell, Flowable) else _p(str(cell)) for cell in row] for row in rows
    ]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, RULE),
        ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    table = Table(data, colWidths=list(col_widths), repeatRows=1, splitByRow=1, hAlign="LEFT")
    table.setStyle(TableStyle(style + list(extra_styles)))
    return table


def block(*flowables) -> KeepTogether:
    """Keep a heading and a short table on one page (no orphan rows). A block taller than a page still splits,
    and its table repeats the header row on the next page."""
    return KeepTogether(list(flowables))


def render_flowables(story: list, generated_label: str) -> bytes:
    """Lay out flowables on SolarGuard A4 pages (band on page 1, running header after, footer with
    "Page X of Y" on every page)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOTTOM, title=TITLE, author=BRAND, subject=SUBTITLE, creator=BRAND,
    )
    canvas_cls = type("SolarGuardCanvas", (_NumberedCanvas,), {"footer_date": generated_label})
    first = [Spacer(1, FIRST_BAND_H - MARGIN_TOP + 4 * mm)]
    doc.build(first + story, onFirstPage=_first_page, onLaterPages=_later_pages, canvasmaker=canvas_cls)
    return buf.getvalue()


# --- the report -----------------------------------------------------------------------------------------------

def _period_label(period: dict[str, Any]) -> str:
    span = f"{fmt_long_date(period.get('start'))} – {fmt_long_date(period.get('end'))}"
    if period.get("kind") == "last_n_days":
        return f"{span} (Last {period.get('days')} Days)"
    return f"{span} (Custom Period)"


def performance_change_pct(expected: float | None, actual: float | None) -> float | None:
    """(actual - expected) / expected x 100: positive = increase over expected."""
    if not isinstance(expected, (int, float)) or not isinstance(actual, (int, float)) or expected <= 0:
        return None
    return (actual - expected) / expected * 100.0


def build_story(report: dict[str, Any], tz: ZoneInfo) -> list:
    """All flowables of the report, values from the snapshot only."""
    gen_date, gen_time = fmt_local_datetime(datetime.fromisoformat(report["generated_at"].replace("Z", "+00:00")), tz)
    settings = report.get("settings") or {}
    e = report.get("energy_production") or {}
    a = (report.get("analysis_results") or {}).get("anomaly_detection") or {}
    counts = ((report.get("analysis_results") or {}).get("image_classification") or {}).get("counts") or {}
    loss = report.get("losses_and_recommendations") or {}
    label_w, value_w = CONTENT_W * 0.42, CONTENT_W * 0.58

    story: list = [
        Paragraph(TITLE, _TITLE),
        Spacer(1, 1 * mm),
        Paragraph(SUBTITLE, _SUBTITLE),
        Spacer(1, 4 * mm),
    ]

    # Report details
    capacity = settings.get("capacity_kwp")
    tariff_rate = settings.get("tariff_jod_per_kwh")
    details = [
        ["Report Period", _period_label(report.get("period") or {})],
        ["Report Generated", f"{gen_date}, {gen_time} (Asia/Amman)"],
    ]
    if isinstance(capacity, (int, float)):
        panels = settings.get("panel_count")
        details.append(["System Capacity", f"{capacity:,.2f} kWp" + (f" ({panels} panels)" if panels else "")])
    if settings.get("tariff_type"):
        rate = f" ({tariff_rate:.3f} JOD/kWh)" if isinstance(tariff_rate, (int, float)) else ""
        details.append(["Electricity Tariff", f"{settings['tariff_type']}{rate}"])
    story += [block(SectionHeading("Report Details"), data_table(["Item", "Details"], details, [label_w, value_w])),
              Spacer(1, 5 * mm)]

    if report.get("empty"):
        story += [_p(texts.MSG_REPORT_NO_DATA, _CELL_BOLD), Spacer(1, 4 * mm)]

    # 1. Energy Production
    expected, actual = e.get("expected_kwh"), e.get("actual_kwh")
    diff = actual - expected if isinstance(expected, (int, float)) and isinstance(actual, (int, float)) else None
    change = performance_change_pct(expected, actual)
    diff_color = None if diff is None else (GREEN if difference_direction(diff) == "up" else RED)
    if change is None:
        change_text = NA
    elif fmt_signed_pct(change) == "0.0%":
        change_text = "0.0% (in line with expected)"
    else:
        change_text = f"{fmt_signed_pct(change)} ({'increase' if change > 0 else 'decrease'})"
    change_color = None if change is None or fmt_signed_pct(change) == "0.0%" else (GREEN if change > 0 else RED)
    story += [
        block(
            SectionHeading("Energy Production"),
            data_table(["Metric", "Value"], [
                ["Expected Energy", fmt_kwh(expected)],
                ["Actual Energy", fmt_kwh(actual)],
                ["Production Difference", _p(fmt_signed_kwh(diff), _CELL_BOLD, diff_color)],
                ["Performance Change", _p(change_text, _CELL_BOLD, change_color)],
            ], [label_w, value_w]),
            Spacer(1, 1.2 * mm),
            _p("Production Difference = Actual Energy - Expected Energy for the report period.", _NOTE),
        ),
        Spacer(1, 5 * mm),
    ]

    # 2. Analysis Results
    status = a.get("system_status")
    status_fg, status_bg = _STATUS_STYLE.get(status, (INK, None))
    status_styles = [("BACKGROUND", (1, 1), (1, 1), status_bg)] if status_bg is not None else []
    class_rows = [[cls, fmt_count(counts.get(cls))] for cls in texts.CLASS_NAMES]
    numbers = [counts.get(cls) for cls in texts.CLASS_NAMES]
    total = sum(numbers) if all(isinstance(n, int) for n in numbers) else None
    class_rows.append([_p("Total Images", _CELL_BOLD), _p(fmt_count(total), _CELL_BOLD)])
    last = len(class_rows)
    story += [
        block(
            SectionHeading("Analysis Results"),
            data_table(["System Analysis", "Value"], [
                ["System Status", _p(status or NA, _CELL_BOLD, status_fg if status else None)],
                ["Anomalies Detected", fmt_count(a.get("total_detected_cases"))],
                ["Average Performance Drop", fmt_pct(a.get("average_performance_drop_pct"))],
            ], [label_w, value_w], extra_styles=status_styles),
            Spacer(1, 4 * mm),
            data_table(["Panel Image Classification", "Image Count"], class_rows, [label_w, value_w], extra_styles=[
                ("BACKGROUND", (0, last), (-1, last), NAVY_SOFT),
                ("LINEABOVE", (0, last), (-1, last), 1, NAVY),
            ]),
        ),
        Spacer(1, 5 * mm),
    ]

    # 3. Losses and Recommendations
    loss_value = loss.get("financial_loss_jod")
    loss_color = RED if isinstance(loss_value, (int, float)) and rounded2(max(loss_value, 0.0)) > 0 else NAVY
    rec = loss.get("recommendation")
    story += [
        block(
            SectionHeading("Losses and Recommendations"),
            data_table(["Metric", "Value"], [
                ["Financial Loss", _p(fmt_loss_jod(loss_value),
                                      ParagraphStyle("loss", parent=_CELL_BOLD, fontSize=12.5, leading=16), loss_color)],
                ["Most Common Diagnosis", loss.get("most_frequent_diagnosis") or NA],
                ["Recommendation", _p(rec or NA, _CELL_BOLD)],
            ], [label_w, value_w], extra_styles=[
                ("BACKGROUND", (0, 3), (-1, 3), YELLOW_SOFT),
                ("LINEBEFORE", (0, 3), (0, 3), 3, YELLOW),
            ]),
            Spacer(1, 1.2 * mm),
            _p("Financial Loss = the sum of daily losses, max(0, expected - actual) x tariff; "
               "a day above expectations never offsets another day.", _NOTE),
        ),
    ]

    errors = [m for m in (report.get("errors") or {}).values() if m]
    if errors:
        story += [Spacer(1, 4 * mm)] + [_p(f"Note: {m}", _NOTE) for m in dict.fromkeys(errors)]
    return story


def render_report_pdf(report: dict[str, Any], tz: ZoneInfo) -> bytes:
    gen_date, _ = fmt_local_datetime(datetime.fromisoformat(report["generated_at"].replace("Z", "+00:00")), tz)
    return render_flowables(build_story(report, tz), gen_date)
