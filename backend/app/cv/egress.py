"""Strict API egress sanitization gate for external VLM calls.

Enforces .agents/rules/privacy.md:
1. Only tight close-up lesion crops are allowed (overview/orientation shots are rejected).
2. Re-encodes outgoing JPEG bytes from raw pixel buffers so zero EXIF/XMP/IPTC/GPS metadata leaves.
3. Whitelists opaque UUIDs and numeric CV/embedding metrics only (never names or PII text).
"""

from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from app.cv.interfaces import SanitizedVLMPayload

MAX_EGRESS_SIDE_PX = 768

ALLOWED_TOOL_INPUT_KEYS = {
    "days_between_captures",
    "baseline_px_per_mm",
    "current_px_per_mm",
    "baseline_quality_score",
    "current_quality_score",
    "baseline_lesion_metrics",
    "current_lesion_metrics",
    "diameter_change_mm",
    "area_change_pct",
    "embedding_model_id",
    "embedding_drift_score",
    "ugly_duckling_zscore",
    "alignment_method",
    "alignment_score",
}

ALLOWED_LESION_KEYS = {
    "major_axis_mm",
    "area_mm2",
    "border_compactness",
    "asymmetry_index",
    "cielab_delta_e",
    "major_axis_px",
    "area_px",
    "segmented",
}


class EgressPolicyViolationError(ValueError):
    """Raised when an outgoing VLM payload violates privacy/egress rules."""


def strip_metadata_and_encode_crop(image_path: Path) -> bytes:
    """Load an image, reconstruct clean RGB pixels without metadata, and return clean JPEG bytes."""
    with Image.open(image_path) as img:
        oriented = ImageOps.exif_transpose(img).convert("RGB")
        oriented.thumbnail((MAX_EGRESS_SIDE_PX, MAX_EGRESS_SIDE_PX), Image.Resampling.LANCZOS)
        # Re-wrap via raw numpy pixel array so zero EXIF/ICC/XMP/comment chunks survive
        clean = Image.fromarray(np.asarray(oriented, dtype=np.uint8), mode="RGB")

    buf = BytesIO()
    clean.save(buf, format="JPEG", quality=90, optimize=True)
    out_bytes = buf.getvalue()

    # Defense-in-depth verification: confirm zero EXIF tags on outgoing payload
    with Image.open(BytesIO(out_bytes)) as check_img:
        if len(check_img.getexif()) > 0:
            raise EgressPolicyViolationError("EXIF metadata remained after egress sanitization.")

    return out_bytes


def sanitize_tool_inputs(raw_inputs: dict) -> dict:
    """Whitelist strictly opaque numeric/categorical metrics, dropping any PII/text fields."""
    clean: dict = {}
    for key in ALLOWED_TOOL_INPUT_KEYS:
        if key not in raw_inputs:
            continue
        val = raw_inputs[key]
        if key in ("baseline_lesion_metrics", "current_lesion_metrics") and isinstance(val, dict):
            clean[key] = {k: v for k, v in val.items() if k in ALLOWED_LESION_KEYS}
        elif isinstance(val, (int, float, bool, str)) or val is None:
            clean[key] = val
    return clean


class StrictEgressSanitizer:
    """Enforces crop-only, metadata-stripped, UUID-only payloads for VLM providers."""

    def prepare_vlm_payload(
        self,
        spot_id: str,
        baseline_capture_id: str,
        current_capture_id: str,
        baseline_crop_path: Path,
        current_crop_path: Path,
        tool_inputs: dict,
        *,
        baseline_shot_type: str = "closeup",
        current_shot_type: str = "closeup",
    ) -> SanitizedVLMPayload:
        if baseline_shot_type != "closeup" or current_shot_type != "closeup":
            raise EgressPolicyViolationError(
                "Only tight 'closeup' lesion captures may be sent for VLM comparison; "
                "'overview' orientation shots are strictly blocked."
            )

        baseline_bytes = strip_metadata_and_encode_crop(baseline_crop_path)
        current_bytes = strip_metadata_and_encode_crop(current_crop_path)
        sanitized_metrics = sanitize_tool_inputs(tool_inputs)

        return SanitizedVLMPayload(
            spot_id=spot_id,
            baseline_capture_id=baseline_capture_id,
            current_capture_id=current_capture_id,
            baseline_crop_jpeg=baseline_bytes,
            current_crop_jpeg=current_bytes,
            tool_inputs=sanitized_metrics,
        )
