"""Professional A4 PDF flight report generation with ReportLab."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..constants import STATUS_LABELS

NAVY = colors.HexColor("#0d1727")
INK = colors.HexColor("#101c2c")
MUTED = colors.HexColor("#5d6f85")
ACCENT = colors.HexColor("#0e7490")
LINE = colors.HexColor("#dbe4f0")
SOFT = colors.HexColor("#f2f6fb")

PAGE_SIZE = landscape(A4)
MARGIN_X = 14 * mm
MARGIN_TOP = 26 * mm
MARGIN_BOTTOM = 18 * mm


def _timestamp(value) -> str:
    return value.strftime("%d %b %Y %H:%M") if value else "—"


def _flight_time(value) -> str:
    return value.strftime("%d %b %H:%M") if value else "—"


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("Otitle", parent=base["Title"], fontName="Helvetica-Bold",
                                fontSize=17, leading=21, textColor=INK, alignment=TA_LEFT, spaceAfter=2),
        "subtitle": ParagraphStyle("Osub", parent=base["Normal"], fontName="Helvetica",
                                   fontSize=9, leading=12, textColor=MUTED),
        "section": ParagraphStyle("Osect", parent=base["Normal"], fontName="Helvetica-Bold",
                                  fontSize=10, leading=13, textColor=ACCENT, spaceBefore=6, spaceAfter=4),
        "cell": ParagraphStyle("Ocell", parent=base["Normal"], fontName="Helvetica",
                               fontSize=7.2, leading=9, textColor=INK),
        "cellhead": ParagraphStyle("Ochead", parent=base["Normal"], fontName="Helvetica-Bold",
                                   fontSize=7.2, leading=9, textColor=colors.white),
        "note": ParagraphStyle("Onote", parent=base["Normal"], fontName="Helvetica-Oblique",
                               fontSize=7.4, leading=10, textColor=MUTED),
    }


class _NumberedCanvas(pdfcanvas.Canvas):
    """Two-pass canvas so every page can show "Page X of Y"."""

    def __init__(self, *args, **kwargs):
        self._report_meta = kwargs.pop("report_meta", {})
        pdfcanvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_states = []

    def showPage(self):
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_states)
        for state in self._saved_states:
            self.__dict__.update(state)
            self._draw_chrome(total)
            pdfcanvas.Canvas.showPage(self)
        pdfcanvas.Canvas.save(self)

    def _draw_chrome(self, total_pages: int):
        width, height = PAGE_SIZE
        meta = self._report_meta

        # Header band
        self.setFillColor(NAVY)
        self.rect(0, height - 20 * mm, width, 20 * mm, stroke=0, fill=1)

        # Logo mark
        self.setStrokeColor(colors.HexColor("#22d3ee"))
        self.setLineWidth(1.2)
        self.circle(MARGIN_X + 6 * mm, height - 10 * mm, 5.6 * mm, stroke=1, fill=0)
        self.circle(MARGIN_X + 6 * mm, height - 10 * mm, 2.2 * mm, stroke=1, fill=0)
        self.line(MARGIN_X + 6 * mm, height - 10 * mm, MARGIN_X + 9.6 * mm, height - 12.4 * mm)
        self.setFillColor(colors.HexColor("#22d3ee"))
        self.circle(MARGIN_X + 6 * mm, height - 10 * mm, 0.75 * mm, stroke=0, fill=1)

        self.setFillColor(colors.white)
        self.setFont("Helvetica-Bold", 11)
        self.drawString(MARGIN_X + 15 * mm, height - 8.6 * mm, "OATMS")
        self.setFont("Helvetica", 6.6)
        self.setFillColor(colors.HexColor("#a9bcd4"))
        self.drawString(MARGIN_X + 15 * mm, height - 12 * mm, "ONLINE AIR TRAFFIC MANAGEMENT SYSTEM")

        self.setFont("Helvetica-Bold", 9)
        self.setFillColor(colors.white)
        self.drawRightString(width - MARGIN_X, height - 8.6 * mm, meta.get("report_title", "Flight report"))
        self.setFont("Helvetica", 6.8)
        self.setFillColor(colors.HexColor("#a9bcd4"))
        self.drawRightString(width - MARGIN_X, height - 12 * mm,
                             "Generated " + meta.get("generated_at", "") + " UTC  ·  " + meta.get("generated_by", ""))

        # Footer
        self.setStrokeColor(LINE)
        self.setLineWidth(0.5)
        self.line(MARGIN_X, 14 * mm, width - MARGIN_X, 14 * mm)
        self.setFont("Helvetica", 6.6)
        self.setFillColor(MUTED)
        self.drawString(MARGIN_X, 10 * mm,
                        "Educational simulation only. All flights and advisories are fictional. "
                        "Not for real aircraft operations.")
        self.drawRightString(width - MARGIN_X, 10 * mm, f"Page {self._pageNumber} of {total_pages}")


def build_pdf(report: dict, generated_by: str) -> bytes:
    buffer = BytesIO()
    styles = _styles()
    generated_at = report["generated_at"]

    doc = SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOTTOM,
        title=f"OATMS {report['title']}",
        author="OATMS",
        subject="Educational air traffic management simulation report",
    )

    story = []
    story.append(Paragraph(report["title"], styles["title"]))
    story.append(Paragraph(
        f"Report generated {_timestamp(generated_at)} UTC by {generated_by}. "
        f"Records in this report: {report['summary']['total']}.",
        styles["subtitle"],
    ))
    story.append(Spacer(1, 6))

    # Filters
    filter_rows = [[Paragraph("Filter", styles["cellhead"]), Paragraph("Value", styles["cellhead"])]]
    for label, value in report["filters"]:
        filter_rows.append([Paragraph(str(label), styles["cell"]), Paragraph(str(value), styles["cell"])])
    filter_rows.append([Paragraph("Generated by", styles["cell"]), Paragraph(generated_by, styles["cell"])])
    filter_rows.append([Paragraph("Generated at (UTC)", styles["cell"]),
                        Paragraph(_timestamp(generated_at), styles["cell"])])
    filter_table = Table(filter_rows, colWidths=[38 * mm, 120 * mm], repeatRows=1)
    filter_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BACKGROUND", (0, 1), (0, -1), SOFT),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ]))

    summary = report["summary"]
    summary_rows = [
        [Paragraph("Summary", styles["cellhead"]), Paragraph("Count", styles["cellhead"]),
         Paragraph("Status", styles["cellhead"]), Paragraph("Count", styles["cellhead"])],
        [Paragraph("Total records", styles["cell"]), Paragraph(str(summary["total"]), styles["cell"]),
         Paragraph("Landed", styles["cell"]), Paragraph(str(summary["landed"]), styles["cell"])],
        [Paragraph("Arrivals", styles["cell"]), Paragraph(str(summary["arrivals"]), styles["cell"]),
         Paragraph("Delayed", styles["cell"]), Paragraph(str(summary["delayed"]), styles["cell"])],
        [Paragraph("Departures", styles["cell"]), Paragraph(str(summary["departures"]), styles["cell"]),
         Paragraph("Cancelled", styles["cell"]), Paragraph(str(summary["cancelled"]), styles["cell"])],
        [Paragraph("Active flights", styles["cell"]), Paragraph(str(summary["active"]), styles["cell"]),
         Paragraph("Runway assigned", styles["cell"]), Paragraph(str(summary["with_runway"]), styles["cell"])],
        [Paragraph("Airlines", styles["cell"]), Paragraph(str(summary["airlines"]), styles["cell"]),
         Paragraph("", styles["cell"]), Paragraph("", styles["cell"])],
    ]
    summary_table = Table(summary_rows, colWidths=[40 * mm, 20 * mm, 40 * mm, 20 * mm], repeatRows=1)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BACKGROUND", (0, 1), (0, -1), SOFT),
        ("BACKGROUND", (2, 1), (2, -1), SOFT),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ]))

    story.append(KeepTogether([Paragraph("Report parameters", styles["section"]), filter_table]))
    story.append(Spacer(1, 6))
    story.append(KeepTogether([Paragraph("Summary statistics", styles["section"]), summary_table]))
    story.append(Spacer(1, 8))

    # Flight table
    header = [
        Paragraph("Flight", styles["cellhead"]),
        Paragraph("Airline / aircraft", styles["cellhead"]),
        Paragraph("Route", styles["cellhead"]),
        Paragraph("Op", styles["cellhead"]),
        Paragraph("Sched departure", styles["cellhead"]),
        Paragraph("Sched arrival", styles["cellhead"]),
        Paragraph("Actual departure", styles["cellhead"]),
        Paragraph("Actual arrival", styles["cellhead"]),
        Paragraph("Runway", styles["cellhead"]),
        Paragraph("Gate", styles["cellhead"]),
        Paragraph("Status", styles["cellhead"]),
    ]
    rows = [header]
    for flight in report["flights"]:
        rows.append([
            Paragraph(flight.flight_no, styles["cell"]),
            Paragraph(f"{flight.airline}<br/>{flight.aircraft_type}", styles["cell"]),
            Paragraph(f"{flight.origin} → {flight.destination}", styles["cell"]),
            Paragraph("ARR" if flight.direction == "arrival" else "DEP", styles["cell"]),
            Paragraph(_flight_time(flight.scheduled_departure), styles["cell"]),
            Paragraph(_flight_time(flight.scheduled_arrival), styles["cell"]),
            Paragraph(_flight_time(flight.actual_departure), styles["cell"]),
            Paragraph(_flight_time(flight.actual_arrival), styles["cell"]),
            Paragraph(report["runways"].get(flight.runway_id, "—"), styles["cell"]),
            Paragraph(flight.gate or "—", styles["cell"]),
            Paragraph(STATUS_LABELS.get(flight.status, flight.status.title()), styles["cell"]),
        ])

    if len(rows) == 1:
        rows.append([Paragraph("No flight records matched the selected filters.", styles["cell"])] + [""] * 10)

    col_widths = [20 * mm, 36 * mm, 26 * mm, 10 * mm, 26 * mm, 26 * mm, 26 * mm, 26 * mm, 14 * mm, 12 * mm, 20 * mm]
    flight_table = Table(rows, colWidths=col_widths, repeatRows=1)
    flight_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))

    story.append(Paragraph("Flight records", styles["section"]))
    story.append(flight_table)
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "Notes: all times are UTC. Runway assignments and statuses are simulation values stored in the "
        "application database at the time of generation. This document is produced for an educational "
        "Software Engineering project and must not be used for operational decisions.",
        styles["note"],
    ))

    meta = {
        "report_title": report["title"],
        "generated_at": _timestamp(generated_at),
        "generated_by": generated_by,
    }

    def make_canvas(*args, **kwargs):
        kwargs["report_meta"] = meta
        return _NumberedCanvas(*args, **kwargs)

    doc.build(story, canvasmaker=make_canvas)
    return buffer.getvalue()
