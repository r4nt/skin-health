import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api/client";
import type { BodySide, DueReminder, HealthStatus, Person, Spot, SpotStatus } from "./api/types";
import { BodyMap } from "./components/BodyMap";
import { CalibrationCardView } from "./components/CalibrationCardView";
import { EpisodeLogger } from "./components/EpisodeLogger";
import { PersonSelector } from "./components/PersonSelector";
import { SpotDetail } from "./components/SpotDetail";

type ActiveTab = "spots" | "episodes" | "calibration";

export function App() {
  const [people, setPeople] = useState<Person[]>([]);
  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [spots, setSpots] = useState<Spot[]>([]);
  const [selectedSpotId, setSelectedSpotId] = useState<string | null>(null);
  const [bodySide, setBodySide] = useState<BodySide>("front");
  const [pendingPin, setPendingPin] = useState<{ x: number; y: number } | null>(null);
  const [newSpotLabel, setNewSpotLabel] = useState("");
  const [newSpotNotes, setNewSpotNotes] = useState("");
  const [creatingSpot, setCreatingSpot] = useState(false);

  const [tab, setTab] = useState<ActiveTab>("spots");
  const [reminderDays, setReminderDays] = useState<90 | 180>(180);
  const [dueReminders, setDueReminders] = useState<DueReminder[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [spotSearch, setSpotSearch] = useState("");
  const [spotStatusFilter, setSpotStatusFilter] = useState<SpotStatus | "all">("all");
  const [repositioningSpotId, setRepositioningSpotId] = useState<string | null>(null);
  const [appError, setAppError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getHealth()
      .then(setHealth)
      .catch(() => {});
  }, []);

  const loadPeopleAndReminders = useCallback(async (days: number) => {
    try {
      const [peopleList, due] = await Promise.all([
        api.listPeople(),
        api.listDueReminders(days),
      ]);
      setPeople(peopleList);
      setDueReminders(due);
      setSelectedPersonId((prev) =>
        prev && peopleList.some((p) => p.id === prev) ? prev : (peopleList[0]?.id ?? null),
      );
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Failed to connect to backend API");
    }
  }, []);

  useEffect(() => {
    void loadPeopleAndReminders(reminderDays);
  }, [loadPeopleAndReminders, reminderDays]);

  useEffect(() => {
    if (!selectedPersonId) {
      setSpots([]);
      setSelectedSpotId(null);
      return;
    }
    let cancelled = false;
    api
      .listSpots(selectedPersonId)
      .then((list) => {
        if (!cancelled) {
          setSpots(list);
          setSelectedSpotId((prev) =>
            prev && list.some((s) => s.id === prev) ? prev : (list[0]?.id ?? null),
          );
        }
      })
      .catch((err) => {
        if (!cancelled) setAppError(err instanceof Error ? err.message : "Failed to load spots");
      });
    return () => {
      cancelled = true;
    };
  }, [selectedPersonId]);

  const selectedPerson = people.find((p) => p.id === selectedPersonId) ?? null;
  const selectedSpot = spots.find((s) => s.id === selectedSpotId) ?? null;

  const dueSpotIds = useMemo(
    () => new Set(dueReminders.map((r) => r.spot_id)),
    [dueReminders],
  );

  const filteredSpots = useMemo(() => {
    const q = spotSearch.trim().toLowerCase();
    return spots.filter((s) => {
      if (spotStatusFilter !== "all" && s.status !== spotStatusFilter) {
        return false;
      }
      if (!q) return true;
      return (
        s.label.toLowerCase().includes(q) ||
        s.body_side.toLowerCase().includes(q) ||
        (s.derm_notes?.toLowerCase().includes(q) ?? false)
      );
    });
  }, [spots, spotSearch, spotStatusFilter]);

  const repositioningSpot = spots.find((s) => s.id === repositioningSpotId) ?? null;

  async function handleMapClick(coords: { x: number; y: number }) {
    if (repositioningSpotId) {
      setAppError(null);
      try {
        const updated = await api.updateSpot(repositioningSpotId, {
          body_side: bodySide,
          map_x: coords.x,
          map_y: coords.y,
        });
        handleSpotUpdated(updated);
        setRepositioningSpotId(null);
      } catch (err) {
        setAppError(err instanceof Error ? err.message : "Could not move spot pin");
      }
      return;
    }
    setPendingPin(coords);
  }

  async function handleCreatePerson(payload: {
    display_name: string;
    birth_year: number | null;
    skin_type_fitz: number | null;
  }) {
    const created = await api.createPerson(payload);
    setPeople((prev) => [...prev, created]);
    setSelectedPersonId(created.id);
  }

  async function handleUpdatePerson(
    personId: string,
    payload: {
      display_name: string;
      birth_year: number | null;
      skin_type_fitz: number | null;
    },
  ) {
    const updated = await api.updatePerson(personId, payload);
    setPeople((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
  }

  async function handleCreateSpot(e: FormEvent) {
    e.preventDefault();
    if (!selectedPersonId || !pendingPin || !newSpotLabel.trim()) return;
    setCreatingSpot(true);
    setAppError(null);
    try {
      const created = await api.createSpot(selectedPersonId, {
        label: newSpotLabel.trim(),
        body_side: bodySide,
        map_x: pendingPin.x,
        map_y: pendingPin.y,
        derm_notes: newSpotNotes.trim() || null,
      });
      setSpots((prev) => [created, ...prev]);
      setSelectedSpotId(created.id);
      setPendingPin(null);
      setNewSpotLabel("");
      setNewSpotNotes("");
      const due = await api.listDueReminders(reminderDays);
      setDueReminders(due);
    } catch (err) {
      setAppError(err instanceof Error ? err.message : "Could not create spot");
    } finally {
      setCreatingSpot(false);
    }
  }

  function handleSpotUpdated(updated: Spot) {
    setSpots((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
    void api.listDueReminders(reminderDays).then(setDueReminders).catch(() => {});
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <h1>skin-health</h1>
          <span className="privacy-chip">Self-hosted · Zero cloud gallery</span>
          {health ? (
            <span className="privacy-chip">
              {health.vlm_configured ? `VLM: ${health.vlm_model_id}` : "VLM: offline"}
              {health.cf_access_enabled ? " · CF Access" : ""}
            </span>
          ) : null}
        </div>
        <nav className="main-nav" aria-label="Main navigation">
          <button
            type="button"
            className={tab === "spots" ? "nav-btn nav-active" : "nav-btn"}
            onClick={() => setTab("spots")}
          >
            Body Map & Spots
          </button>
          <button
            type="button"
            className={tab === "episodes" ? "nav-btn nav-active" : "nav-btn"}
            onClick={() => setTab("episodes")}
          >
            Rash & Episode Log
          </button>
          <button
            type="button"
            className={tab === "calibration" ? "nav-btn nav-active" : "nav-btn"}
            onClick={() => setTab("calibration")}
          >
            Calibration Card
          </button>
        </nav>
      </header>

      <main className="app-main">
        {appError ? <div className="error-banner">{appError}</div> : null}

        <PersonSelector
          people={people}
          selectedPersonId={selectedPersonId}
          onSelect={(id) => {
            setSelectedPersonId(id);
            setPendingPin(null);
          }}
          onCreate={handleCreatePerson}
          onUpdate={handleUpdatePerson}
        />

        {dueReminders.length > 0 ? (
          <section className="card reminder-banner">
            <div className="row-between">
              <div>
                <strong>
                  {dueReminders.length} spot{dueReminders.length === 1 ? "" : "s"} due for
                  check-in
                </strong>{" "}
                <span className="muted small">({reminderDays}-day cadence)</span>
              </div>
              <div className="btn-group">
                <select
                  aria-label="Reminder interval"
                  value={reminderDays}
                  onChange={(e) => setReminderDays(Number(e.target.value) as 90 | 180)}
                >
                  <option value={90}>Every 3 months (90d)</option>
                  <option value={180}>Every 6 months (180d)</option>
                </select>
                <a
                  href={`/api/v1/reminders/due.ics?days=${reminderDays}`}
                  className="btn btn-secondary btn-sm"
                >
                  Export .ics
                </a>
              </div>
            </div>
            <div className="due-chips">
              {dueReminders.slice(0, 6).map((item) => (
                <button
                  key={item.spot_id}
                  type="button"
                  className="due-chip"
                  onClick={() => {
                    setSelectedPersonId(item.person_id);
                    setBodySide(item.body_side);
                    setSelectedSpotId(item.spot_id);
                    setTab("spots");
                  }}
                >
                  {item.person_name}: {item.spot_label}{" "}
                  <span>
                    {item.never_captured ? "(needs baseline)" : `(${item.days_overdue}d overdue)`}
                  </span>
                </button>
              ))}
            </div>
          </section>
        ) : null}

        {tab === "calibration" ? (
          <CalibrationCardView />
        ) : !selectedPerson ? (
          <section className="card empty-state">
            <h2>Welcome to skin-health</h2>
            <p className="muted">
              Add a family member above to start mapping spots, taking onion-skin guided photos, or
              logging rashes and treatments.
            </p>
          </section>
        ) : tab === "episodes" ? (
          <EpisodeLogger personId={selectedPerson.id} personName={selectedPerson.display_name} />
        ) : (
          <div className="spots-workspace">
            <div className="spots-left">
              <BodyMap
                side={bodySide}
                spots={spots}
                selectedSpotId={selectedSpotId}
                dueSpotIds={dueSpotIds}
                pendingPin={pendingPin}
                repositioningLabel={repositioningSpot?.label ?? null}
                onChangeSide={(nextSide) => {
                  setBodySide(nextSide);
                  setPendingPin(null);
                }}
                onSelectSpot={(id) => {
                  setPendingPin(null);
                  setRepositioningSpotId(null);
                  setSelectedSpotId(id);
                }}
                onPlacePin={(coords) => void handleMapClick(coords)}
              />

              {pendingPin ? (
                <form className="card new-spot-form" onSubmit={handleCreateSpot}>
                  <h3>Add Spot ({bodySide} view)</h3>
                  <p className="muted small">
                    Pin at ({pendingPin.x.toFixed(2)}, {pendingPin.y.toFixed(2)})
                  </p>
                  <label className="stacked-label">
                    <span>Spot Label</span>
                    <input
                      type="text"
                      required
                      maxLength={120}
                      placeholder="e.g. Left shoulder mole"
                      value={newSpotLabel}
                      onChange={(e) => setNewSpotLabel(e.target.value)}
                    />
                  </label>
                  <label className="stacked-label">
                    <span>Initial Notes (optional)</span>
                    <input
                      type="text"
                      placeholder="e.g. Present since childhood, flat brown"
                      value={newSpotNotes}
                      onChange={(e) => setNewSpotNotes(e.target.value)}
                    />
                  </label>
                  <div className="form-actions">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => setPendingPin(null)}
                    >
                      Cancel
                    </button>
                    <button type="submit" className="btn btn-primary" disabled={creatingSpot}>
                      {creatingSpot ? "Saving..." : "Save Spot Pin"}
                    </button>
                  </div>
                </form>
              ) : null}

              <section className="card spot-list-card">
                <div className="row-between">
                  <h3>
                    Tracked Spots ({filteredSpots.length}
                    {filteredSpots.length !== spots.length ? ` / ${spots.length}` : ""})
                  </h3>
                </div>
                {spots.length > 0 ? (
                  <div className="spot-filter-row">
                    <input
                      type="text"
                      aria-label="Search spots"
                      placeholder="Search spots or notes..."
                      value={spotSearch}
                      onChange={(e) => setSpotSearch(e.target.value)}
                    />
                    <select
                      aria-label="Filter spots by status"
                      value={spotStatusFilter}
                      onChange={(e) =>
                        setSpotStatusFilter(e.target.value as SpotStatus | "all")
                      }
                    >
                      <option value="all">All statuses</option>
                      <option value="active">active</option>
                      <option value="monitoring">monitoring</option>
                      <option value="resolved">resolved</option>
                      <option value="excised">excised</option>
                      <option value="archived">archived</option>
                    </select>
                  </div>
                ) : null}
                {filteredSpots.length === 0 ? (
                  <p className="muted small">
                    {spots.length === 0
                      ? "Tap on the body diagram above to place your first spot pin."
                      : "No spots match your current filter."}
                  </p>
                ) : (
                  <ul className="spot-list">
                    {filteredSpots.map((s) => (
                      <li key={s.id}>
                        <button
                          type="button"
                          className={
                            s.id === selectedSpotId ? "spot-row spot-row-active" : "spot-row"
                          }
                          onClick={() => {
                            setBodySide(s.body_side);
                            setSelectedSpotId(s.id);
                            setRepositioningSpotId(null);
                          }}
                        >
                          <div>
                            <strong>{s.label}</strong>
                            <span className="muted small">
                              {s.body_side} · {s.capture_count} shot
                              {s.capture_count === 1 ? "" : "s"}
                            </span>
                          </div>
                          <span className={`badge badge-${s.status}`}>{s.status}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            <div className="spots-right">
              {selectedSpot ? (
                <SpotDetail
                  spot={selectedSpot}
                  repositioning={repositioningSpotId === selectedSpot.id}
                  onToggleReposition={() =>
                    setRepositioningSpotId((prev) =>
                      prev === selectedSpot.id ? null : selectedSpot.id,
                    )
                  }
                  onSpotUpdated={handleSpotUpdated}
                />
              ) : (
                <section className="card empty-state">
                  <h3>Select or Place a Spot</h3>
                  <p className="muted">
                    Tap anywhere on the 4-side body diagram to pin a mole or skin spot, or select an
                    existing spot to view its timeline and A/B flicker comparison.
                  </p>
                </section>
              )}
            </div>
          </div>
        )}
      </main>

      <footer className="app-footer">
        <strong>Non-diagnostic notice:</strong> skin-health is a private longitudinal photo &
        symptom log for clinician handoff only. It never provides medical diagnoses or replaces
        regular exams by a board-certified dermatologist.
      </footer>
    </div>
  );
}
