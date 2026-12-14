/**
 * Lip sync for models WITHOUT viseme blendshapes (our MetaPerson export has
 * 51 ARKit shapes but no visemes), built from ARKit jaw / mouth shapes.
 *
 * Two sources, combined when both exist:
 *   1. TEXT timeline — the reply text is split into mouth shapes (Arabic and
 *      English letters), each with a duration. Gives the SHAPE (open "a",
 *      rounded "o/u", closed "m/b/p", "f/v", teeth "s/t"). Re-synced to the real
 *      voice by speech-synthesis word-boundary events when the browser sends them.
 *   2. AUDIO level — when we have the audio itself (server TTS), its loudness
 *      scales the mouth, so pauses close it and loud syllables open it.
 *
 * Output: ARKit weights { jawOpen, mouthFunnel, … } read by the avatar every frame.
 * When speech ends the weights go to zero — the mouth never keeps moving on its own.
 */

export const MOUTH_POSES = {
  rest: {},
  A: { jawOpen: 0.42, mouthLowerDownLeft: 0.25, mouthLowerDownRight: 0.25, mouthUpperUpLeft: 0.08, mouthUpperUpRight: 0.08 },
  E: { jawOpen: 0.2, mouthStretchLeft: 0.32, mouthStretchRight: 0.32, mouthSmileLeft: 0.12, mouthSmileRight: 0.12, mouthLowerDownLeft: 0.1, mouthLowerDownRight: 0.1 },
  O: { jawOpen: 0.3, mouthFunnel: 0.45, mouthPucker: 0.15 },
  U: { jawOpen: 0.1, mouthPucker: 0.55, mouthFunnel: 0.2 },
  M: { mouthClose: 0.2, mouthPressLeft: 0.35, mouthPressRight: 0.35, mouthRollLower: 0.1 },
  F: { jawOpen: 0.06, mouthRollLower: 0.38, mouthUpperUpLeft: 0.18, mouthUpperUpRight: 0.18 },
  S: { jawOpen: 0.1, mouthStretchLeft: 0.18, mouthStretchRight: 0.18, mouthUpperUpLeft: 0.06, mouthUpperUpRight: 0.06 },
  L: { jawOpen: 0.2, mouthLowerDownLeft: 0.1, mouthLowerDownRight: 0.1 },
};

const CLASS = new Map();
const add = (cls, chars) => [...chars].forEach((c) => CLASS.set(c, cls));
// English
add('A', 'aAhH');
add('E', 'eEiIyY');
add('O', 'oO');
add('U', 'uUwWqQ');
add('M', 'mMbBpP');
add('F', 'fFvV');
add('S', 'sSzZtTdDnNcCkKgGjJxXrR');
add('L', 'lL');
// Arabic letters + short vowel marks
add('A', 'اأإآءعحهةىَ');
add('E', 'يئِ');
add('O', 'وؤُ');
add('M', 'مب');
add('F', 'ف');
add('S', 'تثدذرزسشصضطظنجكقغخ');
add('L', 'ل');

const DURATION = { A: 0.095, E: 0.085, O: 0.095, U: 0.09, M: 0.075, F: 0.07, S: 0.06, L: 0.065 };
const PAUSE = /[.!?؟،,;:\n…]/;

/**
 * Split text into timed mouth segments.
 * @returns {{ segments: {pose, start, dur, index}[], duration: number }}
 */
export function textToTimeline(text, lang = 'en', rate = 1) {
  const speed = (lang === 'ar' ? 0.88 : 1) * Math.max(0.5, Math.min(2, rate));
  const segments = [];
  let t = 0;
  let prev = null;
  const chars = [...String(text || '')];
  chars.forEach((ch, index) => {
    let pose;
    let dur;
    if (PAUSE.test(ch)) {
      pose = 'rest';
      dur = 0.28;
    } else if (/\s/.test(ch)) {
      pose = 'rest';
      dur = 0.045;
    } else {
      pose = CLASS.get(ch);
      if (!pose) return; // digits, symbols, emoji: no mouth change
      dur = DURATION[pose];
      if (pose === prev) dur *= 0.6; // doubled letters ("ll", "ss") are not two full shapes
    }
    dur /= speed;
    segments.push({ pose, start: t, dur, index });
    t += dur;
    prev = pose;
  });
  return { segments, duration: t };
}

/** Index of the first segment at or after a character position (for word-boundary resync). */
export function segmentForChar(timeline, charIndex) {
  const s = timeline.segments.find((seg) => seg.index >= charIndex);
  return s || null;
}

/** ARKit weights at time t, cross-fading between neighbouring shapes. */
export function poseWeightsAt(timeline, t, out = {}) {
  for (const k of Object.keys(out)) out[k] = 0;
  const segs = timeline.segments;
  if (!segs.length || t < 0 || t >= timeline.duration) return out;
  let lo = 0;
  let hi = segs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (segs[mid].start <= t) lo = mid;
    else hi = mid - 1;
  }
  const seg = segs[lo];
  const next = segs[lo + 1];
  const k = (t - seg.start) / seg.dur; // 0 … 1 inside this shape
  const blend = next && k > 0.6 ? (k - 0.6) / 0.4 : 0; // ease into the next shape
  const a = MOUTH_POSES[seg.pose];
  const b = next ? MOUTH_POSES[next.pose] : MOUTH_POSES.rest;
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const key of keys) out[key] = (a[key] || 0) * (1 - blend) + (b[key] || 0) * blend;
  return out;
}

/**
 * Loudness + brightness of the playing audio, 0 … 1, from an AnalyserNode.
 */
export function createAudioMeter(analyser) {
  const time = new Float32Array(analyser.fftSize);
  const freq = new Uint8Array(analyser.frequencyBinCount);
  const binHz = analyser.context.sampleRate / analyser.fftSize;
  let smooth = 0;
  return function measure() {
    analyser.getFloatTimeDomainData(time);
    let sum = 0;
    for (let i = 0; i < time.length; i += 1) sum += time[i] * time[i];
    const rms = Math.sqrt(sum / time.length);
    const level = Math.min(1, Math.max(0, (rms - 0.012) / 0.16));
    smooth = level > smooth ? smooth + (level - smooth) * 0.6 : smooth + (level - smooth) * 0.25; // fast open, slower close
    analyser.getByteFrequencyData(freq);
    let low = 0;
    let high = 0;
    for (let i = 0; i < freq.length; i += 1) {
      const hz = i * binHz;
      if (hz > 100 && hz < 900) low += freq[i];
      else if (hz > 2000 && hz < 6000) high += freq[i];
    }
    const brightness = low + high > 0 ? high / (low + high) : 0;
    return { level: smooth, brightness };
  };
}

/** Mouth weights from audio alone (no text shapes): open with loudness, wider when bright, rounder when dark. */
export function audioWeights(level, brightness, out = {}) {
  for (const k of Object.keys(out)) out[k] = 0;
  out.jawOpen = level * 0.45;
  out.mouthLowerDownLeft = out.mouthLowerDownRight = level * 0.2;
  out.mouthStretchLeft = out.mouthStretchRight = level * brightness * 0.35;
  out.mouthFunnel = level * (1 - brightness) * 0.25;
  return out;
}
