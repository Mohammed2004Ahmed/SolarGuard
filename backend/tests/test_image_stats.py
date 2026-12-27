"""models/dataset_stats.json from the photo folders (spec §5.5.2, §9.2, U2)."""

import json
import subprocess
import sys

import pytest

from app.core.config import PROJECT_ROOT, load_config
from app.services.dashboard import read_dataset_stats
from app.services.image_stats import ImageSetError, count_class_images, stats_document, write_stats


def make_folders(root, counts, ext=".jpeg"):
    for name, n in counts.items():
        d = root / name
        d.mkdir(parents=True)
        for i in range(n):
            (d / f"img_{i}{ext}").write_bytes(b"x")
    return root


@pytest.mark.skipif(not (PROJECT_ROOT / "Data" / "Raw images").exists(), reason="photo folder not present")
def test_counts_real_photo_folders_match_spec():
    cfg = load_config()
    result = count_class_images(cfg.path("raw_images"), 5, 10)
    assert result.counts == {"Clean": 25, "Dusty": 10, "Bird Droppings": 10, "Physical Damage": 13, "Electrical Fault": 15}
    assert result.total == 73
    assert result.warnings == []


def test_committed_stats_file_matches_folders():
    cfg = load_config()
    stats = read_dataset_stats(cfg.path("dataset_stats"))
    assert stats["total"] == 73
    assert [c["count"] for c in stats["classes"]] == [25, 10, 10, 13, 15]
    assert round(stats["classes"][0]["percent"], 1) == 34.2


def test_only_image_files_count_and_underscore_names_match(tmp_path):
    root = make_folders(tmp_path / "imgs", {"clean": 6, "Dusty": 6, "Bird_Droppings": 6, "Physical Damage": 6, "ELECTRICAL FAULT": 6})
    (root / "clean" / "notes.txt").write_text("x")
    (root / "clean" / "photo.PNG").write_bytes(b"x")
    (root / "clean" / "photo.webp").write_bytes(b"x")
    result = count_class_images(root, 5, 10)
    assert result.counts["Clean"] == 8
    assert result.counts["Bird Droppings"] == 6
    assert len(result.warnings) == 5


def test_too_few_images_stops_and_writes_nothing(tmp_path):
    root = make_folders(tmp_path / "imgs", {"Clean": 6, "Dusty": 4, "Bird Droppings": 6, "Physical Damage": 6})
    with pytest.raises(ImageSetError) as e:
        count_class_images(root, 5, 10)
    assert "Dusty (4)" in str(e.value) and "Electrical Fault (0)" in str(e.value)


def test_written_file_is_read_by_dashboard(tmp_path):
    root = make_folders(tmp_path / "imgs", {"Clean": 10, "Dusty": 10, "Bird Droppings": 10, "Physical Damage": 10, "Electrical Fault": 10})
    out = tmp_path / "models" / "dataset_stats.json"
    write_stats(out, stats_document(count_class_images(root, 5, 10), "imgs"))
    raw = json.loads(out.read_text(encoding="utf-8"))
    assert raw["total"] == 50 and set(raw) >= {"counts", "total"}
    assert read_dataset_stats(out)["classes"][0]["percent"] == pytest.approx(20.0)


@pytest.mark.skipif(not (PROJECT_ROOT / "Data" / "Raw images").exists(), reason="photo folder not present")
def test_command_runs_and_reproduces_committed_file(tmp_path):
    """The one-command script prints the counts and produces exactly the committed content (no timestamps
    or absolute paths). Writes to a temp file so the real models/dataset_stats.json is never touched."""
    out = tmp_path / "dataset_stats.json"
    r = subprocess.run([sys.executable, str(PROJECT_ROOT / "ml" / "images" / "dataset_stats.py"), "--output", str(out)],
                       capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "Total: 73" in r.stdout
    assert out.read_bytes() == load_config().path("dataset_stats").read_bytes()
