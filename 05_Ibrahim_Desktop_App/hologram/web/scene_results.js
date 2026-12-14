// RESULTS scene — H1 placeholder: 3D bars built ONLY from the session's real scores.
import * as THREE from "./three.module.js";
import { COLORS, FLOOR_Y, disposeTree, glow, textSprite } from "./scene_kit.js";

export function create() {
  const root = new THREE.Group();
  const bars = new THREE.Group();
  root.add(bars);
  const empty = textSprite("NO RESULTS YET", 10, "#22d3ee");
  empty.position.set(0, 0, 0);
  root.add(empty);
  const mockTag = textSprite("MOCK DATA", 8, "#f5b544");
  mockTag.position.set(70, 52, 0);
  root.add(mockTag);
  let grow = 0;
  const built = [];

  function clearBars() {
    disposeTree(bars);
    bars.clear();
    built.length = 0;
  }

  return {
    root,
    update(t, dt) {
      grow = Math.min(1, grow + dt * 1.4);
      bars.rotation.y = Math.sin(t * 0.5) * 0.12;
      for (const b of built) {
        const h = Math.max(0.6, b.h * grow);
        b.mesh.scale.y = h;
        b.mesh.position.y = FLOOR_Y + 12 + h / 2;
        b.value.position.y = FLOOR_Y + 12 + h + 7 + b.lift;
      }
    },
    setData(d) {
      clearBars();
      const scores = d && Array.isArray(d.scores) ? d.scores : null;
      empty.visible = !scores || !scores.length;
      mockTag.visible = !!(d && d.is_mock) && !empty.visible;
      if (empty.visible) return;
      const n = scores.length, w = 15, gap = Math.max(6, Math.min(12, (196 - n * 15) / Math.max(1, n - 1)));
      const total = n * w + (n - 1) * gap;
      const top = Math.max(...scores.map((s) => s.score));
      scores.forEach((s, i) => {
        const x = -total / 2 + w / 2 + i * (w + gap);
        const color = d.is_mock ? COLORS.amber : (s.score === top ? COLORS.teal : COLORS.cyan);
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, 1, 8), glow(color, s.score === top ? 0.95 : 0.7));
        mesh.position.x = x;
        const code = textSprite(s.code, 8, d.is_mock ? "#f5b544" : "#22d3ee");
        code.position.set(x, FLOOR_Y + 4, 0);
        const value = textSprite(s.score.toFixed(2), 8, "#e6fbff", 700);
        value.position.x = x;
        bars.add(mesh, code, value);
        built.push({ mesh, value, h: Math.max(0.6, s.score * 74), lift: 0 });
      });
      // labels of neighbouring bars with similar heights would collide: lift every other one
      for (let i = 1; i < built.length; i++) {
        if (Math.abs(built[i].h - built[i - 1].h) < 12 && built[i - 1].lift === 0) built[i].lift = 11;
      }
      grow = 0;
    },
    setAssistantState() {},
    dispose() { disposeTree(root); },
  };
}
