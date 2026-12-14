// ANALYSIS scene — H1 placeholder: eye + scanning ring + particles.
import * as THREE from "./three.module.js";
import { COLORS, FLOOR_Y, disposeTree, glow, ring, textSprite, wireSphere } from "./scene_kit.js";

export function create(ctx = {}) {
  const pxPerMm = ctx.pxPerMm || 8.8;
  const root = new THREE.Group();
  const R = 32, cy = FLOOR_Y + R + 22;
  const eye = wireSphere(R, 0.6, COLORS.cyan, { meridians: 6, latitudes: 4, opacity: 0.55 });
  eye.position.y = cy;
  const scan = ring(R + 10, 1.4, COLORS.teal, 1);
  scan.rotation.x = Math.PI / 2;
  const N = 260, pos = new Float32Array(N * 3), seeds = [];
  for (let i = 0; i < N; i++) seeds.push([Math.random() * Math.PI * 2, Math.random(), 0.4 + Math.random()]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  const pts = new THREE.Points(geo, new THREE.PointsMaterial({
    color: COLORS.teal, size: 2.2 * pxPerMm, sizeAttenuation: false, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  const label = textSprite("ANALYZING", 9, "#2dd4bf");
  label.position.set(0, FLOOR_Y + 2, 0);
  root.add(eye, scan, pts, label);
  let dataMock = false;
  const mockTag = textSprite("MOCK DATA", 8, "#f5b544");
  mockTag.position.set(70, 52, 0);
  mockTag.visible = false;
  root.add(mockTag);
  return {
    root,
    update(t) {
      eye.rotation.y = t * 0.9;
      scan.position.y = cy + Math.sin(t * 2.2) * (R + 4);
      for (let i = 0; i < N; i++) {
        const [a, ph, sp] = seeds[i];
        const p = (ph + t * 0.22 * sp) % 1;
        const rad = (R + 34) * (1 - p) + 4;
        pos[i * 3] = Math.cos(a + t * 0.3) * rad;
        pos[i * 3 + 1] = cy + Math.sin(a * 3 + t) * 8 * (1 - p);
        pos[i * 3 + 2] = Math.sin(a + t * 0.3) * rad * 0.5;
      }
      geo.attributes.position.needsUpdate = true;
    },
    setData(d) { dataMock = !!(d && d.is_mock); mockTag.visible = dataMock; },
    setAssistantState() {},
    dispose() { disposeTree(root); },
  };
}
