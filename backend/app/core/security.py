"""Password hashing (bcrypt) and session tokens (JWT, HS256). Spec D6, §1 rule 10."""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path

import bcrypt
import jwt

JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def load_or_create_secret(secret_file: Path) -> str:
    """JWT secret: SOLARGUARD_JWT_SECRET if set, otherwise a random secret kept in a git-ignored file
    next to the database so tokens survive a backend restart. Never committed (spec §1 rule 10)."""
    env = os.environ.get("SOLARGUARD_JWT_SECRET")
    if env:
        return env
    if secret_file.exists():
        value = secret_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_hex(32)
    secret_file.write_text(value, encoding="utf-8")
    return value


def create_token(user_id: int, secret: str, now_utc: datetime, hours: float) -> tuple[str, datetime]:
    expires = now_utc + timedelta(hours=hours)
    payload = {"sub": str(user_id), "iat": int(now_utc.timestamp()), "exp": int(expires.timestamp())}
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM), expires


class InvalidToken(Exception):
    pass


def decode_token(token: str, secret: str, now_utc: datetime) -> int:
    """Return the user id. Expiry is checked against the injected clock (testable)."""
    try:
        # Time claims are checked below against the injected clock, not PyJWT's wall clock.
        payload = jwt.decode(
            token, secret, algorithms=[JWT_ALGORITHM],
            options={"verify_exp": False, "verify_iat": False, "verify_nbf": False},
        )
    except jwt.PyJWTError as exc:
        raise InvalidToken("Invalid token.") from exc
    exp = payload.get("exp")
    if not isinstance(exp, int) or now_utc.timestamp() >= exp:
        raise InvalidToken("Session expired.")
    try:
        return int(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise InvalidToken("Invalid token.") from exc
