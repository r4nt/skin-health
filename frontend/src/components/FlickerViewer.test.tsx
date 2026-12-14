import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Capture } from "../api/types";
import { FlickerViewer } from "./FlickerViewer";

const CAPTURES: Capture[] = [
  {
    id: "c0",
    spot_id: "s1",
    captured_at: "2026-01-01T00:00:00Z",
    shot_type: "closeup",
    raw_path: "raw/p1/s1/c0.jpg",
    sha256: "a".repeat(64),
    px_per_mm: 10.0,
    quality_score: 0.9,
    cv_metrics_json: {
      lesion: {
        major_axis_mm: 4.2,
        area_mm2: 14.0,
        border_compactness: 0.85,
        asymmetry_index: 0.12,
        cielab_delta_e: 22.0,
      },
    },
    user_notes: null,
    is_archived: false,
    raw_url: "/api/v1/captures/c0/image?variant=raw",
    thumb_url: "/api/v1/captures/c0/image?variant=thumb",
    calibrated_url: "/api/v1/captures/c0/image?variant=calibrated",
    crop_url: "/api/v1/captures/c0/image?variant=crop",
  },
  {
    id: "c1",
    spot_id: "s1",
    captured_at: "2026-04-01T00:00:00Z",
    shot_type: "closeup",
    raw_path: "raw/p1/s1/c1.jpg",
    sha256: "b".repeat(64),
    px_per_mm: 10.1,
    quality_score: 0.92,
    cv_metrics_json: {
      lesion: {
        major_axis_mm: 4.6,
        area_mm2: 16.5,
        border_compactness: 0.82,
        asymmetry_index: 0.14,
        cielab_delta_e: 23.1,
      },
    },
    user_notes: null,
    is_archived: false,
    raw_url: "/api/v1/captures/c1/image?variant=raw",
    thumb_url: "/api/v1/captures/c1/image?variant=thumb",
    calibrated_url: "/api/v1/captures/c1/image?variant=calibrated",
    crop_url: "/api/v1/captures/c1/image?variant=crop",
  },
];

describe("FlickerViewer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads ECC aligned T0/T1 pair, shows measured deltas, and flips between A and B", async () => {
    vi.spyOn(api, "alignCaptures").mockResolvedValue({
      spot_id: "s1",
      baseline_capture_id: "c0",
      current_capture_id: "c1",
      alignment_method: "opencv_ecc_euclidean",
      alignment_score: 0.94,
      baseline_aligned_url: "/api/v1/spots/s1/aligned/c0/c1/t0",
      current_aligned_url: "/api/v1/spots/s1/aligned/c0/c1/t1",
    });

    render(<FlickerViewer spotId="s1" captures={CAPTURES} />);

    expect(await screen.findByText(/opencv_ecc_euclidean · cc 0\.94/i)).toBeInTheDocument();
    expect(screen.getByText(/4\.20 → 4\.60 mm/i)).toBeInTheDocument();
    expect(screen.getByText(/90d apart/i)).toBeInTheDocument();

    const flipBtn = screen.getByRole("button", { name: /Flip A ↔ B/i });
    fireEvent.click(flipBtn);
    await waitFor(() => {
      expect(screen.getByText(/^B ·/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText(/Blend slider/i));
    expect(screen.getByText(/Blend 50% B/i)).toBeInTheDocument();
  });
});
