"""ArUco 10x10 mm calibration card detector, tilt rectifier, and 18% gray white-balancer."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.cv.interfaces import CalibrationResult
from app.cv.io_utils import load_bgr_from_bytes, load_bgr_from_path, save_bgr_jpeg_atomic

MARKER_SIZE_MM = 10.0
VALID_CARD_MARKER_IDS = {0, 1, 2, 3}
# 18% neutral gray patch interior in marker-local mm coordinates (2 mm inset on each edge):
# Marker is [0, 10] x [0, 10] mm; 18% gray patch on card is [15, 31] x [0, 10] mm.
GRAY_PATCH_MM_X0 = 17.0
GRAY_PATCH_MM_X1 = 29.0
GRAY_PATCH_MM_Y0 = 2.0
GRAY_PATCH_MM_Y1 = 8.0
TARGET_18_GRAY_SRGB = 118.0
MAX_WARPED_SIDE_PX = 2400


@dataclass
class DetailedCalibration:
    result: CalibrationResult
    calibrated_bgr: np.ndarray | None
    card_exclusion_bbox: tuple[int, int, int, int] | None  # (x0, y0, x1, y1) in output image


class OpenCVCalibrationDetector:
    """Detects DICT_4X4_50 10x10mm card, computes scale, rectifies tilt, and white-balances."""

    def __init__(self) -> None:
        self._dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        self._params = cv2.aruco.DetectorParameters()
        self._detector = cv2.aruco.ArucoDetector(self._dictionary, self._params)

    def detect_and_normalize_bgr(
        self, bgr: np.ndarray, output_path: Path | None = None
    ) -> DetailedCalibration:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        corners_list, ids, _ = self._detector.detectMarkers(gray)

        if ids is None or len(ids) == 0:
            return DetailedCalibration(
                result=CalibrationResult(marker_detected=False),
                calibrated_bgr=None,
                card_exclusion_bbox=None,
            )

        # Pick the largest valid calibration card marker (IDs 0..3)
        best_idx: int | None = None
        best_area = -1.0
        for idx, raw_id in enumerate(ids.flatten()):
            marker_id = int(raw_id)
            if marker_id not in VALID_CARD_MARKER_IDS:
                continue
            pts = corners_list[idx].reshape(4, 2)
            area = float(cv2.contourArea(pts.astype(np.float32)))
            if area > best_area:
                best_area = area
                best_idx = idx

        if best_idx is None:
            return DetailedCalibration(
                result=CalibrationResult(marker_detected=False),
                calibrated_bgr=None,
                card_exclusion_bbox=None,
            )

        marker_id = int(ids.flatten()[best_idx])
        src_pts = corners_list[best_idx].reshape(4, 2).astype(np.float32)

        # Estimate px_per_mm from the 4 edge lengths of the 10x10mm marker
        edges = [
            float(np.linalg.norm(src_pts[(i + 1) % 4] - src_pts[i]))
            for i in range(4)
        ]
        mean_side_px = sum(edges) / 4.0
        if mean_side_px < 12.0:
            return DetailedCalibration(
                result=CalibrationResult(marker_detected=False),
                calibrated_bgr=None,
                card_exclusion_bbox=None,
            )
        px_per_mm = mean_side_px / MARKER_SIZE_MM

        # Compute fronto-parallel homography preserving marker scale and full-frame context
        h, w = bgr.shape[:2]
        dst_marker = np.array(
            [
                [0.0, 0.0],
                [mean_side_px, 0.0],
                [mean_side_px, mean_side_px],
                [0.0, mean_side_px],
            ],
            dtype=np.float32,
        )
        homography_base = cv2.getPerspectiveTransform(src_pts, dst_marker)

        img_corners = np.array(
            [[[0.0, 0.0]], [[float(w), 0.0]], [[float(w), float(h)]], [[0.0, float(h)]]],
            dtype=np.float32,
        )
        warped_corners = cv2.perspectiveTransform(img_corners, homography_base).reshape(4, 2)
        min_x, min_y = float(np.min(warped_corners[:, 0])), float(np.min(warped_corners[:, 1]))
        max_x, max_y = float(np.max(warped_corners[:, 0])), float(np.max(warped_corners[:, 1]))
        out_w = max_x - min_x
        out_h = max_y - min_y

        homography_applied = False
        work_bgr = bgr.copy()
        marker_origin_x = 0.0
        marker_origin_y = 0.0

        # Guard against degenerate homographies (extreme oblique angles > 3x expansion)
        if 32 <= out_w <= max(w, h) * 3.0 and 32 <= out_h <= max(w, h) * 3.0:
            scale_cap = 1.0
            longest = max(out_w, out_h)
            if longest > MAX_WARPED_SIDE_PX:
                scale_cap = MAX_WARPED_SIDE_PX / longest
            final_w = max(1, int(round(out_w * scale_cap)))
            final_h = max(1, int(round(out_h * scale_cap)))

            translate = np.array(
                [
                    [scale_cap, 0.0, -min_x * scale_cap],
                    [0.0, scale_cap, -min_y * scale_cap],
                    [0.0, 0.0, 1.0],
                ],
                dtype=np.float64,
            )
            full_h = translate @ homography_base
            work_bgr = cv2.warpPerspective(
                bgr,
                full_h,
                (final_w, final_h),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REPLICATE,
            )
            px_per_mm *= scale_cap
            marker_origin_x = -min_x * scale_cap
            marker_origin_y = -min_y * scale_cap
            homography_applied = True

        # Sample the 18% neutral gray patch to white-balance and exposure-normalize
        white_balance_applied = False
        card_bbox: tuple[int, int, int, int] | None = None
        if homography_applied:
            wh, ww = work_bgr.shape[:2]
            gx0 = int(round(marker_origin_x + GRAY_PATCH_MM_X0 * px_per_mm))
            gx1 = int(round(marker_origin_x + GRAY_PATCH_MM_X1 * px_per_mm))
            gy0 = int(round(marker_origin_y + GRAY_PATCH_MM_Y0 * px_per_mm))
            gy1 = int(round(marker_origin_y + GRAY_PATCH_MM_Y1 * px_per_mm))

            # Track approximate card footprint (-5..45 mm x -5..29 mm) so lesion segmenter avoids it
            cx0 = max(0, int(round(marker_origin_x - 5.0 * px_per_mm)))
            cy0 = max(0, int(round(marker_origin_y - 5.0 * px_per_mm)))
            cx1 = min(ww, int(round(marker_origin_x + 44.0 * px_per_mm)))
            cy1 = min(wh, int(round(marker_origin_y + 29.0 * px_per_mm)))
            card_bbox = (cx0, cy0, cx1, cy1)

            if (
                0 <= gx0 < gx1 <= ww
                and 0 <= gy0 < gy1 <= wh
                and (gx1 - gx0) >= 6
                and (gy1 - gy0) >= 4
            ):
                patch = work_bgr[gy0:gy1, gx0:gx1]
                medians = np.median(patch.reshape(-1, 3), axis=0).astype(np.float32)
                if np.all(medians >= 25.0) and np.all(medians <= 240.0):
                    gains = np.clip(TARGET_18_GRAY_SRGB / medians, 0.55, 1.85)
                    balanced = np.clip(work_bgr.astype(np.float32) * gains[None, None, :], 0, 255)
                    work_bgr = balanced.astype(np.uint8)
                    white_balance_applied = True

        saved_path: Path | None = None
        if output_path is not None:
            saved_path = save_bgr_jpeg_atomic(work_bgr, output_path, quality=92)

        return DetailedCalibration(
            result=CalibrationResult(
                marker_detected=True,
                marker_id=marker_id,
                px_per_mm=round(float(px_per_mm), 4),
                homography_applied=homography_applied,
                white_balance_applied=white_balance_applied,
                calibrated_path=saved_path,
            ),
            calibrated_bgr=work_bgr,
            card_exclusion_bbox=card_bbox,
        )

    def detect_bytes_preview(self, data: bytes) -> CalibrationResult:
        return self.detect_and_normalize_bgr(load_bgr_from_bytes(data), output_path=None).result

    def detect_and_normalize(self, raw_image_path: Path, output_path: Path) -> CalibrationResult:
        return self.detect_and_normalize_bgr(
            load_bgr_from_path(raw_image_path), output_path=output_path
        ).result
