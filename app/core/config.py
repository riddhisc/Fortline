from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./nexus.db"
    api_key: str = "nexus-demo-key"
    demo_mode: bool = True
    llm_provider: str = "fake"
    llm_api_key: str = ""
    llm_model: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    sync_backoff_seconds: float = 0.4
    sync_timeout_seconds: float = 1.0
    max_upload_bytes: int = 5_000_000
    app_name: str = "NEXUS AI"
    jwt_secret_key: str = "change-me-in-development-secret-key-32"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    enable_simulator: bool = True
    bootstrap_admin_email: str = "admin@nexus.local"
    bootstrap_admin_password: str = "nexus-admin"
    max_upload_mb: int = 10
    max_pages: int = 20
    max_image_pixels: int = 40_000_000
    document_storage_path: str = "./storage/documents"
    worker_lock_seconds: int = 300
    worker_poll_seconds: float = 1.0
    worker_stage_timeout_seconds: int = 120

    # Portline Parent System Integration
    portline_base_url: str = "http://localhost:8080"
    portline_api_key: str = "portline-dev-key"  # What Fortline presents to Portline
    portline_inbound_api_key: str = "portline-dev-key"  # What Portline presents to Fortline
    portline_to_fortline_secret: str = "secret-portline-to-fortline-webhook-32b"
    fortline_to_portline_secret: str = "secret-fortline-to-portline-webhook-32b"
    fortline_public_url: str = "http://localhost:8000"
    enable_portline_worker: bool = False
    outbox_poll_interval_seconds: float = 2.0
    poll_repair_interval_seconds: float = 60.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
