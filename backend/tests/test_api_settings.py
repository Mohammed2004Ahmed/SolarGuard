import pytest

from tests.conftest import login

VALID = {"panel_count": 20, "location": "Amman, Jordan", "tariff_type": "Subsidized"}


def test_default_settings(client, auth):
    r = client.get("/api/settings/system", headers=auth)
    assert r.status_code == 200
    s = r.json()
    assert s["panel_count"] == 16
    assert s["capacity_kwp"] == pytest.approx(8.8)
    assert s["location"] == "Amman, Jordan"
    assert s["tariff_type"] == "Subsidized"
    assert len(s["options"]["locations"]) == 12
    assert all(loc.endswith(", Jordan") for loc in s["options"]["locations"])
    assert s["options"]["tariff_types"] == ["Subsidized", "Non-Subsidized"]


@pytest.mark.parametrize("panels,kwp", [(20, 11.0), (5, 2.75), (100, 55.0)])
def test_update_computes_capacity_on_server(client, auth, panels, kwp):
    r = client.put("/api/settings/system", headers=auth, json={**VALID, "panel_count": panels, "capacity_kwp": 999})
    assert r.status_code == 200
    assert r.json()["panel_count"] == panels
    assert r.json()["capacity_kwp"] == pytest.approx(kwp)


@pytest.mark.parametrize("bad", [3, 150, 16.5, "16"])
def test_rejects_invalid_panel_count(client, auth, bad):
    r = client.put("/api/settings/system", headers=auth, json={**VALID, "panel_count": bad})
    assert r.status_code == 422
    assert r.json()["detail"] == "Number of solar panels must be a whole number from 5 to 100."
    assert client.get("/api/settings/system", headers=auth).json()["panel_count"] == 16  # unchanged


def test_rejects_location_outside_jordan(client, auth):
    r = client.put("/api/settings/system", headers=auth, json={**VALID, "location": "Cairo, Egypt"})
    assert r.status_code == 422
    assert r.json()["detail"] == "Location must be one of the listed locations in Jordan."


def test_rejects_unknown_tariff(client, auth):
    r = client.put("/api/settings/system", headers=auth, json={**VALID, "tariff_type": "Industrial"})
    assert r.status_code == 422


def test_settings_persist_across_restart(make_client):
    first = make_client()
    headers = login(first)
    assert first.put("/api/settings/system", headers=headers, json=VALID).status_code == 200
    first.__exit__(None, None, None)

    second = make_client()  # new app, same database file = server restart
    s = second.get("/api/settings/system", headers=login(second)).json()
    assert s["panel_count"] == 20
    assert s["capacity_kwp"] == pytest.approx(11.0)


def test_settings_change_bumps_change_version(client, auth):
    v1 = client.get("/api/changes", headers=auth).json()["version"]
    client.put("/api/settings/system", headers=auth, json=VALID)
    v2 = client.get("/api/changes", headers=auth).json()["version"]
    assert v2 == v1 + 1
    assert client.get("/api/changes", headers=auth).json()["version"] == v2  # stable when nothing changed
