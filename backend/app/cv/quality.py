"""Synchronous capture quality gate (Laplacian blur + specular glare + exposure)."""

from pathlib import Path

import cv2
import numpy as np

from app.cv.interfaces import QualityGateResult
from app.cv.io_utils import load_bgr_from_bytes, load_bgr_from_path


class OpenCVQualityAssessor:
    """Deterministic OpenCV quality gate for instant retake feedback."""

    def __init__(
        self,
        min_blur_variance: float = 55.0,
        max_glare_ratio: float = 0.06,
        min_brightness: float = 35.0,
        max_brightness: float = 235.0,
    ) -> None:
        self.min_blur_variance = min_blur_variance
        self.max_glare_ratio = max_glare_ratio
        self.min_brightness = min_brightness
        self.max_brightness = max_brightness

    def assess_bgr(self, bgr: np.ndarray) -> QualityGateResult:
        h, w = bgr.shape[:2]
        # Normalize working width to 800px so Laplacian variance thresholds are scale-consistent
        target_w = 800
        if w > target_w:
            scale = target_w / float(w)
            work = cv2.resize(
                bgr, (target_w, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA
            )
        else:
            work = bgr

        wh, ww = work.shape[:2]
        # Evaluate central 60% ROI where the lesion is framed
        y0, y1 = int(wh * 0.2), max(int(wh * 0.8), int(wh * 0.2) + 1)
        x0, x1 = int(ww * 0.2), max(int(ww * 0.8), int(ww * 0.2) + 1)
        roi = work[y0:y1, x0:x1]

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]
        val = hsv[:, :, 2]
        # Specular glare: near-white highlights (high value, low saturation)
        glare_mask = (val >= 246) & (sat <= 38)
        glare_ratio = float(np.mean(glare_mask))

        mean_brightness = float(np.mean(val))

        issues: list[str] = []
        if blur_var < self.min_blur_variance:
            issues.append(
                f"Image appears blurry (sharpness {blur_var:.1f} < {self.min_blur_variance:.0f}); "
                "hold steady or move slightly back so focus locks."
            )
        if glare_ratio > self.max_glare_ratio:
            issues.append(
                f"High specular glare ({glare_ratio * 100:.1f}% > "
                f"{self.max_glare_ratio * 100:.0f}%); "
                "tilt camera slightly or diffuse direct flash."
            )
        if mean_brightness < self.min_brightness:
            issues.append("Image is too dark; move to brighter indirect light.")
        elif mean_brightness > self.max_brightness:
            issues.append("Image is overexposed; reduce direct light or flash.")

        # Composite 0..1 score combining sharpness, glare penalty, and exposure health
        sharpness_score = min(1.0, blur_var / (self.min_blur_variance * 2.5))
        glare_score = max(0.0, 1.0 - (glare_ratio / max(self.max_glare_ratio * 2.0, 1e-6)))
        if mean_brightness < self.min_brightness:
            exposure_score = max(0.0, mean_brightness / self.min_brightness)
        elif mean_brightness > self.max_brightness:
            exposure_score = max(0.0, (255.0 - mean_brightness) / (255.0 - self.max_brightness))
        else:
            exposure_score = 1.0

        raw_score = 0.55 * sharpness_score + 0.30 * glare_score + 0.15 * exposure_score
        quality_score = round(float(np.clip(raw_score, 0.0, 1.0)), 4)

        return QualityGateResult(
            passed=len(issues) == 0,
            quality_score=quality_score,
            blur_variance=round(blur_var, 2),
            glare_ratio=round(glare_ratio, 4),
            issues=issues,
        )

    def assess_bytes(self, data: bytes) -> QualityGateResult:
        return self.assess_bgr(load_bgr_from_bytes(data))

    def assess(self, raw_image_path: Path) -> QualityGateResult:
        return self.assess_bgr(load_bgr_from_path(raw_image_path))
