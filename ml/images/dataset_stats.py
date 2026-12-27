"""Write models/dataset_stats.json from the photo folders (spec §5.5.2, §9.2, U2).

Run from the project root with the backend virtual environment:
    backend/.venv/Scripts/python ml/images/dataset_stats.py      (Windows)
    backend/.venv/bin/python ml/images/dataset_stats.py          (macOS/Linux)

Paths and the image-set rules come from config/config.yaml (paths.raw_images, paths.dataset_stats,
image_set.min_images_per_class, image_set.warn_images_per_class). Exit code 1 if a class has too few images.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.core.config import load_config  # noqa: E402
from app.services.image_stats import ImageSetError, count_class_images, stats_document, write_stats  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count training photos per class and write dataset_stats.json.")
    parser.add_argument("--output", type=Path, help="write here instead of paths.dataset_stats")
    args = parser.parse_args(argv)
    cfg = load_config()
    rules = cfg.raw["image_set"]
    try:
        result = count_class_images(
            cfg.path("raw_images"), int(rules["min_images_per_class"]), int(rules["warn_images_per_class"])
        )
    except ImageSetError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for warning in result.warnings:
        print(f"WARNING: {warning}")
    out = args.output.resolve() if args.output else cfg.path("dataset_stats")
    write_stats(out, stats_document(result, cfg.raw["paths"]["raw_images"]))
    for cls, n in result.counts.items():
        print(f"{cls}: {n}")
    print(f"Total: {result.total}")
    shown = out.relative_to(PROJECT_ROOT).as_posix() if out.is_relative_to(PROJECT_ROOT) else out.name
    print(f"Written: {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
