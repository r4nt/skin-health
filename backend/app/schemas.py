from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.cv.interfaces import QualityGateResult, VLMAnalysisResult

BodySide = Literal["front", "back", "left", "right"]
SpotStatus = Literal["active", "monitoring", "resolved", "excised", "archived"]
ShotType = Literal["overview", "closeup"]


class PersonCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    skin_type_fitz: int | None = Field(default=None, ge=1, le=6)


class PersonUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    skin_type_fitz: int | None = Field(default=None, ge=1, le=6)


class PersonRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    birth_year: int | None
    skin_type_fitz: int | None
    created_at: datetime


class SpotCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    body_side: BodySide
    map_x: float = Field(ge=0.0, le=1.0)
    map_y: float = Field(ge=0.0, le=1.0)
    status: SpotStatus = "active"
    derm_notes: str | None = None


class SpotUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    body_side: BodySide | None = None
    map_x: float | None = Field(default=None, ge=0.0, le=1.0)
    map_y: float | None = Field(default=None, ge=0.0, le=1.0)
    status: SpotStatus | None = None
    derm_notes: str | None = None


class SpotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    person_id: str
    label: str
    body_side: BodySide
    map_x: float
    map_y: float
    status: SpotStatus
    derm_notes: str | None
    created_at: datetime
    capture_count: int = 0
    last_captured_at: datetime | None = None


class CaptureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    spot_id: str
    captured_at: datetime
    shot_type: ShotType
    raw_path: str
    sha256: str
    px_per_mm: float | None
    quality_score: float | None
    cv_metrics_json: dict | None
    user_notes: str | None
    is_archived: bool = False
    raw_url: str = ""
    thumb_url: str = ""
    calibrated_url: str | None = None
    crop_url: str | None = None


class CaptureUpdate(BaseModel):
    user_notes: str | None = None
    is_archived: bool | None = None


class QualityCheckResponse(BaseModel):
    qa: QualityGateResult
    marker_detected: bool
    marker_id: int | None = None
    px_per_mm: float | None = None


class AlignedPairRead(BaseModel):
    spot_id: str
    baseline_capture_id: str
    current_capture_id: str
    alignment_method: str
    alignment_score: float | None = None
    baseline_aligned_url: str
    current_aligned_url: str


class TreatmentItem(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=120)
    started_at: str | None = None
    ended_at: str | None = None
    outcome: str | None = Field(default=None, max_length=240)
    notes: str | None = None


class EpisodePhotoRecord(BaseModel):
    photo_id: str
    raw_path: str
    sha256: str
    captured_at: datetime
    caption: str | None = None
    raw_url: str = ""
    thumb_url: str = ""


class EpisodeCreate(BaseModel):
    started_at: datetime | None = None
    resolved_at: datetime | None = None
    body_region: str = Field(min_length=1, max_length=120)
    symptoms: str = Field(min_length=1)
    suspected_triggers: str | None = None
    treatments_json: list[TreatmentItem] = Field(default_factory=list)


class EpisodeUpdate(BaseModel):
    started_at: datetime | None = None
    resolved_at: datetime | None = None
    body_region: str | None = Field(default=None, min_length=1, max_length=120)
    symptoms: str | None = Field(default=None, min_length=1)
    suspected_triggers: str | None = None
    treatments_json: list[TreatmentItem] | None = None


class EpisodeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    person_id: str
    started_at: datetime
    resolved_at: datetime | None
    body_region: str
    symptoms: str
    suspected_triggers: str | None
    treatments_json: list[TreatmentItem]
    photo_paths: list[EpisodePhotoRecord]


class DueReminderItem(BaseModel):
    spot_id: str
    person_id: str
    person_name: str
    spot_label: str
    body_side: BodySide
    status: SpotStatus
    last_captured_at: datetime | None
    due_at: datetime
    days_overdue: int
    never_captured: bool


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    storage_writable: bool
    cf_access_enabled: bool
    vlm_configured: bool = False
    vlm_model_id: str = ""


class AnalysisRunCreate(BaseModel):
    baseline_capture_id: str
    current_capture_id: str


class AnalysisRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    spot_id: str
    baseline_capture_id: str
    current_capture_id: str
    model_id: str
    prompt_version: str
    tool_inputs_json: dict
    result_json: VLMAnalysisResult
    created_at: datetime


class SpotEmbeddingDriftRead(BaseModel):
    spot_id: str
    baseline_capture_id: str
    current_capture_id: str
    embedding_model_id: str
    embedding_drift_score: float
    ugly_duckling_zscore: float | None = None
    peer_spots_compared: int = 0
