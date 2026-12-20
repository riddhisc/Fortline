"""Refresh-token rotation with reuse detection, logout revocation and origin (CSRF) checks."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Request, Response
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import create_token, decode_token
from app.models.entities import RefreshToken, User

COOKIE_PATH = "/api/v1/auth"


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def issue(session: Session, user: User, family_id: uuid.UUID | None = None) -> str:
    """Create and record a refresh token (a new family unless ``family_id`` is given)."""
    settings = get_settings()
    now = datetime.now(UTC)
    lifetime = timedelta(days=settings.refresh_token_days)
    row = RefreshToken(id=uuid.uuid4(), family_id=family_id or uuid.uuid4(), user_id=user.id,
                       created_at=now, expires_at=now + lifetime)
    session.add(row)
    session.flush()
    return create_token(user, "refresh", lifetime, {"jti": str(row.id), "fam": str(row.family_id)})


def revoke_family(session: Session, family_id: uuid.UUID) -> None:
    session.execute(update(RefreshToken)
                    .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
                    .values(revoked_at=datetime.now(UTC)))
    session.flush()


def rotate(session: Session, token: str) -> tuple[User, str]:
    """Validate ``token`` and return (user, new refresh token). Raises 401 on any problem."""
    settings = get_settings()
    claims = decode_token(token, expected_type="refresh")
    try:
        user = session.get(User, uuid.UUID(claims["sub"]))
    except ValueError:
        user = None
    if user is None or not user.is_active:
        raise AppError("unauthorized", "User is inactive or missing.", status=401)
    jti = claims.get("jti")
    if not jti:
        if not settings.auth_allow_legacy_refresh:
            raise AppError("unauthorized", "Please sign in again.", status=401)
        return user, issue(session, user)  # legacy token: upgrade it into a tracked family
    try:
        row = session.get(RefreshToken, uuid.UUID(jti))
    except ValueError:
        row = None
    if row is None or str(row.user_id) != str(user.id) or row.revoked_at is not None:
        raise AppError("unauthorized", "Invalid or revoked session.", status=401)
    now = datetime.now(UTC)
    if _aware(row.expires_at) <= now:
        raise AppError("unauthorized", "Session expired.", status=401)
    if row.used_at is not None:
        # A used token came back. Two tabs racing get a short grace period; anything later is reuse
        # (a stolen copy), so the whole family is revoked and the user must sign in again.
        if now - _aware(row.used_at) > timedelta(seconds=settings.auth_refresh_reuse_grace_seconds):
            revoke_family(session, row.family_id)
            session.commit()  # persist the revocation even though the request fails
            raise AppError("unauthorized", "Session revoked. Please sign in again.", status=401)
    else:
        row.used_at = now
    return user, issue(session, user, row.family_id)


def revoke_by_token(session: Session, token: str) -> None:
    """Logout: revoke the token's whole family. Unknown or invalid tokens are ignored."""
    try:
        claims = decode_token(token, expected_type="refresh")
        row = session.get(RefreshToken, uuid.UUID(claims["jti"]))
    except (AppError, KeyError, ValueError):
        return
    if row is not None:
        revoke_family(session, row.family_id)


def require_trusted_origin(request: Request) -> None:
    """CSRF defence for cookie-authenticated requests: the Origin must be an allowed SPA origin."""
    # Set by the browser and not writable by page scripts, so it also covers reverse-proxy setups.
    if request.headers.get("sec-fetch-site") == "same-origin":
        return
    origin = request.headers.get("origin")
    if not origin:
        referer = request.headers.get("referer", "")
        parts = urlsplit(referer)
        origin = f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""
    if origin not in get_settings().cors_origin_list:
        raise AppError("forbidden_origin", "This request is not allowed from this origin.", status=403)


def set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    secure = s.refresh_cookie_secure if s.refresh_cookie_secure is not None else s.app_env.lower() == "production"
    samesite = s.refresh_cookie_samesite.lower()
    if samesite == "none":
        secure = True  # browsers reject SameSite=None without Secure
    response.set_cookie(s.refresh_cookie_name, token, max_age=s.refresh_token_days * 86400, httponly=True,
                        secure=secure, samesite=samesite, path=COOKIE_PATH)


def clear_cookie(response: Response) -> None:
    response.delete_cookie(get_settings().refresh_cookie_name, path=COOKIE_PATH)
