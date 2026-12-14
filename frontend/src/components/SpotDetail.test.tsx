import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Capture, Spot } from "../api/types";
import { SpotDetail } from "./SpotDetail";

const SPOT: Spot = {
  id: "s1",
  person_id: "p1",
  label: "Right forearm mole",
  body_side: "front",
  map_x: 0.25,
  map_y: 0.45,
  status: "active",
  derm_notes: "Baseline checked.",
  created_at: "2026-01-01T00:00:00Z",
  capture_count: 1,
  last_captured_at: "2026-02-01T00:00:00Z",
};

const CAPTURE: Capture = {
  id: "c1",
  spot_id: "s1",
  captured_at: "2026-02-01T00:00:00Z",
  shot_type: "closeup",
  raw_path: "raw/p1/s1/c1.jpg",
  sha256: "c".repeat(64),
  px_per_mm: 10.5,
  quality_score: 0.88,
  cv_metrics_json: {
    lesion: {
      major_axis_mm: 5.1,
      area_mm2: 19.4,
      border_compactness: 0.84,
      asymmetry_index: 0.11,
      cielab_delta_e: 24.5,
    },
  },
  user_notes: "Indirect window light",
  is_archived: false,
  raw_url: "/api/v1/captures/c1/image?variant=raw",
  thumb_url: "/api/v1/captures/c1/image?variant=thumb",
  calibrated_url: "/api/v1/captures/c1/image?variant=calibrated",
  crop_url: "/api/v1/captures/c1/image?variant=crop",
};

describe("SpotDetail", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders CV metrics, Clinician PDF link, and updates spot notes", async () => {
    vi.spyOn(api, "listCaptures").mockResolvedValue([CAPTURE]);
    vi.spyOn(api, "listAnalysisRuns").mockResolvedValue([]);
    const updateSpy = vi.spyOn(api, "updateSpot").mockResolvedValue({
      ...SPOT,
      status: "monitoring",
      derm_notes: "Follow up in 3 months.",
    });
    const onSpotUpdated = vi.fn();

    render(<SpotDetail spot={SPOT} onSpotUpdated={onSpotUpdated} />);

    expect(await screen.findByText(/10\.5 px\/mm/i)).toBeInTheDocument();
    expect(screen.getByText(/5\.1 mm/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Clinician PDF" })).toHaveAttribute(
      "href",
      "/api/v1/spots/s1/export.pdf",
    );

    fireEvent.change(screen.getByDisplayValue("active"), {
      target: { value: "monitoring" },
    });
    fireEvent.change(screen.getByDisplayValue("Baseline checked."), {
      target: { value: "Follow up in 3 months." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Update Spot" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
    expect(onSpotUpdated).toHaveBeenCalledTimes(1);
  });
});
