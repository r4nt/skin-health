from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import get_settings
from app.cv.egress import EgressPolicyViolationError, StrictEgressSanitizer, sanitize_tool_inputs
from app.main import create_app


def _bgr_to_jpeg(bgr: np.ndarray, quality: int = 92) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _make_lesion_frame(
    radius: int = 24,
    lesion_bgr: tuple[int, int, int] = (50, 68, 102),
    seed: int = 3,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    canvas = np.full((360, 440, 3), (155, 178, 206), dtype=np.float32)
    canvas += rng.normal(0, 6.0, size=(360, 440, 1)).astype(np.float32)
    bgr = np.clip(canvas, 0, 255).astype(np.uint8)
    cv2.circle(bgr, (220, 180), radius, lesion_bgr, -1)
    return bgr


def test_egress_sanitizer_strips_exif_blocks_overview_and_drops_pii(tmp_path: Path) -> None:
    # Create a JPEG carrying synthetic EXIF tags
    img = Image.new("RGB", (200, 200), (140, 120, 100))
    exif = Image.Exif()
    exif[271] = "TestPhoneMake"
    exif[272] = "TestPhoneModel"
    exif[270] = "SensitiveNameShouldNotLeak"
    crop_path = tmp_path / "with_exif.jpg"
    img.save(crop_path, format="JPEG", exif=exif)

    with Image.open(crop_path) as pre_check:
        assert len(pre_check.getexif()) >= 3

    sanitizer = StrictEgressSanitizer()
    payload = sanitizer.prepare_vlm_payload(
        spot_id="00000000-0000-0000-0000-000000000001",
        baseline_capture_id="00000000-0000-0000-0000-000000000002",
        current_capture_id="00000000-0000-0000-0000-000000000003",
        baseline_crop_path=crop_path,
        current_crop_path=crop_path,
        tool_inputs={
            "diameter_change_mm": 0.4,
            "display_name": "ShouldBeDropped",
            "user_notes": "ShouldBeDroppedToo",
            "derm_notes": "PrivateClinicalNote",
        },
        baseline_shot_type="closeup",
        current_shot_type="closeup",
    )

    with Image.open(BytesIO(payload.baseline_crop_jpeg)) as post_check:
        assert len(post_check.getexif()) == 0

    assert payload.tool_inputs == {"diameter_change_mm": 0.4}
    assert "display_name" not in sanitize_tool_inputs({"display_name": "PII"})

    # Overview orientation shots must be strictly rejected
    with pytest.raises(EgressPolicyViolationError):
        sanitizer.prepare_vlm_payload(
            spot_id="s1",
            baseline_capture_id="c1",
            current_capture_id="c2",
            baseline_crop_path=crop_path,
            current_crop_path=crop_path,
            tool_inputs={},
            baseline_shot_type="overview",
            current_shot_type="closeup",
        )


def test_analysis_runs_embedding_drift_ugly_duckling_and_pdfs(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLM_PROVIDER", "local_stub")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local_cv")
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        person_id = client.post(
            "/api/v1/people",
            json={"display_name": "Morgan Test", "birth_year": 1986, "skin_type_fitz": 3},
        ).json()["id"]

        # Create 3 active spots so intra-person ugly-duckling z-score computes
        spot_target = client.post(
            f"/api/v1/people/{person_id}/spots",
            json={"label": "Right scapula spot", "body_side": "back", "map_x": 0.6, "map_y": 0.28},
        ).json()["id"]
        spot_peer1 = client.post(
            f"/api/v1/people/{person_id}/spots",
            json={"label": "Left arm spot", "body_side": "front", "map_x": 0.25, "map_y": 0.45},
        ).json()["id"]
        spot_peer2 = client.post(
            f"/api/v1/people/{person_id}/spots",
            json={"label": "Right arm spot", "body_side": "front", "map_x": 0.75, "map_y": 0.45},
        ).json()["id"]

        # Upload peer closeups
        for sid, seed in ((spot_peer1, 10), (spot_peer2, 11)):
            peer_jpg = _bgr_to_jpeg(_make_lesion_frame(18, seed=seed))
            client.post(
                f"/api/v1/spots/{sid}/captures",
                data={"shot_type": "closeup"},
                files={"file": ("p.jpg", peer_jpg, "image/jpeg")},
            )

        # Upload T0 closeup, T1 changed closeup, and an overview shot on target spot
        c_t0 = client.post(
            f"/api/v1/spots/{spot_target}/captures",
            data={"shot_type": "closeup", "user_notes": "Baseline"},
            files={"file": ("t0.jpg", _bgr_to_jpeg(_make_lesion_frame(20, seed=20)), "image/jpeg")},
        ).json()
        c_t1 = client.post(
            f"/api/v1/spots/{spot_target}/captures",
            data={"shot_type": "closeup", "user_notes": "Follow-up"},
            files={
                "file": (
                    "t1.jpg",
                    _bgr_to_jpeg(_make_lesion_frame(42, lesion_bgr=(30, 35, 130), seed=21)),
                    "image/jpeg",
                )
            },
        ).json()
        c_overview = client.post(
            f"/api/v1/spots/{spot_target}/captures",
            data={"shot_type": "overview"},
            files={"file": ("ov.jpg", _bgr_to_jpeg(_make_lesion_frame(10, seed=22)), "image/jpeg")},
        ).json()

        # Embedding drift + intra-person ugly-duckling z-score
        drift_res = client.get(
            f"/api/v1/spots/{spot_target}/embedding-drift",
            params={"baseline_id": c_t0["id"], "current_id": c_t1["id"]},
        )
        assert drift_res.status_code == 200
        drift = drift_res.json()
        assert drift["peer_spots_compared"] == 2
        assert drift["embedding_drift_score"] >= 0.0
        assert drift["ugly_duckling_zscore"] is not None

        # Reject overview shot in VLM analysis (egress policy)
        bad_run = client.post(
            f"/api/v1/spots/{spot_target}/analysis-runs",
            json={"baseline_capture_id": c_overview["id"], "current_capture_id": c_t1["id"]},
        )
        assert bad_run.status_code == 422

        # Run valid comparative diff
        run_res = client.post(
            f"/api/v1/spots/{spot_target}/analysis-runs",
            json={"baseline_capture_id": c_t0["id"], "current_capture_id": c_t1["id"]},
        )
        assert run_res.status_code == 201
        run = run_res.json()
        assert run["model_id"] == "local-deterministic-diff-v1"
        assert run["result_json"]["review_priority"] in {
            "retake_photo",
            "no_visible_change",
            "flag_for_dermatologist",
        }
        assert "doctor_handoff_summary" in run["result_json"]

        # History endpoint lists persisted versioned run
        hist = client.get(f"/api/v1/spots/{spot_target}/analysis-runs")
        assert hist.status_code == 200
        assert len(hist.json()) == 1

        # Spot clinician handoff PDF export
        spot_pdf = client.get(f"/api/v1/spots/{spot_target}/export.pdf")
        assert spot_pdf.status_code == 200
        assert spot_pdf.headers["content-type"] == "application/pdf"
        assert spot_pdf.headers["cloudflare-cdn-cache-control"] == "no-store"
        assert spot_pdf.content.startswith(b"%PDF-")
        assert len(spot_pdf.content) > 2000

        # Episode clinician handoff PDF export
        ep = client.post(
            f"/api/v1/people/{person_id}/episodes",
            json={
                "body_region": "Neck",
                "symptoms": "Contact rash",
                "suspected_triggers": "Wool collar",
                "treatments_json": [{"name": "Ceramide cream", "outcome": "Cleared in 3 days"}],
            },
        ).json()
        client.post(
            f"/api/v1/episodes/{ep['id']}/photos",
            data={"caption": "Day 1"},
            files={"file": ("r.jpg", _bgr_to_jpeg(_make_lesion_frame(16, seed=30)), "image/jpeg")},
        )
        ep_pdf = client.get(f"/api/v1/episodes/{ep['id']}/export.pdf")
        assert ep_pdf.status_code == 200
        assert ep_pdf.headers["content-type"] == "application/pdf"
        assert ep_pdf.headers["cloudflare-cdn-cache-control"] == "no-store"
        assert ep_pdf.content.startswith(b"%PDF-")


def test_vlm_fails_closed_when_gemini_key_missing(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        person_id = client.post("/api/v1/people", json={"display_name": "Keyless Test"}).json()[
            "id"
        ]
        spot_id = client.post(
            f"/api/v1/people/{person_id}/spots",
            json={"label": "Spot", "body_side": "front", "map_x": 0.5, "map_y": 0.5},
        ).json()["id"]
        c0 = client.post(
            f"/api/v1/spots/{spot_id}/captures",
            data={"shot_type": "closeup"},
            files={"file": ("a.jpg", _bgr_to_jpeg(_make_lesion_frame(20, seed=1)), "image/jpeg")},
        ).json()["id"]
        c1 = client.post(
            f"/api/v1/spots/{spot_id}/captures",
            data={"shot_type": "closeup"},
            files={"file": ("b.jpg", _bgr_to_jpeg(_make_lesion_frame(22, seed=2)), "image/jpeg")},
        ).json()["id"]

        res = client.post(
            f"/api/v1/spots/{spot_id}/analysis-runs",
            json={"baseline_capture_id": c0, "current_capture_id": c1},
        )
        assert res.status_code == 503
