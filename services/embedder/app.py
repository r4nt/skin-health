"""Optional local specialist vision embedding sidecar (e.g., google/medsiglip-448).

Runs strictly on the private internal Docker network; processes EXIF-stripped tight
lesion crops purely in memory and never writes images to disk.
"""

import base64
from functools import lru_cache
from io import BytesIO
import os

from fastapi import FastAPI, HTTPException
import numpy as np
from PIL import Image
from pydantic import BaseModel, Field

DEFAULT_MODEL_ID = os.environ.get("EMBEDDER_MODEL_ID", "google/medsiglip-448")
HF_TOKEN = os.environ.get("HF_TOKEN") or None

app = FastAPI(title="skin-health local specialist embedder", version="0.1.0")


class EmbedRequest(BaseModel):
    image_jpeg_b64: str = Field(min_length=16)
    model_id: str | None = None


class EmbedResponse(BaseModel):
    model_id: str
    dim: int
    embedding: list[float]


@lru_cache(maxsize=1)
def _load_model(model_id: str):
    import torch
    from transformers import AutoModel, AutoProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(model_id, token=HF_TOKEN)
    model = AutoModel.from_pretrained(model_id, token=HF_TOKEN)
    model.eval()
    model.to(device)
    return processor, model, device


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model_id": DEFAULT_MODEL_ID}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    import torch

    target_model = (req.model_id or DEFAULT_MODEL_ID).strip() or DEFAULT_MODEL_ID
    try:
        raw = base64.b64decode(req.image_jpeg_b64, validate=True)
        with Image.open(BytesIO(raw)) as img:
            rgb = img.convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid base64 JPEG crop: {exc}") from exc

    processor, model, device = _load_model(target_model)
    inputs = processor(images=rgb, return_tensors="pt")
    pixel_values = inputs["pixel_values"].to(device)

    with torch.no_grad():
        if hasattr(model, "get_image_features"):
            feats = model.get_image_features(pixel_values=pixel_values)
        else:
            outputs = model(pixel_values=pixel_values)
            feats = outputs.pooler_output

    vec = feats[0].detach().float().cpu().numpy()
    norm = float(np.linalg.norm(vec))
    if norm > 1e-12:
        vec = vec / norm

    return EmbedResponse(
        model_id=target_model,
        dim=int(vec.shape[0]),
        embedding=[round(float(x), 6) for x in vec.tolist()],
    )
