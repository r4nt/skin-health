from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite:///../data/skin_health_dev.sqlite3",
        alias="DATABASE_URL",
    )
    storage_root: Path = Field(default=Path("../data"), alias="STORAGE_ROOT")
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, alias="MAX_UPLOAD_BYTES")
    default_checkin_days: int = Field(default=180, alias="DEFAULT_CHECKIN_DAYS")
    frontend_dist_dir: str = Field(default="", alias="FRONTEND_DIST_DIR")

    # Optional Cloudflare Access JWT verification (fail-closed when both set)
    cf_access_team_domain: str = Field(default="", alias="CF_ACCESS_TEAM_DOMAIN")
    cf_access_aud: str = Field(default="", alias="CF_ACCESS_AUD")

    # Pluggable Milestone 3 VLM & specialist embedding configuration (strictly opt-in)
    vlm_provider: str = Field(default="gemini", alias="VLM_PROVIDER")
    vlm_model_id: str = Field(default="gemini-2.5-pro", alias="VLM_MODEL_ID")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    embedding_provider: str = Field(default="local_cv", alias="EMBEDDING_PROVIDER")
    embedding_model_id: str = Field(default="local-lab-texture-v1", alias="EMBEDDING_MODEL_ID")
    embedding_endpoint_url: str = Field(default="", alias="EMBEDDING_ENDPOINT_URL")

    @property
    def resolved_storage_root(self) -> Path:
        return self.storage_root.expanduser().resolve()

    @property
    def cf_access_enabled(self) -> bool:
        return bool(self.cf_access_team_domain.strip() and self.cf_access_aud.strip())

    @property
    def vlm_configured(self) -> bool:
        provider = self.vlm_provider.strip().lower()
        if provider == "local_stub":
            return True
        if provider == "gemini":
            return bool(self.gemini_api_key.strip())
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
