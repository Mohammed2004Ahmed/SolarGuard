"""Try the ImageClassifier from the command line (Session 1 check; the upload endpoint arrives in Session 4).

Usage (from backend/):  .venv\\Scripts\\python -m app.cli_classify "Dusty 1.jpeg" "panel.jpg"
"""

from __future__ import annotations

import sys

from app.core.config import load_config
from app.demo.dataset import load_demo_dataset
from app.services.classifier import ClassificationFailed, make_image_classifier


def main(names: list[str]) -> int:
    cfg = load_config()
    classifier = make_image_classifier(cfg, load_demo_dataset(cfg.path("demo_dataset")))
    print(f"classifier: {type(classifier).__name__} (config image_classifier = {cfg.image_classifier})")
    for name in names:
        try:
            r = classifier.classify(name)
            print(f"{name!r}: class={r.class_name}, confidence={r.confidence:.1f}%, is_demo={r.is_demo}, method={r.method}")
        except ClassificationFailed as exc:
            print(f"{name!r}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["dusty_1.jpg"]))
