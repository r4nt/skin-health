from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.config import get_settings
from app.security import PrivacyAndCloudflareMiddleware


def create_app() -> FastAPI:
    app = FastAPI(
        title="skin-health API",
        version="0.1.0",
        description="Self-hosted, privacy-first family skin-health tracking API.",
    )
    app.add_middleware(PrivacyAndCloudflareMiddleware)
    app.include_router(api_router)

    settings = get_settings()
    if settings.frontend_dist_dir:
        dist_path = Path(settings.frontend_dist_dir).expanduser().resolve()
        if dist_path.is_dir():
            assets_dir = dist_path / "assets"
            if assets_dir.is_dir():
                app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

            @app.get("/{full_path:path}", include_in_schema=False)
            def serve_spa(full_path: str) -> FileResponse:
                if full_path.startswith("api/"):
                    raise HTTPException(status_code=404, detail="Not found")
                candidate = (dist_path / full_path).resolve()
                if full_path and candidate.is_file() and candidate.is_relative_to(dist_path):
                    return FileResponse(candidate)
                return FileResponse(dist_path / "index.html")

    return app


app = create_app()
