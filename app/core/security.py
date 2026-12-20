from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.entities import User

password_hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except Exception:
        return False


def create_token(user: User, token_type: str, lifetime: timedelta, extra: dict | None = None) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user.id), "email": user.email, "role": user.role, "type": token_type,
         "iat": now, "exp": now + lifetime, **(extra or {})},
        get_settings().jwt_secret_key,
        algorithm=get_settings().jwt_algorithm,
    )


def create_access_token(user: User) -> str:
    return create_token(user, "access", timedelta(minutes=get_settings().access_token_minutes))


def create_refresh_token(user: User) -> str:
    return create_token(user, "refresh", timedelta(days=get_settings().refresh_token_days))


def decode_token(token: str, expected_type: str = "access") -> dict:
    settings = get_settings()
    payload, failure = None, None
    for key in filter(None, (settings.jwt_secret_key, settings.jwt_secret_key_previous)):
        try:
            payload = jwt.decode(token, key, algorithms=[settings.jwt_algorithm], options={"require": ["exp", "sub"]})
            break
        except jwt.InvalidSignatureError as exc:
            failure = exc  # may have been signed with the previous key
        except jwt.PyJWTError as exc:
            failure = exc
            break
    if payload is None:
        raise AppError("unauthorized", "Invalid or expired token.", status=401) from failure
    if payload.get("type") != expected_type or not payload.get("sub"):
        raise AppError("unauthorized", "Invalid token type.", status=401)
    return payload


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session=Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError("unauthorized", "Bearer token required.", status=401)
    payload = decode_token(credentials.credentials)
    user = session.get(User, UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise AppError("unauthorized", "User is inactive or missing.", status=401)
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise AppError("forbidden", "Insufficient role for this action.", status=403)
        return user

    return dependency


def require_api_key(user: User = Depends(current_user)) -> str:
    # Compatibility dependency name retained for prototype routes. Authentication
    # is now JWT-only; router-level auth performs the actual user lookup.
    if user.role == "viewer":
        raise AppError("forbidden", "Viewer accounts are read-only.", status=403)
    return user.email


def actor_header(user: User = Depends(current_user)) -> str:
    """Audit actor. Taken from the verified token; a client-supplied X-Actor header is ignored."""
    return user.email
