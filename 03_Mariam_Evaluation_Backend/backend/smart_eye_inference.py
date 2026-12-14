
# Smart Eye 2.0 — inference module. Same preprocessing as training.
import io
import json
import os

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
import tensorflow as tf

DISCLAIMER = ("Educational prototype for screening support only. Results are model scores, "
              "may be wrong, and are NOT a medical diagnosis. Consult an ophthalmologist.")
MAX_BYTES = 15 * 1024 * 1024
BLUR_THRESHOLD = 10.0      # auto-tuned by the calibration cell in the notebook
DARK_THRESHOLD = 25.0
BRIGHT_THRESHOLD = 230.0


class InvalidImageError(Exception):
    pass


def default_quality_check(rgb):
    # Basic fallback quality check (Part 4 provides the full one). rgb: uint8 HxWx3
    gray = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]).astype(np.float32)
    mask = gray > 10                                  # retina only, ignore the black background
    if mask.mean() < 0.15:
        return {'accepted': False, 'score': 0.0, 'reason': 'Retina area not detected (image too dark or not a fundus image)'}
    brightness = float(gray[mask].mean())
    lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
    sharpness = float(lap[mask[1:-1, 1:-1]].var())
    if brightness < DARK_THRESHOLD:
        return {'accepted': False, 'score': 0.2, 'reason': 'Image too dark', 'brightness': brightness, 'sharpness': sharpness}
    if brightness > BRIGHT_THRESHOLD:
        return {'accepted': False, 'score': 0.2, 'reason': 'Image overexposed', 'brightness': brightness, 'sharpness': sharpness}
    if sharpness < BLUR_THRESHOLD:
        return {'accepted': False, 'score': 0.3, 'reason': 'Image too blurry', 'brightness': brightness, 'sharpness': sharpness}
    score = float(min(1.0, sharpness / 100.0) * 0.5 + 0.5)
    return {'accepted': True, 'score': round(score, 3), 'reason': None, 'brightness': brightness, 'sharpness': sharpness}


def crop_fundus(rgb, thresh=10):
    # crop the black border around the retina (for raw user uploads)
    gray = rgb.mean(axis=2)
    ys, xs = np.where(gray > thresh)
    if len(ys) < 100:
        return rgb
    return rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def enhance_clahe(rgb_uint8, clip=2.0, grid=8):
    # identical to the training notebook: CLAHE on the L channel of LAB
    lab = cv2.cvtColor(rgb_uint8, cv2.COLOR_RGB2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=clip, tileGridSize=(grid, grid)).apply(l)
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2RGB)


class SmartEyeModel:
    def __init__(self, model_dir, quality_fn=None, gradcam_fn=None):
        with open(os.path.join(model_dir, 'model_contract.json')) as f:
            self.contract = json.load(f)
        self.labels = self.contract['labels_order']
        self.size = int(self.contract['input_shape'][0])
        self.task = self.contract.get('task', 'multilabel')
        if self.task == 'multilabel':
            self.thresholds = np.array([self.contract['thresholds'][l] for l in self.labels], dtype=np.float32)
        else:
            self.thresholds = None          # multiclass: the class with the highest score wins
        self.label_names = self.contract.get('label_names', {})
        self.tta_views = self.contract.get('tta_views', ['none'])
        self.enhancement = self.contract.get('enhancement', {'method': 'none'})
        self.unknown_threshold = self.contract.get('unknown_threshold')
        self.model = tf.keras.models.load_model(os.path.join(model_dir, self.contract['model_file']), compile=False)
        self.quality_fn = quality_fn or default_quality_check
        self.gradcam_fn = gradcam_fn
        self.model(np.zeros((1, self.size, self.size, 3), np.float32))   # warm-up

    # ---------- loading ----------
    def decode(self, data):
        if data is None or len(data) == 0:
            raise InvalidImageError('Empty file')
        if len(data) > MAX_BYTES:
            raise InvalidImageError('File too large (max 15 MB)')
        try:
            img = Image.open(io.BytesIO(data))
            img = ImageOps.exif_transpose(img)
            img = img.convert('RGB')
        except (UnidentifiedImageError, OSError, ValueError) as e:
            raise InvalidImageError(f'Not a valid image file ({type(e).__name__})')
        rgb = np.array(img, dtype=np.uint8)
        if rgb.ndim != 3 or rgb.shape[0] < 32 or rgb.shape[1] < 32:
            raise InvalidImageError('Image is too small')
        return rgb

    def preprocess(self, rgb, raw_upload=True):
        # must match training exactly: [crop] -> resize -> uint8 -> enhancement -> float32
        if raw_upload:
            rgb = crop_fundus(rgb)
        x = tf.image.resize(tf.convert_to_tensor(rgb), (self.size, self.size))
        x = tf.cast(tf.clip_by_value(tf.round(x), 0, 255), tf.uint8).numpy()
        if self.enhancement.get('method') == 'clahe':
            x = enhance_clahe(x, self.enhancement.get('clahe_clip_limit', 2.0), self.enhancement.get('clahe_tile_grid', 8))
        return x.astype(np.float32)          # 0..255 — normalization is inside the model

    # ---------- prediction ----------
    def scores_batch(self, batch):
        batch = np.asarray(batch, np.float32)
        total = None
        for view in self.tta_views:
            v = batch
            if view in ('flip_lr', 'flip_both'):
                v = v[:, :, ::-1, :]
            if view in ('flip_ud', 'flip_both'):
                v = v[:, ::-1, :, :]
            p = self.model.predict(np.ascontiguousarray(v), verbose=0)
            total = p if total is None else total + p
        return total / len(self.tta_views)

    def to_pred(self, scores):
        # scores (n, labels) -> 0/1 matrix using the contract's decision rule
        scores = np.asarray(scores)
        if self.task == 'multiclass':
            return np.eye(len(self.labels), dtype=int)[scores.argmax(axis=1)]
        return (scores >= self.thresholds).astype(int)

    def format_result(self, scores):
        flags = self.to_pred(np.asarray(scores)[None])[0]
        preds = []
        for j, lab in enumerate(self.labels):
            preds.append({'label': lab, 'name': self.label_names.get(lab, lab),
                          'score': round(float(scores[j]), 4),
                          'threshold': None if self.thresholds is None else float(self.thresholds[j]),
                          'positive': bool(flags[j])})
        preds.sort(key=lambda p: p['score'], reverse=True)
        positives = [p['label'] for p in preds if p['positive']]
        out = {'task': self.task, 'predictions': preds, 'positive_labels': positives, 'top_label': preds[0]['label'],
               'confidence': 'normal', 'message': None}
        if self.unknown_threshold is not None and preds[0]['score'] < self.unknown_threshold:
            out['confidence'] = 'low'
            out['message'] = 'The model is not confident about this image. Please consult an ophthalmologist.'
        return out

    def analyze_bytes(self, data, raw_upload=True, gradcam_label=None):
        rgb = self.decode(data)
        quality = self.quality_fn(rgb)
        result = {'status': 'rejected', 'quality': quality, 'disclaimer': DISCLAIMER}
        if not quality.get('accepted', False):
            return result                                     # never predict on a rejected image
        x = self.preprocess(rgb, True)       # always the same crop -> resize -> enhancement as training
        scores = self.scores_batch(x[None])[0]
        result.update(self.format_result(scores))
        result['status'] = 'ok'
        if self.gradcam_fn is not None:
            target = gradcam_label or result['top_label']
            try:
                result['gradcam'] = self.gradcam_fn(self.model, x, self.labels.index(target))
            except Exception as e:
                result['gradcam_error'] = str(e)
        return result
