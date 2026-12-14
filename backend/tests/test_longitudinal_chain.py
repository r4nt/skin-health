"""End-to-end calibrated longitudinal chain test (T0 -> T1 stable -> T2 evolved -> model upgrade).

Verifies the entire subsequent-picture analysis chain:
1. Calibrated ArUco 10x10mm scale + 18% gray white balance + lesion metrics on T0, T1, and T2.
2. T0 vs T1 (90d later, unchanged 5mm lesion with camera shift) -> ECC alignment, ~0mm delta,
   low drift, and `no_visible_change`.
3. T0 vs T2 (180d later, grown 7mm darker/asymmetric lesion) -> calibrated +2mm diameter delta,
   >40% area increase, elevated drift, and `flag_for_dermatologist`.
4. Re-analyzing T0 vs T2 with a newer Gemini VLM model ID sends pixel-aligned tight crops with
   zero EXIF metadata, zero PII names/notes, and appends a 3rd immutable versioned analysis run
   without touching immutable raw/ originals.
5. Archive SHA-256 verification and Spot / Annual PDF handoff exports succeed cleanly.
"""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.archive_ops import verify_archive
from app.config import get_settings
from app.cv import vlm as vlm_mod
from app.cv.interfaces import VLMAnalysisResult
from app.database import get_session_factory
from app.main import create_app
from app.storage import MediaStorage


def _make_calibrated_visit_jpeg(
    *,
    diameter_mm: float,
    lesion_bgr: tuple[int, int, int],
    shift_xy: tuple[int, int] = (0, 0),
    add_asymmetric_lobe: bool = False,
    seed: int = 100,
) -> bytes:
    """Synthesize a calibrated 10 px/mm closeup with ArUco #0, 18% gray patch, and EXIF tags."""
    px_per_mm = 10.0
    width, height = 720, 640
    rng = np.random.default_rng(seed)

    # Warm-cast textured skin background (white-balance normalizes this via the 18% gray patch)
    skin = np.full((height, width, 3), (142, 174, 210), dtype=np.float32)
    skin += rng.normal(0, 7.0, size=(height, width, 1)).astype(np.float32)
    canvas = np.clip(skin, 0, 255).astype(np.uint8)

    dx, dy = shift_xy

    # Calibration card footprint (white card + 100x100 px ArUco #0 + 18% gray patch at exact offset)
    card_x0, card_y0 = 40 + dx, 40 + dy
    cv2.rectangle(canvas, (card_x0, card_y0), (card_x0 + 400, card_y0 + 160), (235, 240, 246), -1)

    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker_gray = cv2.aruco.generateImageMarker(aruco_dict, 0, 100)
    marker_bgr = cv2.cvtColor(marker_gray, cv2.COLOR_GRAY2BGR)
    mx0, my0 = card_x0 + 20, card_y0 + 20
    canvas[my0 : my0 + 100, mx0 : mx0 + 100] = marker_bgr

    # Warm-cast 18% neutral gray patch at card offset (+150..+310 px, 0..100 px from marker origin)
    canvas[my0 : my0 + 100, mx0 + 150 : mx0 + 310] = (92, 118, 144)

    # Subtle background freckle landmarks to give ECC rich anatomical lock across visits
    cv2.circle(canvas, (150 + dx, 460 + dy), 7, (112, 140, 174), -1)
    cv2.circle(canvas, (560 + dx, 440 + dy), 8, (110, 138, 172), -1)

    # Target lesion centered in lower half of frame
    lx, ly = 360 + dx, 420 + dy
    radius_px = int(round((diameter_mm * px_per_mm) / 2.0))
    cv2.circle(canvas, (lx, ly), radius_px, lesion_bgr, -1)
    if add_asymmetric_lobe:
        cv2.ellipse(
            canvas,
            (lx + int(radius_px * 0.65), ly - int(radius_px * 0.35)),
            (int(radius_px * 0.55), int(radius_px * 0.35)),
            -25,
            0,
            360,
            (max(10, lesion_bgr[0] - 12), max(10, lesion_bgr[1] - 12), max(10, lesion_bgr[2] - 10)),
            -1,
        )

    # Attach synthetic EXIF metadata (including fake name) to verify egress strips 100% of EXIF
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)
    exif = Image.Exif()
    exif[271] = "PrivateTestCamera"
    exif[270] = "SensitivePatientNameMustNotLeak"
    buf = BytesIO()
    pil_img.save(buf, format="JPEG", quality=94, exif=exif)
    return buf.getvalue()


def test_full_calibrated_longitudinal_chain_t0_t1_t2_and_model_upgrade(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLM_PROVIDER", "local_stub")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local_cv")
    get_settings.cache_clear()

    base_time = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    secret_name = "SecretFamilyMemberName"
    secret_note = "PrivateUserNoteShouldNotLeak"

    with TestClient(create_app()) as client:
        person_id = client.post(
            "/api/v1/people",
            json={"display_name": secret_name, "birth_year": 1985, "skin_type_fitz": 3},
        ).json()["id"]
        spot_id = client.post(
            f"/api/v1/people/{person_id}/spots",
            json={
                "label": "Left upper back mole",
                "body_side": "back",
                "map_x": 0.38,
                "map_y": 0.28,
                "derm_notes": "Baseline checked at annual visit.",
            },
        ).json()["id"]

        # Visit 0 (Day 0): 5.0 mm symmetric brown lesion + calibration card
        t0_bytes = _make_calibrated_visit_jpeg(
            diameter_mm=5.0,
            lesion_bgr=(54, 72, 108),
            shift_xy=(0, 0),
            seed=101,
        )
        c_t0 = client.post(
            f"/api/v1/spots/{spot_id}/captures",
            data={
                "shot_type": "closeup",
                "captured_at": base_time.isoformat(),
                "user_notes": secret_note,
            },
            files={"file": ("t0.jpg", t0_bytes, "image/jpeg")},
        ).json()
        assert 9.3 <= c_t0["px_per_mm"] <= 10.7
        assert c_t0["cv_metrics_json"]["calibration"]["white_balance_applied"] is True
        assert 4.2 <= c_t0["cv_metrics_json"]["lesion"]["major_axis_mm"] <= 5.8

        # Visit 1 (Day 90): Unchanged 5.0 mm lesion shifted by (+12 px, -8 px)
        t1_bytes = _make_calibrated_visit_jpeg(
            diameter_mm=5.0,
            lesion_bgr=(54, 72, 108),
            shift_xy=(12, -8),
            seed=102,
        )
        c_t1 = client.post(
            f"/api/v1/spots/{spot_id}/captures",
            data={
                "shot_type": "closeup",
                "captured_at": (base_time + timedelta(days=90)).isoformat(),
                "user_notes": "90-day check-in",
            },
            files={"file": ("t1.jpg", t1_bytes, "image/jpeg")},
        ).json()
        assert 9.3 <= c_t1["px_per_mm"] <= 10.7
        assert 4.2 <= c_t1["cv_metrics_json"]["lesion"]["major_axis_mm"] <= 5.8

        # Analysis Run 1: T0 vs T1 (stable) -> no_visible_change
        run_stable = client.post(
            f"/api/v1/spots/{spot_id}/analysis-runs",
            json={"baseline_capture_id": c_t0["id"], "current_capture_id": c_t1["id"]},
        )
        assert run_stable.status_code == 201
        r1 = run_stable.json()
        assert r1["tool_inputs_json"]["days_between_captures"] == 90.0
        assert r1["tool_inputs_json"]["diameter_change_mm"] is not None
        assert abs(r1["tool_inputs_json"]["diameter_change_mm"]) < 0.55
        assert abs(r1["tool_inputs_json"]["area_change_pct"]) < 18.0
        assert r1["tool_inputs_json"]["alignment_method"] == "opencv_ecc_euclidean"
        assert r1["result_json"]["review_priority"] == "no_visible_change"
        stable_drift = r1["tool_inputs_json"]["embedding_drift_score"]

        # Visit 2 (Day 180): Grown 7.0 mm darker + asymmetric lesion
        t2_bytes = _make_calibrated_visit_jpeg(
            diameter_mm=7.0,
            lesion_bgr=(32, 42, 85),
            shift_xy=(-8, 6),
            add_asymmetric_lobe=True,
            seed=103,
        )
        c_t2 = client.post(
            f"/api/v1/spots/{spot_id}/captures",
            data={
                "shot_type": "closeup",
                "captured_at": (base_time + timedelta(days=180)).isoformat(),
                "user_notes": "180-day check-in",
            },
            files={"file": ("t2.jpg", t2_bytes, "image/jpeg")},
        ).json()
        assert 9.3 <= c_t2["px_per_mm"] <= 10.7
        assert c_t2["cv_metrics_json"]["lesion"]["major_axis_mm"] >= 6.5

        # Analysis Run 2: T0 vs T2 (evolved) -> flag_for_dermatologist
        run_evolved = client.post(
            f"/api/v1/spots/{spot_id}/analysis-runs",
            json={"baseline_capture_id": c_t0["id"], "current_capture_id": c_t2["id"]},
        )
        assert run_evolved.status_code == 201
        r2 = run_evolved.json()
        assert r2["tool_inputs_json"]["days_between_captures"] == 180.0
        assert r2["tool_inputs_json"]["diameter_change_mm"] >= 1.2
        assert r2["tool_inputs_json"]["area_change_pct"] >= 40.0
        assert r2["tool_inputs_json"]["embedding_drift_score"] >= stable_drift
        assert r2["result_json"]["abcde_diff"]["diameter_changed"] is True
        assert r2["result_json"]["review_priority"] == "flag_for_dermatologist"

        # Analysis Run 3: Re-analyze T0 vs T2 with a newer frontier Gemini model ID (mocked SDK)
        monkeypatch.setenv("VLM_PROVIDER", "gemini")
        monkeypatch.setenv("VLM_MODEL_ID", "gemini-next-frontier")
        monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-mock-test")
        get_settings.cache_clear()

        intercepted: dict = {}

        class FakeModels:
            def generate_content(self, **kwargs):
                intercepted.update(kwargs)
                return SimpleNamespace(
                    text=VLMAnalysisResult(
                        capture_qa={"comparable": True, "confounders": [], "retake_reason": None},
                        grounded_deltas={
                            "diameter_change_mm": r2["tool_inputs_json"]["diameter_change_mm"],
                            "area_change_pct": r2["tool_inputs_json"]["area_change_pct"],
                            "embedding_drift_score": r2["tool_inputs_json"][
                                "embedding_drift_score"
                            ],
                            "visual_confirmation_of_cv_metrics": (
                                "Aligned close-up crops confirm enlargement and lateral asymmetry."
                            ),
                        },
                        abcde_diff={
                            "asymmetry_changed": True,
                            "border_changed": True,
                            "color_changed": True,
                            "diameter_changed": True,
                            "surface_evolution": [],
                            "evidence_notes": "Visible expansion and eccentric darker lobe vs T0.",
                        },
                        review_priority="flag_for_dermatologist",
                        doctor_handoff_summary=(
                            "Aligned 180-day follow-up shows measured diameter expansion and "
                            "new lateral asymmetry. Recommend prompt dermatologic evaluation."
                        ),
                    ).model_dump_json()
                )

        class FakeClient:
            def __init__(self, api_key: str) -> None:
                self.models = FakeModels()

        monkeypatch.setattr(vlm_mod.genai, "Client", FakeClient)

        run_vlm = client.post(
            f"/api/v1/spots/{spot_id}/analysis-runs",
            json={"baseline_capture_id": c_t0["id"], "current_capture_id": c_t2["id"]},
        )
        assert run_vlm.status_code == 201
        r3 = run_vlm.json()
        assert r3["model_id"] == "gemini-next-frontier"
        assert r3["result_json"]["review_priority"] == "flag_for_dermatologist"

        # Verify egress payload: pixel-aligned identical-size tight crops, zero EXIF, zero PII!
        contents = intercepted["contents"]
        part_bytes = [
            p.inline_data.data
            for p in contents
            if hasattr(p, "inline_data") and p.inline_data is not None
        ]
        assert len(part_bytes) == 2

        crop_sizes = []
        for img_bytes in part_bytes:
            with Image.open(BytesIO(img_bytes)) as img:
                assert len(img.getexif()) == 0
                crop_sizes.append(img.size)
        # Pixel-aligned T0 and T1 crops have identical dimensions and are strictly tighter than raw
        assert crop_sizes[0] == crop_sizes[1]
        assert crop_sizes[0][0] < 720 and crop_sizes[0][1] < 640

        prompt_text = " ".join(c for c in contents if isinstance(c, str))
        assert secret_name not in prompt_text
        assert secret_note not in prompt_text
        assert spot_id in prompt_text
        assert "diameter_change_mm" in prompt_text

        # All 3 immutable versioned runs are preserved in analysis_runs history
        all_runs = client.get(f"/api/v1/spots/{spot_id}/analysis-runs").json()
        assert len(all_runs) == 3
        assert [r["model_id"] for r in all_runs] == [
            "gemini-next-frontier",
            "local-deterministic-diff-v1",
            "local-deterministic-diff-v1",
        ]

        # Verify immutable raw archive integrity across all 3 visits + clinician PDF exports
        storage = MediaStorage(test_env["storage_root"])
        with get_session_factory()() as db:
            audit = verify_archive(db, storage)
            assert audit.ok is True
            assert audit.captures_checked == 3

        spot_pdf = client.get(f"/api/v1/spots/{spot_id}/export.pdf")
        annual_pdf = client.get(f"/api/v1/people/{person_id}/export.pdf")
        assert spot_pdf.status_code == 200 and spot_pdf.content.startswith(b"%PDF-")
        assert annual_pdf.status_code == 200 and annual_pdf.content.startswith(b"%PDF-")
        assert spot_pdf.headers["cloudflare-cdn-cache-control"] == "no-store"
