// RETINA scene — H1 placeholder: holographic eyeball. H2 replaces this module (same interface).
import * as THREE from "./three.module.js";
import { COLORS, FLOOR_Y, disposeTree, ring, textSprite, wireSphere } from "./scene_kit.js";

export function create() {
  const root = new THREE.Group();
  const R = 40;
  const eye = new THREE.Group();
  eye.position.y = FLOOR_Y + R + 14;
  eye.add(wireSphere(R, 0.7, COLORS.cyan, { meridians: 6, latitudes: 5, opacity: 0.75 }));
  const iris = ring(13, 1.8, COLORS.teal, 1);
  iris.position.z = R * 0.92;
  const pupil = ring(5, 1.4, COLORS.white, 0.9);
  pupil.position.z = R * 0.97;
  eye.add(iris, pupil);
  eye.rotation.x = -0.25;
  root.add(eye);
  const label = textSprite("RETINA", 9, "#22d3ee");
  label.position.set(0, FLOOR_Y + 2, 0);
  root.add(label);
  return {
    root,
    update(t) { eye.rotation.y = t * 0.45; },
    setData() {},
    setAssistantState() {},
    dispose() { disposeTree(root); },
  };
}
