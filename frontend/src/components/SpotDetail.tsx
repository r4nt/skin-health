import { FormEvent, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Capture, ShotType, Spot, SpotStatus } from "../api/types";
import { AnalysisPanel } from "./AnalysisPanel";
import { CameraCapture, type OnionSkinOption } from "./CameraCapture";
import { FlickerViewer } from "./FlickerViewer";

interface SpotDetailProps {
  spot: Spot;
  repositioning?: boolean;
  onToggleReposition?: () => void;
  onSpotUpdated: (updated: Spot) => void;
}

const STATUSES: SpotStatus[] = ["active", "monitoring", "resolved", "excised", "archived"];

export function SpotDetail({
  spot,
  repositioning = false,
  onToggleReposition,
  onSpotUpdated,
}: SpotDetailProps) {
  const [captures, setCaptures] = useState<Capture[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [label, setLabel] = useState(spot.label);
  const [status, setStatus] = useState<SpotStatus>(spot.status);
  const [dermNotes, setDermNotes] = useState(spot.derm_notes ?? "");
  const [savingMeta, setSavingMeta] = useState(false);

  const [showArchived, setShowArchived] = useState(false);
  const [activeShotModal, setActiveShotModal] = useState<ShotType | null>(null);
  const [lightboxCapture, setLightboxCapture] = useState<Capture | null>(null);
  const [lightboxVariant, setLightboxVariant] = useState<"raw" | "calibrated" | "crop">("raw");
  const [lightboxNotes, setLightboxNotes] = useState("");
  const [savingCapture, setSavingCapture] = useState(false);
  const [reprocessingId, setReprocessingId] = useState<string | null>(null);

  useEffect(() => {
    setLabel(spot.label);
    setStatus(spot.status);
    setDermNotes(spot.derm_notes ?? "");
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .listCaptures(spot.id, showArchived)
      .then((list) => {
        if (!cancelled) setCaptures(list);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load captures");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [spot.id, spot.label, spot.status, spot.derm_notes, showArchived]);

  const overlayOptions: OnionSkinOption[] = useMemo(() => {
    if (!activeShotModal) return [];
    const sameType = captures.filter((c) => c.shot_type === activeShotModal);
    if (sameType.length === 0) return [];
    const latest = sameType[0];
    const baseline = sameType[sameType.length - 1];
    const opts: OnionSkinOption[] = [
      {
        id: latest.id,
        label: `Latest (${new Date(latest.captured_at).toLocaleDateString()})`,
        url: latest.raw_url,
      },
    ];
    if (baseline.id !== latest.id) {
      opts.push({
        id: baseline.id,
        label: `Baseline (${new Date(baseline.captured_at).toLocaleDateString()})`,
        url: baseline.raw_url,
      });
    }
    return opts;
  }, [captures, activeShotModal]);

  async function handleSaveMeta(e: FormEvent) {
    e.preventDefault();
    if (!label.trim()) return;
    setSavingMeta(true);
    setError(null);
    try {
      const updated = await api.updateSpot(spot.id, {
        label: label.trim(),
        status,
        derm_notes: dermNotes.trim() || null,
      });
      onSpotUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save spot details");
    } finally {
      setSavingMeta(false);
    }
  }

  async function handleSaveCaptureChanges(nextArchived?: boolean) {
    if (!lightboxCapture) return;
    setSavingCapture(true);
    setError(null);
    try {
      const updated = await api.updateCapture(lightboxCapture.id, {
        user_notes: lightboxNotes.trim() || null,
        ...(nextArchived !== undefined ? { is_archived: nextArchived } : {}),
      });
      if (updated.is_archived && !showArchived) {
        setCaptures((prev) => prev.filter((c) => c.id !== updated.id));
        setLightboxCapture(null);
      } else {
        setCaptures((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
        setLightboxCapture(updated);
      }
      const visibleCount = captures.filter((c) =>
        c.id === updated.id ? !updated.is_archived : !c.is_archived,
      ).length;
      onSpotUpdated({ ...spot, capture_count: visibleCount });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update capture");
    } finally {
      setSavingCapture(false);
    }
  }

  async function handleUploadCapture(blob: Blob, notes: string) {
    if (!activeShotModal) return;
    const created = await api.uploadCapture(spot.id, blob, activeShotModal, notes);
    const nextCaptures = [created, ...captures];
    setCaptures(nextCaptures);
    onSpotUpdated({
      ...spot,
      capture_count: nextCaptures.length,
      last_captured_at: created.captured_at,
    });
  }

  async function handleReprocessCv(captureId: string) {
    setReprocessingId(captureId);
    setError(null);
    try {
      const updated = await api.reprocessCaptureCv(captureId);
      setCaptures((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setLightboxCapture((prev) => (prev && prev.id === updated.id ? updated : prev));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reprocess CV metrics");
    } finally {
      setReprocessingId(null);
    }
  }

  function lightboxImageUrl(cap: Capture): string {
    if (lightboxVariant === "calibrated" && cap.calibrated_url) return cap.calibrated_url;
    if (lightboxVariant === "crop" && cap.crop_url) return cap.crop_url;
    return cap.raw_url;
  }

  return (
    <div className="card spot-detail">
      <div className="spot-detail-header">
        <div>
          <h3>{spot.label}</h3>
          <p className="muted small">
            {spot.body_side.toUpperCase()} · ({spot.map_x.toFixed(2)}, {spot.map_y.toFixed(2)}) ·{" "}
            {captures.length} capture{captures.length === 1 ? "" : "s"}
          </p>
        </div>
        <div className="btn-group">
          {onToggleReposition ? (
            <button
              type="button"
              className={repositioning ? "btn btn-accent btn-sm" : "btn btn-secondary btn-sm"}
              onClick={onToggleReposition}
            >
              {repositioning ? "Cancel Move" : "Move Pin"}
            </button>
          ) : null}
          <a
            href={`/api/v1/spots/${spot.id}/export.pdf`}
            className="btn btn-secondary btn-sm"
            download
          >
            Clinician PDF
          </a>
          <span className={`badge badge-${spot.status}`}>{spot.status}</span>
        </div>
      </div>

      <div className="capture-cta-row">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setActiveShotModal("overview")}
        >
          1. Capture Overview
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => setActiveShotModal("closeup")}
        >
          2. Capture Close-up
        </button>
      </div>
      <p className="muted small">
        Standard two-shot protocol: take a medium-distance <strong>overview</strong> for anatomical
        orientation, then a tight <strong>close-up</strong> with your printed 10×10 mm calibration
        card held flat beside the spot.
      </p>

      <form className="spot-meta-form" onSubmit={handleSaveMeta}>
        <div className="form-grid">
          <label>
            <span>Spot Label</span>
            <input
              type="text"
              required
              maxLength={120}
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <label>
            <span>Status</span>
            <select value={status} onChange={(e) => setStatus(e.target.value as SpotStatus)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="span-2">
            <span>Dermatologist / Tracking Notes</span>
            <textarea
              rows={2}
              placeholder="Prior derm exam findings, symptoms, or follow-up reminder notes..."
              value={dermNotes}
              onChange={(e) => setDermNotes(e.target.value)}
            />
          </label>
        </div>
        <div className="form-actions">
          <button type="submit" className="btn btn-secondary" disabled={savingMeta}>
            {savingMeta ? "Saving..." : "Update Spot"}
          </button>
        </div>
      </form>

      {error ? <p className="error-text">{error}</p> : null}

      <FlickerViewer spotId={spot.id} captures={captures.filter((c) => !c.is_archived)} />

      <AnalysisPanel spotId={spot.id} captures={captures.filter((c) => !c.is_archived)} />

      <div className="timeline-section">
        <div className="row-between">
          <h4>Capture History</h4>
          <label className="checkbox-inline">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
            />
            <span>Show archived</span>
          </label>
        </div>
        {loading ? (
          <p className="muted small">Loading captures...</p>
        ) : captures.length === 0 ? (
          <p className="muted small">No captures yet. Take an overview and close-up above.</p>
        ) : (
          <div className="capture-grid">
            {captures.map((cap) => {
              const lesion = cap.cv_metrics_json?.lesion;
              return (
                <article key={cap.id} className="capture-tile">
                  <button
                    type="button"
                    className="thumb-btn"
                    onClick={() => {
                      setLightboxVariant(cap.calibrated_url ? "calibrated" : "raw");
                      setLightboxNotes(cap.user_notes ?? "");
                      setLightboxCapture(cap);
                    }}
                  >
                    <img
                      src={cap.thumb_url}
                      alt={`${cap.shot_type} captured ${new Date(cap.captured_at).toLocaleDateString()}`}
                    />
                    <span className="shot-pill">{cap.shot_type}</span>
                    {cap.quality_score != null ? (
                      <span className="qa-pill">QA {Math.round(cap.quality_score * 100)}%</span>
                    ) : null}
                  </button>
                  <div className="capture-meta">
                    <strong>{new Date(cap.captured_at).toLocaleDateString()}</strong>
                    <div className="metric-tags">
                      {cap.px_per_mm ? (
                        <span className="metric-tag">{cap.px_per_mm.toFixed(1)} px/mm</span>
                      ) : null}
                      {lesion?.major_axis_mm != null ? (
                        <span className="metric-tag">{lesion.major_axis_mm.toFixed(1)} mm</span>
                      ) : null}
                    </div>
                    <span className="mono tiny muted">sha256:{cap.sha256.slice(0, 10)}</span>
                    {cap.user_notes ? <p className="small">{cap.user_notes}</p> : null}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>

      {activeShotModal ? (
        <CameraCapture
          title={
            activeShotModal === "closeup"
              ? `Close-up Capture — ${spot.label}`
              : `Overview Capture — ${spot.label}`
          }
          subtitle={
            activeShotModal === "closeup"
              ? "Hold the 10×10 mm ArUco + 18% gray calibration card flat beside the spot."
              : "Step back slightly to capture surrounding anatomical landmarks."
          }
          showCloseupReticle={activeShotModal === "closeup"}
          overlayOptions={overlayOptions}
          onUpload={handleUploadCapture}
          onClose={() => setActiveShotModal(null)}
        />
      ) : null}

      {lightboxCapture ? (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setLightboxCapture(null)}
        >
          <div className="modal-panel lightbox-panel" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <h3>
                  {spot.label} — {lightboxCapture.shot_type}
                </h3>
                <p className="muted small">
                  {new Date(lightboxCapture.captured_at).toLocaleString()} · sha256:
                  {lightboxCapture.sha256.slice(0, 16)}
                </p>
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setLightboxCapture(null)}
              >
                Close
              </button>
            </div>

            <div className="row-between">
              <div className="segmented">
                <button
                  type="button"
                  className={lightboxVariant === "raw" ? "seg-btn seg-active" : "seg-btn"}
                  onClick={() => setLightboxVariant("raw")}
                >
                  Immutable Raw
                </button>
                {lightboxCapture.calibrated_url ? (
                  <button
                    type="button"
                    className={lightboxVariant === "calibrated" ? "seg-btn seg-active" : "seg-btn"}
                    onClick={() => setLightboxVariant("calibrated")}
                  >
                    Calibrated (Tilt + WB)
                  </button>
                ) : null}
                {lightboxCapture.crop_url ? (
                  <button
                    type="button"
                    className={lightboxVariant === "crop" ? "seg-btn seg-active" : "seg-btn"}
                    onClick={() => setLightboxVariant("crop")}
                  >
                    Tight Crop
                  </button>
                ) : null}
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={reprocessingId === lightboxCapture.id}
                onClick={() => handleReprocessCv(lightboxCapture.id)}
              >
                {reprocessingId === lightboxCapture.id ? "Reprocessing..." : "Rebuild CV"}
              </button>
            </div>

            <img
              src={lightboxImageUrl(lightboxCapture)}
              alt="Private capture view"
              className="lightbox-img"
            />

            {lightboxCapture.cv_metrics_json ? (
              <div className="cv-metrics-grid">
                <div>
                  <span className="muted tiny">QA Score</span>
                  <strong>
                    {lightboxCapture.quality_score != null
                      ? `${Math.round(lightboxCapture.quality_score * 100)}%`
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">Scale</span>
                  <strong>
                    {lightboxCapture.px_per_mm
                      ? `${lightboxCapture.px_per_mm.toFixed(2)} px/mm`
                      : "Uncalibrated"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">Major Axis</span>
                  <strong>
                    {lightboxCapture.cv_metrics_json.lesion?.major_axis_mm != null
                      ? `${lightboxCapture.cv_metrics_json.lesion.major_axis_mm.toFixed(2)} mm`
                      : lightboxCapture.cv_metrics_json.lesion?.major_axis_px != null
                        ? `${lightboxCapture.cv_metrics_json.lesion.major_axis_px.toFixed(0)} px`
                        : "—"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">Area</span>
                  <strong>
                    {lightboxCapture.cv_metrics_json.lesion?.area_mm2 != null
                      ? `${lightboxCapture.cv_metrics_json.lesion.area_mm2.toFixed(2)} mm²`
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">Compactness</span>
                  <strong>
                    {lightboxCapture.cv_metrics_json.lesion?.border_compactness != null
                      ? lightboxCapture.cv_metrics_json.lesion.border_compactness.toFixed(2)
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">Asymmetry</span>
                  <strong>
                    {lightboxCapture.cv_metrics_json.lesion?.asymmetry_index != null
                      ? lightboxCapture.cv_metrics_json.lesion.asymmetry_index.toFixed(2)
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span className="muted tiny">CIELAB ΔE</span>
                  <strong>
                    {lightboxCapture.cv_metrics_json.lesion?.cielab_delta_e != null
                      ? lightboxCapture.cv_metrics_json.lesion.cielab_delta_e.toFixed(1)
                      : "—"}
                  </strong>
                </div>
              </div>
            ) : null}

            <div className="stacked-form">
              <label className="stacked-label">
                <span>Capture Notes</span>
                <input
                  type="text"
                  placeholder="Lighting, framing, or follow-up notes..."
                  value={lightboxNotes}
                  onChange={(e) => setLightboxNotes(e.target.value)}
                />
              </label>
              <div className="row-between">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={savingCapture}
                  onClick={() => void handleSaveCaptureChanges(!lightboxCapture.is_archived)}
                >
                  {lightboxCapture.is_archived
                    ? "Restore Capture"
                    : "Archive (Keep Immutable Raw)"}
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={savingCapture}
                  onClick={() => void handleSaveCaptureChanges()}
                >
                  {savingCapture ? "Saving..." : "Save Capture Notes"}
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
