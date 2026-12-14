/**
 * Pose rig — turns a T-pose / A-pose humanoid into a relaxed standing pose,
 * and gives the arms a subtle idle motion.
 *
 * Works on the SKELETON only (bone rotations), so the mesh, blendshapes, skin
 * weights and file are untouched. Every rotation is computed in world space from
 * where a bone actually points (bone → child joint), so it does not depend on
 * each bone's local axes and works for Mixamo / MetaPerson / Ready-Player-Me
 * style rigs ("LeftArm", "mixamorig:LeftArm", "upperarm_l", …).
 *
 * relaxPose(scene) is applied ONCE to the cloned scene, before the rest pose is
 * stored, so every other layer (head, eyes, breathing, lip sync) works on top of it.
 */
import * as THREE from 'three';

const DEG = Math.PI / 180;

const norm = (s) =>
  String(s || '')
    .toLowerCase()
    .replace(/^mixamorig\d*[:_]?/, '')
    .replace(/[^a-z0-9]/g, '');

const NAMES = {
  shoulder: { L: ['leftshoulder', 'lshoulder', 'shoulderl', 'claviclel', 'leftclavicle', 'lclavicle'], R: ['rightshoulder', 'rshoulder', 'shoulderr', 'clavicler', 'rightclavicle', 'rclavicle'] },
  arm: { L: ['leftarm', 'leftupperarm', 'upperarml', 'lupperarm', 'larm'], R: ['rightarm', 'rightupperarm', 'upperarmr', 'rupperarm', 'rarm'] },
  fore: { L: ['leftforearm', 'leftlowerarm', 'forearml', 'lowerarml', 'lforearm'], R: ['rightforearm', 'rightlowerarm', 'forearmr', 'lowerarmr', 'rforearm'] },
  hand: { L: ['lefthand', 'handl', 'lhand'], R: ['righthand', 'handr', 'rhand'] },
};
const FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky'];
// Relaxed hand: each finger a little more curled than the one before it (degrees per joint 1-2-3).
const CURL = { index: [10, 16, 10], middle: [13, 20, 12], ring: [16, 22, 13], pinky: [19, 24, 14], thumb: [6, 8, 4] };

const v2 = new THREE.Vector3();
const qa = new THREE.Quaternion();
const qb = new THREE.Quaternion();

function worldPos(obj, out) {
  return obj.getWorldPosition(out);
}

/** Direction bone → its first matching child joint, in world space. */
function boneDir(bone, child, out) {
  worldPos(child, v2);
  return worldPos(bone, out).negate().add(v2).normalize();
}

/** Rotate `bone` by a WORLD-space quaternion delta, keeping its parent unchanged. */
function rotateWorld(bone, delta) {
  bone.parent.getWorldQuaternion(qa);
  qb.copy(qa).invert(); // parent⁻¹
  bone.quaternion.copy(qb.multiply(delta).multiply(qa).multiply(bone.quaternion));
  bone.updateMatrixWorld(true);
}

/** Turn bone so (bone → child) points along `target` (world). */
function aim(bone, child, target) {
  const cur = boneDir(bone, child, new THREE.Vector3());
  rotateWorld(bone, new THREE.Quaternion().setFromUnitVectors(cur, target.clone().normalize()));
}

/** Tilt bone's direction toward `toward` (world) by `angle` radians. */
function tilt(bone, child, toward, angle) {
  const cur = boneDir(bone, child, new THREE.Vector3());
  const axis = new THREE.Vector3().crossVectors(cur, toward);
  if (axis.lengthSq() < 1e-8) return;
  rotateWorld(bone, new THREE.Quaternion().setFromAxisAngle(axis.normalize(), angle));
}

export function findArmBones(scene) {
  const byNorm = new Map();
  scene.traverse((o) => {
    if (o.isBone) byNorm.set(norm(o.name), o);
  });
  const pick = (list) => list.map((n) => byNorm.get(n)).find(Boolean) || null;
  const out = { L: {}, R: {} };
  for (const side of ['L', 'R']) {
    for (const part of Object.keys(NAMES)) out[side][part] = pick(NAMES[part][side]);
    const sideWord = side === 'L' ? 'left' : 'right';
    out[side].fingers = {};
    for (const f of FINGERS) {
      out[side].fingers[f] = [1, 2, 3, 4].map((k) => byNorm.get(`${sideWord}hand${f}${k}`) || null);
    }
  }
  return out;
}

/** Root-space axes of the model (it may be rotated, e.g. a Z-up export). */
function modelAxes(scene) {
  const q = scene.getWorldQuaternion(new THREE.Quaternion());
  return {
    up: new THREE.Vector3(0, 1, 0).applyQuaternion(q),
    forward: new THREE.Vector3(0, 0, 1).applyQuaternion(q),
  };
}

/**
 * Relax a T / A pose. Returns a report: { applied, reason, armDownDeg: {L, R} }.
 * Does nothing if the arms already hang down (model exported in a natural pose).
 */
export function relaxPose(scene, { armOut = 10, elbowBend = 14, shoulderDrop = 6, wristBend = 6, thumbIn = 22 } = {}) {
  scene.updateMatrixWorld(true);
  const bones = findArmBones(scene);
  const { up, forward } = modelAxes(scene);
  const down = up.clone().negate();
  const report = { applied: false, reason: '', armDownDeg: {} };

  for (const side of ['L', 'R']) {
    const b = bones[side];
    if (!b.arm || !b.fore || !b.hand) {
      report.reason = `missing ${side === 'L' ? 'left' : 'right'} arm bones`;
      return report;
    }
    const dir = boneDir(b.arm, b.fore, new THREE.Vector3());
    report.armDownDeg[side] = Math.round(Math.asin(THREE.MathUtils.clamp(dir.dot(down), -1, 1)) / DEG);
  }
  if (report.armDownDeg.L > 55 && report.armDownDeg.R > 55) {
    report.reason = 'arms already down';
    return report;
  }

  for (const side of ['L', 'R']) {
    const b = bones[side];
    const outward = boneDir(b.arm, b.fore, new THREE.Vector3()); // still horizontal-ish here
    outward.addScaledVector(up, -outward.dot(up)).normalize(); // side direction of this arm

    // 1. Relaxed fingers (computed while the hand is still in the export pose).
    const mid = b.fingers.middle[0];
    const thumb = b.fingers.thumb[0];
    if (mid && thumb) {
      const fingerDir = boneDir(b.hand, mid, new THREE.Vector3());
      const thumbDir = boneDir(b.hand, thumb, new THREE.Vector3());
      const palm = new THREE.Vector3().crossVectors(fingerDir, thumbDir).normalize();
      if (palm.dot(down) < 0) palm.negate(); // export pose: palm faces down
      // Thumb rests next to the index finger (T-pose exports spread it wide).
      if (b.fingers.thumb[1]) tilt(thumb, b.fingers.thumb[1], fingerDir, thumbIn * DEG);
      for (const f of FINGERS) {
        const chain = b.fingers[f];
        for (let k = 0; k < 3; k += 1) {
          if (chain[k] && chain[k + 1]) tilt(chain[k], chain[k + 1], palm, CURL[f][k] * DEG);
        }
      }
    }

    // 2. Shoulders drop a little (relaxed, not shrugged).
    if (b.shoulder) tilt(b.shoulder, b.arm, down, shoulderDrop * DEG);

    // 3. Upper arm hangs down, slightly away from the body and a bit forward.
    const target = down.clone().multiplyScalar(Math.cos(armOut * DEG)).addScaledVector(outward, Math.sin(armOut * DEG)).addScaledVector(forward, 0.06);
    aim(b.arm, b.fore, target);

    // 4. Elbow slightly bent forward.
    tilt(b.fore, b.hand, forward, elbowBend * DEG);

    // 5. Wrist relaxed toward the palm (which now faces the thigh).
    if (mid) {
      const toBody = outward.clone().negate();
      tilt(b.hand, mid, toBody, wristBend * DEG);
    }
  }
  scene.updateMatrixWorld(true);
  report.applied = true;
  report.reason = `T/A pose relaxed (arms were ${report.armDownDeg.L}°/${report.armDownDeg.R}° below horizontal)`;
  return report;
}
