from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    current_user,
    decode_token,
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
def login(payload: LoginRequest, session: Session = Depends(get_db)) -> dict:
    user = session.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError("invalid_credentials", "Invalid email or password.", status=401)
    user.last_login_at = datetime.now(UTC)
    session.flush()
    return _tokens(user)


@router.post("/refresh")
def refresh(payload: RefreshRequest, session: Session = Depends(get_db)) -> dict:
    claims = decode_token(payload.refresh_token, expected_type="refresh")
    user = session.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise AppError("unauthorized", "User is inactive or missing.", status=401)
    return _tokens(user)


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role}
