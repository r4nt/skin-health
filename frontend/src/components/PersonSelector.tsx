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
  onUpdate?: (
    personId: string,
    payload: {
      display_name: string;
      birth_year: number | null;
      skin_type_fitz: number | null;
    },
  ) => Promise<void>;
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
  onUpdate,
}: PersonSelectorProps) {
  const [formMode, setFormMode] = useState<"closed" | "create" | "edit">("closed");
  const [name, setName] = useState("");
  const [birthYear, setBirthYear] = useState("");
  const [fitz, setFitz] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedPerson = people.find((p) => p.id === selectedPersonId) ?? null;

  function openCreate() {
    if (formMode === "create") {
      setFormMode("closed");
      return;
    }
    setName("");
    setBirthYear("");
    setFitz("");
    setError(null);
    setFormMode("create");
  }

  function openEdit() {
    if (!selectedPerson) return;
    if (formMode === "edit") {
      setFormMode("closed");
      return;
    }
    setName(selectedPerson.display_name);
    setBirthYear(selectedPerson.birth_year ? String(selectedPerson.birth_year) : "");
    setFitz(selectedPerson.skin_type_fitz ? String(selectedPerson.skin_type_fitz) : "");
    setError(null);
    setFormMode("edit");
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true);
    setError(null);
    const payload = {
      display_name: name.trim(),
      birth_year: birthYear ? Number(birthYear) : null,
      skin_type_fitz: fitz ? Number(fitz) : null,
    };
    try {
      if (formMode === "edit" && selectedPerson && onUpdate) {
        await onUpdate(selectedPerson.id, payload);
      } else {
        await onCreate(payload);
      }
      setName("");
      setBirthYear("");
      setFitz("");
      setFormMode("closed");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save profile");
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
                onClick={() => {
                  setFormMode("closed");
                  onSelect(person.id);
                }}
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
          {selectedPerson && onUpdate ? (
            <button type="button" className="btn btn-secondary" onClick={openEdit}>
              {formMode === "edit" ? "Cancel Edit" : "Edit Profile"}
            </button>
          ) : null}
          {selectedPersonId ? (
            <a
              href={`/api/v1/people/${selectedPersonId}/export.pdf`}
              className="btn btn-secondary"
              download
            >
              Annual Visit PDF
            </a>
          ) : null}
          <button type="button" className="btn btn-secondary" onClick={openCreate}>
            {formMode === "create" ? "Cancel" : "+ Family Member"}
          </button>
        </div>
      </div>

      {formMode !== "closed" ? (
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
              {saving
                ? "Saving..."
                : formMode === "edit"
                  ? "Update Profile"
                  : "Save Profile"}
            </button>
          </div>
        </form>
      ) : null}
    </section>
  );
}
