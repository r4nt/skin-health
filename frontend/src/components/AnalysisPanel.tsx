import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { AnalysisRun, Capture, ReviewPriority, SpotEmbeddingDrift } from "../api/types";

interface AnalysisPanelProps {
  spotId: string;
  captures: Capture[];
}

const PRIORITY_LABELS: Record<ReviewPriority, string> = {
  retake_photo: "Retake Photo",
  no_visible_change: "No Visible Change",
  flag_for_dermatologist: "Flag for Dermatologist",
};

export function AnalysisPanel({ spotId, captures }: AnalysisPanelProps) {
  const closeups = useMemo(
    () =>
      [...captures]
        .filter((c) => c.shot_type === "closeup")
        .sort(
          (a, b) => new Date(a.captured_at).getTime() - new Date(b.captured_at).getTime(),
        ),
    [captures],
  );

  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [currentId, setCurrentId] = useState("");
  const [drift, setDrift] = useState<SpotEmbeddingDrift | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listAnalysisRuns(spotId)
      .then((list) => {
        if (!cancelled) setRuns(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [spotId]);

  useEffect(() => {
    if (closeups.length >= 2) {
      setBaselineId((prev) =>
        closeups.some((c) => c.id === prev) ? prev : closeups[0].id,
      );
      setCurrentId((prev) =>
        closeups.some((c) => c.id === prev) ? prev : closeups[closeups.length - 1].id,
      );
    } else {
      setBaselineId("");
      setCurrentId("");
      setDrift(null);
    }
  }, [closeups]);

  useEffect(() => {
    if (!baselineId || !currentId || baselineId === currentId) {
      setDrift(null);
      return;
    }
    let cancelled = false;
    api
      .getEmbeddingDrift(spotId, baselineId, currentId)
      .then((res) => {
        if (!cancelled) setDrift(res);
      })
      .catch(() => {
        if (!cancelled) setDrift(null);
      });
    return () => {
      cancelled = true;
    };
  }, [spotId, baselineId, currentId]);

  async function handleRunDiff() {
    if (!baselineId || !currentId) return;
    setRunning(true);
    setError(null);
    try {
      const created = await api.runAnalysis(spotId, baselineId, currentId);
      setRuns((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run comparative diff");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="analysis-panel">
      <div className="row-between">
        <div>
          <h4>Comparative Change Detection & Embedding Drift</h4>
          <p className="muted small">
            Opt-in non-diagnostic longitudinal comparison. Sends only EXIF-stripped tight close-up
            crops + opaque UUIDs when an external VLM is configured.
          </p>
        </div>
      </div>

      {closeups.length < 2 ? (
        <p className="muted small">
          Take at least two <strong>close-up</strong> captures to compute embedding drift or run
          comparative change detection.
        </p>
      ) : (
        <>
          <div className="flicker-pickers">
            <label>
              <span>Baseline Close-up (T0)</span>
              <select value={baselineId} onChange={(e) => setBaselineId(e.target.value)}>
                {closeups.map((c) => (
                  <option key={c.id} value={c.id}>
                    {new Date(c.captured_at).toLocaleDateString()}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Follow-up Close-up (T1)</span>
              <select value={currentId} onChange={(e) => setCurrentId(e.target.value)}>
                {closeups.map((c) => (
                  <option key={c.id} value={c.id}>
                    {new Date(c.captured_at).toLocaleDateString()}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {drift ? (
            <div className="cv-delta-bar">
              <span>
                <strong>Embedding Drift ({drift.embedding_model_id}):</strong>{" "}
                {drift.embedding_drift_score.toFixed(3)}
              </span>
              {drift.ugly_duckling_zscore !== null ? (
                <span>
                  <strong>Ugly-Duckling Outlier Z-Score:</strong>{" "}
                  {drift.ugly_duckling_zscore.toFixed(2)} ({drift.peer_spots_compared} peer spots)
                </span>
              ) : (
                <span className="muted">
                  Track 3+ active spots with close-ups to compute intra-person ugly-duckling score.
                </span>
              )}
            </div>
          ) : null}

          <div className="row-between">
            <button
              type="button"
              className="btn btn-primary"
              disabled={running || baselineId === currentId}
              onClick={handleRunDiff}
            >
              {running ? "Analyzing T0 vs T1..." : "Run Longitudinal Change Check"}
            </button>
            <span className="tiny muted">
              Non-diagnostic comparative QA only — never overrides clinical exams.
            </span>
          </div>
        </>
      )}

      {error ? <p className="error-text">{error}</p> : null}

      {runs.length > 0 ? (
        <div className="analysis-run-list">
          {runs.map((run) => {
            const res = run.result_json;
            return (
              <article key={run.id} className="analysis-run-card">
                <div className="row-between">
                  <span className={`priority-pill priority-${res.review_priority}`}>
                    {PRIORITY_LABELS[res.review_priority]}
                  </span>
                  <span className="mono tiny muted">
                    {run.model_id} · {run.prompt_version} ·{" "}
                    {new Date(run.created_at).toLocaleDateString()}
                  </span>
                </div>
                <p className="small">{res.doctor_handoff_summary}</p>
                <div className="metric-tags">
                  <span className="metric-tag">
                    Comparable: {res.capture_qa.comparable ? "Yes" : "No"}
                  </span>
                  {res.abcde_diff.asymmetry_changed ? (
                    <span className="metric-tag metric-tag-warn">Asymmetry Δ</span>
                  ) : null}
                  {res.abcde_diff.border_changed ? (
                    <span className="metric-tag metric-tag-warn">Border Δ</span>
                  ) : null}
                  {res.abcde_diff.color_changed ? (
                    <span className="metric-tag metric-tag-warn">Color Δ</span>
                  ) : null}
                  {res.abcde_diff.diameter_changed ? (
                    <span className="metric-tag metric-tag-warn">Diameter Δ</span>
                  ) : null}
                  {res.grounded_deltas.diameter_change_mm != null ? (
                    <span className="metric-tag">
                      Diam Δ {res.grounded_deltas.diameter_change_mm > 0 ? "+" : ""}
                      {res.grounded_deltas.diameter_change_mm.toFixed(2)} mm
                    </span>
                  ) : null}
                  {res.grounded_deltas.embedding_drift_score != null ? (
                    <span className="metric-tag">
                      Drift {res.grounded_deltas.embedding_drift_score.toFixed(3)}
                    </span>
                  ) : null}
                </div>
                {res.abcde_diff.evidence_notes ? (
                  <p className="muted tiny">{res.abcde_diff.evidence_notes}</p>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
