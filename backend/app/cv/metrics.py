"""Deterministic lesion segmentation and geometric/CIELAB metrics."""

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.cv.interfaces import LesionMetrics
from app.cv.io_utils import load_bgr_from_path, save_bgr_jpeg_atomic


@dataclass
class DetailedLesionAnalysis:
    metrics: LesionMetrics
    major_axis_px: float | None
    area_px: float | None
    segmented: bool
    crop_path: Path | None
    lesion_bbox: tuple[int, int, int, int] | None = None  # (x0, y0, x1, y1)


def _opencv_lab_to_cie(lab_pixel: np.ndarray) -> np.ndarray:
    """Convert OpenCV 8-bit LAB (L:0..255, a:0..255, b:0..255) to CIE L*a*b*."""
    l_star = float(lab_pixel[0]) * (100.0 / 255.0)
    a_star = float(lab_pixel[1]) - 128.0
    b_star = float(lab_pixel[2]) - 128.0
    return np.array([l_star, a_star, b_star], dtype=np.float64)


def _compute_asymmetry_index(mask: np.ndarray, angle_deg: float) -> float:
    """Compute bilateral asymmetry index in [0, 1] after rotating mask onto its principal axis."""
    ys, xs = np.nonzero(mask)
    if len(xs) < 10:
        return 0.0
    cx = float(np.mean(xs))
    cy = float(np.mean(ys))
    h, w = mask.shape[:2]

    rot = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)
    aligned = cv2.warpAffine(
        mask.astype(np.uint8),
        rot,
        (w, h),
        flags=cv2.INTER_NEAREST,
        borderValue=0,
    )
    ays, axs = np.nonzero(aligned)
    if len(axs) < 10:
        return 0.0
    y0, y1 = int(np.min(ays)), int(np.max(ays)) + 1
    x0, x1 = int(np.min(axs)), int(np.max(axs)) + 1
    tight = aligned[y0:y1, x0:x1] > 0

    def flip_mismatch(flipped: np.ndarray) -> float:
        union = np.logical_or(tight, flipped).sum()
        if union == 0:
            return 0.0
        inter = np.logical_and(tight, flipped).sum()
        return float(1.0 - (inter / union))

    h_asym = flip_mismatch(np.fliplr(tight))
    v_asym = flip_mismatch(np.flipud(tight))
    return round(float(np.clip(0.5 * (h_asym + v_asym), 0.0, 1.0)), 4)


class OpenCVLesionAnalyzer:
    """Segments the central lesion contour and computes deterministic ABCDE-relevant metrics."""

    def analyze_bgr(
        self,
        bgr: np.ndarray,
        px_per_mm: float | None = None,
        card_exclusion_bbox: tuple[int, int, int, int] | None = None,
        crop_output_path: Path | None = None,
    ) -> DetailedLesionAnalysis:
        h, w = bgr.shape[:2]
        # Exclude 8% border margin and any detected calibration card footprint
        valid_mask = np.zeros((h, w), dtype=np.uint8)
        my = max(1, int(round(h * 0.08)))
        mx = max(1, int(round(w * 0.08)))
        valid_mask[my : max(my + 1, h - my), mx : max(mx + 1, w - mx)] = 255
        if card_exclusion_bbox is not None:
            cx0, cy0, cx1, cy1 = card_exclusion_bbox
            valid_mask[max(0, cy0) : min(h, cy1), max(0, cx0) : min(w, cx1)] = 0

        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)

        # Estimate background skin LAB from the valid pixels (robust median)
        valid_pixels = lab[valid_mask > 0]
        if len(valid_pixels) < 50:
            crop_saved = self._save_fallback_crop(bgr, crop_output_path)
            return DetailedLesionAnalysis(
                metrics=LesionMetrics(),
                major_axis_px=None,
                area_px=None,
                segmented=False,
                crop_path=crop_saved,
            )

        bg_lab = np.median(valid_pixels, axis=0)
        dist_map = np.linalg.norm(lab - bg_lab[None, None, :], axis=2)
        dist_map = cv2.GaussianBlur(dist_map, (5, 5), 0)
        dist_map[valid_mask == 0] = 0.0

        max_dist = float(np.max(dist_map))
        if max_dist < 10.0:
            # Uniform frame with no distinct pigmented/erythematous lesion
            crop_saved = self._save_fallback_crop(bgr, crop_output_path)
            return DetailedLesionAnalysis(
                metrics=LesionMetrics(),
                major_axis_px=None,
                area_px=None,
                segmented=False,
                crop_path=crop_saved,
            )

        scaled = np.clip((dist_map / max_dist) * 255.0, 0, 255).astype(np.uint8)
        otsu_thresh, _ = cv2.threshold(
            scaled[valid_mask > 0], 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
        # Enforce a floor so slight illumination gradients don't become fake lesions
        effective_thresh = max(float(otsu_thresh), 64.0)
        binary = ((scaled >= effective_thresh) & (valid_mask > 0)).astype(np.uint8) * 255

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        valid_area = float(np.count_nonzero(valid_mask))
        min_area = max(36.0, valid_area * 0.001)
        max_area = valid_area * 0.50

        center_x = w / 2.0
        center_y = h / 2.0
        best_contour = None
        best_score = float("inf")

        for cnt in contours:
            area = float(cv2.contourArea(cnt))
            if area < min_area or area > max_area:
                continue
            moments = cv2.moments(cnt)
            if moments["m00"] <= 0:
                continue
            cx = moments["m10"] / moments["m00"]
            cy = moments["m01"] / moments["m00"]
            center_dist = math.hypot(cx - center_x, cy - center_y) / max(math.hypot(w, h), 1.0)
            # Prefer central, substantial contours
            rank = center_dist - 0.15 * min(1.0, area / (valid_area * 0.1))
            if rank < best_score:
                best_score = rank
                best_contour = cnt

        if best_contour is None:
            crop_saved = self._save_fallback_crop(bgr, crop_output_path)
            return DetailedLesionAnalysis(
                metrics=LesionMetrics(),
                major_axis_px=None,
                area_px=None,
                segmented=False,
                crop_path=crop_saved,
            )

        area_px = float(cv2.contourArea(best_contour))
        perimeter_px = float(cv2.arcLength(best_contour, True))
        compactness = (
            min(1.0, (4.0 * math.pi * area_px) / (perimeter_px * perimeter_px))
            if perimeter_px > 0
            else 0.0
        )

        if len(best_contour) >= 5:
            (_, _), (ax1, ax2), angle = cv2.fitEllipse(best_contour)
            major_axis_px = float(max(ax1, ax2))
        else:
            (_, _), (rw, rh), angle = cv2.minAreaRect(best_contour)
            major_axis_px = float(max(rw, rh))

        lesion_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(lesion_mask, [best_contour], -1, 255, thickness=-1)

        asymmetry = _compute_asymmetry_index(lesion_mask, float(angle))

        # Compute CIELAB Delta-E between lesion interior and immediate surrounding skin ring
        ring_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
        dilated = cv2.dilate(lesion_mask, ring_kernel)
        ring_mask = (dilated > 0) & (lesion_mask == 0) & (valid_mask > 0)

        lesion_lab_median = _opencv_lab_to_cie(np.median(lab[lesion_mask > 0], axis=0))
        if np.count_nonzero(ring_mask) >= 20:
            skin_lab_median = _opencv_lab_to_cie(np.median(lab[ring_mask], axis=0))
        else:
            skin_lab_median = _opencv_lab_to_cie(bg_lab)
        delta_e = float(np.linalg.norm(lesion_lab_median - skin_lab_median))

        major_axis_mm: float | None = None
        area_mm2: float | None = None
        if px_per_mm is not None and px_per_mm > 0:
            major_axis_mm = round(major_axis_px / px_per_mm, 3)
            area_mm2 = round(area_px / (px_per_mm * px_per_mm), 3)

        x, y, bw, bh = cv2.boundingRect(best_contour)
        lesion_bbox = (int(x), int(y), int(x + bw), int(y + bh))

        crop_saved: Path | None = None
        if crop_output_path is not None:
            side = int(round(max(bw, bh) * 2.2))
            side = max(side, 96)
            cx = x + bw // 2
            cy = y + bh // 2
            x0 = max(0, cx - side // 2)
            y0 = max(0, cy - side // 2)
            x1 = min(w, x0 + side)
            y1 = min(h, y0 + side)
            x0 = max(0, x1 - side)
            y0 = max(0, y1 - side)
            crop_saved = save_bgr_jpeg_atomic(bgr[y0:y1, x0:x1], crop_output_path, quality=92)

        return DetailedLesionAnalysis(
            metrics=LesionMetrics(
                major_axis_mm=major_axis_mm,
                area_mm2=area_mm2,
                border_compactness=round(compactness, 4),
                asymmetry_index=asymmetry,
                cielab_delta_e=round(delta_e, 2),
            ),
            major_axis_px=round(major_axis_px, 2),
            area_px=round(area_px, 2),
            segmented=True,
            crop_path=crop_saved,
            lesion_bbox=lesion_bbox,
        )

    def _save_fallback_crop(self, bgr: np.ndarray, crop_output_path: Path | None) -> Path | None:
        if crop_output_path is None:
            return None
        h, w = bgr.shape[:2]
        side = max(64, int(round(min(h, w) * 0.6)))
        y0 = max(0, (h - side) // 2)
        x0 = max(0, (w - side) // 2)
        return save_bgr_jpeg_atomic(
            bgr[y0 : y0 + side, x0 : x0 + side], crop_output_path, quality=92
        )

    def measure(self, crop_path: Path, px_per_mm: float | None) -> LesionMetrics:
        return self.analyze_bgr(load_bgr_from_path(crop_path), px_per_mm=px_per_mm).metrics
