from pathlib import Path

import pytest

from app.core.config import PROJECT_ROOT, load_config
from app.core.texts import CLASS_NAMES
from app.demo.dataset import load_demo_dataset
from app.services.classifier import (
    ClassificationFailed,
    ClassifierNotAvailable,
    FilenameClassifier,
    ImageClassifier,
    class_from_filename,
    make_image_classifier,
    random_demo_confidence,
)


@pytest.fixture(scope="module")
def dataset():
    return load_demo_dataset(load_config().path("demo_dataset"))


@pytest.mark.parametrize(
    "name,expected",
    [
        ("dusty_1.jpg", "Dusty"),
        ("Dusty 1.jpeg", "Dusty"),
        ("DUST.PNG", "Dusty"),
        ("Clean_3.jpg", "Clean"),
        ("Bird Droppings 10.jpeg", "Bird Droppings"),
        ("bird_droppings_2.webp", "Bird Droppings"),
        ("Physical_Damage_13.jpg", "Physical Damage"),
        ("electrical fault 7.png", "Electrical Fault"),
        (r"C:\photos\dusty_1.jpg", "Dusty"),
    ],
)
def test_class_from_filename(name, expected):
    assert class_from_filename(name) == expected


@pytest.mark.parametrize(
    "name", ["panel.jpg", "IMG_0001.jpeg", "", "clean_and_dusty.jpg", "photo.dust", "panel.clean", ".jpg"]
)
def test_unknown_or_ambiguous_name_fails_with_spec_message(name):
    with pytest.raises(ClassificationFailed) as exc:
        class_from_filename(name)
    assert str(exc.value) == "Analysis failed. Please try again."


def test_filename_classifier_returns_random_demo_confidence(dataset):
    clf = FilenameClassifier(dataset)
    assert isinstance(clf, ImageClassifier)
    r = clf.classify("dusty_1.jpg")
    assert r.class_name == "Dusty"
    assert 88.0 <= r.confidence <= 98.0
    assert r.confidence == round(r.confidence, 1)  # one decimal
    assert r.is_demo is True  # a demonstration value, not a model measurement
    assert r.method == "filename"


def test_demo_confidence_range_is_88_to_98_inclusive_with_one_decimal():
    assert random_demo_confidence(lambda lo, hi: lo) == 88.0
    assert random_demo_confidence(lambda lo, hi: hi) == 98.0
    assert random_demo_confidence(lambda lo, hi: 914) == 91.4
    seen = {random_demo_confidence() for _ in range(3000)}
    assert all(88.0 <= v <= 98.0 and v == round(v, 1) for v in seen)
    assert len(seen) > 50  # really random, not a fixed value


def test_every_classification_draws_a_new_value_and_the_class_is_unchanged(dataset):
    draws = iter([880, 980, 962])
    clf = FilenameClassifier(dataset, randint=lambda lo, hi: next(draws))
    results = [clf.classify(n) for n in ("Dusty 1.jpeg", "Clean 3.jpeg", "Electrical Fault 2.jpeg")]
    assert [(r.class_name, r.confidence) for r in results] == [
        ("Dusty", 88.0), ("Clean", 98.0), ("Electrical Fault", 96.2)]


def test_failed_classification_draws_no_value(dataset):
    calls = []
    clf = FilenameClassifier(dataset, randint=lambda lo, hi: calls.append(1) or 900)
    with pytest.raises(ClassificationFailed):
        clf.classify("IMG_0001.jpeg")
    assert calls == []


def test_factory_selects_filename_classifier(dataset, tmp_path):
    assert isinstance(make_image_classifier(load_config(overrides={"image_classifier": "filename"}), dataset),
                      FilenameClassifier)
    base = load_config()
    missing = {**base.raw["paths"], "image_model": str(tmp_path / "no_model.keras")}  # never the real models/ file
    with pytest.raises(ClassifierNotAvailable, match="train_image_model"):
        make_image_classifier(load_config(overrides={"image_classifier": "model", "paths": missing}), dataset)


RAW_IMAGES = PROJECT_ROOT / "Data" / "Raw images"


@pytest.mark.skipif(not RAW_IMAGES.exists(), reason="photo folder not present")
def test_every_real_photo_name_maps_to_its_folder(dataset):
    """The 73 photos in Data/Raw images are classified into the class of their folder."""
    clf = FilenameClassifier(dataset)
    seen = 0
    for folder in RAW_IMAGES.iterdir():
        if not folder.is_dir():
            continue
        expected = folder.name.replace("_", " ")
        assert expected in CLASS_NAMES
        for photo in folder.iterdir():
            assert clf.classify(photo.name).class_name == expected, photo.name
            seen += 1
    assert seen == 73
