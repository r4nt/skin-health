# Local Specialist Embedding Sidecar (`services/embedder`)

Optional local inference service for dermatology-tuned vision embeddings such as `google/medsiglip-448`.

- Runs strictly on the private internal Docker network (no host ports exposed).
- Receives EXIF-stripped tight close-up crops from `app`, computes L2-normalized embeddings in memory, and writes zero images to disk.

## Enabling with Docker Compose

1. Accept the model license on Hugging Face (if using a gated model like `google/medsiglip-448`) and set `HF_TOKEN` in your untracked live `.env`.
2. Set in your live `.env`:
   ```env
   EMBEDDING_PROVIDER=http_local
   EMBEDDING_MODEL_ID=google/medsiglip-448
   EMBEDDING_ENDPOINT_URL=http://embedder:8080/embed
   HF_TOKEN=hf_...
   ```
3. Start Compose with the `embedder` profile:
   ```bash
   docker compose --env-file /srv/skin-health/.env --profile tunnel --profile embedder up -d --build
   ```
