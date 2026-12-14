// SMART EYE 2.0 — hologram display page (runs on the Galaxy Tab A7 and in the desktop preview).
// Transport: WebSocket protocol v1 (see hologram/protocol.py). Rendering: Three.js on the tablet GPU.
import * as THREE from "./three.module.js";
import { drawPattern, W as DW, H as DH, PX_PER_MM } from "./calibration_pattern.js";
import { VIEW_H, VIEW_W } from "./scene_kit.js";
import * as retina from "./scene_retina.js";
import * as analysis from "./scene_analysis.js";
import * as results from "./scene_results.js";
import * as assistant from "./scene_assistant.js";
import { avatarRuntime, preloadAvatar } from "./scene_assistant.js";
import { createSpeechPlayer, unlockAudio, voiceSupport } from "./avatar/speechPlayer.js";

const SCENE_MODULES = { retina, analysis, results, assistant };   // H2 swaps modules here only
const PROTOCOL = 1;
const params = new URLSearchParams(location.search);
const PREVIEW = params.get("preview") === "1";
const VIEW = params.get("view") || "tablet";          // preview only: "tablet" | "viewer" | "avatar"
const AVATAR_VIEW = PREVIEW && VIEW === "avatar";     // PC AI Assistant page: the avatar only
const ROLE = PREVIEW ? (AVATAR_VIEW ? "assistant" : "preview") : "display";
const body = document.body;
const design = document.getElementById("design");
const glCanvas = document.getElementById("gl");
const patternCanvas = document.getElementById("pattern");
const startEl = document.getElementById("start");
const startStatus = document.getElementById("start-status");

// ------------------------------------------------------------------ state --
const S = {
  token: params.get("t") || (PREVIEW ? "" : localStorage.getItem("smarteye_token") || ""),
  ws: null, connected: false, retry: 0, lastMsg: 0,
  scene: "blackout", assistant: "idle", data: null,
  cal: { rotation: 0, flip_h: true, flip_v: false, scale: 1, offset_x_mm: 0, offset_y_mm: 0,
         brightness: 1, show_safe_area: true },
  fps: 0, webgl: false, started: PREVIEW,
};
if (params.get("t") && !PREVIEW) localStorage.setItem("smarteye_token", params.get("t"));
body.classList.add(PREVIEW ? "preview" : "display");
if (AVATAR_VIEW) body.classList.add("view-avatar");
window.__smarteye = S;   // inspection hook for tests and debugging

// ------------------------------------------------------------- layout ------
function layout() {
  const vw = window.innerWidth, vh = window.innerHeight;
  if (AVATAR_VIEW) {   // same vertical framing as the box (136.1 mm), any aspect ratio
    Object.assign(design.style, { width: `${vw}px`, height: `${vh}px`, marginLeft: `${-vw / 2}px`,
                                  marginTop: `${-vh / 2}px`, transform: "none", filter: "none" });
    if (renderer) { renderer.setSize(vw, vh, false); camera.aspect = vw / Math.max(vh, 1); camera.updateProjectionMatrix(); }
    return;
  }
  const useCal = !(PREVIEW && VIEW === "viewer");
  const rot = useCal ? S.cal.rotation : 0;
  const quarter = rot === 90 || rot === 270;
  const fitW = quarter ? vh : vw, fitH = quarter ? vw : vh;
  const k = Math.min(fitW / DW, fitH / DH);
  const w = DW * k, h = DH * k;
  design.style.width = `${w}px`;
  design.style.height = `${h}px`;
  design.style.marginLeft = `${-w / 2}px`;
  design.style.marginTop = `${-h / 2}px`;
  if (useCal) {
    const pxPerMm = (PX_PER_MM * w) / DW;
    const fh = S.cal.flip_h ? -1 : 1, fv = S.cal.flip_v ? -1 : 1;
    // same order as Calibration.map_point(): translate · rotate · scale(flip)
    design.style.transform =
      `translate(${S.cal.offset_x_mm * pxPerMm}px, ${S.cal.offset_y_mm * pxPerMm}px) ` +
      `rotate(${rot}deg) scale(${S.cal.scale * fh}, ${S.cal.scale * fv})`;
  } else {
    design.style.transform = "none";
  }
  design.style.filter = S.cal.brightness < 0.999 ? `brightness(${S.cal.brightness})` : "none";
  if (renderer) {
    renderer.setSize(Math.round(w), Math.round(h), false);
    if (camera.aspect !== VIEW_W / VIEW_H) { camera.aspect = VIEW_W / VIEW_H; camera.updateProjectionMatrix(); }
  }
  if (S.scene === "calibration") drawPattern(patternCanvas.getContext("2d"), S.cal);
  const v = document.getElementById("cal-values");
  v.textContent = `rotation ${S.cal.rotation}° · mirror ${S.cal.flip_h ? "H" : "-"}${S.cal.flip_v ? "V" : ""} · ` +
    `size ${Math.round(S.cal.scale * 100)}% · offset ${S.cal.offset_x_mm} / ${S.cal.offset_y_mm} mm · ` +
    `brightness ${Math.round(S.cal.brightness * 100)}%`;
}
window.addEventListener("resize", layout);

// ------------------------------------------------------- three.js scenes ---
let renderer = null, camera = null, scene3 = null, active = null, activeName = "";
try {
  renderer = new THREE.WebGLRenderer({ canvas: glCanvas, antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.setClearColor(0x000000, 1);
  const dist = 600;
  camera = new THREE.PerspectiveCamera((2 * Math.atan(VIEW_H / 2 / dist) * 180) / Math.PI, VIEW_W / VIEW_H, 10, 2000);
  camera.position.set(0, 0, dist);
  scene3 = new THREE.Scene();
  S.webgl = true;
} catch (e) {
  console.warn("WebGL unavailable:", e);
  S.webgl = false;
}

// ------------------------------------------------------------- speech ------
// Original speechPlayer.js from the NLP project; volume is applied by wrapping speak() so the
// copied file stays unchanged.
const speechRef = { current: null };
let voiceVolume = 0.9;
if (window.speechSynthesis) {
  const synth = window.speechSynthesis;
  const origSpeak = synth.speak.bind(synth);
  synth.speak = (u) => { if (u && u.volume > 0) u.volume = voiceVolume; return origSpeak(u); };
}
const EVENT_NAMES = { "speech-start": "start", "speech-end": "end", "speech-error": "error", "speech-warning": "warning" };
const player = createSpeechPlayer({
  speechRef,
  onEvent: (e) => {
    S.lastSpeechEvent = e;
    send("speech_event", { id: e.id, event: EVENT_NAMES[e.type] || e.type, detail: e.reason || e.voice || null });
  },
});
window.__smarteyePlayer = player;

function showScene(name) {
  if (AVATAR_VIEW) name = "assistant";
  body.classList.remove(`scene-${S.scene}`);
  S.scene = name;
  body.classList.add(`scene-${name}`);
  if (name === "calibration") drawPattern(patternCanvas.getContext("2d"), S.cal);
  if (!S.webgl || !SCENE_MODULES[name] || name === activeName) return;
  glCanvas.classList.add("fading");
  setTimeout(() => {
    if (active) { scene3.remove(active.root); active.dispose(); }
    const pxPerMm = renderer.getDrawingBufferSize(new THREE.Vector2()).y / VIEW_H;
    active = SCENE_MODULES[name].create({ pxPerMm, renderer, scene3, speechRef, showErrors: PREVIEW });
    activeName = name;
    active.setData(S.data);
    active.setAssistantState(S.assistant);
    scene3.add(active.root);
    glCanvas.classList.remove("fading");
  }, 180);
}

let last = performance.now(), frames = 0, fpsT = last, t0 = last;
function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min(0.1, (now - last) / 1000);
  last = now;
  frames++;
  if (now - fpsT > 1000) { S.fps = Math.round((frames * 1000) / (now - fpsT)); frames = 0; fpsT = now; }
  if (!S.webgl) return;
  if (S.scene === "blackout" || S.scene === "calibration" || !active || activeName !== S.scene) {
    renderer.clear();
    return;
  }
  active.update((now - t0) / 1000, dt);
  renderer.render(scene3, camera);
  S.lastRender = { triangles: renderer.info.render.triangles, calls: renderer.info.render.calls };
}

// Adaptive resolution: if the avatar scene stays below 28 fps, render at 1.0x instead of 1.5x.
let slowTicks = 0;
setInterval(() => {
  if (!S.webgl || S.scene !== "assistant") { slowTicks = 0; return; }
  slowTicks = S.fps > 0 && S.fps < 28 ? slowTicks + 1 : 0;
  if (slowTicks >= 3 && renderer.getPixelRatio() > 1) {
    renderer.setPixelRatio(1);
    layout();
    S.pixelRatioReduced = true;
    console.info("[avatar] fps < 28 — pixel ratio reduced to 1.0");
  }
}, 1500);
requestAnimationFrame(frame);

// ------------------------------------------------------------ connection ---
function setStatus(text, cls = "") {
  startStatus.textContent = text;
  startStatus.className = `status ${cls}`;
}

function send(type, payload = {}) {
  if (S.ws && S.ws.readyState === WebSocket.OPEN) S.ws.send(JSON.stringify({ v: PROTOCOL, type, ...payload }));
}

async function connect() {
  if (!S.token) {
    setStatus("Not paired — scan the QR code in SMART EYE › Hologram Studio.", "err");
    return;
  }
  let wsPort;
  try {
    const r = await fetch("/health", { cache: "no-store" });
    wsPort = (await r.json()).ws_port;
  } catch {
    return retry("Laptop not reachable — check the Wi-Fi hotspot.");
  }
  const ws = new WebSocket(`ws://${location.hostname}:${wsPort}/`);
  S.ws = ws;
  ws.onopen = () => {
    send("hello", { token: S.token, role: ROLE,
      screen: { w: window.innerWidth, h: window.innerHeight, dpr: window.devicePixelRatio || 1 },
      ua: navigator.userAgent });
  };
  ws.onmessage = (ev) => {
    S.lastMsg = performance.now();
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    if (m.v !== PROTOCOL) return;
    handle(m);
  };
  ws.onclose = (ev) => {
    S.connected = false;
    body.classList.add("disconnected");
    if (ev.code === 1008) { setStatus("Pairing rejected — scan the current QR code again.", "err"); S.token = ""; localStorage.removeItem("smarteye_token"); return; }
    retry("Connection lost — reconnecting…");
  };
  ws.onerror = () => {};
}

function retry(msg) {
  setStatus(msg, "err");
  S.retry = Math.min(S.retry + 1, 5);
  setTimeout(connect, 600 * S.retry);
}

function handle(m) {
  switch (m.type) {
    case "welcome":
      S.connected = true; S.retry = 0;
      body.classList.remove("disconnected");
      setStatus("Connected to SMART EYE 2.0", "ok");
      break;
    case "state":
      S.assistant = m.assistant_state;
      if (active) active.setAssistantState(S.assistant);
      if (!AVATAR_VIEW && m.scene !== S.scene) showScene(m.scene);
      break;
    case "data":
      S.data = m;
      if (active) active.setData(m);
      break;
    case "calibration": {
      const { v, type, ...cal } = m;
      S.cal = { ...S.cal, ...cal };
      layout();
      break;
    }
    case "identify": {
      const f = document.getElementById("flash");
      f.classList.add("on");
      setTimeout(() => f.classList.remove("on"), 1500);
      break;
    }
    case "ping":
      send("pong", { t: m.t });
      break;
    case "speak": {
      voiceVolume = typeof m.volume === "number" ? m.volume : voiceVolume;
      player.setMuted(voiceVolume <= 0);
      const audible = m.audible === ROLE;
      S.speaking = { id: m.id, audible };
      player.play({ id: m.id, text: m.text, lang: m.lang, mode: "browser", rate: m.rate || 1 }, { silent: !audible });
      break;
    }
    case "stop_speech":
      player.stop();
      break;
    case "voice":
      voiceVolume = m.volume;
      player.setMuted(voiceVolume <= 0);
      break;
  }
}

// silence watchdog: the server pings every 2 s
setInterval(() => {
  if (S.connected && performance.now() - S.lastMsg > 7000 && S.ws) S.ws.close();
}, 2000);
// status report
setInterval(() => {
  send("status", { fullscreen: !!document.fullscreenElement || isStandalone(), fps: S.fps, scene: S.scene,
                   visible: document.visibilityState === "visible", webgl: S.webgl });
}, 2000);

// ------------------------------------------------------ fullscreen start ---
function isStandalone() {
  return matchMedia("(display-mode: fullscreen)").matches || matchMedia("(display-mode: standalone)").matches;
}
let wakeLock = null;
async function startDisplay() {
  try { await unlockAudio(); } catch {}   // browsers allow sound only after a tap
  try { await document.documentElement.requestFullscreen({ navigationUI: "hide" }); } catch {}
  try { await screen.orientation.lock("landscape"); } catch {}
  try { if ("wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen"); } catch {}
  S.started = true;
  body.classList.add("started");
  layout();
}
document.getElementById("start-btn").addEventListener("click", startDisplay);
startEl.addEventListener("click", (e) => { if (e.target === startEl) startDisplay(); });
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement && !isStandalone() && !PREVIEW) { S.started = false; body.classList.remove("started"); }
  layout();
});
document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState === "visible" && S.started && "wakeLock" in navigator) {
    try { wakeLock = await navigator.wakeLock.request("screen"); } catch {}
  }
});
if (!PREVIEW && isStandalone()) startDisplay();   // installed as an app: no tap needed

// ---------------------------------------------- tablet calibration controls --
const ROT = [0, 90, 180, 270];
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
document.querySelectorAll("#calui button").forEach((b) => b.addEventListener("click", () => {
  const c = { ...S.cal };
  switch (b.dataset.act) {
    case "rotate": c.rotation = ROT[(ROT.indexOf(c.rotation) + 1) % 4]; break;
    case "flip_h": c.flip_h = !c.flip_h; break;
    case "flip_v": c.flip_v = !c.flip_v; break;
    case "scale-": c.scale = clamp(+(c.scale - 0.02).toFixed(3), 0.5, 1.5); break;
    case "scale+": c.scale = clamp(+(c.scale + 0.02).toFixed(3), 0.5, 1.5); break;
    case "left": c.offset_x_mm = clamp(c.offset_x_mm - 1, -40, 40); break;
    case "right": c.offset_x_mm = clamp(c.offset_x_mm + 1, -40, 40); break;
    case "up": c.offset_y_mm = clamp(c.offset_y_mm - 1, -40, 40); break;
    case "down": c.offset_y_mm = clamp(c.offset_y_mm + 1, -40, 40); break;
    case "bright-": c.brightness = clamp(+(c.brightness - 0.1).toFixed(2), 0.2, 1); break;
    case "bright+": c.brightness = clamp(+(c.brightness + 0.1).toFixed(2), 0.2, 1); break;
    case "safe": c.show_safe_area = !c.show_safe_area; break;
    case "preset_back": Object.assign(c, { rotation: 0, flip_h: true, flip_v: false }); break;
    case "preset_front": Object.assign(c, { rotation: 180, flip_h: true, flip_v: false }); break;
    case "reset": Object.assign(c, { rotation: 0, flip_h: true, flip_v: false, scale: 1, offset_x_mm: 0,
                                     offset_y_mm: 0, brightness: 1, show_safe_area: true }); break;
    case "done": send("exit_calibration"); return;
  }
  S.cal = c;
  layout();                                  // instant local feedback
  send("calibration_update", { calibration: c });   // server validates, saves and re-broadcasts
}));

// ----------------------------------------------------------- avatar status --
function avatarStatus() {
  const rt = avatarRuntime;
  const st = { status: rt.status, error: rt.error, load_ms: rt.loadMs, fps: S.fps,
               pixel_ratio: renderer ? renderer.getPixelRatio() : null, rendered: S.lastRender || null,
               voices: voiceSupport(), role: ROLE };
  if (rt.status === "ready") {
    st.capabilities = rt.avatar.capabilities();
    st.bbox_mm = rt.avatar.bboxMm();
  }
  return st;
}
window.__smarteyeAvatarStatus = avatarStatus;
avatarRuntime.listeners.add((rt) => {
  if (rt.status === "error") {
    body.classList.add("avatar-error");
    document.getElementById("avatar-error").textContent = `Avatar not loaded: ${rt.error}`;
  }
  send("avatar_status", avatarStatus());
});
setInterval(() => { if (S.connected) send("avatar_status", avatarStatus()); }, 5000);
window.__smarteyePreviewState = (s) => { S.assistant = s; if (active) active.setAssistantState(s); };
window.__smarteyeAvatar = () => avatarRuntime.avatar;

showScene(AVATAR_VIEW ? "assistant" : "blackout");
layout();
connect();
if (renderer) preloadAvatar(renderer, { texturePolicy: params.get("tex") === "full" ? "full" : "balanced" });
