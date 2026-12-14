# H1 — دليل الاختبار على Samsung Galaxy Tab A7 والصندوق الحقيقي

> الهدف: التأكد من أن الاتصال والمعايرة والتحكم والـ Blackout تعمل على الجهاز الفعلي قبل اعتماد H1 والبدء في H2.
> الزمن المتوقع: ~30 دقيقة لأول مرة.

---

## الجزء A — تجهيز اللابتوب (مرة واحدة)

1. فك ضغط المشروع، ثم:
   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python main.py
   ```
2. شغّل **Mobile hotspot** في Windows:
   Settings ← Network & internet ← **Mobile hotspot** ← On. سجّل اسم الشبكة وكلمة المرور (Edit لتغييرهما).
   - إذا ظهر اختيار Band اختر **2.4 GHz** (أكثر توافقًا) أو 5 GHz إذا كان التابلت قريبًا.

## الجزء B — تجهيز التابلت (مرة واحدة)

1. اتصل بشبكة الـ Hotspot الخاصة باللابتوب.
2. فعّل Developer options: Settings ← About tablet ← Software information ← اضغط **Build number** 7 مرات.
3. Settings ← Developer options ← **Stay awake** = ON (الشاشة لا تنطفئ أثناء الشحن).
4. اسحب لوحة الإعدادات: **Auto rotate = OFF** · السطوع **أقصى حد** · Adaptive brightness = OFF · **Do not disturb = ON**.
5. تأكد أن Chrome محدّث من Play Store.

## الجزء C — الاقتران بـ QR

1. في التطبيق: **Hologram Studio** ← **Enable tablet link**.
2. إذا ظهرت رسالة **Windows Defender Firewall**: اختر **Private networks** ← Allow.
   - إذا لم تظهر وفشل الاتصال: Windows Security ← Firewall ← *Allow an app through firewall* ← فعّل `python.exe` على Private.
3. من القائمة اختر العنوان المكتوب بجانبه **Windows hotspot** (عادةً `192.168.137.1`).
4. امسح الـ **QR** بكاميرا التابلت ← افتح الرابط في **Chrome**.
5. يجب أن يظهر على التابلت: **Connected to SMART EYE 2.0** (أخضر).
6. اضغط **Tap to start fullscreen** ← تختفي كل عناصر الواجهة وتبقى شاشة سوداء.
7. في Studio يجب أن يظهر: **Tablet link on · 1 connected** وفي القائمة: `1333×800 @1.5x · XX ms · XX fps · fullscreen`.
8. اضغط **Identify** ← يظهر إطار Cyan على التابلت لمدة 1.5 ثانية.

**ملحوظة عن الـ Fullscreen التلقائي:** أي متصفح يشترط لمسة واحدة لفتح Fullscreen لأسباب أمنية. بعد أول اقتران يتذكر التابلت رمز الاقتران تلقائيًا. للحصول على Fullscreen **بدون أي لمسة**، ثبّت الصفحة كتطبيق:
- عبر USB (الجزء F): الرابط `localhost` آمن، فيظهر في قائمة Chrome ⋮ خيار **Install app** ← وبعدها أيقونة "SE Hologram" تفتح Fullscreen مباشرة.
- أو عبر Wi-Fi: افتح `chrome://flags` ← **Insecure origins treated as secure** ← أضف `http://192.168.137.1:8765` ← Enabled ← Relaunch ← ثم ⋮ ← **Install app**.

## الجزء D — المعايرة داخل الصندوق

1. Studio ← **Calibration screen**.
2. ضع التابلت **والشاشة لأسفل** في الإطار، ومنفذ الشحن ناحية فتحة السلك.
3. أطفئ إضاءة الغرفة جزئيًا، وانظر من **مكان المشاهد** (أمام الصندوق، العين في مستوى منتصفه تقريبًا، على بعد 40–60 سم).
4. راجع هذه النقاط بالترتيب، والتعديل يكون من Studio (أسهل والتابلت في الصندوق):

| # | ما يجب أن تراه | إذا لم يكن كذلك |
|---|---|---|
| 1 | كلمة **SMART EYE 2.0** مقروءة وليست معكوسة | فعّل/ألغِ **Mirror ↔** |
| 2 | السهم **TOP** لأعلى | اضغط **Top → box front** (التابلت مركب بالعكس) |
| 3 | **LEFT** على يسارك و**RIGHT** على يمينك | **Mirror ↔** |
| 4 | الزوايا البيضاء الأربعة ظاهرة | قلل **Size** أو عدّل **Offset X/Y** |
| 5 | المستطيل البرتقالي المتقطع (المنطقة الآمنة) ظاهر بالكامل | نفس البند 4 |
| 6 | المربعات الرمادية الخمسة مختلفة عن بعضها | زِد **Brightness** وقلل إضاءة الغرفة |
| 7 | المسطرة **100 mm** تبدو بطول ~10 سم تقريبًا | (معلومة فقط — إذا اختلف كثيرًا أبلغني) |

5. يمكن أيضًا التعديل **من التابلت نفسه** (قبل وضعه في الصندوق): أزرار المعايرة تظهر أسفل الشاشة، وكل تعديل يُحفظ ويظهر فورًا في Studio. زر **Done** يخرج من المعايرة.
6. القيم تُحفظ تلقائيًا في `config/hologram_calibration.json`.

## الجزء E — اختبار المشاهد والتحكم

| # | الخطوة | النتيجة المتوقعة على التابلت |
|---|---|---|
| 1 | Scene control = **Auto** · Dashboard ← Load demo image | مشهد **RETINA** (عين تدور) |
| 2 | Run analysis | **ANALYZING** ثم **RESULTS** (أعمدة كهرمانية + MOCK DATA) |
| 3 | AI Assistant ← أرسل سؤالًا | مشهد المساعد: Thinking (بنفسجي) ثم Speaking (الفم يتحرك) |
| 4 | المايك في صفحة المساعد | Listening (حلقات تتسع) |
| 5 | اختر Retina / Analysis / Results / Assistant يدويًا | يتغير المشهد فورًا |
| 6 | **Blackout** | أسود تام — لا يظهر أي شيء في الصندوق |
| 7 | Tablet screen / Viewer view في المعاينة | المعاينة = نفس ما على التابلت |
| 8 | أطفئ الـ Hotspot 10 ثوانٍ ثم شغّله | التابلت يعود متصلًا تلقائيًا خلال ~10 ثوانٍ (نقطة حمراء صغيرة أثناء الانقطاع) |
| 9 | **New code** | التابلت يُرفض ويطلب مسح QR جديد |

> المشاهد في H1 مؤقتة (Placeholders) لاختبار النظام. المشاهد النهائية وشخصية المساعد ثلاثية الأبعاد تأتي في H2.

## الجزء F — البديل عبر USB (يحتاج إعدادًا مسبقًا)

1. نزّل **Android SDK Platform-Tools** من https://developer.android.com/tools/releases/platform-tools وفك الضغط (مثلًا `C:\platform-tools`).
2. أضف المسار في `.env`: `ADB_PATH=C:\platform-tools\adb.exe` (أو أضفه إلى PATH).
3. التابلت: Developer options ← **USB debugging = ON**.
4. وصّل كابل **بيانات** (بعض الكابلات شحن فقط).
5. على التابلت ستظهر رسالة **Allow USB debugging?** ← فعّل *Always allow* ← Allow.
6. Studio ← **USB (adb)** ← **Run USB setup**. يجب أن ترى ✔ والخطوات:
   `adb devices -> [('XXXX','device')]` · `adb reverse tcp:8765 -> ok` · `adb reverse tcp:8766 -> ok`.
7. امسح الـ QR (رابط `http://localhost:8765/...`) ← نفس خطوات الجزء C.
- إذا ظهر **unauthorized**: افتح قفل التابلت واقبل الرسالة ثم أعد المحاولة.
- يجب إعادة **Run USB setup** بعد فصل الكابل أو إعادة تشغيل التابلت.

## الجزء G — ماذا ترسل لي للاعتماد

1. صورة بالموبايل **من مكان المشاهد** لشاشة المعايرة داخل الصندوق.
2. صورة لمشهد Results ومشهد المساعد داخل الصندوق.
3. لقطة من Studio تظهر قائمة Connected displays (الـ ms والـ fps).
4. قيم المعايرة النهائية (من Studio).
5. أي مشكلة: رقم الخطوة + ما ظهر.

## حل المشكلات

| المشكلة | الحل |
|---|---|
| التابلت: *Laptop not reachable* | تأكد أن التابلت على شبكة الـ Hotspot، وأن العنوان المختار هو `192.168.137.x`، وسماح Firewall |
| *Pairing rejected* | امسح الـ QR الحالي (تم إنشاء كود جديد) |
| الصورة معكوسة | Mirror ↔ |
| الصورة مقلوبة | Top → box front |
| صورة مزدوجة/ظل | طبيعي مع أكريليك 2 مم (~1.5 مم إزاحة)؛ Beam-splitter film يحسنها |
| الصورة باهتة | أقصى سطوع + غرفة أغمق + Brightness 100% |
| fps منخفض (< 25) | أغلق التطبيقات الأخرى على التابلت؛ أبلغني بالرقم |
