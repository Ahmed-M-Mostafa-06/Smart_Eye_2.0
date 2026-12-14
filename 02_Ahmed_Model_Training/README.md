# Part 2 — Model and training · Ahmed Mohamed Mostafa Youssef (team lead)

Notebook: [`Part2_Model_Training.ipynb`](Part2_Model_Training.ipynb) (cells 2.1–2.7 of the full notebook)

**Model**
* 3 × EfficientNetV2-B2 (ImageNet weights, seeds 42 / 7 / 2024), each with global average pooling → dropout 0.4 → dense 5 softmax.
* The three members are averaged into one Keras model.

**Loss**
* Weighted categorical cross-entropy with class weights (max/count)^0.5 and label smoothing 0.1.

**Training (AdamW)**
* Stage 1: the head only, 3 epochs, learning rate 1e-3.
* Stage 2: fine-tuning with the first 30 % of layers and all BatchNorm layers frozen; one warm-up epoch, then cosine decay from 1e-4; up to 25 epochs with early stopping.

**Results**

| | Accuracy | Macro F1 | Cohen's κ |
|---|---|---|---|
| Validation | 87.9 % | 0.83 | 0.78 |
| Test (1,533 images, 4-view TTA) | 88.4 % | 0.85 | 0.79 |

* Each member alone scores 86.6–87.4 % on validation.
* **Uncertain threshold:** 0.538, the 5th percentile of the top score on validation.

**Outputs**
* `smart_eye_model.keras`
* `model_contract.json`: class order, preprocessing, TTA, threshold and the Grad-CAM layer.
* The evaluation package for Part 3.
