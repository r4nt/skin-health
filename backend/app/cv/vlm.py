"""Pluggable frontier VLM orchestrator for non-diagnostic longitudinal change detection.

Default provider uses the Google GenAI SDK (`google-genai`) with a configurable Gemini model ID
and strict JSON schema output. All calls pass through StrictEgressSanitizer.
"""

import json

from google import genai
from google.genai import types

from app.config import Settings
from app.cv.interfaces import (
    ABCDEDiff,
    CaptureQA,
    GroundedDeltas,
    SanitizedVLMPayload,
    VLMAnalysisResult,
    VLMProvider,
)

PROMPT_VERSION = "v1.0-non-diagnostic-diff"

SYSTEM_PROMPT = """You are a careful visual change-detection and image-quality assistant for a
private dermatology tracking journal.

STRICT SAFETY RULES:
1. You ONLY compare two close-up lesion images (Baseline T0 vs Follow-up T1) alongside
   deterministic computer-vision metrics to detect visible longitudinal change and capture QA.
2. NEVER diagnose cancer, melanoma, malignancy, or benignity.
3. NEVER give an "all-clear" or advise skipping professional dermatology exams.
4. Choose `review_priority` strictly from:
   - "retake_photo": if focus, glare, framing, occlusion, or scale differences make T0 and T1
     unreliable to compare.
   - "flag_for_dermatologist": if you observe visual asymmetry, border, color, diameter, or
     surface evolution, OR if calibrated CV metrics indicate meaningful growth.
   - "no_visible_change": ONLY when capture quality is comparable and no visible morphological
     or color change is observed between T0 and T1.
5. Keep `doctor_handoff_summary` concise, objective, clinical, and non-diagnostic (2-3 sentences).
"""


class VLMNotConfiguredError(RuntimeError):
    """Raised when an external VLM provider is invoked without credentials."""


class GeminiVLMProvider:
    """Google GenAI SDK frontier VLM provider with strict structured JSON output."""

    def __init__(self, api_key: str, model_id: str) -> None:
        if not api_key.strip():
            raise VLMNotConfiguredError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY (or VLM_PROVIDER=local_stub "
                "for offline deterministic previews) in your private .env."
            )
        self.model_id = model_id.strip() or "gemini-2.5-pro"
        self.prompt_version = PROMPT_VERSION
        self._client = genai.Client(api_key=api_key.strip())

    def analyze_pair(self, payload: SanitizedVLMPayload) -> VLMAnalysisResult:
        metrics_text = json.dumps(
            {
                "spot_uuid": payload.spot_id,
                "baseline_capture_uuid": payload.baseline_capture_id,
                "current_capture_uuid": payload.current_capture_id,
                "deterministic_metrics": payload.tool_inputs,
            },
            indent=2,
        )
        contents = [
            "Image 1: Baseline T0 close-up crop (EXIF stripped).",
            types.Part.from_bytes(data=payload.baseline_crop_jpeg, mime_type="image/jpeg"),
            "Image 2: Follow-up T1 close-up crop (EXIF stripped).",
            types.Part.from_bytes(data=payload.current_crop_jpeg, mime_type="image/jpeg"),
            (
                "Compare Baseline T0 and Follow-up T1 using the attached deterministic CV and "
                f"embedding metrics:\n{metrics_text}\n"
                "Return valid JSON matching the required schema."
            ),
        ]
        response = self._client.models.generate_content(
            model=self.model_id,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=VLMAnalysisResult,
                temperature=0.1,
            ),
        )
        if not response.text:
            raise RuntimeError("VLM provider returned an empty response.")
        return VLMAnalysisResult.model_validate_json(response.text)


class LocalDeterministicVLMStub:
    """Offline non-diagnostic summary provider derived purely from deterministic CV & drift metrics.

    Useful for local testing or completely air-gapped deployments without external API egress.
    """

    def __init__(self) -> None:
        self.model_id = "local-deterministic-diff-v1"
        self.prompt_version = PROMPT_VERSION

    def analyze_pair(self, payload: SanitizedVLMPayload) -> VLMAnalysisResult:
        m = payload.tool_inputs
        q0 = m.get("baseline_quality_score")
        q1 = m.get("current_quality_score")
        diam_delta = m.get("diameter_change_mm")
        area_pct = m.get("area_change_pct")
        drift = m.get("embedding_drift_score")

        confounders: list[str] = []
        comparable = True
        retake_reason: str | None = None
        if (q0 is not None and q0 < 0.35) or (q1 is not None and q1 < 0.35):
            comparable = False
            confounders.append("low_capture_quality_score")
            retake_reason = "One or both close-ups scored low on sharpness/glare QA."

        b_les = m.get("baseline_lesion_metrics") or {}
        c_les = m.get("current_lesion_metrics") or {}

        asym_changed = (
            b_les.get("asymmetry_index") is not None
            and c_les.get("asymmetry_index") is not None
            and abs(c_les["asymmetry_index"] - b_les["asymmetry_index"]) >= 0.15
        )
        border_changed = (
            b_les.get("border_compactness") is not None
            and c_les.get("border_compactness") is not None
            and abs(c_les["border_compactness"] - b_les["border_compactness"]) >= 0.12
        )
        color_changed = (
            b_les.get("cielab_delta_e") is not None
            and c_les.get("cielab_delta_e") is not None
            and abs(c_les["cielab_delta_e"] - b_les["cielab_delta_e"]) >= 8.0
        )
        diam_changed = (diam_delta is not None and abs(diam_delta) >= 0.6) or (
            area_pct is not None and abs(area_pct) >= 20.0
        )

        any_change = (
            asym_changed
            or border_changed
            or color_changed
            or diam_changed
            or (drift is not None and drift >= 0.25)
        )

        if not comparable:
            priority = "retake_photo"
            summary = (
                "Offline CV comparison flagged low capture quality between baseline and follow-up "
                "close-ups. Retake in even indirect lighting before comparing longitudinally."
            )
        elif any_change:
            priority = "flag_for_dermatologist"
            summary = (
                "Offline deterministic CV metrics detected measurable differences between baseline "
                "and follow-up close-ups. Bring this timeline to a dermatologist for clinical "
                "evaluation (non-diagnostic summary)."
            )
        else:
            priority = "no_visible_change"
            summary = (
                "Offline deterministic CV metrics show no substantial measured change between "
                "baseline and follow-up close-ups under comparable quality. Continue routine "
                "clinical skin checks (non-diagnostic summary)."
            )

        return VLMAnalysisResult(
            capture_qa=CaptureQA(
                comparable=comparable,
                confounders=confounders,
                retake_reason=retake_reason,
            ),
            grounded_deltas=GroundedDeltas(
                diameter_change_mm=diam_delta,
                area_change_pct=area_pct,
                embedding_drift_score=drift,
                visual_confirmation_of_cv_metrics=(
                    "Generated locally from deterministic OpenCV & embedding metrics "
                    "(no external VLM called)."
                ),
            ),
            abcde_diff=ABCDEDiff(
                asymmetry_changed=asym_changed,
                border_changed=border_changed,
                color_changed=color_changed,
                diameter_changed=diam_changed,
                surface_evolution=[],
                evidence_notes="Derived from deterministic OpenCV segmentation & color metrics.",
            ),
            review_priority=priority,  # type: ignore[arg-type]
            doctor_handoff_summary=summary,
        )


def get_vlm_provider(settings: Settings) -> VLMProvider:
    kind = settings.vlm_provider.strip().lower()
    if kind == "local_stub":
        return LocalDeterministicVLMStub()
    if kind == "gemini":
        return GeminiVLMProvider(
            api_key=settings.gemini_api_key,
            model_id=settings.vlm_model_id,
        )
    raise VLMNotConfiguredError(f"Unsupported VLM_PROVIDER: {settings.vlm_provider}")
