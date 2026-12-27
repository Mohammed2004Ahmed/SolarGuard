"""Session 11: the trained image model behind the ImageClassifier interface, its preprocessing, the upload endpoint
with the model, and the training command (cross-validation without leakage, the joined model, the timing check).

Every test uses small models built here and photos generated in pytest's temporary folder: the real photos are
only read where stated, and models/ and backend/data are never read or written. The training-command test replaces
MobileNetV2 by a tiny feature extractor (colour averages), so no weights are downloaded.
"""

import importlib.util
import io
import json
import time
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select

keras = pytest.importorskip("keras")

from app.core import texts  # noqa: E402
from app.db.models import Alert, Inspection  # noqa: E402
from app.services.classifier import ClassificationFailed, ClassifierNotAvailable  # noqa: E402
from app.services.image_model import (  # noqa: E402
    CLASS_ORDER,
    IMAGE_SIZE,
    ModelClassifier,
    keras_to_tflite,
    load_image,
    open_image,
    top_class,
)
from tests.conftest import login  # noqa: E402
from tests.test_api_inspections import PNG, post  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
COLOURS = {  # a clearly different colour per class for the synthetic photos
    "Clean": (30, 60, 200), "Dusty": (190, 160, 110), "Bird Droppings": (240, 240, 240),
    "Physical Damage": (60, 60, 60), "Electrical Fault": (220, 40, 30),
}


def photo_bytes(rgb, size=(120, 90), fmt="JPEG", noise=0, seed=0, exif_orientation=None) -> bytes:
    from PIL import Image

    rng = np.random.default_rng(seed)
    arr = np.clip(np.array(rgb, dtype=float) + rng.normal(0, noise, (size[1], size[0], 3)), 0, 255).astype("uint8")
    im = Image.fromarray(arr, "RGB")
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        im.save(buf, fmt, exif=exif)
    else:
        im.save(buf, fmt)
    return buf.getvalue()


def colour_model(path: Path | None = None):
    """A tiny model with the real model's input and output: the average colour decides the class (nearest colour)."""
    inp = keras.Input((IMAGE_SIZE, IMAGE_SIZE, 3))
    x = keras.layers.Rescaling(1 / 255.0)(inp)
    x = keras.layers.GlobalAveragePooling2D()(x)
    dense = keras.layers.Dense(len(CLASS_ORDER), activation="softmax")
    model = keras.Model(inp, dense(x))
    centres = np.array([COLOURS[c] for c in CLASS_ORDER], dtype="float32") / 255.0
    w = 40.0 * centres.T                              # logits = 40 (c.x - |c|^2 / 2): nearest centre wins
    b = -20.0 * (centres ** 2).sum(axis=1)
    dense.set_weights([w, b])
    if path is not None:
        path.write_bytes(keras_to_tflite(model))   # stored like the real model (TensorFlow Lite)
    return model


# --- preprocessing -----------------------------------------------------------------------------------------------

def test_photos_become_224_by_224_rgb_values_0_to_255():
    for fmt in ("JPEG", "PNG", "WEBP"):
        a = load_image(photo_bytes((10, 200, 30), size=(300, 120), fmt=fmt))
        assert a.shape == (IMAGE_SIZE, IMAGE_SIZE, 3) and a.dtype == np.float32
        assert 0 <= a.min() and a.max() <= 255
        assert abs(a[..., 1].mean() - 200) < 3   # the whole photo is kept (resized, not cropped)


def test_camera_rotation_is_applied():
    upright = open_image(photo_bytes((90, 90, 90), size=(40, 20), exif_orientation=6))  # 90 degrees on camera
    assert upright.size == (20, 40)


def test_unreadable_photo_fails_cleanly():
    with pytest.raises(ClassificationFailed):
        load_image(PNG)  # valid PNG signature, no image inside
    with pytest.raises(ClassificationFailed):
        load_image(b"not an image")


def test_top_class_and_confidence_in_percent():
    p = np.zeros(len(CLASS_ORDER))
    p[CLASS_ORDER.index("Dusty")] = 0.91234
    assert top_class(p) == ("Dusty", 91.2)
    assert CLASS_ORDER == tuple(texts.CLASS_NAMES)


# --- the classifier ---------------------------------------------------------------------------------------------------

def test_model_classifier_uses_the_content_not_the_file_name(tmp_path):
    clf = ModelClassifier.from_file(colour_model(tmp_path / "m.tflite") and tmp_path / "m.tflite")
    for cls, rgb in COLOURS.items():
        r = clf.classify("clean_panel.jpg", photo_bytes(rgb, noise=8))   # the name says Clean: ignored
        assert r.class_name == cls
        assert r.is_demo is False and r.method == "model"
        assert 0 < r.confidence <= 100 and r.confidence == round(r.confidence, 1)


def test_classification_is_well_under_two_seconds(tmp_path):
    clf = ModelClassifier.from_file(colour_model(tmp_path / "m.tflite") and tmp_path / "m.tflite")
    data = photo_bytes(COLOURS["Dusty"], size=(4000, 3000), noise=5)  # a full-size phone photo
    t = time.perf_counter()
    clf.classify("x.jpg", data)
    assert time.perf_counter() - t < 2.0


def test_missing_or_wrong_model_file(tmp_path):
    with pytest.raises(ClassifierNotAvailable, match="train_image_model"):
        ModelClassifier.from_file(tmp_path / "none.tflite")
    (tmp_path / "bad.tflite").write_bytes(b"garbage")
    with pytest.raises(ClassifierNotAvailable, match="invalid"):
        ModelClassifier.from_file(tmp_path / "bad.tflite")
    inp = keras.Input((IMAGE_SIZE, IMAGE_SIZE, 3))
    three = keras.Model(inp, keras.layers.Dense(3, activation="softmax")(keras.layers.GlobalAveragePooling2D()(inp)))
    (tmp_path / "three.tflite").write_bytes(keras_to_tflite(three))
    with pytest.raises(ClassifierNotAvailable, match="3 outputs"):
        ModelClassifier.from_file(tmp_path / "three.tflite")


# --- the upload endpoint with the model ----------------------------------------------------------------------------

@pytest.fixture
def model_client(make_client, tmp_path):
    colour_model(tmp_path / "image_model.tflite")  # the path conftest gives paths.image_model
    # These tests are about the stored probability: the single-colour test photos are not panel photos, so the
    # Session 14 panel-surface check is switched off here (it is tested in tests/test_photo_assessment.py).
    from app.core.config import load_config

    checks = {**load_config().raw["photo_assessment"], "min_panel_share": 0.0}
    client = make_client(image_classifier="model", photo_assessment=checks)
    return client, login(client)


def test_analyze_with_the_model_stores_its_probability(model_client):
    client, headers = model_client
    r = post(client, headers, "IMG_0042.jpg", photo_bytes(COLOURS["Electrical Fault"], noise=6))  # no keyword
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["class_name"] == "Electrical Fault" and body["is_demo"] is False
    assert body["recommendation"] == texts.PANEL_INSPECTION_RECOMMENDATIONS["Electrical Fault"]
    assert body["alert"]["priority"] == "High"       # the same alert rules as before
    with client.app.state.session_factory() as db:
        insp = db.scalars(select(Inspection).where(Inspection.id == body["inspection_id"])).one()
        assert insp.confidence == body["confidence"] and insp.is_demo is False


def test_clean_photo_with_the_model_creates_no_alert(model_client):
    client, headers = model_client
    r = post(client, headers, "DSC_1.png", photo_bytes(COLOURS["Clean"], fmt="PNG"), content_type="image/png")
    assert r.status_code == 200 and r.json()["class_name"] == "Clean" and r.json()["alert"] is None


def test_unreadable_upload_with_the_model_stores_nothing(model_client):
    client, headers = model_client
    with client.app.state.session_factory() as db:
        before = (db.scalar(select(func.count()).select_from(Inspection)),
                  db.scalar(select(func.count()).select_from(Alert)))
    r = post(client, headers, "broken.png", PNG, content_type="image/png")
    assert r.status_code == 422 and r.json()["detail"] == texts.MSG_ANALYSIS_FAILED
    with client.app.state.session_factory() as db:
        after = (db.scalar(select(func.count()).select_from(Inspection)),
                 db.scalar(select(func.count()).select_from(Alert)))
    assert after == before


def test_missing_model_answers_with_the_message(make_client):
    client = make_client(image_classifier="model")  # no model file in the temporary folder
    headers = login(client)
    r = post(client, headers, "a.jpg", photo_bytes(COLOURS["Clean"]))
    assert r.status_code == 503 and r.json()["detail"] == texts.MSG_MODEL_NOT_AVAILABLE


# --- the training command ------------------------------------------------------------------------------------------

def _trainer():
    spec = importlib.util.spec_from_file_location("train_image_model", ROOT / "ml/images/train_image_model.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tiny_extractor():
    """Stand-in for MobileNetV2: the average colour of 4 x 4 regions, centred (48 numbers per photo)."""
    inp = keras.Input((IMAGE_SIZE, IMAGE_SIZE, 3))
    x = keras.layers.Rescaling(1 / 255.0, offset=-0.5)(inp)
    x = keras.layers.AveragePooling2D(pool_size=IMAGE_SIZE // 4)(x)
    return keras.Model(inp, keras.layers.Flatten()(x))


def varied_photo(rgb, seed) -> bytes:
    """The class colour with a random patch of another colour: photos of one class differ like real photos."""
    from PIL import Image, ImageDraw

    rng = np.random.default_rng(seed)
    im = Image.open(io.BytesIO(photo_bytes(rgb, size=(160, 120), noise=12, seed=seed))).convert("RGB")
    x0, y0 = int(rng.integers(0, 100)), int(rng.integers(0, 70))
    ImageDraw.Draw(im).rectangle([x0, y0, x0 + 55, y0 + 45], fill=tuple(int(v) for v in rng.integers(0, 256, 3)))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def _photo_set(root: Path, per_class: int = 6, duplicate: bool = True) -> dict:
    counts = {}
    for cls, rgb in COLOURS.items():
        folder = root / cls
        folder.mkdir(parents=True)
        for i in range(per_class):
            (folder / f"{cls} {i + 1}.jpeg").write_bytes(varied_photo(rgb, seed=10 * i + list(COLOURS).index(cls)))
        counts[cls] = per_class
    if duplicate:  # an exact copy under another name: must stay in one fold with its original
        src = root / "Dusty" / "Dusty 1.jpeg"
        (root / "Dusty" / "Dusty 7.jpeg").write_bytes(src.read_bytes())
        counts["Dusty"] += 1
    return counts


def _stats(path: Path, counts: dict) -> Path:
    path.write_text(json.dumps({"counts": counts, "total": sum(counts.values())}), encoding="utf-8")
    return path


def _run(tmp_path, trainer, images, stats):
    out = {k: tmp_path / f"out_{k}" for k in ("model.tflite", "metrics.json", "matrix.png")}
    code = trainer.main(["--images", str(images), "--stats", str(stats), "--output-model", str(out["model.tflite"]),
                         "--output-metrics", str(out["metrics.json"]), "--output-matrix", str(out["matrix.png"])])
    return code, out


def test_training_command_end_to_end(tmp_path, monkeypatch):
    trainer = _trainer()
    monkeypatch.setattr(trainer, "feature_extractor", _tiny_extractor)
    counts = _photo_set(tmp_path / "photos")
    folds = []
    real_sgkf = __import__("sklearn.model_selection", fromlist=["StratifiedGroupKFold"]).StratifiedGroupKFold

    class SpyKFold(real_sgkf):
        def split(self, X, y, groups):
            for tr, te in super().split(X, y, groups):
                folds.append((set(tr), set(te), groups))
                yield tr, te

    monkeypatch.setattr("sklearn.model_selection.StratifiedGroupKFold", SpyKFold)
    code, out = _run(tmp_path, trainer, tmp_path / "photos", _stats(tmp_path / "stats.json", counts))
    assert code == 0
    m = json.loads(out["metrics.json"].read_text(encoding="utf-8"))
    cv = m["cross_validation"]
    assert cv["folds"] == 25 and len(folds) == 25           # 5 folds x 5 repeats
    # the exact copy is found and never split between training and test
    names = sorted(sum(([p["a"], p["b"]] for p in m["near_identical_check"]["pairs"]), []))
    assert "Dusty/Dusty 1.jpeg" in names and "Dusty/Dusty 7.jpeg" in names
    for tr, te, groups in folds:
        assert not {groups[i] for i in tr} & {groups[i] for i in te}
    assert 0.6 <= cv["accuracy_mean"] <= 1.0 and set(cv["per_class"]) == set(CLASS_ORDER)
    assert 10 <= m["near_identical_check"]["groups"] < sum(counts.values())   # the copy (at least) is joined
    assert sum(sum(r) for r in cv["confusion_matrix_repeat_1"]) == sum(counts.values())
    assert m["photos"]["matches_dataset_stats"] is True
    assert m["final_model"]["stored_model_max_probability_difference"] < 1e-3
    assert m["inference"]["within_limit"] is True and m["inference"]["max_seconds_per_photo"] < 2.0
    assert out["matrix.png"].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # the saved file is what the backend loads, and it classifies the photos' content
    clf = ModelClassifier.from_file(out["model.tflite"])
    assert clf.classify("x.jpg", photo_bytes(COLOURS["Bird Droppings"], noise=10)).class_name == "Bird Droppings"


def test_training_stops_when_the_counts_differ_from_the_dashboard_stats(tmp_path, monkeypatch):
    trainer = _trainer()
    monkeypatch.setattr(trainer, "feature_extractor", _tiny_extractor)
    counts = _photo_set(tmp_path / "photos", duplicate=False)
    wrong = {**counts, "Clean": counts["Clean"] + 1}
    code, out = _run(tmp_path, trainer, tmp_path / "photos", _stats(tmp_path / "stats.json", wrong))
    assert code == 1 and not any(p.exists() for p in out.values())


def test_training_stops_below_five_photos_per_class(tmp_path, monkeypatch):
    trainer = _trainer()
    monkeypatch.setattr(trainer, "feature_extractor", _tiny_extractor)
    counts = _photo_set(tmp_path / "photos", per_class=4, duplicate=False)
    code, out = _run(tmp_path, trainer, tmp_path / "photos", _stats(tmp_path / "stats.json", counts))
    assert code == 1 and not any(p.exists() for p in out.values())


@pytest.mark.skipif(not (ROOT / "Data" / "Raw images").exists(), reason="photo folder not present")
def test_the_real_photo_folders_match_the_dashboard_stats(tmp_path):
    """Read-only: the training photos are the 73 counted for the Dashboard doughnut (25, 10, 10, 13, 15)."""
    trainer = _trainer()
    photos = trainer.list_photos(ROOT / "Data" / "Raw images")
    per = {c: sum(1 for _, k in photos if CLASS_ORDER[k] == c) for c in CLASS_ORDER}
    assert per == {"Clean": 25, "Dusty": 10, "Bird Droppings": 10, "Physical Damage": 13, "Electrical Fault": 15}
