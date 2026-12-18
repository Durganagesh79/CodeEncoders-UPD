from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..schemas import AnalysisResult, DeliverableStatus, RequirementStatus


def _safe(text: str | None) -> str:
    return escape(text or "")


def generate_brief_pdf(analysis: AnalysisResult) -> bytes:
    """
    Generate a clean, branded BriefReady draft PDF including:
    - BriefReady branding & DRAFT notice
    - Project title & overview
    - Confirmed, unclear, and missing requirements
    - Deliverables checklist
    - Clarification questions
    - Generation date
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        rightMargin=0.7 * inch,
        leftMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.7 * inch,
        title=f"BriefReady - {analysis.project_title}",
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#172554")
    blue = colors.HexColor("#2563EB")
    slate = colors.HexColor("#475569")
    border = colors.HexColor("#E2E8F0")

    title_style = ParagraphStyle(
        "BriefTitle",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        textColor=navy,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "BriefSub",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=slate,
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=navy,
        spaceBefore=12,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "BriefBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    draft_style = ParagraphStyle(
        "DraftBanner",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#92400E"),
    )

    story = []

    # Header
    story.append(
        Paragraph(
            f"<b>BriefReady</b> &nbsp;|&nbsp; <font color='#2563EB'>Verified Project Brief (DRAFT)</font>",
            subtitle_style,
        )
    )
    story.append(Paragraph(_safe(analysis.project_title), title_style))
    story.append(
        Paragraph(
            f"Generated: {_safe(analysis.generated_at[:10])} &nbsp;&bull;&nbsp; "
            f"Completeness Score: {analysis.completeness.score}% &nbsp;&bull;&nbsp; "
            f"Analysis Mode: {_safe(analysis.analysis_mode.value.upper())}",
            subtitle_style,
        )
    )

    # Draft verification notice
    banner_tbl = Table(
        [
            [
                Paragraph(
                    f"<b>DRAFT FOR CLIENT VERIFICATION:</b> {_safe(analysis.disclaimer)}",
                    draft_style,
                )
            ]
        ],
        colWidths=[7.1 * inch],
    )
    banner_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#F59E0B")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(banner_tbl)
    story.append(Spacer(1, 10))

    # Project Overview
    story.append(Paragraph("Project Overview", h2_style))
    story.append(
        Paragraph(
            f"<b>Type:</b> {_safe(analysis.project_info.project_type or 'To be confirmed.')}<br/>"
            f"<b>Objective:</b> {_safe(analysis.project_info.main_objective or 'To be confirmed.')}<br/>"
            f"<b>Target Audience:</b> {_safe(analysis.project_info.target_audience or 'To be confirmed.')}",
            body_style,
        )
    )

    # Confirmed Requirements
    confirmed = [r for r in analysis.requirements if r.status == RequirementStatus.CONFIRMED]
    story.append(Paragraph(f"Confirmed Requirements ({len(confirmed)})", h2_style))
    if confirmed:
        for req in confirmed:
            ev = f' — <i>Evidence: "{_safe(req.evidence)}"</i>' if req.evidence else ""
            story.append(Paragraph(f"&bull; <b>{_safe(req.item)}</b>{ev}", body_style))
    else:
        story.append(Paragraph("To be confirmed.", body_style))

    # Unclear Requirements
    unclear = [r for r in analysis.requirements if r.status == RequirementStatus.UNCLEAR]
    story.append(Paragraph(f"Unclear Requirements ({len(unclear)})", h2_style))
    if unclear:
        for req in unclear:
            ev = f' (Source: "{_safe(req.evidence)}")' if req.evidence else ""
            story.append(
                Paragraph(
                    f"&bull; <b>{_safe(req.item)}</b>{_safe(ev)}: {_safe(req.explanation)}",
                    body_style,
                )
            )
    else:
        story.append(Paragraph("None detected.", body_style))

    # Missing Information
    story.append(
        Paragraph(f"Missing Information ({len(analysis.missing_information)})", h2_style)
    )
    if analysis.missing_information:
        for mis in analysis.missing_information:
            story.append(
                Paragraph(
                    f"&bull; <b>{_safe(mis.item)}</b> [{_safe(mis.priority.value.upper())}]: {_safe(mis.why_relevant)}",
                    body_style,
                )
            )
    else:
        story.append(Paragraph("None detected.", body_style))

    # Deliverables Checklist
    story.append(Paragraph("Deliverables Checklist", h2_style))
    agreed_del = [d for d in analysis.deliverables if d.status == DeliverableStatus.CONFIRMED]
    awaiting_del = [
        d for d in analysis.deliverables if d.status == DeliverableStatus.AWAITING_CLARIFICATION
    ]
    if agreed_del:
        story.append(Paragraph("<b>Confirmed Deliverables:</b>", body_style))
        for d in agreed_del:
            mark = "[x]" if d.completed else "[ ]"
            story.append(Paragraph(f"&nbsp;&nbsp;{mark} {_safe(d.task_name)}", body_style))
    if awaiting_del:
        story.append(Paragraph("<b>Decisions Awaiting Clarification:</b>", body_style))
        for d in awaiting_del:
            story.append(Paragraph(f"&nbsp;&nbsp;[ ] {_safe(d.task_name)}", body_style))

    # Clarification Questions
    story.append(
        Paragraph(
            f"Clarification Questions ({len(analysis.clarification_questions)})", h2_style
        )
    )
    if analysis.clarification_questions:
        for q in analysis.clarification_questions:
            story.append(
                Paragraph(
                    f"&bull; <b>[{_safe(q.priority.value.upper())}]</b> {_safe(q.question)}",
                    body_style,
                )
            )
    else:
        story.append(Paragraph("No clarification questions generated.", body_style))

    # Editable Brief Sections summary
    story.append(Paragraph("Structured Brief Sections", h2_style))
    table_data = [["Section", "Summary / Items"]]
    for sec in analysis.brief.sections:
        items_text = "<br/>".join(f"&bull; {_safe(i)}" for i in sec.items)
        cell_html = f"{_safe(sec.content)}" + (f"<br/>{items_text}" if items_text else "")
        table_data.append(
            [Paragraph(f"<b>{_safe(sec.heading)}</b>", body_style), Paragraph(cell_html, body_style)]
        )

    sec_table = Table(table_data, colWidths=[2.1 * inch, 5.0 * inch], repeatRows=1)
    sec_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9.5),
                ("GRID", (0, 0), (-1, -1), 0.5, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(sec_table)

    doc.build(story)
    return buffer.getvalue()

