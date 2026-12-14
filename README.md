# skin-health

An open-source, self-hosted application for private, multi-person family skin-health tracking (longitudinal mole/spot tracking + episodic rash/treatment logging).

> **Non-diagnostic notice:** `skin-health` is a personal tracking and clinician handoff aid—never a medical diagnosis or a substitute for exams by a board-certified dermatologist.

## Privacy & Data Boundary

- **Code:** Public and MIT-licensed.
- **Data & Storage:** Strictly private. No personal health information (PHI), family names, photos, databases, exports, secrets, or deployment credentials should ever be committed to this repository. Keep all storage and configuration in private volumes or untracked `.env` files excluded via `.gitignore`.
- See [SPEC.md](./SPEC.md) for architecture and [.agents/rules/privacy.md](./.agents/rules/privacy.md) for mandatory privacy/safety rules.

## Quickstart — Local Dev & Testing (Dev Container)

Requires `uv`, `python3` (3.12+), `node`, and `pnpm`. Uses SQLite (`./data/skin_health_dev.sqlite3`) in-container so no external PostgreSQL daemon is needed during development.

```bash
cp .env.example .env
# Optional: if exposing port 5173 via a dev Cloudflare Tunnel for mobile camera testing,
# set DEV_ALLOWED_HOSTS=your-dev-hostname.example.com in .env

# Run FastAPI (127.0.0.1:8000) + Vite PWA proxy (0.0.0.0:5173)
./scripts/dev.sh
```

Run automated tests and checks:

```bash
# Backend unit/API/CV/storage/migration tests + coverage + lint
cd backend && uv run pytest --cov=app --cov-report=term && uv run ruff check app tests migrations

# Frontend Vitest coverage + typecheck + production bundle
cd frontend && pnpm test:coverage && pnpm build

# Verify immutable raw/ SHA-256 archive integrity or rebuild derived/ cache
./scripts/verify-archive.sh
./scripts/rebuild-derived.sh --purge
```

## Live Self-Hosted Setup (Docker Compose + Cloudflare Tunnel)

1. Copy `.env.example` to an untracked `.env` outside your dev checkout (e.g. `/srv/skin-health/.env`) and set:
   - `POSTGRES_PASSWORD` (strong random secret)
   - `SKIN_HEALTH_DATA_DIR` (host path outside the repo for immutable `raw/` and rebuildable `derived/`)
   - `CLOUDFLARE_TUNNEL_TOKEN` (if running the bundled `cloudflared` profile)
   - `CF_ACCESS_TEAM_DOMAIN` & `CF_ACCESS_AUD` (recommended: put a family-only **Cloudflare Access** Zero Trust policy in front of your tunnel so the app fails closed on unauthenticated requests)
   - Optional: `GEMINI_API_KEY` + `VLM_MODEL_ID` for frontier VLM longitudinal diffs (or `VLM_PROVIDER=local_stub` for offline CV-only diffs), and see [services/embedder/README.md](./services/embedder/README.md) for the optional local `google/medsiglip-448` sidecar (`--profile embedder`).
2. Start the stack:
   ```bash
   # Using an existing host/shared cloudflared targeting http://127.0.0.1:8000:
   docker compose --env-file /srv/skin-health/.env up -d --build

   # Or with the bundled cloudflared container targeting http://app:8000:
   docker compose --env-file /srv/skin-health/.env --profile tunnel up -d --build
   ```

All `/api/*` endpoints (including raw and thumbnail images) emit `Cache-Control: private, no-store` and `Cloudflare-CDN-Cache-Control: no-store` so Cloudflare never caches family photos at the edge.

## License

MIT — see [LICENSE](./LICENSE).
