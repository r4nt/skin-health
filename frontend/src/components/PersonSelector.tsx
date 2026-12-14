import { FormEvent, useState } from "react";
import type { Person } from "../api/types";

interface PersonSelectorProps {
  people: Person[];
  selectedPersonId: string | null;
  onSelect: (personId: string) => void;
  onCreate: (payload: {
    display_name: string;
    birth_year: number | null;
    skin_type_fitz: number | null;
  }) => Promise<void>;
}

const FITZ_LABELS: Record<number, string> = {
  1: "I — Very fair, always burns",
  2: "II — Fair, usually burns",
  3: "III — Medium, sometimes burns",
  4: "IV — Olive, rarely burns",
  5: "V — Brown, very rarely burns",
  6: "VI — Deeply pigmented",
};

export function PersonSelector({
  people,
  selectedPersonId,
  onSelect,
  onCreate,
}: PersonSelectorProps) {
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [birthYear, setBirthYear] = useState("");
  const [fitz, setFitz] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await onCreate({
        display_name: name.trim(),
        birth_year: birthYear ? Number(birthYear) : null,
        skin_type_fitz: fitz ? Number(fitz) : null,
      });
      setName("");
      setBirthYear("");
      setFitz("");
      setShowForm(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create profile");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card person-bar">
      <div className="person-bar-row">
        <div className="person-pills" role="tablist" aria-label="Family members">
          {people.map((person) => {
            const active = person.id === selectedPersonId;
            return (
              <button
                key={person.id}
                type="button"
                role="tab"
                aria-selected={active}
                className={active ? "pill pill-active" : "pill"}
                onClick={() => onSelect(person.id)}
              >
                <span>{person.display_name}</span>
                {person.skin_type_fitz ? (
                  <span className="pill-meta">Fitz {person.skin_type_fitz}</span>
                ) : null}
              </button>
            );
          })}
          {people.length === 0 ? (
            <span className="muted">Add your first family profile to begin tracking.</span>
          ) : null}
        </div>
        <div className="btn-group">
          {selectedPersonId ? (
            <a
              href={`/api/v1/people/${selectedPersonId}/export.pdf`}
              className="btn btn-secondary"
              download
            >
              Annual Visit PDF
            </a>
          ) : null}
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setShowForm((prev) => !prev)}
          >
            {showForm ? "Cancel" : "+ Family Member"}
          </button>
        </div>
      </div>

      {showForm ? (
        <form className="inline-form" onSubmit={handleSubmit}>
          <div className="form-grid">
            <label>
              <span>Name</span>
              <input
                type="text"
                required
                maxLength={120}
                placeholder="e.g. Alex"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              <span>Birth Year (optional)</span>
              <input
                type="number"
                min={1900}
                max={2100}
                placeholder="1988"
                value={birthYear}
                onChange={(e) => setBirthYear(e.target.value)}
              />
            </label>
            <label>
              <span>Fitzpatrick Skin Type</span>
              <select value={fitz} onChange={(e) => setFitz(e.target.value)}>
                <option value="">Not specified</option>
                {Object.entries(FITZ_LABELS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {error ? <p className="error-text">{error}</p> : null}
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Save Profile"}
            </button>
          </div>
        </form>
      ) : null}
    </section>
  );
}
