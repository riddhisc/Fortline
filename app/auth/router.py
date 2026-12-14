import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import clear_local, client_ip, enforce
from app.core.security import (
    create_access_token,
    create_refresh_token,
    current_user,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models.entities import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


def _tokens(user: User) -> dict:
    return {"access_token": create_access_token(user), "refresh_token": create_refresh_token(user),
            "token_type": "bearer", "user": {"id": str(user.id), "email": user.email,
            "full_name": user.full_name, "role": user.role}}


@router.post("/login")
def login(payload: LoginRequest, request: Request, session: Session = Depends(get_db)) -> dict:
    enforce(request, "login")
    email = payload.email.strip().lower()
    account_ip_key = f"{email}|{client_ip(request)}"
    enforce(request, "login_account", subject=account_ip_key, check_only=True)
    enforce(request, "login_account_global", subject=email, check_only=True)
    user = session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        enforce(request, "login_account", subject=account_ip_key)
        enforce(request, "login_account_global", subject=email)
        raise AppError("invalid_credentials", "Invalid email or password.", status=401)
    clear_local("login_account", account_ip_key)
    user.last_login_at = datetime.now(UTC)
    session.flush()
    return _tokens(user)


@router.get("/options")
def options() -> dict:
    """Public: tells the sign-in page which extra sign-in choices to offer."""
    return {"demo_login": get_settings().demo_login_enabled}


@router.post("/demo-login")
def demo_login(request: Request, session: Session = Depends(get_db)) -> dict:
    """Public, and off unless DEMO_LOGIN_ENABLED=true. Signs in a dedicated demo user.

    The demo user's password is random and never shown, so the only way in is this endpoint.
    The role is never admin, so a visitor cannot manage users or the Portline admin tools.
    """
    enforce(request, "demo_login")
    settings = get_settings()
    if not settings.demo_login_enabled:
        raise AppError("demo_disabled", "Demo sign-in is not enabled on this server.", status=404)
    email = settings.demo_login_email.strip().lower()
    role = "viewer" if settings.demo_login_role.strip().lower() == "viewer" else "analyst"
    user = session.scalar(select(User).where(User.email == email))
    if user is not None and user.role == "admin":
        raise AppError("demo_misconfigured", "DEMO_LOGIN_EMAIL must not be an admin account.", status=500)
    if user is None:
        user = User(email=email, password_hash=hash_password(secrets.token_urlsafe(32)),
                    full_name="Demo visitor", role=role)
        session.add(user)
    user.role = role
    user.is_active = True
    user.last_login_at = datetime.now(UTC)
    session.flush()
    return _tokens(user)


@router.post("/refresh")
def refresh(payload: RefreshRequest, request: Request, session: Session = Depends(get_db)) -> dict:
    enforce(request, "refresh")
    claims = decode_token(payload.refresh_token, expected_type="refresh")
    user = session.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise AppError("unauthorized", "User is inactive or missing.", status=401)
    return _tokens(user)


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    is_demo = user.email.lower() == get_settings().demo_login_email.strip().lower()
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role, "is_demo": is_demo}
