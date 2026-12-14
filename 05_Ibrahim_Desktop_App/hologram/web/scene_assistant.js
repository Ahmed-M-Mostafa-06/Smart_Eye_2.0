// ASSISTANT scene — the NLP project's avatar (avatar.glb, unchanged), full body, in the box.
// Port of AvatarModel.jsx: realistic GLB + hologram lighting + loading ring. No procedural
// fallback: if the model cannot load, the reason is shown/reported and nothing replaces it.
import * as THREE from "./three.module.js";
import { GlbAvatar } from "./avatar/glbAvatar.js";
import { STATE_TO_ACTIVITY, buildHologramLighting } from "./avatar/smartEyeAvatar.js";
import { COLORS, disposeTree, ring, textSprite } from "./scene_kit.js";

export const AVATAR_URL = "/models/avatar.glb";

// ---- one avatar per page, loaded once in the background, kept in memory -------------
export const avatarRuntime = {
  status: "idle",          // idle | loading | ready | error
  error: null,
  avatar: null,
  lighting: null,
  loadMs: null,
  promise: null,
  listeners: new Set(),
};

export function preloadAvatar(renderer, { texturePolicy = "balanced" } = {}) {
  const rt = avatarRuntime;
  if (rt.promise) return rt.promise;
  rt.status = "loading";
  const t0 = performance.now();
  rt.promise = (async () => {
    try {
      if (!renderer.capabilities.isWebGL2) throw new Error("WebGL2 is required for 51 facial blendshapes");
      const head = await fetch(AVATAR_URL, { method: "HEAD" });
      if (!head.ok) throw new Error(`avatar.glb not found on the laptop (HTTP ${head.status}) — see assets/avatar/README.md`);
      rt.avatar = await GlbAvatar.load(AVATAR_URL, { texturePolicy });
      rt.lighting = buildHologramLighting(renderer);
      // compile shaders + upload textures now, so switching to the scene is instant
      const warm = new THREE.Scene();
      warm.environment = rt.lighting.envMap;
      warm.add(rt.avatar.group, rt.lighting.lights);
      const cam = new THREE.PerspectiveCamera(13, 5 / 3, 10, 2000);
      cam.position.set(0, 0, 600);
      renderer.compile(warm, cam);
      warm.remove(rt.avatar.group, rt.lighting.lights);
      rt.loadMs = Math.round(performance.now() - t0);
      rt.status = "ready";
      console.info("[avatar] ready", rt.avatar.capabilities());
    } catch (e) {
      rt.status = "error";
      rt.error = String(e && e.message ? e.message : e);
      console.error("[avatar] failed to load:", rt.error);
    }
    rt.listeners.forEach((fn) => fn(rt));
    return rt;
  })();
  return rt.promise;
}

export function create(ctx = {}) {
  const { renderer, scene3, speechRef, showErrors = true } = ctx;
  const root = new THREE.Group();
  const rt = avatarRuntime;
  let state = "idle";
  let expression = "neutral";
  let attached = false;

  // loading ring (AvatarModel.jsx <Loader/>)
  const loader = ring(14, 1.6, COLORS.cyan, 1, Math.PI * 1.4);
  root.add(loader);
  let errorSprite = null;

  const prevTone = renderer ? renderer.toneMapping : null;
  const prevEnv = scene3 ? scene3.environment : null;

  function attach() {
    if (attached || rt.status !== "ready") return;
    attached = true;
    loader.visible = false;
    root.add(rt.avatar.group, rt.lighting.lights);
    if (scene3) scene3.environment = rt.lighting.envMap;
    if (renderer) { renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.0; }
  }
  function showError() {
    loader.visible = false;
    if (!showErrors || errorSprite) return;
    errorSprite = textSprite("AVATAR NOT LOADED", 9, "#f87171");
    root.add(errorSprite);
  }
  const onReady = () => (rt.status === "ready" ? attach() : rt.status === "error" ? showError() : null);
  rt.listeners.add(onReady);
  onReady();

  return {
    root,
    update(t, dt) {
      if (!attached) { loader.rotation.z -= dt * 3; return; }
      rt.avatar.update(t, dt, {
        activity: STATE_TO_ACTIVITY[state] || "idle",
        expression,
        speech: speechRef ? speechRef.current : null,
      });
    },
    setData() {},
    setAssistantState(s) { state = s || "idle"; },
    setExpression(e) { expression = e || "neutral"; },
    dispose() {
      rt.listeners.delete(onReady);
      if (attached) root.remove(rt.avatar.group, rt.lighting.lights);   // keep the avatar in memory
      if (scene3) scene3.environment = prevEnv;
      if (renderer) renderer.toneMapping = prevTone ?? THREE.NoToneMapping;
      root.remove(loader);
      disposeTree(loader);
      if (errorSprite) disposeTree(errorSprite);
    },
  };
}
