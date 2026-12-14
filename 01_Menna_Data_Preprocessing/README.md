# Part 1 — Data preprocessing · Menna Allah Fawzy Fathy Abdelmoneim

Notebook: [`Part1_Data_Preprocessing.ipynb`](Part1_Data_Preprocessing.ipynb) (cells 1.1–1.4 of the full notebook)

**Splitting the data**
* ODIR-5K is split by patient, so no patient appears in more than one split.
* APTOS 2019 is added for D, and ORIGA and REFUGE for G. Each external source is split 70 / 15 / 15.

**Preprocessing (computed once and cached as PNG)**
1. Crop the black border (keep pixels with gray > 10).
2. Resize to 384 × 384.
3. Apply CLAHE on the L channel of LAB (clip limit 2.0, 8 × 8 tiles).

**Augmentation (training only)**
* Flips, rotation (about ±29°), zoom (±12 %) and shift (±5 %).
* Brightness, contrast and saturation jitter.
* MixUp.
