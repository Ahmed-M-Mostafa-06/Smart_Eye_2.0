# Part 3 — Evaluation, backend and deployment · Mariam Ahmed Mohamed Hamed

Notebook: [`Part3_Evaluation_Backend.ipynb`](Part3_Evaluation_Backend.ipynb) (cells 3.1–3.7 of the full notebook)

## `backend/` — the deployable server

| File | Purpose |
|---|---|
| `smart_eye_inference.py` | `SmartEyeModel`: decode → quality → preprocess → 4-view TTA → decision → Grad-CAM |
| `app.py` | FastAPI server: `POST /analyze`, `GET /result/{id}`, `GET /health`, `GET /labels` |
| `quality_xai.py` | Rahma's quality check and Grad-CAM (copied from Part 4) |
| `model_contract.json` | Everything the server needs to know about the model |
| `requirements.txt` | Server dependencies |
| `eval_summary.json`, `eval_test_by_source.csv`, `errors_validation.csv`, `confusion_matrix_test.png` | Evaluation results |

The server also needs `smart_eye_model.keras` (109 MB, not in Git) placed in this folder.

```bash
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000      # docs: http://127.0.0.1:8000/docs
```

**Checks**
* **Same preprocessing as training:** checked pixel by pixel (maximum difference ≤ 2).
* **Same code, same score:** evaluating the test set with the deployed code gives 0.8839, the same as in training.
* **Error handling:**
  * a bad or empty image, or one over 15 MB → 400;
  * a file type that is not allowed → 415;
  * an unknown session → 404.
* **Acceptance tests:** 10 / 10 pass.

| Test source | Images | Accuracy |
|---|---|---|
| ODIR | 765 | 81.3 % |
| APTOS | 550 | 97.8 % |
| ORIGA | 98 | 82.7 % |
| REFUGE | 120 | 95.0 % |
