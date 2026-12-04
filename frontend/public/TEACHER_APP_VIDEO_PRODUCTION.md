# 🎬 تطبيق المدرس — تبويب «الإنتاج المرئي» (عقدي · حجز الأستوديو · مسيرة التسجيل · مستحقاتي)

> نفس الـ API (`https://api.ahgaff.net/api`) وبترويسة `Authorization: Bearer <token>` لحساب المدرس.
> هذا التبويب **مستقل تماماً** عن المحاضرات والحضور والنصاب — لا تربطه بأي منها.
> **اعرض التبويب فقط إذا أعاد `GET /video-production/my/contracts` عنصراً واحداً على الأقل.**
> الإدارة تتحكم بإظهار التبويب لكل مدرس، فإذا أخفته يعود `items` فارغاً وتُرفض بقية الطلبات. لا تخزّن العقود محلياً.
> **لا تغيّر أي شيء آخر في التطبيق** (التحضير، الدوام، المحاضرات): هذا تبويب إضافي فقط.

## 1) عقودي
`GET /video-production/my/contracts` →
```json
{"items": [{
  "id": "...", "ref_no": "VC-2026-0001", "status": "issued", "status_ar": "معتمد / ساري",
  "course_name": "رياضيات 1", "department_name": "...", "start_date": "2026-11-28", "end_date": "2027-01-27", "duration_days": 60,
  "weekly_hours": 3, "semester_weeks": 16, "course_hours": 48, "required_hours": 32, "teacher_accepted_at": null, "total_amount": 450000,
  "items": [{"key": "spec", "name": "توصيف المادة العلمية", "amount": 50000, "kind": "fixed", "status": "accepted", "status_ar": "مقبول", "accrued": 50000},
            {"key": "recording", "name": "التسجيل المرئي للمحاضرات", "amount": 250000, "kind": "recording", "accrued": 0}],
  "payments": [{"id": "...", "amount": 50000, "date": "2026-12-10", "stage": "الدفعة 1", "status": "pending", "status_ar": "بانتظار تأكيد المدرس", "receipt_no": null}],
  "progress": {"required_hours": 32, "recorded_hours": 16, "percent": 50.0, "lectures_count": 15, "lectures_completed": 14, "lectures_published": 10,
               "production_percent": 42.5, "accrued": 50000, "paid": 0, "pending": 50000, "balance": 0, "days_left": 30, "stalled": 1,
               "lectures": [{"lecture_no": 1, "title": "مقدمة", "parts_count": 2, "completed": true, "published": false,
                             "pct": 50.0, "parts": [{"id": "...", "part_no": 1, "status": "editing", "status_ar": "قيد المونتاج", "pct": 50.0, "materials_delivered": true, "stalled": null}]}]}
}],
 "settings": {"min_notice_hours": 2, "max_part_minutes": 60, "currency": "ريال يمني", "studios": [{"id": "...", "name": "أستوديو 1", "location": ""}],
              "steps": [{"key": "filmed", "name": "تم التصوير", "is_filming": true}, {"key": "editing", "name": "قيد المونتاج"}, {"key": "cloud", "name": "مرفوع للسحابة"}, {"key": "published", "name": "منشور على المنصة"}]}}
```
**مراحل العقد** (`status`):
| الحالة | الاسم الظاهر | ماذا يفعل المدرس |
|---|---|---|
| `sent` | بانتظار موافقة المدرس | يقرأ العقد (PDF) ثم إما: **«أوافق وأوقّع»** (توقيع بالإصبع + بصمة — انظر «التوقيع الإلكتروني» أدناه) ← `POST /video-production/my/contracts/{id}/accept`، أو **«إعادة بملاحظة»** ← `POST /video-production/my/contracts/{id}/return` بجسم `{"note": "..."}` (الملاحظة إلزامية). |
| `teacher_accepted` | وافق المدرس — بانتظار التعميد | لا إجراء. يظهر «بانتظار تعميد الإدارة». |
| `issued` | معمّد / ساري وملزم | **الآن فقط** يُتاح حجز التسجيل. أي ملحق تعديل على البنود أو المبالغ أو المدة يعيد العقد إلى `sent` لموافقتك من جديد. |
| `completed` / `terminated` | منتهٍ / ملغى | عرض فقط. |

**الشاشة:**
- بطاقة لكل عقد، فيها:
  - المقرر والحالة والمهلة (`days_left`، أحمر إذا كانت سالبة).
  - **الساعات المطلوبة** = `required_hours`، وهي ثلثا ساعات المادة (`weekly_hours × semester_weeks = course_hours`).
  - **الساعات المسجلة** `progress.recorded_hours` مع شريط `progress.percent`.
  - **مؤشر الإنجاز في مراحل الإنتاج** `progress.production_percent`.
- **ما عليّ:** البنود `items` بحالتها (`status_ar`).
- **ما لي:** المبالغ مقطوعة حسب بنود العقد، وتُستحق عند قبول الإدارة للبند.
  - `accrued` المستحق · `paid` المستلم · `pending` بانتظار تأكيدي · `balance` المتبقي.
- **PDF العقد:** `GET /video-production/contracts/{id}/pdf`.
- **كشف الحساب PDF:** `GET /video-production/contracts/{id}/statement`. يصدر بكليشة التعليم عن بعد.

**الدفعات** (`payments[]`: `id, amount, date, stage, status, status_ar, receipt_no`):
- `pending` ← اعرض بطاقة «صُرف لك X — هل استلمت المبلغ؟» وفيها زران:
  - **«أؤكد الاستلام»** ← `POST /video-production/my/contracts/{id}/payments/{pid}` بجسم `{"action": "confirm"}`. يعود `receipt_no`، والتأكيد = **سند استلام** يدخل كشف الحساب.
  - **«لم أستلم / اعتراض»** ← نفس المسار بجسم `{"action": "dispute", "note": "السبب"}`.
- `received` ← «مستلم — سند VR-2026-00001».
- `disputed` ← «اعترضت — بانتظار الإدارة».

## 1-ب) تحميل العقد والسندات وكشف الحساب (مهم)
كل عقد في `my/contracts` يحمل روابط جاهزة:
- `pdf_url`: العقد.
- `statement_url`: كشف الحساب.
- `payments[].receipt_url`: **سند الاستلام**. يظهر بعد تأكيدك الاستلام، وقبل ذلك قيمته `null`.

**طريقة الفتح:**
- الطريقة المفضلة: نزّل الملف بـ `fetch`/`axios` مع ترويسة `Authorization: Bearer <token>`، ثم افتحه بعارض PDF أو بـ `expo-sharing`.
- أو افتحه مباشرة في المتصفح أو `Linking.openURL` بإضافة التوكن: `https://api.ahgaff.net{pdf_url}?token=<token>`.
  - **السبب الشائع لفشل التحميل:** فتح الرابط بدون ترويسة وبدون `?token=`، فيرجع الخادم 401.
- الرد `application/pdf` بخيار عرض مباشر (inline).

## 2) طلب حجز تسجيل (نموذج تسجيل محاضرة في الأستوديو)
1. قبل الإرسال، اعرض الأستوديوهات المتاحة: `GET /video-production/availability?date=2026-12-01&start=10:00&minutes=30` → `{"studios": [...المتاح فقط], "end": "10:30"}`.
2. `POST /video-production/my/sessions`
```json
{"contract_id": "...", "lecture_no": 3, "lecture_title": "عنوان المحاضرة", "topic": "الموضوع حسب التوصيف",
 "parts_count": 2, "part_no": 1, "est_minutes": 30, "summary": "ملخص ما سيتم شرحه", "attachment_note": "الشرائح/المصادر",
 "teacher_notes": "", "studio_id": "<اختياري>", "date": "2026-12-01", "start": "10:00"}
```
- `est_minutes` لا يتجاوز `settings.max_part_minutes` (افتراضياً 60 دقيقة، ويُعدَّل من البوابة).
- **يجوز الطلب قبل الموعد بوقت قصير**، بشرط ألا يقل عن `settings.min_notice_hours` ساعة.
- الأخطاء تعود HTTP 400 مع `detail` عربي (أستوديو محجوز، مهلة قصيرة، جزء مكرر...). اعرضه كما هو.
- الطلب يصل لموظف الأستوديو الذي يؤكده، أو ينقله لأستوديو/وقت آخر، أو يعتذر مع اقتراح بديل.

## 3) حجوزاتي ومسيرة التسجيل
`GET /video-production/my/sessions` → `items[]`: `id, ref_no, lecture_no, lecture_title, part_no, parts_count, date, start, end, studio_id, status, status_ar, pct, stalled{reason,at}, materials_delivered, materials_note, links{step_key: url}, photographer_notes, history[]`.
- **المراحل ديناميكية** وتُعرَّف من البوابة. لا تثبّتها في التطبيق، بل خذها بالترتيب من `settings.steps`.
  - الخط الزمني = `requested` طلب حجز ← `confirmed` حجز مؤكد ← ثم `settings.steps` بالترتيب. أضف `rejected` مرفوض و`cancelled` ملغى كحالتين جانبيتين.
  - `pct` = مؤشر إنجاز الجزء (0–100). اعرضه كشريط بجانب المرحلة.
  - `links` روابط بعض المراحل (السحابة/المنصة...) مفتاحها `key` المرحلة. اعرض اسم المرحلة من `settings.steps`.
- اعرضها كخط زمني (stepper). إذا كان `stalled` غير فارغ اعرض **«متوقف: السبب»** بالأحمر.
- `history[].note` تتضمن ملاحظة الأستوديو (سبب الاعتذار/الموعد البديل).
- تفاصيل جزء: `GET /video-production/sessions/{id}` · PDF النموذج: `GET /video-production/sessions/{id}/pdf`.

## 4) إجراءات المدرس
- **إلغاء** (فقط `requested` أو `confirmed`): `POST /video-production/my/sessions/{id}/cancel` بجسم `{"note": "السبب"}`.
- **الملحقات/الملاحظات:** `PUT /video-production/my/sessions/{id}` بجسم `{"materials_note": "رابط الشرائح والمصادر...", "teacher_notes": "..."}`.
  - تأكيد الاستلام (`materials_delivered`) يتم من الأستوديو فقط. اعرض «📎 مستلمة» أو «بانتظار تسليم الملحقات».

## 5) الإشعارات
- `data.type = "video_session"` (`id` = الجزء، و`status`) ← افتح تفاصيل الجزء. يصل عند: تأكيد، أو نقل موعد، أو اعتذار، أو إلغاء، أو تم التصوير، أو نُشر، أو توقف.
- `data.type = "video_contract"` (`id` = العقد) ← افتح العقد. يصل عند: إرسال العقد للموافقة، أو تعميده، أو إلغائه.
- `data.type = "video_payment"` (`id` = العقد، `payment_id`) ← افتح بطاقة تأكيد استلام الدفعة.

## 6) اختبار سريع
1. من البوابة: أنشئ عقداً ← «إرسال للمدرس للموافقة».
2. من التطبيق: يظهر التبويب ← «أوافق».
3. من البوابة: «تأكيد التعميد».
4. من التطبيق: اطلب حجزاً.
5. من البوابة: أكّد الحجز ← قدّم مراحل الإنتاج ← اقبل بنداً ← «صرف وإشعار المدرس».
6. من التطبيق: «أؤكد الاستلام» ← يظهر رقم السند في كشف الحساب.


---
## ✍️ التوقيع الإلكتروني على العقد (إلزامي — 2026-12-02)
الموافقة على العقد لم تعد ضغطة زر فقط: **توقيع بالإصبع إلزامي** + **تأكيد بالبصمة/الوجه إن دعمها الجوال**.

**الخطوات في التطبيق (حالة `sent`):**
1. زر «قراءة العقد» يفتح PDF (`pdf_url`). زر «أوافق وأوقّع» يبقى معطلاً حتى يفتح المدرس العقد مرة واحدة على الأقل.
2. شاشة التوقيع: مربع أبيض بعرض الشاشة (ارتفاع ~200) يرسم فيه بإصبعه + زر «مسح» + نص «بتوقيعي أقرّ بأني قرأت العقد ووافقت على بنوده». مكتبة مقترحة: `react-native-signature-canvas` (أو `@shopify/react-native-skia`). صدّر التوقيع **PNG بخلفية شفافة أو بيضاء** كـ data URL: `data:image/png;base64,...` (أقل من 300KB، لا يقل عن 100×40 بكسل). امنع الإرسال إن كان المربع فارغاً.
3. **البصمة** عبر `expo-local-authentication`:
   ```js
   const ok = (await LocalAuthentication.hasHardwareAsync()) && (await LocalAuthentication.isEnrolledAsync());
   let biometric = 'unavailable';
   if (ok) {
     const r = await LocalAuthentication.authenticateAsync({ promptMessage: 'أكّد هويتك لتوقيع العقد', cancelLabel: 'إلغاء', disableDeviceFallback: false });
     if (!r.success) return; // ألغى أو فشل ← لا يُرسل شيء
     biometric = 'verified';
   }
   ```
   - إن لم يدعم الجوال البصمة أو لم تُسجَّل: يُكتفى بالتوقيع و`biometric: "unavailable"`.
   - البصمة لا تُرسل للخادم إطلاقاً — يُرسل فقط أنها نجحت.
4. الإرسال:
   ```
   POST /api/video-production/my/contracts/{id}/accept
   {"signature": "data:image/png;base64,....", "biometric": "verified" | "unavailable", "device": "iPhone 14 · iOS 17"}
   ```
   - `200 {"ok": true, "code": "AB12CD34EF"}` ← اعرض: «تم التوقيع ✓ رمز التحقق AB12CD34EF — بانتظار تعميد الإدارة».
   - `400 "ارسم توقيعك أولاً"` / `"صورة التوقيع غير صالحة"` / `"التوقيع صغير جداً — ارسمه بوضوح"` / `"العقد ليس بانتظار موافقتك"` ← اعرض الرسالة كما هي.
   - الطلب بدون جسم يعيد 422 — **النسخ القديمة من التطبيق (زر موافقة فقط) لن تعمل** حتى تُحدَّث.
5. بعد التوقيع يظهر في عناصر `GET /my/contracts`: `teacher_signature: {at, biometric, code, device}` (بدون الصورة). صورة التوقيع: `GET /api/video-production/contracts/{id}/signature` (PNG).

**ماذا يحفظ الخادم:** صورة التوقيع، الوقت، نوع الجهاز، المتصفح/التطبيق، عنوان الشبكة، و**بصمة رقمية (SHA-256) لمضمون العقد** وقت التوقيع. يُطبع التوقيع في PDF العقد تحت «توقيع الطرف الثاني (إلكتروني)» مع سطر: «وُقّع إلكترونياً … · مع تأكيد البصمة · رمز التحقق …». إن عُدّل العقد بعد التوقيع يطبع PDF تنبيه «التوقيع لا يطابق هذه النسخة». استرجاع العقد للتعديل أو إعادة إرساله يُلغي التوقيع ويتطلب توقيعاً جديداً.

### تحديث 2026-12-02 (بحسب مواصفة مطوّر التطبيق)
- `biometric` يقبل أيضاً `"success"` (= تحقق) و`"none"` (= الجهاز لا يدعم) — لا يلزم تغيير في التطبيق.
- PDF العقد صار فيه جدول توقيعين: **الطرف الأول** (توقيع المسؤول + الاسم + الصفة + تاريخ الإرسال + ختم الكلية — لقطة تُحفظ في العقد لحظة الإرسال `first_party_signature`) و**الطرف الثاني** (توقيع المدرس + «وافق إلكترونياً في» + الجهاز + «تحقق بصمة: نعم/لا»)، أو «بانتظار موافقة المدرس» في `sent/returned`. سطر «عُمِّد بتاريخ» عند التعميد، و«بصمة الوثيقة: أول 16 حرفاً من SHA-256» أسفل الجدول.
- ملحق تعديل يعيد العقد إلى `sent`: يُمسح توقيع المدرس ويُعاد التقاط توقيع الطرف الأول بتاريخ جديد.
- كشف الحساب والسند: يُطبع في ذيلهما توقيع المسؤول والختم.

---
## 🧾 تحديث (2026-12-03): توقيع سند الاستلام تلقائياً + أسماء الملفات عند التحميل
### 1) تأكيد استلام دفعة — بلا توقيع جديد
- عند الضغط على «أؤكد الاستلام» اعرض قبل الإرسال تنبيهاً (مربع تأكيد) بهذا النص:
  > «بتأكيدك سيُضاف توقيعك المعتمد في العقد إلى سند الاستلام تلقائياً، ولا يُطلب منك التوقيع مرة أخرى.»
  زرّان: «تأكيد الاستلام» / «إلغاء». **لا تفتح لوحة التوقيع ولا تطلب البصمة هنا.**
- الطلب كما هو: `POST /api/video-production/my/contracts/{id}/payments/{pid}` بجسم `{"action": "confirm", "note": ""}`.
- الاستجابة: `{"ok": true, "receipt_no": "VR-2026-00007", "signed": true}` — `signed=false` فقط للعقود القديمة التي قُبلت قبل تفعيل التوقيع (يبقى خط «المستلم» منقطاً). اعرض: «تم تأكيد الاستلام — سند رقم …».
- PDF السند (`GET .../contracts/{id}/payments/{pid}/receipt`) يحمل الآن في خانة «المستلم» صورة توقيع المدرس + اسمه + «أكّد الاستلام إلكترونياً {التاريخ والوقت}»، وبجانبها توقيع المحاسب/المسؤول والختم.

### 2) اسم الملف عند التحميل
كل ملفات PDF تُرجع ترويسة `Content-Disposition: inline; filename*=UTF-8''...` باسم:
`{النوع} - {الرقم} - {اسم المدرس} - {تاريخ التصدير}.pdf`
أمثلة: `عقد إنتاج مرئي - VC-2026-0011 - أ د سعيد أحمد البطاطي - 2026-12-03.pdf` · `سند استلام - VR-2026-00007 - … .pdf` · `كشف حساب - VC-2026-0011 - … .pdf`.
- **المطلوب من التطبيق:** عند حفظ/مشاركة الملف استخدم الاسم من الترويسة (فك ترميز `filename*` بـ `decodeURIComponent`) بدل اسم ثابت. مثال (expo-file-system):
  ```js
  const res = await FileSystem.downloadAsync(url, FileSystem.cacheDirectory + 'tmp.pdf', { headers });
  const cd = res.headers['Content-Disposition'] || res.headers['content-disposition'] || '';
  const m = /filename\*=UTF-8''([^;]+)/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : 'document.pdf';
  const dest = FileSystem.documentDirectory + name;
  await FileSystem.moveAsync({ from: res.uri, to: dest });
  await Sharing.shareAsync(dest, { mimeType: 'application/pdf', dialogTitle: name });
  ```

---
## 🗓️ تحديث (2026-12-04): برنامج التصوير — في «الجدول اليومي» و«مواعيدي»
الإدارة (مسؤول الجدول/الإنتاج المرئي) تضع للمدرس — بعد موافقته على العقد — حصص تصوير أسبوعية أو مفردة ضمن فترات حرة؛ تُنشأ منها **مواعيد تصوير عادية** (`source: "plan"`, `status: "confirmed"`). كل شيء اختياري للمدرس ولا يعيقه.

### 1) الجدول اليومي (بطاقة إضافية — لا تغيّر محاضرات اليوم إطلاقاً)
- اجلب المحاضرات كما هي الآن (دون أي تعديل)، واجلب **بالتوازي**: `GET /api/video-production/my/agenda?date=YYYY-MM-DD` (بدون date = اليوم).
- الاستجابة: `{"date": "...", "items": [{"kind": "video_filming", "id", "ref_no", "date", "start", "end", "studio_name", "course_name", "lecture_no", "lecture_title", "status", "status_ar", "teacher_ready", "details_done", "from_plan"}]}`.
- ادمجها مع المحاضرات بالترتيب الزمني كبطاقة مميزة (لون بنفسجي #4f46e5 + أيقونة 🎬): «تصوير مرئي — {studio_name} — {start}–{end} — م{lecture_no} {lecture_title}». **بلا زر تحضير**، والضغط يفتح الموعد في «مواعيدي».
- إن فشل هذا الطلب (403/404/شبكة) تجاهله بصمت — المحاضرات تبقى كما هي.

### 2) «مواعيدي» (`GET /my/sessions` كما هو — الحقول الجديدة: `source`, `teacher_ready`, `details_done`, `title_auto`)
لكل موعد قادم (`status` في requested/confirmed):
- زر اختياري **«جاهز ✋»**: `POST /api/video-production/my/sessions/{id}/ready` ← `{"teacher_ready": true|false}` (يبدّل).
- زر اختياري **«اعتذار / إلغاء»**: `POST /api/video-production/my/sessions/{id}/cancel` بجسم `{"note": ""}` — يُلغى فوراً بلا مهلة ولا سبب إلزامي، ويُشعَر المسؤولون.
- **التفاصيل (اختيارية)** — قبل التصوير أو بعده ما دام `details_done == false`:
  `PUT /api/video-production/my/sessions/{id}/details` بجسم أي من: `{"lecture_no": 3, "lecture_title": "...", "teacher_notes": "..."}`.
  - `400 «المحاضرة N مسجلة في موعد آخر»` عند تكرار الرقم. `400 «أكمل الأستوديو بيانات هذا الموعد…»` بعد التأشير ← أخفِ أزرار التعديل واعرض «البيانات مكتملة ✓».
  - اعرض شارة صغيرة «بيانات ناقصة» إن كان `lecture_title` فارغاً و`details_done == false` — **بلا تنبيهات متكررة**.
- رقم المحاضرة يقترحه النظام تلقائياً (1، 2، 3…)؛ المدرس يعدّله فقط إن أراد.

### 3) قائمة العناوين مرة واحدة (اختيارية) — في شاشة العقد
- حقل نص متعدد الأسطر «عناوين محاضراتي (عنوان في كل سطر)»؛ القيمة الحالية: `lecture_titles` في `GET /my/contracts/{id}`.
- الحفظ: `PUT /api/video-production/my/contracts/{id}/lecture-titles` بجسم `{"titles": ["مقدمة", "الفصل الأول", ...]}` ← `{"count", "applied"}`.
- تُطبَّق تلقائياً على المواعيد التي لم يُكتب عنوانها يدوياً ولم تُؤشَّر مكتملة (العنوان N للمحاضرة N).

### 4) الإشعارات الجديدة (`category: video_production`)
- `type: "video_plan"` — «تم إعداد/تحديث برنامج تصوير لك…» ← افتح «مواعيدي».
- `type: "video_session"` — إشعار اختياري واحد بعد التصوير إن بقي العنوان فارغاً (تفعّله الإدارة) ← افتح الموعد.

---
## 🎬 تحديث (2026-12-04): المسيرة الجديدة + ملاحظات الأستوديو (اطلاع فقط)
### 1) المسيرة (تقدّم المحاضرات)
المراحل الافتراضية صارت: **تم التصوير ← تسليم الخام للمونتاج ← قيد المونتاج ← أُنجز المونتاج** (حُذفت «الرفع للسحابة» و«النشر»).
- لا تُثبّت أسماء المراحل في التطبيق — اعرض `status_ar` و`pct` كما ترجع من `GET /my/sessions` و`GET /my/contracts/{id}` (`steps`)؛ المواعيد القديمة التي كانت «مرفوعة/منشورة» تظهر الآن «أُنجز المونتاج» (100%).
- المدرس يرى **التقدّم فقط**؛ لا يرى سجل الانقطاعات ولا التقييم الداخلي ولا ملاحظات المونتاج (لا تُرسل له أصلاً).

### 2) ملاحظات الأستوديو للمدرس (للاطلاع — بلا رد)
- القائمة: `GET /api/video-production/my/studio-notes?contract_id={id}` (بدون contract_id = كل ملاحظاته)
  ← `{"items": [{"id", "contract_id", "session_id", "kind": "alert"|"tech"|"thanks", "kind_ar", "text", "at", "seen_at", "lecture", "course_name"}], "unseen": 2}`.
  - `session_id` فارغ = ملاحظة على العقد كله؛ غير فارغ = على موعد (`lecture` مثل «م3 · 2026-12-10»).
  - الألوان: تنبيه أحمر #b91c1c · فنية أزرق #0891b2 · شكر أخضر #16a34a.
- مكان العرض: قسم «ملاحظات الأستوديو» في شاشة العقد، وعلى بطاقة الموعد المعني؛ شارة بعدد `unseen`.
- عند عرضها للمدرس: `POST /api/video-production/my/studio-notes/{id}/seen` (مرة واحدة) — يظهر للأستوديو «اطّلع».
- **لا يوجد رد**. الأستوديو قد يحذف ملاحظة فتختفي من القائمة — أعد الجلب عند فتح الشاشة.
- إشعار جديد: `type: "video_studio_note"` (فيه `contract_id` و`session_id`) ← افتح العقد/الموعد.
