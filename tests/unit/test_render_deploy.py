from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_neon_plain_postgresql_url_is_normalized_for_psycopg():
    settings = Settings(database_url="postgresql://user:pass@ep.example.neon.tech/db?sslmode=require")
    assert settings.database_url == "postgresql+psycopg://user:pass@ep.example.neon.tech/db?sslmode=require"


def test_production_refuses_default_or_empty_secrets():
    with pytest.raises(ValidationError, match="Production secrets"):
        Settings(app_env="production", database_url="sqlite:///./test.db")


def test_render_blueprint_is_docker_static_and_in_process():
    blueprint = Path("render.yaml").read_text(encoding="utf-8")
    assert "runtime: docker" in blueprint
    assert "runtime: static" in blueprint
    assert "type: static_site" not in blueprint  # Render rejects this old type
    assert "env: docker" not in blueprint  # replaced by runtime: docker
    assert "RUN_WORKERS_IN_PROCESS" in blueprint
    assert "healthCheckPath: /health" in blueprint
    assert "source: \"/*\"" in blueprint
