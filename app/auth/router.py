import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import refresh as refresh_svc
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import clear_local, client_ip, enforce
from app.core.security import (
    create_access_token,
    current_user,
    hash_password,
    verify_password,
)
from app.db.session import get_db
from app.models.entities import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str | None = None  # optional: the HttpOnly cookie is used when omitted


def _tokens(user: User, session: Session, refresh_token: str | None = None) -> dict:
    refresh_token = refresh_token or refresh_svc.issue(session, user)
    return {"access_token": create_access_token(user), "refresh_token": refresh_token,
            "token_type": "bearer", "user": {"id": str(user.id), "email": user.email,
            "full_name": user.full_name, "role": user.role}}


def _hide_refresh(request: Request, body: dict) -> dict:
    """Cookie-session clients never receive the refresh token where page scripts could read it."""
    if request.headers.get("x-auth-mode", "").lower() == "cookie":
        body.pop("refresh_token", None)
    return body


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, session: Session = Depends(get_db)) -> dict:
    enforce(request, "login")
    email = payload.email.strip().lower()
    account_ip_key = f"{email}|{client_ip(request)}"
    enforce(request, "login_account", subject=account_ip_key, check_only=True)
    enforce(request, "login_account_global", subject=email, check_only=True)
    user = session.scalar(select(User).where(User.email == email))
    # Verify against a dummy hash for unknown emails so response time does not reveal which exist.
    valid = verify_password(payload.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not valid or not user.is_active:
        enforce(request, "login_account", subject=account_ip_key)
        enforce(request, "login_account_global", subject=email)
        raise AppError("invalid_credentials", "Invalid email or password.", status=401)
    clear_local("login_account", account_ip_key)
    user.last_login_at = datetime.now(UTC)
    session.flush()
    body = _tokens(user, session)
    refresh_svc.set_cookie(response, body["refresh_token"])
    return _hide_refresh(request, body)


@router.get("/options")
def options() -> dict:
    """Public: tells the sign-in page which extra sign-in choices to offer."""
    return {"demo_login": get_settings().demo_login_enabled}


@router.post("/demo-login")
def demo_login(request: Request, response: Response, session: Session = Depends(get_db)) -> dict:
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
    refresh_svc.clear_cookie(response)  # never let an earlier account's cookie outlive the demo session
    return _hide_refresh(request, _tokens(user, session))


def _presented_token(payload: RefreshRequest, request: Request) -> tuple[str | None, bool]:
    """(token, came_from_cookie). A body token wins; the cookie needs an Origin check."""
    if payload.refresh_token:
        return payload.refresh_token, False
    return request.cookies.get(get_settings().refresh_cookie_name), True


@router.post("/refresh")
def refresh(request: Request, response: Response, payload: RefreshRequest | None = None,
            session: Session = Depends(get_db)) -> dict:
    enforce(request, "refresh")
    token, from_cookie = _presented_token(payload or RefreshRequest(), request)
    if not token:
        raise AppError("unauthorized", "No refresh token.", status=401)
    if from_cookie:
        refresh_svc.require_trusted_origin(request)  # cookie auth is ambient, so defend against CSRF
    try:
        user, new_token = refresh_svc.rotate(session, token)
    except AppError:
        if from_cookie:
            refresh_svc.clear_cookie(response)
        raise
    body = _tokens(user, session, new_token)
    if from_cookie:
        refresh_svc.set_cookie(response, new_token)
    return _hide_refresh(request, body)


@router.post("/logout")
def logout(request: Request, response: Response, payload: RefreshRequest | None = None,
           session: Session = Depends(get_db)) -> dict:
    """Revoke the session's whole refresh-token family and clear the cookie. Always succeeds."""
    enforce(request, "refresh")
    token, from_cookie = _presented_token(payload or RefreshRequest(), request)
    if from_cookie and token:
        refresh_svc.require_trusted_origin(request)
    if token:
        refresh_svc.revoke_by_token(session, token)
    refresh_svc.clear_cookie(response)
    return {"status": "signed_out"}


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    is_demo = user.email.lower() == get_settings().demo_login_email.strip().lower()
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role, "is_demo": is_demo}
