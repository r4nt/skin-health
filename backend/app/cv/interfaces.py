"""Decoupled CV, specialist embedding, and frontier VLM interfaces for Milestones 2 & 3.

All external VLM calls must pass through an EgressSanitizer (EXIF/GPS stripped,
tight closeup lesion crops only, opaque UUIDs only) and adhere strictly to the
non-diagnostic review_priority schema.
"""

from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

ReviewPriority = Literal["retake_photo", "no_visible_change", "flag_for_dermatologist"]


class QualityGateResult(BaseModel):
    passed: bool
    quality_score: float = Field(ge=0.0, le=1.0)
    blur_variance: float
    glare_ratio: float = Field(ge=0.0, le=1.0)
    issues: list[str] = Field(default_factory=list)


class CalibrationResult(BaseModel):
    marker_detected: bool
    marker_id: int | None = None
    px_per_mm: float | None = None
    homography_applied: bool = False
    white_balance_applied: bool = False
    calibrated_path: Path | None = None


class AlignedPair(BaseModel):
    baseline_crop_path: Path
    current_crop_path: Path
    alignment_method: str
    alignment_score: float | None = None


class LesionMetrics(BaseModel):
    major_axis_mm: float | None = None
    area_mm2: float | None = None
    border_compactness: float | None = None
    asymmetry_index: float | None = None
    cielab_delta_e: float | None = None


class CaptureQA(BaseModel):
    comparable: bool
    confounders: list[str] = Field(default_factory=list)
    retake_reason: str | None = None


class GroundedDeltas(BaseModel):
    diameter_change_mm: float | None = None
    area_change_pct: float | None = None
    embedding_drift_score: float | None = None
    visual_confirmation_of_cv_metrics: str


class ABCDEDiff(BaseModel):
    asymmetry_changed: bool
    border_changed: bool
    color_changed: bool
    diameter_changed: bool
    surface_evolution: list[str] = Field(default_factory=list)
    evidence_notes: str


class VLMAnalysisResult(BaseModel):
    """Strict non-diagnostic longitudinal diff schema for frontier VLM outputs."""

    capture_qa: CaptureQA
    grounded_deltas: GroundedDeltas
    abcde_diff: ABCDEDiff
    review_priority: ReviewPriority
    doctor_handoff_summary: str


class SanitizedVLMPayload(BaseModel):
    """Egress-sanitized payload containing only opaque UUIDs, tight crops, and numeric metrics."""

    spot_id: str
    baseline_capture_id: str
    current_capture_id: str
    baseline_crop_jpeg: bytes
    current_crop_jpeg: bytes
    tool_inputs: dict


class QualityAssessor(Protocol):
    def assess(self, raw_image_path: Path) -> QualityGateResult: ...


class CalibrationDetector(Protocol):
    def detect_and_normalize(
        self, raw_image_path: Path, output_path: Path
    ) -> CalibrationResult: ...


class ImageAligner(Protocol):
    def align(
        self, baseline_path: Path, current_path: Path, output_dir: Path
    ) -> AlignedPair: ...


class LesionAnalyzer(Protocol):
    def measure(self, crop_path: Path, px_per_mm: float | None) -> LesionMetrics: ...


class EmbeddingProvider(Protocol):
    model_id: str

    def embed_crop(self, crop_path: Path) -> list[float]: ...


class EgressSanitizer(Protocol):
    def prepare_vlm_payload(
        self,
        spot_id: str,
        baseline_capture_id: str,
        current_capture_id: str,
        baseline_crop_path: Path,
        current_crop_path: Path,
        tool_inputs: dict,
    ) -> SanitizedVLMPayload: ...


class VLMProvider(Protocol):
    model_id: str
    prompt_version: str

    def analyze_pair(self, payload: SanitizedVLMPayload) -> VLMAnalysisResult: ...
