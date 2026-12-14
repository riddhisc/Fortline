"""Production configuration must fail closed for unsafe demo settings."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _production(**overrides) -> Settings:
    values = {
        "app_env": "production",
        "database_url": "postgresql+psycopg://user:pass@db/app",
        "api_key": "api-secret",
        "jwt_secret_key": "jwt-secret",
        "portline_inbound_api_key": "inbound-key",
        "portline_to_fortline_secret": "inbound-secret",
        "fortline_to_portline_secret": "outbound-secret",
        "bootstrap_admin_password": "admin-secret",
        "bootstrap_viewer_password": "viewer-secret",
        "document_storage_path": "/var/lib/maritera-documents",
        "document_storage_backend": "s3",
        "document_storage_bucket": "maritera-documents",
        "document_storage_access_key": "access",
        "document_storage_secret_key": "secret",
        "demo_mode": False,
        "enable_simulator": False,
        "demo_login_enabled": False,
    }
    values.update(overrides)
    return Settings(**values)


def test_safe_production_configuration_is_accepted():
    assert _production().app_name == "MARITERA"


@pytest.mark.parametrize(
    "override",
    [
        {"demo_mode": True},
        {"enable_simulator": True},
        {"demo_login_enabled": True},
        {"database_url": "sqlite:///./unsafe.db"},
        {"document_storage_path": "/tmp/maritera-documents"},
        {"document_storage_backend": "local"},
    ],
)
def test_unsafe_production_configuration_is_rejected(override):
    with pytest.raises(ValidationError, match="Production"):
        _production(**override)
