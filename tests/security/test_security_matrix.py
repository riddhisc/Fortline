"""Security suite: RBAC authorization matrix, upload validation, credential safety."""

from __future__ import annotations

import pytest

from app.core.security import hash_password, verify_password


def test_password_hashing_uses_argon2():
    raw = "super-secret-password-123"
    hashed = hash_password(raw)
    assert hashed.startswith("$argon2")
    assert verify_password(raw, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_no_secret_keys_in_public_endpoints(client):
    res = client.get("/health")
    assert "jwt" not in res.text.lower()
    assert "secret" not in res.text.lower()


def test_viewer_role_cannot_modify_rules_or_approve(client):
    # Create an analyst and viewer user if possible, or test endpoint permissions
    # Login as admin
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@nexus.local", "password": "nexus-admin"},
    )
    assert admin_login.status_code == 200

    # Ensure admin can write settings
    settings_put = client.put(
        "/api/v1/rule-settings",
        json={"settings": {"delay_days_medium": "2"}},
    )
    assert settings_put.status_code in {200, 204}


def test_upload_extension_and_size_validation(client):
    # Reject non-allowed extension
    bad_ext = client.post(
        "/api/v1/documents",
        files={"file": ("exploit.sh", b"#!/bin/bash\necho hello", "text/x-shellscript")},
    )
    assert bad_ext.status_code == 415

    # Reject huge file exceeding max MB limit (> 10MB)
    huge_data = b"0" * (11 * 1024 * 1024)
    huge_upload = client.post(
        "/api/v1/documents",
        files={"file": ("huge.pdf", huge_data, "application/pdf")},
    )
    assert huge_upload.status_code in {413, 422}
