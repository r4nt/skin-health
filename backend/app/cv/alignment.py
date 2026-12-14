"""Cross-session T0/T1 image alignment using OpenCV ECC with ORB affine fallback."""

from pathlib import Path

import cv2
import numpy as np

from app.cv.interfaces import AlignedPair
from app.cv.io_utils import load_bgr_from_path, save_bgr_jpeg_atomic

MAX_ALIGN_WIDTH = 960


def _resize_max_width(bgr: np.ndarray, max_w: int = MAX_ALIGN_WIDTH) -> np.ndarray:
    h, w = bgr.shape[:2]
    if w <= max_w:
        return bgr
    scale = max_w / float(w)
    return cv2.resize(bgr, (max_w, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)


def _try_ecc_euclidean(
    gray_ref: np.ndarray, gray_mov: np.ndarray
) -> tuple[np.ndarray, float] | None:
    """Coarse-to-fine 2-level OpenCV ECC Euclidean (rotation + translation) alignment."""
    h, w = gray_ref.shape[:2]
    warp = np.eye(2, 3, dtype=np.float32)

    # Coarse half-scale pass for larger offsets
    if min(h, w) >= 160:
        ref_small = cv2.resize(gray_ref, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        mov_small = cv2.resize(gray_mov, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        criteria_coarse = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-3)
        try:
            _, warp_small = cv2.findTransformECC(
                ref_small,
                mov_small,
                warp.copy(),
                cv2.MOTION_EUCLIDEAN,
                criteria_coarse,
                None,
                5,
            )
            warp = warp_small
            warp[0, 2] *= 2.0
            warp[1, 2] *= 2.0
        except cv2.error:
            warp = np.eye(2, 3, dtype=np.float32)

    # Fine full-resolution pass
    criteria_fine = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 80, 1e-4)
    try:
        cc, warp_fine = cv2.findTransformECC(
            gray_ref,
            gray_mov,
            warp,
            cv2.MOTION_EUCLIDEAN,
            criteria_fine,
            None,
            5,
        )
    except cv2.error:
        return None

    if not np.isfinite(cc) or cc < 0.2:
        return None
    return warp_fine, float(cc)


def _try_orb_partial_affine(
    gray_ref: np.ndarray, gray_mov: np.ndarray
) -> tuple[np.ndarray, float] | None:
    """Fallback ORB keypoint partial-affine alignment when ECC doesn't converge."""
    orb = cv2.ORB_create(nfeatures=800)
    kp_ref, des_ref = orb.detectAndCompute(gray_ref, None)
    kp_mov, des_mov = orb.detectAndCompute(gray_mov, None)
    if des_ref is None or des_mov is None or len(kp_ref) < 8 or len(kp_mov) < 8:
        return None

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = sorted(matcher.match(des_mov, des_ref), key=lambda m: m.distance)
    good = matches[: min(60, len(matches))]
    if len(good) < 6:
        return None

    pts_mov = np.float32([kp_mov[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    pts_ref = np.float32([kp_ref[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    matrix, inliers = cv2.estimateAffinePartial2D(
        pts_mov, pts_ref, method=cv2.RANSAC, ransacReprojThreshold=4.0
    )
    if matrix is None or inliers is None:
        return None
    inlier_ratio = float(np.mean(inliers))
    if inlier_ratio < 0.2:
        return None
    return matrix.astype(np.float32), inlier_ratio


class OpenCVECCAligner:
    """Aligns follow-up capture T1 onto baseline T0 and writes EXIF-stripped crops to derived/."""

    def align(self, baseline_path: Path, current_path: Path, output_dir: Path) -> AlignedPair:
        ref_bgr = _resize_max_width(load_bgr_from_path(baseline_path))
        mov_bgr_raw = load_bgr_from_path(current_path)
        h, w = ref_bgr.shape[:2]
        mov_bgr = cv2.resize(mov_bgr_raw, (w, h), interpolation=cv2.INTER_AREA)

        gray_ref = cv2.GaussianBlur(cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        gray_mov = cv2.GaussianBlur(cv2.cvtColor(mov_bgr, cv2.COLOR_BGR2GRAY), (5, 5), 0)

        aligned_mov = mov_bgr
        method = "unaligned_fallback"
        score: float | None = None

        ecc = _try_ecc_euclidean(gray_ref, gray_mov)
        if ecc is not None:
            warp, cc = ecc
            aligned_mov = cv2.warpAffine(
                mov_bgr,
                warp,
                (w, h),
                flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
                borderMode=cv2.BORDER_REPLICATE,
            )
            method = "opencv_ecc_euclidean"
            score = round(cc, 4)
        else:
            orb = _try_orb_partial_affine(gray_ref, gray_mov)
            if orb is not None:
                matrix, inlier_ratio = orb
                aligned_mov = cv2.warpAffine(
                    mov_bgr,
                    matrix,
                    (w, h),
                    flags=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                method = "opencv_orb_affine"
                score = round(inlier_ratio, 4)

        t0_path = save_bgr_jpeg_atomic(ref_bgr, output_dir / "t0.jpg", quality=90)
        t1_path = save_bgr_jpeg_atomic(aligned_mov, output_dir / "t1.jpg", quality=90)

        return AlignedPair(
            baseline_crop_path=t0_path,
            current_crop_path=t1_path,
            alignment_method=method,
            alignment_score=score,
        )
