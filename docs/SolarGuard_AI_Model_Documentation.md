# SolarGuard – AI Model Documentation: Solar Panel Image Classification

This document describes the image classification model used by SolarGuard. Every fact here comes from the project's own files: the model file, the training script, the stored evaluation results and the backend code.

**Main sources:**
- Model file: `models/image_model.tflite`.
- Training script: `ml/images/train_image_model.py`.
- Evaluation results: `models/image_metrics.json` and `models/image_assessment.json`.
- Backend code: `backend/app/services/image_model.py` and `photo_assessment.py`.

Information that can't be verified from the project files is marked **[not verifiable from the project]**.

Status: 26 December 2026. The model was trained in Session 11 (10 December 2026) and has not been retrained since. Sessions 15 and 16 changed only the assessment step *after* the model (Section 9.3); the model file itself is unchanged (SHA-256 below).

---

## 1. Model Name

| Item | Value |
| --- | --- |
| Project name of the model | SolarGuard panel condition classifier (`solarguard_image_model`) |
| Base network | **MobileNetV2**, width multiplier α = 1.0, input 224 × 224, without its ImageNet classification layer ("no top") |
| Base weights | ImageNet weights distributed with Keras: file `mobilenet_v2_weights_tf_dim_ordering_tf_kernels_1.0_224_no_top.h5` (9.4 MB, in the Keras cache of the training computer) |
| Project model version | Version from Session 11. There is no separate version number; the version is identified by the file's SHA-256 hash `df1f8ae4f95df4e95e11db1c3aeac33ae305168e63486a555ba0537e0c6bb5a4` |
| Libraries used to build it | TensorFlow 2.22.0, Keras 3.16.0, scikit-learn 1.9.1 |

## 2. Model Architecture

The model is a **pretrained convolutional feature extractor followed by a linear classifier**, stored as one network:

```
photo (224 × 224 × 3, RGB values 0–255)
  → Rescaling layer: x / 127.5 − 1   (MobileNetV2's own input scaling to −1 … 1)
  → MobileNetV2 convolutional base (ImageNet weights, frozen)
  → Global average pooling → 1,280 features
  → Dense layer with 5 outputs + softmax   (the trained logistic regression)
  → 5 probabilities (one per class, they add up to 1)
```

**How MobileNetV2 works.** MobileNetV2 is a compact convolutional neural network designed for mobile and embedded devices. Its building block is the **inverted residual block with a linear bottleneck**:
1. A 1 × 1 convolution first *expands* a small feature map to more channels.
2. A 3 × 3 **depthwise** convolution filters each channel separately, which is much cheaper than a full convolution.
3. A 1 × 1 convolution *projects* back to a small number of channels without a non-linearity (the "linear bottleneck").
4. A shortcut connection adds the input to the output when their sizes match.

Stacking these blocks gives a network that recognises general visual patterns (edges, textures, shapes, objects) with few computations. Global average pooling turns its last feature map into one vector of 1,280 numbers that describes the whole photo.

**How the classifier works.** A multinomial logistic regression (scikit-learn, `C = 1.0`, balanced class weights) was trained on these 1,280 features. Its weights were copied into one Dense softmax layer at the end of the network, so the stored model gives the same probabilities as the trained classifier. The training script checks this: the largest difference is 1.2 × 10⁻⁷.

**Stored form.** The network was converted to **TensorFlow Lite** (float32, not quantised) and runs with TensorFlow's TFLite interpreter. The file contains 177 tensors. The input tensor is `serving_default_photo_rgb_0_255:0` (shape `[1, 224, 224, 3]`, float32). The output tensor has shape `[1, 5]`, float32.

## 3. Model Type

| Question | Answer |
| --- | --- |
| Pretrained? | **Yes.** The MobileNetV2 base uses ImageNet-pretrained weights. |
| Fine-tuned? | **No.** The MobileNetV2 weights were frozen (`trainable = False`) and were not changed. |
| Trained from scratch? | **No.** Only the final classifier (one linear softmax layer, 5 × 1,280 weights + 5 biases) was trained, and only on the project's photos. |
| Technique | **Transfer learning by feature extraction:** a frozen pretrained network computes features; a small classifier learns the five panel conditions from them. |

With only 73 photos, training a deep network from scratch or fine-tuning MobileNetV2 would overfit badly. Feature extraction is the standard choice for datasets this small.

## 4. Original Developer

- **MobileNetV2 architecture:** developed by researchers at **Google**: M. Sandler, A. Howard, M. Zhu, A. Zhmoginov and L.-C. Chen, *"MobileNetV2: Inverted Residuals and Linear Bottlenecks"*, CVPR 2018.
- **Pretrained ImageNet weights:** distributed with **Keras** (`keras.applications.MobileNetV2`). The project downloaded them automatically when training first ran. How Google or Keras trained these weights on ImageNet (exact data version, training settings) is **[not verifiable from the project]**; only the weights file is present.
- **The five-class classifier and the complete SolarGuard model** were trained within this project (Session 11) with `ml/images/train_image_model.py`.

## 5. Framework and Libraries

| Purpose | Technology (version pinned in `backend/requirements.txt`) |
| --- | --- |
| Building the network, pretrained weights | Keras 3.16.0 (bundled with TensorFlow) |
| Converting to TensorFlow Lite and running the model | TensorFlow 2.22.0 (`tf.lite.Interpreter`) |
| Training the classifier, cross-validation | scikit-learn 1.9.1 (`LogisticRegression`, `StratifiedGroupKFold`) |
| Reading, rotating and resizing photos | Pillow 13.0.0 |
| Arrays and image analysis | NumPy 2.4.6; SciPy (installed with scikit-learn) for the Session 14/15 surface analysis |
| Web service that uses the model | FastAPI backend (Python 3.11), `backend/app/services/image_model.py` |

The backend loads the model once at startup. In TFLite form, one photo is classified in about 0.02 seconds on the development computer (mean 0.021 s, max 0.050 s over 73 photos), well below the 2-second requirement. In Keras form the same network needed 3–5 s per photo on that computer, which is why the TFLite form is used.

## 6. Model File

| Item | Value |
| --- | --- |
| File | `models/image_model.tflite` |
| Format | TensorFlow Lite flat buffer (`.tflite`), float32 weights |
| Size | 8,930,300 bytes (about 8.9 MB) |
| SHA-256 | `df1f8ae4f95df4e95e11db1c3aeac33ae305168e63486a555ba0537e0c6bb5a4` |
| Created | 10 December 2026 (Session 11); unchanged since |
| Recreated with | `backend\.venv\Scripts\python ml\images\train_image_model.py` (about 45 s; fixed random state 0, reproducible) |

Related files:
- `models/image_metrics.json`: training and evaluation results.
- `models/image_confusion_matrix.png`: confusion matrix.
- `models/image_reference.npz`: features of the 73 photos, used by the "not a solar panel" check.
- `models/image_assessment.json`: evaluation of the assessment step.

## 7. Training Dataset

| Item | Value |
| --- | --- |
| Dataset | The project's own photo collection in `Data/Raw images/`, one folder per class |
| Number of photos | **73** |
| Distribution | Clean **25** · Dusty **10** · Bird Droppings **10** · Physical Damage **13** · Electrical Fault **15** |
| Augmentation | 4 extra copies of each training photo (horizontal flip 50%, rotation up to ±10°, brightness 0.8–1.2×), so the final model saw 73 originals + 292 copies |
| Duplicates | One near-identical pair (Clean 6 and Clean 21); it's always kept on the same side of each train/test split |
| External data | None. No external images or datasets were used. |
| Origin and licence of the photos | **[not verifiable from the project]**: the project records that the photos form one collection, but not where they came from or under which licence |

The classes are unbalanced (10 to 25 photos), so the classifier uses balanced class weights.

## 8. Classification Classes

The model always outputs one probability for each of these five classes, in this fixed order:

| # | Class | What it means in SolarGuard |
| --- | --- | --- |
| 1 | **Clean** | No visible soiling or damage |
| 2 | **Dusty** | Dust or sand on the panel surface |
| 3 | **Bird Droppings** | Bird droppings on the surface |
| 4 | **Physical Damage** | Cracked or broken glass, impact damage |
| 5 | **Electrical Fault** | *Visible* signs that may be linked to an electrical fault, such as burn marks or discoloration (see limitations) |

## 9. Input and Output

### 9.1 Input
- A photo uploaded by the user: JPG, PNG or WEBP, up to the configured size limit.
- **Preprocessing,** the same in training and in the backend (one shared function): the camera's EXIF rotation is applied, the photo is converted to RGB, and the **whole photo** is resized to **224 × 224** pixels (bilinear, no cropping). Values stay 0–255 (float32); the model rescales them itself.

### 9.2 Output of the model
- Five probabilities that add up to 1.
- The **predicted class** is the one with the highest probability.
- The **confidence score** shown to the user is that probability as a percentage (one decimal), for example "99.9%".

### 9.3 What SolarGuard adds after the model (not part of the AI model)
These rules run in `photo_assessment.py` and `panel_surface.py` after classification. They are fixed rules, not trained models:
- **Not a solar panel:** the photo is refused when its features are not similar to the 73 project photos (similarity below 0.45) or less than 35% of it is recognised as panel surface.
- **Uncertain:** below 60% confidence the result is shown with a warning and is not stored.
- **Damage percentage:** an *estimate* of the affected share of the panel surface, separate from the confidence:
  - Clean: always 0%.
  - Dusty and Bird Droppings: colour rules (Session 16: only compact spots inside the photo count as droppings).
  - Physical Damage: crack-pattern rule (Session 15; Session 16: the glass pieces enclosed by the cracks count).
  - Electrical Fault: none.
- **Expected energy:** the approved loss tables convert the damage percentage into an energy loss for the inspected panel. An Electrical Fault never reduces expected energy unless the user confirms it independently.

## 10. Performance

All numbers come from the project's evaluation files. **There is no independent test set**, because all 73 photos were needed for training. Performance was therefore estimated by **stratified, grouped 5-fold cross-validation repeated 5 times** (25 folds). Each photo was tested only by models that never saw it, and test photos were never augmented.

| Metric (cross-validated, unseen photos) | Value |
| --- | --- |
| **Accuracy** | **75.4% ± 9.6%** over 25 folds (min 60%, max 93%); per repeat 72.6–79.5% |
| Macro F1 | 71.1% ± 2.9% |
| Accuracy on its own training photos | 100%: **not** an accuracy estimate (the classifier memorises its training photos) |

Per class (mean over the 5 repeats):

| Class (photos) | Precision | Recall | F1 |
| --- | --- | --- | --- |
| Clean (25) | 83.9% | 99.2% | 90.9% |
| Dusty (10) | 81.3% | 78.0% | 79.3% |
| Bird Droppings (10) | 46.8% | 52.0% | 49.0% |
| Physical Damage (13) | 78.8% | 73.8% | 76.2% |
| Electrical Fault (15) | 74.7% | 50.7% | 60.3% |

Confusion matrix (all 5 repeats summed; rows = true class, columns = predicted, in the order Clean, Dusty, Bird Droppings, Physical Damage, Electrical Fault):

```
Clean             124   0   1   0   0
Dusty               0  39   6   4   1
Bird Droppings     10   7  26   2   5
Physical Damage     0   2   8  48   7
Electrical Fault   14   0  16   7  38
```

**Confidence.**
- Mean confidence on unseen photos was 88.4% when the model was right and 68.2% when it was wrong.
- At 60% confidence or more (81% of results), accuracy was 83.4%; below 60% it was 40.6%. This is why results under 60% are marked uncertain.

**Session 15 experiment (not adopted).** Averaging the predictions of the photo and its mirror images (test-time augmentation) was tested on the same cross-validation splits:
- Original method (reproduced): 75.3%.
- 2 views: 75.9%. 4 views: 76.2%.
- The gain (2–3 photos out of 365 predictions) is well inside the variation between repeats, so it was not adopted. The model and its behaviour are unchanged.

**Speed.** 0.021 s mean per photo (TFLite), against a limit of 2 s.

## 11. Limitations

1. **Very small dataset.** With 73 photos (10–15 in several classes), every fold tests only about 15 photos. One photo moves a fold's accuracy by about 7 points, so the 75% estimate is uncertain (±9.6 points between folds).
2. **One photo collection.** All photos come from one collection. Accuracy on photos from other cameras, panel types, lighting or angles may be lower **[not verifiable from the project]**.
3. **Weak classes.**
   - Bird Droppings (F1 49%) is confused with every other class.
   - Electrical Fault is found in only about half of the cases; in cross-validation, 14 of the 75 tests of Electrical Fault photos (15 photos × 5 repeats) were classified as "Clean".
4. **A normal photo cannot detect electrical faults.** The model only learned *visible* signs such as burn marks or discoloration from 15 photos. Faults without visible signs (bypass diodes, cell mismatch, wiring, inverter) need electrical measurements or a thermal camera. The application therefore never reduces expected energy because of an Electrical Fault result alone; that needs an independent confirmation.
5. **Confidence isn't certainty.** Some wrong answers have high confidence; the 60% limit removes only part of the errors.
6. **Classification only.** The model doesn't locate the problem in the photo and doesn't measure its size. The damage percentage comes from separate colour and crack-pattern rules:
   - It is an *estimate*, not tested against drawn masks (none exist).
   - Tested on composite images made from the project's own photos: average error about 12 points for dust and about 4 points for cracks (Session 16). Real photos can be harder.
   - Bird droppings: not validated.
7. **The pretrained part wasn't trained on solar panels.** MobileNetV2's ImageNet features are general-purpose. They work reasonably here, but a model fine-tuned on many more panel photos would be expected to do better. That would need a larger dataset, which was outside the scope.
8. **The whole photo is resized to 224 × 224.** Very small defects (a hairline crack, a single small dropping) can disappear at this resolution.

---

*Prepared from the project files for the graduation project supervision. Nothing in this document was estimated or added without a source in the project; unverifiable items are marked.*
