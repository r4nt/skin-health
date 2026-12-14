import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api/client";
import type { Spot } from "./api/types";
import { App } from "./App";

const SPOTS: Spot[] = [
  {
    id: "s1",
    person_id: "p1",
    label: "Left shoulder mole",
    body_side: "front",
    map_x: 0.35,
    map_y: 0.25,
    status: "active",
    derm_notes: "Baseline noted",
    created_at: "2026-01-01T00:00:00Z",
    capture_count: 1,
    last_captured_at: "2026-01-01T00:00:00Z",
  },
  {
    id: "s2",
    person_id: "p1",
    label: "Back freckle",
    body_side: "back",
    map_x: 0.5,
    map_y: 0.35,
    status: "monitoring",
    derm_notes: null,
    created_at: "2026-01-02T00:00:00Z",
    capture_count: 0,
    last_captured_at: null,
  },
];

describe("App", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders due reminders, Annual Visit PDF link, spot search/filter, Move Pin, and Calibration Card", async () => {
    vi.spyOn(api, "getHealth").mockResolvedValue({
      status: "ok",
      storage_writable: true,
      cf_access_enabled: true,
      vlm_configured: true,
      vlm_model_id: "gemini-2.5-pro",
    });
    vi.spyOn(api, "listPeople").mockResolvedValue([
      {
        id: "p1",
        display_name: "Alex Demo",
        birth_year: 1988,
        skin_type_fitz: 3,
        created_at: "2026-01-01T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "listDueReminders").mockResolvedValue([
      {
        spot_id: "s1",
        person_id: "p1",
        person_name: "Alex Demo",
        spot_label: "Left shoulder mole",
        body_side: "front",
        status: "active",
        last_captured_at: null,
        due_at: "2026-01-01T00:00:00Z",
        days_overdue: 12,
        never_captured: true,
      },
    ]);
    vi.spyOn(api, "listSpots").mockResolvedValue(SPOTS);
    vi.spyOn(api, "listCaptures").mockResolvedValue([]);
    vi.spyOn(api, "listAnalysisRuns").mockResolvedValue([]);
    const updateSpotSpy = vi.spyOn(api, "updateSpot").mockResolvedValue({
      ...SPOTS[0],
      map_x: 0.5,
      map_y: 0.5,
    });

    render(<App />);

    expect(await screen.findByText(/1 spot due for check-in/i)).toBeInTheDocument();
    expect(screen.getByText(/VLM: gemini-2\.5-pro · CF Access/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Annual Visit PDF" })).toHaveAttribute(
      "href",
      "/api/v1/people/p1/export.pdf",
    );
    expect(screen.getByRole("link", { name: "Export .ics" })).toHaveAttribute(
      "href",
      "/api/v1/reminders/due.ics?days=180",
    );
    expect(screen.getByText(/Non-diagnostic notice:/i)).toBeInTheDocument();

    // Filter spots by search query (wait for listSpots effect to resolve)
    const searchInput = await screen.findByLabelText("Search spots");
    fireEvent.change(searchInput, { target: { value: "Back" } });
    expect(screen.getByText(/Tracked Spots \(1 \/ 2\)/)).toBeInTheDocument();
    fireEvent.change(searchInput, { target: { value: "" } });

    // Move Pin mode updates spot coordinates when body map is clicked
    fireEvent.click(screen.getByRole("button", { name: "Move Pin" }));
    expect(screen.getByText(/Tap the new location on any side/i)).toBeInTheDocument();
    const svg = screen.getByRole("img", { name: /front body diagram/i });
    vi.spyOn(svg, "getBoundingClientRect").mockReturnValue({
      left: 0,
      top: 0,
      width: 200,
      height: 400,
      right: 200,
      bottom: 400,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    fireEvent.click(svg, { clientX: 100, clientY: 200 });
    await waitFor(() =>
      expect(updateSpotSpy).toHaveBeenCalledWith("s1", {
        body_side: "front",
        map_x: 0.5,
        map_y: 0.5,
      }),
    );

    // Switch to Calibration Card tab
    fireEvent.click(screen.getByRole("button", { name: "Calibration Card" }));
    expect(await screen.findByText(/Printable 10×10 mm Calibration Card/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open True-Scale SVG" })).toHaveAttribute(
      "href",
      "/api/v1/calibration-card.svg",
    );
  });
});
