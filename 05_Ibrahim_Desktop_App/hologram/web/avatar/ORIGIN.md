# Origin of these files

Copied from the NLP project **Age & Emotion Detector**
(`F:\nlp\age-emotion-detector-frontend`) on 2026-12-05, **unchanged**, so SMART EYE
shows the same avatar with the same behaviour:

| File | Original path |
|---|---|
| idleMotion.js | src/components/avatar/idleMotion.js |
| faceRig.js | src/components/avatar/faceRig.js |
| morphMap.js | src/components/avatar/morphMap.js |
| poseRig.js | src/components/avatar/poseRig.js |
| lipsync.js | src/services/lipsync.js |
| speechPlayer.js | src/services/speechPlayer.js |
| emotionMapping.js | src/utils/emotionMapping.js |

**Single compatibility edit:** `speechPlayer.js` line 91
`import.meta.env.DEV` → `import.meta.env?.DEV`
(`import.meta.env` only exists under Vite; in a plain browser page the original line throws
on every animation frame). `tests/test_avatar.py` checks that this is the only difference.

Adapted (React → plain Three.js, same logic): `glbAvatar.js` ← GlbAvatar.jsx,
`../scene_assistant.js` ← AvatarModel.jsx. SMART EYE additions live in `smartEyeAvatar.js`.
The model `assets/avatar/avatar.glb` is the original file, byte for byte
(SHA-256 691a53025ec5b8cef3b0a30915e2ffc5002b23f2a958769ccbb0c4b9e69ab898). It is not committed to Git (licence).
