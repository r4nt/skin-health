"""Deterministic CV orchestration pipeline for Milestone 2.

Coordinates synchronous QA, ArUco scale/white-balance calibration, lesion segmentation,
and cross-session T0/T1 alignment while strictly preserving raw/ immutability and
keeping all generated artifacts rebuildable under derived/.
"""

from dataclasses import dataclass
from pathlib import Path

from app.cv.alignment import OpenCVECCAligner
from app.cv.calibration import OpenCVCalibrationDetector
from app.cv.interfaces import AlignedPair, CalibrationResult, QualityGateResult
from app.cv.io_utils import load_bgr_from_path, save_bgr_jpeg_atomic
from app.cv.metrics import OpenCVLesionAnalyzer
from app.cv.quality import OpenCVQualityAssessor
from app.storage import MediaStorage


@dataclass
class CaptureCVOutput:
    quality_score: float
    px_per_mm: float | None
    cv_metrics_json: dict


class DeterministicCVPipeline:
    """Facade combining M2 deterministic OpenCV processors."""

    def __init__(self, storage: MediaStorage) -> None:
        self.storage = storage
        self.quality = OpenCVQualityAssessor()
        self.calibration = OpenCVCalibrationDetector()
        self.lesion = OpenCVLesionAnalyzer()
        self.aligner = OpenCVECCAligner()

    def preview_quality_and_card(
        self, jpeg_bytes: bytes
    ) -> tuple[QualityGateResult, CalibrationResult]:
        qa = self.quality.assess_bytes(jpeg_bytes)
        cal = self.calibration.detect_bytes_preview(jpeg_bytes)
        return qa, cal

    def calibrated_path_for(self, person_id: str, spot_id: str, capture_id: str) -> Path:
        return (
            self.storage.derived_dir
            / person_id
            / spot_id
            / "calibrated"
            / f"{capture_id}.jpg"
        )

    def crop_path_for(self, person_id: str, spot_id: str, capture_id: str) -> Path:
        return (
            self.storage.derived_dir
            / person_id
            / spot_id
            / "crops"
            / f"{capture_id}.jpg"
        )

    def aligned_dir_for(
        self, person_id: str, spot_id: str, baseline_id: str, current_id: str
    ) -> Path:
        return (
            self.storage.derived_dir
            / person_id
            / spot_id
            / "aligned"
            / f"{baseline_id}_{current_id}"
        )

    def process_capture(
        self,
        person_id: str,
        spot_id: str,
        capture_id: str,
        raw_path: str,
        shot_type: str,
    ) -> CaptureCVOutput:
        abs_raw = self.storage.resolve_raw_path(raw_path)
        bgr = load_bgr_from_path(abs_raw)

        qa = self.quality.assess_bgr(bgr)
        metrics_payload: dict = {
            "qa": qa.model_dump(),
            "calibration": {
                "marker_detected": False,
                "marker_id": None,
                "px_per_mm": None,
                "homography_applied": False,
                "white_balance_applied": False,
            },
            "lesion": None,
        }
        px_per_mm: float | None = None

        if shot_type == "closeup":
            cal_out = self.calibrated_path_for(person_id, spot_id, capture_id)
            cal_detail = self.calibration.detect_and_normalize_bgr(bgr, output_path=cal_out)
            cal_res = cal_detail.result
            px_per_mm = cal_res.px_per_mm
            metrics_payload["calibration"] = {
                "marker_detected": cal_res.marker_detected,
                "marker_id": cal_res.marker_id,
                "px_per_mm": cal_res.px_per_mm,
                "homography_applied": cal_res.homography_applied,
                "white_balance_applied": cal_res.white_balance_applied,
            }

            work_bgr = cal_detail.calibrated_bgr if cal_detail.calibrated_bgr is not None else bgr
            crop_out = self.crop_path_for(person_id, spot_id, capture_id)
            lesion_detail = self.lesion.analyze_bgr(
                work_bgr,
                px_per_mm=px_per_mm,
                card_exclusion_bbox=cal_detail.card_exclusion_bbox,
                crop_output_path=crop_out,
            )
            metrics_payload["lesion"] = {
                **lesion_detail.metrics.model_dump(),
                "major_axis_px": lesion_detail.major_axis_px,
                "area_px": lesion_detail.area_px,
                "segmented": lesion_detail.segmented,
            }

        return CaptureCVOutput(
            quality_score=qa.quality_score,
            px_per_mm=px_per_mm,
            cv_metrics_json=metrics_payload,
        )

    def ensure_aligned_pair(
        self,
        person_id: str,
        spot_id: str,
        baseline_id: str,
        baseline_raw_path: str,
        current_id: str,
        current_raw_path: str,
        force_rebuild: bool = False,
    ) -> AlignedPair:
        out_dir = self.aligned_dir_for(person_id, spot_id, baseline_id, current_id)
        t0_path = out_dir / "t0.jpg"
        t1_path = out_dir / "t1.jpg"
        meta_path = out_dir / "meta.txt"

        if not force_rebuild and t0_path.is_file() and t1_path.is_file() and meta_path.is_file():
            raw_meta = meta_path.read_text(encoding="utf-8").strip().split("|")
            method = raw_meta[0] if raw_meta else "opencv_ecc_euclidean"
            score = float(raw_meta[1]) if len(raw_meta) > 1 and raw_meta[1] != "None" else None
            return AlignedPair(
                baseline_crop_path=t0_path,
                current_crop_path=t1_path,
                alignment_method=method,
                alignment_score=score,
            )

        # Prefer calibrated derived images if present; fall back to immutable raw/
        cal_t0 = self.calibrated_path_for(person_id, spot_id, baseline_id)
        cal_t1 = self.calibrated_path_for(person_id, spot_id, current_id)
        src_t0 = cal_t0 if cal_t0.is_file() else self.storage.resolve_raw_path(baseline_raw_path)
        src_t1 = cal_t1 if cal_t1.is_file() else self.storage.resolve_raw_path(current_raw_path)

        pair = self.aligner.align(src_t0, src_t1, out_dir)
        meta_path.write_text(f"{pair.alignment_method}|{pair.alignment_score}", encoding="utf-8")
        return pair

    def ensure_aligned_vlm_crops(
        self,
        person_id: str,
        spot_id: str,
        baseline_id: str,
        baseline_raw_path: str,
        current_id: str,
        current_raw_path: str,
        force_rebuild: bool = False,
    ) -> tuple[AlignedPair, Path, Path]:
        """Return ECC-aligned pair plus identical-coordinate tight lesion crops for VLM egress."""
        pair = self.ensure_aligned_pair(
            person_id=person_id,
            spot_id=spot_id,
            baseline_id=baseline_id,
            baseline_raw_path=baseline_raw_path,
            current_id=current_id,
            current_raw_path=current_raw_path,
            force_rebuild=force_rebuild,
        )
        out_dir = self.aligned_dir_for(person_id, spot_id, baseline_id, current_id)
        t0_crop_path = out_dir / "t0_crop.jpg"
        t1_crop_path = out_dir / "t1_crop.jpg"
        if not force_rebuild and t0_crop_path.is_file() and t1_crop_path.is_file():
            return pair, t0_crop_path, t1_crop_path

        bgr_t0 = load_bgr_from_path(pair.baseline_crop_path)
        bgr_t1 = load_bgr_from_path(pair.current_crop_path)
        h, w = bgr_t0.shape[:2]

        # Exclude any visible calibration card before locating the shared lesion ROI
        cal_t0 = self.calibration.detect_and_normalize_bgr(bgr_t0, output_path=None)
        card_bbox = cal_t0.card_exclusion_bbox

        les_t0 = self.lesion.analyze_bgr(bgr_t0, card_exclusion_bbox=card_bbox)
        les_t1 = self.lesion.analyze_bgr(bgr_t1, card_exclusion_bbox=card_bbox)

        bboxes = [b for b in (les_t0.lesion_bbox, les_t1.lesion_bbox) if b is not None]
        if bboxes:
            ux0 = min(b[0] for b in bboxes)
            uy0 = min(b[1] for b in bboxes)
            ux1 = max(b[2] for b in bboxes)
            uy1 = max(b[3] for b in bboxes)
            side = max(96, int(round(max(ux1 - ux0, uy1 - uy0) * 2.2)))
            side = min(side, min(w, h))
            cx = (ux0 + ux1) // 2
            cy = (uy0 + uy1) // 2
            x0 = max(0, cx - side // 2)
            y0 = max(0, cy - side // 2)
            x1 = min(w, x0 + side)
            y1 = min(h, y0 + side)
            x0 = max(0, x1 - side)
            y0 = max(0, y1 - side)
        else:
            side = max(64, int(round(min(h, w) * 0.6)))
            y0 = max(0, (h - side) // 2)
            x0 = max(0, (w - side) // 2)
            y1 = min(h, y0 + side)
            x1 = min(w, x0 + side)

        save_bgr_jpeg_atomic(bgr_t0[y0:y1, x0:x1], t0_crop_path, quality=92)
        save_bgr_jpeg_atomic(bgr_t1[y0:y1, x0:x1], t1_crop_path, quality=92)
        return pair, t0_crop_path, t1_crop_path
