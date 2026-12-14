// Shared helpers for hologram scenes. Units are millimetres of the virtual image:
// the view spans 226.8 x 136.1 mm, centred on (0, 0); the "floor" is at FLOOR_Y.
import * as THREE from "./three.module.js";

export const VIEW_W = 226.8, VIEW_H = 136.1;
export const FLOOR_Y = -VIEW_H / 2 + 10;          // objects stand ~10 mm above the image bottom
export const COLORS = {
  cyan: 0x22d3ee, teal: 0x2dd4bf, violet: 0xa78bfa, amber: 0xf5b544, white: 0xe6fbff, red: 0xf87171,
};

export function glow(color, opacity = 1) {
  return new THREE.MeshBasicMaterial({
    color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false,
  });
}

// Thick ring (WebGL lines are 1 px, too thin for the acrylic: use tubes >= ~0.6 mm)
export function ring(radius, tube, color, opacity = 1, arc = Math.PI * 2) {
  return new THREE.Mesh(new THREE.TorusGeometry(radius, tube, 8, 96, arc), glow(color, opacity));
}

export function wireSphere(radius, tube, color, { meridians = 6, latitudes = 5, opacity = 0.8 } = {}) {
  const g = new THREE.Group();
  for (let i = 0; i < meridians; i++) {
    const m = ring(radius, tube, color, opacity);
    m.rotation.y = (i / meridians) * Math.PI;
    g.add(m);
  }
  for (let j = 1; j <= latitudes; j++) {
    const lat = -Math.PI / 2 + (j / (latitudes + 1)) * Math.PI;
    const r = ring(radius * Math.cos(lat), tube, color, opacity * 0.85);
    r.rotation.x = Math.PI / 2;
    r.position.y = radius * Math.sin(lat);
    g.add(r);
  }
  return g;
}

// Text as a sprite; heightMm is the cap height in the virtual image (>= 8 mm for the box).
export function textSprite(str, heightMm, color = "#22d3ee", weight = 800) {
  const pad = 24, fontPx = 128;
  const c = document.createElement("canvas");
  const ctx = c.getContext("2d");
  ctx.font = `${weight} ${fontPx}px Inter, Roboto, system-ui, sans-serif`;
  const w = Math.ceil(ctx.measureText(str).width) + pad * 2;
  c.width = w; c.height = fontPx + pad * 2;
  ctx.font = `${weight} ${fontPx}px Inter, Roboto, system-ui, sans-serif`;
  ctx.fillStyle = color; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.shadowColor = color; ctx.shadowBlur = 18;
  ctx.fillText(str, w / 2, c.height / 2);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending });
  const s = new THREE.Sprite(mat);
  const scale = (heightMm * 1.35) / fontPx;
  s.scale.set(c.width * scale, c.height * scale, 1);
  s.userData.text = str;
  return s;
}

export function disposeTree(obj) {
  obj.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    if (o.material) {
      const mats = Array.isArray(o.material) ? o.material : [o.material];
      mats.forEach((m) => { if (m.map) m.map.dispose(); m.dispose(); });
    }
  });
}
