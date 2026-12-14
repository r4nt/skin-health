export type BodySide = "front" | "back" | "left" | "right";
export type SpotStatus = "active" | "monitoring" | "resolved" | "excised" | "archived";
export type ShotType = "overview" | "closeup";

export interface HealthStatus {
  status: "ok";
  storage_writable: boolean;
  cf_access_enabled: boolean;
  vlm_configured: boolean;
  vlm_model_id: string;
}

export interface Person {
  id: string;
  display_name: string;
  birth_year: number | null;
  skin_type_fitz: number | null;
  created_at: string;
}

export interface Spot {
  id: string;
  person_id: string;
  label: string;
  body_side: BodySide;
  map_x: number;
  map_y: number;
  status: SpotStatus;
  derm_notes: string | null;
  created_at: string;
  capture_count: number;
  last_captured_at: string | null;
}

export interface QualityGateResult {
  passed: boolean;
  quality_score: number;
  blur_variance: number;
  glare_ratio: number;
  issues: string[];
}

export interface QualityCheckResponse {
  qa: QualityGateResult;
  marker_detected: boolean;
  marker_id: number | null;
  px_per_mm: number | null;
}

export interface CaptureCalibrationMetrics {
  marker_detected: boolean;
  marker_id: number | null;
  px_per_mm: number | null;
  homography_applied: boolean;
  white_balance_applied: boolean;
}

export interface CaptureLesionMetrics {
  major_axis_mm: number | null;
  area_mm2: number | null;
  border_compactness: number | null;
  asymmetry_index: number | null;
  cielab_delta_e: number | null;
  major_axis_px?: number | null;
  area_px?: number | null;
  segmented?: boolean;
}

export interface CaptureCVMetrics {
  qa?: QualityGateResult;
  calibration?: CaptureCalibrationMetrics;
  lesion?: CaptureLesionMetrics | null;
}

export interface Capture {
  id: string;
  spot_id: string;
  captured_at: string;
  shot_type: ShotType;
  raw_path: string;
  sha256: string;
  px_per_mm: number | null;
  quality_score: number | null;
  cv_metrics_json: CaptureCVMetrics | null;
  user_notes: string | null;
  is_archived: boolean;
  raw_url: string;
  thumb_url: string;
  calibrated_url: string | null;
  crop_url: string | null;
}

export interface AlignedPair {
  spot_id: string;
  baseline_capture_id: string;
  current_capture_id: string;
  alignment_method: string;
  alignment_score: number | null;
  baseline_aligned_url: string;
  current_aligned_url: string;
}

export type ReviewPriority = "retake_photo" | "no_visible_change" | "flag_for_dermatologist";

export interface VLMAnalysisResult {
  capture_qa: {
    comparable: boolean;
    confounders: string[];
    retake_reason: string | null;
  };
  grounded_deltas: {
    diameter_change_mm: number | null;
    area_change_pct: number | null;
    embedding_drift_score: number | null;
    visual_confirmation_of_cv_metrics: string;
  };
  abcde_diff: {
    asymmetry_changed: boolean;
    border_changed: boolean;
    color_changed: boolean;
    diameter_changed: boolean;
    surface_evolution: string[];
    evidence_notes: string;
  };
  review_priority: ReviewPriority;
  doctor_handoff_summary: string;
}

export interface AnalysisRun {
  id: string;
  spot_id: string;
  baseline_capture_id: string;
  current_capture_id: string;
  model_id: string;
  prompt_version: string;
  tool_inputs_json: Record<string, unknown>;
  result_json: VLMAnalysisResult;
  created_at: string;
}

export interface SpotEmbeddingDrift {
  spot_id: string;
  baseline_capture_id: string;
  current_capture_id: string;
  embedding_model_id: string;
  embedding_drift_score: number;
  ugly_duckling_zscore: number | null;
  peer_spots_compared: number;
}

export interface TreatmentItem {
  name: string;
  dosage?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
  outcome?: string | null;
  notes?: string | null;
}

export interface EpisodePhoto {
  photo_id: string;
  raw_path: string;
  sha256: string;
  captured_at: string;
  caption: string | null;
  raw_url: string;
  thumb_url: string;
}

export interface Episode {
  id: string;
  person_id: string;
  started_at: string;
  resolved_at: string | null;
  body_region: string;
  symptoms: string;
  suspected_triggers: string | null;
  treatments_json: TreatmentItem[];
  photo_paths: EpisodePhoto[];
}

export interface DueReminder {
  spot_id: string;
  person_id: string;
  person_name: string;
  spot_label: string;
  body_side: BodySide;
  status: SpotStatus;
  last_captured_at: string | null;
  due_at: string;
  days_overdue: number;
  never_captured: boolean;
}
