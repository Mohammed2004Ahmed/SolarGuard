"""GET/PUT /api/settings/system and the Account Settings endpoints (spec §7, §9.7).

Account: GET/PUT /settings/account (name and phone; Session 12 added the name, C104) and
POST/GET /settings/account/avatar (brought forward from Session 12, C56-C58); POST /settings/password
(Session 12, C105). The email is never writable."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_current_user, get_db, get_now
from app.core import texts
from app.core.config import AppConfig
from app.db.models import User
from app.schemas.settings import (
    AccountOut, AccountUpdate, MessageOut, PasswordChange, SystemSettingsOut, SystemSettingsUpdate,
)
from app.services.account_service import (
    MEDIA_TYPES, InvalidUpload, PasswordChangeFailed, account_dict, avatar_file, change_password, save_avatar,
    update_account,
)
from app.services.calculations import ValidationFailed
from app.services.settings_service import get_settings_row, settings_to_dict, update_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/system", response_model=SystemSettingsOut)
def read_system_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    return settings_to_dict(get_settings_row(db, cfg, user.id, now), cfg)


@router.put("/system", response_model=SystemSettingsOut)
def write_system_settings(
    request: Request,
    body: SystemSettingsUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
    now: datetime = Depends(get_now),
) -> dict:
    before = get_settings_row(db, cfg, user.id, now).location
    try:
        row = update_settings(db, cfg, user.id, body.model_dump(), now)
    except ValidationFailed as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    refresher = getattr(request.app.state, "weather_refresher", None)
    if refresher is not None and row.location != before:
        refresher.wake()  # Session 14: fetch the new location's weather now instead of in up to 30 minutes
    return settings_to_dict(row, cfg)


@router.get("/account", response_model=AccountOut)
def read_account(user: User = Depends(get_current_user), cfg: AppConfig = Depends(get_config)) -> dict:
    return account_dict(user, cfg.avatar_max_mb, int(cfg.raw["min_password_length"]))


@router.put("/account", response_model=AccountOut)
def write_account(
    body: AccountUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
) -> dict:
    try:
        update_account(db, user, body.model_dump(exclude_unset=True))
    except ValidationFailed as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return account_dict(user, cfg.avatar_max_mb, int(cfg.raw["min_password_length"]))


@router.post("/password", response_model=MessageOut)
def write_password(
    body: PasswordChange,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
) -> dict:
    # 422 (not 401) for a wrong current password: a 401 would end the session in the browser (spec §8).
    try:
        change_password(db, user, body.current_password, body.new_password, body.confirm_password,
                        int(cfg.raw["min_password_length"]))
    except PasswordChangeFailed as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return {"message": texts.MSG_PASSWORD_CHANGED}


@router.post("/account/avatar", response_model=AccountOut)
async def upload_avatar(
    request: Request,
    file: UploadFile | None = File(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    cfg: AppConfig = Depends(get_config),
) -> dict:
    limit = int(cfg.avatar_max_mb * 1024 * 1024)
    data = await file.read(limit + 1) if file is not None else b""  # never reads more than the limit + 1 byte
    try:
        save_avatar(db, user, data, request.app.state.avatar_dir, cfg.avatar_max_mb)
    except InvalidUpload as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return account_dict(user, cfg.avatar_max_mb, int(cfg.raw["min_password_length"]))


@router.get("/account/avatar")
def read_avatar(request: Request, user: User = Depends(get_current_user)) -> FileResponse:
    path = avatar_file(user, request.app.state.avatar_dir)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=texts.MSG_AVATAR_NOT_FOUND)
    return FileResponse(
        # no-store: the photo is only ever delivered with the token, never later from the browser cache.
        path, media_type=MEDIA_TYPES[path.suffix.lstrip(".")], headers={"Cache-Control": "no-store"},
    )
