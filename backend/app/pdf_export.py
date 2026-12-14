"""One-click chronological clinician handoff PDF exporter (ReportLab)."""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from PIL import ImageOps
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.cv.pipeline import DeterministicCVPipeline
from app.models import AnalysisRun, Capture, Episode, Person, Spot
from app.storage import MediaStorage

DISCLAIMER_TEXT = (
    "NON-DIAGNOSTIC NOTICE: This report is a personal longitudinal photography and symptom log "
    "prepared to assist clinician review. Automated measurements and comparative change summaries "
    "are not medical diagnoses and do not replace in-person dermatologic examination."
)


def _safe(text: str | None) -> str:
    return escape(text or "—")


def _fit_rl_image(
    image_path: Path, max_w_mm: float = 65.0, max_h_mm: float = 50.0
) -> RLImage | None:
    if not image_path.is_file():
        return None
    with PILImage.open(image_path) as img:
        oriented = ImageOps.exif_transpose(img).convert("RGB")
        w_px, h_px = oriented.size
        buf = BytesIO()
        oriented.save(buf, format="JPEG", quality=88)
        buf.seek(0)

    if w_px <= 0 or h_px <= 0:
        return None
    aspect = w_px / float(h_px)
    max_w = max_w_mm * mm
    max_h = max_h_mm * mm
    if max_w / max_h > aspect:
        draw_h = max_h
        draw_w = max_h * aspect
    else:
        draw_w = max_w
        draw_h = max_w / aspect
    return RLImage(buf, width=draw_w, height=draw_h)


def _styles():
    base = getSampleStyleSheet()
    title = ParagraphStyle(
        "SkinTitle",
        parent=base["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    h2 = ParagraphStyle(
        "SkinH2",
        parent=base["Heading2"],
        fontSize=11.5,
        textColor=colors.HexColor("#0f766e"),
        spaceBefore=8,
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "SkinBody",
        parent=base["BodyText"],
        fontSize=9.2,
        leading=12.5,
        textColor=colors.HexColor("#1e293b"),
    )
    small = ParagraphStyle(
        "SkinSmall",
        parent=body,
        fontSize=8.0,
        leading=10.5,
        textColor=colors.HexColor("#475569"),
    )
    disclaimer = ParagraphStyle(
        "SkinDisclaimer",
        parent=small,
        textColor=colors.HexColor("#7c2d12"),
        backColor=colors.HexColor("#fff7ed"),
        borderColor=colors.HexColor("#fdba74"),
        borderWidth=0.6,
        borderPadding=5,
    )
    return title, h2, body, small, disclaimer


def build_spot_handoff_pdf(
    person: Person,
    spot: Spot,
    captures: list[Capture],
    analysis_runs: list[AnalysisRun],
    storage: MediaStorage,
) -> bytes:
    """Render a chronological clinician handoff PDF for a single tracked spot."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"skin-health Spot Report - {spot.label}",
    )
    title_st, h2_st, body_st, small_st, disc_st = _styles()
    story: list = []

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    story.append(
        Paragraph(f"skin-health — Longitudinal Spot Summary: {_safe(spot.label)}", title_st)
    )
    person_meta = f"<b>Person:</b> {_safe(person.display_name)}"
    if person.birth_year:
        person_meta += f" · <b>Birth Year:</b> {person.birth_year}"
    if person.skin_type_fitz:
        person_meta += f" · <b>Fitzpatrick:</b> Type {person.skin_type_fitz}"
    person_meta += f" · <b>Generated:</b> {generated}"
    story.append(Paragraph(person_meta, small_st))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(DISCLAIMER_TEXT, disc_st))
    story.append(Spacer(1, 4 * mm))

    # Spot metadata summary table
    meta_rows = [
        ["Spot Label", _safe(spot.label), "Status", _safe(spot.status)],
        [
            "Body Location",
            f"{spot.body_side.upper()} (x={spot.map_x:.2f}, y={spot.map_y:.2f})",
            "Total Captures",
            str(len(captures)),
        ],
        ["Notes", Paragraph(_safe(spot.derm_notes), body_st), "", ""],
    ]
    meta_table = Table(meta_rows, colWidths=[30 * mm, 64 * mm, 28 * mm, 54 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                ("BACKGROUND", (2, 0), (2, 1), colors.HexColor("#f1f5f9")),
                ("SPAN", (1, 2), (3, 2)),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, 1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_table)

    # Latest comparative analysis run (if any)
    if analysis_runs:
        latest_run = analysis_runs[0]
        res = latest_run.result_json or {}
        deltas = res.get("grounded_deltas") or {}
        abcde = res.get("abcde_diff") or {}
        story.append(Paragraph("Latest Comparative Change Summary (Non-Diagnostic)", h2_st))
        summary_lines = [
            f"<b>Review Priority:</b> {_safe(str(res.get('review_priority', '—')))} · "
            f"<b>Model:</b> {_safe(latest_run.model_id)} ({_safe(latest_run.prompt_version)}) · "
            f"<b>Run Date:</b> {latest_run.created_at.strftime('%Y-%m-%d')}",
            f"<b>Summary:</b> {_safe(str(res.get('doctor_handoff_summary', '—')))}",
            (
                f"<b>Measured Deltas:</b> "
                f"Diameter Δ={deltas.get('diameter_change_mm', '—')} mm · "
                f"Area Δ={deltas.get('area_change_pct', '—')}% · "
                f"Embedding Drift={deltas.get('embedding_drift_score', '—')}"
            ),
            (
                f"<b>ABCDE Change Flags:</b> "
                f"Asymmetry={abcde.get('asymmetry_changed')} · "
                f"Border={abcde.get('border_changed')} · "
                f"Color={abcde.get('color_changed')} · "
                f"Diameter={abcde.get('diameter_changed')}"
            ),
        ]
        for line in summary_lines:
            story.append(Paragraph(line, body_st))

    # Chronological capture timeline (oldest -> newest)
    story.append(Paragraph("Chronological Capture Timeline", h2_st))
    ordered = sorted(captures, key=lambda c: c.captured_at)
    pipeline = DeterministicCVPipeline(storage)

    if not ordered:
        story.append(Paragraph("No captures recorded for this spot yet.", small_st))
    else:
        for cap in ordered:
            cal_path = pipeline.calibrated_path_for(person.id, spot.id, cap.id)
            img_path = cal_path if cal_path.is_file() else storage.ensure_thumbnail(cap.raw_path)
            rl_img = _fit_rl_image(img_path, max_w_mm=58.0, max_h_mm=44.0)

            lesion = (cap.cv_metrics_json or {}).get("lesion") or {}
            scale_txt = f"{cap.px_per_mm:.2f} px/mm" if cap.px_per_mm else "Uncalibrated"
            metrics_parts = [
                f"<b>Date:</b> {cap.captured_at.strftime('%Y-%m-%d %H:%M UTC')}",
                f"<b>Shot Type:</b> {cap.shot_type.upper()}",
                f"<b>Scale:</b> {scale_txt}",
            ]
            if cap.quality_score is not None:
                metrics_parts.append(f"<b>QA Score:</b> {round(cap.quality_score * 100)}%")
            if lesion.get("major_axis_mm") is not None:
                metrics_parts.append(
                    f"<b>Major Axis:</b> {lesion['major_axis_mm']:.2f} mm · "
                    f"<b>Area:</b> {lesion.get('area_mm2', '—')} mm²"
                )
            if lesion.get("asymmetry_index") is not None:
                metrics_parts.append(
                    f"<b>Asymmetry:</b> {lesion['asymmetry_index']:.2f} · "
                    f"<b>Compactness:</b> {lesion.get('border_compactness', '—')} · "
                    f"<b>CIELAB ΔE:</b> {lesion.get('cielab_delta_e', '—')}"
                )
            if cap.user_notes:
                metrics_parts.append(f"<b>Notes:</b> {_safe(cap.user_notes)}")
            metrics_parts.append(f"<font size='7'>SHA-256: {cap.sha256[:20]}...</font>")

            right_cell = Paragraph("<br/>".join(metrics_parts), body_st)
            row_table = Table(
                [[rl_img or Paragraph("[Image missing]", small_st), right_cell]],
                colWidths=[62 * mm, 114 * mm],
            )
            row_table.setStyle(
                TableStyle(
                    [
                        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(row_table)
            story.append(Spacer(1, 3 * mm))

    doc.build(story)
    return buf.getvalue()


def build_episode_handoff_pdf(
    person: Person,
    episode: Episode,
    storage: MediaStorage,
) -> bytes:
    """Render a chronological clinician handoff PDF for an episodic rash/symptom log."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"skin-health Episode Report - {episode.body_region}",
    )
    title_st, h2_st, body_st, small_st, disc_st = _styles()
    story: list = []

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    story.append(
        Paragraph(f"skin-health — Episode Summary: {_safe(episode.body_region)}", title_st)
    )
    story.append(
        Paragraph(
            f"<b>Person:</b> {_safe(person.display_name)} · "
            f"<b>Started:</b> {episode.started_at.strftime('%Y-%m-%d')} · "
            f"<b>Resolved:</b> "
            f"{episode.resolved_at.strftime('%Y-%m-%d') if episode.resolved_at else 'Ongoing'} · "
            f"<b>Generated:</b> {generated}",
            small_st,
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(DISCLAIMER_TEXT, disc_st))
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("Symptoms & Suspected Triggers", h2_st))
    story.append(Paragraph(f"<b>Body Region:</b> {_safe(episode.body_region)}", body_st))
    story.append(Paragraph(f"<b>Symptoms:</b> {_safe(episode.symptoms)}", body_st))
    story.append(
        Paragraph(
            f"<b>Suspected Triggers:</b> {_safe(episode.suspected_triggers)}",
            body_st,
        )
    )

    story.append(Paragraph("Treatments Tried & Outcomes", h2_st))
    treatments = episode.treatments_json or []
    if not treatments:
        story.append(Paragraph("No treatments logged.", small_st))
    else:
        rows = [["Treatment", "Dosage / Schedule", "Outcome / Notes"]]
        for tr in treatments:
            rows.append(
                [
                    Paragraph(_safe(tr.get("name")), body_st),
                    Paragraph(_safe(tr.get("dosage")), body_st),
                    Paragraph(_safe(tr.get("outcome") or tr.get("notes")), body_st),
                ]
            )
        t_table = Table(rows, colWidths=[56 * mm, 46 * mm, 74 * mm])
        t_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_table)

    photos = episode.photo_paths or []
    if photos:
        story.append(Paragraph("Episode Photos", h2_st))
        for item in photos:
            raw_path = item.get("raw_path")
            if not raw_path:
                continue
            thumb = storage.ensure_thumbnail(raw_path)
            rl_img = _fit_rl_image(thumb, max_w_mm=62.0, max_h_mm=46.0)
            meta = Paragraph(
                f"<b>Captured:</b> {_safe(str(item.get('captured_at', '—')))}<br/>"
                f"<b>Caption:</b> {_safe(item.get('caption'))}",
                body_st,
            )
            p_table = Table([[rl_img, meta]], colWidths=[66 * mm, 110 * mm])
            p_table.setStyle(
                TableStyle(
                    [
                        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(p_table)
            story.append(Spacer(1, 3 * mm))

    doc.build(story)
    return buf.getvalue()


def build_person_annual_handoff_pdf(
    person: Person,
    spots: list[Spot],
    storage: MediaStorage,
) -> bytes:
    """Render an annual full-body dermatology visit summary packet for a person."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"skin-health Annual Visit Packet - {person.display_name}",
    )
    title_st, h2_st, body_st, small_st, disc_st = _styles()
    story: list = []

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    story.append(
        Paragraph(
            f"skin-health — Annual Dermatology Visit Packet: {_safe(person.display_name)}",
            title_st,
        )
    )
    meta_parts = [f"<b>Person:</b> {_safe(person.display_name)}"]
    if person.birth_year:
        meta_parts.append(f"<b>Birth Year:</b> {person.birth_year}")
    if person.skin_type_fitz:
        meta_parts.append(f"<b>Fitzpatrick:</b> Type {person.skin_type_fitz}")
    meta_parts.append(f"<b>Generated:</b> {generated}")
    story.append(Paragraph(" · ".join(meta_parts), small_st))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(DISCLAIMER_TEXT, disc_st))
    story.append(Spacer(1, 4 * mm))

    tracked = [s for s in spots if s.status in ("active", "monitoring")]
    if not tracked:
        tracked = list(spots)

    story.append(Paragraph(f"Tracked Spots Overview ({len(tracked)} spots)", h2_st))
    if not tracked:
        story.append(Paragraph("No spots recorded yet for this person.", small_st))
        doc.build(story)
        return buf.getvalue()

    overview_rows = [["Spot", "Side (x, y)", "Status", "Shots", "Last Capture", "Latest Size / QA"]]
    for spot in tracked:
        caps = sorted(spot.captures, key=lambda c: c.captured_at)
        latest = caps[-1] if caps else None
        lesion = ((latest.cv_metrics_json or {}).get("lesion") or {}) if latest else {}
        size_str = (
            f"{lesion['major_axis_mm']:.1f} mm"
            if lesion.get("major_axis_mm") is not None
            else "—"
        )
        qa_str = (
            f"QA {round(latest.quality_score * 100)}%"
            if latest and latest.quality_score is not None
            else ""
        )
        overview_rows.append(
            [
                Paragraph(_safe(spot.label), body_st),
                f"{spot.body_side} ({spot.map_x:.2f},{spot.map_y:.2f})",
                spot.status,
                str(len(caps)),
                latest.captured_at.strftime("%Y-%m-%d") if latest else "Never",
                f"{size_str} {qa_str}".strip(),
            ]
        )

    ov_table = Table(
        overview_rows,
        colWidths=[44 * mm, 32 * mm, 22 * mm, 14 * mm, 26 * mm, 38 * mm],
    )
    ov_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.0),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(ov_table)
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph("Baseline vs. Latest Close-up Comparisons", h2_st))
    pipeline = DeterministicCVPipeline(storage)

    for spot in tracked:
        closeups = sorted(
            [c for c in spot.captures if c.shot_type == "closeup"],
            key=lambda c: c.captured_at,
        )
        ordered = closeups if closeups else sorted(spot.captures, key=lambda c: c.captured_at)
        latest_run = spot.analysis_runs[0] if spot.analysis_runs else None
        priority = (
            (latest_run.result_json or {}).get("review_priority") if latest_run else None
        )

        header_line = (
            f"<b>{_safe(spot.label)}</b> — {spot.body_side.upper()} "
            f"({spot.map_x:.2f}, {spot.map_y:.2f}) · Status: {spot.status}"
        )
        if priority:
            header_line += f" · Latest Comparative Flag: <b>{_safe(str(priority))}</b>"
        story.append(Paragraph(header_line, body_st))
        if spot.derm_notes:
            story.append(Paragraph(f"<i>Notes:</i> {_safe(spot.derm_notes)}", small_st))

        if not ordered:
            story.append(Paragraph("No captures recorded yet.", small_st))
            story.append(Spacer(1, 2 * mm))
            continue

        baseline = ordered[0]
        latest = ordered[-1]

        def _cap_img(cap: Capture, sid: str = spot.id):
            cal = pipeline.calibrated_path_for(person.id, sid, cap.id)
            src = cal if cal.is_file() else storage.ensure_thumbnail(cap.raw_path)
            return _fit_rl_image(src, max_w_mm=52.0, max_h_mm=38.0)

        if baseline.id == latest.id:
            row = [
                [
                    _cap_img(baseline) or Paragraph("[Missing]", small_st),
                    Paragraph(
                        f"<b>Single Capture:</b> {baseline.captured_at.strftime('%Y-%m-%d')}<br/>"
                        f"<b>Shot:</b> {baseline.shot_type}",
                        small_st,
                    ),
                ]
            ]
            tbl = Table(row, colWidths=[58 * mm, 118 * mm])
        else:
            row = [
                [
                    _cap_img(baseline) or Paragraph("[Missing]", small_st),
                    _cap_img(latest) or Paragraph("[Missing]", small_st),
                    Paragraph(
                        f"<b>Baseline:</b> {baseline.captured_at.strftime('%Y-%m-%d')}<br/>"
                        f"<b>Latest:</b> {latest.captured_at.strftime('%Y-%m-%d')}<br/>"
                        f"<b>Total shots:</b> {len(ordered)}",
                        small_st,
                    ),
                ]
            ]
            tbl = Table(row, colWidths=[58 * mm, 58 * mm, 60 * mm])

        tbl.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 3 * mm))

    doc.build(story)
    return buf.getvalue()
