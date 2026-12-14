import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Spot } from "../api/types";
import { BodyMap } from "./BodyMap";

const SAMPLE_SPOT: Spot = {
  id: "spot-1",
  person_id: "person-1",
  label: "Left shoulder mole",
  body_side: "front",
  map_x: 0.35,
  map_y: 0.25,
  status: "active",
  derm_notes: null,
  created_at: "2026-01-01T00:00:00Z",
  capture_count: 1,
  last_captured_at: "2026-01-01T00:00:00Z",
};

describe("BodyMap", () => {
  it("switches body sides and emits normalized (x, y) coordinates on click", () => {
    const onChangeSide = vi.fn();
    const onSelectSpot = vi.fn();
    const onPlacePin = vi.fn();

    render(
      <BodyMap
        side="front"
        spots={[SAMPLE_SPOT]}
        selectedSpotId={null}
        dueSpotIds={new Set(["spot-1"])}
        pendingPin={null}
        onChangeSide={onChangeSide}
        onSelectSpot={onSelectSpot}
        onPlacePin={onPlacePin}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Back" }));
    expect(onChangeSide).toHaveBeenCalledWith("back");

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

    fireEvent.click(svg, { clientX: 100, clientY: 100 });
    expect(onPlacePin).toHaveBeenCalledWith({ x: 0.5, y: 0.25 });
  });

  it("selects an existing pin without placing a new pin", () => {
    const onSelectSpot = vi.fn();
    const onPlacePin = vi.fn();

    const { container } = render(
      <BodyMap
        side="front"
        spots={[SAMPLE_SPOT]}
        selectedSpotId={null}
        dueSpotIds={new Set()}
        pendingPin={null}
        onChangeSide={vi.fn()}
        onSelectSpot={onSelectSpot}
        onPlacePin={onPlacePin}
      />,
    );

    const pinGroup = container.querySelector(".spot-pin");
    expect(pinGroup).not.toBeNull();
    fireEvent.click(pinGroup!);
    expect(onSelectSpot).toHaveBeenCalledWith("spot-1");
    expect(onPlacePin).not.toHaveBeenCalled();
  });
});
