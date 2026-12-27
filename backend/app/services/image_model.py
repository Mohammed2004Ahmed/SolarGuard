"""The trained image model behind the ImageClassifier interface (spec §5.5.2, Session 11).

One module for training (ml/images/train_image_model.py) and for the running backend, so a photo is decoded and
resized the same way in both (no train/serve skew):

- `load_image`: decode JPG/PNG/WEBP with Pillow, apply the camera's EXIF rotation, convert to RGB and resize the
  whole photo to 224 x 224 (no cropping: damage at the edge of a photo stays in view). Pixel values 0-255.
- The model file (models/image_model.tflite) contains everything else: MobileNetV2's own input scaling (-1..1),
  the frozen MobileNetV2 feature extractor (ImageNet weights, global average pooling, 1280 features) and the
  trained classifier as one softmax layer. Output: one probability per class, in `CLASS_ORDER`.

The model is built and trained with Keras and stored in TensorFlow Lite form, run by TensorFlow's own TFLite
interpreter: the same network and weights (the training command checks that both give the same probabilities),
but on this computer's TensorFlow build Keras needs 3-5 s per photo (its convolutions run without the CPU's
vector instructions) while the TFLite interpreter needs about 0.01 s (spec §5.5.2: under two seconds).

The confidence shown is the probability of the top class (spec §5.5.2), in percent with one decimal. The model is
loaded once at startup.
"""

from __future__ import annotations

import io
import os
import threading
import warnings
from pathlib import Path

import numpy as np

from app.core import texts
from app.services.classifier import (
    ClassificationFailed,
    ClassificationResult,
    ClassifierNotAvailable,
    ImageClassifier,
)

IMAGE_SIZE = 224
CLASS_ORDER: tuple[str, ...] = tuple(texts.CLASS_NAMES)  # the model's output order (fixed)
FEATURE_SIZE = 1280  # MobileNetV2's global average pooling output inside the model (Session 14: suitability check)


def open_image(data: bytes):
    """Decode a photo (Pillow), upright (EXIF rotation applied), RGB. ClassificationFailed if unreadable."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ClassificationFailed() from exc


def to_array(im) -> np.ndarray:
    """Resize the whole RGB photo to 224 x 224 and return float32 RGB values 0-255 (the model's input)."""
    from PIL import Image

    return np.asarray(im.resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR), dtype=np.float32)


def load_image(data: bytes) -> np.ndarray:
    """Decode a photo into a 224 x 224 x 3 float32 array of RGB values 0-255. ClassificationFailed if unreadable."""
    return to_array(open_image(data))


def load_image_file(path: Path) -> np.ndarray:
    return load_image(Path(path).read_bytes())


def top_class(probabilities: np.ndarray) -> tuple[str, float]:
    """The top-1 class and its probability in percent (one decimal)."""
    p = np.asarray(probabilities, dtype=float).ravel()
    i = int(np.argmax(p))
    return CLASS_ORDER[i], round(float(p[i]) * 100.0, 1)


def keras_to_tflite(model) -> bytes:
    """The Keras model in TensorFlow Lite form (float32, no quantisation: the probabilities stay the same)."""
    import tensorflow as tf

    return tf.lite.TFLiteConverter.from_keras_model(model).convert()


class ModelClassifier(ImageClassifier):
    """Classifies the photo's content with the trained model. The file name is not used."""

    def __init__(self, model_content: bytes, num_threads: int | None = None):
        import tensorflow as tf

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # TensorFlow's notices about the LiteRT move and kept tensors
                # Session 14: intermediate tensors are kept so the photo's 1280 MobileNetV2 features can be read
                # from the SAME model run (suitability check, app.services.photo_assessment). The model file and
                # its probabilities are unchanged; it costs some memory (about 50 MB).
                self._interpreter = tf.lite.Interpreter(model_content=model_content,
                                                        num_threads=num_threads or min(4, os.cpu_count() or 1),
                                                        experimental_preserve_all_tensors=True)
            self._interpreter.allocate_tensors()
        except Exception as exc:  # noqa: BLE001
            raise ClassifierNotAvailable(f"The image model file is invalid: {exc}") from exc
        self._input = self._interpreter.get_input_details()[0]
        self._output = self._interpreter.get_output_details()[0]
        pooled = [t["index"] for t in self._interpreter.get_tensor_details()
                  if list(t["shape"]) == [1, FEATURE_SIZE] and "global_average_pooling" in t["name"]]
        self._features = pooled[0] if len(pooled) == 1 else None  # None: a model without MobileNetV2 (tests)
        out = int(self._output["shape"][-1])
        if out != len(CLASS_ORDER):
            raise ClassifierNotAvailable(f"The image model has {out} outputs; expected {len(CLASS_ORDER)} classes.")
        if tuple(self._input["shape"][1:]) != (IMAGE_SIZE, IMAGE_SIZE, 3):
            raise ClassifierNotAvailable("The image model does not take 224 x 224 RGB photos.")
        self._lock = threading.Lock()  # one interpreter: one photo at a time
        self.predict_batch(np.zeros((1, IMAGE_SIZE, IMAGE_SIZE, 3), dtype=np.float32))  # warm-up

    @classmethod
    def from_file(cls, path: Path) -> "ModelClassifier":
        if not Path(path).exists():
            raise ClassifierNotAvailable(texts.MSG_MODEL_NOT_AVAILABLE)
        return cls(Path(path).read_bytes())  # our own file (ml/images/train_image_model.py)

    @property
    def has_features(self) -> bool:
        return self._features is not None

    def run(self, image: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        """One model run on a 224 x 224 x 3 array: (class probabilities, the 1280 features or None)."""
        with self._lock:
            self._interpreter.set_tensor(self._input["index"], np.asarray(image, dtype=np.float32)[None, ...])
            self._interpreter.invoke()
            probs = np.array(self._interpreter.get_tensor(self._output["index"])[0])
            feats = np.array(self._interpreter.get_tensor(self._features)[0]) if self._features is not None else None
        return probs, feats

    def predict_batch(self, images: np.ndarray) -> np.ndarray:
        return np.stack([self.run(img)[0] for img in np.asarray(images, dtype=np.float32)])

    def classify(self, filename: str, image_bytes: bytes | None = None) -> ClassificationResult:
        if not image_bytes:
            raise ClassificationFailed()
        image = open_image(image_bytes)
        probs, feats = self.run(to_array(image))
        cls, confidence = top_class(probs)
        return ClassificationResult(class_name=cls, confidence=confidence, is_demo=False, method="model",
                                    features=feats, image=image)
