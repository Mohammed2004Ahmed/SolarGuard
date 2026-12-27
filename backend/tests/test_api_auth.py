from sqlalchemy import select

from app.db.models import User
from tests.conftest import login


def test_docs_page_opens(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_login_success_returns_token_and_user(client):
    r = client.post("/api/auth/login", json={"email": "admin@solarguard.com", "password": "123456"})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["token_type"] == "bearer"
    assert body["user"]["name"] == "Mohammed Ahmed"
    assert body["user"]["email"] == "admin@solarguard.com"
    assert body["expires_at"] == "2026-12-07T15:30:00Z"  # 8 hours after the fake clock


def test_login_email_case_insensitive(client):
    login(client, email="ADMIN@SolarGuard.com")


def test_wrong_password_or_email(client):
    for email, pw in [("admin@solarguard.com", "wrong"), ("other@solarguard.com", "123456")]:
        r = client.post("/api/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 401
        assert r.json()["detail"] == "Invalid email or password."


def test_login_validation_messages(client):
    cases = [
        ({"email": "", "password": "123456"}, "Email is required."),
        ({"email": "admin@solarguard.com", "password": ""}, "Password is required."),
        ({"email": "admin", "password": "123456"}, "Please enter a valid email address."),
        ({}, "Email is required."),
    ]
    for body, msg in cases:
        r = client.post("/api/auth/login", json=body)
        assert r.status_code == 422
        assert r.json()["detail"] == msg


def test_me_returns_name(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200
    assert r.json() == {"id": 1, "name": "Mohammed Ahmed", "email": "admin@solarguard.com", "avatar_url": None}


def test_protected_endpoints_need_token(client):
    for path in ["/api/auth/me", "/api/settings/system", "/api/dashboard", "/api/changes"]:
        assert client.get(path).status_code == 401, path
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_token_expires_after_8_hours(client, clock):
    headers = login(client)
    clock.advance(hours=7, minutes=59)
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    clock.advance(minutes=1)
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_password_is_stored_as_bcrypt_hash(client):
    with client.app.state.session_factory() as db:
        user = db.scalars(select(User)).one()
    assert user.password_hash != "123456"
    assert user.password_hash.startswith("$2b$")
    assert user.email == "admin@solarguard.com"
