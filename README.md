# Smart Eye 2.0 — Retinal Fundus Screening with Explainable AI

Smart Eye 2.0 takes one retinal fundus photo and returns:

1. **A quality check**: the image is rejected, with the reason, if it is too dark, overexposed, blurry, low-contrast or not a fundus photo.
2. **Scores for 5 classes**: Normal, Diabetic retinopathy, Glaucoma, Cataract and Pathological myopia.
3. **An "uncertain" flag**: raised when the top score is below 0.538, telling the user to see a doctor.
4. **A Grad-CAM heatmap**: shows where the model looked.

> Educational prototype — **not** a medical diagnostic tool.

| Model | Validation | Test (1,533 images) |
|---|---|---|
| 3 × EfficientNetV2-B2 ensemble, 384 px, CLAHE, 4-view TTA | 87.9 % | **88.4 %** · macro F1 0.85 · κ 0.79 |

## Repository layout

| Folder | Owner | Contents |
|---|---|---|
| [`01_Menna_Data_Preprocessing`](01_Menna_Data_Preprocessing) | Menna | Patient-level split, external datasets, crop → resize → CLAHE, augmentation |
| [`02_Ahmed_Model_Training`](02_Ahmed_Model_Training) | Ahmed (team lead) | Ensemble model, loss and class weights, two-stage training, validation, test, model contract |
| [`03_Mariam_Evaluation_Backend`](03_Mariam_Evaluation_Backend) | Mariam | Inference module, evaluation, error analysis, **FastAPI backend** (`backend/`) |
| [`04_Rahma_Quality_XAI`](04_Rahma_Quality_XAI) | Rahma | Image quality check and Grad-CAM (`quality_xai.py`) |
| [`05_Ibrahim_Desktop_App`](05_Ibrahim_Desktop_App) | Ibrahim | **Desktop app (frontend)**: PySide6 GUI, Gemini assistant, speech, hologram |
| [`notebook`](notebook) | Team | `SmartEye_2.0.ipynb`, the full notebook (all five parts) |
| [`docs`](docs) | Team | Report (PDF) and presentation (PPTX) |

Each member folder has its part of the notebook (`PartN_*.ipynb`). The full notebook in `notebook/` is the one to run.

## Data

* **ODIR-5K**: split by patient.
* **APTOS 2019**: grade 0 → N, grades 1–4 → D.
* **ORIGA** and **REFUGE**: used for glaucoma (G).

The external sources are split 70 / 15 / 15. Overall split: **7,299 train · 1,570 validation · 1,533 test**.

## How to run

### 1. Train / reproduce (Google Colab)

1. Open `notebook/SmartEye_2.0.ipynb` in Colab with a GPU (T4).
2. Put the ODIR-5K `archive.zip` in Google Drive. Part 1 downloads APTOS, ORIGA and REFUGE.
3. Run all cells.
   * `RESUME = True` reuses saved checkpoints.
   * `RESUME = False` trains from scratch, which takes about 2 hours on a T4.

### 2. The trained model

`smart_eye_model.keras` (109 MB) is larger than GitHub's 100 MB file limit, so it is **not in the repository**. Download it from the team's Google Drive and place it here:

```
03_Mariam_Evaluation_Backend/backend/smart_eye_model.keras
```

### 3. Run everything on Windows (one click)

Double-click **`RUN_SMART_EYE.bat`**. It:

* installs Python 3.12 if needed (TensorFlow does not support newer versions);
* finds the model in `Downloads` (the file itself or the backend zip);
* creates the environments;
* starts the backend on `http://127.0.0.1:8000`;
* starts the desktop app.

### 4. Or run the parts by hand

**Backend (FastAPI)**

```bash
cd 03_Mariam_Evaluation_Backend/backend
python -m venv .venv && .venv\Scripts\activate      # Python 3.10–3.12
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
# API docs: http://127.0.0.1:8000/docs
```

| Endpoint | Purpose |
|---|---|
| `POST /analyze` | Upload an image → quality, 5 scores, uncertain flag, Grad-CAM (JSON) |
| `GET /result/{session_id}` | A previous result |
| `GET /health` | Server status |
| `GET /labels` | Class names |

**Desktop app**

```bat
cd 05_Ibrahim_Desktop_App
SETUP.bat          :: first time only
copy .env.example .env
:: put your own GEMINI_API_KEY in .env (never commit it)
START.bat
```

* The app talks to the backend at `BACKEND_BASE_URL=http://127.0.0.1:8000`.
* **Hologram**: in the app open Hologram Studio → *Enable tablet link* → scan the QR code with the tablet. The tablet must be on the same network; the app uses ports 8765 and 8766.
* The 3D avatar file (`assets/avatar/avatar.glb`) is licensed and not included.

## Team

Image Processing course · Prof. Ahmed Magdy · Faculty of Engineering, New Ismailia National University · December 2026

| Name | Part |
|---|---|
| Ahmed Mohamed Mostafa Youssef | Model and training (team lead) |
| Menna Allah Fawzy Fathy Abdelmoneim | Data preprocessing |
| Mariam Ahmed Mohamed Hamed | Evaluation, backend and deployment |
| Rahma Mahmoud Mansour Abu Rawash | Image quality and explainable AI |
| Ibrahim Hany Abdelshafy Dorgham | Desktop app, AI assistant and hologram |
