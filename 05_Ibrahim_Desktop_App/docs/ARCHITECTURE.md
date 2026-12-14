# SMART EYE 2.0 — Architecture & Execution Plan (Ibrahim)

> الحالة: **PHASE 1 و 2 معتمدتان · H1 مكتمل · Avatar (Full Body) مدمج — بانتظار الاختبار على التابلت** — تاريخ: 2026-12-05
> SMART EYE 2.0 is an educational AI screening prototype, not a medical diagnostic tool. Results are experimental and must be reviewed by a qualified eye-care professional.

---

## 1. مسؤولياتي حسب خطة الفريق (Smart_Eye_2_Team_Plan_AR_v2.pdf)

| المسؤولية | المطلوب مني بالتحديد | ما ليس من مسؤوليتي |
|---|---|---|
| **AI Assistant** | Conversation Flow (ترحيب، شرح رفع الصورة، توضيح النتيجة، أسئلة عامة) · Speech-to-Text مع بديل كتابي · Dialogue Logic مربوط بالجلسة الحالية فقط · Text-to-Speech · حالات Listening/Thinking/Speaking | تدريب الموديل (Ahmed) |
| **PDF Reports** | تقرير يحتوي Session ID غير حساس، التاريخ، الجودة، النتائج، الدرجات، الـ Heatmap، Disclaimer | Image Quality و Grad-CAM (Rahma) |
| **Hologram Visuals** | Assets ومشاهد Retina / Analysis / Results / Assistant وحالات الحركة | Inference Pipeline و Backend APIs (Mariam) |
| **تنسيق** | مع Mariam: طريقة استدعاء المساعد والتقارير + **Session Result Schema** | Dataset و Preprocessing (Menna) |

**Handoffs** من الخطة:
- **Mariam → Ibrahim:** توثيق API / Session Result Schema للمساعد والتقرير.
- **Ibrahim → Mariam:** دوال المساعد والتقارير، وأحداث حالات الهولوجرام.
- **Ahmed** يراجع: Conversation Flow، تصميم PDF، نص Disclaimer، مشاهد الهولوجرام.

**Acceptance tests تخصني مباشرة:** الصوت غير متاح ← الإدخال النصي يظل يعمل · الـ PDF يتضمن المخرجات ورسالة الاستخدام التعليمي · الهولوجرام يعرض المشهد الصحيح عند تغير حالة التطبيق.

---

## 2. نتيجة فحص بيئة العمل

| البند | النتيجة |
|---|---|
| ملفات المشروع | **لا يوجد** كود سابق في بيئة العمل، ولا مجلد SMART EYE واضح على جهازك |
| ملف الموديل المدرب | **غير موجود** ← التطبيق يعمل بـ **Mock mode معلَن بوضوح** حتى يسلّم Ahmed الملف |
| Model Contract | غير مؤكد ← أنشأت `config/model_contract.json` بقيم `PENDING_CONFIRMATION` |
| موديولات Rahma / Mariam | غير موجودة ← Adapters بحالة `unavailable` (لا نتائج مختلقة) |
| Python / المكتبات | تم التحقق من توافر كل المكتبات المختارة وتشغيلها (PySide6 6.12، google-genai، reportlab + تشكيل عربي، faster-whisper) |
| Gemini API | الـ SDK الرسمي يعمل؛ الـ Key غير مضاف بعد |

**أداتان لتكملة الفحص على جهازك (Windows):**
- `python tools/inspect_project.py <مجلد الفريق> --deep` ← يحدد صيغة الموديل الفعلية من محتوى الملف (وليس الامتداد فقط)، الـ Input Shape، آخر Activation، اسم آخر Conv Layer، ملفات الـ Labels، وموديولات الفريق.
- `python tools/check_runtime.py --gemini` ← OpenGL للهولوجرام، أصوات TTS المثبتة (هل يوجد صوت عربي؟)، الميكروفونات، واختبار طلب Gemini حقيقي.

---

## 3. اختيار التقنيات ولماذا

| الجزء | الاختيار | السبب | البديل المرفوض |
|---|---|---|---|
| GUI | **PySide6 (Qt Widgets)** + QSS theme | الرسمي من Qt، رخصة LGPL، يحتوي 3D وPDF Viewer وTTS وMultimedia في حزمة واحدة | Qt Designer: نستخدمه اختياريًا فقط؛ الواجهة الديناميكية أسهل بالكود |
| Threads | **QThreadPool + QRunnable** مع Signals | يمنع تجميد الواجهة؛ النتائج ترجع للـ UI thread بأمان | `threading` مباشرة: غير آمن مع Qt widgets |
| Custom Model | **Strategy: `ModelBackend`** (Local / Backend / Mock) | نفس الواجهة مهما كان مصدر النتيجة؛ الصيغة تُحدد بعد فحص الملف | — |
| Gemini | **google-genai** (SDK الرسمي) | `HttpOptions(timeout)` و`HttpRetryOptions` مدمجين؛ Chat sessions | SDK القديم `google-generativeai` (متوقف) |
| Speech-to-Text | **faster-whisper** (محلي) + `sounddevice` | Offline، عربي + إنجليزي، سريع على CPU (int8)، لا يرسل صوت المستخدم للخارج | Gemini transcription: خيار ثانٍ قابل للتفعيل |
| Text-to-Speech | **QTextToSpeech** (أصوات Windows) | غير مُعطِّل للواجهة، يرسل إشارات state ← تربط مباشرة بحالة Speaking والهولوجرام، Offline | pyttsx3: يحجز الـ thread · Gemini TTS: خيار جودة أعلى لاحقًا |
| PDF | **ReportLab (Platypus)** + `arabic-reshaper` + `python-bidi` + خط عربي مضمّن | تحكم كامل في التصميم، صفحات متعددة، تشكيل عربي صحيح | HTML→PDF: يحتاج محرك متصفح ضخم |
| PDF Preview | **QtPdf (QPdfView)** | عرض التقرير داخل التطبيق قبل الحفظ | — |
| 3D Hologram | **Qt Quick 3D (QML) داخل QQuickWidget** | GPU، مواد PBR، Particles، Animations سلسة في QML، مدمج في PySide6 بلا تبعيات إضافية، وسهل ربطه بـ Python signals | PyVista/VTK: ثقيل ورسوم متحركة أبطأ من Python · PyOpenGL: كتابة Shaders يدويًا |
| Backend | **requests** + `ApiClient` interface | جاهز لـ Mariam، مع Mock حتى توثيق الـ Endpoints | — |
| Tests | **pytest** | — | — |

---

## 4. ربط الموديل المخصص مع Gemini (المبدأ الحاكم)

```
          ┌──────────────────────────┐        ┌───────────────────────────┐
 صورة ──► │ Custom MobileNetV2 Model │──────► │  AnalysisSession (ثابتة)  │
          │ (المصدر الوحيد للأرقام) │ scores │  labels + scores كما هي   │
          └──────────────────────────┘        └─────────────┬─────────────┘
                                                            │ to_assistant_context()
                                                            ▼ JSON مختصر بلا صور ولا مسارات
          ┌──────────────────────────────────────────────────────────────┐
 سؤال ──► │ Gemini: يشرح فقط — لا يحلل الصورة، لا يغير الدرجات، لا يشخّص │ ──► رد
          └──────────────────────────────────────────────────────────────┘
```

- **الموديل** هو المصدر الوحيد لأي رقم. **Gemini لا يستقبل الصورة إطلاقًا.**
- Gemini يستقبل: System Instruction (قواعد السلامة) + **Session Context JSON** للجلسة الحالية فقط + سجل المحادثة لنفس الجلسة.
- قواعد System Instruction: استخدم الأرقام من الـ Context حرفيًا · إذا لم توجد نتيجة قل ذلك · Score ليس احتمالًا طبيًا · Grad-CAM ليس إثباتًا لموضع المرض · لا تشخيص ولا علاج · إذا `results_are_mock_demo_data=true` نبّه أنها بيانات تجريبية.
- **حماية إضافية في الكود:** التقرير والواجهة يأخذان الأرقام من `AnalysisSession` مباشرة، وليس من نص Gemini. نص Gemini يظهر في التقرير فقط كـ "Educational Explanation" بعد Disclaimer.
- **Thresholds:** إذا لم يسلّم Ahmed Thresholds، لا يُعلن أي Label كـ "Predicted"؛ تُعرض الدرجات فقط (مُختبر في `test_no_threshold_means_no_positive_claim`).

---

## 5. Data Flow بين كل المكونات

```
 [Retina Viewer]──upload──►[SessionManager.new_session()]
                                   │
                   ┌───────────────┼────────────────────┐
                   ▼               ▼                    ▼
          QualityAdapter     ModelBackend          GradCamAdapter
           (Rahma)        Local│Backend│Mock          (Rahma)
                   └───────┬───────┴────────────────────┘
                           ▼  (Background Worker)
                    AnalysisSession  ──signal: session_updated──┐
                           │                                    │
     ┌─────────────────────┼──────────────────┬─────────────────┤
     ▼                     ▼                  ▼                 ▼
 [Results View]   [Assistant/Dialogue]  [ReportGenerator]  [HologramController]
                    │   ▲      │             │ PDF               ▲
                 STT│   │TTS   │Gemini       ▼                   │
                    ▼   │      ▼        reports_out/*.pdf        │
                 AppState (Idle/Listening/Processing/Speaking/Error) ──┘
```

**AppState (event bus):** كائن `QObject` واحد يبث:
- `phase_changed(AppPhase)` ← IDLE / IMAGE_LOADED / ANALYZING / RESULTS_READY / ERROR
- `assistant_state_changed(AssistantState)` ← IDLE / LISTENING / PROCESSING / SPEAKING / ERROR
- `session_changed(session_id)`

**Hologram scene mapping:**

| الحدث | المشهد |
|---|---|
| لا توجد صورة / صورة محمّلة | Retina |
| ANALYZING | Analysis |
| RESULTS_READY | Results (من بيانات الجلسة الحقيقية) |
| المساعد LISTENING / PROCESSING / SPEAKING | Assistant (حالة الحركة المطابقة) |

**عزل الجلسات:** كل صورة جديدة ← `AnalysisSession` جديدة بـ ID جديد، ومحادثة Gemini جديدة. لا مشاركة لأي كائن بين جلستين (مُختبر).

---

## 6. Session Result Schema (المطلوب من Mariam)

معرّف في `integration/schemas.py`، ويُقترح أن يرجعه الـ Backend بهذا الشكل:

```json
{
  "session_id": "SE-1A2B3C4D5E",
  "quality":    {"status": "accepted|warning|rejected", "reason": "string", "score": 0.0},
  "prediction": {"model_version": "string", "scores": [0.0, "... بنفس label_order"]},
  "gradcam":    {"target_label": "D", "overlay_png_base64": "...", "target_layer": "string"}
}
```

---

## 7. Project Structure النهائي

```
SMART_EYE_2/
├── main.py
├── requirements.txt · README.md · .env.example · .gitignore
├── config/
│   ├── settings.py            ✅ Phase 1
│   ├── model_contract.json    ✅ Phase 1 (PENDING من Ahmed)
│   └── theme.qss
├── core/
│   ├── app_state.py           # event bus + enums
│   └── workers.py             # QRunnable helpers
├── integration/
│   ├── schemas.py             ✅ Phase 1
│   ├── session_manager.py
│   ├── api_client.py          # Mariam backend + Mock
│   └── team_adapters.py       # Rahma quality / Grad-CAM wrappers
├── ai/
│   ├── model_loader.py · model_inference.py
│   └── gemini_client.py
├── assistant/
│   ├── assistant.py · dialogue_manager.py · prompts.py
│   ├── speech_to_text.py · text_to_speech.py
├── reports/
│   ├── report_generator.py · arabic_text.py
├── hologram/
│   ├── hologram_controller.py
│   ├── retina_scene.py · analysis_scene.py · results_scene.py · assistant_scene.py
│   └── qml/  (*.qml للمشاهد)
├── gui/
│   ├── main_window.py · sidebar.py · widgets/ (cards, status pills)
│   ├── dashboard.py · retina_viewer.py · results_view.py
│   ├── assistant_view.py · reports_view.py · hologram_view.py · settings_view.py
├── tools/
│   ├── inspect_project.py     ✅ Phase 1
│   └── check_runtime.py       ✅ Phase 1
├── assets/ (images, icons, fonts, models_3d, animations)
├── docs/ARCHITECTURE.md       ✅ Phase 1
└── tests/                     ✅ 17 tests passing
```

**تحسينات على الهيكل المقترح:** `core/` للـ event bus والـ workers (بدل تكرارها في كل صفحة) · `integration/schemas.py` كعقد موحد · `integration/team_adapters.py` لعزل كود Rahma · `assistant/prompts.py` لفصل نصوص السلامة · `hologram/qml/` · `tools/`.

---

## 8. خطة التنفيذ ومخرجات كل مرحلة

| Phase | المحتوى | المخرج القابل للاختبار | يعتمد على |
|---|---|---|---|
| **1 ✅** | Inspection & Architecture | هذا المستند + config + schemas + أداتا الفحص + 17 test | — |
| **2 ✅** | GUI Foundation | تطبيق يفتح: Sidebar + 7 صفحات بتصميم Dark Navy/Cyan، Retina Viewer يرفع صورة ويعمل Zoom، شارة "MOCK DATA" ظاهرة | — |
| **3** | AI Integration | `ModelBackend` (Local/Backend/Mock) + `GeminiClient` + `SessionManager`؛ تدفق كامل من رفع الصورة لعرض الدرجات دون تجمد | ملف الموديل (أو Mock) |
| **4** | Voice Assistant | ميكروفون → نص → Gemini → صوت، مع الحالات الخمس وزر Stop وClear | Gemini Key |
| **5** | PDF Reports | تقرير احترافي متعدد الصفحات عربي/إنجليزي + معاينة داخلية + حفظ وفتح | — |
| **6** | Hologram | 4 مشاهد QML + Controller + Fullscreen + Mirrored + Pepper's Ghost (4 views) | OpenGL على الجهاز |
| **7** | Full Integration | ربط Rahma/Mariam الحقيقي عند التسليم، Workflow كامل | Handoffs الفريق |
| **8** | Final Testing | Acceptance tests من الخطة + README + Demo script | — |

---

## 9. ما أحتاجه من الفريق (أسئلة مفتوحة)

**من Ahmed:**
1. ملف الموديل وصيغته، وإصدار TensorFlow/PyTorch المستخدم.
2. تأكيد `label_order` (القيمة الحالية `N, D, G, C, A, H, M, O` افتراض من ODIR-5K وليست مؤكدة).
3. Input size والـ Normalization الفعلية.
4. Thresholds لكل Label (من Validation).

**من Mariam:**
5. هل التطبيق يشغّل الموديل محليًا أم يستدعي Backend؟ وإذا Backend: الـ Endpoints والـ Schema.

**من Rahma:**
6. Signature دالة Quality Check ودالة Grad-CAM، واسم الـ Target Layer.

---

## 10. PHASE 2 — GUI Foundation (ما تم تنفيذه)

**الملفات الجديدة:** `main.py` · `config/theme.py` · `core/app_state.py` · `core/workers.py` · `integration/analysis_service.py` · `integration/mock_service.py` · `gui/` (main_window, sidebar, widgets, icons, base_page + 7 صفحات) · `hologram/hologram_controller.py` · `hologram/preview_renderer.py` · `tools/capture_screenshots.py` · `tests/test_gui.py` · `assets/fonts/Inter-*.otf` (OFL).
**ملفات PHASE 1:** لم يُحذف أي ملف أو اختبار. أُضيف إلى `config/settings.py` حقلان فقط: `gemini_thinking_level` و`reduce_motion`.

**نقاط الربط لاحقًا (لن يتغير تصميم الصفحات):**
- `AnalysisService` (واجهة واحدة) ← حاليًا `MockAnalysisService`، وفي PHASE 3 تُضاف `LocalModelService` و`BackendService` في `main.create_window()` فقط.
- `mock_assistant_reply` ← يُستبدل بـ `DialogueManager` + `GeminiClient` في PHASE 4.
- `HoloRenderer` (`set scene / mode / data`) ← يُستبدل بـ Qt Quick 3D في PHASE 6 بنفس الواجهة.

**قواعد الـ Mock المطبّقة:** شارة "MOCK DATA MODE" ثابتة في الهيدر والـ Sidebar · شريط تحذير أعلى صفحة النتائج · شارات MOCK على الجودة والدرجات والـ Grad-CAM · ألوان كهرمانية للبيانات التجريبية بدل الـ Cyan · علامة مائية MOCK في معاينة التقرير · ردود المساعد موسومة "DEMO REPLY" · صورة العرض مكتوب عليها "SYNTHETIC DEMO IMAGE – NOT A PATIENT" · ملفات Grad-CAM التجريبية اسمها يحتوي MOCK.

**Label Order / Thresholds:** تُقرأ من `model_contract.json` بحالة PENDING؛ لا يُعلن أي Label كإيجابي بدون Thresholds، وصفحات النتائج والإعدادات تعرض "PENDING (Ahmed)".

**Gemini (تم التحقق من التوثيق الرسمي 2026-12-05):** `gemini-3.8-flash` هو موديل Flash المستقر (GA). موديلات Gemini 3 لا تستخدم temperature/top_p/top_k، وتستخدم `thinking_level` (low/medium/high، والافتراضي medium). مكتبة google-genai 3.7.0.

**الاختبارات:** 82 اختبارًا ناجحًا (17 من PHASE 1 + 65 للواجهة)، وتغطي كل صفحة وكل زر وكل حالة بشكل مستقل. التقرير الكامل في `docs/PHASE2_TEST_REPORT.txt`.

**أخطاء حقيقية اكتشفتها الاختبارات وتم إصلاحها:** (1) نتائج الـ Background worker كانت تضيع قبل وصولها للواجهة ← توصيل Queued صريح مع الاحتفاظ بالـ worker حتى التسليم. (2) مؤقت إخفاء الـ Toast كان يعمل بعد إغلاق النافذة ← ربطه بعمر الـ Toast. (3) نصوص قديمة كانت تظهر فوق الجديدة عند تحديث الشبكات والمحادثة ← حذف فوري للعناصر القديمة.

---

## 11. H1 — نظام عرض الهولوجرام للصندوق الحقيقي

**المبدأ:** التطبيق يتحكم، والتابلت يعرض. التابلت يرسم المشاهد بنفسه (Three.js / WebGL)، والتطبيق يرسل أوامر JSON صغيرة عبر WebSocket.

```
hologram/
├── box_geometry.py        أبعاد الصندوق + معادلات الانعكاس (مختبرة: 45°، 40 مم، 141→5 مم)
├── calibration.py         Calibration (دوران/عكس/حجم/إزاحة/سطوع) + حفظ JSON + map_point (نفس رياضيات الـ JS)
├── protocol.py            Protocol v1: رسائل ومعالجة وتحقق
├── display_server.py      HTTP (ملفات الصفحة فقط) + WebSocket (Token، Ping، Status)
├── link.py                HologramLink: المشهد الفعلي، البيانات، المعايرة، الاقتران
├── network.py             عناوين الشبكة (Hotspot أولًا) + QR
├── usb_link.py            adb reverse (البديل عبر USB) مع التحقق
├── hologram_controller.py قواعد Auto (من PHASE 2)
├── preview_renderer.py    المعاينة الـ 2D القديمة (محفوظة، غير مستخدمة)
└── web/                   صفحة العرض: display.html/js/css · calibration_pattern.js · scene_kit.js
                           scene_retina / scene_analysis / scene_results / scene_assistant (وحدات منفصلة)
                           three.module.js + three.core.js (r187، محليًا بدون إنترنت) · manifest + icons
```

**الأولوية في اختيار المشهد:** Blackout ← Calibration ← (Auto أو اختيار يدوي).
**إضافة/تطوير مشهد في H2:** استبدال ملف `scene_*.js` فقط (الواجهة: `create(ctx) → {root, update, setData, setAssistantState, dispose}`)، بدون أي تغيير في الاتصال.
**الأمان:** السيرفر محلي فقط (127.0.0.1) حتى تضغط Enable tablet link · Token للاقتران · الصفحة لا تعرض إلا ملفات `web/` · كل رسالة يتم التحقق منها وقيم المعايرة تُقيَّد في حدود.

**الاختبارات:** 150 اختبارًا (منها 59 للهولوجرام) + اختبار End-to-End بمتصفح Chromium حقيقي يحاكي Tab A7 (1333×800 @1.5x، لمس، Android UA) عبر عنوان الشبكة: **29/29**.
**أخطاء حقيقية اكتشفتها الاختبارات:** (1) طبقة المعايرة كانت تظل ظاهرة بعد الخروج منها (CSS) ← أصلحت، و Blackout الآن أسود تام. (2) 359° كانت تُقرَّب إلى 270° ← أصلحت. (3) تحميل الخطوط أكثر من مرة + ترتيب إغلاق WebEngine كانا يسببان Crash ← أصلحا.
**ما لم يُختبر:** التابلت الحقيقي والصندوق وشبكة Hotspot على Windows و adb مع جهاز فعلي ← `docs/H1_TEST_GUIDE.md`.

---

## 12. شخصية الـ Avatar من مشروع NLP (Full Body)

- **الموديل:** `assets/avatar/avatar.glb` هو نفس الملف الأصلي (SHA-256 `691a5302…ab898`، 15.4 MB، 74,142 مثلث، 51 ARKit، **0 Visemes**، 73 عظمة، T-pose، بدون Animation clips). يُقدَّم على `/models/avatar.glb` مع ETag/Cache، وغير مرفوع على Git.
- **كود NLP المنسوخ كما هو** (`hologram/web/avatar/`): idleMotion · faceRig · morphMap · poseRig · lipsync · speechPlayer · emotionMapping. التعديل الوحيد سطر `import.meta.env?.DEV` في speechPlayer، واختبار يثبت ذلك عبر SHA-256 للأصول.
- **منقول بدون React:** `glbAvatar.js` ← GlbAvatar.jsx (نفس الطبقات والمعادلات) · `scene_assistant.js` ← AvatarModel.jsx + إضاءة HologramPlate · الإضافات في `smartEyeAvatar.js` (Framing كامل بالمللي، حالة Error، تصغير الـ Textures في الذاكرة).
- **الإطار:** Full Body بطول 118 مم (مقياس موحد)، القدمان على بعد 13 مم والرأس على 131 مم فوق أرضية الصندوق، وداخل المنطقة الآمنة (مُختبر).
- **الصوت:** يخرج من سماعة التابلت (speechPlayer، صوت المتصفح). الكمبيوتر يحرك الشفاه بدون صوت. حالة Speaking تنتهي بحدث `end` الحقيقي القادم من التابلت. الرسائل الجديدة: `speak` / `stop_speech` / `voice` / `speech_event` / `avatar_status`، والدور الجديد `assistant`.
- **الأداء:** Textures من 127.9 إلى 48.2 MB · خفض تلقائي للدقة (Pixel ratio) إذا كانت الـ FPS أقل من 28 · التحميل مرة واحدة + Cache.
- **الاختبارات:** 191 (منها 42 للشخصية) + E2E للشخصية 40/40 + E2E لـ H1 29/29.
