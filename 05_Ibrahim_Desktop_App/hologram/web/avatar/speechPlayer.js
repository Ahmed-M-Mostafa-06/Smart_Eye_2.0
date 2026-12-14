/**
 * Speech player — speaks one reply on THIS device and drives the avatar's mouth.
 *
 * Used on the tablet (hologram, with sound) and on the PC (with sound when no
 * tablet is connected, or `silent` just to move the PC avatar's mouth while the
 * tablet speaks).
 *
 *   mode 'browser'  device text-to-speech (speechSynthesis): Arabic / English voice
 *                   of the device; mouth from the text, re-synced on word boundaries
 *   mode 'audio'    audio file from a server TTS (/__hologram/audio/<id>); mouth from
 *                   the text, scaled by the real loudness of the audio
 *   silent          no sound at all; mouth from the text timeline only
 *
 * The mouth stops (weights → 0) exactly when the speech ends, errors or is stopped.
 *
 * speechRef.current = { active, weights, energy }  ← read by the avatar every frame
 */
import { audioWeights, createAudioMeter, poseWeightsAt, segmentForChar, textToTimeline } from './lipsync.js';

let audioCtx = null;

export function getAudioContext() {
  if (!audioCtx && typeof window !== 'undefined') {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx) audioCtx = new Ctx();
  }
  return audioCtx;
}

/** Call from a tap / click handler: allows sound afterwards (browser autoplay rules). */
export async function unlockAudio() {
  let ok = false;
  try {
    const ctx = getAudioContext();
    if (ctx && ctx.state !== 'running') await ctx.resume();
    if (ctx) {
      const src = ctx.createBufferSource();
      src.buffer = ctx.createBuffer(1, 1, 22050);
      src.connect(ctx.destination);
      src.start(0);
    }
    ok = ctx ? ctx.state === 'running' : false;
  } catch {
    ok = false;
  }
  try {
    if (window.speechSynthesis) {
      const u = new SpeechSynthesisUtterance(' ');
      u.volume = 0;
      window.speechSynthesis.speak(u);
    }
  } catch {
    /* no speech synthesis */
  }
  return ok;
}

export function isAudioUnlocked() {
  return audioCtx?.state === 'running';
}

/** Which voices this device has for Arabic / English (voices load asynchronously). */
export function voiceSupport() {
  const voices = window.speechSynthesis?.getVoices?.() || [];
  return {
    synthesis: Boolean(window.speechSynthesis),
    ar: voices.some((v) => /^ar/i.test(v.lang)),
    arEG: voices.some((v) => /^ar[-_]EG/i.test(v.lang)),
    en: voices.some((v) => /^en/i.test(v.lang)),
    count: voices.length,
  };
}

function pickVoice(lang) {
  const voices = window.speechSynthesis?.getVoices?.() || [];
  if (lang === 'ar') {
    return voices.find((v) => /^ar[-_]EG/i.test(v.lang)) || voices.find((v) => /^ar/i.test(v.lang)) || null;
  }
  return voices.find((v) => /^en[-_]US/i.test(v.lang) && /google|natural|online/i.test(v.name)) || voices.find((v) => /^en[-_]US/i.test(v.lang)) || voices.find((v) => /^en/i.test(v.lang)) || null;
}

export function createSpeechPlayer({ speechRef, onEvent = () => {} }) {
  let current = null; // { id, timeline, clockStart, offset, ended, ... }
  let raf = 0;
  let muted = false;
  const weights = {};

  const now = () => performance.now() / 1000;

  function setMouth(active, energy = 0) {
    if (import.meta.env?.DEV) {
      // Dev-only hook for automated tests.
      const d = (window.__lipsync ||= { frames: 0, maxJaw: 0 });
      d.active = active;
      d.jaw = active ? weights.jawOpen || 0 : 0;
      d.energy = energy;
      d.id = current?.id ?? null;
      d.muted = muted;
      d.mode = current ? (current.audio ? 'audio' : current.silent ? 'silent' : 'browser') : null;
      if (active) {
        d.frames += 1;
        d.maxJaw = Math.max(d.maxJaw, d.jaw);
      }
    }
    if (!speechRef) return;
    speechRef.current = { active, weights: active ? weights : null, energy };
  }

  function finish(type, extra = {}) {
    if (!current) return;
    const c = current;
    current = null;
    cancelAnimationFrame(raf);
    c.cleanup?.();
    for (const k of Object.keys(weights)) weights[k] = 0;
    setMouth(false);
    onEvent({ type, id: c.id, ...extra });
  }

  function loop() {
    const c = current;
    if (!c) return;
    let t;
    if (c.audio) t = c.audio.currentTime * c.scale;
    else if (c.utterance && !c.started) t = -1; // voice not started yet: mouth closed
    else t = now() - c.clockStart + c.offset;

    poseWeightsAt(c.timeline, t, weights);
    let energy = 0;
    if (c.meter) {
      const { level, brightness } = c.meter();
      energy = level;
      const hasShape = Object.values(weights).some((v) => v > 0);
      if (hasShape) for (const k of Object.keys(weights)) weights[k] *= 0.35 + level * 1.1;
      else audioWeights(level, brightness, weights);
    } else {
      energy = weights.jawOpen ? Math.min(1, weights.jawOpen * 2) : 0;
    }
    setMouth(true, energy);

    // Silent playback (or a voice that never fires 'end'): stop when the timeline is done.
    if (c.silent && t >= c.timeline.duration + 0.15) return finish('speech-end', { silent: true });
    if (c.deadline && now() > c.deadline) return finish('speech-end', { timeout: true });
    raf = requestAnimationFrame(loop);
  }

  function startLoop() {
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(loop);
  }

  function playSilent(speech, timeline) {
    current = { id: speech.id, timeline, clockStart: now(), offset: 0, silent: true };
    onEvent({ type: 'speech-start', id: speech.id, silent: true });
    startLoop();
  }

  function playBrowser(speech, timeline) {
    const synth = window.speechSynthesis;
    if (!synth) {
      onEvent({ type: 'speech-error', id: speech.id, reason: 'no-synthesis' });
      return playSilent(speech, timeline);
    }
    const voice = pickVoice(speech.lang);
    if (!voice && speech.lang === 'ar') {
      // No Arabic voice on this device: a non-Arabic voice "finishes" instantly with no sound.
      // Tell the controller, and still move the lips with the text so the reply is visibly spoken.
      onEvent({ type: 'speech-warning', id: speech.id, reason: 'no-arabic-voice' });
      return playSilent(speech, timeline);
    }
    const u = new SpeechSynthesisUtterance(speech.text);
    u.lang = speech.lang === 'ar' ? 'ar-EG' : 'en-US';
    if (voice) u.voice = voice;
    u.rate = speech.rate || 1;
    u.volume = muted ? 0 : 1;
    const c = { id: speech.id, timeline, clockStart: now(), offset: 0, started: false, utterance: u };
    // A voice that never fires 'end' must not leave the mouth moving forever.
    c.deadline = now() + timeline.duration * 2.5 + 8;
    c.cleanup = () => {
      u.onend = u.onerror = u.onboundary = u.onstart = null;
    };
    u.onstart = () => {
      if (current !== c) return;
      c.started = true;
      c.clockStart = now();
      onEvent({ type: 'speech-start', id: speech.id, voice: voice?.name || null });
    };
    u.onboundary = (e) => {
      if (current !== c || typeof e.charIndex !== 'number') return;
      const seg = segmentForChar(timeline, e.charIndex);
      if (seg) {
        c.offset = seg.start;
        c.clockStart = now();
      }
    };
    u.onend = () => current === c && finish('speech-end');
    u.onerror = (e) => {
      if (current !== c) return;
      const reason = e?.error || 'synthesis-error';
      if (reason === 'interrupted' || reason === 'canceled') return finish('speech-end', { interrupted: true });
      finish('speech-error', { reason });
    };
    current = c;
    synth.cancel();
    synth.speak(u);
    startLoop();
  }

  function playAudio(speech, timeline) {
    const ctx = getAudioContext();
    const audio = new Audio();
    audio.crossOrigin = 'anonymous';
    audio.src = speech.url;
    audio.muted = muted;
    const c = { id: speech.id, timeline, audio, scale: 1 };
    let source = null;
    try {
      if (ctx) {
        source = ctx.createMediaElementSource(audio);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        source.connect(analyser);
        analyser.connect(ctx.destination);
        c.meter = createAudioMeter(analyser);
      }
    } catch {
      c.meter = null;
    }
    c.cleanup = () => {
      audio.onended = audio.onerror = audio.onloadedmetadata = null;
      audio.pause();
      try {
        source?.disconnect();
      } catch {
        /* already disconnected */
      }
    };
    audio.onloadedmetadata = () => {
      // Stretch the text shapes over the real audio length.
      if (Number.isFinite(audio.duration) && audio.duration > 0 && timeline.duration > 0) c.scale = timeline.duration / audio.duration;
    };
    audio.onended = () => current === c && finish('speech-end');
    audio.onerror = () => {
      if (current !== c) return;
      finish('speech-error', { reason: 'audio-load-failed' });
    };
    current = c;
    audio
      .play()
      .then(() => {
        if (current !== c) return;
        onEvent({ type: 'speech-start', id: speech.id, audio: true });
        startLoop();
      })
      .catch((err) => {
        if (current !== c) return;
        const locked = err?.name === 'NotAllowedError';
        // Keep the conversation going: animate silently and tell the controller why.
        c.cleanup();
        current = null;
        onEvent({ type: 'speech-warning', id: speech.id, reason: locked ? 'audio-locked' : 'audio-play-failed' });
        playSilent(speech, timeline);
      });
  }

  return {
    /** speech = { id, text, lang: 'ar'|'en', mode: 'browser'|'audio', url?, rate? } */
    play(speech, { silent = false } = {}) {
      this.stop();
      const timeline = textToTimeline(speech.text, speech.lang, speech.rate || 1);
      if (silent) return playSilent(speech, timeline);
      if (speech.mode === 'audio' && speech.url) return playAudio(speech, timeline);
      return playBrowser(speech, timeline);
    },
    stop() {
      if (!current) return;
      const c = current;
      if (c.utterance) window.speechSynthesis?.cancel();
      finish('speech-end', { stopped: true });
    },
    setMuted(value) {
      muted = Boolean(value);
      if (current?.audio) current.audio.muted = muted;
      // speechSynthesis volume cannot change mid-utterance; it applies from the next reply.
    },
    get playingId() {
      return current?.id ?? null;
    },
  };
}
