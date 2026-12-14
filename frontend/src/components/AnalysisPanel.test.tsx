import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Capture } from "../api/types";
import { AnalysisPanel } from "./AnalysisPanel";

const CLOSEUPS: Capture[] = [
  {
    id: "c0",
    spot_id: "s1",
    captured_at: "2026-01-01T00:00:00Z",
    shot_type: "closeup",
    raw_path: "raw/p1/s1/c0.jpg",
    sha256: "a".repeat(64),
    px_per_mm: 10,
    quality_score: 0.9,
    cv_metrics_json: null,
    user_notes: null,
    is_archived: false,
    raw_url: "/api/v1/captures/c0/image?variant=raw",
    thumb_url: "/api/v1/captures/c0/image?variant=thumb",
    calibrated_url: null,
    crop_url: "/api/v1/captures/c0/image?variant=crop",
  },
  {
    id: "c1",
    spot_id: "s1",
    captured_at: "2026-06-01T00:00:00Z",
    shot_type: "closeup",
    raw_path: "raw/p1/s1/c1.jpg",
    sha256: "b".repeat(64),
    px_per_mm: 10,
    quality_score: 0.91,
    cv_metrics_json: null,
    user_notes: null,
    is_archived: false,
    raw_url: "/api/v1/captures/c1/image?variant=raw",
    thumb_url: "/api/v1/captures/c1/image?variant=thumb",
    calibrated_url: null,
    crop_url: "/api/v1/captures/c1/image?variant=crop",
  },
];

describe("AnalysisPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays embedding drift + ugly-duckling score and runs opt-in comparative diff", async () => {
    vi.spyOn(api, "listAnalysisRuns").mockResolvedValue([]);
    vi.spyOn(api, "getEmbeddingDrift").mockResolvedValue({
      spot_id: "s1",
      baseline_capture_id: "c0",
      current_capture_id: "c1",
      embedding_model_id: "local-lab-texture-v1",
      embedding_drift_score: 0.182,
      ugly_duckling_zscore: 1.45,
      peer_spots_compared: 3,
    });
    const runSpy = vi.spyOn(api, "runAnalysis").mockResolvedValue({
      id: "run-1",
      spot_id: "s1",
      baseline_capture_id: "c0",
      current_capture_id: "c1",
      model_id: "gemini-2.5-pro",
      prompt_version: "v1.0-non-diagnostic-diff",
      tool_inputs_json: {},
      result_json: {
        capture_qa: { comparable: true, confounders: [], retake_reason: null },
        grounded_deltas: {
          diameter_change_mm: 0.5,
          area_change_pct: 12.4,
          embedding_drift_score: 0.182,
          visual_confirmation_of_cv_metrics: "Aligned with slight border expansion.",
        },
        abcde_diff: {
          asymmetry_changed: false,
          border_changed: true,
          color_changed: false,
          diameter_changed: true,
          surface_evolution: [],
          evidence_notes: "Slight superior border irregularity.",
        },
        review_priority: "flag_for_dermatologist",
        doctor_handoff_summary:
          "Subtle border change with +0.5 mm measured increase. Recommend in-person dermatology review.",
      },
      created_at: "2026-06-02T00:00:00Z",
    });

    render(<AnalysisPanel spotId="s1" captures={CLOSEUPS} />);

    expect(await screen.findByText(/0\.182/)).toBeInTheDocument();
    expect(screen.getByText(/1\.45 \(3 peer spots\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run Longitudinal Change Check/i }));
    await waitFor(() => expect(runSpy).toHaveBeenCalledWith("s1", "c0", "c1"));

    expect(await screen.findByText("Flag for Dermatologist")).toBeInTheDocument();
    expect(screen.getByText(/Recommend in-person dermatology review/i)).toBeInTheDocument();
    expect(screen.getByText("Border Δ")).toBeInTheDocument();
  });
});
