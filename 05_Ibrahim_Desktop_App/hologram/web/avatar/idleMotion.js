/**
 * Idle motion engine — the "alive" layer shared by every avatar.
 *
 * Pure JavaScript (no React / three.js), so it can be unit-tested in Node.
 * Call `update(t, dt, activity)` once per frame; it returns:
 *
 *   blink      0 … 1   eyelid closure from blinking (1 = closed)
 *   gaze       { x, y } eye rotation in radians (x = yaw, + = avatar's left; y = pitch, + = up)
 *   head       { pitch, yaw, roll } small head rotation in radians (+ pitch = nod down)
 *   breathe    −1 … 1  breathing phase (≈ 15 breaths per minute)
 *
 * Behaviour per activity
 *   idle       looks at the viewer, small saccades every 1–3.5 s, now and then glances away
 *   listening  steadier gaze on the viewer, fewer saccades, slight attentive head tilt
 *   thinking   eyes drift up and to one side, head follows a little, blinks a bit more
 *   speaking   more head movement, short glances away while "talking"
 *
 * Blinks (≈15–20 per minute): fast close (≈70 ms), short hold, slower open (≈120 ms); 15 % are double
 * blinks; a large gaze shift often triggers a blink, like real eyes do.
 */

const PROFILES = {
  idle: { saccadeEvery: [1.0, 3.5], saccadeSize: 0.07, awayChance: 0.12, awaySize: 0.22, blinkMean: 4.2, headAmp: 1, tilt: 0, focus: [0, 0] },
  listening: { saccadeEvery: [1.8, 4.5], saccadeSize: 0.035, awayChance: 0.03, awaySize: 0.12, blinkMean: 4.8, headAmp: 0.7, tilt: 0.05, focus: [0, 0] },
  thinking: { saccadeEvery: [0.9, 2.2], saccadeSize: 0.05, awayChance: 0, awaySize: 0, blinkMean: 3.0, headAmp: 0.8, tilt: -0.03, focus: [0.2, 0.16] },
  speaking: { saccadeEvery: [0.8, 2.6], saccadeSize: 0.06, awayChance: 0.18, awaySize: 0.16, blinkMean: 3.6, headAmp: 1.6, tilt: 0, focus: [0, 0] },
};

export const ACTIVITIES = Object.keys(PROFILES);

const BLINK_CLOSE = 0.07;
const BLINK_HOLD = 0.03;
const BLINK_OPEN = 0.12;
const BLINK_TOTAL = BLINK_CLOSE + BLINK_HOLD + BLINK_OPEN;

/** Exponential smoothing that is independent of frame rate. */
function damp(current, target, lambda, dt) {
  return current + (target - current) * (1 - Math.exp(-lambda * dt));
}

/** Seeded pseudo-random generator so tests are repeatable. */
export function makeRandom(seed = Math.floor(Math.random() * 2 ** 31)) {
  let s = seed >>> 0 || 1;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    return ((s >>> 0) % 1_000_000) / 1_000_000;
  };
}

export function createIdleMotion({ random = makeRandom() } = {}) {
  const rand = (a, b) => a + (b - a) * random();
  // Random phases so two avatars (PC + tablet) never move in perfect lockstep.
  const phase = Array.from({ length: 8 }, () => random() * Math.PI * 2);

  const state = {
    activity: 'idle',
    thinkSide: random() < 0.5 ? -1 : 1,
    gazeTarget: { x: 0, y: 0 },
    gaze: { x: 0, y: 0 },
    headFollow: { x: 0, y: 0 },
    tilt: 0,
    nextSaccade: rand(0.6, 1.8),
    awayUntil: -1,
    blinkStart: -1,
    blinkPeak: 0,
    nextBlink: rand(1.2, 3),
    pendingDouble: false,
  };

  function scheduleBlink(t, mean) {
    state.nextBlink = t + BLINK_TOTAL + mean * rand(0.45, 1.55);
  }

  function startBlink(t) {
    if (state.blinkStart >= 0) return;
    state.blinkStart = t;
    state.blinkPeak = 0;
    state.pendingDouble = random() < 0.15;
  }

  function blinkAmount(t) {
    if (state.blinkStart < 0) return 0;
    const k = t - state.blinkStart;
    if (k < BLINK_CLOSE) return k / BLINK_CLOSE;
    if (k < BLINK_CLOSE + BLINK_HOLD) return 1;
    if (k < BLINK_TOTAL) return 1 - (k - BLINK_CLOSE - BLINK_HOLD) / BLINK_OPEN;
    return 0;
  }

  function update(t, dt, activity = 'idle') {
    const step = Math.min(Math.max(dt, 0), 0.1);
    const profile = PROFILES[activity] || PROFILES.idle;
    if (activity !== state.activity) {
      state.activity = activity;
      state.nextSaccade = t; // react immediately to the new activity
      if (activity === 'thinking') state.thinkSide = random() < 0.5 ? -1 : 1;
    }

    // ---- Saccades (where the eyes are aimed) ----------------------------
    if (t >= state.nextSaccade) {
      const [fx, fy] = profile.focus;
      const focus = { x: fx * state.thinkSide, y: fy };
      let target;
      if (state.awayUntil < t && random() < profile.awayChance) {
        const a = rand(0, Math.PI * 2);
        target = { x: Math.cos(a) * profile.awaySize, y: Math.sin(a) * profile.awaySize * 0.6 };
        state.awayUntil = t + rand(0.4, 1.1);
        state.nextSaccade = state.awayUntil;
      } else {
        target = {
          x: focus.x + rand(-1, 1) * profile.saccadeSize,
          y: focus.y + rand(-1, 1) * profile.saccadeSize * 0.6,
        };
        state.nextSaccade = t + rand(...profile.saccadeEvery);
      }
      const jump = Math.hypot(target.x - state.gazeTarget.x, target.y - state.gazeTarget.y);
      if (jump > 0.12 && random() < 0.25) startBlink(t); // big gaze shifts often come with a blink
      state.gazeTarget = target;
    }
    // Eyes move fast (≈60 ms), the head follows part of the way, slowly.
    state.gaze.x = damp(state.gaze.x, state.gazeTarget.x, 32, step);
    state.gaze.y = damp(state.gaze.y, state.gazeTarget.y, 32, step);
    state.headFollow.x = damp(state.headFollow.x, state.gazeTarget.x * 0.35, 2.2, step);
    state.headFollow.y = damp(state.headFollow.y, state.gazeTarget.y * 0.3, 2.2, step);
    state.tilt = damp(state.tilt, profile.tilt, 1.5, step);

    // ---- Blinks ----------------------------------------------------------
    if (state.blinkStart < 0 && t >= state.nextBlink) startBlink(t);
    let blink = blinkAmount(t);
    if (state.blinkStart >= 0) state.blinkPeak = Math.max(state.blinkPeak, blink);
    if (state.blinkStart >= 0 && t - state.blinkStart >= BLINK_TOTAL && state.blinkPeak < 0.8) {
      // Slow frame (e.g. a busy tablet): the whole blink fell between two frames.
      // Show one closed frame so the blink is never lost; it ends on the next frame.
      blink = 1;
      state.blinkPeak = 1;
    } else if (state.blinkStart >= 0 && t - state.blinkStart >= BLINK_TOTAL) {
      state.blinkStart = -1;
      if (state.pendingDouble) {
        state.pendingDouble = false;
        state.nextBlink = t + rand(0.08, 0.16);
      } else {
        scheduleBlink(t, profile.blinkMean);
      }
    }

    // ---- Head micro-motion + breathing ----------------------------------
    // Sum of incommensurate sines ≈ smooth noise, no repeating loop visible.
    const amp = profile.headAmp;
    const n = (i, f) => Math.sin(t * f + phase[i]);
    const head = {
      yaw: -state.headFollow.x + amp * (0.018 * n(0, 0.41) + 0.009 * n(1, 1.13)),
      pitch: -state.headFollow.y + amp * (0.012 * n(2, 0.53) + 0.006 * n(3, 1.37)),
      roll: state.tilt + amp * (0.01 * n(4, 0.37) + 0.005 * n(5, 0.97)),
    };
    const breathe = Math.sin(t * 1.55 + phase[6]);

    return { blink, gaze: { x: state.gaze.x, y: state.gaze.y }, head, breathe, activity };
  }

  return { update };
}
