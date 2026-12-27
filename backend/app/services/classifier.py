"""The single ImageClassifier interface (spec §5.5, §5.7 guarantee 4).

Phase 1: FilenameClassifier derives the class from keywords in the file name. Its confidence is a
TEMPORARY DEMONSTRATION VALUE: a new random number from 88.0 to 98.0 (one decimal, both ends included)
for every new analysis (your request, docs/ASSUMPTIONS.md C59; it replaces the fixed D14 value for new
analyses). It is flagged is_demo. This is NOT artificial intelligence and the confidence is NOT a model
measurement (spec §1 rule 15). The seeded demo inspections keep the Demo Dataset values.
Phase 2 (Session 11): ModelClassifier (app.services.image_model) returns the trained model's real probability
behind the same interface (config image_classifier: model); callers do not change.
"""

from __future__ import annotations

import os
import random
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core import texts
from app.core.config import AppConfig
from app.demo.dataset import DemoDataset


class ClassificationFailed(Exception):
    """The image could not be classified. The message is the user-facing text of spec §9.4."""

    def __init__(self, message: str = texts.MSG_ANALYSIS_FAILED):
        super().__init__(message)


class ClassifierNotAvailable(Exception):
    pass


@dataclass(frozen=True)
class ClassificationResult:
    class_name: str          # one of texts.CLASS_NAMES
    confidence: float        # percent, 0-100
    is_demo: bool            # True when the confidence comes from the Demo Dataset
    method: str              # "filename" or "model"
    # Session 14 (photo assessment): the model's 1280 features of the photo (None for the file-name classifier or a
    # model without them) and the decoded upright photo (None: the assessment decodes it itself).
    features: Any = field(default=None, compare=False, repr=False)
    image: Any = field(default=None, compare=False, repr=False)


class ImageClassifier(ABC):
    @abstractmethod
    def classify(self, filename: str, image_bytes: bytes | None = None) -> ClassificationResult:
        """Return class and confidence, or raise ClassificationFailed."""


def class_from_filename(filename: str) -> str:
    """Pure keyword rule (spec §5.5.1): exactly one class keyword, case-insensitive, in the base name
    without its extension (so "photo.dust" does not count as Dusty)."""
    base = os.path.splitext(os.path.basename((filename or "").replace("\\", "/")))[0].lower()
    matches = {cls for kw, cls in texts.CLASS_KEYWORDS.items() if kw in base}
    if len(matches) != 1:  # none, or ambiguous (e.g. "clean_and_dusty.jpg")
        raise ClassificationFailed()
    return matches.pop()


# Range of the demonstration confidence, in tenths of a percent: 880..980 -> 88.0..98.0 (inclusive).
DEMO_CONFIDENCE_MIN_TENTHS = 880
DEMO_CONFIDENCE_MAX_TENTHS = 980
_system_random = random.SystemRandom()


def random_demo_confidence(randint: Callable[[int, int], int] = _system_random.randint) -> float:
    """A demonstration confidence from 88.0 to 98.0 with one decimal; every value is equally likely."""
    return randint(DEMO_CONFIDENCE_MIN_TENTHS, DEMO_CONFIDENCE_MAX_TENTHS) / 10


class FilenameClassifier(ImageClassifier):
    def __init__(self, dataset: DemoDataset, randint: Callable[[int, int], int] | None = None):
        # The dataset is still required (same construction as before); `randint` lets tests fix the value.
        self._dataset = dataset
        self._randint = randint or _system_random.randint

    def classify(self, filename: str, image_bytes: bytes | None = None) -> ClassificationResult:
        cls = class_from_filename(filename)  # unchanged: raises ClassificationFailed before any number is drawn
        return ClassificationResult(
            class_name=cls, confidence=random_demo_confidence(self._randint), is_demo=True, method="filename",
        )


def make_image_classifier(cfg: AppConfig, dataset: DemoDataset | None) -> ImageClassifier:
    if cfg.image_classifier == "filename":
        if dataset is None:
            raise RuntimeError("The file-name classifier needs the Demo Dataset (fixed confidence values)")
        return FilenameClassifier(dataset)
    from app.services.image_model import ModelClassifier  # TensorFlow is imported only when the model is used

    return ModelClassifier.from_file(cfg.path("image_model"))
