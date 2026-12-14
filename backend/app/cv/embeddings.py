"""Pluggable local specialist embedding interface for drift and ugly-duckling scoring.

Supports:
- Optional local inference sidecar serving google/medsiglip-448 or google/derm-foundation
  (EMBEDDING_PROVIDER=http_local + EMBEDDING_ENDPOINT_URL).
- Zero-dependency local OpenCV CIELAB + radial texture descriptor fallback
  (EMBEDDING_PROVIDER=local_cv) for deterministic offline drift & outlier z-scores.
"""

import base64
import json
import re
from pathlib import Path

import cv2
import httpx
import numpy as np

from app.config import Settings
from app.cv.egress import strip_metadata_and_encode_crop
from app.cv.interfaces import EmbeddingProvider
from app.cv.io_utils import load_bgr_from_path
from app.storage import MediaStorage


def _normalize_vector(vec: np.ndarray) -> list[float]:
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-12:
        return [0.0] * int(vec.shape[0])
    return [round(float(x), 6) for x in (vec / norm)]


def cosine_drift(vec_a: list[float], vec_b: list[float]) -> float:
    """Return longitudinal cosine drift (1 - cosine_similarity) in [0, 2]."""
    a = np.asarray(vec_a, dtype=np.float64)
    b = np.asarray(vec_b, dtype=np.float64)
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-12 or nb <= 1e-12 or a.shape != b.shape:
        return 0.0
    sim = float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))
    return round(1.0 - sim, 4)


def compute_ugly_duckling_zscore(
    target_vec: list[float], peer_vecs: list[list[float]]
) -> float | None:
    """Compute intra-person outlier z-score across a person's active spots (needs >= 3 spots)."""
    all_vecs = [target_vec, *peer_vecs]
    if len(all_vecs) < 3:
        return None
    mat = np.asarray(all_vecs, dtype=np.float64)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        return None
    unit = mat / norms
    centroid = np.mean(unit, axis=0)
    c_norm = float(np.linalg.norm(centroid))
    if c_norm <= 1e-12:
        return None
    centroid /= c_norm

    dists = 1.0 - np.clip(unit @ centroid, -1.0, 1.0)
    mean_d = float(np.mean(dists))
    std_d = float(np.std(dists))
    if std_d <= 1e-6:
        return 0.0
    return round(float((dists[0] - mean_d) / std_d), 3)


class LocalCVDescriptorEmbedder:
    """Deterministic local CIELAB + Sobel-gradient lesion crop descriptor (no GPU required)."""

    def __init__(self, model_id: str = "local-lab-texture-v1") -> None:
        self.model_id = model_id

    def embed_crop(self, crop_path: Path) -> list[float]:
        bgr = load_bgr_from_path(crop_path)
        resized = cv2.resize(bgr, (224, 224), interpolation=cv2.INTER_AREA)
        lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB)

        # 3D-compact per-channel CIELAB histograms (16 bins each = 48 dims)
        features: list[np.ndarray] = []
        for ch in range(3):
            hist = cv2.calcHist([lab], [ch], None, [16], [0, 256]).flatten()
            hist = hist / (np.sum(hist) + 1e-6)
            features.append(hist)

        # Gradient magnitude & orientation summary (16 dims) for border/surface texture
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
        ang_hist, _ = np.histogram(ang, bins=8, range=(0, 360), weights=mag)
        ang_hist = ang_hist / (np.sum(ang_hist) + 1e-6)
        features.append(ang_hist.astype(np.float32))

        # Center vs periphery LAB means (6 dims) capturing lesion-to-skin contrast
        center = lab[56:168, 56:168].reshape(-1, 3).mean(axis=0) / 255.0
        border_mask = np.ones((224, 224), dtype=bool)
        border_mask[56:168, 56:168] = False
        periph = lab[border_mask].reshape(-1, 3).mean(axis=0) / 255.0
        features.append(center.astype(np.float32))
        features.append((center - periph).astype(np.float32))

        vec = np.concatenate(features)
        return _normalize_vector(vec)


class LocalSpecialistHTTPEmbedder:
    """Calls a local specialist vision model sidecar (google/medsiglip-448 or derm-foundation)."""

    def __init__(self, endpoint_url: str, model_id: str) -> None:
        self.endpoint_url = endpoint_url.rstrip("/")
        self.model_id = model_id

    def embed_crop(self, crop_path: Path) -> list[float]:
        # Even local sidecars get EXIF-stripped tight crops
        clean_bytes = strip_metadata_and_encode_crop(crop_path)
        payload = {
            "model_id": self.model_id,
            "image_jpeg_b64": base64.b64encode(clean_bytes).decode("ascii"),
        }
        with httpx.Client(timeout=30.0) as client:
            res = client.post(self.endpoint_url, json=payload)
            res.raise_for_status()
            body = res.json()
        embedding = body.get("embedding")
        if not isinstance(embedding, list) or not embedding:
            raise ValueError("Specialist embedding endpoint returned an empty embedding.")
        return _normalize_vector(np.asarray(embedding, dtype=np.float64))


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    kind = settings.embedding_provider.strip().lower()
    if kind == "http_local" and settings.embedding_endpoint_url.strip():
        return LocalSpecialistHTTPEmbedder(
            endpoint_url=settings.embedding_endpoint_url,
            model_id=settings.embedding_model_id or "google/medsiglip-448",
        )
    return LocalCVDescriptorEmbedder(model_id=settings.embedding_model_id or "local-lab-texture-v1")


def get_or_compute_capture_embedding(
    storage: MediaStorage,
    provider: EmbeddingProvider,
    person_id: str,
    spot_id: str,
    capture_id: str,
    crop_path: Path,
) -> list[float]:
    """Load or compute a rebuildable embedding vector stored under derived/."""
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", provider.model_id).strip("_") or "embedder"
    cache_path = (
        storage.derived_dir
        / person_id
        / spot_id
        / "embeddings"
        / slug
        / f"{capture_id}.json"
    )
    if cache_path.is_file():
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, list) and data:
            return data

    vec = provider.embed_crop(crop_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(vec), encoding="utf-8")
    return vec
