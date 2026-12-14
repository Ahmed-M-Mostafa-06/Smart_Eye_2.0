# Part 4 — Image quality and explainable AI · Rahma Mahmoud Mansour Abu Rawash

Notebook: [`Part4_Quality_XAI.ipynb`](Part4_Quality_XAI.ipynb) (cells 4.1–4.6 of the full notebook)

`quality_xai.py` is the module exported for the backend. A copy is in `03_Mariam_Evaluation_Backend/backend/`.

**Quality check**
* Rejects images that are too dark, overexposed, blurry (variance of the Laplacian), low-contrast, or not a fundus photo.
* The thresholds are calibrated on real images and on damaged copies of them.

**Grad-CAM**
* Computed on the last convolutional layer (`top_activation`, 12 × 12 × 1408).
* Upscaled to 384 px, masked to the retina and overlaid on the image.
* Includes sanity checks, and overlays for both correct and wrong predictions.
