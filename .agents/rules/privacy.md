---
trigger: always_on
description: Strict privacy, local-storage immutability, API egress sanitization, and non-diagnostic safety guardrails for the skin-health project.
---

# Privacy & Safety Rules (`skin-health`)

These rules are mandatory for all code, prompts, UI copy, tests, and documentation in this repository.

## 1. Zero Consumer Photo-Cloud Leakage

- **Never** use Android `MediaStore`, `DCIM/`, `Pictures/`, or browser `<input type="file" capture>` (which invokes the system camera and can silently sync sensitive photos to Google Photos, iCloud, or OEM cloud galleries).
- **Web PWA captures** must stay strictly in JavaScript memory:
  - Acquire frames via `navigator.mediaDevices.getUserMedia(...)` -> render to an in-memory `<canvas>` -> encode as a `Blob` -> upload directly to the self-hosted backend over HTTPS/TLS -> release object URLs and canvas buffers immediately.
  - Never trigger browser downloads or gallery saves of raw capture images.
  - Do not offer file-picker fallbacks that encourage taking photos with the OS camera app.
- **Future Android CameraX wrapper (if built in Milestone 2+):**
  - Capture exclusively to memory or app-private `context.filesDir` (never external/shared storage).
  - Upload directly to the self-hosted server over TLS.
  - Delete the local file immediately after verifying the server-returned SHA-256 digest matches the local digest.

## 2. Immutable Raw Archive vs. Rebuildable Derived Artifacts

- Store untouched, full-resolution original captures in an encrypted/local storage directory outside version control:
  - Spot captures: `<STORAGE_ROOT>/raw/<person_id>/<spot_id>/<capture_id>.jpg`
  - Episode photos: `<STORAGE_ROOT>/raw/<person_id>/episodes/<episode_id>/<photo_id>.jpg`
- Files under `raw/` are **write-once and immutable**: never overwrite, re-encode, crop, annotate, or mutate them in place.
- Compute and persist a SHA-256 checksum on upload before acknowledging receipt.
- Store all crops, thumbnails, color-normalized images, homography-warped frames, aligned `T0`/`T1` pairs, segmentation masks, and temporary exports in a separate, fully rebuildable `<STORAGE_ROOT>/derived/` directory.

## 3. API Egress Sanitization

Before sending **any** data to an external VLM API or third-party inference service:

1. **Strip all metadata:** Re-encode outgoing crops cleanly so zero EXIF, XMP, IPTC, device serial, timestamp, or GPS metadata leaves the local host.
2. **Tight lesion crops only:** Transmit **only** tight close-up lesion crops (`closeup`). Never send `overview` orientation shots, full-body photos, faces, birthmarks/tattoos outside the lesion ROI, or identifiable backgrounds.
3. **Opaque identifiers only:** Pass opaque UUIDs (`spot_id`, `capture_id`)—never personal names, birth years, email addresses, or free-text notes containing identifying PII.
4. **Explicit opt-in:** External VLM calls must only run when explicitly configured and triggered; never silently upload images in the background.

## 4. Non-Diagnostic Guardrail

- All LLM/VLM prompts, structured output schemas, API responses, UI labels, and PDF exports must strictly frame AI output as **comparative change detection and capture quality assurance**—never medical diagnosis.
- Allowed review priority values are strictly:
  - `retake_photo`
  - `no_visible_change`
  - `flag_for_dermatologist`
- Never state or imply that a lesion is benign, malignant, cancerous, safe, or "all-clear", and never present AI results as a substitute for routine clinical dermatology exams.
- Every AI summary view and clinician handoff PDF must include a prominent non-diagnostic disclaimer.

## 5. Public Code / Private Data Boundary

- This repository is public and MIT-licensed; all health data is strictly private.
- Never commit personal health information (PHI), real family names, real clinical photos, SQLite databases, backups, PDF exports, `.env` files, TLS private keys, or API credentials.
- Default all local storage (`STORAGE_ROOT=./data`) and dev databases to paths already excluded by `.gitignore`.
- Automated tests must use synthetic images (e.g., generated solid/pattern canvases) and fictitious placeholder names only.
