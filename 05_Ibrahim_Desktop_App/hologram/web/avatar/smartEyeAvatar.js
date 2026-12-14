// SMART EYE additions around the original NLP avatar logic (kept separate so the copied
// files stay identical to the NLP project).
import * as THREE from 'three';
import { ACTIVITY_MORPHS } from './morphMap.js';

// ---- full-body framing inside the Pepper's Ghost box ------------------------------
// Design space is millimetres of the virtual image: 226.8 x 136.1 mm, centred on 0.
// Full body (head to feet), original proportions (uniform scale only):
export const FULL_BODY = {
  heightMm: 118,     // head top to soles
  feetY: -60,        // soles 8.05 mm above the image bottom edge
};

// ---- SMART EYE assistant states -> NLP avatar activities ----------------------------
export const STATE_TO_ACTIVITY = {
  idle: 'idle', listening: 'listening', processing: 'thinking', speaking: 'speaking', error: 'error',
};

// 'error' is new: a calm concerned face. Everything else is the NLP project's ACTIVITY_MORPHS.
export const SMART_EYE_ACTIVITY_MORPHS = {
  ...ACTIVITY_MORPHS,
  error: {
    browInnerUp: 0.45, browDownLeft: 0.08, browDownRight: 0.08, eyeSquintLeft: 0.12, eyeSquintRight: 0.12,
    mouthFrownLeft: 0.28, mouthFrownRight: 0.28, mouthPressLeft: 0.2, mouthPressRight: 0.2,
  },
};
export const ERROR_HEAD_POSE = { pitch: 0.06, roll: 0.07 };

// ---- lighting: port of AvatarModel.jsx <RealisticLighting hologram /> ---------------
// drei <Environment><Lightformer/></Environment> = emissive panels rendered into a PMREM map.
export function buildHologramLighting(renderer, accentColor = '#22d3ee') {
  const env = new THREE.Scene();
  const panel = (form, intensity, pos, scale, color = '#ffffff') => {
    const geo = form === 'ring' ? new THREE.RingGeometry(0.5, 1, 48) : new THREE.PlaneGeometry(1, 1);
    const mat = new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(intensity), side: THREE.DoubleSide, toneMapped: false });
    const m = new THREE.Mesh(geo, mat);
    m.position.set(...pos);
    if (Array.isArray(scale)) m.scale.set(scale[0], scale[1], 1); else m.scale.setScalar(scale);
    m.lookAt(0, 0, 0);
    env.add(m);
  };
  // same panels and values as RealisticLighting with hologram = true
  panel('rect', 2.2, [2.5, 2, 4], [4, 3]);
  panel('rect', 0.8, [-4, 1, 3], [3, 3], '#dbeafe');
  panel('rect', 3.0, [0, 3, -4], [6, 2]);
  panel('ring', 0.6, [0, -2, 2], 2, '#fde68a');
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envMap = pmrem.fromScene(env, 0, 0.1, 100).texture;
  pmrem.dispose();
  env.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });

  const lights = new THREE.Group();
  const back = new THREE.DirectionalLight('#e0f2fe', 3.2);
  back.position.set(-2.5, 3, -3);
  const rim = new THREE.DirectionalLight(accentColor, 2.4);
  rim.position.set(2.5, 2.5, -3);
  lights.add(back, back.target, rim, rim.target);
  // HologramPlate.jsx stage lights (the NLP hologram page adds these on top of AvatarModel)
  lights.add(new THREE.AmbientLight('#ffffff', 0.55));
  lights.add(new THREE.HemisphereLight('#e0f7ff', '#0b1430', 1.2));
  return { envMap, lights };
}

// ---- texture memory (Tab A7): resize in GPU memory at load time; the file is untouched --
const TEXTURE_SLOTS = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap', 'alphaMap', 'specularMap'];
// Face and eyes keep full resolution; everything else (body skin, clothes, hair, glasses, teeth) max 512 px.
const KEEP_FULL = /AvatarHead|Eyeball/i;

export function textureBytes(w, h) {
  return Math.round(w * h * 4 * (4 / 3)); // RGBA8 + mip chain
}

export function optimizeTextures(scene, { policy = 'balanced', maxOther = 512 } = {}) {
  const seen = new Map();
  let before = 0, after = 0, resized = 0;
  scene.traverse((o) => {
    if (!o.isMesh) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    for (const m of mats) {
      for (const slot of TEXTURE_SLOTS) {
        const tex = m[slot];
        if (!tex || !tex.image || seen.has(tex)) continue;
        const img = tex.image;
        const w = img.width, h = img.height;
        seen.set(tex, true);
        before += textureBytes(w, h);
        const limit = policy === 'full' || KEEP_FULL.test(m.name) ? Infinity : maxOther;
        if (Math.max(w, h) <= limit) { after += textureBytes(w, h); continue; }
        const k = limit / Math.max(w, h);
        const nw = Math.max(1, Math.round(w * k)), nh = Math.max(1, Math.round(h * k));
        const c = document.createElement('canvas');
        c.width = nw; c.height = nh;
        const ctx = c.getContext('2d');
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(img, 0, 0, nw, nh);
        if (typeof img.close === 'function') img.close();   // free the decoded original
        tex.image = c;
        tex.needsUpdate = true;
        after += textureBytes(nw, nh);
        resized += 1;
      }
    }
  });
  return { textures: seen.size, resized, mbBefore: +(before / 1e6).toFixed(1), mbAfter: +(after / 1e6).toFixed(1), policy };
}

export function countTriangles(scene) {
  let tris = 0;
  scene.traverse((o) => {
    if (o.isMesh && o.geometry) {
      const g = o.geometry;
      tris += g.index ? g.index.count / 3 : g.attributes.position.count / 3;
    }
  });
  return Math.round(tris);
}
