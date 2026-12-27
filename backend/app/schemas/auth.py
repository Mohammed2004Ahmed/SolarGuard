from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class LoginRequest(BaseModel):
    # Typed loosely on purpose: the service returns the exact spec messages (§9.1) instead of
    # Pydantic's generic ones when a field is empty or malformed.
    email: Any = None
    password: Any = None


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    avatar_url: str | None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: str
    user: UserOut
