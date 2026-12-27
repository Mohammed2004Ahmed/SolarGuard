from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class SystemSettingsUpdate(BaseModel):
    # Loose types so the server returns its own clear messages (spec §7); values are validated in
    # app.services.calculations.validate_system_settings (strict: 16.5, "16" and true are rejected).
    panel_count: Any = None
    location: Any = None
    tariff_type: Any = None


class SettingsOptions(BaseModel):
    panel_count_min: int
    panel_count_max: int
    panel_watts: float
    locations: list[str]
    tariff_types: list[str]


class SystemSettingsOut(BaseModel):
    panel_count: int
    capacity_kwp: float
    location: str
    tariff_type: str
    updated_at: str | None
    options: SettingsOptions


class AccountUpdate(BaseModel):
    # Loose types: app.services.account_service returns the spec messages (§9.7). The email is not a
    # field here, so it can never be written. A request without "name" keeps the name.
    name: Any = None
    phone: Any = None


class PasswordChange(BaseModel):
    current_password: Any = None
    new_password: Any = None
    confirm_password: Any = None


class MessageOut(BaseModel):
    message: str


class AccountOptions(BaseModel):
    avatar_max_mb: float
    avatar_types: list[str]
    name_min: int
    name_max: int
    min_password_length: int  # config.yaml; the browser shows the same rule before sending


class AccountOut(BaseModel):
    name: str
    email: str  # shown read-only, never writable (spec §9.7)
    phone: str
    avatar_url: str | None
    options: AccountOptions
