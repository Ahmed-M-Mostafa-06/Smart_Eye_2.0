/**
 * Blendshape weights per expression for GLB avatars.
 *
 * Keys are CANONICAL names from faceRig.js (ARKit camelCase, "viseme_*", "vrm:*"),
 * so any exporter spelling (mouthSmile_L, mouthSmileLeft, blendShape1.mouthSmile_L…)
 * is matched automatically. Weights are 0 … 1; a model only uses the keys it has.
 *
 * Mouth keys are listed in MOUTH_KEYS: while the avatar speaks (Stage 5), the
 * lip-sync layer takes over the mouth and these are scaled down.
 */
export const MORPH_MAP = {
  happy: {
    mouthSmileLeft: 0.75, mouthSmileRight: 0.75, cheekSquintLeft: 0.45, cheekSquintRight: 0.45,
    eyeSquintLeft: 0.3, eyeSquintRight: 0.3, mouthDimpleLeft: 0.2, mouthDimpleRight: 0.2,
    browInnerUp: 0.1, jawOpen: 0.08, mouthUpperUpLeft: 0.1, mouthUpperUpRight: 0.1,
    'vrm:joy': 0.9,
  },
  sad: {
    browInnerUp: 0.8, mouthFrownLeft: 0.6, mouthFrownRight: 0.6, mouthShrugLower: 0.25,
    eyeLookDownLeft: 0.15, eyeLookDownRight: 0.15, eyeSquintLeft: 0.12, eyeSquintRight: 0.12,
    mouthPressLeft: 0.15, mouthPressRight: 0.15,
    'vrm:sorrow': 0.9,
  },
  angry: {
    browDownLeft: 0.85, browDownRight: 0.85, eyeSquintLeft: 0.4, eyeSquintRight: 0.4,
    noseSneerLeft: 0.45, noseSneerRight: 0.45, mouthPressLeft: 0.45, mouthPressRight: 0.45,
    mouthRollLower: 0.15, jawForward: 0.1,
    'vrm:angry': 0.9,
  },
  fear: {
    browInnerUp: 0.9, browOuterUpLeft: 0.5, browOuterUpRight: 0.5, eyeWideLeft: 0.75, eyeWideRight: 0.75,
    jawOpen: 0.2, mouthStretchLeft: 0.45, mouthStretchRight: 0.45, mouthFunnel: 0.08,
    'vrm:surprised': 0.8,
  },
  neutral: { mouthSmileLeft: 0.04, mouthSmileRight: 0.04, 'vrm:neutral': 1 },
};

export const MOUTH_KEYS = new Set([
  'jawOpen', 'jawForward', 'jawLeft', 'jawRight', 'mouthClose', 'mouthFunnel', 'mouthPucker', 'mouthLeft', 'mouthRight',
  'mouthRollLower', 'mouthRollUpper', 'mouthShrugLower', 'mouthShrugUpper', 'mouthSmileLeft', 'mouthSmileRight',
  'mouthFrownLeft', 'mouthFrownRight', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthUpperUpLeft', 'mouthUpperUpRight',
  'mouthLowerDownLeft', 'mouthLowerDownRight', 'mouthPressLeft', 'mouthPressRight', 'mouthStretchLeft', 'mouthStretchRight',
]);

/**
 * Subtle face added on top of the emotion while the avatar listens / thinks.
 * Kept small on purpose — the avatar should look attentive, not theatrical.
 */
export const ACTIVITY_MORPHS = {
  idle: {},
  listening: {
    browInnerUp: 0.16, browOuterUpLeft: 0.1, browOuterUpRight: 0.1, eyeWideLeft: 0.06, eyeWideRight: 0.06,
    mouthSmileLeft: 0.08, mouthSmileRight: 0.08,
  },
  thinking: {
    browDownLeft: 0.22, browInnerUp: 0.1, eyeSquintLeft: 0.15, eyeSquintRight: 0.15,
    mouthPressLeft: 0.22, mouthPressRight: 0.22, mouthRollLower: 0.12, mouthLeft: 0.1,
  },
  speaking: { browInnerUp: 0.05 },
};
