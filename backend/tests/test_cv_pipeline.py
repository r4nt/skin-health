import shutil
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image


def _bgr_to_jpeg(bgr: np.ndarray, quality: int = 94) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _make_textured_skin_canvas(width: int = 640, height: int = 560, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = np.full((height, width, 3), (150, 175, 205), dtype=np.float32)
    noise = rng.normal(0, 7.5, size=(height, width, 1)).astype(np.float32)
    return np.clip(base + noise, 0, 255).astype(np.uint8)


def test_quality_gate_blur_and_glare(client: TestClient, test_env: dict) -> None:
    # Sharp textured frame with a crisp dark lesion
    sharp = _make_textured_skin_canvas(640, 480, seed=1)
    cv2.circle(sharp, (320, 240), 38, (55, 72, 105), -1)
    cv2.circle(sharp, (315, 236), 14, (35, 45, 70), -1)

    sharp_res = client.post(
        "/api/v1/cv/quality-check",
        files={"file": ("sharp.jpg", _bgr_to_jpeg(sharp), "image/jpeg")},
    )
    assert sharp_res.status_code == 200
    sharp_body = sharp_res.json()
    assert sharp_body["qa"]["passed"] is True
    assert sharp_body["qa"]["blur_variance"] > 55.0
    assert sharp_body["qa"]["glare_ratio"] < 0.02

    # Heavily blurred frame -> should fail QA with blur issue
    blurry = cv2.GaussianBlur(sharp, (31, 31), 12)
    blur_res = client.post(
        "/api/v1/cv/quality-check",
        files={"file": ("blurry.jpg", _bgr_to_jpeg(blurry), "image/jpeg")},
    )
    assert blur_res.status_code == 200
    blur_body = blur_res.json()
    assert blur_body["qa"]["passed"] is False
    assert any("blurry" in msg.lower() for msg in blur_body["qa"]["issues"])

    # Heavy specular glare inside central ROI -> should fail QA with glare issue
    glary = sharp.copy()
    cv2.rectangle(glary, (230, 160), (410, 320), (255, 255, 255), -1)
    glare_res = client.post(
        "/api/v1/cv/quality-check",
        files={"file": ("glare.jpg", _bgr_to_jpeg(glary), "image/jpeg")},
    )
    assert glare_res.status_code == 200
    glare_body = glare_res.json()
    assert glare_body["qa"]["passed"] is False
    assert any("glare" in msg.lower() for msg in glare_body["qa"]["issues"])

    # Pre-save QA checks must never write files to immutable raw/
    raw_dir: Path = test_env["storage_root"] / "raw"
    assert list(raw_dir.rglob("*.jpg")) == []


def test_aruco_calibration_white_balance_and_lesion_metrics(
    client: TestClient, test_env: dict
) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "CV Test"}).json()["id"]
    spot_id = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Calibrated spot", "body_side": "front", "map_x": 0.5, "map_y": 0.5},
    ).json()["id"]

    # Build a synthetic calibrated frame at exact 10.0 px/mm (10x10 mm ArUco #0 = 100x100 px)
    canvas = _make_textured_skin_canvas(700, 620, seed=7)

    # White card background around marker (x=40..440, y=40..200)
    cv2.rectangle(canvas, (40, 40), (440, 200), (242, 245, 250), -1)
    aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker_gray = cv2.aruco.generateImageMarker(aruco_dict, 0, 100)
    marker_bgr = cv2.cvtColor(marker_gray, cv2.COLOR_GRAY2BGR)
    # Place 100x100 px marker at (60, 60) -> (160, 160)
    canvas[60:160, 60:160] = marker_bgr

    # Place 18% gray patch at exact card offset (+150..+310 px, 0..100 px from marker origin)
    # Apply warm color cast (B=92, G=118, R=144) to verify white-balance activates
    canvas[60:160, 210:370] = (92, 118, 144)

    # Draw a synthetic 6.0 mm circular dark lesion (radius 30 px at 10 px/mm) centered at (350, 410)
    cv2.circle(canvas, (350, 410), 30, (48, 62, 95), -1)

    upload = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "closeup", "user_notes": "Synthetic card test"},
        files={"file": ("calibrated.jpg", _bgr_to_jpeg(canvas), "image/jpeg")},
    )
    assert upload.status_code == 201
    cap = upload.json()

    assert cap["px_per_mm"] is not None
    assert 9.3 <= cap["px_per_mm"] <= 10.7
    assert cap["quality_score"] is not None and cap["quality_score"] > 0.5
    assert cap["calibrated_url"] is not None
    assert cap["crop_url"] is not None

    cal_meta = cap["cv_metrics_json"]["calibration"]
    assert cal_meta["marker_detected"] is True
    assert cal_meta["marker_id"] == 0
    assert cal_meta["homography_applied"] is True
    assert cal_meta["white_balance_applied"] is True

    lesion = cap["cv_metrics_json"]["lesion"]
    assert lesion["segmented"] is True
    assert 5.0 <= lesion["major_axis_mm"] <= 7.0
    assert 20.0 <= lesion["area_mm2"] <= 36.0
    assert lesion["border_compactness"] > 0.75
    assert lesion["asymmetry_index"] < 0.25
    assert lesion["cielab_delta_e"] > 15.0

    # Wipe derived/ completely and verify calibrated & crop variants rebuild cleanly from raw/
    shutil.rmtree(test_env["storage_root"] / "derived")
    assert client.get(cap["calibrated_url"]).status_code == 200
    assert client.get(cap["crop_url"]).status_code == 200

    # Verify explicit reprocess endpoint succeeds
    reproc = client.post(f"/api/v1/captures/{cap['id']}/reprocess-cv")
    assert reproc.status_code == 200
    assert reproc.json()["px_per_mm"] == cap["px_per_mm"]


def test_cross_session_ecc_alignment(client: TestClient, test_env: dict) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Align Test"}).json()["id"]
    spot_id = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Alignable spot", "body_side": "back", "map_x": 0.4, "map_y": 0.4},
    ).json()["id"]

    # Create T0 with rich synthetic skin landmarks + central lesion
    t0 = _make_textured_skin_canvas(480, 360, seed=11)
    cv2.circle(t0, (240, 180), 28, (55, 70, 100), -1)
    cv2.circle(t0, (140, 110), 10, (95, 115, 145), -1)
    cv2.circle(t0, (345, 255), 12, (90, 110, 140), -1)
    cv2.line(t0, (80, 290), (400, 275), (120, 140, 170), 2)

    # Shift T0 by (+14 px, -10 px) to synthesize T1 follow-up capture
    shift = np.float32([[1, 0, 14], [0, 1, -10]])
    t1 = cv2.warpAffine(t0, shift, (480, 360), borderMode=cv2.BORDER_REPLICATE)

    c0 = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "closeup"},
        files={"file": ("t0.jpg", _bgr_to_jpeg(t0), "image/jpeg")},
    ).json()
    c1 = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "closeup"},
        files={"file": ("t1.jpg", _bgr_to_jpeg(t1), "image/jpeg")},
    ).json()

    align_res = client.get(
        f"/api/v1/spots/{spot_id}/align",
        params={"baseline_id": c0["id"], "current_id": c1["id"]},
    )
    assert align_res.status_code == 200
    pair = align_res.json()
    assert pair["alignment_method"] == "opencv_ecc_euclidean"
    assert pair["alignment_score"] is not None and pair["alignment_score"] > 0.85

    r0 = client.get(pair["baseline_aligned_url"])
    r1 = client.get(pair["current_aligned_url"])
    assert r0.status_code == 200
    assert r1.status_code == 200
    assert r0.headers["cloudflare-cdn-cache-control"] == "no-store"

    # Wipe derived/ and verify aligned images rebuild transparently on demand
    shutil.rmtree(test_env["storage_root"] / "derived")
    assert client.get(pair["current_aligned_url"]).status_code == 200
