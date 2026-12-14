import { FormEvent, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Episode, TreatmentItem } from "../api/types";
import { CameraCapture } from "./CameraCapture";

interface EpisodeLoggerProps {
  personId: string;
  personName: string;
}

export function EpisodeLogger({ personId, personName }: EpisodeLoggerProps) {
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [bodyRegion, setBodyRegion] = useState("");
  const [symptoms, setSymptoms] = useState("");
  const [triggers, setTriggers] = useState("");
  const [treatments, setTreatments] = useState<TreatmentItem[]>([
    { name: "", dosage: "", outcome: "" },
  ]);
  const [saving, setSaving] = useState(false);

  const [photoTargetEpisode, setPhotoTargetEpisode] = useState<Episode | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .listEpisodes(personId)
      .then((list) => {
        if (!cancelled) setEpisodes(list);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load episodes");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [personId]);

  function updateTreatment(idx: number, field: keyof TreatmentItem, value: string) {
    setTreatments((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, [field]: value } : item)),
    );
  }

  async function handleCreateEpisode(e: FormEvent) {
    e.preventDefault();
    if (!bodyRegion.trim() || !symptoms.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const cleanedTreatments = treatments
        .filter((t) => t.name.trim())
        .map((t) => ({
          name: t.name.trim(),
          dosage: t.dosage?.trim() || null,
          outcome: t.outcome?.trim() || null,
        }));
      const created = await api.createEpisode(personId, {
        body_region: bodyRegion.trim(),
        symptoms: symptoms.trim(),
        suspected_triggers: triggers.trim() || null,
        treatments_json: cleanedTreatments,
      });
      setEpisodes((prev) => [created, ...prev]);
      setBodyRegion("");
      setSymptoms("");
      setTriggers("");
      setTreatments([{ name: "", dosage: "", outcome: "" }]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log episode");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleResolved(ep: Episode) {
    try {
      const updated = await api.updateEpisode(ep.id, {
        resolved_at: ep.resolved_at ? null : new Date().toISOString(),
      });
      setEpisodes((prev) => prev.map((item) => (item.id === ep.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update episode");
    }
  }

  async function handleEpisodePhotoUpload(blob: Blob, caption: string) {
    if (!photoTargetEpisode) return;
    const updated = await api.uploadEpisodePhoto(photoTargetEpisode.id, blob, caption);
    setEpisodes((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
  }

  return (
    <div className="episodes-layout">
      <section className="card">
        <h2>Log Rash, Bite, or Flare-up ({personName})</h2>
        <p className="muted small">
          Fast timeline entry for acute skin symptoms, suspected triggers, and treatments tried.
        </p>
        <form className="stacked-form" onSubmit={handleCreateEpisode}>
          <div className="form-grid">
            <label>
              <span>Body Region</span>
              <input
                type="text"
                required
                placeholder="e.g. Inner elbows, neck, left ankle"
                value={bodyRegion}
                onChange={(e) => setBodyRegion(e.target.value)}
              />
            </label>
            <label>
              <span>Suspected Triggers (optional)</span>
              <input
                type="text"
                placeholder="e.g. New soap, pollen, insect bite, food"
                value={triggers}
                onChange={(e) => setTriggers(e.target.value)}
              />
            </label>
          </div>

          <label className="stacked-label">
            <span>Symptoms</span>
            <textarea
              rows={2}
              required
              placeholder="e.g. Raised red itchy patches, mild warmth, started after gardening..."
              value={symptoms}
              onChange={(e) => setSymptoms(e.target.value)}
            />
          </label>

          <div className="treatments-editor">
            <div className="row-between">
              <span className="label-title">Treatments Tried & Outcomes</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  setTreatments((prev) => [...prev, { name: "", dosage: "", outcome: "" }])
                }
              >
                + Add Treatment
              </button>
            </div>
            {treatments.map((tr, idx) => (
              <div key={idx} className="treatment-row">
                <input
                  type="text"
                  placeholder="Treatment (e.g. Hydrocortisone 1%)"
                  value={tr.name}
                  onChange={(e) => updateTreatment(idx, "name", e.target.value)}
                />
                <input
                  type="text"
                  placeholder="Frequency / dose"
                  value={tr.dosage ?? ""}
                  onChange={(e) => updateTreatment(idx, "dosage", e.target.value)}
                />
                <input
                  type="text"
                  placeholder="Outcome (e.g. Calmed itch in 24h)"
                  value={tr.outcome ?? ""}
                  onChange={(e) => updateTreatment(idx, "outcome", e.target.value)}
                />
              </div>
            ))}
          </div>

          {error ? <p className="error-text">{error}</p> : null}
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Log Episode"}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <h3>Episode Timeline</h3>
        {loading ? (
          <p className="muted small">Loading episodes...</p>
        ) : episodes.length === 0 ? (
          <p className="muted small">No episodes logged yet for {personName}.</p>
        ) : (
          <div className="episode-list">
            {episodes.map((ep) => (
              <article key={ep.id} className="episode-item">
                <div className="row-between">
                  <div>
                    <h4>{ep.body_region}</h4>
                    <p className="muted small">
                      Started {new Date(ep.started_at).toLocaleDateString()}
                      {ep.resolved_at
                        ? ` · Resolved ${new Date(ep.resolved_at).toLocaleDateString()}`
                        : " · Ongoing"}
                    </p>
                  </div>
                  <div className="btn-group">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setPhotoTargetEpisode(ep)}
                    >
                      + Camera Photo
                    </button>
                    <a
                      href={`/api/v1/episodes/${ep.id}/export.pdf`}
                      className="btn btn-secondary btn-sm"
                      download
                    >
                      PDF Export
                    </a>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleToggleResolved(ep)}
                    >
                      {ep.resolved_at ? "Reopen" : "Mark Resolved"}
                    </button>
                  </div>
                </div>

                <p>{ep.symptoms}</p>
                {ep.suspected_triggers ? (
                  <p className="small">
                    <strong>Suspected triggers:</strong> {ep.suspected_triggers}
                  </p>
                ) : null}

                {ep.treatments_json.length > 0 ? (
                  <ul className="treatment-list">
                    {ep.treatments_json.map((t, i) => (
                      <li key={i}>
                        <strong>{t.name}</strong>
                        {t.dosage ? ` (${t.dosage})` : ""}
                        {t.outcome ? ` — ${t.outcome}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}

                {ep.photo_paths.length > 0 ? (
                  <div className="episode-photos">
                    {ep.photo_paths.map((photo) => (
                      <figure key={photo.photo_id} className="episode-photo-fig">
                        <img src={photo.thumb_url} alt={photo.caption || ep.body_region} />
                        {photo.caption ? <figcaption>{photo.caption}</figcaption> : null}
                      </figure>
                    ))}
                  </div>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </section>

      {photoTargetEpisode ? (
        <CameraCapture
          title={`Episode Photo — ${photoTargetEpisode.body_region}`}
          subtitle="Captured in memory and stored privately in your immutable raw archive."
          notesLabel="Photo caption (optional)"
          notesPlaceholder="e.g. Day 2 after applying moisturizer"
          onUpload={handleEpisodePhotoUpload}
          onClose={() => setPhotoTargetEpisode(null)}
        />
      ) : null}
    </div>
  );
}
