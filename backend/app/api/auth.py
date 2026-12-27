"""POST /api/auth/login and GET /api/auth/me (spec §7, §9.1, D6)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core import texts
from app.core.clock import iso_utc
from app.core.config import AppConfig
from app.core.security import create_token, verify_password
from app.db.models import User
from app.schemas.auth import LoginRequest, LoginResponse, UserOut
from app.services.account_service import avatar_url
from app.services.calculations import ValidationFailed, validate_login_input

router = APIRouter(prefix="/auth", tags=["auth"])


def user_out(user: User) -> UserOut:
    # avatar_url is None until a profile photo is saved: the frontend then shows the default avatar icon.
    return UserOut(id=user.id, name=user.name, email=user.email, avatar_url=avatar_url(user))


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> LoginResponse:
    try:
        email, password = validate_login_input(body.email, body.password)
    except ValidationFailed as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    user = db.scalars(select(User).where(func.lower(User.email) == email)).first()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=texts.MSG_INVALID_CREDENTIALS)
    token, expires = create_token(user.id, request.app.state.jwt_secret, now, cfg.session_hours)
    return LoginResponse(access_token=token, expires_at=iso_utc(expires), user=user_out(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return user_out(user)
