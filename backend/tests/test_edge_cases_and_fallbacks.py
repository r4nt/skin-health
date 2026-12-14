from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import cv2
import httpx
import jwt
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.cv import alignment as alignment_mod
from app.cv import vlm as vlm_mod
from app.cv.alignment import OpenCVECCAligner
from app.cv.embeddings import (
    LocalSpecialistHTTPEmbedder,
    compute_ugly_duckling_zscore,
    cosine_drift,
    get_embedding_provider,
)
from app.cv.interfaces import SanitizedVLMPayload, VLMAnalysisResult
from app.cv.quality import OpenCVQualityAssessor
from app.cv.vlm import GeminiVLMProvider, LocalDeterministicVLMStub, VLMNotConfiguredError
from app.main import create_app
from app.storage import InvalidImageError, MediaStorage, StorageError
from tests.conftest import make_synthetic_jpeg


def _bgr_to_jpeg(bgr: np.ndarray, quality: int = 92) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def test_spa_static_serving_and_api_404_separation(
    test_env: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist_dir = tmp_path / "frontend_dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<html><body>skin-health-spa</body></html>", encoding="utf-8"
    )
    (dist_dir / "manifest.webmanifest").write_text('{"name":"skin-health"}', encoding="utf-8")
    (dist_dir / "assets" / "bundle.js").write_text("console.log('ok');", encoding="utf-8")

    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    get_settings.cache_clear()

    with TestClient(create_app()) as client:
        assert "skin-health-spa" in client.get("/").text
        assert "skin-health-spa" in client.get("/spots/123").text
        assert client.get("/manifest.webmanifest").status_code == 200
        assert client.get("/assets/bundle.js").status_code == 200
        # Unknown /api/* paths must still return 404, never index.html
        api_404 = client.get("/api/v1/nonexistent")
        assert api_404.status_code == 404


def test_storage_path_traversal_size_limit_and_sha_verify(tmp_path: Path) -> None:
    storage = MediaStorage(tmp_path / "store", max_upload_bytes=500)
    with pytest.raises(InvalidImageError):
        storage.save_spot_capture("p1", "s1", "c1", b"")

    big_jpg = make_synthetic_jpeg(size=(400, 400))
    assert len(big_jpg) > 500
    with pytest.raises(InvalidImageError):
        storage.save_spot_capture("p1", "s1", "c2", big_jpg)

    normal_storage = MediaStorage(tmp_path / "store2")
    stored = normal_storage.save_spot_capture("p1", "s1", "c3", big_jpg)
    assert normal_storage.verify_sha256(stored.raw_path, stored.sha256) is True
    assert normal_storage.verify_sha256(stored.raw_path, "0" * 64) is False

    with pytest.raises(StorageError):
        normal_storage.resolve_raw_path("../outside.jpg")
    with pytest.raises(StorageError):
        normal_storage.thumbnail_path_for("derived/invalid.jpg")
    with pytest.raises(FileNotFoundError):
        normal_storage.resolve_raw_path("raw/p1/s1/missing.jpg")


def test_quality_gate_exposure_and_large_image_scaling() -> None:
    qa = OpenCVQualityAssessor()

    # Large dark image (>800px triggers downscale branch + dark issue)
    dark = np.full((700, 1000, 3), 10, dtype=np.uint8)
    dark_res = qa.assess_bgr(dark)
    assert dark_res.passed is False
    assert any("dark" in issue.lower() for issue in dark_res.issues)

    # Overexposed image (mean brightness > 235)
    bright = np.full((300, 400, 3), 248, dtype=np.uint8)
    bright_res = qa.assess_bgr(bright)
    assert bright_res.passed is False
    assert any("overexposed" in issue.lower() for issue in bright_res.issues)


def test_alignment_orb_fallback_and_unaligned_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    aligner = OpenCVECCAligner()

    # Create textured image pair with rich corners for ORB
    rng = np.random.default_rng(99)
    base = np.full((360, 480, 3), (150, 175, 200), dtype=np.uint8)
    for _ in range(45):
        cx, cy = int(rng.integers(40, 440)), int(rng.integers(40, 320))
        rad = int(rng.integers(5, 16))
        col = tuple(int(c) for c in rng.integers(30, 110, size=3))
        cv2.circle(base, (cx, cy), rad, col, -1)

    shift = np.float32([[1, 0, 12], [0, 1, -8]])
    shifted = cv2.warpAffine(base, shift, (480, 360), borderMode=cv2.BORDER_REPLICATE)

    p0 = tmp_path / "orb_t0.jpg"
    p1 = tmp_path / "orb_t1.jpg"
    p0.write_bytes(_bgr_to_jpeg(base))
    p1.write_bytes(_bgr_to_jpeg(shifted))

    # Force ECC to fail so ORB partial-affine fallback runs
    monkeypatch.setattr(alignment_mod, "_try_ecc_euclidean", lambda *_a, **_kw: None)
    orb_pair = aligner.align(p0, p1, tmp_path / "out_orb")
    assert orb_pair.alignment_method == "opencv_orb_affine"
    assert orb_pair.alignment_score is not None and orb_pair.alignment_score >= 0.2
    assert orb_pair.baseline_crop_path.is_file()
    assert orb_pair.current_crop_path.is_file()

    # Uniform blank frames fail both ECC & ORB -> clean unaligned_fallback
    blank = np.full((240, 320, 3), (180, 180, 180), dtype=np.uint8)
    b0 = tmp_path / "blank0.jpg"
    b1 = tmp_path / "blank1.jpg"
    b0.write_bytes(_bgr_to_jpeg(blank))
    b1.write_bytes(_bgr_to_jpeg(blank))
    fb_pair = aligner.align(b0, b1, tmp_path / "out_fb")
    assert fb_pair.alignment_method == "unaligned_fallback"
    assert fb_pair.alignment_score is None


def test_vlm_gemini_mock_and_local_stub_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    sample_json = VLMAnalysisResult(
        capture_qa={"comparable": True, "confounders": [], "retake_reason": None},
        grounded_deltas={
            "diameter_change_mm": 0.1,
            "area_change_pct": 2.0,
            "embedding_drift_score": 0.04,
            "visual_confirmation_of_cv_metrics": "Consistent with CV metrics.",
        },
        abcde_diff={
            "asymmetry_changed": False,
            "border_changed": False,
            "color_changed": False,
            "diameter_changed": False,
            "surface_evolution": [],
            "evidence_notes": "No visible change.",
        },
        review_priority="no_visible_change",
        doctor_handoff_summary="Comparable close-ups with no visible change.",
    ).model_dump_json()

    captured_calls: list[dict] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            captured_calls.append(kwargs)
            return SimpleNamespace(text=sample_json)

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.models = FakeModels()

    monkeypatch.setattr(vlm_mod.genai, "Client", FakeClient)

    provider = GeminiVLMProvider(api_key="test-key", model_id="gemini-2.5-pro")
    payload = SanitizedVLMPayload(
        spot_id="spot-uuid-1",
        baseline_capture_id="cap-uuid-0",
        current_capture_id="cap-uuid-1",
        baseline_crop_jpeg=make_synthetic_jpeg(),
        current_crop_jpeg=make_synthetic_jpeg(),
        tool_inputs={"diameter_change_mm": 0.1},
    )
    res = provider.analyze_pair(payload)
    assert res.review_priority == "no_visible_change"
    assert len(captured_calls) == 1
    assert captured_calls[0]["model"] == "gemini-2.5-pro"

    # Local stub: retake_photo branch & no_visible_change branch
    stub = LocalDeterministicVLMStub()
    retake_payload = payload.model_copy(
        update={"tool_inputs": {"baseline_quality_score": 0.2, "current_quality_score": 0.9}}
    )
    assert stub.analyze_pair(retake_payload).review_priority == "retake_photo"

    stable_payload = payload.model_copy(
        update={
            "tool_inputs": {
                "baseline_quality_score": 0.9,
                "current_quality_score": 0.88,
                "diameter_change_mm": 0.1,
                "area_change_pct": 2.0,
                "embedding_drift_score": 0.03,
            }
        }
    )
    assert stub.analyze_pair(stable_payload).review_priority == "no_visible_change"

    # Unsupported VLM_PROVIDER fails closed
    bad_settings = Settings(VLM_PROVIDER="unknown_vendor")
    with pytest.raises(VLMNotConfiguredError):
        vlm_mod.get_vlm_provider(bad_settings)


def test_http_specialist_embedder_and_edge_math(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    crop = tmp_path / "crop.jpg"
    crop.write_bytes(make_synthetic_jpeg())

    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"embedding": [3.0, 4.0, 0.0]}

    class FakeHttpClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, url: str, json: dict):
            assert url == "http://medsiglip:8080/embed"
            assert json["model_id"] == "google/medsiglip-448"
            assert isinstance(json["image_jpeg_b64"], str)
            return FakeResp()

    monkeypatch.setattr(httpx, "Client", FakeHttpClient)

    s = Settings(
        EMBEDDING_PROVIDER="http_local",
        EMBEDDING_MODEL_ID="google/medsiglip-448",
        EMBEDDING_ENDPOINT_URL="http://medsiglip:8080/embed",
    )
    emb = get_embedding_provider(s)
    assert isinstance(emb, LocalSpecialistHTTPEmbedder)
    vec = emb.embed_crop(crop)
    assert vec == pytest.approx([0.6, 0.8, 0.0], abs=1e-4)

    # Edge cases for cosine drift and ugly-duckling z-score
    assert cosine_drift([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert compute_ugly_duckling_zscore([1.0, 0.0], [[1.0, 0.0]]) is None
    assert compute_ugly_duckling_zscore([1.0, 0.0], [[1.0, 0.0], [1.0, 0.0]]) == 0.0


def test_cloudflare_access_real_rsa_jwt_verification(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    team_domain = "https://family-test.cloudflareaccess.com"
    aud = "aud-tag-xyz"
    token = jwt.encode(
        {"aud": aud, "iss": team_domain, "email": "family@example.invalid"},
        private_key,
        algorithm="RS256",
    )

    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", team_domain)
    monkeypatch.setenv("CF_ACCESS_AUD", aud)
    get_settings.cache_clear()

    import app.security as sec_mod

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, _tok: str):
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(sec_mod, "_get_jwks_client", lambda _url: FakeJWKClient())

    with TestClient(create_app()) as client:
        # Works via Cf-Access-Jwt-Assertion header
        r_hdr = client.get("/api/v1/people", headers={"Cf-Access-Jwt-Assertion": token})
        assert r_hdr.status_code == 200
        # Works via CF_Authorization cookie
        client.cookies.set("CF_Authorization", token)
        r_cookie = client.get("/api/v1/people")
        assert r_cookie.status_code == 200


def test_api_list_get_and_404_error_paths(client: TestClient) -> None:
    # 404s on missing resources
    assert client.get("/api/v1/people/missing").status_code == 404
    assert client.patch("/api/v1/people/missing", json={"display_name": "X"}).status_code == 404
    assert client.get("/api/v1/people/missing/spots").status_code == 404
    assert client.get("/api/v1/spots/missing").status_code == 404
    assert client.patch("/api/v1/spots/missing", json={"label": "X"}).status_code == 404
    assert client.get("/api/v1/spots/missing/captures").status_code == 404
    assert client.get("/api/v1/captures/missing/image").status_code == 404
    assert client.post("/api/v1/captures/missing/reprocess-cv").status_code == 404
    assert client.get("/api/v1/people/missing/episodes").status_code == 404
    assert client.get("/api/v1/episodes/missing").status_code == 404
    assert client.patch("/api/v1/episodes/missing", json={"symptoms": "X"}).status_code == 404
    assert client.get("/api/v1/spots/missing/export.pdf").status_code == 404
    assert client.get("/api/v1/episodes/missing/export.pdf").status_code == 404
    assert client.get("/api/v1/spots/missing/analysis-runs").status_code == 404
    assert (
        client.post(
            "/api/v1/cv/quality-check",
            files={"file": ("bad.jpg", b"not-jpeg", "image/jpeg")},
        ).status_code
        == 422
    )

    # Exercise list/get happy paths for people, spots, captures, episodes + photo validation
    p = client.post("/api/v1/people", json={"display_name": "Riley Test"}).json()
    assert len(client.get("/api/v1/people").json()) == 1
    assert client.get(f"/api/v1/people/{p['id']}").status_code == 200

    s = client.post(
        f"/api/v1/people/{p['id']}/spots",
        json={"label": "Knee spot", "body_side": "front", "map_x": 0.4, "map_y": 0.7},
    ).json()
    assert client.get(f"/api/v1/spots/{s['id']}").status_code == 200
    caps_res = client.get(f"/api/v1/spots/{s['id']}/captures", params={"shot_type": "closeup"})
    assert caps_res.json() == []

    ep = client.post(
        f"/api/v1/people/{p['id']}/episodes",
        json={"body_region": "Ankle", "symptoms": "Bug bite"},
    ).json()
    assert len(client.get(f"/api/v1/people/{p['id']}/episodes").json()) == 1
    assert client.get(f"/api/v1/episodes/{ep['id']}").status_code == 200

    # Episode photo bad SHA & bad JPEG rejected cleanly
    assert (
        client.post(
            f"/api/v1/episodes/{ep['id']}/photos",
            data={"client_sha256": "f" * 64},
            files={"file": ("x.jpg", make_synthetic_jpeg(), "image/jpeg")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/episodes/{ep['id']}/photos",
            files={"file": ("bad.jpg", b"nope", "image/jpeg")},
        ).status_code
        == 422
    )
    assert client.get(f"/api/v1/episodes/{ep['id']}/photos/missing").status_code == 404
