import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { CameraCapture } from "./CameraCapture";

describe("CameraCapture", () => {
  const stopTrack = vi.fn();

  beforeEach(() => {
    stopTrack.mockReset();
    URL.createObjectURL = vi.fn().mockReturnValue("blob:mock-preview");
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows HTTPS privacy warning and renders zero file inputs when getUserMedia is unavailable", async () => {
    Object.defineProperty(navigator, "mediaDevices", {
      value: undefined,
      configurable: true,
    });

    const { container } = render(
      <CameraCapture
        title="Close-up Capture"
        onUpload={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(container.querySelector('input[type="file"]')).toBeNull();
    expect(
      await screen.findByText(/requires a secure HTTPS context/i),
    ).toBeInTheDocument();
  });

  it("supports onion-skin overlay, synchronous QA retake gate, and direct in-memory upload", async () => {
    const fakeTrack = {
      stop: stopTrack,
      getSettings: () => ({ width: 1280, height: 960 }),
      getCapabilities: () => ({ zoom: { min: 1, max: 4, step: 0.5 }, torch: true, focusMode: ["continuous"] }),
      applyConstraints: vi.fn().mockResolvedValue(undefined),
    };
    const fakeStream = {
      getTracks: () => [fakeTrack],
      getVideoTracks: () => [fakeTrack],
    } as unknown as MediaStream;

    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: vi.fn().mockResolvedValue(fakeStream),
      },
      configurable: true,
    });

    vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
    Object.defineProperty(HTMLVideoElement.prototype, "videoWidth", {
      value: 640,
      configurable: true,
    });
    Object.defineProperty(HTMLVideoElement.prototype, "videoHeight", {
      value: 480,
      configurable: true,
    });

    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(),
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => {
      cb(new Blob(["fake-jpeg"], { type: "image/jpeg" }));
    });

    const qaSpy = vi.spyOn(api, "qualityCheck").mockResolvedValue({
      qa: {
        passed: false,
        quality_score: 0.28,
        blur_variance: 18.2,
        glare_ratio: 0.01,
        issues: ["Image appears blurry; hold steady."],
      },
      marker_detected: true,
      marker_id: 0,
      px_per_mm: 10.2,
    });

    const onUpload = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    const { container } = render(
      <CameraCapture
        title="Close-up Capture"
        showCloseupReticle
        overlayOptions={[
          { id: "c1", label: "Latest", url: "/api/v1/captures/c1/image?variant=raw" },
        ]}
        onUpload={onUpload}
        onClose={onClose}
      />,
    );

    // Privacy invariant: strictly zero file inputs
    expect(container.querySelector('input[type="file"]')).toBeNull();

    // Wait for camera ready + onion-skin default 30% opacity
    const shutter = await screen.findByRole("button", { name: "Capture Frame" });
    await waitFor(() => expect(shutter).not.toBeDisabled());
    const onionImg = screen.getByAltText(/onion-skin guide/i);
    expect(onionImg).toHaveStyle({ opacity: "0.3" });

    // Capture frame -> triggers synchronous OpenCV QA gate
    fireEvent.click(shutter);
    await waitFor(() => expect(qaSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Retake Recommended/i)).toBeInTheDocument();
    expect(screen.getByText(/ArUco #0/i)).toBeInTheDocument();
    expect(stopTrack).toHaveBeenCalled();

    // User can override with "Save Anyway"
    fireEvent.click(screen.getByRole("button", { name: "Save Anyway" }));
    await waitFor(() => expect(onUpload).toHaveBeenCalledTimes(1));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
