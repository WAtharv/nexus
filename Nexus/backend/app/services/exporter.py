import csv
import json
import re
from datetime import datetime, timezone
from io import BytesIO, StringIO
from typing import Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch, mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.record import LiteratureRecordDoc
from app.models.run import SearchRunDoc

# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

_styles = getSampleStyleSheet()
_snippet_style = ParagraphStyle("Snippet", parent=_styles["Italic"], leftIndent=2, rightIndent=2)
_summary_style = ParagraphStyle("ExecSummary", parent=_styles["Normal"], leading=14, spaceAfter=2)
_badge_style = ParagraphStyle(
    "Badge", parent=_styles["Normal"], textColor=colors.white, fontSize=7.5, leading=9, alignment=1
)

_TIER_COLORS = {
    "HIGH": colors.HexColor("#2E7D32"),
    "MODERATE": colors.HexColor("#F9A825"),
    "LOW": colors.HexColor("#C62828"),
}
_DOC_TYPE_COLORS = {
    "PAPER": colors.HexColor("#1565C0"),
    "PATENT": colors.HexColor("#6A1B9A"),
    "REVIEW": colors.HexColor("#00838F"),
    "NEWS": colors.HexColor("#EF6C00"),
}
_BAR_WIDTH_POINTS = 160
_BAR_TRACK_COLOR = colors.HexColor("#E0E0E0")
_SNIPPET_BG = colors.HexColor("#FFF6DA")
_SNIPPET_BORDER = colors.HexColor("#E0C97F")


def _badge(text: str, bg_color) -> Table:
    badge = Table([[Paragraph(text, _badge_style)]], colWidths=[0.85 * inch], rowHeights=[14])
    badge.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg_color),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return badge


def _badge_row(record: LiteratureRecordDoc) -> Table:
    tier_badge = _badge(record.confidenceTier, _TIER_COLORS.get(record.confidenceTier, colors.grey))
    doc_type_badge = _badge(record.docType, _DOC_TYPE_COLORS.get(record.docType, colors.grey))
    row = Table([[tier_badge, doc_type_badge]], colWidths=[0.95 * inch, 0.95 * inch])
    row.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return row


def _executive_summary(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> str:
    channels = f"'{run.channel_a}'"
    if run.channel_b:
        channels += f" and '{run.channel_b}'"
    if run.channel_c:
        channels += f" (refined by '{run.channel_c}')"

    span = ""
    if run.originYear and run.latestYear:
        span = f" spanning {run.originYear}-{run.latestYear}" if run.originYear != run.latestYear else f" in {run.originYear}"

    doc_type_counts: Dict[str, int] = {}
    for record in records:
        doc_type_counts[record.docType] = doc_type_counts.get(record.docType, 0) + 1
    breakdown = ", ".join(
        f"{count} {doc_type.lower()}{'s' if count != 1 else ''}"
        for doc_type, count in sorted(doc_type_counts.items(), key=lambda kv: kv[1], reverse=True)
    )

    high_pct = (run.highConfidence / run.recordsPulled * 100) if run.recordsPulled else 0.0

    return (
        f"This report correlates {channels} across {run.recordsPulled} sourced records{span}, "
        f"of which {breakdown or 'none'} met the relevance threshold. "
        f"{run.highConfidence} record(s) ({high_pct:.0f}%) scored High confidence, with "
        f"{run.relationHits} record(s) showing a direct textual link between the search terms. "
        f"The sweep completed in {run.sweepTimeSeconds:.1f}s."
    )


def _confidence_bar(score: float, tier: str) -> Table:
    filled = max(0, min(round(score * _BAR_WIDTH_POINTS), _BAR_WIDTH_POINTS))
    empty = _BAR_WIDTH_POINTS - filled
    fill_color = _TIER_COLORS.get(tier, colors.grey)

    # A single-row, two-cell table used purely as a colored progress bar -
    # reportlab has no native gauge/meter flowable.
    bar = Table([["", ""]], colWidths=[filled or 0.01, empty or 0.01], rowHeights=[6])
    bar.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), fill_color),
                ("BACKGROUND", (1, 0), (1, 0), _BAR_TRACK_COLOR),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return bar


def _highlighted_sentence(sentence: str) -> Table:
    box = Table([[Paragraph(sentence, _snippet_style)]], colWidths=[6.4 * inch])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _SNIPPET_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, _SNIPPET_BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return box


def export_as_pdf(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, title="RAMANLINK-ENG Correlation Report", topMargin=18 * mm, bottomMargin=18 * mm
    )
    story = []

    # Header
    story.append(Paragraph("RAMANLINK-ENG Correlation Report", _styles["Title"]))
    story.append(Spacer(1, 4))
    channel_line = f"Channel A: <b>{run.channel_a}</b> &nbsp;|&nbsp; Channel B: <b>{run.channel_b}</b>"
    if run.channel_c:
        channel_line += f" &nbsp;|&nbsp; Channel C: <b>{run.channel_c}</b>"
    story.append(Paragraph(channel_line, _styles["Heading3"]))
    story.append(Spacer(1, 2))

    # Metadata
    story.append(
        Paragraph(
            f"Run ID: {run.id} &nbsp;|&nbsp; Created: {run.createdAt.strftime('%Y-%m-%d %H:%M UTC')} "
            f"&nbsp;|&nbsp; Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            _styles["Normal"],
        )
    )
    story.append(Spacer(1, 12))

    # Executive summary
    story.append(Paragraph("Executive Summary", _styles["Heading2"]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_executive_summary(run, records), _summary_style))
    story.append(Spacer(1, 14))

    # Telemetry
    story.append(Paragraph("Telemetry", _styles["Heading2"]))
    story.append(Spacer(1, 4))
    telemetry_rows = [
        ["Records Pulled", str(run.recordsPulled), "Passed Gate", str(run.passedGate)],
        ["High Confidence", str(run.highConfidence), "Moderate Confidence", str(run.moderateConfidence)],
        ["Low Confidence", str(run.lowConfidence), "Relation Hits", str(run.relationHits)],
        ["Origin Year", str(run.originYear or "n/a"), "Latest Year", str(run.latestYear or "n/a")],
        ["Sweep Time (s)", f"{run.sweepTimeSeconds:.2f}", "Status", run.status],
    ]
    telemetry_table = Table(telemetry_rows, colWidths=[1.6 * inch, 1.1 * inch, 1.7 * inch, 1.1 * inch])
    telemetry_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                ("BACKGROUND", (2, 0), (2, -1), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ]
        )
    )
    story.append(telemetry_table)
    story.append(Spacer(1, 18))

    # Records
    story.append(Paragraph("Correlated Records", _styles["Heading2"]))
    story.append(Spacer(1, 6))

    for record in records:
        story.append(Paragraph(record.title, _styles["Heading4"]))
        story.append(Spacer(1, 2))
        story.append(_badge_row(record))
        story.append(Spacer(1, 3))
        meta = (
            f"Source: {record.sourceName} | Year: {record.publicationYear or 'n/a'} | "
            f"Citations: {record.citations} | Category: {record.applicationCategory or 'n/a'}"
        )
        story.append(Paragraph(meta, _styles["Normal"]))
        story.append(Spacer(1, 3))
        story.append(
            Paragraph(
                f"Confidence: {record.confidenceTier} ({record.confidenceScore * 100:.0f}%)",
                _styles["Normal"],
            )
        )
        story.append(Spacer(1, 2))
        story.append(_confidence_bar(record.confidenceScore, record.confidenceTier))
        story.append(Spacer(1, 5))

        if record.extractedSentence:
            story.append(_highlighted_sentence(record.extractedSentence))

        story.append(Spacer(1, 14))

    doc.build(story)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

CSV_COLUMNS = ["Title", "Authors", "Year", "Source", "Citations", "Confidence", "Tier", "Snippet", "URL"]


def export_as_csv(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> bytes:
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for record in records:
        writer.writerow(
            [
                record.title,
                "; ".join(record.authors),
                record.publicationYear or "",
                record.sourceName,
                record.citations,
                f"{record.confidenceScore * 100:.1f}%",
                record.confidenceTier,
                record.extractedSentence or "",
                record.documentUrl or record.pdfUrl or "",
            ]
        )
    return buffer.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def export_as_json(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> bytes:
    payload = {
        "telemetry": json.loads(run.model_dump_json()),
        "records": [json.loads(record.model_dump_json()) for record in records],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# BibTeX
# ---------------------------------------------------------------------------

_CITEKEY_SANITIZE_PATTERN = re.compile(r"[^a-zA-Z0-9]")
_BIBTEX_ESCAPE_TABLE = str.maketrans({"&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$"})


def _escape_bibtex(text: str) -> str:
    return text.translate(_BIBTEX_ESCAPE_TABLE) if text else text


def _citation_key(record: LiteratureRecordDoc, index: int) -> str:
    author_token = "anon"
    if record.authors:
        surname = record.authors[0].split()[-1] if record.authors[0].split() else record.authors[0]
        sanitized = _CITEKEY_SANITIZE_PATTERN.sub("", surname).lower()
        author_token = sanitized or "anon"
    year_token = str(record.publicationYear) if record.publicationYear else "nd"
    return f"{author_token}{year_token}_{index}"


def export_as_bibtex(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> bytes:
    lines: List[str] = []

    for index, record in enumerate(records, start=1):
        is_article = bool(record.doi)
        entry_type = "article" if is_article else "misc"
        key = _citation_key(record, index)
        authors = " and ".join(record.authors) if record.authors else "Unknown"
        url = record.documentUrl or record.pdfUrl

        note_parts = []
        if record.patentMetadata and record.patentMetadata.patentNumber:
            note_parts.append(f"Identifier: {record.patentMetadata.patentNumber}")
        note_parts.append(f"RAMANLINK-ENG confidence: {record.confidenceTier} ({record.confidenceScore * 100:.0f}%)")

        lines.append(f"@{entry_type}{{{key},")
        lines.append(f"  title        = {{{_escape_bibtex(record.title)}}},")
        lines.append(f"  author       = {{{_escape_bibtex(authors)}}},")
        if record.publicationYear:
            lines.append(f"  year         = {{{record.publicationYear}}},")
        if is_article:
            lines.append(f"  journal      = {{{_escape_bibtex(record.sourceName)}}},")
        else:
            lines.append(f"  howpublished = {{{_escape_bibtex(record.sourceName)}}},")
        if record.doi:
            lines.append(f"  doi          = {{{record.doi}}},")
        if url:
            lines.append(f"  url          = {{{url}}},")
        lines.append(f"  note         = {{{'; '.join(note_parts)}}},")
        lines.append("}")
        lines.append("")

    return "\n".join(lines).encode("utf-8")


# ---------------------------------------------------------------------------
# RIS
# ---------------------------------------------------------------------------

def export_as_ris(run: SearchRunDoc, records: List[LiteratureRecordDoc]) -> bytes:
    lines: List[str] = []

    for record in records:
        if record.doi:
            entry_type = "JOUR"
        elif record.docType == "PATENT":
            entry_type = "PAT"
        else:
            entry_type = "GEN"

        lines.append(f"TY  - {entry_type}")
        lines.append(f"TI  - {record.title}")
        for author in record.authors:
            lines.append(f"AU  - {author}")
        if record.publicationYear:
            lines.append(f"PY  - {record.publicationYear}")
        if record.sourceName:
            lines.append(f"T2  - {record.sourceName}")
        if record.doi:
            lines.append(f"DO  - {record.doi}")
        url = record.documentUrl or record.pdfUrl
        if url:
            lines.append(f"UR  - {url}")
        if record.extractedSentence:
            lines.append(f"N1  - {record.extractedSentence}")
        lines.append(
            f"N2  - RAMANLINK-ENG confidence: {record.confidenceTier} "
            f"({record.confidenceScore * 100:.0f}%) via {record.evidenceType}"
        )
        lines.append("ER  - ")
        lines.append("")

    return "\n".join(lines).encode("utf-8")


# ---------------------------------------------------------------------------
# Dispatch table used by the export route
# ---------------------------------------------------------------------------

EXPORTERS = {
    "pdf": (export_as_pdf, "application/pdf", "pdf"),
    "csv": (export_as_csv, "text/csv", "csv"),
    "json": (export_as_json, "application/json", "json"),
    "bibtex": (export_as_bibtex, "application/x-bibtex", "bib"),
    "ris": (export_as_ris, "application/x-research-info-systems", "ris"),
}
