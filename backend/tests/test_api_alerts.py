"""GET /alerts and DELETE /alerts/{id} (spec §7, §9.5, §15.1)."""

import uuid

from sqlalchemy import func, select

from app.db.models import Alert
from tests.conftest import login
from tests.test_api_inspections import photo, post


def test_requires_login(client):
    assert client.get("/api/alerts").status_code == 401
    assert client.delete("/api/alerts/x").status_code == 401


def test_seeded_alerts_listed_newest_first(client, auth):
    body = client.get("/api/alerts", headers=auth).json()
    assert body["error"] is None
    assert body["active_count"] == len(body["alerts"]) >= 1
    times = [a["created_at"] for a in body["alerts"]]
    assert times == sorted(times, reverse=True)
    a = body["alerts"][0]
    assert set(a) >= {"id", "priority", "title", "description", "recommendation", "created_at", "is_demo"}


def test_delete_lowers_count_and_persists(make_client):
    client = make_client()
    auth = login(client)
    body = client.get("/api/alerts", headers=auth).json()
    n = body["active_count"]
    target = body["alerts"][0]["id"]
    v0 = client.get("/api/changes", headers=auth).json()["version"]
    r = client.delete(f"/api/alerts/{target}", headers=auth)
    assert r.status_code == 200 and r.json() == {"deleted": target, "active_count": n - 1}
    after = client.get("/api/alerts", headers=auth).json()
    assert after["active_count"] == n - 1 and target not in [a["id"] for a in after["alerts"]]
    assert [a["id"] for a in after["alerts"]] == [a["id"] for a in body["alerts"][1:]]  # others untouched
    assert client.get("/api/changes", headers=auth).json()["version"] > v0
    # survives a backend restart (not re-seeded)
    client.__exit__(None, None, None)
    client2 = make_client()
    assert client2.get("/api/alerts", headers=login(client2)).json()["active_count"] == n - 1


def test_delete_unknown_id_is_404_and_changes_nothing(client, auth):
    n = client.get("/api/alerts", headers=auth).json()["active_count"]
    r = client.delete(f"/api/alerts/{uuid.uuid4()}", headers=auth)
    assert r.status_code == 404 and r.json()["detail"] == "Alert not found."
    assert client.get("/api/alerts", headers=auth).json()["active_count"] == n


def test_delete_other_users_alert_is_404(client, auth):
    with client.app.state.session_factory() as db:
        from datetime import datetime
        from app.db.models import User
        other = User(email="other@example.com", password_hash="x", name="Other", phone="", created_at=datetime(2026, 1, 1))
        db.add(other)
        db.flush()
        a = Alert(user_id=other.id, source="image", priority="Low", title="t", description="d", recommendation="r",
                  created_at=datetime(2026, 12, 1), is_demo=True)
        db.add(a)
        db.commit()
        alert_id = a.id
    assert client.delete(f"/api/alerts/{alert_id}", headers=auth).status_code == 404
    with client.app.state.session_factory() as db:
        assert db.get(Alert, alert_id) is not None


def test_new_alert_on_top_and_count_matches_analyze(client, auth):
    b = post(client, auth, "Electrical Fault 3.jpeg", photo("Electrical Fault 3.jpeg")).json()
    alerts = client.get("/api/alerts", headers=auth).json()
    assert alerts["alerts"][0]["id"] == b["alert"]["id"]
    assert alerts["active_count"] == b["active_count"]


def test_all_deleted_gives_empty_list(client, auth):
    for a in client.get("/api/alerts", headers=auth).json()["alerts"]:
        assert client.delete(f"/api/alerts/{a['id']}", headers=auth).status_code == 200
    body = client.get("/api/alerts", headers=auth).json()
    assert body == {"alerts": [], "active_count": 0, "error": None}
    assert client.get("/api/dashboard", headers=auth).json()["cards"]["latest_alert"]["data"] is None


def test_real_data_source_lists_nothing_invented(make_client):
    # Real mode without prepared energy files: no Demo Dataset alert is seeded or shown, nothing is invented.
    client = make_client(data_source="real")
    body = client.get("/api/alerts", headers=login(client)).json()
    assert body == {"alerts": [], "active_count": 0, "error": None}
