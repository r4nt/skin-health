import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { AlignedPair, Capture, ShotType } from "../api/types";

interface FlickerViewerProps {
  spotId: string;
  captures: Capture[];
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatDelta(a: number | null | undefined, b: number | null | undefined, unit: string) {
  if (a == null || b == null) return null;
  const diff = b - a;
  const sign = diff > 0 ? "+" : "";
  return `${a.toFixed(2)} → ${b.toFixed(2)} ${unit} (${sign}${diff.toFixed(2)})`;
}

export function FlickerViewer({ spotId, captures }: FlickerViewerProps) {
  const [filterType, setFilterType] = useState<ShotType | "all">("closeup");

  const filtered = useMemo(() => {
    const list =
      filterType === "all"
        ? captures
        : captures.filter((c) => c.shot_type === filterType);
    return [...list].sort(
      (a, b) => new Date(a.captured_at).getTime() - new Date(b.captured_at).getTime(),
    );
  }, [captures, filterType]);

  const [baselineId, setBaselineId] = useState<string>("");
  const [currentId, setCurrentId] = useState<string>("");
  const [showing, setShowing] = useState<"A" | "B">("A");
  const [autoBlink, setAutoBlink] = useState(false);
  const [blinkMs, setBlinkMs] = useState(800);
  const [blendMode, setBlendMode] = useState(false);
  const [blendRatio, setBlendRatio] = useState(0.5);

  // Automatic OpenCV ECC T0/T1 alignment
  const [useAligned, setUseAligned] = useState(true);
  const [aligning, setAligning] = useState(false);
  const [alignedPair, setAlignedPair] = useState<AlignedPair | null>(null);
  const [alignError, setAlignError] = useState<string | null>(null);

  useEffect(() => {
    if (filtered.length >= 2) {
      setBaselineId((prev) =>
        filtered.some((c) => c.id === prev) ? prev : filtered[0].id,
      );
      setCurrentId((prev) =>
        filtered.some((c) => c.id === prev) ? prev : filtered[filtered.length - 1].id,
      );
    } else {
      setBaselineId("");
      setCurrentId("");
      setAutoBlink(false);
    }
  }, [filtered]);

  useEffect(() => {
    if (!useAligned || !baselineId || !currentId || baselineId === currentId) {
      setAlignedPair(null);
      setAlignError(null);
      return;
    }
    let cancelled = false;
    setAligning(true);
    setAlignError(null);
    api
      .alignCaptures(spotId, baselineId, currentId)
      .then((pair) => {
        if (!cancelled) setAlignedPair(pair);
      })
      .catch((err) => {
        if (!cancelled) {
          setAlignedPair(null);
          setAlignError(err instanceof Error ? err.message : "Alignment unavailable");
        }
      })
      .finally(() => {
        if (!cancelled) setAligning(false);
      });
    return () => {
      cancelled = true;
    };
  }, [spotId, baselineId, currentId, useAligned]);

  useEffect(() => {
    if (!autoBlink || blendMode) return;
    const timer = window.setInterval(() => {
      setShowing((s) => (s === "A" ? "B" : "A"));
    }, blinkMs);
    return () => window.clearInterval(timer);
  }, [autoBlink, blinkMs, blendMode]);

  const capA = filtered.find((c) => c.id === baselineId);
  const capB = filtered.find((c) => c.id === currentId);

  const daysApart =
    capA && capB
      ? Math.round(
          Math.abs(
            new Date(capB.captured_at).getTime() - new Date(capA.captured_at).getTime(),
          ) / 86_400_000,
        )
      : null;

  const imgUrlA =
    useAligned && alignedPair
      ? alignedPair.baseline_aligned_url
      : capA?.calibrated_url || capA?.raw_url || "";
  const imgUrlB =
    useAligned && alignedPair
      ? alignedPair.current_aligned_url
      : capB?.calibrated_url || capB?.raw_url || "";

  const lesionA = capA?.cv_metrics_json?.lesion;
  const lesionB = capB?.cv_metrics_json?.lesion;
  const diameterDelta = formatDelta(lesionA?.major_axis_mm, lesionB?.major_axis_mm, "mm");
  const areaDelta = formatDelta(lesionA?.area_mm2, lesionB?.area_mm2, "mm²");

  return (
    <div className="flicker-box">
      <div className="flicker-header">
        <div>
          <h4>A/B Flicker Comparison</h4>
          <p className="muted small">
            Rapidly toggle between pixel-aligned T0 and T1 captures to inspect visual changes.
          </p>
        </div>
        <div className="segmented">
          {(["closeup", "overview", "all"] as const).map((t) => (
            <button
              key={t}
              type="button"
              className={filterType === t ? "seg-btn seg-active" : "seg-btn"}
              onClick={() => setFilterType(t)}
            >
              {t === "closeup" ? "Close-up" : t === "overview" ? "Overview" : "All"}
            </button>
          ))}
        </div>
      </div>

      {filtered.length < 2 || !capA || !capB ? (
        <p className="muted small">
          Capture at least two {filterType === "all" ? "" : `${filterType} `}photos to enable A/B
          flicker comparison.
        </p>
      ) : (
        <>
          <div className="flicker-pickers">
            <label>
              <span>A (Baseline T0)</span>
              <select value={baselineId} onChange={(e) => setBaselineId(e.target.value)}>
                {filtered.map((c) => (
                  <option key={c.id} value={c.id}>
                    {formatDate(c.captured_at)} ({c.shot_type})
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>B (Follow-up T1)</span>
              <select value={currentId} onChange={(e) => setCurrentId(e.target.value)}>
                {filtered.map((c) => (
                  <option key={c.id} value={c.id}>
                    {formatDate(c.captured_at)} ({c.shot_type})
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="row-between">
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={useAligned}
                onChange={(e) => setUseAligned(e.target.checked)}
              />
              <span>Auto-align T0/T1 (OpenCV ECC)</span>
            </label>
            <span className="mono tiny muted">
              {aligning
                ? "Aligning..."
                : useAligned && alignedPair
                  ? `${alignedPair.alignment_method}${
                      alignedPair.alignment_score != null
                        ? ` · cc ${alignedPair.alignment_score.toFixed(2)}`
                        : ""
                    }`
                  : alignError
                    ? `Fallback (${alignError})`
                    : "Original framing"}
            </span>
          </div>

          <div
            className="flicker-stage"
            onClick={() => {
              if (!blendMode) {
                setAutoBlink(false);
                setShowing((s) => (s === "A" ? "B" : "A"));
              }
            }}
            title="Click to flip between A and B"
          >
            <img
              src={imgUrlA}
              alt={`Baseline capture ${formatDate(capA.captured_at)}`}
              className="flicker-img"
              style={{ opacity: blendMode ? 1 : showing === "A" ? 1 : 0 }}
            />
            <img
              src={imgUrlB}
              alt={`Follow-up capture ${formatDate(capB.captured_at)}`}
              className="flicker-img flicker-img-top"
              style={{ opacity: blendMode ? blendRatio : showing === "B" ? 1 : 0 }}
            />
            <div className="flicker-badge">
              {blendMode
                ? `Blend ${Math.round(blendRatio * 100)}% B`
                : showing === "A"
                  ? `A · ${formatDate(capA.captured_at)}`
                  : `B · ${formatDate(capB.captured_at)}`}
              {daysApart !== null ? ` (${daysApart}d apart)` : ""}
            </div>
          </div>

          {diameterDelta || areaDelta ? (
            <div className="cv-delta-bar">
              {diameterDelta ? (
                <span>
                  <strong>Major axis:</strong> {diameterDelta}
                </span>
              ) : null}
              {areaDelta ? (
                <span>
                  <strong>Area:</strong> {areaDelta}
                </span>
              ) : null}
            </div>
          ) : null}

          <div className="flicker-controls">
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setBlendMode(false);
                setAutoBlink(false);
                setShowing((s) => (s === "A" ? "B" : "A"));
              }}
            >
              Flip A ↔ B
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onPointerDown={() => {
                setBlendMode(false);
                setAutoBlink(false);
                setShowing("B");
              }}
              onPointerUp={() => setShowing("A")}
              onPointerLeave={() => setShowing("A")}
            >
              Hold for B
            </button>
            <button
              type="button"
              className={autoBlink ? "btn btn-accent" : "btn btn-secondary"}
              onClick={() => {
                setBlendMode(false);
                setAutoBlink((v) => !v);
              }}
            >
              {autoBlink ? "Stop Blink" : "Auto-Blink"}
            </button>
            {autoBlink ? (
              <select
                aria-label="Blink speed"
                value={blinkMs}
                onChange={(e) => setBlinkMs(Number(e.target.value))}
              >
                <option value={500}>0.5s</option>
                <option value={800}>0.8s</option>
                <option value={1400}>1.4s</option>
              </select>
            ) : null}
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={blendMode}
                onChange={(e) => {
                  setAutoBlink(false);
                  setBlendMode(e.target.checked);
                }}
              />
              <span>Blend slider</span>
            </label>
          </div>

          {blendMode ? (
            <label className="slider-inline">
              <span>A</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.02}
                value={blendRatio}
                onChange={(e) => setBlendRatio(Number(e.target.value))}
              />
              <span>B</span>
            </label>
          ) : null}
        </>
      )}
    </div>
  );
}
