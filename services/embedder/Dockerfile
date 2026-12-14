FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/huggingface

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /usr/local/bin/uv
COPY pyproject.toml ./
RUN uv pip install --system --no-cache .
COPY app.py ./

RUN useradd --create-home --uid 10002 embeduser \
    && mkdir -p /cache/huggingface \
    && chown -R embeduser:embeduser /app /cache

USER embeduser
EXPOSE 8080

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
