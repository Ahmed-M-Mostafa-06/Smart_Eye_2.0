/**
 * GLB avatar — plain Three.js port of the NLP project's GlbAvatar.jsx (React Three Fiber).
 *
 * The per-frame logic is the original, line for line; only the React plumbing changed:
 *   useGLTF  -> GLTFLoader.loadAsync      useMemo(rig) -> constructor      useFrame -> update(t, dt)
 *
 * Layers, combined every frame (later layers win where they overlap):
 *   1. emotion     ARKit blendshape weights for the 5 expressions (morphMap.js)
 *   2. idle        blinking, eye saccades, head micro-motion, breathing (idleMotion.js)
 *   3. activity    small listening / thinking face (ACTIVITY_MORPHS) + SMART EYE 'error'
 *   4. speech      lip-sync weights from `speech` take over the mouth while talking
 * Head / neck / eye bones are rotated ON TOP of their rest pose.
 *
 * SMART EYE changes: full-body framing in millimetres for the box (smartEyeAvatar.js), the 'error'
 * activity, in-memory texture resizing. No procedural fallback: a load failure is reported, not hidden.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EMOTION_META } from './emotionMapping.js';
import { buildFaceRig } from './faceRig.js';
import { createIdleMotion } from './idleMotion.js';
import { MORPH_MAP, MOUTH_KEYS } from './morphMap.js';
import { findArmBones, relaxPose } from './poseRig.js';
import { ERROR_HEAD_POSE, FULL_BODY, SMART_EYE_ACTIVITY_MORPHS, countTriangles, optimizeTextures } from './smartEyeAvatar.js';

function findClipForExpression(clips, expression) {
  const aliases = EMOTION_META[expression]?.aliases ?? [expression];
  return clips.find((c) => aliases.some((a) => c.name.toLowerCase().includes(a)));
}

/** Full body, head to feet, uniform scale (original proportions), feet on the box floor line. */
function computeFraming(scene) {
  scene.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(scene, true);   // precise: skinned + relaxed pose
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const scale = FULL_BODY.heightMm / size.y;
  return {
    scale,
    position: [-center.x * scale, FULL_BODY.feetY - box.min.y * scale, -center.z * scale],
    fullBody: true,
    modelHeight: size.y,
  };
}

const tmpQ = new THREE.Quaternion();
const tmpP = new THREE.Quaternion();
const tmpE = new THREE.Euler(0, 0, 0, 'YXZ');

/** Rotate `node` by a model-space delta (yaw, pitch, roll) on top of its rest rotation. (original) */
function applyDelta(node, rest, rootQ, yaw, pitch, roll) {
  if (!node) return;
  tmpE.set(pitch, yaw, roll);
  const d = tmpQ.setFromEuler(tmpE);
  d.premultiply(rootQ).multiply(tmpP.copy(rootQ).invert());
  node.parent.getWorldQuaternion(tmpP);
  const parentInv = tmpP.clone().invert();
  node.quaternion.copy(parentInv).multiply(d).multiply(tmpP).multiply(rest);
}

const EXPRESSION_POSE = { happy: [-0.04, 0.05], sad: [0.14, -0.06], angry: [0.06, 0], fear: [-0.05, 0.03], neutral: [0, 0] };

export class GlbAvatar {
  static async load(url, { texturePolicy = 'balanced' } = {}) {
    const gltf = await new GLTFLoader().loadAsync(url);
    return new GlbAvatar(url, gltf, texturePolicy);
  }

  constructor(url, gltf, texturePolicy) {
    this.url = url;
    this.gltf = gltf;
    const scene = gltf.scene;           // single instance per page: no clone needed
    this.scene = scene;
    this.group = new THREE.Group();     // <group ref={group}> in the original

    // ---- rig (original useMemo) ----
    scene.traverse((obj) => {
      if (obj.isMesh) obj.frustumCulled = false; // skinned/morphed meshes can be culled wrongly
    });
    const pose = relaxPose(scene);
    const arms = findArmBones(scene);
    const r = buildFaceRig(scene);
    const rest = new Map();
    Object.values(r.nodes).forEach((n) => n && rest.set(n, n.quaternion.clone()));
    for (const side of ['L', 'R']) {
      ['shoulder', 'arm', 'fore', 'hand'].forEach((k) => arms[side][k] && rest.set(arms[side][k], arms[side][k].quaternion.clone()));
    }
    const weights = new Map([...r.keys].map((k) => [k, 0]));
    this.rig = { ...r, rest, weights, arms, pose, framing: computeFraming(scene) };
    this.textureReport = optimizeTextures(scene, { policy: texturePolicy });
    this.triangles = countTriangles(scene);

    const f = this.rig.framing;
    scene.scale.setScalar(f.scale);
    scene.position.set(...f.position);
    this.group.add(scene);

    this.idle = createIdleMotion();
    this.rootQ = new THREE.Quaternion();
    this.headPose = { pitch: 0, roll: 0 };
    this.nod = 0;
    this.expression = 'neutral';
    this.activity = 'idle';
    this.breatheScale = FULL_BODY.heightMm / 3.75; // original moved the group in units of a 3.75-tall body
    this.debug = {};
  }

  /** Same fields as the original onCapabilities report. */
  capabilities() {
    const s = this.rig.summary;
    const clips = this.gltf.animations;
    const clipMatches = ['happy', 'sad', 'angry', 'neutral', 'fear'].filter((e) => findClipForExpression(clips, e));
    return {
      kind: 'glb', url: this.url,
      facialSupport: s.arkitCount > 0 || s.vrmCount > 0 ? 'morph' : clipMatches.length > 0 ? 'clips' : 'none',
      arkitCount: s.arkitCount, visemeCount: s.visemeCount, vrmCount: s.vrmCount,
      hasEyeNodes: s.hasEyeNodes, hasHeadBone: s.hasHeadBone, fullBody: true,
      pose: this.rig.pose.reason, poseApplied: this.rig.pose.applied,
      animationClips: clips.map((a) => a.name), emotionClips: clipMatches,
      arkitMissing: s.arkitMissing, visemesMissing: s.visemesMissing.length, unknownMorphs: s.unknownMorphs.length,
      triangles: this.triangles, textures: this.textureReport,
    };
  }

  /** Bounding box of the avatar in design-space millimetres (world = mm). */
  bboxMm() {
    this.group.updateMatrixWorld(true);
    const b = new THREE.Box3().setFromObject(this.group, true);
    return { top: +b.max.y.toFixed(2), bottom: +b.min.y.toFixed(2), left: +b.min.x.toFixed(2), right: +b.max.x.toFixed(2),
             height: +(b.max.y - b.min.y).toFixed(2), width: +(b.max.x - b.min.x).toFixed(2) };
  }

  /** Original useFrame body. speech = { active, weights, energy } from speechPlayer. */
  update(t, rawDelta, { activity = 'idle', expression = 'neutral', speech = null } = {}) {
    const dt = Math.min(rawDelta, 0.05);
    const rig = this.rig;
    const m = this.idle.update(t, dt, activity);
    const speaking = Boolean(speech?.active);
    const emotion = MORPH_MAP[expression] ?? MORPH_MAP.neutral;
    const p = EXPRESSION_POSE[expression] || [0, 0];
    const expressionPose = { pitch: p[0], roll: p[1] };
    if (activity === 'error') { expressionPose.pitch += ERROR_HEAD_POSE.pitch; expressionPose.roll += ERROR_HEAD_POSE.roll; }

    // ---- blendshape targets ----
    const w = rig.weights;
    const keys = rig.keys;
    const act = SMART_EYE_ACTIVITY_MORPHS[activity] || SMART_EYE_ACTIVITY_MORPHS.idle;
    const energy = speaking ? speech.energy || 0 : 0;
    for (const k of keys) {
      let v = Math.min(1, (emotion[k] ?? 0) + (act[k] ?? 0));
      const mouth = MOUTH_KEYS.has(k);
      if (speaking && mouth) v *= 0.35; // lip-sync owns the mouth while talking
      if (speaking && speech.weights && speech.weights[k] != null) v = Math.max(v, speech.weights[k]);
      if (speaking && k === 'browInnerUp') v = Math.min(1, v + energy * 0.15);
      const rate = mouth && speaking ? 26 : mouth ? 12 : k.startsWith('viseme_') ? 18 : 7;
      w.set(k, THREE.MathUtils.damp(w.get(k), v, rate, dt));
    }
    // Blink is fast — written directly, not smoothed.
    const lookDown = Math.max(0, -m.gaze.y);
    const blink = Math.min(1, m.blink + lookDown * 0.3);
    for (const k of ['eyeBlinkLeft', 'eyeBlinkRight', 'vrm:blink']) {
      if (keys.has(k)) w.set(k, Math.max(w.get(k), blink));
    }
    if (!rig.summary.hasEyeNodes) {
      const gx = m.gaze.x / 0.35;
      const gy = m.gaze.y / 0.3;
      const set = (k, v) => keys.has(k) && w.set(k, Math.max(w.get(k), Math.min(1, Math.max(0, v))));
      set('eyeLookOutLeft', gx); set('eyeLookInRight', gx); set('eyeLookInLeft', -gx); set('eyeLookOutRight', -gx);
      set('eyeLookUpLeft', gy); set('eyeLookUpRight', gy); set('eyeLookDownLeft', -gy); set('eyeLookDownRight', -gy);
    }
    for (const { mesh, slots } of rig.meshes) {
      const inf = mesh.morphTargetInfluences;
      for (const { key, idx } of slots) inf[idx] = w.get(key);
    }

    // ---- head, neck, eyes, breathing ----
    this.scene.getWorldQuaternion(this.rootQ);
    const rootQ = this.rootQ;
    this.headPose.pitch = THREE.MathUtils.damp(this.headPose.pitch, expressionPose.pitch, 3, dt);
    this.headPose.roll = THREE.MathUtils.damp(this.headPose.roll, expressionPose.roll, 3, dt);
    const { head, neck, spine, eyeL, eyeR } = rig.nodes;
    if (spine) applyDelta(spine, rig.rest.get(spine), rootQ, 0, m.breathe * 0.008, Math.sin(t * 0.23) * 0.008);
    for (const [side, s, ph] of [['L', 1, 0], ['R', -1, 1.7]]) {
      const a = rig.arms[side];
      if (!a.arm || !a.fore) continue;
      if (a.shoulder) applyDelta(a.shoulder, rig.rest.get(a.shoulder), rootQ, 0, 0, s * m.breathe * 0.012);
      applyDelta(a.arm, rig.rest.get(a.arm), rootQ, 0, 0.02 * Math.sin(t * 0.43 + ph), s * m.breathe * 0.006);
      applyDelta(a.fore, rig.rest.get(a.fore), rootQ, 0, -(0.02 * Math.sin(t * 0.37 + ph * 1.3) + energy * 0.09), 0);
      if (a.hand) applyDelta(a.hand, rig.rest.get(a.hand), rootQ, 0.03 * Math.sin(t * 0.29 + ph), 0, 0);
    }
    this.nod = THREE.MathUtils.damp(this.nod, energy * 0.035, 10, dt);
    const pitch = m.head.pitch + this.headPose.pitch + this.nod;
    const roll = m.head.roll + this.headPose.roll;
    if (neck && head) {
      applyDelta(neck, rig.rest.get(neck), rootQ, m.head.yaw * 0.4, pitch * 0.4, roll * 0.4);
      applyDelta(head, rig.rest.get(head), rootQ, m.head.yaw * 0.6, pitch * 0.6, roll * 0.6);
    } else if (head) {
      applyDelta(head, rig.rest.get(head), rootQ, m.head.yaw, pitch, roll);
    } else {
      this.group.rotation.set(pitch * 0.6, m.head.yaw * 0.6, roll * 0.6);
    }
    if (eyeL && eyeR) {
      applyDelta(eyeL, rig.rest.get(eyeL), rootQ, m.gaze.x, -m.gaze.y, 0);
      applyDelta(eyeR, rig.rest.get(eyeR), rootQ, m.gaze.x, -m.gaze.y, 0);
    }
    this.group.position.y = m.breathe * 0.006 * this.breatheScale;

    // inspection hook (tests / Studio diagnostics) — the original kept this DEV-only
    const d = this.debug;
    d.frames = (d.frames || 0) + 1;
    d.activity = activity;
    d.blink = m.blink;
    d.gaze = m.gaze;
    d.eyeBlinkLeft = w.get('eyeBlinkLeft');
    d.jawOpen = w.get('jawOpen');
    d.maxJaw = Math.max(d.maxJaw || 0, w.get('jawOpen') || 0);
    d.browInnerUp = w.get('browInnerUp');
    d.mouthFrownLeft = w.get('mouthFrownLeft');
    d.mouthPressLeft = w.get('mouthPressLeft');
    d.headYaw = m.head.yaw;
  }
}
