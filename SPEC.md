# `skin-health` — Technical Specification

> **Safety & Privacy Notice:** All implementation work must comply with [.agents/rules/privacy.md](./.agents/rules/privacy.md). This project is strictly a private, self-hosted longitudinal tracking and clinical handoff tool—not a medical diagnostic device.

---

## 1. Purpose & Scope

`skin-health` is a self-hosted, privacy-first web application for multi-person family skin-health tracking. It combines:

1. **Longitudinal mole/spot tracking:** Structured multi-session photography of individual skin spots mapped to a per-person body diagram, with standardized capture alignment, visual change review, and periodic check-in reminders.
2. **Episodic symptom & rash logging:** Fast timeline logging for acute rashes, bites, hives, or flare-ups, capturing symptoms, suspected triggers, treatments tried with outcomes, and optional photos.
3. **Clinician handoff:** Clean, chronological PDF summaries designed for dermatology appointments.

Code is open-source (MIT); all personal health data, photos, databases, and exports remain strictly local/self-hosted and excluded from version control.

---

## 2. Technology Stack

| Layer | Choice | Notes |
| --- | --- | --- |
| **Backend API** | Python 3.12+ / FastAPI + Pydantic v2 | Managed with `uv`. Async HTTP endpoints, OpenAPI schema, clean service boundaries. |
| **ORM & Migrations** | SQLAlchemy 2.x + Alembic | Portable column types targeting **PostgreSQL** in self-hosted deployment and **SQLite** for zero-dependency local dev/testing. |
| **Frontend PWA** | TypeScript + Vite + React (lightweight PWA) | Managed with `pnpm`. Mobile-first responsive UI, Web App Manifest + service worker, pure `getUserMedia` + `<canvas>` capture. |
| **Local Storage** | Filesystem (`STORAGE_ROOT`, default `./data`) | Immutable `raw/` archive + rebuildable `derived/` cache. |
| **CV Pipeline (M2)** | Python + OpenCV (`opencv-contrib-python-headless`) | Synchronous capture QA, ArUco calibration card detection, homography/color normalization, ECC / LightGlue alignment, lesion metrics. |
| **Specialist Embeddings (M3, optional)** | Local pluggable runner (`google/medsiglip-448` or `google/derm-foundation`) | Longitudinal cosine drift + intra-person "ugly duckling" outlier z-scores. |
| **Frontier VLM (M3)** | Swappable provider interface (initial: `google-genai` SDK) | Configurable Gemini model ID, strict JSON schema output, egress-sanitized close-up crops only. |
| **PDF Export (M3)** | Python PDF generator (e.g., WeasyPrint or ReportLab) | Chronological spot and episode clinician handoff reports. |

### Deployment, Testing & Cloudflare Tunnel Ingress

Mobile browsers restrict `navigator.mediaDevices.getUserMedia()` and PWA Service Workers to **secure contexts** (`https://` or `http://localhost`). `skin-health` is designed to run behind a **Cloudflare Tunnel (`cloudflared`)** for both phone testing and live self-hosted use—providing trusted HTTPS with zero inbound firewall ports and zero self-signed cert warnings on mobile devices:

- **Testing / Dev setup (in dev container):**
  - **Database:** SQLite (`./data/skin_health_dev.sqlite3`) for interactive dev and temp-dir SQLite for `pytest` (no local Postgres daemon or Docker-in-Docker required inside the dev container).
  - **Single-port dev proxy:** FastAPI runs on `127.0.0.1:8000` and Vite runs on `0.0.0.0:5173` proxying `/api/*` -> `http://127.0.0.1:8000`. Pointing a dev Cloudflare Tunnel at port `5173` exposes the entire app on a single HTTPS origin.
  - **Tunnel host header support:** Vite reads `DEV_ALLOWED_HOSTS` (from `.env`, gitignored) so custom Cloudflare Tunnel hostnames pass Vite's host check cleanly.
- **Live self-hosted setup (Docker Compose on host):**
  - **Multi-stage `Dockerfile`:** Stage 1 builds `frontend/dist` (`pnpm`); Stage 2 runs Python/FastAPI (`uv`) as a non-root user, runs `alembic upgrade head`, and serves both `/api/v1/*` and the static PWA on a single port (`8000`).
  - **`docker-compose.yml` + `.env.example`:**
    - `db`: `postgres:17-alpine` with healthcheck and private data volume outside the repo.
    - `app`: binds to `127.0.0.1:${APP_PORT:-8000}:8000` (never plaintext `0.0.0.0`), reachable by host `cloudflared` at `http://127.0.0.1:8000` or containerized `cloudflared` at `http://app:8000`, mounting `${SKIN_HEALTH_DATA_DIR}:/data`.
    - `cloudflared` (optional `--profile tunnel` service): runs `cloudflare/cloudflared:latest` with `${CLOUDFLARE_TUNNEL_TOKEN}` from untracked `.env` so no hostnames or tokens are ever committed.
- **Cloudflare Tunnel privacy & hardening:**
  - **Zero CDN caching of PHI:** All `/api/*` endpoints (especially raw/derived photo endpoints) emit `Cache-Control: private, no-store` and `Cloudflare-CDN-Cache-Control: no-store`.
  - **Authentication gate:** Live deployments should place **Cloudflare Access** (Zero Trust email/passkey/IdP policy) in front of the tunnel. The backend supports optional `Cf-Access-Jwt-Assertion` verification (`CF_ACCESS_TEAM_DOMAIN` + `CF_ACCESS_AUD`) to fail closed when configured.
  - **Proxy headers:** Uvicorn honors `X-Forwarded-Proto` / `X-Forwarded-For` from the trusted tunnel hop.

---

## 3. Privacy, Storage & Safety Architecture

Detailed non-negotiable rules live in [.agents/rules/privacy.md](./.agents/rules/privacy.md). Architectural enforcement:

- **In-memory web capture:** The PWA opens the rear camera directly via `getUserMedia` (`facingMode: { ideal: "environment" }`), renders preview frames onto a `<video>`/`<canvas>`, captures the full-resolution frame to a JPEG `Blob` in memory, computes/checks integrity, and POSTs directly to the backend API. `<input type="file" capture>` is strictly forbidden.
- **Directory layout under `<STORAGE_ROOT>` (gitignored, default `./data`):**
  ```text
  <STORAGE_ROOT>/
  ├── raw/
  │   └── <person_id>/
  │       ├── <spot_id>/
  │       │   └── <capture_id>.jpg          # Immutable full-resolution original
  │       └── episodes/
  │           └── <episode_id>/
  │               └── <photo_id>.jpg        # Immutable episode photo
  └── derived/
      └── <person_id>/
          ├── <spot_id>/
          │   ├── thumbs/<capture_id>.jpg   # UI thumbnails
          │   ├── calibrated/<capture_id>.jpg
          │   ├── crops/<capture_id>.jpg    # Tight EXIF-stripped lesion crop
          │   └── aligned/<baseline_id>_<current_id>/
          │       ├── t0.jpg
          │       └── t1.jpg
          └── exports/                      # Re-generatable clinician PDFs
  ```
- **Immutability & integrity:** Raw files are written atomically (write temp -> fsync -> rename) with read-only permissions where appropriate, SHA-256 hashed, and never modified after creation. Every artifact in `derived/` can be deleted and regenerated from `raw/` + DB metadata.
- **Egress Sanitizer Gate:** Any call to an external VLM provider must pass through a single `EgressSanitizer` component that:
  1. Verifies `shot_type == "closeup"` and uses only the tight lesion crop.
  2. Re-encodes image bytes without EXIF/XMP/IPTC/GPS metadata.
  3. Strips all names/PII from structured metadata, sending only opaque UUIDs and numeric CV/embedding metrics.
- **Non-diagnostic framing:** Every AI output uses the bounded triage enum `retake_photo | no_visible_change | flag_for_dermatologist` and renders a persistent non-diagnostic disclaimer.

---

## 4. Core Workflows

### 4.1 Longitudinal Mole & Spot Tracking

1. **Family Profiles:** Switch between household members (`people`), storing display name, optional birth year, and Fitzpatrick skin type (`I`–`VI`).
2. **SVG Body Map:** Interactive per-person SVG body diagram with four views (`front`, `back`, `left`, `right`). Tapping places or selects a spot pin using normalized `(map_x, map_y)` coordinates in `[0.0, 1.0]`. Pins indicate spot status and check-in freshness.
3. **Standardized Two-Shot Capture:**
   - **`overview`**: Medium-distance body-region shot establishing anatomical context (never sent to external VLMs).
   - **`closeup`**: Macro shot of the lesion (ideally with the printable 10x10 mm ArUco + 18% gray calibration card adjacent to the spot).
4. **Live Onion-Skin Overlay:** When taking a follow-up shot for an existing spot, the viewfinder overlays the previous capture of the same `shot_type` (baseline or latest, toggleable) at ~30% opacity (user-adjustable 0%–70%) so the user can match framing, distance, and orientation live.
5. **A/B Flicker Comparison Viewer:** On a spot's timeline, select any two captures (`T0` baseline and `T1` follow-up) and rapidly toggle/flicker between them (tap toggle, hold-to-peek, or timed blink interval) to spot subtle size, border, or color shifts. Uses aligned crops from `derived/` when available (M2+) and falls back to normalized framing in M1.
6. **Check-in Reminders (3–6 Months):** Track last capture date per active spot against a configurable 3–6 month check-in cadence (default 90 or 180 days), surface due/overdue spots on the home dashboard, and provide `.ics` calendar export for lightweight family reminders without external push services.

### 4.2 Episodic Symptom & Rash Logging

- Quick-entry workflow for acute skin events (rashes, insect bites, contact dermatitis, eczema flare-ups, hives):
  - Fields: `person_id`, `started_at`, optional `resolved_at`, `body_region`, `symptoms`, `suspected_triggers`, structured `treatments_json` (name, dosage/application, started/ended dates, outcome/notes), and optional `photo_paths` captured via the same in-memory `getUserMedia` camera flow.
- Filterable timeline per person to spot recurring triggers or track which treatments worked.

### 4.3 Clinician Handoff (Milestone 3)

- One-click chronological PDF export for either:
  - **Single Spot Report:** Body-map location thumbnail, chronological aligned `closeup` images with dates and scale bars (`px_per_mm`), CV metric deltas, latest VLM `doctor_handoff_summary` (if run), user & prior dermatologist notes, and non-diagnostic disclaimer.
  - **Episode Timeline Report:** Chronological symptoms, triggers, treatments/outcomes, and dated episode photos.

---

## 5. Database Schema

Relational schema designed for **PostgreSQL** with **SQLite-compatible types** (`CHAR(36)` / portable UUID strings, ISO-8601 UTC `DateTime(timezone=True)`, standard `JSON` columns):

### `people`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID / VARCHAR(36)` | PK |
| `display_name` | `VARCHAR(120)` | NOT NULL |
| `birth_year` | `INTEGER` | NULLable (e.g., `1988`) |
| `skin_type_fitz` | `INTEGER` | NULLable, `1`–`6` (Fitzpatrick I–VI) |
| `created_at` | `TIMESTAMP WITH TZ` | NOT NULL, default UTC now |

### `spots`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID / VARCHAR(36)` | PK |
| `person_id` | `UUID / VARCHAR(36)` | FK -> `people.id` ON DELETE RESTRICT, indexed |
| `label` | `VARCHAR(120)` | NOT NULL (e.g., `"Left shoulder mole"`) |
| `body_side` | `VARCHAR(16)` | NOT NULL (`front` \| `back` \| `left` \| `right`) |
| `map_x` | `FLOAT` | NOT NULL, normalized `[0.0, 1.0]` |
| `map_y` | `FLOAT` | NOT NULL, normalized `[0.0, 1.0]` |
| `status` | `VARCHAR(32)` | NOT NULL, default `'active'` (`active` \| `monitoring` \| `resolved` \| `excised` \| `archived`) |
| `derm_notes` | `TEXT` | NULLable |
| `created_at` | `TIMESTAMP WITH TZ` | NOT NULL, default UTC now |

*(Note: Check-in reminder cadence defaults to 180 days / configurable 90–180 days; a nullable `check_in_interval_days` or app-level default can be added via migration if per-spot intervals are needed without changing core columns.)*

### `captures`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID / VARCHAR(36)` | PK |
| `spot_id` | `UUID / VARCHAR(36)` | FK -> `spots.id` ON DELETE RESTRICT, indexed |
| `captured_at` | `TIMESTAMP WITH TZ` | NOT NULL, indexed |
| `shot_type` | `VARCHAR(16)` | NOT NULL (`overview` \| `closeup`) |
| `raw_path` | `VARCHAR(512)` | NOT NULL, relative to `STORAGE_ROOT` (`raw/<person_id>/<spot_id>/<capture_id>.jpg`) |
| `sha256` | `CHAR(64)` | NOT NULL, hex SHA-256 of untouched raw file |
| `px_per_mm` | `FLOAT` | NULLable (populated by ArUco calibration in M2) |
| `quality_score` | `FLOAT` | NULLable (`0.0`–`1.0`, populated by QA gate in M2) |
| `cv_metrics_json` | `JSON` | NULLable (blur variance, glare ratio, lesion geometry & color metrics) |
| `user_notes` | `TEXT` | NULLable |

### `episodes`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID / VARCHAR(36)` | PK |
| `person_id` | `UUID / VARCHAR(36)` | FK -> `people.id` ON DELETE RESTRICT, indexed |
| `started_at` | `TIMESTAMP WITH TZ` | NOT NULL, indexed |
| `resolved_at` | `TIMESTAMP WITH TZ` | NULLable |
| `body_region` | `VARCHAR(120)` | NOT NULL |
| `symptoms` | `TEXT` | NOT NULL |
| `suspected_triggers` | `TEXT` | NULLable |
| `treatments_json` | `JSON` | NOT NULL, default `[]` — list of `{name, started_at?, ended_at?, dosage?, outcome?, notes?}` |
| `photo_paths` | `JSON` | NOT NULL, default `[]` — list of `{photo_id, raw_path, sha256, captured_at, caption?}` |

### `analysis_runs`
| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID / VARCHAR(36)` | PK |
| `spot_id` | `UUID / VARCHAR(36)` | FK -> `spots.id` ON DELETE RESTRICT, indexed |
| `baseline_capture_id` | `UUID / VARCHAR(36)` | FK -> `captures.id` ON DELETE RESTRICT |
| `current_capture_id` | `UUID / VARCHAR(36)` | FK -> `captures.id` ON DELETE RESTRICT |
| `model_id` | `VARCHAR(128)` | NOT NULL (e.g., configurable Gemini model ID) |
| `prompt_version` | `VARCHAR(64)` | NOT NULL (semantic version / hash of prompt template) |
| `tool_inputs_json` | `JSON` | NOT NULL (exact CV metrics, embedding scores, crop refs passed to the model) |
| `result_json` | `JSON` | NOT NULL (validated strict VLM response JSON) |
| `created_at` | `TIMESTAMP WITH TZ` | NOT NULL, default UTC now |

`analysis_runs` is append-only and versioned so future frontier models or updated prompts can re-analyze historical captures without touching raw originals or overwriting prior analyses.

---

## 6. Pluggable CV & Analysis Layer

Capture ingestion is decoupled from CV processing and inference behind typed Python interfaces (`Protocol` / ABCs) so components can be swapped or re-run independently.

### 6.1 Deterministic CV Tools (Python + OpenCV)

1. **Synchronous Upload Quality Gate (`QualityAssessor`):**
   - Runs immediately on `closeup` upload (M2):
     - **Blur check:** Laplacian variance on grayscale ROI.
     - **Specular glare ratio:** Fraction of near-saturated pixels within the lesion ROI.
   - Returns `{passed, quality_score, blur_variance, glare_ratio, issues[]}` so the capture UI can prompt an instant retake while the user still has the camera positioned.
2. **Printable Calibration Card & Detector (`CalibrationCard`):**
   - **Generator (M1):** Backend/frontend generates a print-ready **10×10 mm ArUco fiducial + 18% neutral gray patch** sheet (PDF/SVG at exact physical mm dimensions with a 50 mm verification ruler so users can verify 100% print scaling).
   - **Detector (M2):** OpenCV ArUco detector locates the 10×10 mm marker corners, computes `px_per_mm`, estimates a homography matrix for perspective/tilt correction, and samples the 18% neutral gray patch for white-balance color normalization.
3. **Cross-Session Image Alignment (`ImageAligner`, M2):**
   - Aligns `current_capture` (`T1`) to `baseline_capture` (`T0`) using OpenCV ECC (Enhanced Correlation Coefficient) or optional LightGlue keypoint matching.
   - Outputs pixel-aligned, EXIF-stripped `T0`/`T1` crops under `derived/` for both the PWA A/B flicker viewer and the VLM orchestrator.
4. **Lesion Segmentation Metrics (`LesionAnalyzer`, M2):**
   - Extracts deterministic metrics stored in `captures.cv_metrics_json`:
     - `major_axis_mm`
     - `area_mm2`
     - `border_compactness`
     - `asymmetry_index`
     - `cielab_delta_e` (vs. surrounding skin and/or vs. baseline capture)

### 6.2 Optional Local Specialist Embeddings (`EmbeddingProvider`, M3)

- Pluggable interface supporting local dermatology-tuned vision encoders such as `google/medsiglip-448` or `google/derm-foundation`.
- Computes:
  - **Longitudinal cosine embedding drift:** `1 - cosine_similarity(embed(T0), embed(T1))` for the same spot across time.
  - **Intra-person "ugly duckling" outlier z-score:** Distance of a spot's embedding from the centroid of that person's other active spots, normalized across their spot distribution.
- Embeddings are stored as rebuildable artifacts under `derived/` (or a derived index) and passed as numeric context into `tool_inputs_json`.

### 6.3 Frontier VLM Orchestrator (`VLMProvider`, M3)

- Swappable provider interface; default implementation uses the **Google GenAI SDK (`google-genai`)** targeting a configurable model ID (`VLM_MODEL_ID` env var).
- Invoked only through `EgressSanitizer` (EXIF/GPS stripped, tight aligned `T0`/`T1` close-up crops only, opaque UUIDs only).
- Receives aligned `T0`/`T1` crops + structured CV/embedding metrics JSON and validates responses against this strict JSON schema:

```json
{
  "capture_qa": {
    "comparable": true,
    "confounders": ["mild_lighting_shift"],
    "retake_reason": null
  },
  "grounded_deltas": {
    "diameter_change_mm": 0.4,
    "area_change_pct": 8.2,
    "embedding_drift_score": 0.14,
    "visual_confirmation_of_cv_metrics": "Measured slight expansion aligns visually with upper-right border; framing and focus are comparable."
  },
  "abcde_diff": {
    "asymmetry_changed": false,
    "border_changed": true,
    "color_changed": false,
    "diameter_changed": false,
    "surface_evolution": ["none_observed"],
    "evidence_notes": "Subtle irregularity along the superior border compared to baseline."
  },
  "review_priority": "flag_for_dermatologist",
  "doctor_handoff_summary": "Compared to baseline, the tracked lesion shows a subtle border change with ~0.4 mm measured major-axis increase under comparable capture conditions. Recommend in-person dermatologic evaluation."
}
```

- `review_priority` is strictly constrained to `"retake_photo" | "no_visible_change" | "flag_for_dermatologist"`.
- System prompt enforces the non-diagnostic guardrail (no malignancy diagnoses, no "all-clear" overriding clinical care).

---

## 7. API Surface (Overview)

Base prefix: `/api/v1`

- **Health:** `GET /api/v1/health`
- **People:** `GET/POST /api/v1/people`, `GET/PATCH /api/v1/people/{person_id}`
- **Spots:** `GET/POST /api/v1/people/{person_id}/spots`, `GET/PATCH /api/v1/spots/{spot_id}`, `GET /api/v1/reminders/due` (+ `.ics` export)
- **Captures:**
  - `GET /api/v1/spots/{spot_id}/captures`
  - `POST /api/v1/spots/{spot_id}/captures` (multipart upload of in-memory JPEG blob + `shot_type`, `captured_at`, `user_notes`; verifies/returns `sha256`, writes immutable `raw/` file, generates thumbnail in `derived/`)
  - `GET /api/v1/captures/{capture_id}/image?variant=raw|thumb|aligned` (serves image with `Cache-Control: private, no-store` or private caching headers)
- **Episodes:** `GET/POST /api/v1/people/{person_id}/episodes`, `GET/PATCH /api/v1/episodes/{episode_id}`, `POST /api/v1/episodes/{episode_id}/photos`, `GET /api/v1/episodes/{episode_id}/photos/{photo_id}`
- **Calibration Card:** `GET /api/v1/calibration-card.svg` (printable 10×10 mm ArUco + 18% neutral gray sheet with 50 mm verification ruler)
- **Analysis Runs (M3):** `POST /api/v1/spots/{spot_id}/analysis-runs`, `GET /api/v1/spots/{spot_id}/analysis-runs`
- **Clinician Exports (M3):** `GET /api/v1/spots/{spot_id}/export.pdf`, `GET /api/v1/episodes/{episode_id}/export.pdf`

---

## 8. Staged Milestones

### Milestone 1 — Core Self-Hosted Tracking MVP & PWA
- FastAPI backend with SQLAlchemy 2.x + Alembic schema (`people`, `spots`, `captures`, `episodes`, `analysis_runs`), `Cache-Control: private, no-store` + `Cloudflare-CDN-Cache-Control: no-store` headers on API/media responses, and optional Cloudflare Access JWT verification.
- Atomic, immutable local `raw/` storage with SHA-256 verification and rebuildable `derived/` thumbnails.
- Mobile-first TypeScript/Vite PWA:
  - Family profile management.
  - Per-person 4-side SVG body map (`front`/`back`/`left`/`right`) with normalized `(x, y)` pins and check-in due indicators (3–6 month cadence + `.ics` export).
  - Pure `getUserMedia` -> `<canvas>` two-shot capture (`overview` + `closeup`) with live **onion-skin overlay** (~30% adjustable opacity of previous shot).
  - Spot timeline with **A/B flicker comparison** toggle.
  - Fast episodic rash/symptom/treatment logger with optional in-app `getUserMedia` photos.
  - Printable **10×10 mm ArUco + 18% neutral gray calibration card** page/SVG.
- Dev & live deployment scaffolding: single-port Vite dev proxy (`5173 -> 8000`) with `DEV_ALLOWED_HOSTS` for dev Cloudflare Tunnel testing, plus multi-stage `Dockerfile`, `docker-compose.yml` (`db` + `app` + optional `--profile tunnel` `cloudflared` service), and `.env.example`.
- Automated backend tests (pytest) and frontend typecheck/build verification.

### Milestone 2 — Deterministic OpenCV Pipeline & Mobile Focus Evaluation
- Synchronous upload QA gate (Laplacian blur + specular glare ratio) with instant retake UX.
- OpenCV ArUco marker detection (`px_per_mm`), homography tilt correction, and 18% neutral gray white-balance normalization.
- Cross-session `T0`/`T1` alignment (OpenCV ECC; evaluate LightGlue) feeding aligned crops to the A/B flicker viewer.
- Lesion segmentation & deterministic geometric/CIELAB metrics (`cv_metrics_json`).
- Real-device evaluation of mobile browser macro focus/zoom via `getUserMedia` capabilities (`focusMode`, `zoom`, `torch`) to decide whether a thin Kotlin CameraX capture-only APK (memory/`filesDir` -> TLS upload -> SHA-256-verified delete) is warranted.

### Milestone 3 — Pluggable Frontier VLM, Clinician PDF & Specialist Embeddings
- `EgressSanitizer` + pluggable `VLMProvider` (Google GenAI SDK, configurable Gemini model ID) persisting versioned `analysis_runs` with strict JSON schema validation and non-diagnostic UI rendering.
- One-click chronological dermatologist PDF export for spots and episodes.
- Optional local specialist embedding worker (`google/medsiglip-448` or `google/derm-foundation`) computing longitudinal cosine drift and intra-person "ugly duckling" outlier z-scores.
