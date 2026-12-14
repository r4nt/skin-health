"""Printable 10x10 mm ArUco (DICT_4X4_50) + 18% neutral gray calibration card SVG."""

# Authentic OpenCV cv2.aruco.DICT_4X4_50 4x4 interior bit patterns (1 = white, 0 = black),
# surrounded by a 1-cell solid black border to form the standard 6x6 marker grid.
ARUCO_4X4_50_PATTERNS: dict[int, list[list[int]]] = {
    0: [
        [1, 0, 1, 1],
        [0, 1, 0, 1],
        [0, 0, 1, 1],
        [0, 0, 1, 0],
    ],
    1: [
        [0, 0, 0, 0],
        [1, 1, 1, 1],
        [1, 0, 0, 1],
        [1, 0, 1, 0],
    ],
    2: [
        [0, 0, 1, 1],
        [0, 0, 1, 1],
        [0, 0, 1, 0],
        [1, 1, 0, 1],
    ],
    3: [
        [1, 0, 0, 1],
        [1, 0, 0, 1],
        [0, 1, 0, 0],
        [0, 1, 1, 0],
    ],
}

# sRGB approximation of 18% linear reflectance neutral gray: (0.18^(1/2.2)) * 255 ~= 118 (#767676)
NEUTRAL_18_GRAY_HEX = "#767676"


def _render_aruco_svg(marker_id: int, x_mm: float, y_mm: float, size_mm: float = 10.0) -> str:
    bits = ARUCO_4X4_50_PATTERNS[marker_id]
    cell = size_mm / 6.0
    parts = [
        f'<g id="aruco-4x4-50-id-{marker_id}" transform="translate({x_mm:.3f},{y_mm:.3f})">',
        f'  <rect x="0" y="0" width="{size_mm:.3f}" height="{size_mm:.3f}" fill="#000000"/>',
    ]
    for r_idx, row in enumerate(bits):
        for c_idx, val in enumerate(row):
            if val == 1:
                cx = (c_idx + 1) * cell
                cy = (r_idx + 1) * cell
                parts.append(
                    f'  <rect x="{cx:.4f}" y="{cy:.4f}" '
                    f'width="{cell:.4f}" height="{cell:.4f}" fill="#ffffff"/>'
                )
    parts.append("</g>")
    return "\n".join(parts)


def _render_single_card(marker_id: int, origin_x: float, origin_y: float) -> str:
    """Render one 74mm x 34mm pocket calibration card with 10x10mm ArUco + 18% gray + mm ticks."""
    card_w = 74.0
    card_h = 34.0
    lines: list[str] = [
        (
            f'<g id="calibration-card-{marker_id}" '
            f'transform="translate({origin_x:.2f},{origin_y:.2f})">'
        ),
        # Dashed cut outline
        f'  <rect x="0" y="0" width="{card_w}" height="{card_h}" rx="2" fill="#ffffff" '
        'stroke="#94a3b8" stroke-width="0.25" stroke-dasharray="1.5 1.5"/>',
        # Quiet zone + 10x10 mm ArUco marker
        '  <rect x="3" y="3" width="14" height="14" fill="#ffffff" '
        'stroke="#e2e8f0" stroke-width="0.2"/>',
        _render_aruco_svg(marker_id, x_mm=5.0, y_mm=5.0, size_mm=10.0),
        # 18% neutral gray patch (14mm x 10mm) + white/black reference bars
        f'  <rect x="20" y="5" width="16" height="10" fill="{NEUTRAL_18_GRAY_HEX}" '
        'stroke="#334155" stroke-width="0.15"/>',
        '  <rect x="38" y="5" width="4" height="10" fill="#f8fafc" '
        'stroke="#334155" stroke-width="0.15"/>',
        '  <rect x="43" y="5" width="4" height="10" fill="#0f172a"/>',
        # Cut-out / placement notch guide for placing near lesion
        '  <rect x="51" y="5" width="18" height="18" rx="1.5" fill="none" '
        'stroke="#64748b" stroke-width="0.25" stroke-dasharray="1 1"/>',
        '  <text x="60" y="13.5" text-anchor="middle" font-size="2.3" fill="#64748b" '
        'font-family="sans-serif">Place near</text>',
        '  <text x="60" y="16.5" text-anchor="middle" font-size="2.3" fill="#64748b" '
        'font-family="sans-serif">lesion</text>',
        # Card labels
        f'  <text x="5" y="19.8" font-size="2.2" fill="#0f172a" font-family="monospace">'
        f"ArUco 4x4_50 #{marker_id} (10x10mm)</text>",
        '  <text x="20" y="17.8" font-size="2.0" fill="#334155" font-family="sans-serif">'
        "18% Gray</text>",
        # 40mm fine millimeter ruler along bottom edge of card
        '  <line x1="5" y1="29" x2="45" y2="29" stroke="#0f172a" stroke-width="0.25"/>',
    ]
    for mm in range(41):
        tick_h = 3.2 if mm % 10 == 0 else (2.2 if mm % 5 == 0 else 1.4)
        x = 5 + mm
        lines.append(
            f'  <line x1="{x}" y1="{29 - tick_h:.2f}" x2="{x}" y2="29" '
            'stroke="#0f172a" stroke-width="0.2"/>'
        )
        if mm % 10 == 0:
            lines.append(
                f'  <text x="{x}" y="32.2" text-anchor="middle" font-size="2.1" '
                f'fill="#0f172a" font-family="monospace">{mm}</text>'
            )
    lines.append(
        '  <text x="48" y="31.8" font-size="2.1" fill="#475569" font-family="monospace">mm</text>'
    )
    lines.append("</g>")
    return "\n".join(lines)


def generate_calibration_card_svg() -> str:
    """Return a true-millimeter printable SVG sheet with 4 calibration cards + 50mm ruler."""
    sheet_w = 180.0
    sheet_h = 115.0

    ruler_lines = [
        '<g id="scale-verification-ruler" transform="translate(12,96)">',
        '  <text x="0" y="-2.5" font-size="3.0" font-weight="bold" fill="#0f172a" '
        'font-family="sans-serif">Scale Verification Bar — MUST measure exactly 50.0 mm '
        "(print at 100% / Actual Size, no fit-to-page)</text>",
        '  <line x1="0" y1="6" x2="50" y2="6" stroke="#0f172a" stroke-width="0.35"/>',
    ]
    for mm in range(51):
        tick_h = 4.5 if mm % 10 == 0 else (3.0 if mm % 5 == 0 else 1.8)
        ruler_lines.append(
            f'  <line x1="{mm}" y1="{6 - tick_h:.2f}" x2="{mm}" y2="6" '
            'stroke="#0f172a" stroke-width="0.25"/>'
        )
        if mm % 10 == 0:
            ruler_lines.append(
                f'  <text x="{mm}" y="10.2" text-anchor="middle" font-size="2.6" '
                f'fill="#0f172a" font-family="monospace">{mm}mm</text>'
            )
    ruler_lines.append("</g>")

    cards = [
        _render_single_card(0, 12.0, 18.0),
        _render_single_card(1, 94.0, 18.0),
        _render_single_card(2, 12.0, 56.0),
        _render_single_card(3, 94.0, 56.0),
    ]

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     width="{sheet_w}mm" height="{sheet_h}mm"
     viewBox="0 0 {sheet_w} {sheet_h}">
  <rect x="0" y="0" width="{sheet_w}" height="{sheet_h}" fill="#ffffff"/>
  <text x="12" y="9" font-size="4.6" font-weight="bold" fill="#0f172a" font-family="sans-serif">
    skin-health Calibration Cards (10x10 mm ArUco DICT_4X4_50 + 18% Neutral Gray)
  </text>
  <text x="12" y="14" font-size="2.8" fill="#475569" font-family="sans-serif">
    Print on matte cardstock at 100% (no Fit to Page). Cut dashed lines; hold flat beside spot.
  </text>
  {"".join(cards)}
  {"".join(ruler_lines)}
</svg>
"""
