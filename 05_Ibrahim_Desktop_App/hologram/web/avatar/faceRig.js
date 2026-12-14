/**
 * Face rig — finds what a GLB model can actually do and gives every facial
 * blendshape a single canonical name, whatever the exporter called it.
 *
 *   ARKit 52  → camelCase Apple names: mouthSmileLeft, eyeBlinkRight, jawOpen …
 *               accepted spellings: mouthSmileLeft, mouthSmile_L, mouth_smile_left,
 *               "blendShape1.mouthSmile_L", ARKit_mouthSmileLeft …
 *   Oculus 15 → viseme_sil, viseme_PP, viseme_FF, viseme_TH, viseme_DD, viseme_kk,
 *               viseme_CH, viseme_SS, viseme_nn, viseme_RR, viseme_aa, viseme_E,
 *               viseme_I, viseme_O, viseme_U  (also "v_aa", "vrc.v_aa", "visemeAA" …)
 *   VRM       → vrm:joy, vrm:sorrow, vrm:angry, vrm:fun, vrm:surprised, vrm:blink,
 *               vrm:blinkLeft, vrm:blinkRight, vrm:a, vrm:i, vrm:u, vrm:e, vrm:o
 *
 * Names that match nothing are listed in `unknownMorphs`, so a new model's
 * naming can be checked (and mapped) instead of silently doing nothing.
 */

export const ARKIT_NAMES = [
  'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight',
  'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight',
  'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookInLeft', 'eyeLookInRight',
  'eyeLookOutLeft', 'eyeLookOutRight', 'eyeLookUpLeft', 'eyeLookUpRight', 'eyeSquintLeft', 'eyeSquintRight',
  'eyeWideLeft', 'eyeWideRight',
  'jawForward', 'jawLeft', 'jawOpen', 'jawRight',
  'mouthClose', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthFrownLeft', 'mouthFrownRight', 'mouthFunnel',
  'mouthLeft', 'mouthLowerDownLeft', 'mouthLowerDownRight', 'mouthPressLeft', 'mouthPressRight', 'mouthPucker',
  'mouthRight', 'mouthRollLower', 'mouthRollUpper', 'mouthShrugLower', 'mouthShrugUpper', 'mouthSmileLeft',
  'mouthSmileRight', 'mouthStretchLeft', 'mouthStretchRight', 'mouthUpperUpLeft', 'mouthUpperUpRight',
  'noseSneerLeft', 'noseSneerRight', 'tongueOut',
];

export const VISEME_NAMES = ['sil', 'PP', 'FF', 'TH', 'DD', 'kk', 'CH', 'SS', 'nn', 'RR', 'aa', 'E', 'I', 'O', 'U'].map((v) => `viseme_${v}`);

// Single-word ARKit names whose "Left/Right" ending is a direction, not a side.
const NOT_SIDED = new Set(['mouthLeft', 'mouthRight', 'jawLeft', 'jawRight']);

const squash = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');

const LOOKUP = (() => {
  const map = new Map();
  for (const name of ARKIT_NAMES) {
    map.set(squash(name), name);
    const m = /^(.*)(Left|Right)$/.exec(name);
    if (m && !NOT_SIDED.has(name)) {
      const base = squash(m[1]);
      const side = m[2] === 'Left' ? 'l' : 'r';
      map.set(base + side, name); // mouthSmile_L → mouthsmilel
    }
  }
  const oculus = { sil: 'sil', pp: 'PP', ff: 'FF', th: 'TH', dd: 'DD', kk: 'kk', ch: 'CH', ss: 'SS', nn: 'nn', rr: 'RR', aa: 'aa', e: 'E', ih: 'I', i: 'I', oh: 'O', o: 'O', ou: 'U', u: 'U' };
  for (const [k, v] of Object.entries(oculus)) {
    ['viseme', 'v', 'vrcv', 'visemes'].forEach((p) => map.set(p + k, `viseme_${v}`));
  }
  const vrm = {
    joy: 'joy', happy: 'joy', fclalljoy: 'joy', sorrow: 'sorrow', sad: 'sorrow', fclallsorrow: 'sorrow',
    angry: 'angry', fclallangry: 'angry', fun: 'fun', fclallfun: 'fun', surprised: 'surprised', fclallsurprised: 'surprised',
    relaxed: 'fun', neutral: 'neutral', fclallneutral: 'neutral',
    blink: 'blink', fcleyeclose: 'blink', blinkl: 'blinkLeft', blinkleft: 'blinkLeft', blinkr: 'blinkRight', blinkright: 'blinkRight',
    a: 'a', aa: 'a', fclmtha: 'a', i: 'i', ih: 'i', fclmthi: 'i', u: 'u', ou: 'u', fclmthu: 'u', e: 'e', ee: 'e', fclmthe: 'e', o: 'o', oh: 'o', fclmtho: 'o',
  };
  for (const [k, v] of Object.entries(vrm)) if (!map.has(k)) map.set(k, `vrm:${v}`);
  return map;
})();

/** Canonical name for a morph target, or null if it is not a known facial shape. */
export function canonicalMorphName(raw) {
  if (!raw) return null;
  // Drop exporter namespaces: "blendShape1.eyeBlink_L", "Body|mouthSmile", "ARKit_jawOpen"
  const last = String(raw).split(/[.|:/]/).pop();
  const cleaned = last.replace(/^(arkit|blendshape\d*|bs|shape|morph)[_-]?/i, '');
  return LOOKUP.get(squash(cleaned)) ?? LOOKUP.get(squash(last)) ?? null;
}

const EYE_L = /^(left[_ ]?eye|eye[_ .]?(l|left)|eyeleft|grp_eyeleft|cc_base_l_eye)$/i;
const EYE_R = /^(right[_ ]?eye|eye[_ .]?(r|right)|eyeright|grp_eyeright|cc_base_r_eye)$/i;

/**
 * Inspect a (cloned) scene. Returns the morph slots per mesh, the eye / head /
 * neck / spine nodes and a summary used for the capability report.
 */
export function buildFaceRig(scene) {
  const meshes = [];
  const keys = new Set();
  const unknown = new Set();
  let head = null;
  let neck = null;
  let spine = null;
  let eyeL = null;
  let eyeR = null;

  scene.traverse((obj) => {
    const name = obj.name || '';
    if (obj.isMesh && obj.morphTargetDictionary && obj.morphTargetInfluences) {
      const slots = [];
      for (const [morph, idx] of Object.entries(obj.morphTargetDictionary)) {
        const key = canonicalMorphName(morph);
        if (key) {
          slots.push({ key, idx });
          keys.add(key);
        } else unknown.add(morph);
      }
      if (slots.length) meshes.push({ mesh: obj, slots });
    }
    const isNode = obj.isBone || obj.type === 'Object3D' || obj.isGroup;
    if (!isNode) return;
    if (!eyeL && EYE_L.test(name)) eyeL = obj;
    if (!eyeR && EYE_R.test(name)) eyeR = obj;
    if (!obj.isBone) return;
    if (!head && /head/i.test(name) && !/top|end|nub/i.test(name)) head = obj;
    if (!neck && /neck/i.test(name) && !/end|nub/i.test(name)) neck = obj;
    if (!spine && /(spine2|spine1|chest|upperchest)$/i.test(name)) spine = obj;
  });

  const arkit = ARKIT_NAMES.filter((n) => keys.has(n));
  const visemes = VISEME_NAMES.filter((n) => keys.has(n));
  const vrm = [...keys].filter((k) => k.startsWith('vrm:'));

  return {
    meshes,
    keys,
    nodes: { head, neck, spine, eyeL, eyeR },
    summary: {
      arkitCount: arkit.length,
      arkitMissing: ARKIT_NAMES.filter((n) => !keys.has(n)),
      visemeCount: visemes.length,
      visemesMissing: VISEME_NAMES.filter((n) => !keys.has(n)),
      vrmCount: vrm.length,
      unknownMorphs: [...unknown].slice(0, 80),
      hasEyeNodes: Boolean(eyeL && eyeR),
      hasHeadBone: Boolean(head),
    },
  };
}
