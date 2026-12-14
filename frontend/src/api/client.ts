import type {
  AlignedPair,
  AnalysisRun,
  BodySide,
  Capture,
  DueReminder,
  Episode,
  HealthStatus,
  Person,
  QualityCheckResponse,
  ShotType,
  Spot,
  SpotEmbeddingDrift,
  SpotStatus,
  TreatmentItem,
} from "./types";

const BASE = "/api/v1";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    credentials: "same-origin",
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const parsed = (await res.json()) as { detail?: string };
      if (parsed.detail) {
        detail = parsed.detail;
      }
    } catch {
      // Ignore JSON parse errors on non-JSON error responses
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function sha256Hex(blob: Blob): Promise<string | null> {
  if (!globalThis.crypto?.subtle) {
    return null;
  }
  const buffer = await blob.arrayBuffer();
  const digest = await globalThis.crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export const api = {
  getHealth: () => requestJson<HealthStatus>("/health"),

  listPeople: () => requestJson<Person[]>("/people"),

  createPerson: (body: {
    display_name: string;
    birth_year?: number | null;
    skin_type_fitz?: number | null;
  }) => requestJson<Person>("/people", { method: "POST", body: JSON.stringify(body) }),

  updatePerson: (
    personId: string,
    body: Partial<{
      display_name: string;
      birth_year: number | null;
      skin_type_fitz: number | null;
    }>,
  ) => requestJson<Person>(`/people/${personId}`, { method: "PATCH", body: JSON.stringify(body) }),

  listSpots: (personId: string) => requestJson<Spot[]>(`/people/${personId}/spots`),

  createSpot: (
    personId: string,
    body: {
      label: string;
      body_side: BodySide;
      map_x: number;
      map_y: number;
      status?: SpotStatus;
      derm_notes?: string | null;
    },
  ) =>
    requestJson<Spot>(`/people/${personId}/spots`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateSpot: (
    spotId: string,
    body: Partial<{
      label: string;
      body_side: BodySide;
      map_x: number;
      map_y: number;
      status: SpotStatus;
      derm_notes: string | null;
    }>,
  ) =>
    requestJson<Spot>(`/spots/${spotId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  listCaptures: (spotId: string, includeArchived = false) =>
    requestJson<Capture[]>(
      `/spots/${spotId}/captures${includeArchived ? "?include_archived=true" : ""}`,
    ),

  updateCapture: (
    captureId: string,
    body: Partial<{ user_notes: string | null; is_archived: boolean }>,
  ) =>
    requestJson<Capture>(`/captures/${captureId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  uploadCapture: async (
    spotId: string,
    blob: Blob,
    shotType: ShotType,
    userNotes?: string,
  ): Promise<Capture> => {
    const form = new FormData();
    form.append("file", blob, `${shotType}.jpg`);
    form.append("shot_type", shotType);
    if (userNotes?.trim()) {
      form.append("user_notes", userNotes.trim());
    }
    const digest = await sha256Hex(blob);
    if (digest) {
      form.append("client_sha256", digest);
    }
    return requestJson<Capture>(`/spots/${spotId}/captures`, {
      method: "POST",
      body: form,
    });
  },

  qualityCheck: async (blob: Blob): Promise<QualityCheckResponse> => {
    const form = new FormData();
    form.append("file", blob, "preview.jpg");
    return requestJson<QualityCheckResponse>("/cv/quality-check", {
      method: "POST",
      body: form,
    });
  },

  reprocessCaptureCv: (captureId: string) =>
    requestJson<Capture>(`/captures/${captureId}/reprocess-cv`, {
      method: "POST",
    }),

  alignCaptures: (
    spotId: string,
    baselineId: string,
    currentId: string,
    force = false,
  ) => {
    const params = new URLSearchParams({
      baseline_id: baselineId,
      current_id: currentId,
      force: String(force),
    });
    return requestJson<AlignedPair>(`/spots/${spotId}/align?${params.toString()}`);
  },

  listAnalysisRuns: (spotId: string) =>
    requestJson<AnalysisRun[]>(`/spots/${spotId}/analysis-runs`),

  runAnalysis: (spotId: string, baselineCaptureId: string, currentCaptureId: string) =>
    requestJson<AnalysisRun>(`/spots/${spotId}/analysis-runs`, {
      method: "POST",
      body: JSON.stringify({
        baseline_capture_id: baselineCaptureId,
        current_capture_id: currentCaptureId,
      }),
    }),

  getEmbeddingDrift: (spotId: string, baselineId: string, currentId: string) => {
    const params = new URLSearchParams({
      baseline_id: baselineId,
      current_id: currentId,
    });
    return requestJson<SpotEmbeddingDrift>(`/spots/${spotId}/embedding-drift?${params.toString()}`);
  },

  listEpisodes: (personId: string) => requestJson<Episode[]>(`/people/${personId}/episodes`),

  createEpisode: (
    personId: string,
    body: {
      body_region: string;
      symptoms: string;
      suspected_triggers?: string | null;
      treatments_json: TreatmentItem[];
      started_at?: string;
    },
  ) =>
    requestJson<Episode>(`/people/${personId}/episodes`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateEpisode: (
    episodeId: string,
    body: Partial<{
      resolved_at: string | null;
      symptoms: string;
      suspected_triggers: string | null;
      treatments_json: TreatmentItem[];
    }>,
  ) =>
    requestJson<Episode>(`/episodes/${episodeId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  uploadEpisodePhoto: async (
    episodeId: string,
    blob: Blob,
    caption?: string,
  ): Promise<Episode> => {
    const form = new FormData();
    form.append("file", blob, "episode.jpg");
    if (caption?.trim()) {
      form.append("caption", caption.trim());
    }
    const digest = await sha256Hex(blob);
    if (digest) {
      form.append("client_sha256", digest);
    }
    return requestJson<Episode>(`/episodes/${episodeId}/photos`, {
      method: "POST",
      body: form,
    });
  },

  listDueReminders: (days: number, personId?: string) => {
    const params = new URLSearchParams({ days: String(days) });
    if (personId) {
      params.set("person_id", personId);
    }
    return requestJson<DueReminder[]>(`/reminders/due?${params.toString()}`);
  },
};
