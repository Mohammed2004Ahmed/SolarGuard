"""Account Settings (spec §7, §9.7): phone number and profile photo (brought forward from Session 12 as an
additional Phase 1 task, docs/ASSUMPTIONS.md C56-C58), name and Change Password (Session 12, C104-C105).
The email is never changed.

Profile photos are stored as files in an `avatars` folder next to the database (so a test database copy
also gets its own photo folder); the users row keeps only the file name. The photo is served to the
signed-in user only (GET /api/settings/account/avatar, Bearer token), never as a public file.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core import texts
from app.core.security import hash_password, verify_password
from app.db.models import User
from app.services.calculations import ValidationFailed
from app.services.inspections import InvalidUpload, validate_image

# Initial phone number of the demo account (user request, C57).
DEFAULT_PHONE = "+962 790000000"
JORDAN_CODE = "962"

# Only digits, spaces and "-" after a leading "+" (spec §9.7). Jordan numbers (C56): "+962" followed by
# the 8-digit (landline) or 9-digit (mobile) national number, written with or without separators.
_PHONE_CHARS_RE = re.compile(r"^\+[0-9][0-9 \-]*$")
_AVATAR_NAME_RE = re.compile(r"^[0-9]+-[0-9a-f]{32}\.(jpg|png|webp)$")
_EXTENSIONS = {"jpeg": "jpg", "png": "png", "webp": "webp"}
MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def normalise_phone(value: Any) -> str:
    """Return the phone number to store ("" = no number) or raise ValidationFailed.

    Optional (spec §9.7). When given: starts with Jordan's code +962; only digits, spaces and "-";
    8 or 9 digits after the code (11-12 digits in all, inside the spec's 7-15 range). Runs of
    spaces are collapsed; the user's own grouping is otherwise kept.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationFailed(texts.MSG_PHONE_INVALID)
    phone = " ".join(value.split())
    if phone == "":
        return ""
    if len(phone) > 32 or not _PHONE_CHARS_RE.match(phone):
        raise ValidationFailed(texts.MSG_PHONE_INVALID)
    digits = re.sub(r"\D", "", phone)
    if not digits.startswith(JORDAN_CODE) or len(digits) - len(JORDAN_CODE) not in (8, 9):
        raise ValidationFailed(texts.MSG_PHONE_INVALID)
    return phone


NAME_MIN, NAME_MAX = 2, 60  # spec §9.7
BCRYPT_MAX_BYTES = 72  # bcrypt uses at most 72 bytes of a password; longer ones are refused, not cut


def normalise_name(value: Any) -> str:
    """Return the name to store or raise ValidationFailed("Name is required.").

    Required, 2 to 60 characters after trimming (spec §9.7); runs of spaces are collapsed. The spec gives
    one message for this field, so it is used for an empty, too short or too long name (C104)."""
    if not isinstance(value, str):
        raise ValidationFailed(texts.MSG_NAME_REQUIRED)
    name = " ".join(value.split())
    if not NAME_MIN <= len(name) <= NAME_MAX:
        raise ValidationFailed(texts.MSG_NAME_REQUIRED)
    return name


def avatar_url(user: User) -> str | None:
    """URL of the user's photo for the Top Bar and Account Settings, None = default avatar icon.
    The query part changes with every upload, so a browser never shows an old photo."""
    if not user.avatar_path or not _AVATAR_NAME_RE.match(user.avatar_path):
        return None
    return f"/api/settings/account/avatar?v={Path(user.avatar_path).stem}"


def account_dict(user: User, avatar_max_mb: float, min_password_length: int = 6) -> dict[str, Any]:
    return {
        "name": user.name,
        "email": user.email,
        "phone": user.phone or "",
        "avatar_url": avatar_url(user),
        "options": {
            "avatar_max_mb": avatar_max_mb, "avatar_types": ["image/jpeg", "image/png", "image/webp"],
            "name_min": NAME_MIN, "name_max": NAME_MAX, "min_password_length": min_password_length,
        },
    }


def update_account(db: Session, user: User, payload: dict[str, Any]) -> User:
    """Save the name and the phone number (never the email or the password). Both are checked before
    anything is written. A request without "name" keeps the name (the Phase 1 client sent the phone only).
    Raises ValidationFailed."""
    name = normalise_name(payload["name"]) if "name" in payload else user.name
    phone = normalise_phone(payload["phone"]) if "phone" in payload else (user.phone or "")
    user.name = name
    user.phone = phone
    db.commit()
    db.refresh(user)
    return user


class PasswordChangeFailed(Exception):
    """A Change Password failure whose message is shown as it is (spec §9.7)."""


def change_password(db: Session, user: User, current: Any, new: Any, confirm: Any, min_length: int) -> None:
    """Spec §9.7. Checks in this order: the current password, the new password's length, the confirmation.
    Stores only the bcrypt hash. Raises PasswordChangeFailed with the message to show."""
    if not isinstance(current, str) or not current or not verify_password(current, user.password_hash):
        raise PasswordChangeFailed(texts.MSG_CURRENT_PASSWORD_INCORRECT)
    if not isinstance(new, str) or len(new) < min_length:
        raise PasswordChangeFailed(texts.MSG_NEW_PASSWORD_TOO_SHORT.format(n=min_length))
    if not isinstance(confirm, str) or new != confirm:
        raise PasswordChangeFailed(texts.MSG_NEW_PASSWORDS_DO_NOT_MATCH)
    if len(new.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise PasswordChangeFailed(texts.MSG_PASSWORD_CHANGE_FAILED)  # C105
    user.password_hash = hash_password(new)
    db.commit()
    db.refresh(user)


def avatar_file(user: User, avatar_dir: Path) -> Path | None:
    """The stored photo file of the user, or None when there is none (or it is missing on disk)."""
    if not user.avatar_path or not _AVATAR_NAME_RE.match(user.avatar_path):
        return None
    path = avatar_dir / user.avatar_path
    return path if path.is_file() else None


def save_avatar(db: Session, user: User, data: bytes, avatar_dir: Path, max_mb: float) -> User:
    """Validate (JPG, PNG or WEBP by content, up to max_mb; raises InvalidUpload), store the file,
    point the user at it, then remove the previous photo file."""
    kind = validate_image(data, max_mb)
    avatar_dir.mkdir(parents=True, exist_ok=True)
    name = f"{user.id}-{uuid.uuid4().hex}.{_EXTENSIONS[kind]}"
    new_path = avatar_dir / name
    new_path.write_bytes(data)
    old = avatar_file(user, avatar_dir)
    try:
        user.avatar_path = name
        db.commit()
    except Exception:
        db.rollback()
        new_path.unlink(missing_ok=True)
        raise
    db.refresh(user)
    if old is not None and old != new_path:
        old.unlink(missing_ok=True)
    return user


__all__ = [
    "DEFAULT_PHONE", "InvalidUpload", "MEDIA_TYPES", "PasswordChangeFailed", "ValidationFailed", "account_dict",
    "avatar_file", "avatar_url", "change_password", "normalise_name", "normalise_phone", "save_avatar",
    "update_account",
]
