import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { EpisodeLogger } from "./EpisodeLogger";

describe("EpisodeLogger", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("logs a rash episode with treatment outcome and links to clinician PDF export", async () => {
    vi.spyOn(api, "listEpisodes").mockResolvedValue([]);
    const createSpy = vi.spyOn(api, "createEpisode").mockResolvedValue({
      id: "ep-1",
      person_id: "p1",
      started_at: "2026-05-10T00:00:00Z",
      resolved_at: null,
      body_region: "Inner elbows",
      symptoms: "Red itchy patches",
      suspected_triggers: "New soap",
      treatments_json: [
        { name: "Hydrocortisone 1%", dosage: "2x/day", outcome: "Calmed itch in 24h" },
      ],
      photo_paths: [],
    });

    render(<EpisodeLogger personId="p1" personName="Alex" />);

    fireEvent.change(screen.getByPlaceholderText(/Inner elbows/i), {
      target: { value: "Inner elbows" },
    });
    fireEvent.change(screen.getByPlaceholderText(/New soap/i), {
      target: { value: "New soap" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Raised red itchy patches/i), {
      target: { value: "Red itchy patches" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Hydrocortisone/i), {
      target: { value: "Hydrocortisone 1%" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Frequency/i), {
      target: { value: "2x/day" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Outcome/i), {
      target: { value: "Calmed itch in 24h" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Log Episode" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1));

    expect(await screen.findByText("Inner elbows")).toBeInTheDocument();
    expect(screen.getByText(/Calmed itch in 24h/i)).toBeInTheDocument();
    const pdfLink = screen.getByRole("link", { name: "PDF Export" });
    expect(pdfLink).toHaveAttribute("href", "/api/v1/episodes/ep-1/export.pdf");
  });
});
