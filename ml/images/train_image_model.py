"""Train the panel image classifier (spec §5.5.2, Session 11). One command retrains:

    backend/.venv/Scripts/python ml/images/train_image_model.py      (Windows)
    backend/.venv/bin/python ml/images/train_image_model.py          (macOS/Linux)
    Colab: clone the project, `pip install -r backend/requirements.txt`, then `python ml/images/train_image_model.py`

Reads the photos in paths.raw_images (one folder per class; never changed) and writes paths.image_model
(models/image_model.tflite), paths.image_metrics (models/image_metrics.json) and paths.image_confusion_matrix
(models/image_confusion_matrix.png). Settings: `image_set` in config/config.yaml (all fixed before the first run).
The first run downloads MobileNetV2's ImageNet weights (about 9 MB) into the Keras cache.

Method:
1. Photos: every image file of the five class folders; the set-size rules of spec §5.5.2 are checked first (at least
   5 per class, warning below 10) and the counts must equal models/dataset_stats.json (the Dashboard doughnut).
2. Features: a frozen MobileNetV2 (ImageNet, 224 x 224, global average pooling = 1280 numbers per photo), the same
   preprocessing as the backend (app.services.image_model). Augmented copies of every photo (horizontal flip,
   rotation up to +-10 degrees, brightness 0.8-1.2) are made once; they are only ever used for training.
3. Classifier: logistic regression with balanced class weights (C fixed, not tuned).
4. Leakage check: photos that are near-identical (feature cosine similarity >= near_duplicate_cosine, or a difference
   hash within near_duplicate_hash_bits bits) form one group; a group never spans training and test.
5. Evaluation: stratified, grouped cv_folds-fold cross-validation, repeated cv_repeats times with different shuffles.
   Each test photo is an original photo the fold's classifier never saw (neither it nor its augmented copies nor its
   near-duplicates). Reported: accuracy mean and standard deviation over all folds, per-class precision, recall and
   F1 (mean and standard deviation over the repeats), confusion matrices.
6. Final model: the classifier trained on all photos (plus their augmented copies), joined with the feature extractor
   into one Keras model and stored in TensorFlow Lite form (the backend's runtime, see app.services.image_model);
   the stored model's probabilities are checked against the classifier's. Then the saved file is loaded by the
   backend classifier and the time per photo is measured (limit: max_seconds_per_image).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

import numpy as np  # noqa: E402

from app.core.config import load_config  # noqa: E402
from app.services.image_model import (  # noqa: E402
    CLASS_ORDER,
    IMAGE_SIZE,
    ModelClassifier,
    keras_to_tflite,
    open_image,
    to_array,
)
from app.services.image_stats import IMAGE_EXTENSIONS, ImageSetError, _normalise, count_class_images  # noqa: E402


# --- photos ----------------------------------------------------------------------------------------------------------

def list_photos(root: Path) -> list[tuple[Path, int]]:
    """(file, class index) for every image of the class folders, in a stable order."""
    folders = {_normalise(p.name): p for p in root.iterdir() if p.is_dir()}
    out = []
    for k, cls in enumerate(CLASS_ORDER):
        folder = folders.get(_normalise(cls))
        if folder is None:
            continue
        files = sorted((f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS),
                       key=lambda f: f.name.lower())
        out += [(f, k) for f in files]
    return out


def augment(im, rng: np.random.Generator, max_rotation: float, brightness: tuple[float, float]):
    """One augmented copy: random horizontal flip, small rotation (corners filled with the photo's mean colour),
    brightness change. Applied to the full photo before the common resize."""
    from PIL import Image, ImageEnhance, ImageOps, ImageStat

    if rng.random() < 0.5:
        im = ImageOps.mirror(im)
    fill = tuple(int(v) for v in ImageStat.Stat(im).mean)
    im = im.rotate(float(rng.uniform(-max_rotation, max_rotation)), resample=Image.Resampling.BILINEAR,
                   fillcolor=fill)
    return ImageEnhance.Brightness(im).enhance(float(rng.uniform(*brightness)))


def difference_hash(im, size: int = 8) -> int:
    """64-bit difference hash of the photo (grey, 9 x 8): near-identical photos have hashes a few bits apart."""
    from PIL import Image

    g = np.asarray(im.convert("L").resize((size + 1, size), Image.Resampling.BILINEAR), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).ravel()
    return int("".join("1" if b else "0" for b in bits), 2)


# --- model parts -----------------------------------------------------------------------------------------------------

def feature_extractor():
    """MobileNetV2 (ImageNet weights, frozen) with its own input scaling; 224 x 224 x 3 (0-255) -> 1280 features."""
    import keras

    base = keras.applications.MobileNetV2(include_top=False, weights="imagenet", pooling="avg",
                                          input_shape=(IMAGE_SIZE, IMAGE_SIZE, 3))
    base.trainable = False
    inp = keras.Input((IMAGE_SIZE, IMAGE_SIZE, 3), name="photo_rgb_0_255")
    x = keras.layers.Rescaling(1.0 / 127.5, offset=-1.0, name="mobilenet_v2_scaling")(inp)
    return keras.Model(inp, base(x, training=False), name="solarguard_features")


def tflite_features(extractor, images: np.ndarray) -> np.ndarray:
    """Features of every photo, computed with the TFLite form of the extractor (the backend's runtime; on this
    computer's TensorFlow build it is several hundred times faster than Keras, with the same numbers)."""
    import tensorflow as tf

    it = tf.lite.Interpreter(model_content=keras_to_tflite(extractor))
    it.allocate_tensors()
    i, o = it.get_input_details()[0]["index"], it.get_output_details()[0]["index"]
    out = []
    for img in np.asarray(images, dtype=np.float32):
        it.set_tensor(i, img[None, ...])
        it.invoke()
        out.append(np.array(it.get_tensor(o)[0]))
    return np.stack(out)


def full_model(extractor, coef: np.ndarray, intercept: np.ndarray):
    """The feature extractor + one softmax layer that holds the trained logistic regression (same probabilities)."""
    import keras

    dense = keras.layers.Dense(len(CLASS_ORDER), activation="softmax", name="panel_condition")
    out = dense(extractor.output)
    model = keras.Model(extractor.input, out, name="solarguard_image_model")
    dense.set_weights([coef.T.astype("float32"), intercept.astype("float32")])
    return model


def make_classifier(c: float, random_state: int):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(C=c, class_weight="balanced", max_iter=5000, random_state=random_state)


def groups_of(features: np.ndarray, hashes: list[int], cos_min: float, hash_bits: int):
    """Union of near-identical photos. Returns (group id per photo, list of the near-identical pairs)."""
    n = len(hashes)
    unit = features / np.linalg.norm(features, axis=1, keepdims=True)
    sim = unit @ unit.T
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            hd = bin(hashes[i] ^ hashes[j]).count("1")
            if sim[i, j] >= cos_min or hd <= hash_bits:
                pairs.append((i, j, float(sim[i, j]), hd))
                parent[find(i)] = find(j)
    return np.array([find(i) for i in range(n)]), pairs, sim


# --- confusion matrix image (Pillow only) ----------------------------------------------------------------------------

def draw_confusion(matrix: np.ndarray, title: str, path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    k = len(CLASS_ORDER)
    cell, left, top = 110, 190, 160
    w, h = left + k * cell + 30, top + k * cell + 90
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.load_default(size=15)
    fb = ImageFont.load_default(size=22)
    ft = ImageFont.load_default(size=17)
    # the title goes on two lines (split after the first ": ") so it fits the image width
    head, _, tail = title.partition(": ")
    d.text((20, 12), head + (":" if tail else ""), fill="black", font=ft)
    d.text((20, 36), tail, fill="black", font=ft)
    d.text((left + k * cell / 2 - 60, top - 75), "Predicted class", fill="black", font=f)
    d.text((20, top - 25), "True class", fill="black", font=f)
    rows = matrix.sum(axis=1, keepdims=True).clip(min=1)
    for j, name in enumerate(CLASS_ORDER):
        # two-word names go on two lines, both above the grid
        d.multiline_text((left + j * cell + 6, top - 46), name.replace(" ", "\n", 1) if len(name) > 12 else name,
                         fill="black", font=f, spacing=4)
    for i, name in enumerate(CLASS_ORDER):
        d.text((15, top + i * cell + cell / 2 - 9), f"{name} ({int(matrix[i].sum())})", fill="black", font=f)
        for j in range(k):
            share = matrix[i, j] / rows[i, 0]
            shade = int(255 - 200 * share)
            colour = (shade, shade, 255) if i == j else (255, shade, shade)
            x0, y0 = left + j * cell, top + i * cell
            d.rectangle([x0, y0, x0 + cell - 2, y0 + cell - 2], fill=colour, outline="grey")
            d.text((x0 + cell / 2 - 12, y0 + cell / 2 - 14), str(int(matrix[i, j])),
                   fill="white" if share > 0.6 else "black", font=fb)
    d.text((20, h - 60), "Rows: true class (number of photos). Columns: predicted class. Diagonal: correct.",
           fill="black", font=f)
    d.text((20, h - 38), "Each photo was predicted by a classifier that never saw it (cross-validation).",
           fill="black", font=f)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


# --- main ------------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Train the SolarGuard panel image classifier (Session 11).")
    ap.add_argument("--images", type=Path, help="photo folder (default: paths.raw_images)")
    ap.add_argument("--output-model", type=Path)
    ap.add_argument("--output-metrics", type=Path)
    ap.add_argument("--output-matrix", type=Path)
    ap.add_argument("--stats", type=Path, help="dataset_stats.json to check against (default: paths.dataset_stats)")
    args = ap.parse_args(argv)
    cfg = load_config()
    rules = cfg.raw["image_set"]
    t = rules["training"]
    rs = int(t["random_state"])
    started = time.time()
    root = args.images or cfg.path("raw_images")
    out_model = args.output_model or cfg.path("image_model")
    out_metrics = args.output_metrics or cfg.path("image_metrics")
    out_matrix = args.output_matrix or cfg.path("image_confusion_matrix")
    stats_path = args.stats or cfg.path("dataset_stats")

    # 1. photos and the set-size rules
    try:
        counted = count_class_images(root, int(rules["min_images_per_class"]), int(rules["warn_images_per_class"]))
    except ImageSetError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for w in counted.warnings:
        print(f"WARNING: {w}")
    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else None
    stats_match = stats is not None and stats.get("counts") == counted.counts and stats.get("total") == counted.total
    if not stats_match:
        print(f"ERROR: the photo counts {counted.counts} do not match {stats_path} (the Dashboard doughnut). "
              "Run ml/images/dataset_stats.py first.", file=sys.stderr)
        return 1
    photos = list_photos(root)
    y = np.array([k for _, k in photos])
    names = [f"{CLASS_ORDER[k]}/{p.name}" for p, k in photos]
    print(f"{len(photos)} photos: " + ", ".join(f"{c} {int((y == i).sum())}" for i, c in enumerate(CLASS_ORDER)))

    # 2. features of the originals and of the augmented copies (computed once)
    import keras
    import tensorflow as tf

    keras.utils.set_random_seed(rs)
    extractor = feature_extractor()
    copies = int(t["augment_copies"])
    originals, augmented, hashes = [], [], []
    for idx, (path, _) in enumerate(photos):
        im = open_image(path.read_bytes())
        hashes.append(difference_hash(im))
        originals.append(to_array(im))
        rng = np.random.default_rng(rs * 100003 + idx)
        for _ in range(copies):
            augmented.append(to_array(augment(im, rng, float(t["max_rotation_deg"]), tuple(t["brightness_range"]))))
    feats = tflite_features(extractor, np.stack(originals))
    aug_feats = tflite_features(extractor, np.stack(augmented)).reshape(len(photos), copies, -1)
    print(f"features: {feats.shape[1]} per photo; {copies} augmented copies per photo")

    # 4. near-identical photos
    groups, pairs, sim = groups_of(feats, hashes, float(t["near_duplicate_cosine"]), int(t["near_duplicate_hash_bits"]))
    off = sim[~np.eye(len(photos), dtype=bool)]
    same = (y[:, None] == y[None, :]) & ~np.eye(len(photos), dtype=bool)
    print(f"near-identical pairs: {len(pairs)}; groups: {len(set(groups))} for {len(photos)} photos")

    # 5. repeated, stratified, grouped cross-validation
    from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
    from sklearn.model_selection import StratifiedGroupKFold

    k_folds, repeats, c = int(t["cv_folds"]), int(t["cv_repeats"]), float(t["classifier_c"])
    fold_acc, train_acc, repeat_rows, matrices = [], [], [], []
    oof_all = np.zeros((repeats, len(photos), len(CLASS_ORDER)))
    for r in range(repeats):
        cv = StratifiedGroupKFold(n_splits=k_folds, shuffle=True, random_state=rs + r)
        pred = np.full(len(photos), -1)
        for tr, te in cv.split(feats, y, groups):
            assert not set(groups[tr]) & set(groups[te])  # no near-identical photo on both sides
            xtr = np.concatenate([feats[tr], aug_feats[tr].reshape(-1, feats.shape[1])])
            ytr = np.concatenate([y[tr], np.repeat(y[tr], copies)])
            clf = make_classifier(c, rs).fit(xtr, ytr)
            proba = clf.predict_proba(feats[te])
            oof_all[r, te] = proba
            pred[te] = proba.argmax(axis=1)
            fold_acc.append(float((pred[te] == y[te]).mean()))
            train_acc.append(float((clf.predict(feats[tr]) == y[tr]).mean()))
        p, rc, f1, sup = precision_recall_fscore_support(y, pred, labels=range(len(CLASS_ORDER)), zero_division=0)
        repeat_rows.append({"accuracy": float((pred == y).mean()), "precision": p, "recall": rc, "f1": f1,
                            "support": sup})
        matrices.append(confusion_matrix(y, pred, labels=range(len(CLASS_ORDER))))
    acc = np.array(fold_acc)
    per_class = {}
    for i, cls in enumerate(CLASS_ORDER):
        per_class[cls] = {m: {"mean": float(np.mean([rr[m][i] for rr in repeat_rows])),
                              "std": float(np.std([rr[m][i] for rr in repeat_rows]))}
                          for m in ("precision", "recall", "f1")}
        per_class[cls]["photos"] = int(repeat_rows[0]["support"][i])
    macro_f1 = [float(np.mean(rr["f1"])) for rr in repeat_rows]
    pooled = np.sum(matrices, axis=0)
    # the confidence the model would have shown on photos it never saw: when right, when wrong
    oof_top = oof_all.max(axis=2)
    oof_right = oof_all.argmax(axis=2) == y[None, :]
    print(f"cross-validated accuracy {acc.mean() * 100:.1f}% +- {acc.std() * 100:.1f}% over {len(acc)} folds "
          f"(min {acc.min() * 100:.0f}%, max {acc.max() * 100:.0f}%); training-fold accuracy {np.mean(train_acc) * 100:.1f}%")
    for cls in CLASS_ORDER:
        pc = per_class[cls]
        print(f"  {cls:17s} precision {pc['precision']['mean'] * 100:5.1f}%  recall {pc['recall']['mean'] * 100:5.1f}%  "
              f"F1 {pc['f1']['mean'] * 100:5.1f}%  ({pc['photos']} photos)")
    suspicious = bool(acc.mean() >= 0.999)
    if suspicious:
        print("NOTE: 100% accuracy is suspicious (spec §5.5.2); see the near-identical photo check in the report.")

    # 6. final model on all photos, joined into one Keras model, checked and timed
    xall = np.concatenate([feats, aug_feats.reshape(-1, feats.shape[1])])
    yall = np.concatenate([y, np.repeat(y, copies)])
    final_clf = make_classifier(c, rs).fit(xall, yall)
    model = full_model(extractor, final_clf.coef_, final_clf.intercept_)
    content = keras_to_tflite(model)
    stored = ModelClassifier(content)
    check = stored.predict_batch(np.stack(originals))
    max_diff = float(np.abs(check - final_clf.predict_proba(feats)).max())
    assert max_diff < 1e-3, f"the stored model differs from the classifier by {max_diff}"
    out_model.parent.mkdir(parents=True, exist_ok=True)
    out_model.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    t0 = time.perf_counter()
    clf_backend = ModelClassifier.from_file(out_model)  # exactly what the backend does at startup
    load_s = time.perf_counter() - t0
    times, agree = [], 0
    for (path, k), row in zip(photos, check):
        data = path.read_bytes()
        t1 = time.perf_counter()
        res = clf_backend.classify("photo.jpg", data)  # a neutral name: the file name plays no part
        times.append(time.perf_counter() - t1)
        agree += res.class_name == CLASS_ORDER[int(row.argmax())]
    limit = float(t["max_seconds_per_image"])
    timing = {"model_load_seconds": round(load_s, 2), "mean_seconds_per_photo": round(float(np.mean(times)), 4),
              "max_seconds_per_photo": round(float(np.max(times)), 4), "limit_seconds": limit,
              "within_limit": bool(np.max(times) < limit), "photos_timed": len(times),
              "backend_agrees_with_training_predictions": f"{agree}/{len(photos)}"}
    print(f"backend classifier: load {load_s:.1f} s, {np.mean(times) * 1000:.0f} ms per photo on average, "
          f"max {np.max(times) * 1000:.0f} ms (limit {limit:.0f} s); agrees on {agree}/{len(photos)} photos")

    title = (f"SolarGuard image model, cross-validated confusion matrix: {k_folds}-fold cross-validation, "
             f"repeat 1 of {repeats}; accuracy {matrices[0].trace() / len(photos) * 100:.1f}%")
    draw_confusion(matrices[0], title, out_matrix)

    pair_rows = sorted(({"a": names[i], "b": names[j], "cosine": round(s_, 4), "hash_bits_apart": hd,
                         "same_class": bool(y[i] == y[j])} for i, j, s_, hd in pairs),
                       key=lambda r: -r["cosine"])
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": 11,
        "model_file": out_model.name, "model_sha256": digest,
        "classes": list(CLASS_ORDER),
        "photos": {"counts": counted.counts, "total": counted.total, "matches_dataset_stats": stats_match,
                   "warnings": counted.warnings},
        "method": {
            "feature_extractor": "MobileNetV2, ImageNet weights, frozen, 224 x 224, global average pooling (1280)",
            "preprocessing": "EXIF rotation, RGB, whole photo resized to 224 x 224 (bilinear), MobileNetV2 scaling",
            "classifier": f"logistic regression, balanced class weights, C = {c} (fixed)",
            "augmentation": f"{copies} copies per training photo: horizontal flip (50%), rotation up to "
                            f"+-{t['max_rotation_deg']} degrees, brightness {t['brightness_range']}",
            "cross_validation": f"stratified grouped {k_folds}-fold, repeated {repeats} times "
                                f"({k_folds * repeats} folds); test photos are originals only",
            "versions": {"tensorflow": tf.__version__, "keras": keras.__version__},
        },
        "near_identical_check": {
            "rule": f"cosine similarity >= {t['near_duplicate_cosine']} or difference hash within "
                    f"{t['near_duplicate_hash_bits']} bits",
            "pairs": pair_rows, "groups": int(len(set(groups))),
            "highest_similarity_same_class": round(float(sim[same].max()), 4) if same.any() else None,
            "highest_similarity_different_class": round(float(sim[~same & ~np.eye(len(photos), dtype=bool)].max()), 4),
            "median_similarity_all_pairs": round(float(np.median(off)), 4),
        },
        "cross_validation": {
            "accuracy_mean": float(acc.mean()), "accuracy_std": float(acc.std()),
            "accuracy_min": float(acc.min()), "accuracy_max": float(acc.max()), "folds": len(acc),
            "accuracy_per_repeat": [rr["accuracy"] for rr in repeat_rows],
            "macro_f1_mean": float(np.mean(macro_f1)), "macro_f1_std": float(np.std(macro_f1)),
            "per_class": per_class,
            "confusion_matrix_repeat_1": matrices[0].tolist(),
            "confusion_matrix_all_repeats_summed": pooled.tolist(),
            "training_fold_accuracy_mean": float(np.mean(train_acc)),
            "confidence_on_unseen_photos": {
                "when_correct_mean_pct": round(float(oof_top[oof_right].mean() * 100), 1) if oof_right.any() else None,
                "when_wrong_mean_pct": round(float(oof_top[~oof_right].mean() * 100), 1) if (~oof_right).any() else None,
            },
            "suspicious_100_percent": suspicious,
            "honesty_note": "An estimate on 73 photos: each fold tests about 15 photos, so one photo moves a fold's "
                            "accuracy by about 7 points. The photos come from one collection; accuracy on photos "
                            "from other cameras, panels or lighting may be lower.",
        },
        "final_model": {
            "trained_on": f"all {len(photos)} photos and their {copies * len(photos)} augmented copies",
            "stored_model_max_probability_difference": max_diff,
            "stored_as": "TensorFlow Lite (float32), run by TensorFlow's TFLite interpreter",
            "accuracy_on_its_own_training_photos": float((final_clf.predict(feats) == y).mean()),
            "note": "Accuracy on its own training photos is not an estimate of real accuracy (see cross_validation).",
        },
        "inference": timing,
        "settings": t,
        "training_seconds": round(time.time() - started, 1),
    }
    out_metrics.parent.mkdir(parents=True, exist_ok=True)
    out_metrics.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_model} ({out_model.stat().st_size / 1e6:.1f} MB), {out_metrics}, {out_matrix}")
    if not timing["within_limit"]:
        print(f"ERROR: classification took {np.max(times):.2f} s, over the {limit:.0f}-second limit.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
