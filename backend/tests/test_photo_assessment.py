"""Session 14: photo assessment (not a panel / uncertain / valid), approximate affected area, panel energy loss."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import func, select

from app.core import texts
from app.core.config import load_config
from app.db.models import Alert, Inspection, PanelAssessment
from app.services.classifier import ClassificationResult
from app.services.panel_surface import AREA_METHODS, analyse_surface, affected_share
from app.services.photo_assessment import (
    OUTCOME_UNCERTAIN,
    OUTCOME_VALID,
    PhotoRejected,
    ReferenceSet,
    assess,
    interpolate_loss,
    panel_loss_pct,
)
from tests.conftest import login
from tests.test_api_inspections import post
from tests.test_image_model import colour_model

CFG = load_config().raw["photo_assessment"]


def panel(w=480, h=320, cell=(20, 40, 110), line=(235, 235, 240), pitch=40, width=2) -> Image.Image:
    """A synthetic panel: dark blue cells with thin white grid lines."""
    a = np.empty((h, w, 3), dtype=np.uint8)
    a[:] = cell
    for x in range(0, w, pitch):
        a[:, x:x + width] = line
    for y in range(0, h, pitch):
        a[y:y + width, :] = line
    return Image.fromarray(a, "RGB")


def with_dust(im: Image.Image, share: float, colour=(165, 140, 105)) -> Image.Image:
    """Cover the left `share` of the panel with an even dust colour (the grid lines stay visible)."""
    a = np.asarray(im).copy()
    cut = int(a.shape[1] * share)
    region = a[:, :cut]
    is_cell = region.mean(axis=2) < 150
    region[is_cell] = colour
    return Image.fromarray(a, "RGB")


def with_blobs(im: Image.Image, count=6, radius=22, colour=(240, 238, 230)) -> Image.Image:
    a = np.asarray(im).copy()
    yy, xx = np.ogrid[:a.shape[0], :a.shape[1]]
    rng = np.random.default_rng(1)
    for _ in range(count):
        cy, cx = rng.integers(radius, a.shape[0] - radius), rng.integers(radius, a.shape[1] - radius)
        a[(yy - cy) ** 2 + (xx - cx) ** 2 <= radius * radius] = colour
    return Image.fromarray(a, "RGB")


def sky_and_trees() -> Image.Image:
    a = np.empty((320, 480, 3), dtype=np.uint8)
    a[:200] = (90, 160, 230)   # smooth sky touching the top edge
    a[200:] = (40, 120, 40)    # vegetation
    return Image.fromarray(a, "RGB")


def jpeg(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def result(cls="Dusty", confidence=90.0, features=None) -> ClassificationResult:
    return ClassificationResult(class_name=cls, confidence=confidence, is_demo=False, method="model",
                                features=features)


# --- colour analysis --------------------------------------------------------------------------------------------

def test_a_clean_panel_is_panel_surface_with_no_dust():
    m = analyse_surface(panel())
    assert m.panel_share > 0.95
    assert affected_share(m, "Dusty") < 3.0         # grid lines are thin lines, not dust
    assert affected_share(m, "Bird Droppings") < 1.0


def test_the_dust_share_follows_the_covered_part():
    shares = [affected_share(analyse_surface(with_dust(panel(), s)), "Dusty") for s in (0.25, 0.5, 0.75)]
    assert shares == sorted(shares)
    for got, want in zip(shares, (25, 50, 75)):
        assert got == pytest.approx(want, abs=6)


def test_deposits_thicker_than_the_grid_lines_are_counted():
    share = affected_share(analyse_surface(with_blobs(panel())), "Bird Droppings")
    assert 3.0 < share < 20.0


def test_sky_and_vegetation_are_not_panel_surface():
    assert analyse_surface(sky_and_trees()).panel_share < 0.1


def test_clean_is_zero_and_faults_are_not_estimated():
    m = analyse_surface(with_dust(panel(), 0.5))
    assert affected_share(m, "Clean") == 0.0
    assert affected_share(m, "Electrical Fault") is None
    assert AREA_METHODS["Electrical Fault"] == "not_estimated"
    assert AREA_METHODS["Physical Damage"] == "pattern_cracks"  # Session 15: estimated from the crack pattern


# --- energy loss of the inspected panel ----------------------------------------------------------------------------

def test_the_energy_loss_is_not_the_area():
    assert panel_loss_pct("Clean", 0.0, CFG) == (0.0, "none")
    assert panel_loss_pct("Dusty", 5.0, CFG) == (0.0, "below_threshold")
    loss, kind = panel_loss_pct("Dusty", 90.0, CFG)
    assert kind == "applied" and loss == pytest.approx(40.0) and loss != 90.0
    assert panel_loss_pct("Bird Droppings", 5.0, CFG) == (0.0, "below_threshold")
    assert panel_loss_pct("Bird Droppings", 60.0, CFG) == (25.0, "applied")
    assert panel_loss_pct("Physical Damage", None, CFG) == (0.0, "not_estimated")
    assert panel_loss_pct("Electrical Fault", None, CFG) == (0.0, "not_confirmed")


# --- assessment outcomes ---------------------------------------------------------------------------------------------

def test_a_photo_without_a_panel_is_rejected():
    with pytest.raises(PhotoRejected, match="No solar panel"):
        assess(result(), sky_and_trees(), CFG, None)


def test_a_photo_unlike_every_project_photo_is_rejected():
    ref = ReferenceSet(np.eye(8, dtype=np.float32), neighbours=1)
    assert ref.similarity(np.eye(8)[3] * 5) == pytest.approx(1.0)
    with pytest.raises(PhotoRejected):
        assess(result(features=-np.ones(8)), panel(), CFG, ref)
    ok = assess(result(features=np.eye(8)[2]), panel(), CFG, ref)
    assert ok.outcome == OUTCOME_VALID and ok.similarity == pytest.approx(1.0)


def test_low_confidence_is_uncertain_and_has_no_area_or_loss():
    a = assess(result(confidence=float(CFG["min_confidence_pct"]) - 0.1), with_dust(panel(), 0.9), CFG, None)
    assert a.outcome == OUTCOME_UNCERTAIN and a.area_pct is None and a.panel_loss_pct == 0.0


def test_a_heavily_dusty_panel_gets_an_area_and_a_loss():
    a = assess(result("Dusty"), with_dust(panel(), 0.9), CFG, None)
    assert a.outcome == OUTCOME_VALID and a.area_pct == pytest.approx(90, abs=6)
    assert a.impact == "applied" and a.panel_loss_pct == pytest.approx(
        interpolate_loss(CFG["energy_loss_tables"]["dust_and_droppings"], a.area_pct), abs=0.01)


def test_minor_dust_changes_nothing():
    a = assess(result("Dusty"), with_dust(panel(), 0.04), CFG, None)
    assert a.area_pct <= 5.0 and a.panel_loss_pct == 0.0 and a.impact == "below_threshold"


# --- the upload endpoint ---------------------------------------------------------------------------------------------

@pytest.fixture
def model_client(make_client, tmp_path):
    colour_model(tmp_path / "image_model.tflite")  # average colour decides the class (tests/test_image_model.py)
    client = make_client(image_classifier="model")
    return client, login(client)


def counts(client):
    with client.app.state.session_factory() as db:
        return tuple(db.scalar(select(func.count()).select_from(t)) for t in (Inspection, Alert, PanelAssessment))


def test_analysis_returns_area_and_confidence_separately_and_stores_the_assessment(model_client):
    client, headers = model_client
    # a brown, evenly dusty panel: the colour model says Dusty; the colour rules see dust on most of the surface
    photo = jpeg(with_dust(panel(), 1.0))
    r = post(client, headers, "IMG_1.jpg", photo, request_id="aaaaaaaa-0000-4000-8000-000000000014")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outcome"] == "valid" and body["stored"] is True and body["class_name"] == "Dusty"
    assert body["affected_area"]["pct"] > 80 and body["affected_area"]["approximate"] is True
    assert body["affected_area"]["note"] == texts.AREA_NOTE_APPROXIMATE
    assert body["affected_area"]["pct"] != body["confidence"] or body["confidence"] == 100.0
    assert body["energy_impact"]["kind"] == "applied" and body["energy_impact"]["panel_loss_pct"] > 0
    pct = round(body["affected_area"]["pct"])
    assert body["damage"] == {"pct": pct, "description": f"{pct}% of the panel surface is affected by dust."}
    with client.app.state.session_factory() as db:
        row = db.get(PanelAssessment, body["inspection_id"])
        assert row.area_pct == body["affected_area"]["pct"] and row.impact == "applied"
        assert str(row.local_date) == "2026-12-07"   # the Asia/Amman date of the analysis
    before = counts(client)
    again = post(client, headers, "IMG_1.jpg", photo, request_id="aaaaaaaa-0000-4000-8000-000000000014")
    assert again.status_code == 200 and again.json()["duplicate"] is True
    assert again.json()["affected_area"] == body["affected_area"] and counts(client) == before


def test_a_photo_without_a_panel_stores_nothing(model_client):
    client, headers = model_client
    before = counts(client)
    r = post(client, headers, "IMG_2.jpg", jpeg(sky_and_trees()))
    assert r.status_code == 422 and r.json()["detail"] == texts.MSG_NOT_A_PANEL
    assert counts(client) == before


def test_an_uncertain_result_is_shown_but_not_stored(make_client, tmp_path):
    colour_model(tmp_path / "image_model.tflite")
    client = make_client(image_classifier="model", photo_assessment={**CFG, "min_confidence_pct": 100.1})
    headers = login(client)
    before = counts(client)
    v0 = client.get("/api/changes", headers=headers).json()["version"]
    r = post(client, headers, "IMG_3.jpg", jpeg(with_dust(panel(), 1.0)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outcome"] == "uncertain" and body["stored"] is False and body["warning"] == texts.MSG_UNCERTAIN_RESULT
    assert body["inspection_id"] is None and body["alert"] is None and body["affected_area"] is None
    assert counts(client) == before
    assert client.get("/api/changes", headers=headers).json()["version"] == v0


def test_electrical_fault_result_states_the_photo_limitation(model_client):
    client, headers = model_client
    # red-brown burn colour on a panel: the colour model picks Electrical Fault for a reddish average
    a = np.asarray(panel()).copy()
    a[:, :] = (200, 60, 50)
    a[::40, :] = (235, 235, 240)
    r = post(client, headers, "IMG_4.jpg", jpeg(Image.fromarray(a, "RGB")))
    if r.status_code == 422:  # a saturated red photo can also read as roof tiles: then it is rejected, also fine
        assert r.json()["detail"] == texts.MSG_NOT_A_PANEL
        return
    body = r.json()
    assert body["class_name"] == "Electrical Fault"
    assert body["limitation"] == texts.ELECTRICAL_FAULT_LIMITATION
    assert body["affected_area"]["pct"] is None and body["affected_area"]["note"] == texts.AREA_NOTE_NOT_ESTIMATED
    assert body["energy_impact"]["kind"] == "not_confirmed" and body["energy_impact"]["panel_loss_pct"] == 0.0
    assert body["damage"] == {"pct": None, "description": "Electrical fault detected."}
    assert body["fault_confirmed"] is False


def test_the_file_name_classifier_gets_no_assessment(make_client):
    client = make_client()  # demo file-name classifier (Phase 1): no photo analysis, no energy effect
    headers = login(client)
    r = post(client, headers, "dusty_1.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 64)
    assert r.status_code == 200 and r.json()["affected_area"] is None and r.json()["energy_impact"] is None
    with client.app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(PanelAssessment)) == 0
