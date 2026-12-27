"""Evaluate the photo assessment (Session 14) on the project's own images only, and write the reference features.

    backend/.venv/Scripts/python ml/images/evaluate_assessment.py      (Windows)

Writes paths.image_reference (models/image_reference.npz: the unit-length MobileNetV2 features of the 73 photos, read
from the stored model file exactly as the backend reads them) and paths.image_assessment_metrics
(models/image_assessment.json). Nothing is downloaded and no photo is changed. Uses only images inside the project:

- the 73 class photos (Data/Raw images);
- positives that are not training photos: the two panel photos of the app's own design (frontend/src/assets);
- negatives: the UI screenshots and design screens of the project, the confusion-matrix chart, and crops that show
  only background (sky, trees, grass, roofs, gravel) cut from project photos (boxes listed in BACKGROUND_CROPS and
  checked visually to contain no panel).

Measured (docs/DATA_REPORT.md section 7):
1. Not-a-panel check: leave-one-out similarity of each project photo to the OTHER photos (its near-identical partner
   removed) against the similarity of the negatives; the panel-surface share of all of them.
2. Confidence: repeated, stratified, grouped cross-validation exactly as the training script (same folds, augmented
   copies, classifier): accuracy of the held-out predictions above and below each confidence level.
3. Affected area: (a) on the 25 Clean photos the true affected area is 0 %, so the colour rules' output there is
   pure error (noise floor); (b) composites with a KNOWN nominal share: 1-3 of the 4 quadrants of each Clean photo
   replaced by the same quadrants of a photo whose whole visible surface is dusty (DUST_DONORS, chosen visually at
   photo level; no pixel masks were drawn). Bird droppings have no such reference: only (a) is available.
   Session 15: the same two measurements for the Physical Damage crack rule, with CRACK_DONORS (photos whose whole
   visible surface is shattered glass, chosen visually at photo level).
   Session 16: re-run after two corrections found by checking the class photos visually (droppings: compact blobs
   inside the photo only; cracks: pieces enclosed by the crack network count). "surface_rules" records them.
"""

from __future__ import annotations

import io
import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

from app.core.config import load_config  # noqa: E402
from app.services.image_model import CLASS_ORDER, ModelClassifier, open_image, to_array  # noqa: E402
from app.services import panel_surface  # noqa: E402
from app.services.panel_surface import analyse_surface, affected_share  # noqa: E402
from app.services.photo_assessment import ReferenceSet  # noqa: E402

DUST_DONORS = ("Dusty 2", "Dusty 4", "Dusty 8", "Dusty 9")  # whole visible surface dusty (visual, photo level)
CRACK_DONORS = ("Physical Damage 2", "Physical Damage 6")  # whole visible surface shattered (visual, photo level)
BACKGROUND_CROPS = (  # (file relative to the project root, box as fractions left, top, right, bottom, label)
    ("frontend/src/assets/login_bg.jpeg", (0.21, 0.0, 0.78, 0.44), "sky"),
    ("frontend/src/assets/login_bg.jpeg", (0.62, 0.52, 1.0, 0.64), "trees and hills"),
    ("frontend/src/assets/login_bg.jpeg", (0.0, 0.25, 0.12, 0.47), "tree"),
    ("frontend/src/assets/sidebar_bottom.jpeg", (0.0, 0.86, 0.5, 1.0), "grass and path"),
    ("frontend/src/assets/sidebar_bottom.jpeg", (0.0, 0.22, 0.14, 0.6), "trees"),
    ("frontend/src/assets/sidebar_bottom.jpeg", (0.38, 0.0, 0.78, 0.16), "sky"),
    ("frontend/src/assets/sidebar_bottom.jpeg", (0.88, 0.5, 1.0, 0.74), "trees"),
    ("Data/Raw images/Clean/Clean 4.jpeg", (0.62, 0.0, 1.0, 0.25), "roofs and sky"),
    ("Data/Raw images/Clean/Clean 10.jpeg", (0.55, 0.0, 1.0, 0.18), "sky and chimney"),
    ("Data/Raw images/Clean/Clean 11.jpeg", (0.0, 0.0, 0.3, 0.17), "trees"),
    ("Data/Raw images/Electrical Fault/Electrical Fault 4.jpeg", (0.1, 0.0, 1.0, 0.19), "trees and road"),
    ("Data/Raw images/Electrical Fault/Electrical Fault 13.jpeg", (0.0, 0.0, 1.0, 0.2), "grass"),
    ("Data/Raw images/Physical Damage/Physical Damage 3.jpeg", (0.0, 0.0, 0.25, 1.0), "gravel"),
    ("Data/Raw images/Clean/Clean 7.jpeg", (0.8, 0.75, 1.0, 1.0), "roof tiles and rail"),
)
EXTRA_PANELS = ("frontend/src/assets/login_bg.jpeg", "frontend/src/assets/sidebar_bottom.jpeg")
SCREEN_FOLDERS = ("presentation_backup/screenshots", "Design and Documentation/UI - UX  Screens")


def crop(im, box):
    w, h = im.size
    return im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))


def stats(values) -> dict:
    v = np.asarray(values, dtype=float)
    return {"n": int(v.size), "mean": float(v.mean()), "median": float(np.median(v)), "p75": float(np.percentile(v, 75)),
            "p90": float(np.percentile(v, 90)), "min": float(v.min()), "max": float(v.max())}


def main() -> int:
    warnings.filterwarnings("ignore")
    import train_image_model as T  # the training script's photo list, grouping, augmentation and classifier

    cfg = load_config()
    pa = cfg.raw["photo_assessment"]
    t = cfg.raw["image_set"]["training"]
    rs = int(t["random_state"])
    model = ModelClassifier.from_file(cfg.path("image_model"))
    if not model.has_features:
        print("ERROR: the image model has no MobileNetV2 feature layer.", file=sys.stderr)
        return 1

    photos = T.list_photos(cfg.path("raw_images"))
    names = [f"{CLASS_ORDER[k]}/{p.stem}" for p, k in photos]
    y = np.array([k for _, k in photos])
    images = [open_image(p.read_bytes()) for p, _ in photos]
    feats = np.stack([model.run(to_array(im))[1] for im in images])
    copies = int(t["augment_copies"])
    aug = []
    for idx, im in enumerate(images):
        rng = np.random.default_rng(rs * 100003 + idx)  # the same copies as the training script
        for _ in range(copies):
            aug.append(model.run(to_array(T.augment(im, rng, float(t["max_rotation_deg"]),
                                                      tuple(t["brightness_range"]))))[1])
    aug = np.stack(aug).reshape(len(photos), copies, -1)
    hashes = [T.difference_hash(im) for im in images]
    groups, pairs, _ = T.groups_of(feats, hashes, float(t["near_duplicate_cosine"]), int(t["near_duplicate_hash_bits"]))
    unit = feats / np.linalg.norm(feats, axis=1, keepdims=True)

    # reference features (what the backend compares a new photo with)
    out_ref = cfg.path("image_reference")
    buf = io.BytesIO()
    np.savez_compressed(buf, unit_features=unit.astype(np.float32), names=np.array(names))
    out_ref.write_bytes(buf.getvalue())
    k = int(pa["reference_neighbours"])

    # 1. not-a-panel check ---------------------------------------------------------------------------------------
    loo = []
    for i in range(len(photos)):
        keep = groups != groups[i]  # leave the photo and its near-identical partners out
        loo.append(ReferenceSet(unit[keep], k).similarity(feats[i]))
    shares_train = [analyse_surface(im).panel_share for im in images]

    def score(im):
        probs, f = model.run(to_array(im))
        return {"similarity": ReferenceSet(unit, k).similarity(f), "panel_share": analyse_surface(im).panel_share,
                "confidence_pct": float(probs.max() * 100)}

    negatives, positives = [], []
    for folder in SCREEN_FOLDERS:
        d = PROJECT_ROOT / folder
        for f in sorted(d.iterdir()) if d.exists() else []:
            if f.suffix.lower() in (".png", ".jpg", ".jpeg") and not f.stem.lower().startswith(("login_bg", "sidebar")):
                negatives.append({"image": f"{folder}/{f.name}", "kind": "screen", **score(open_image(f.read_bytes()))})
    chart = cfg.path("image_confusion_matrix")
    if chart.exists():
        negatives.append({"image": "models/" + chart.name, "kind": "chart", **score(open_image(chart.read_bytes()))})
    for rel, box, label in BACKGROUND_CROPS:
        im = crop(open_image((PROJECT_ROOT / rel).read_bytes()), box)
        negatives.append({"image": f"{rel} [{label}]", "kind": "background crop", **score(im)})
    for rel in EXTRA_PANELS:
        positives.append({"image": rel, "kind": "panel photo (not a training photo)",
                          **score(open_image((PROJECT_ROOT / rel).read_bytes()))})
    min_sim, min_share = float(pa["min_similarity"]), float(pa["min_panel_share"])
    min_conf = float(pa["min_confidence_pct"])

    def outcome(sim, share, conf):
        if sim < min_sim or share < min_share:
            return "rejected"
        return "uncertain" if conf < min_conf else "accepted"

    for row in negatives + positives:
        row["outcome"] = outcome(row["similarity"], row["panel_share"], row["confidence_pct"])

    # 2. confidence (cross-validated, as the training script) ----------------------------------------------------
    from sklearn.model_selection import StratifiedGroupKFold

    held_out = []  # (confidence %, correct)
    for r in range(int(t["cv_repeats"])):
        cv = StratifiedGroupKFold(n_splits=int(t["cv_folds"]), shuffle=True, random_state=rs + r)
        for tr, te in cv.split(feats, y, groups):
            xtr = np.concatenate([feats[tr], aug[tr].reshape(-1, feats.shape[1])])
            ytr = np.concatenate([y[tr], np.repeat(y[tr], copies)])
            proba = T.make_classifier(float(t["classifier_c"]), rs).fit(xtr, ytr).predict_proba(feats[te])
            held_out += [(float(p.max() * 100), bool(p.argmax() == y[i])) for p, i in zip(proba, te)]
    conf = np.array([c for c, _ in held_out]); ok = np.array([o for _, o in held_out])
    levels = []
    for level in range(40, 95, 5):
        above, below = conf >= level, conf < level
        levels.append({"min_confidence_pct": level, "share_kept": float(above.mean()),
                       "accuracy_kept": float(ok[above].mean()) if above.any() else None,
                       "accuracy_below": float(ok[below].mean()) if below.any() else None})
    train_conf = [float(model.run(to_array(im))[0].max() * 100) for im in images]

    # 3. affected area ---------------------------------------------------------------------------------------
    clean = [im for im, c in zip(images, y) if CLASS_ORDER[c] == "Clean"]
    clean_masks = [analyse_surface(im) for im in clean]
    noise_dust = [affected_share(m, "Dusty") for m in clean_masks]
    noise_deposits = [affected_share(m, "Bird Droppings") for m in clean_masks]
    noise_cracks = [affected_share(m, "Physical Damage") for m in clean_masks]
    per_class = {}
    for cls in ("Dusty", "Bird Droppings", "Physical Damage"):
        per_class[cls] = {n: round(affected_share(analyse_surface(im), cls), 1)
                          for n, im, c in zip(names, images, y) if CLASS_ORDER[c] == cls}
    def composites(folder, donor_names, cls):
        donors = {d: images[names.index(f"{folder}/{d}")] for d in donor_names}
        full = {d: affected_share(analyse_surface(im), cls) for d, im in donors.items()}
        rng = np.random.default_rng(rs)
        rows = []
        for d, donor in donors.items():
            for im in clean:
                w, h = im.size
                src = donor.resize(im.size)
                for q in (1, 2, 3):
                    x = im.copy()
                    for quad in rng.permutation(4)[:q]:
                        box = ((quad % 2) * w // 2, (quad // 2) * h // 2, (quad % 2 + 1) * w // 2,
                               (quad // 2 + 1) * h // 2)
                        x.paste(src.crop(box), box[:2])
                    rows.append((q * 25, affected_share(analyse_surface(x), cls)))
        rows = np.array(rows)
        err = rows[:, 1] - rows[:, 0]
        by_nominal = {}
        for n in (25, 50, 75):
            e = rows[rows[:, 0] == n]
            by_nominal[str(n)] = {"n": int(len(e)), "estimate_mean": float(e[:, 1].mean()),
                                  "error_mean": float((e[:, 1] - n).mean()), "mae": float(np.abs(e[:, 1] - n).mean()),
                                  "p90_abs_error": float(np.percentile(np.abs(e[:, 1] - n), 90))}
        summary = {"count": int(len(rows)), "mae": float(np.abs(err).mean()),
                   "within_10_points": float((np.abs(err) <= 10).mean()),
                   "within_20_points": float((np.abs(err) <= 20).mean()), "by_nominal_pct": by_nominal}
        return full, summary

    donor_full, dust_comp = composites("Dusty", DUST_DONORS, "Dusty")
    crack_donor_full, crack_comp = composites("Physical Damage", CRACK_DONORS, "Physical Damage")

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": 16,
        "model_file": cfg.path("image_model").name,
        "reference_file": out_ref.name,
        "photos": len(photos),
        "near_identical_pairs": [[names[i], names[j]] for i, j, *_ in pairs],
        "settings": {k2: pa[k2] for k2 in ("reference_neighbours", "min_similarity", "min_panel_share",
                                            "min_confidence_pct", "energy_loss_tables", "energy_loss_table_of",
                                            "action_threshold_pct")},
        "surface_rules": {k2: getattr(panel_surface, k2) for k2 in (
            "ANALYSIS_SIDE", "TILE", "CRACK_TOPHAT", "CRACK_DENSITY", "CRACK_DOMINANCE", "ORIENTATION_BINS",
            "CRACK_CLOSE_TILES", "DEPOSIT_MAX_ELONGATION", "DEPOSIT_MAX_SHARE")},
        "not_a_panel_check": {
            "rule": "rejected if similarity < min_similarity or panel_share < min_panel_share",
            "project_photos_leave_one_out_similarity": stats(loo),
            "project_photos_lowest_similarity": sorted(
                [{"photo": n, "similarity": round(s, 3)} for n, s in zip(names, loo)], key=lambda r: r["similarity"])[:5],
            "project_photos_rejected_leave_one_out": [n for n, s, sh in zip(names, loo, shares_train)
                                                      if s < min_sim or sh < min_share],
            "project_photos_panel_share": stats(shares_train),
            "negatives": negatives,
            "negatives_rejected": sum(r["outcome"] == "rejected" for r in negatives),
            "negatives_uncertain": sum(r["outcome"] == "uncertain" for r in negatives),
            "negatives_accepted": [r["image"] for r in negatives if r["outcome"] == "accepted"],
            "extra_panel_photos": positives,
        },
        "confidence": {
            "method": "held-out predictions of the training script's repeated grouped cross-validation",
            "predictions": int(len(conf)), "accuracy": float(ok.mean()), "levels": levels,
            "training_photos_below_min_confidence_final_model": [n for n, c in zip(names, train_conf) if c < min_conf],
        },
        "affected_area": {
            "clean_photos_noise_floor_pct": {"dusty_rule": stats(noise_dust), "deposit_rule": stats(noise_deposits),
                                             "crack_rule": stats(noise_cracks)},
            "dust_donors_whole_photo_pct": {d: round(v, 1) for d, v in donor_full.items()},
            "dust_composites": dust_comp,
            "crack_donors_whole_photo_pct": {d: round(v, 1) for d, v in crack_donor_full.items()},
            "crack_composites": crack_comp,
            "class_photos_pct": per_class,
        },
    }
    out = cfg.path("image_assessment_metrics")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    na = report["not_a_panel_check"]
    print(f"reference: {out_ref} ({len(photos)} photos)")
    print(f"project photos LOO similarity: {stats(loo)}")
    print(f"project photos rejected (LOO): {na['project_photos_rejected_leave_one_out']}")
    print(f"negatives: rejected {na['negatives_rejected']}, uncertain {na['negatives_uncertain']}, "
          f"accepted {na['negatives_accepted']}")
    for r in negatives + positives:
        print(f"   {r['outcome']:9s} sim {r['similarity']:.3f} share {r['panel_share']:.2f} conf {r['confidence_pct']:5.1f}  {r['image']}")
    print("confidence levels:")
    for lv in levels:
        print(f"   >= {lv['min_confidence_pct']}%: kept {lv['share_kept']*100:5.1f}%  accuracy kept "
              f"{(lv['accuracy_kept'] or 0)*100:5.1f}%  below {(lv['accuracy_below'] or 0)*100:5.1f}%")
    aa = report["affected_area"]
    print(f"clean noise dusty rule {aa['clean_photos_noise_floor_pct']['dusty_rule']}")
    print(f"clean noise deposit rule {aa['clean_photos_noise_floor_pct']['deposit_rule']}")
    print(f"clean noise crack rule {aa['clean_photos_noise_floor_pct']['crack_rule']}")
    print(f"dust composites {aa['dust_composites']}")
    print(f"crack donors {aa['crack_donors_whole_photo_pct']} composites {aa['crack_composites']}")
    print(f"class photos {per_class}")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
