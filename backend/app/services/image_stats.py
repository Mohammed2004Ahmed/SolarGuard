"""Training-image statistics for the Dashboard doughnut (spec §5.5.2, §9.2, U2).

Counts the photos in the class folders (default `Data/Raw images/<class>/`) and writes
`models/dataset_stats.json` as {"counts": {...}, "total": N, ...}. Real folder counts, never invented.
Session 8 regenerates the file from the training step with the same form.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core import texts

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


class ImageSetError(RuntimeError):
    """The image set breaks the minimum rule; nothing is written."""


@dataclass
class ImageSetResult:
    counts: dict[str, int]
    warnings: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _normalise(name: str) -> str:
    return " ".join(name.replace("_", " ").split()).lower()


def count_class_images(root: Path, min_per_class: int, warn_per_class: int) -> ImageSetResult:
    """Count image files per class folder. Folder names match class names case-insensitively, with
    underscores treated as spaces ("Bird_Droppings" = "Bird Droppings")."""
    if not root.is_dir():
        raise ImageSetError(f"Image folder not found: {root}")
    folders = {_normalise(p.name): p for p in root.iterdir() if p.is_dir()}
    counts: dict[str, int] = {}
    for cls in texts.CLASS_NAMES:
        folder = folders.get(_normalise(cls))
        if folder is None:
            counts[cls] = 0
            continue
        counts[cls] = sum(1 for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS)

    too_few = [f"{cls} ({n})" for cls, n in counts.items() if n < min_per_class]
    if too_few:
        raise ImageSetError(
            f"Each class needs at least {min_per_class} images; too few: {', '.join(too_few)}. Nothing was written."
        )
    warnings = [
        f"Class {cls} has only {n} images (fewer than {warn_per_class})."
        for cls, n in counts.items() if n < warn_per_class
    ]
    return ImageSetResult(counts=counts, warnings=warnings)


def stats_document(result: ImageSetResult, source_label: str) -> dict[str, Any]:
    return {
        "counts": result.counts,
        "total": result.total,
        "source": source_label,
        "description": "Training images per class (the photos used to train the image model). "
                       "Feeds the Dashboard Panel Condition Distribution.",
        "generated_by": "ml/images/dataset_stats.py",
    }


def write_stats(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)  # atomic: the dashboard never reads a half-written file
