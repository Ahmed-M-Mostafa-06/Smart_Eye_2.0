# Avatar model

`avatar.glb` is the original avatar of the NLP project (Age & Emotion Detector), exported from
MetaPerson Creator. It is **not committed to Git** (licence). To set it up on a new machine:

    copy "F:\nlp\age-emotion-detector-frontend\public\models\avatar.glb" assets\avatar\avatar.glb

Do not edit or re-export it: the app checks its SHA-256
`691a53025ec5b8cef3b0a30915e2ffc5002b23f2a958769ccbb0c4b9e69ab898` and Hologram Studio shows a
warning if the file differs. Texture sizes are reduced in memory only, at load time.
