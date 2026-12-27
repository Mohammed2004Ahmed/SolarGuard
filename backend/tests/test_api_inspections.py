"""POST /inspections/analyze (spec §5.5.1, §5.6, §9.4)."""

import uuid

import pytest
from sqlalchemy import func, select

from app.core.config import PROJECT_ROOT
from app.db.models import Alert, Inspection

RAW = PROJECT_ROOT / "Data" / "Raw images"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64


def photo(name):
    folder = {"Dusty": "Dusty", "Clean": "Clean", "Bird": "Bird Droppings", "Physical": "Physical Damage", "Electrical": "Electrical Fault"}[name.split()[0]]
    path = RAW / folder / name
    if not path.exists():
        # The photo set is not distributed with the repository (see README, "Datasets"): skip, as the other photo tests do.
        pytest.skip("photo folder not present (Data/Raw images)")
    return path.read_bytes()


def rid():
    return str(uuid.uuid4())


def post(client, headers, filename, data, request_id=None, content_type="image/jpeg"):
    return client.post(
        "/api/inspections/analyze", headers=headers,
        files={"file": (filename, data, content_type)}, data={"request_id": request_id or rid()},
    )


def counts(client):
    with client.app.state.session_factory() as db:
        return (db.scalar(select(func.count()).select_from(Inspection)), db.scalar(select(func.count()).select_from(Alert)))


def version(client, headers):
    return client.get("/api/changes", headers=headers).json()["version"]


def test_requires_login(client):
    assert client.post("/api/inspections/analyze").status_code == 401


def test_dusty_photo_stores_inspection_and_medium_alert(client, auth):
    i0, a0 = counts(client)
    v0 = version(client, auth)
    r = post(client, auth, "Dusty 1.jpeg", photo("Dusty 1.jpeg"))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["class_name"] == "Dusty"
    # Temporary demonstration value (C59): 88.0-98.0 with one decimal, flagged demo.
    assert 88.0 <= b["confidence"] <= 98.0 and b["confidence"] == round(b["confidence"], 1) and b["is_demo"] is True
    assert b["recommendation"] == "Cleaning the panel to remove accumulated dust is recommended."
    assert b["alert"]["priority"] == "Medium"
    assert b["alert"]["title"] == "Panel Dust Accumulation Detected"
    assert b["alert"]["description"] == f"The system detected a dusty panel with {b['confidence']:.1f}% confidence."
    assert b["active_count"] == a0 + 1
    assert counts(client) == (i0 + 1, a0 + 1)
    assert version(client, auth) > v0
    # the new alert is at the top of Alerts and is the Dashboard Latest Alert
    alerts = client.get("/api/alerts", headers=auth).json()
    assert alerts["alerts"][0]["id"] == b["alert"]["id"] and alerts["active_count"] == a0 + 1
    latest = client.get("/api/dashboard", headers=auth).json()["cards"]["latest_alert"]["data"]
    assert latest["id"] == b["alert"]["id"]


def test_clean_photo_creates_no_alert(client, auth):
    i0, a0 = counts(client)
    b = post(client, auth, "Clean 1.jpeg", photo("Clean 1.jpeg")).json()
    assert b["class_name"] == "Clean" and b["alert"] is None
    assert b["recommendation"] == "The panel is in good condition and does not require any action."
    assert counts(client) == (i0 + 1, a0)


@pytest.mark.parametrize("name,cls,priority", [
    ("Bird Droppings 1.jpeg", "Bird Droppings", "Medium"),
    ("Physical Damage 1.jpeg", "Physical Damage", "High"),
    ("Electrical Fault 1.jpeg", "Electrical Fault", "High"),
])
def test_other_classes(client, auth, name, cls, priority):
    b = post(client, auth, name, photo(name)).json()
    assert b["class_name"] == cls and b["alert"]["priority"] == priority


def test_name_without_keyword_fails_and_stores_nothing(client, auth):
    before = counts(client)
    v0 = version(client, auth)
    r = post(client, auth, "IMG_2041.jpeg", photo("Dusty 1.jpeg"))
    assert r.status_code == 422 and r.json()["detail"] == "Analysis failed. Please try again."
    assert counts(client) == before
    assert version(client, auth) == v0


@pytest.mark.parametrize("filename,data", [
    ("dusty.txt", b"hello, not an image"),
    ("dusty.jpg", b""),
    ("dusty.gif", b"GIF89a" + b"\x00" * 40),
])
def test_invalid_image_rejected_and_stores_nothing(client, auth, filename, data):
    before = counts(client)
    r = post(client, auth, filename, data)
    assert r.status_code == 422
    assert r.json()["detail"] == "Please select a valid image file (JPG, PNG or WEBP, up to 10 MB)."
    assert counts(client) == before


def test_too_large_image_rejected(client, auth):
    big = b"\xff\xd8\xff" + b"\x00" * (10 * 1024 * 1024)
    r = post(client, auth, "dusty_big.jpg", big)
    assert r.status_code == 422 and "up to 10 MB" in r.json()["detail"]


@pytest.mark.parametrize("data", [PNG, WEBP])
def test_png_and_webp_accepted(client, auth, data):
    assert post(client, auth, "bird_test.img", data).json()["class_name"] == "Bird Droppings"


def test_missing_file_or_request_id(client, auth):
    r = client.post("/api/inspections/analyze", headers=auth, data={"request_id": rid()})
    assert r.status_code == 422 and "valid image" in r.json()["detail"]
    r = client.post("/api/inspections/analyze", headers=auth, files={"file": ("dusty.jpg", photo("Dusty 1.jpeg"), "image/jpeg")})
    assert r.status_code == 422 and r.json()["detail"] == "A valid request id is required."


def test_same_request_id_twice_stores_once(client, auth):
    before = counts(client)
    request_id = rid()
    first = post(client, auth, "Dusty 2.jpeg", photo("Dusty 2.jpeg"), request_id).json()
    second = post(client, auth, "Dusty 2.jpeg", photo("Dusty 2.jpeg"), request_id).json()
    assert first["duplicate"] is False and second["duplicate"] is True
    assert second["inspection_id"] == first["inspection_id"] and second["alert"]["id"] == first["alert"]["id"]
    assert counts(client) == (before[0] + 1, before[1] + 1)


def test_each_new_request_is_its_own_inspection(client, auth):
    before = counts(client)
    post(client, auth, "Dusty 3.jpeg", photo("Dusty 3.jpeg"))
    post(client, auth, "Dusty 3.jpeg", photo("Dusty 3.jpeg"))
    assert counts(client) == (before[0] + 2, before[1] + 2)


@pytest.mark.skipif(not RAW.exists(), reason="photo folder not present")
def test_every_real_photo_is_classified_by_its_folder(client, auth):
    """All 73 photos: the file name gives the folder's class (Phase 1 rule)."""
    from app.core import texts
    for folder in RAW.iterdir():
        for f in folder.iterdir():
            b = post(client, auth, f.name, f.read_bytes()).json()
            assert b["class_name"] == texts.FOLDER_TO_CLASS.get(folder.name, folder.name), f.name


def test_inspection_and_alert_saved_together(client, auth, monkeypatch):
    """If storing fails, neither the inspection nor the alert is kept (spec §5.6)."""
    import app.services.inspections as svc

    def boom(db):
        raise RuntimeError("disk full")

    monkeypatch.setattr(svc, "bump_change_version", boom)
    before = counts(client)
    with pytest.raises(RuntimeError):
        post(client, auth, "Dusty 4.jpeg", photo("Dusty 4.jpeg"))
    assert counts(client) == before


def test_confidence_is_a_demo_value_from_88_to_98_for_all_five_classes(client, auth):
    """C59 (replaces the fixed Demo Dataset value for new analyses): class unchanged, confidence random
    in 88.0-98.0 with one decimal, flagged is_demo (a demonstration value, not a model measurement)."""
    for name, cls in (("Clean 2.jpeg", "Clean"), ("Dusty 2.jpeg", "Dusty"), ("Bird Droppings 2.jpeg", "Bird Droppings"),
                      ("Physical Damage 2.jpeg", "Physical Damage"), ("Electrical Fault 2.jpeg", "Electrical Fault")):
        b = post(client, auth, name, photo(name)).json()
        assert b["class_name"] == cls
        assert 88.0 <= b["confidence"] <= 98.0 and b["confidence"] == round(b["confidence"], 1)
        assert b["is_demo"] is True


def test_each_new_analysis_gets_its_own_random_confidence_stored_with_it(client, auth):
    """C59: a new value for every new analysis; the stored inspection and its alert use that value."""
    values = []
    for _ in range(12):
        b = post(client, auth, "Dusty 1.jpeg", photo("Dusty 1.jpeg")).json()
        values.append(b["confidence"])
        with client.app.state.session_factory() as db:
            assert db.get(Inspection, b["inspection_id"]).confidence == b["confidence"]
        assert f"{b['confidence']:.1f}% confidence" in b["alert"]["description"]
    assert all(88.0 <= v <= 98.0 for v in values)
    assert len(set(values)) > 1  # not a fixed number


def test_repeated_request_returns_the_stored_confidence_not_a_new_one(client, auth):
    request_id = rid()
    first = post(client, auth, "Bird Droppings 1.jpeg", photo("Bird Droppings 1.jpeg"), request_id).json()
    for _ in range(3):
        again = post(client, auth, "Bird Droppings 1.jpeg", photo("Bird Droppings 1.jpeg"), request_id).json()
        assert again["duplicate"] is True and again["confidence"] == first["confidence"]


def test_history_keeps_each_analysis_confidence(client, auth):
    """Reading data back (refresh) never draws new values: the newest stored inspection is unchanged."""
    b = post(client, auth, "Physical Damage 1.jpeg", photo("Physical Damage 1.jpeg")).json()
    for _ in range(3):
        alerts = client.get("/api/alerts", headers=auth).json()["alerts"]
        assert alerts[0]["description"] == b["alert"]["description"]
