import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { QualityCheckResponse } from "../api/types";

export interface OnionSkinOption {
  id: string;
  label: string;
  url: string;
}

interface RangeCapability {
  min: number;
  max: number;
  step?: number;
}

interface ExtendedCapabilities extends MediaTrackCapabilities {
  zoom?: RangeCapability;
  torch?: boolean;
  focusMode?: string[];
  focusDistance?: RangeCapability;
}

interface CameraCaptureProps {
  title: string;
  subtitle?: string;
  showCloseupReticle?: boolean;
  runQualityGate?: boolean;
  notesLabel?: string;
  notesPlaceholder?: string;
  overlayOptions?: OnionSkinOption[];
  onUpload: (blob: Blob, notes: string) => Promise<void>;
  onClose: () => void;
}

export function CameraCapture({
  title,
  subtitle,
  showCloseupReticle = false,
  runQualityGate = true,
  notesLabel = "Capture notes (optional)",
  notesPlaceholder = "Lighting, angle, or observations...",
  overlayOptions = [],
  onUpload,
  onClose,
}: CameraCaptureProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [facingMode, setFacingMode] = useState<"environment" | "user">("environment");
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [cameraReady, setCameraReady] = useState(false);

  // Mobile macro / browser camera capability state (for M2 field evaluation)
  const [zoomRange, setZoomRange] = useState<RangeCapability | null>(null);
  const [zoomValue, setZoomValue] = useState<number>(1);
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);
  const [focusDistanceRange, setFocusDistanceRange] = useState<RangeCapability | null>(null);
  const [focusDistance, setFocusDistance] = useState<number | null>(null);
  const [cameraInfo, setCameraInfo] = useState<string>("");

  // Live onion-skin overlay state (defaults to 30% opacity when a prior capture exists)
  const [overlayEnabled, setOverlayEnabled] = useState(overlayOptions.length > 0);
  const [selectedOverlayId, setSelectedOverlayId] = useState<string>(
    overlayOptions[0]?.id ?? "",
  );
  const [overlayOpacity, setOverlayOpacity] = useState(0.3);

  // In-memory captured frame + synchronous OpenCV QA gate state
  const [capturedBlob, setCapturedBlob] = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [qaChecking, setQaChecking] = useState(false);
  const [qaResult, setQaResult] = useState<QualityCheckResponse | null>(null);
  const [notes, setNotes] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const stopCamera = useCallback(() => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraReady(false);
    setTorchOn(false);
  }, []);

  const clearPreview = useCallback(() => {
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
    setCapturedBlob(null);
    setQaResult(null);
    setQaChecking(false);
  }, []);

  const applyAdvancedConstraint = useCallback(async (constraint: Record<string, unknown>) => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track) return;
    try {
      await track.applyConstraints({
        advanced: [constraint],
      } as unknown as MediaTrackConstraints);
    } catch {
      // Some mobile browsers report capabilities they ignore under specific modes
    }
  }, []);

  const startCamera = useCallback(
    async (mode: "environment" | "user") => {
      stopCamera();
      setCameraError(null);
      setZoomRange(null);
      setTorchSupported(false);
      setFocusDistanceRange(null);
      setFocusDistance(null);
      setCameraInfo("");

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraError(
          "In-app camera requires a secure HTTPS context (such as your Cloudflare Tunnel URL or localhost). System camera/file pickers are intentionally disabled to prevent photo-cloud syncing.",
        );
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            facingMode: { ideal: mode },
            width: { ideal: 1920 },
            height: { ideal: 1440 },
          },
        });
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
        }

        const track = stream.getVideoTracks()[0];
        if (track) {
          const settings = track.getSettings();
          const caps = (
            typeof track.getCapabilities === "function" ? track.getCapabilities() : {}
          ) as ExtendedCapabilities;

          const badges: string[] = [];
          if (settings.width && settings.height) {
            badges.push(`${settings.width}×${settings.height}`);
          }
          if (caps.zoom && caps.zoom.max > caps.zoom.min) {
            setZoomRange(caps.zoom);
            setZoomValue(caps.zoom.min);
            badges.push(`zoom ${caps.zoom.min.toFixed(1)}–${caps.zoom.max.toFixed(1)}×`);
          }
          if (caps.torch) {
            setTorchSupported(true);
            badges.push("torch");
          }
          if (caps.focusMode?.length) {
            badges.push(`focus: ${caps.focusMode.join("/")}`);
            if (caps.focusMode.includes("continuous")) {
              void applyAdvancedConstraint({ focusMode: "continuous" });
            }
          }
          if (
            caps.focusDistance &&
            caps.focusMode?.includes("manual") &&
            caps.focusDistance.max > caps.focusDistance.min
          ) {
            setFocusDistanceRange(caps.focusDistance);
          }
          setCameraInfo(badges.join(" · "));
        }

        setCameraReady(true);
      } catch (err) {
        setCameraError(
          err instanceof Error
            ? `Camera unavailable: ${err.message}`
            : "Could not access device camera.",
        );
      }
    },
    [stopCamera, applyAdvancedConstraint],
  );

  useEffect(() => {
    if (!capturedBlob) {
      void startCamera(facingMode);
    }
    return () => {
      stopCamera();
    };
  }, [facingMode, capturedBlob, startCamera, stopCamera]);

  useEffect(() => {
    return () => {
      clearPreview();
      stopCamera();
    };
  }, [clearPreview, stopCamera]);

  function handleSnap() {
    const video = videoRef.current;
    if (!video || !video.videoWidth || !video.videoHeight) return;

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setCameraError("Failed to encode frame in memory.");
          return;
        }
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        stopCamera();
        const objectUrl = URL.createObjectURL(blob);
        setPreviewUrl((prev) => {
          if (prev) URL.revokeObjectURL(prev);
          return objectUrl;
        });
        setCapturedBlob(blob);

        if (runQualityGate) {
          setQaChecking(true);
          setQaResult(null);
          void api
            .qualityCheck(blob)
            .then((res) => setQaResult(res))
            .catch(() => {
              // QA preview failure shouldn't block saving
            })
            .finally(() => setQaChecking(false));
        }
      },
      "image/jpeg",
      0.92,
    );
  }

  async function handleConfirmUpload() {
    if (!capturedBlob) return;
    setUploading(true);
    setUploadError(null);
    try {
      await onUpload(capturedBlob, notes);
      clearPreview();
      onClose();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  function handleRetake() {
    setUploadError(null);
    clearPreview();
  }

  const activeOverlay = overlayOptions.find((o) => o.id === selectedOverlayId) ?? overlayOptions[0];
  const qaFailed = qaResult !== null && !qaResult.qa.passed;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal-panel camera-modal">
        <div className="modal-header">
          <div>
            <h3>{title}</h3>
            {subtitle ? <p className="muted small">{subtitle}</p> : null}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              clearPreview();
              stopCamera();
              onClose();
            }}
          >
            Close
          </button>
        </div>

        <p className="privacy-banner">
          In-memory capture only — photos upload directly to your private server and never touch
          your phone gallery or cloud backup.
        </p>

        {!capturedBlob ? (
          <>
            <div className="viewfinder-wrap">
              <video ref={videoRef} playsInline muted autoPlay className="viewfinder-video" />
              {overlayEnabled && activeOverlay ? (
                <img
                  src={activeOverlay.url}
                  alt="Previous capture onion-skin guide"
                  className="onion-skin-img"
                  style={{ opacity: overlayOpacity }}
                />
              ) : null}
              {showCloseupReticle ? (
                <div className="reticle" aria-hidden="true">
                  <div className="reticle-box" />
                </div>
              ) : null}
              {cameraInfo ? <div className="camera-info-pill">{cameraInfo}</div> : null}
              {cameraError ? (
                <div className="viewfinder-error">
                  <p>{cameraError}</p>
                </div>
              ) : null}
            </div>

            {zoomRange || torchSupported || focusDistanceRange ? (
              <div className="onion-controls">
                {zoomRange ? (
                  <label className="slider-inline">
                    <span>Zoom {zoomValue.toFixed(1)}×</span>
                    <input
                      type="range"
                      min={zoomRange.min}
                      max={Math.min(zoomRange.max, 6)}
                      step={zoomRange.step || 0.1}
                      value={zoomValue}
                      onChange={(e) => {
                        const next = Number(e.target.value);
                        setZoomValue(next);
                        void applyAdvancedConstraint({ zoom: next });
                      }}
                    />
                  </label>
                ) : null}
                {focusDistanceRange ? (
                  <label className="slider-inline">
                    <span>
                      Focus {focusDistance !== null ? `${focusDistance.toFixed(2)}m` : "Auto"}
                    </span>
                    <input
                      type="range"
                      min={focusDistanceRange.min}
                      max={Math.min(focusDistanceRange.max, 1.0)}
                      step={focusDistanceRange.step || 0.02}
                      value={focusDistance ?? focusDistanceRange.min}
                      onChange={(e) => {
                        const next = Number(e.target.value);
                        setFocusDistance(next);
                        void applyAdvancedConstraint({
                          focusMode: "manual",
                          focusDistance: next,
                        });
                      }}
                    />
                  </label>
                ) : null}
                {torchSupported ? (
                  <button
                    type="button"
                    className={torchOn ? "btn btn-accent btn-sm" : "btn btn-secondary btn-sm"}
                    onClick={() => {
                      const next = !torchOn;
                      setTorchOn(next);
                      void applyAdvancedConstraint({ torch: next });
                    }}
                  >
                    {torchOn ? "Torch On" : "Torch Off"}
                  </button>
                ) : null}
              </div>
            ) : null}

            {overlayOptions.length > 0 ? (
              <div className="onion-controls">
                <label className="checkbox-inline">
                  <input
                    type="checkbox"
                    checked={overlayEnabled}
                    onChange={(e) => setOverlayEnabled(e.target.checked)}
                  />
                  <span>Onion-skin overlay</span>
                </label>
                {overlayOptions.length > 1 ? (
                  <select
                    aria-label="Overlay reference shot"
                    value={activeOverlay?.id ?? ""}
                    onChange={(e) => setSelectedOverlayId(e.target.value)}
                    disabled={!overlayEnabled}
                  >
                    {overlayOptions.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                ) : null}
                <label className="slider-inline">
                  <span>Opacity {Math.round(overlayOpacity * 100)}%</span>
                  <input
                    type="range"
                    min={0}
                    max={0.7}
                    step={0.05}
                    value={overlayOpacity}
                    disabled={!overlayEnabled}
                    onChange={(e) => setOverlayOpacity(Number(e.target.value))}
                  />
                </label>
              </div>
            ) : null}

            <div className="camera-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() =>
                  setFacingMode((m) => (m === "environment" ? "user" : "environment"))
                }
              >
                Flip Camera ({facingMode === "environment" ? "Rear" : "Front"})
              </button>
              <button
                type="button"
                className="btn btn-primary btn-shutter"
                disabled={!cameraReady}
                onClick={handleSnap}
              >
                Capture Frame
              </button>
            </div>
          </>
        ) : (
          <div className="review-stage">
            {previewUrl ? (
              <img src={previewUrl} alt="Captured preview" className="review-preview" />
            ) : null}

            {runQualityGate ? (
              <div
                className={
                  qaChecking
                    ? "qa-box qa-pending"
                    : qaFailed
                      ? "qa-box qa-warn"
                      : "qa-box qa-pass"
                }
              >
                {qaChecking ? (
                  <span>Running OpenCV blur, glare & calibration card check...</span>
                ) : qaResult ? (
                  <>
                    <div className="row-between">
                      <strong>
                        {qaResult.qa.passed
                          ? `Capture QA Passed (${Math.round(qaResult.qa.quality_score * 100)}%)`
                          : `Retake Recommended (${Math.round(qaResult.qa.quality_score * 100)}%)`}
                      </strong>
                      <span className="mono tiny">
                        sharpness {qaResult.qa.blur_variance.toFixed(0)} · glare{" "}
                        {(qaResult.qa.glare_ratio * 100).toFixed(1)}%
                      </span>
                    </div>
                    {qaResult.marker_detected && qaResult.px_per_mm ? (
                      <p className="small">
                        Calibration card detected (ArUco #{qaResult.marker_id} ·{" "}
                        <strong>{qaResult.px_per_mm.toFixed(1)} px/mm</strong>)
                      </p>
                    ) : showCloseupReticle ? (
                      <p className="muted tiny">
                        No 10×10 mm ArUco card detected in frame (optional, needed for mm scale &
                        white-balance normalization).
                      </p>
                    ) : null}
                    {qaResult.qa.issues.length > 0 ? (
                      <ul className="qa-issues">
                        {qaResult.qa.issues.map((issue, idx) => (
                          <li key={idx}>{issue}</li>
                        ))}
                      </ul>
                    ) : null}
                  </>
                ) : null}
              </div>
            ) : null}

            <label className="stacked-label">
              <span>{notesLabel}</span>
              <input
                type="text"
                placeholder={notesPlaceholder}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            {uploadError ? <p className="error-text">{uploadError}</p> : null}
            <div className="camera-actions">
              <button
                type="button"
                className={qaFailed ? "btn btn-primary" : "btn btn-secondary"}
                disabled={uploading}
                onClick={handleRetake}
              >
                Retake Photo
              </button>
              <button
                type="button"
                className={qaFailed ? "btn btn-secondary" : "btn btn-primary"}
                disabled={uploading || qaChecking}
                onClick={handleConfirmUpload}
              >
                {uploading
                  ? "Uploading & calibrating..."
                  : qaFailed
                    ? "Save Anyway"
                    : "Save to Private Archive"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
