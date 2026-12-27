"""Account Settings: phone number and profile photo (spec §7, §9.7; additional Phase 1 task, C56-C58).

Every test uses the temporary database from conftest; photos go to the `avatars` folder next to it."""

from __future__ import annotations

import sqlite3

import pytest

from app.db.init_db import META_DEFAULT_PHONE
from app.services.account_service import DEFAULT_PHONE, normalise_phone
from app.services.calculations import ValidationFailed
from tests.conftest import login

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64
INVALID_IMAGE = "Please select a valid image file (JPG, PNG or WEBP, up to 2 MB)."
INVALID_PHONE = "Please enter a valid phone number."


def upload(client, auth, data: bytes, name: str = "me.png", ctype: str = "image/png"):
    return client.post("/api/settings/account/avatar", headers=auth, files={"file": (name, data, ctype)})


# --- phone rules -------------------------------------------------------------------------------

@pytest.mark.parametrize("raw, stored", [
    ("+962 790000000", "+962 790000000"),
    ("+962790000000", "+962790000000"),
    ("+962 79-000-0000", "+962 79-000-0000"),
    ("  +962   6 5551234 ", "+962 6 5551234"),  # 8-digit landline, spaces collapsed
    ("", ""),
    ("   ", ""),
    (None, ""),
])
def test_valid_phone_numbers(raw, stored):
    assert normalise_phone(raw) == stored


@pytest.mark.parametrize("raw", [
    "0790000000",          # no country code
    "+1 2025550123",       # not Jordan
    "+962 7900000",        # too short (7 digits after +962)
    "+962 7900000001",     # too long (10 digits after +962)
    "+962 79000000a",      # letter
    "+962 (79) 0000000",   # brackets are not allowed
    "962 790000000",       # "+" is required
    "+962 790+000000",     # "+" only at the start
    "+",
    790000000,
    True,
    ["+962 790000000"],
])
def test_invalid_phone_numbers(raw):
    with pytest.raises(ValidationFailed) as exc:
        normalise_phone(raw)
    assert str(exc.value) == INVALID_PHONE


# --- GET / PUT /settings/account -----------------------------------------------------------------

def test_account_needs_token(client):
    assert client.get("/api/settings/account").status_code == 401
    assert client.put("/api/settings/account", json={"phone": DEFAULT_PHONE}).status_code == 401
    assert client.post("/api/settings/account/avatar", files={"file": ("a.png", PNG, "image/png")}).status_code == 401
    assert client.get("/api/settings/account/avatar").status_code == 401


def test_new_database_starts_with_the_initial_phone_and_no_photo(client, auth):
    r = client.get("/api/settings/account", headers=auth)
    assert r.status_code == 200
    assert r.json() == {
        "name": "Mohammed Ahmed",
        "email": "admin@solarguard.com",
        "phone": "+962 790000000",
        "avatar_url": None,
        "options": {"avatar_max_mb": 2.0, "avatar_types": ["image/jpeg", "image/png", "image/webp"],
                    "name_min": 2, "name_max": 60, "min_password_length": 6},  # limits added in Session 12
    }


def test_phone_is_saved_and_survives_restart_and_new_login(client, auth, make_client):
    r = client.put("/api/settings/account", headers=auth, json={"phone": "+962 77 123 4567"})
    assert r.status_code == 200
    assert r.json()["phone"] == "+962 77 123 4567"
    again = make_client()  # same temporary database, new app start (refresh / restart)
    r = again.get("/api/settings/account", headers=login(again))
    assert r.json()["phone"] == "+962 77 123 4567"


def test_invalid_phone_is_rejected_and_nothing_changes(client, auth):
    r = client.put("/api/settings/account", headers=auth, json={"phone": "0790000000"})
    assert r.status_code == 422
    assert r.json() == {"detail": INVALID_PHONE}
    assert client.get("/api/settings/account", headers=auth).json()["phone"] == DEFAULT_PHONE


def test_phone_may_be_cleared_and_stays_cleared_after_restart(client, auth, make_client):
    assert client.put("/api/settings/account", headers=auth, json={"phone": ""}).json()["phone"] == ""
    again = make_client()
    assert again.get("/api/settings/account", headers=login(again)).json()["phone"] == ""


def test_email_is_never_written(client, auth):
    # Session 12: the name is writable now (tests/test_account_session12.py); the email never is.
    r = client.put(
        "/api/settings/account", headers=auth,
        json={"phone": DEFAULT_PHONE, "email": "evil@example.com"},
    )
    assert r.status_code == 200
    assert r.json()["email"] == "admin@solarguard.com"
    assert r.json()["name"] == "Mohammed Ahmed"  # no "name" in the request: kept
    login(client)  # the account email still logs in


def test_existing_database_without_phone_gets_the_initial_phone_once(client, auth, make_client, tmp_path):
    # Simulate a database created before this change: empty phone, flag not set.
    client.__exit__(None, None, None)
    con = sqlite3.connect(tmp_path / "test.db")
    con.execute("UPDATE users SET phone = ''")
    con.execute("DELETE FROM meta WHERE key = ?", (META_DEFAULT_PHONE,))
    before = con.execute("SELECT email, password_hash, name, avatar_path, created_at FROM users").fetchall()
    con.commit()
    con.close()

    again = make_client()
    assert again.get("/api/settings/account", headers=login(again)).json()["phone"] == DEFAULT_PHONE
    con = sqlite3.connect(tmp_path / "test.db")
    after = con.execute("SELECT email, password_hash, name, avatar_path, created_at FROM users").fetchall()
    con.close()
    assert after == before  # only the phone was filled in


def test_existing_phone_is_never_overwritten_by_the_default(client, auth, make_client, tmp_path):
    client.__exit__(None, None, None)
    con = sqlite3.connect(tmp_path / "test.db")
    con.execute("UPDATE users SET phone = '+962 6 5551234'")
    con.execute("DELETE FROM meta WHERE key = ?", (META_DEFAULT_PHONE,))
    con.commit()
    con.close()
    again = make_client()
    assert again.get("/api/settings/account", headers=login(again)).json()["phone"] == "+962 6 5551234"


# --- profile photo -------------------------------------------------------------------------------

@pytest.mark.parametrize("data, name, ctype, suffix", [
    (PNG, "me.png", "image/png", ".png"),
    (JPEG, "me.jpg", "image/jpeg", ".jpg"),
    (WEBP, "me.webp", "image/webp", ".webp"),
])
def test_photo_upload_is_stored_and_served(client, auth, tmp_path, data, name, ctype, suffix):
    r = upload(client, auth, data, name, ctype)
    assert r.status_code == 200, r.text
    url = r.json()["avatar_url"]
    assert url.startswith("/api/settings/account/avatar?v=")
    files = list((tmp_path / "avatars").iterdir())
    assert len(files) == 1 and files[0].suffix == suffix

    photo = client.get(url, headers=auth)
    assert photo.status_code == 200
    assert photo.content == data
    assert photo.headers["content-type"] == ctype
    assert photo.headers["cache-control"] == "no-store"  # never kept in the browser cache


def test_photo_appears_in_login_and_me_and_survives_restart(client, auth, make_client):
    url = upload(client, auth, PNG).json()["avatar_url"]
    assert client.get("/api/auth/me", headers=auth).json()["avatar_url"] == url
    again = make_client()
    r = again.post("/api/auth/login", json={"email": "admin@solarguard.com", "password": "123456"})
    assert r.json()["user"]["avatar_url"] == url
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert again.get(url, headers=headers).content == PNG


def test_new_photo_replaces_the_old_file(client, auth, tmp_path):
    first = upload(client, auth, PNG).json()["avatar_url"]
    second = upload(client, auth, JPEG, "b.jpg", "image/jpeg").json()["avatar_url"]
    assert first != second  # a new URL, so the browser never shows the old photo
    files = list((tmp_path / "avatars").iterdir())
    assert len(files) == 1 and files[0].suffix == ".jpg"
    assert client.get(second, headers=auth).content == JPEG


@pytest.mark.parametrize("data, name, ctype", [
    (b"GIF89a" + b"\x00" * 64, "a.gif", "image/gif"),       # wrong type
    (b"just text", "fake.png", "image/png"),                  # extension and type lie about the content
    (b"", "empty.png", "image/png"),                          # empty file
    (PNG + b"\x00" * (2 * 1024 * 1024), "big.png", "image/png"),  # over 2 MB
])
def test_invalid_photo_is_rejected_and_nothing_is_stored(client, auth, tmp_path, data, name, ctype):
    r = upload(client, auth, data, name, ctype)
    assert r.status_code == 422
    assert r.json() == {"detail": INVALID_IMAGE}
    assert not (tmp_path / "avatars").exists() or not any((tmp_path / "avatars").iterdir())
    assert client.get("/api/settings/account", headers=auth).json()["avatar_url"] is None


def test_photo_of_exactly_2_mb_is_accepted(client, auth):
    data = PNG + b"\x00" * (2 * 1024 * 1024 - len(PNG))
    assert upload(client, auth, data).status_code == 200


def test_missing_file_is_rejected(client, auth):
    r = client.post("/api/settings/account/avatar", headers=auth)
    assert r.status_code == 422
    assert r.json() == {"detail": INVALID_IMAGE}


def test_no_photo_yet_returns_404(client, auth):
    assert client.get("/api/settings/account/avatar", headers=auth).status_code == 404


def test_invalid_photo_keeps_the_previous_photo(client, auth):
    url = upload(client, auth, PNG).json()["avatar_url"]
    assert upload(client, auth, b"nope", "x.png", "image/png").status_code == 422
    assert client.get("/api/settings/account", headers=auth).json()["avatar_url"] == url
    assert client.get(url, headers=auth).content == PNG
