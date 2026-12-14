
# Smart Eye 2.0 backend. Run: uvicorn app:app --host 0.0.0.0 --port 8000
import os
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, File, HTTPException, UploadFile, Query
from fastapi.middleware.cors import CORSMiddleware

from smart_eye_inference import SmartEyeModel, InvalidImageError

MODEL_DIR = os.environ.get('SMART_EYE_MODEL_DIR', os.path.dirname(os.path.abspath(__file__)))
ALLOWED = {'image/jpeg', 'image/png', 'image/jpg', 'image/bmp', 'image/tiff', 'application/octet-stream'}

app = FastAPI(title='Smart Eye 2.0 API', version='1.0')
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])

try:
    import quality_xai                     # quality check + Grad-CAM (written in Part 4)
    engine = SmartEyeModel(MODEL_DIR, quality_fn=quality_xai.quality_check, gradcam_fn=quality_xai.gradcam_for_api)
    XAI = 'quality_xai'
except ImportError:
    engine = SmartEyeModel(MODEL_DIR)  # fallback: placeholder quality check, no Grad-CAM
    XAI = 'placeholder'
SESSIONS = {}                          # in-memory (prototype)
MAX_SESSIONS = 500


@app.get('/health')
def health():
    return {'status': 'ok', 'model_loaded': engine.model is not None, 'labels': engine.labels, 'quality_and_gradcam': XAI}


@app.get('/labels')
def labels():
    return {'labels': engine.labels, 'names': engine.label_names,
            'task': engine.task,
            'thresholds': None if engine.thresholds is None else dict(zip(engine.labels, map(float, engine.thresholds)))}


@app.post('/analyze')
async def analyze(file: UploadFile = File(...), preprocessed: bool = Query(False),
                  gradcam_label: str = Query(None)):
    if file.content_type and file.content_type.lower() not in ALLOWED:
        raise HTTPException(status_code=415, detail=f'Unsupported file type: {file.content_type}')
    if gradcam_label is not None and gradcam_label not in engine.labels:
        raise HTTPException(status_code=400, detail=f'Unknown label: {gradcam_label}')
    data = await file.read()
    try:
        result = engine.analyze_bytes(data, raw_upload=not preprocessed, gradcam_label=gradcam_label)
    except InvalidImageError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'Analysis failed: {type(e).__name__}')

    session_id = uuid.uuid4().hex[:12]
    result['session_id'] = session_id
    result['created_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    if len(SESSIONS) >= MAX_SESSIONS:
        SESSIONS.pop(next(iter(SESSIONS)))
    SESSIONS[session_id] = result
    return result


@app.get('/result/{session_id}')
def get_result(session_id: str):
    if session_id not in SESSIONS:
        raise HTTPException(status_code=404, detail='Session not found')
    return SESSIONS[session_id]
