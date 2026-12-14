"""Shared image I/O helpers for deterministic CV modules.

Reads raw images with EXIF orientation applied (in memory, never mutating raw/),
and writes EXIF-stripped JPEG artifacts atomically into derived/.
"""

import os
import tempfile
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


def load_bgr_from_bytes(data: bytes) -> np.ndarray:
    """Decode JPEG bytes into an EXIF-oriented OpenCV BGR uint8 array."""
    with Image.open(BytesIO(data)) as img:
        oriented = ImageOps.exif_transpose(img).convert("RGB")
        rgb = np.asarray(oriented, dtype=np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def load_bgr_from_path(path: Path) -> np.ndarray:
    """Load an image file into an EXIF-oriented OpenCV BGR uint8 array."""
    return load_bgr_from_bytes(path.read_bytes())


def save_bgr_jpeg_atomic(bgr: np.ndarray, output_path: Path, quality: int = 92) -> Path:
    """Write a BGR array as an EXIF-stripped JPEG atomically into derived/."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(rgb)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    jpeg_bytes = buf.getvalue()

    fd, tmp_name = tempfile.mkstemp(prefix=".cv_", suffix=".jpg", dir=output_path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(jpeg_bytes)
            handle.flush()
        os.replace(tmp_path, output_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return output_path
