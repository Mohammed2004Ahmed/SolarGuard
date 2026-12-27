"""Session 12: name editing, Change Password (spec §7, §9.7) and the polling answer of GET /changes (§10)."""

from __future__ import annotations

import sqlite3

import pytest

from app.services.account_service import BCRYPT_MAX_BYTES, normalise_name
from app.services.calculations import ValidationFailed
from tests.conftest import login

NAME_REQUIRED = "Name is required."
INCORRECT = "Current password is incorrect."
TOO_SHORT = "New password must be at least 6 characters."
NO_MATCH = "New passwords do not match."
CHANGED = "Password changed successfully."
FAILED = "Failed to change password. Please try again."


def put_account(client, auth, **body):
    return client.put("/api/settings/account", headers=auth, json=body)


def change(client, auth, current, new, confirm):
    return client.post("/api/settings/password", headers=auth,
                       json={"current_password": current, "new_password": new, "confirm_password": confirm})


def user_row(tmp_path):
    con = sqlite3.connect(tmp_path / "test.db")
    try:
        return con.execute("SELECT name, email, phone, password_hash FROM users").fetchone()
    finally:
        con.close()


# --- name ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("raw, stored", [
    ("Mohammed Ahmed", "Mohammed Ahmed"),
    ("  Sara   Al-Khatib ", "Sara Al-Khatib"),  # trimmed, spaces collapsed
    ("Al", "Al"),                                 # 2 characters
    ("A" * 60, "A" * 60),                         # 60 characters
    ("محمد أحمد", "محمد أحمد"),
])
def test_valid_names(raw, stored):
    assert normalise_name(raw) == stored


@pytest.mark.parametrize("raw", ["", "   ", "A", " B ", "A" * 61, None, 42])
def test_invalid_names(raw):
    with pytest.raises(ValidationFailed, match=NAME_REQUIRED):
        normalise_name(raw)


def test_name_is_saved_shown_by_me_and_login_and_survives_restart(client, auth, make_client, tmp_path):
    r = put_account(client, auth, name="  Sara  Haddad ", phone="+962 791234567")
    assert r.status_code == 200
    assert r.json()["name"] == "Sara Haddad" and r.json()["phone"] == "+962 791234567"
    assert client.get("/api/auth/me", headers=auth).json()["name"] == "Sara Haddad"  # the Top Bar's source
    again = make_client()
    r = again.post("/api/auth/login", json={"email": "admin@solarguard.com", "password": "123456"})
    assert r.json()["user"]["name"] == "Sara Haddad"
    assert user_row(tmp_path)[:3] == ("Sara Haddad", "admin@solarguard.com", "+962 791234567")


@pytest.mark.parametrize("name", ["", "   ", "X", "Y" * 61, None])
def test_invalid_name_is_rejected_and_nothing_changes(client, auth, tmp_path, name):
    before = user_row(tmp_path)
    r = put_account(client, auth, name=name, phone="+962 791111111")
    assert r.status_code == 422 and r.json()["detail"] == NAME_REQUIRED
    assert user_row(tmp_path) == before  # the valid phone in the same request is not saved either


def test_invalid_phone_with_a_valid_name_saves_nothing(client, auth, tmp_path):
    before = user_row(tmp_path)
    r = put_account(client, auth, name="New Name", phone="12345")
    assert r.status_code == 422 and r.json()["detail"] == "Please enter a valid phone number."
    assert user_row(tmp_path) == before


def test_email_cannot_be_written_with_the_name(client, auth, tmp_path):
    r = put_account(client, auth, name="New Name", phone="", email="other@example.com")
    assert r.status_code == 200 and r.json()["email"] == "admin@solarguard.com"
    assert user_row(tmp_path)[1] == "admin@solarguard.com"


def test_fields_not_sent_are_kept(client, auth, tmp_path):
    assert put_account(client, auth, name="Only Name").json()["phone"] == "+962 790000000"
    assert put_account(client, auth, phone="+962 791234567").json()["name"] == "Only Name"
    assert user_row(tmp_path)[:3] == ("Only Name", "admin@solarguard.com", "+962 791234567")
    # an explicit empty phone still clears it (optional field, C56)
    assert put_account(client, auth, name="Only Name", phone="").json()["phone"] == ""


def test_account_options_carry_the_limits(client, auth):
    o = client.get("/api/settings/account", headers=auth).json()["options"]
    assert (o["name_min"], o["name_max"], o["min_password_length"]) == (2, 60, 6)


# --- Change Password -------------------------------------------------------------------------------

def test_change_password_success_then_login_with_new_and_back(client, auth, make_client, tmp_path):
    old_hash = user_row(tmp_path)[3]
    r = change(client, auth, "123456", "newpass1", "newpass1")
    assert r.status_code == 200 and r.json() == {"message": CHANGED}
    new_hash = user_row(tmp_path)[3]
    assert new_hash != old_hash and new_hash.startswith("$2") and "newpass1" not in new_hash  # bcrypt only
    assert client.post("/api/auth/login", json={"email": "admin@solarguard.com", "password": "123456"}).status_code == 401
    again = make_client()  # restart: the new password is stored
    a2 = login(again, password="newpass1")
    assert client.get("/api/auth/me", headers=auth).status_code == 200  # the current session stays valid
    assert change(again, a2, "newpass1", "123456", "123456").status_code == 200  # set back (spec §16.3)
    login(again)


@pytest.mark.parametrize("current, new, confirm, message", [
    ("wrong", "newpass1", "newpass1", INCORRECT),
    ("", "newpass1", "newpass1", INCORRECT),
    (None, "newpass1", "newpass1", INCORRECT),
    ("123456", "12345", "12345", TOO_SHORT),
    ("123456", "", "", TOO_SHORT),
    ("123456", None, None, TOO_SHORT),
    ("123456", "newpass1", "newpass2", NO_MATCH),
    ("123456", "newpass1", "", NO_MATCH),
    ("wrong", "123", "456", INCORRECT),        # the current password is checked first
    ("123456", "123", "456", TOO_SHORT),       # then the length, then the confirmation
    ("123456", "é" * 40, "é" * 40, FAILED),    # 80 bytes: longer than bcrypt can use (C105)
])
def test_change_password_errors_change_nothing(client, auth, tmp_path, current, new, confirm, message):
    before = user_row(tmp_path)
    r = change(client, auth, current, new, confirm)
    assert r.status_code == 422 and r.json()["detail"] == message  # never 401: the session stays
    assert user_row(tmp_path) == before
    assert client.get("/api/auth/me", headers=auth).status_code == 200


def test_bcrypt_limit_boundary(client, auth):
    assert BCRYPT_MAX_BYTES == 72
    assert change(client, auth, "123456", "p" * 72, "p" * 72).status_code == 200
    login(client, password="p" * 72)


def test_change_password_needs_a_token(client):
    r = client.post("/api/settings/password", json={"current_password": "123456", "new_password": "abcdef",
                                                    "confirm_password": "abcdef"})
    assert r.status_code == 401


# --- polling ---------------------------------------------------------------------------------------

def test_changes_returns_version_and_the_configured_interval(client, auth, make_client):
    r = client.get("/api/changes", headers=auth).json()
    assert set(r) == {"version", "poll_seconds"} and r["poll_seconds"] == 30 and isinstance(r["version"], int)
    other = make_client(poll_seconds=45)
    assert other.get("/api/changes", headers=login(other)).json()["poll_seconds"] == 45


def test_version_is_stable_without_changes_and_rises_after_an_analysis(client, auth):
    v0 = client.get("/api/changes", headers=auth).json()["version"]
    assert client.get("/api/changes", headers=auth).json()["version"] == v0  # nothing changed: same version
    r = client.post("/api/inspections/analyze", headers=auth,
                    files={"file": ("dusty_1.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 64, "image/jpeg")},
                    data={"request_id": "a1b2c3d4-0000-4000-8000-000000000001"})
    assert r.status_code == 200, r.text
    assert client.get("/api/changes", headers=auth).json()["version"] > v0
