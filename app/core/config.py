from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./nexus.db"
    app_env: str = "development"
    api_key: str = "nexus-demo-key"
    demo_mode: bool = True
    llm_provider: str = "fake"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 20.0
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    sync_backoff_seconds: float = 0.4
    sync_timeout_seconds: float = 1.0
    max_upload_bytes: int = 5_000_000
    app_name: str = "MARITERA"
    jwt_secret_key: str = "change-me-in-development-secret-key-32"
    jwt_algorithm: str = "HS256"
    # Rotation: tokens signed with the previous key stay valid until they expire. Remove afterwards.
    jwt_secret_key_previous: str = ""
    portline_to_fortline_secret_previous: str = ""
    hmac_require_v2: bool = False
    min_password_length: int = 10
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    # Refresh-token hardening (see docs/AUTH_HARDENING.md). The cookie is set in addition to the
    # JSON body tokens, so existing clients keep working until the SPA switches over.
    refresh_cookie_name: str = "maritera_refresh"
    refresh_cookie_samesite: str = "lax"  # "none" only for a cross-site SPA; requires Secure
    refresh_cookie_secure: bool | None = None  # None: secure in production
    auth_allow_legacy_refresh: bool = True  # accept pre-rotation refresh tokens once, then upgrade them
    auth_refresh_reuse_grace_seconds: int = 10
    enable_simulator: bool = True
    bootstrap_admin_email: str = "admin@nexus.local"
    bootstrap_admin_password: str = "nexus-admin"
    bootstrap_viewer_email: str = "viewer@nexus.local"
    bootstrap_viewer_password: str = "nexus-viewer"
    # "View demo" sign-in: lets visitors in as a dedicated low-privilege user, with no password to share.
    demo_login_enabled: bool = False
    demo_login_email: str = "demo@fortline.local"
    demo_login_role: str = "analyst"  # "analyst" (can try everything non-admin) or "viewer" (read-only)
    max_upload_mb: int = 10
    # Malware scanning of uploads: "none" or "clamav" (a reachable clamd). Fails closed when enabled.
    malware_scanner: str = "none"
    clamav_host: str = "localhost"
    clamav_port: int = 3310
    clamav_timeout_seconds: float = 15.0
    # Rate limiting (see docs/RATE_LIMITING.md). None means: on in production, off elsewhere.
    rate_limit_enabled: bool | None = None
    # Optional shared counters (redis:// or rediss://). Needed to rate limit correctly with more than one API instance.
    rate_limit_redis_url: str = ""
    rate_limit_redis_timeout_seconds: float = 0.25
    # Header that carries the real visitor IP. Render's edge (Cloudflare) sets CF-Connecting-IP and a visitor cannot
    # override it. X-Forwarded-For is deliberately not used: Render appends to whatever the visitor sent.
    client_ip_header: str = "cf-connecting-ip"
    # Optional shared limiter (the Gatekeeper service). Empty means: use only the built-in limiter.
    gatekeeper_url: str = ""
    gatekeeper_api_key: str = ""
    gatekeeper_timeout_seconds: float = 0.8
    max_pages: int = 20
    max_image_pixels: int = 40_000_000
    document_storage_path: str = "./storage/documents"
    document_storage_backend: str = "local"
    document_storage_bucket: str = ""
    document_storage_endpoint: str = ""
    document_storage_region: str = "auto"
    document_storage_access_key: str = ""
    document_storage_secret_key: str = ""
    document_storage_sse: str = "AES256"  # "none" for providers that reject SSE headers; or "aws:kms"
    worker_lock_seconds: int = 300
    worker_poll_seconds: float = 1.0
    worker_stage_timeout_seconds: int = 120

    # Portline Parent System Integration
    portline_base_url: str = "http://localhost:8080"
    portline_api_key: str = ""  # What Fortline presents to Portline
    portline_inbound_api_key: str = ""  # What Portline presents to Fortline
    portline_to_fortline_secret: str = ""
    fortline_to_portline_secret: str = ""
    fortline_public_url: str = "http://localhost:8000"
    enable_portline_worker: bool = False
    run_workers_in_process: bool = False

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if isinstance(value, str) and value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env.lower() == "production":
            required = {
                "JWT_SECRET_KEY": self.jwt_secret_key,
                "API_KEY": self.api_key,
                "PORTLINE_INBOUND_API_KEY": self.portline_inbound_api_key,
                "PORTLINE_TO_FORTLINE_SECRET": self.portline_to_fortline_secret,
                "FORTLINE_TO_PORTLINE_SECRET": self.fortline_to_portline_secret,
                "BOOTSTRAP_ADMIN_PASSWORD": self.bootstrap_admin_password,
                "BOOTSTRAP_VIEWER_PASSWORD": self.bootstrap_viewer_password,
            }
            invalid = [name for name, value in required.items() if not value or value.startswith(("change-me", "nexus-demo", "nexus-admin", "nexus-viewer"))]
            if invalid:
                raise ValueError(f"Production secrets must be non-empty and non-default: {', '.join(invalid)}")
            unsafe_flags = []
            if self.demo_mode:
                unsafe_flags.append("DEMO_MODE")
            if self.enable_simulator:
                unsafe_flags.append("ENABLE_SIMULATOR")
            if self.demo_login_enabled:
                unsafe_flags.append("DEMO_LOGIN_ENABLED")
            if self.database_url.startswith("sqlite"):
                unsafe_flags.append("DATABASE_URL(SQLite)")
            if self.document_storage_path.replace("\\", "/").startswith("/tmp/"):
                unsafe_flags.append("DOCUMENT_STORAGE_PATH(/tmp)")
            if self.document_storage_backend.lower() != "s3":
                unsafe_flags.append("DOCUMENT_STORAGE_BACKEND(!=s3)")
            if not self.document_storage_bucket or not self.document_storage_access_key or not self.document_storage_secret_key:
                unsafe_flags.append("DOCUMENT_STORAGE_S3_CREDENTIALS")
            if "*" in self.cors_origin_list:
                raise ValueError("CORS_ORIGINS must list exact origins in production, not '*'")
            if self.llm_provider.lower() not in {"fake", "groq"}:
                raise ValueError("LLM_PROVIDER must be 'groq' or 'fake'")
            if self.llm_provider.lower() == "groq" and not self.llm_api_key:
                raise ValueError("LLM_API_KEY is required when LLM_PROVIDER=groq")
            if unsafe_flags:
                raise ValueError(
                    "Production cannot start with demo, simulator, SQLite, or ephemeral storage settings: "
                    + ", ".join(unsafe_flags)
                    + ". For a demo or free-tier deployment set APP_ENV=demo (or staging); "
                    "for real production disable the demo flags and configure the S3 document-storage variables."
                )
        return self
    outbox_poll_interval_seconds: float = 2.0
    poll_repair_interval_seconds: float = 60.0
    portline_timeout_seconds: float = 5.0
    portline_max_retries: int = 3
    outbox_max_attempts: int = 5

    @property
    def rate_limit_active(self) -> bool:
        if self.rate_limit_enabled is not None:
            return self.rate_limit_enabled
        return self.app_env.lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
