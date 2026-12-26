# PRD - نظام إدارة جامعي (React Native Web + FastAPI + MongoDB)

## نظرة عامة
تطبيق إدارة جامعي شامل بالعربية (RTL) يغطي: الحضور، الجداول، المعلمين، الطلاب، شؤون الموظفين، المراسلات، التقارير.

## إصلاح أمني واسع: عزل الصلاحيات في وحدات التقارير (16 نوفمبر 2026 - تحديث 6)
**البلاغ:** بعد إصلاح عزل الخطابات، طلب المستخدم فحص باقي وحدات لوحة المهام للتأكد من التزامها بالعزل حسب الكلية/القسم.

**الاكتشاف:** فحص شامل كشف أن ~9 نقاط API في `server.py` (مونوليث 20K+ سطر) كانت تتحقق فقط من **الصلاحية** (permission كـ boolean) دون التحقق من كون البيانات المطلوبة ضمن **نطاق المستخدم الفعلي** (عميد/رئيس قسم). تم تأكيد الثغرة عملياً: `Saeed` (رئيس قسم، كلية البنات فقط) كان يستطيع فعلاً جلب تقرير كامل لطالب من كلية الشريعة والقانون عبر `GET /reports/student/{id}` بمجرد تمرير الـ ID — بلا أي رفض.

**الإصلاح (`server.py` + `routes/teacher_overtime.py`):**
- دالة غلاف جديدة `_report_scope_guard()` تُعيد نطاق المستخدم عبر الآلية المركزية المُختبرة `get_user_scope_filter` (نفس الآلية المستخدمة في `fee_receipts.py`/`management_dashboard.py`)، وتتجاوز الفحص لمستخدمي "الإنفاذ الفعلي" (لهم فحصهم الخاص المنفصل أصلاً).
- طُبِّقت على: `reports/lesson-completion`, `reports/department/{id}`, `reports/attendance-overview`, `reports/absent-students`, `reports/student/{id}`, `reports/daily`, `reports/warnings`, `reports/course/{id}/detailed`, `reports/teacher-summary`, `reports/teacher-delays`, `reports/teacher-attendance` (+ تصديراتها PDF/Excel جميعاً ترث الإصلاح تلقائياً لأنها تستدعي نفس الدوال)، و`select_teachers()` في `teacher_overtime.py` (تُغذّي `reports/teacher-workload`).
- **لم يُغيَّر أي دور/مستخدم/صلاحية** — فقط فلترة البيانات المرتجعة، تماماً كما طلب المستخدم. تحقق بصمة DB (md5 لحقول role/permissions/scope) متطابقة قبل وبعد.
- **تحقق شامل عبر `testing_agent`**: 28/28 اختبار pytest ناجح (403 صحيح لكل وصول خارج النطاق، 200 طبيعي للأدمن وللنطاق الذاتي، لا كسر لأي من أدوار TEACHER الحالية). لا توجد مشاكل حرجة.
- ⚠️ **هذا الإصلاح حرج أمنياً مثل سابقه** — سيُطبَّق تلقائياً فور النشر القادم (لا يحتاج backfill بيانات، فقط كود).
- **ملاحظات اختيارية (غير حرجة، من الاختبار)**: (1) تناقض بسيط في منطق النطاق بين teacher-summary (نطاق قسم المعلم) وteacher-attendance/delays (نطاق قسم المقرر الذي يُدرّسه) — قد يظهر معلم في تقرير ولا يظهر بآخر؛ (2) عند تعديل مسودة خطاب ساعات إضافية أنشأها مستخدم أوسع نطاقاً، قد تتضيّق قائمة المعلمين المُعاد بناؤها لنطاق المُحرِّر الأضيق. كلاهما غير أمنيين (لا تسريب بيانات)، محفوظان في Backlog أدناه.

## تطبيق منطق "العبء الأكاديمي" على الملاحظتين السابقتين (16 نوفمبر 2026 - تحديث 7)
طلب المستخدم مراجعة طريقة احتساب العبء الأكاديمي (التي تعترف بعلاقتي "ينتمي للقسم" و"يُدرّس في القسم" معاً عبر `department_id`/`teach_department_id`) وتطبيق نفس المنطق على الملاحظتين السابقتين:
1. **توحيد نطاق «ملخص أداء المعلم»**: كان يعتمد فقط على القسم الرسمي للمعلم (علاقة الانتماء)، بينما تقارير التأخر/الحضور تعتمد على القسم الذي يُدرّس فيه فعلياً (علاقة التدريس) — بالضبط كما يفعل العبء الأكاديمي عبر `teach_department_id`. أُضيفت دالة `_teacher_identity_scope_guard()` تجمع العلاقتين بـ `$or` (انتماء رسمي + يُدرّس مقرراً ضمن النطاق)، وطُبِّقت على `reports/teacher-summary` وعلى النطاق الافتراضي لـ `select_teachers()` (تقرير نصاب المدرس نفسه) لتوحيد المنطق تماماً. تحقق فعلي: معلم "زائر" رسمياً من كلية أخرى لكنه يُدرّس مقرراً ضمن قسم رئيس القسم → أصبح يظهر الآن في ملخصه وفي قائمة نصاب المدرس الافتراضية لرئيس القسم، بينما معلم لا علاقة له إطلاقاً لا يزال 403/غير ظاهر (الحدود الأمنية سليمة).
2. **إصلاح تضييق مسودة خطاب الساعات عند التعديل**: أُضيف باراميتر `skip_scope=True` لدالة `select_teachers()`، ويُستخدم حصرياً في `rebuild_overtime_table()` (إعادة بناء جدول خطاب موجود بفلاتره الأصلية المخزّنة) — فلا يُعاد فحص نطاق من يُعدّل المسودة الآن، بل تُحترم نية مُصدرها الأصلي، تماماً مثل إصلاح `created_by_faculty_ids` في نظام الخطابات العامة سابقاً.
- **لم تُمَسّ الأدوار/المستخدمين/الصلاحيات** — توسيع منطقي للعلاقة المعترف بها فقط، بدون أي تغيير صلاحيات.



## إصلاح أمني/عزل: الخطابات العامة كانت تظهر لكل العمداء/رؤساء الأقسام بلا عزل (16 نوفمبر 2026 - تحديث 5)
**البلاغ:** "القوالب لا تحتفظ بالتنسيق المسبق" + "لا يوجد عزل حسب الكلية/القسم — الرسائل تظهر للجميع".

**التحقيق والسبب الجذري:**
1. **التنسيق:** نظام الخطابات الفعلي هو `routes/letters.py` + `services/letter_pdf.py` (ReportLab + `services/rich_text_pdf.py`) — تم التحقق عملياً (PNG فعلي) أن الخط/اللون/العريض تُحفظ وتُعرض بشكل صحيح في PDF الفعلي. السبب الحقيقي للشكوى: عند فشل توليد صورة المعاينة الحيّة (`previewImg`) لأي سبب عابر، كانت الواجهة تتراجع صامتة لعرض نصي بلا أي HTML (`preview.replace(/<[^>]+>/g,' ')`) بخط أميري ثابت — فتبدو وكأن التنسيق "ضاع". **الإصلاح**: الآن يُعرض fallback بالـ HTML الفعلي (`dangerouslySetInnerHTML`) محافظاً على التنسيق الحقيقي، + تسجيل خطأ preview-pdf في console بدل الكتم الصامت الكامل، لتشخيص أي تكرار مستقبلاً. (ملاحظة: كان هناك أيضاً ثغرة @font-face ناقصة لخطوط كوفي/تجوّل/المرعي في نظام `correspondence_pdf.py` المنفصل — أُصلحت أيضاً احتياطاً رغم أنه غير مستخدم حالياً في واجهة "الخطابات الرسمية".)
2. **🔴 عزل الكليات/الأقسام (الأهم):** `hr_scope_isolation_faculty_ids()` تُعيد عمداً `None` (= "غير مقيَّد") لأدوار dean/department_head/admin/university_president بافتراض أن لديهم نطاقاً أكاديمياً خاصاً بهم يُطبَّق في مكان آخر. لكن فلتر رؤية الخطابات **«العامة» (بلا أشخاص مرفقين)** في `_visible_filter()` كان يعتمد **فقط** على هذه الدالة، فيُعامل أي عميد/رئيس قسم كأنه **غير مقيَّد إطلاقاً** لرؤية/وسم الخطابات العامة — فتظهر خطاباته العامة لكل عمداء الجامعة بلا استثناء، والعكس. تم التحقق عملياً (قبل الإصلاح) ثم إصلاحه وإعادة التحقق.
   - **الإصلاح (`routes/letters.py`)**: دالة جديدة `_isolation_scope()` تجمع بين عزل hr_scope ونطاق المستخدم الأكاديمي الخاص (`faculty_id`/`department_id` مع حلّ القسم إلى كليته الأم عبر `db.departments`) — تُستخدم في `_visible_filter` وفي الدوال الثلاث التي تسم الخطاب عند الإصدار/الحفظ كمسودة/النسخ (`_finalize_fields`, إنشاء مسودة, `/duplicate`).
   - **إصلاح تراجعي للبيانات القديمة**: `backfill_letters_isolation_scope()` في `server.py` (خطوة إقلاع تلقائية idempotent) تُعيد وسم الخطابات القديمة المُصدرة من عميد/رئيس قسم بنطاقه الصحيح.
   - **تحقق فعلي (عبر API حقيقي حسابي Saeed=رئيس قسم بكلية البنات، Salim=عميد كلية الشريعة)**: بعد الإصلاح، خطاب عام صادر من Saeed يظهر له ولـ admin فقط، ولا يظهر لـ Salim (كلية مختلفة) — ✅ العزل يعمل الآن بشكل صحيح.
- **تحديث بعد الاختبار (`testing_agent`)**: اكتشف السبب الجذري الحقيقي والأدق لمشكلة التنسيق — قاعدة CSS عامة في `app/_layout.tsx` تفرض `* { font-family: Cairo !important }` على كامل التطبيق (لأسباب تصميم متعمدة)، وهذا كان يُبطل أي خط يختاره المستخدم داخل محرر الخطابات (Tiptap inline style) ويُظهره دائماً كـ Cairo — هذا تحديداً سبب شعور المستخدم بأن "التنسيق يعود للوضع العادي". **الإصلاح**: أُضيفت قواعد CSS أكثر تحديداً (selector بالخاصية `[style*="font-family: X"]`) لكل من الخطوط الخمسة (Amiri/Noto Kufi Arabic/Cairo/Tajawal/Almarai)، فتفوز على القاعدة العامة بفضل التحديد الأعلى دون إلغاء فرض Cairo في باقي التطبيق. تم التحقق عبر `getComputedStyle` فعلياً: الخط المختار (تجوّل) أصبح يُطبَّق بشكل صحيح.
- **إصلاح حافة إضافية اكتشفها الاختبار**: عند اعتماد (`finalize`) مسودة أنشأها عميد/رئيس قسم من قِبل مستخدم آخر (مثل admin)، كان نطاق العزل `created_by_faculty_ids` يُعاد حسابه بنطاق **اعتماد المسودة** (admin = غير مقيَّد) فيُمحى العزل الأصلي. تم الإصلاح بالحفاظ على نطاق مؤلف المسودة الأصلي عند الاعتماد. تحقق فعلي: مسودة من Saeed يعتمدها admin → يبقى نطاق Saeed محفوظاً.
- إصلاح إضافي بسيط: تضييق نطاق فحص `_isolation_scope` ليقتصر فقط على أدوار dean/department_head (بدل أي مستخدم لديه faculty_id/department_id بالصدفة) لمنع عزل أوسع من المقصود.
- ⚠️ **هذا الإصلاح حرج أمنياً**: سيُطبَّق تلقائياً على بيانات الإنتاج (app.ahgaff.net) فور أول نشر قادم (الإصلاح التراجعي يعمل تلقائياً عند إقلاع الباكند).

**الطلب:** في تقرير نصاب المدرسين، عند تنفيذ التقرير بحسب القسم (يدرّس فيه أو ينتمي إليه)، يجب السماح للمستخدم باختيار من يريد ظهوره فعلياً في "خطاب الساعات" المرفوع رسمياً، بدلاً من رفع كل من يظهر في نتيجة التقرير تلقائياً.

**التنفيذ (`src/components/reports/RaiseLetterBar.tsx`, `app/report-teacher-workload.tsx`):**
- أُضيف للمودال "رفع كخطاب رسمي" قسم جديد "👥 من يشمله هذا الخطاب؟" يعرض قائمة بكل الأساتذة الظاهرين حالياً في التقرير (نفس قائمة `rows` المعروضة على الشاشة، تُمرَّر كـ prop جديد `reportTeachers`)، مع checkbox لكل أستاذ.
- **الافتراضي: الجميع محدَّدون (مشمولون)**. يمكن للمستخدم إلغاء تحديد من لا يريد ظهوره في هذا الخطاب تحديداً، مع زر "تحديد الكل / إلغاء تحديد الكل".
- عند الرفع، تُدمج قائمة الاستبعاد اليدوي الجديدة مع آلية الاستبعاد القديمة الخاصة بـ"الأساتذة المكررين سابقاً" (`dupMode`) — **لم يتم تغيير تلك الآلية القديمة إطلاقاً**، فقط أُضيف استبعاد إضافي اختياري بجانبها، ويُرسلان معاً إلى الباكند عبر نفس حقل `exclude_teacher_ids` الموجود مسبقاً في `/reports/teacher-workload/raise-letter` (لم يتطلب أي تعديل بالباكند).
- تم التحقق بصرياً عبر السكرينشوت: المودال يعرض القائمة، إلغاء تحديد أستاذ يُحدّث العداد (1/1 → 0/1) بشكل صحيح، وبقية خيارات المودال (نوع الخطاب، الجهة، الملاحظة) تعمل كما كانت دون أي كسر.

**المشكلة المُبلّغ عنها:** معلم لديه 6 مقررات و94 محاضرة لكن معاينة "الجدول الأسبوعي" في صفحة تفاصيله تُظهر "لا يوجد جدول أسبوعي مُسجَّل لهذا المعلم".

**السبب الجذري:** عند إسناد مقرر لمعلم عبر "العبء التدريسي" (`teaching-load` / زر "إسناد مقرر")، كان الكود يُحدّث `courses.teacher_id` فقط، لكنه **لا يُزامن** حقل `teacher_id` في خلايا `weekly_schedule` (الجدول الأسبوعي الفعلي). فيبقى الجدول الأسبوعي يشير للمعلم **القديم**، بينما تقرير "الجدول الأسبوعي" يفلتر حسب معلم المقرر **الحالي** → نتيجة فارغة رغم وجود مقررات ومحاضرات فعلية. (مسار "تعديل المقرر" المباشر كان يُزامن هذا بالفعل، لكن مسار العبء التدريسي لم يكن يفعل ذلك.)

**الإصلاح (`/app/backend/backend/routes/teaching_load.py`):**
- أُضيفت دالة مشتركة `_sync_weekly_schedule_teacher()` تُزامن `weekly_schedule.teacher_id` مع المعلم الجديد (أو تُلغيه) عند كل عملية إسناد/إلغاء إسناد — في `create_teaching_load` (مسارين) و`bulk_save_teaching_load` و`delete_teaching_load`. تحترم المجموعات ذات القائد الخاص (`group.teacher_id`) ولا تغيّرها.
- **إصلاح تراجعي للبيانات القديمة**: أُضيفت `backfill_weekly_schedule_teacher_sync()` في `server.py` كخطوة إقلاع تلقائية (idempotent)، تُزامن كل خلايا الجدول الأسبوعي القديمة مع المعلم الحالي الصحيح للمقرر عند كل تشغيل للباكند. تم التحقق أنها أصلحت 3 سجلات قديمة في بيئة المعاينة فوراً بعد إعادة التشغيل.
- تم التحقق من الإصلاح عملياً عبر API حقيقي (إعادة إسناد مقرر لمعلم آخر ثم التأكد من تزامن الجدول الأسبوعي تلقائياً، ثم إعادة الوضع لحالته الأصلية).
- ⚠️ **مهم**: هذا الإصلاح سيُطبَّق تلقائياً على بيانات الإنتاج (app.ahgaff.net) عند أول عملية **نشر/إعادة نشر (Deploy)** قادمة، لأن خطوة الإصلاح التراجعي تعمل تلقائياً عند إقلاع الباكند في أي بيئة.

- أُضيف تبديل عرض شبكي/قائمة للمقررات في صفحة "تفاصيل الطالب" (`student-details.tsx`) بنفس نمط صفحة الأستاذ.
- العرض الافتراضي لمقررات كل من صفحة الأستاذ وصفحة الطالب أصبح **شبكي** مع إمكانية التبديل لقائمة (الحالة محلية في الصفحة، لا تُحفظ بعد التنقل).
- جرى التحقق يدوياً بالسكرينشوت أن كل الروابط والإجراءات الحالية (الإجراءات السريعة، تعديل، تصدير PDF/Excel، إلغاء تفعيل...) ما زالت تعمل بدون أي كسر.

## آخر الإنجازات (16 نوفمبر 2026)
- إضافة إجراءات إدارية كاملة لصفحة "تفاصيل الأستاذ" (`teacher-courses.tsx`):
  - قائمة "إجراءات الأستاذ": تعديل البيانات، تفعيل/إلغاء تفعيل الحساب، إعادة تعيين كلمة المرور، حذف المعلم (مع نسخة احتياطية تلقائية).
  - قائمة "عرض وتصدير آخر": معاينة وتصدير (Excel/PDF) للعبء التدريسي، تقرير الساعات، الجدول الأسبوعي — دون مغادرة الصفحة.
  - تبديل عرض شبكي/قائمة للمقررات المسندة.
  - تصدير Excel/PDF مباشر للعبء التدريسي من رأس الصفحة.
- تم إصلاح الأخطاء التالية بعد المراجعة والاختبار:
  - متغير `totalHours` غير معرّف كان يسبب Crash عند فتح معاينة "العبء التدريسي" → تم ربطه بـ `data.total_weekly_hours`.
  - أنماط CSS مفقودة (viewToggle, menuCard, fieldLabel, deptChip, reportStatRow...) → تمت إضافتها.
  - **إصلاح حرج**: منطق "تفعيل/إلغاء تفعيل الحساب" كان يعتمد على `teacherFull.is_active` (دائماً true من الباكند) بدل `!!teacherFull.user_id` — كان يمنع إعادة تفعيل أي حساب مُعطَّل من هذه الصفحة. تم إصلاحه ليطابق منطق `manage-teachers.tsx`.
  - إصلاح 500 عند إدخال ساعات أسبوعية عشرية (8.5) في نموذج التعديل: `weekly_hours` في `TeacherBase/TeacherUpdate` كان `Optional[int]` → أصبح `Optional[float]`.
  - إصلاح تخطيط العرض الشبكي (RTL): كان يملأ من اليسار ويترك عموداً فارغاً؛ أصبح `row-reverse` بعرض صحيح 3 أعمدة.
  - إضافة padding/border للحقول والمعاينات (نموذج التعديل، معاينة التقارير).
  - توحيد تسمية ملفات تصدير "تقرير الساعات" و"الجدول الأسبوعي" باستخدام `filenameFromResponse` (مع الطابع الزمني) بدل اسم ثابت.
- تم اختبار الصفحة بالكامل عبر `testing_agent` (تسجيل دخول admin، فتح /manage-teachers، فتح تفاصيل أستاذ، جميع الإجراءات، التصدير، الحذف الآمن لمعلم تجريبي) — جميع التدفقات تعمل بنجاح بعد الإصلاحات.

## إنجازات الجلسة السابقة
- لوحة التحكم (Concept 2): شبكة بطاقات المقاييس (`DashModulesGrid.tsx`) + شبكة "مهام إضافية" قابلة للإخفاء (`DashExtraTasksGrid.tsx`) محفوظة في `hidden_tasks` بقاعدة البيانات.
- إصلاح ظهور تبادل/إنابة المحاضرات للمعلم البديل في الباكند (`server.py`) + شارة بنفسجية "🔁 تبادل/إنابة" في الواجهة.

## قائمة المهام المتبقية (Backlog)

### P0 - معلّق (بانتظار تفاصيل من المستخدم)
- مشكلة "قائمة الطلاب فارغة عند أخذ الحضور من قبل الأستاذ البديل" — تم تأجيلها بطلب المستخدم. بانتظار تفاصيل إضافية (اسم المقرر، مكان الخطأ بالضبط) قبل المتابعة.

### P1
- إشعار للعميد عند محاولة إجراء متكرر خارج الصلاحية (403 متكرر).
- ترتيب أبجدي (A-Z) لقائمة الكليات/الأقسام في `study-plans-overview.tsx`.
- منتقي ألوان حر (hex/rgb) لخلفيات خلايا الجداول في المحرر.
- تحذير عند مغادرة الصفحة بوجود خطاب مكرر غير محفوظ/غير صادر.
- أمان: كلمة المرور بنص صريح في localStorage (وجدها testing_agent سابقاً، لم تُصلح بعد) — يجب فحص `AuthContext.tsx`.

### P2
- ميزة "تثبيت ⭐" للمهام الإضافية في اللوحة (تثبيت 2-3 عناصر مفضلة أعلى القائمة).
- شارات "🔁 إنابة" في تقرير الحضور الشهري لتوضيح من درّس المحاضرة فعلياً.

## الملفات الرئيسية
- `/app/backend/backend/server.py` — المنطق الأساسي (ضخم، تعديلات دقيقة فقط).
- `/app/backend/backend/models/teachers.py` — نماذج المعلمين.
- `/app/backend/backend/routes/teacher_overtime.py` — حساب تقرير النصاب/الساعات الإضافية.
- `/app/backend/backend/routes/weekly_schedule.py` — تصدير الجدول الأسبوعي المرئي.
- `/app/frontend/app/teacher-courses.tsx` — صفحة تفاصيل الأستاذ (كبيرة ~1480 سطر، يُنصح مستقبلاً بتقسيمها إلى مكونات: TeacherActionsMenu, EditTeacherModal, DeleteTeacherModal, ReportsPreviewModal).
- `/app/frontend/app/manage-teachers.tsx` — قائمة المعلمين (مصدر نمط hasAccount/user_id الصحيح).
- `/app/frontend/src/services/api.ts` — جميع استدعاءات الـ API.

## ملاحظات فنية
- اللغة: **العربية فقط في كل التواصل**.
- `teacher-courses.tsx` تجاوزت 700 سطر — يُنصح بالفصل لمكونات عند أي تعديل كبير قادم.
- حالة الحساب (مُفعّل/غير مُفعّل) تُحدَّد دائماً بوجود `user_id`، وليس حقل `is_active` (الذي لا يُغيّره الباكند أبداً).

## 2026-11-16: إصلاح "تسريب المهام الإضافية" — إزالة كل الصلاحيات الافتراضية الضمنية بالدور
**البلاغ:** مستخدم بدور مخصص (custom/employee) كان يرى بطاقات في "مهام إضافية" (الدرجات، سجل الإفادات، اعتماد صور الطلاب، طباعة/تصميم البطاقات...) رغم أن دوره لا يملك هذه الصلاحية — توجيه المستخدم الصريح: "لا أريد صلاحيات افتراضية لأي دور، كل دور نضيف الصلاحيات إليه صراحة حتى لو كان رسمياً".
**السبب الجذري:** عدة دوال Backend كانت تمنح الوصول تلقائياً لأي مستخدم "دوره ليس teacher/student" دون تحقق من صلاحية صريحة: `statements.py::_can_issue/_can_manage_templates/list_statements`, `grades.py::_can_manage`, `student_cards.py` (كل نقاط النهاية)، `faculty_board.py::_can_decide`, `prep_leave.py::_can_manage`. والواجهة استخدمت `alwaysVisible: true` أو `roles: [...]` بدل صلاحية فعلية لـ 9 بطاقات في `DashExtraTasksGrid.tsx`.
**الإصلاح:**
- صلاحيات جديدة قابلة للمنح من "إدارة الأدوار": `manage_grades`, `approve_student_photos`, `print_student_cards`, `manage_faculty_board`, `manage_prep_leave`.
- كل الدوال أعلاه الآن تتطلب `has_permission(user, perm)` صراحة (admin دائماً كامل الوصول، ونطاق الكلية محفوظ).
- **لم تُضف** أي صلاحية جديدة إلى `DEFAULT_PERMISSIONS` لأي دور — بطلب المستخدم؛ من يحتاجها يُمنحها يدوياً.
- الواجهة: 9 بطاقات أصبحت تستخدم `perms` مطابقة للـ Backend. بقيت `verify-report` فقط عامة (بلا بيانات حساسة).
- **أثر جانبي مقصود:** dean/department_head/registrar/registration_manager فقدوا الوصول الضمني لهذه الميزات ما لم تُمنح الصلاحية صراحة الآن.
- تحقق عبر testing_agent (iteration_191) + إصلاح 6 ثغرات إضافية اكتُشفت (print-report, batches, batch-count, list statements, templates, verify-base-url) + إعادة تحقق curl كاملة (admin=200، dean بلا صلاحية=403، teacher=403).
**ملفات محدّثة:** `models/permissions.py`, `routes/statements.py`, `routes/grades.py`, `routes/student_cards.py`, `routes/faculty_board.py`, `routes/prep_leave.py`, `frontend/.../DashExtraTasksGrid.tsx`.


## 2026-11-16 (تكملة): تبويب "تدقيق الصلاحيات" داخل شاشة إدارة الأدوار
**الطلب:** تقرير يقارن لكل دور/مستخدم الصلاحيات الممنوحة فعلياً مقابل الميزات الظاهرة له — مع الحفاظ التام على الأدوار والصلاحيات الحالية بلا أي تعديل، وعدم إسناد أي صلاحية جديدة لأي دور تلقائياً.
**التنفيذ:**
- صُدِّرت قائمة `EXTRA_TASKS` من `DashExtraTasksGrid.tsx` (مصدر واحد للحقيقة — نفس القائمة التي تحدد بطاقات لوحة التحكم) مع إضافة حقل `category` لكل عنصر (أكاديمي/تقارير/إداري/نظام وصيانة).
- أُضيف تبويب جديد "تدقيق الصلاحيات" داخل `manage-roles.tsx` (بجانب تبويب "الأدوار" الحالي، دون أي تغيير على منطق إنشاء/تعديل الأدوار).
- عند اختيار دور (أو "المدير العام admin")، يعرض التبويب كل الميزات مجمّعة حسب التصنيف مع شارة حالة: ممنوحة ✓ (أخضر) / غير ممنوحة (رمادي) / عامة (أزرق، لا تحتاج صلاحية أصلاً) / للأدمن فقط (بنفسجي) / ⚠️ بلا صلاحية فردية (أصفر تحذيري، لاكتشاف أي ميزة مستقبلية تُضاف بلا صلاحية).
- **مسح شامل إضافي** وُجد أثناء البناء: نفس ثغرة "أي دور ليس معلم/طالب = وصول تلقائي" كانت موجودة أيضاً في `certificates.py::list_certificates` (شهادات التخرج) — أُصلحت بنفس نمط `issue_statements`.
- تم التحقق بصرياً (Playwright): admin يُظهر كل الميزات "متاحة"، ودور "عميد كلية" (القالب النظامي) يُظهر فقط ما يملكه فعلاً (view_reports/manage_schedule) والباقي "غير ممنوحة" أو "عامة" بدقة — مطابق تماماً لسلوك الـ Backend الحقيقي.
**ملفات محدّثة:** `frontend/src/components/dashboard/DashExtraTasksGrid.tsx` (تصدير + category)، `frontend/app/manage-roles.tsx` (تبويب جديد)، `backend/backend/routes/certificates.py` (إصلاح ثغرة مماثلة).



## 2026-11-16 (تصحيح): توسيع سجل الميزات في تبويب "تدقيق الصلاحيات" ليكون شاملاً
**البلاغ:** لدور "مدير شؤون الموظفين" (12 صلاحية حقيقية) ظهر "2 من 45" فقط في التدقيق رغم أن الدور يملك وصولاً فعلياً لعشرات الشاشات — لأن السجل المستخدم (`EXTRA_TASKS`) كان يغطي فقط بطاقات "مهام إضافية" بالصفحة الرئيسية، ولا يشمل شاشات الموارد البشرية (HR) ولا الشاشات الأساسية (الطلاب، المعلمين، المقررات، التسجيلات، المستخدمين...) الموجودة في `SideMenu.tsx`.
**الإصلاح:**
- صُدِّرت `MENU_ITEMS` من `SideMenu.tsx` (القائمة الأكمل والمرجعية الحقيقية لكل شاشات التطبيق — نفس القائمة المستخدمة في القائمة الجانبية الفعلية).
- تبويب التدقيق يدمج الآن `MENU_ITEMS` + أي عنصر من `EXTRA_TASKS` غير موجود بالفعل في `MENU_ITEMS` (بالمقارنة بالمسار/route) → الآن يغطي **103 ميزة/شاشة** بدل 45.
- أُضيفت حالات تصنيف جديدة دقيقة: `للمعلم فقط` (teacherOnly)، `🧪 نظام متقدم` (ميزات تعمل عبر نظام الصلاحيات المتقدم الأحدث advPermissionKeys وليس القائمة القديمة) — لتفادي تصنيفها خطأً كـ"⚠️ بلا صلاحية فردية".
- **إصلاح تبعي مهم**: عنصرا "إجازة التحضير" و"مجلس الكلية" في `SideMenu.tsx` كانا لا يزالان يستخدمان `roles: ['admin','dean','department_head']` القديمة رغم أن الـ Backend تم إصلاحه في الجلسة السابقة ليتطلب `manage_prep_leave`/`manage_faculty_board` صراحة — تم توحيدهما الآن ليطابقا الـ Backend تماماً.
**ملفات محدّثة:** `frontend/src/components/SideMenu.tsx` (تصدير MENU_ITEMS + إصلاح عنصرين)، `frontend/app/manage-roles.tsx` (دمج السجلّين).


## 2026-11-16 (تكملة 2): إدارة الصلاحيات مباشرة من تبويب "تدقيق الصلاحيات" + قائمة منسدلة للأدوار
**الطلب:** السماح بمنح/سحب صلاحية بالضغط مباشرة على حالة الميزة داخل تبويب التدقيق، ورؤية الأثر في تبويب "الأدوار" فوراً — مع استبدال شريط اختيار الأدوار الأفقي بقائمة منسدلة أنيقة. شرط صريح: عدم المساس بصفحة/منطق "الأدوار" القديم.
**التنفيذ:**
- استُبدل شريط الأدوار الأفقي (chips) بقائمة منسدلة (`Picker` من `@react-native-picker/picker`).
- كل عنصر بحالة "ممنوحة"/"غير ممنوحة" أصبح قابلاً للضغط: يعرض تأكيداً يوضح ماذا سيتغيّر (وأي ميزات أخرى قد تتأثر) قبل التنفيذ.
- يستخدم **نفس نقطة نهاية الحفظ الحالية** `PUT /api/roles/{id}` — لا نقطة نهاية جديدة ولا تعديل على `roles.py` أو منطق التحرير القديم.
- حماية من "الخلط": لا يُسمح بسحب صلاحية إلا إذا كانت موجودة حرفياً في قائمة صلاحيات الدور (وليست ممنوحة ضمنياً عبر صلاحية أشمل) — تظهر رسالة توجّه لتعديلها من تبويب "الأدوار" بدل كسرها هنا.
- **تحقق فعلي**: دور اختبار مؤقت مُنح/سُحب منه صلاحية عبر التدقيق وانعكس فوراً في تبويب "الأدوار"، ثم حُذف. تأكد أن دور "عميد كلية" الحقيقي (30 صلاحية) لم يتأثر.
**ملفات محدّثة:** `frontend/app/manage-roles.tsx` فقط (تبويب التدقيق) — تبويب "الأدوار" ومنطقه لم يُلمسا.

## 2026-11-17 — تعديل الجنسيات جماعياً
- قائمة جنسيات معتمدة (settings.type=student_nationalities، افتراضية 39 جنسية بصيغة المذكر) — تعديلها يتطلب manage_settings.
- صفحة /bulk-nationality: اختيار كلية/قسم → إحصائية الجنسيات الحالية (تمييز غير المعتمدة بالأحمر) → تطبيق على الكل أو على أصحاب جنسية معينة فقط (توحيد الكتابات).
- زر «تعيين الجنسية» في شريط التحديد بصفحة الطلاب (اختيار من القائمة).
- APIs: GET/PUT /api/admin/students/nationalities, GET /api/admin/students/nationality-stats, POST /api/admin/students/bulk-set-nationality (صلاحية students_bulk_ops أو manage_students + نطاق المستخدم).
- Backlog: تحويل حقل الجنسية في إضافة/تعديل طالب إلى قائمة منسدلة من نفس القائمة.
- 2026-11-17: الجنسية أصبحت قائمة منسدلة (NationalityPicker) في: إضافة طالب (الطلاب + طلاب المقرر)، تعديل طالب (الطلاب + تفاصيل الطالب)، نافذة الإفادة. الخادم يوحّد الصيغ (_nat_key: ال/ة/ى/الهمزات) ويرفض غير المعتمد في الإضافة/التعديل؛ استيراد Excel يصحّح المعروف ويُرجع nationality_msg بغير المعروف.
- Backlog: استيراد طلاب من صفحة المقرر (/students/import/{course_id}) لا يقرأ عمود الجنسية.
- 2026-11-17: حقول الهوية الشخصية للطالب (اختيارية): full_name_en, birth_date, birth_place, id_type(national_id/passport/residence/other), id_number, id_expiry_date, marital_status(single/married/divorced/widowed). مكوّن موحّد StudentIdentityFields في كل نماذج الإضافة/التعديل؛ ملخص + تنبيه انتهاء الوثيقة (<90 يوم) في تفاصيل الطالب؛ مدعومة في استيراد/قالب/تصدير Excel. التحقق في admin_tools.clean_identity.
- Backlog: إضافة متغيرات الهوية (الاسم الإنجليزي، الميلاد، رقم الوثيقة) لقوالب الإفادات والخطابات؛ تقرير الوثائق المنتهية/القريبة من الانتهاء.
- 2026-11-17 (RBAC الجدول): السبب الجذري للتسرّب: FULL_PERMISSION_MAPPING['manage_courses'] كانت تتضمن manage_schedule (→ view_schedule) ضمنياً — أُزيلت. can_manage_schedule صار صريحاً (manage_schedule فقط؛ أُلغي منح dean/department_head/registrar/manage_settings/manage_courses). assert_view_schedule يحرس كل GET للجدول الأسبوعي؛ /lectures/all-schedule يتطلب view/manage_schedule أو manage_attendance أو المعلم لنفسه. الواجهة: حراسة صفحتي /schedule و/weekly-schedule، إخفاء زر «الجدول» السفلي، بطاقة «محاضرات اليوم»، وأزرار الإدارة للعرض فقط. manage-roles يزامن خريطة التوسيع من /permissions/available (full_mapping).
- 2026-11-17: فُصلت manage_semesters و manage_academic_years عن manage_courses (صلاحيات مستقلة صريحة). أُزيل بديل manage_courses من نقاط الفصول/الأعوام و PUT /settings (manage_settings فقط) و admin_tools._ensure_admin.
- 2026-11-18: إعادة تصميم تبويب الأدوار في /manage-roles: شريط أدوات مضغوط (رجوع/تبويبات/بحث/دور جديد)، شبكة بطاقات مضغوطة، حذف بطاقة المعلومات وبطاقتي إنشاء الأدوار الجاهزة (endpoints الخلفية بقيت دون استخدام من الواجهة). لا تغيير على الأدوار أو الصلاحيات.
- 2026-11-18: إرسال الإشعارات: نطاق للدور (كل الجامعة/كلية/قسم)، واختيار المستلمين للكلية/القسم (الطلاب والمعلمون/المعلمون/الطلاب)، ومعاينة حيّة لعدد المستلمين (POST /api/notifications/preview). منطق موحّد _resolve_targets في routes/notifications.py.
- 2026-11-18: الإشعارات: مستلمو المستوى/الشعبة (طلاب/معلمو مقررات المستوى/الكل)، قوالب مشتركة (notification_templates)، جدولة (scheduled_notifications + cron scheduled-notifs كل 15 دقيقة → POST /api/notifications/scheduled/run بسر WEBHOOK_CRON_SECRET)، قائمة المجدولة مع الإلغاء.
- 2026-11-18: نطاق المستخدم المقيَّد: GET /api/me/academic-scope + hook useAcademicScope. الإشعارات: _enforce_scope يرفض الإرسال خارج النطاق (all/role بلا نطاق/كلية أخرى/طالب أو معلم أو مقرر خارجه)، البحث والمقررات والسجل والمجدولة مقيَّدة. تقرير النصاب: كليته فقط مختارة تلقائياً؛ فلتر الكلية/القسم يشمل المعلمين الزائرين الذين يدرّسون فيها (بنصابهم الكامل حسب طلب المستخدم). سجل الخطابات بلا تغيير (العامة ظاهرة).
- 2026-11-18: سجل الخطابات (letters._visible_filter) وسجل خطابات الساعات الإضافية: غير المدير يرى ما أصدره/أنشأه فقط (قرار المستخدم الصريح). البحث عن الأشخاص لإضافتهم للخطاب غير مقيَّد.
- 2026-11-18: دليل المناصب والأسماء: faculty_id (عام/كلية)، عزل الرؤية visible_query (القوائم والمرسَل إليهم والموقّع)، إدارة مناصب الكلية لمن لديه issue_letters ضمن نطاقه، موقّع افتراضي لكل كلية (default_signer_for) مع الرجوع للعام؛ رفض موقّع خارج النطاق. زر 📇 في صفحة الخطابات.
- 2026-11-22: إصلاح: صفحتا إجازة التحضير ومجلس الكلية كانتا تفحصان الدور (admin/dean/department_head) في الواجهة بدل الصلاحية — صارتا manage_prep_leave / manage_faculty_board.
- 2026-11-22: إجازة التحضير: حقل mode (exclude|present). exclude = استبعاد من حساب الطالب، present = حضور معتمد لكل الطلاب (حتى الغائب/المعذور) في محرك الغياب absence_engine.course_profiles. كلا الوضعين يُستبعدان من نصاب تنفيذ المدرس (compute_workload: تُخصم من الافتراضية ولا تُضاف للمنفَّذ). تأكيد قبل التنفيذ في الواجهة.

## 2026-06 — Fix: Prep Leave «present» mode
- Root cause: mode only adjusted absence_engine on the fly; lecture screen/reports/student pages read raw attendance & lectures auto-marked "absent" by cron.
- Fix: routes/prep_leave.py apply_present_period writes real "present" attendance (method=prep_leave, tagged prep_present_period_id) and sets lecture completed (prev status saved); delete reverts; sync runs on create, list, and hourly absence-reminders cron. Teacher workload still excludes these dates (teacher_overtime).

## 2026-06 — Student Results (literal Excel, no calculations)
- Collection `student_results` (unique reg_no+level): s1_status/s1_gpa/s1_grade/s2_status/s2_gpa/s2_grade as raw text, empty=null.
- routes/student_results.py: POST /api/student-results/import (xlsx/xls/csv, upsert), GET /api/student-results?q, DELETE /{id}, GET /template (perm manage_grades); GET /api/students/me/results returns rows by student's student_id literally (old computed version removed from grades.py).
- Frontend page /student-results + dashboard tile "نتائج الطلاب (التطبيق)". Prep-leave «present» now materializes whole period on save.
- 2026-06: Scope isolation added: student_results (import rejects out-of-scope/unknown reg_nos, list/delete scoped via get_own_department_ids) and prep_leave (scoped users cannot use scope=all or targets outside scope; faculty only if they own all its departments; list hides other scopes; can_delete flag). Frontend prep page hides «الجامعة بالكامل» and filters options via useAcademicScope.
- 2026-06: Student results import now 2-step: commit=false preview (statuses new/changed/unchanged/invalid/out_of_scope/duplicate + reasons, no writes) → commit=true saves new/changed only; notify=true (UI checkbox default on) sends in-app + push "صدرت نتيجتك" only to students with new/changed rows. Note: notification templates already exist in routes/notifications.py (/notifications/templates).
- 2026-06: Results v2 — collection `result_entries` (reg_no, level, semester 1|2, academic_year, status/gpa/grade literal; unique key incl. year → repeaters keep history; app shows latest year). Legacy student_results auto-migrated on startup (renamed student_results_legacy_migrated). Endpoints: GET /api/results/students (filters+scope), GET /api/results/students/{id} (card), POST/DELETE /api/results/entries, GET /api/results/template, POST /api/results/import (year+level+semester+faculty|department, 4 cols, preview/commit/notify). Old /api/student-results/* removed. Page /student-results (tile «النتائج») with tabs table/upload.
- 2026-06: Results permissions view_results / manage_results (manage implies view; manage_grades no longer grants). Hide: per batch (POST /api/results/batches/{id}/visibility → entries.batch_hidden) and per entry (POST /api/results/entries/{id}/visibility → hidden); hidden latest = null cell in app. Undo: every import/manual edit/manual delete creates a `result_batches` doc with change snapshots; POST /api/results/batches/{id}/undo restores prior state (skips entries changed later), no notification. History tab «سجل العمليات».
- 2026-06: Results page redesigned to site style (header+breadcrumb+actions, stat cards, dropdown Picker filters, dense 100-row table with current-level S1/S2 results, horizontal scroll <1000px). Upload & history are modals. Blank template GET /api/results/template/blank. Sidebar link «النتائج» after «تقارير العبء» (perms view_results/manage_results).
- 2026-06: Results levels/sections follow faculty settings: /api/faculties now returns levels_count & sections; filters/upload/card use faculty levels_count; section filter (faculty sections ∪ actual student sections via `sections` in /results/students); optional section in template/import (stored on batch).
- 2026-06: Grades (multi-sheet Excel) ↔ Results/app: services/grade_stages.py reads stage sheets (الأول/الثاني/التصفية) → per-course letter + stage badge (first/second/tasfiya from r2/tas columns) + sem_status/sem_gpa/cum_gpa (as displayed). On grades import commit (needs manage_results to publish) → result_entries batch (status, gpa, "تراكمي X") with notify for changed only; delete/replace import undoes/re-targets linked batches. GET /api/students/me/grades for app (hidden batch hides semester). grades.py now scope-isolated (_deps/_check_dep/_check_import), matching only inside chosen department, duplicate names not auto-matched. Real sample: backend/tests/sample_grades_L3S2.xls. Exceptional round (استثنائي) pending user sample.
- 2026-06: Results pause switch: collection results_pauses (scope all/faculty/department); GET/POST /api/results/pauses (scope-validated via prep_leave._target_in_scope); /me/results & /me/grades return paused:true + message when student's dept/faculty/all paused; pause/resume logged as event_only batches. UI: header button + modal + inline banner. App option A chosen (results screen, tap semester → course details).
- 2026-06: Results DRAFT→PUBLISH (always default): every /results/import and grades-linked import creates batch draft:true hidden:true, entries batch_hidden:true + prev_visible (old published values shown to student meanwhile). POST /api/results/batches/{id}/publish unhides + sends notification (notify_on_publish stored at upload). Manual edit on a draft entry keeps it hidden (draft_batch_id). Undo of draft releases draft_batch_id entries. /me/grades hides records whose grade import has an un-published draft batch. UI: wizard «حفظ كمسودة», history badge «مسودة — غير منشورة» + «نشر للطلاب». Tests: backend/tests/test_results_draft_publish_iter209.py (iteration_209).
- 2026-11: 🎓 مركز النتائج (/results-center): rc_settings per faculty (coursework_max, coursework_pass_pct, pass_mark, second_cap, exceptional_cap, grade_scale); rc_marks per course/student (coursework, first_exam, second_exam, exceptional_exam, 'غ'=absent); rc_sheets lock; rc_decisions (second_uncapped, exceptional capped/uncapped, reason, board session); rc_log audit. Engine services/rc_engine.py. Publish POST /api/rc/publish → grade_imports(source results_center)+student_grades → link_grades_import DRAFT batch → publish from history (supersedes old rc import). Perms: rc_view, rc_manage_settings, rc_enter_coursework, rc_unlock_coursework, rc_enter_exams, rc_board_decisions, rc_approve (+manage_results to publish). Absence limits system-wide 10.9 unexcused / 15.9 excused (new max_excused_percent) / 25.9 total (>=), one-time migration. Tests: backend/tests/test_results_center_iter210.py (iteration_210). Deferred: teacher-app entry with monthly items.
- 2026-11: RC rule change: exam marks enterable per student before lock (needs that student's coursework); coursework edit blocked if it changes eligible/in_second/in_exc or clears it while exam marks exist; Excel import add-only (existing marks status 'exists', never overwritten); course list search + page size (12/24/48/all) + pager. Tests iteration_211, tests/test_results_center_iter210.py self-seeding (20 pass).
- 2026-11: Coursework tab renamed «السعي والدورين»: inline inputs for first (eligible) & second (in_second) rounds + المجموع/الأهلية/النتيجة; multi-field save sequential coursework→first→second.
- 2026-11: Second round failing (<pass_mark or غ) records final2 = 0.
- 2026-11: RC eligibility by attendance precedes coursework (att_eligibility; absence-ineligible → in_second without coursework; lock requires coursework only for att_ok); per-mark undo POST /api/rc/courses/{id}/log/{log_id}/undo (only latest change, once) + clear-to-delete; tabs reordered (eligibility first, default).
- 2026-11: student-results page size chips (24/48/100/all → /results/students?limit, 0=all) + live debounced search; RC course sheet student search (name/reg).
- 2026-11: RC bulk undo POST /api/rc/courses/{id}/undo-bulk {op_id|log_ids} (clear pass exams→coursework, restore pass coursework→exams); reset POST /api/rc/courses/{id}/reset {fields} (op, undoable); log grouped by op_id with select/undo-op; «تفريغ الدرجات» button.
- 2026-11: RC simplification: '-' = un-record (parse_mark), multi-select rows + bulk bar (fill value / '-' per field), save order clears exams→coursework then sets; log modal read-only «سجل العمليات»; reset button removed (backend endpoints kept).
- 2026-11: First-round pass rule: exam >= exam_pass_pct(50%) of exam max + compensation max(0, cw_max*50% - cw) (cw17/40 → needs 33). New setting exam_pass_pct. Eligibility tab = attendance only. Coursework tab columns: الأهلية box (att_ok ✓/✗ read-only) | السعي | الأول | الثاني | الملاحظات (دور ثان + reason).
- 2026-11: Level first-round sheet GET /api/rc/level-sheet (+/export): per course points=total1/20, letter scale أ4.5 ب4 ج3.25 د2.5 هـ, weighted=points×credits; semester/prev/cumulative totals; 'دور ثان' label if any course in second; prev cumulative from rc_prev_totals (Excel POST /api/rc/prev-totals/import, perm rc_approve) else published rc imports. UI RcLevelSheet via «كشف الدور الأول للمستوى» button.
- 2026-11: ScrollBox (src/components/ScrollBox.tsx): web div overflow:auto maxHeight 70vh, direction rtl, sticky headers; level sheet rewritten as HTML <table dir=rtl> (fixes LTR flip in prod), used in RcMarksTable & ResultsTable.
- 2026-11: Second-round cell now shows 'المعتمد: X' under raw exam mark (engine already caps at 50/0).
- 2026-11: Scroll box (70vh, sticky header, RTL) applied to DenseTable (all attendance reports), OvertimeSheet, teacher workload list. Master schedule already had it (72vh sticky).
- 2026-11: Level sheet export (Excel+PDF) in paper-form layout with merged multi-row headers: services/level_sheet_export.py, GET /rc/level-sheet/export?fmt=xlsx|pdf
- 2026-11: ResultsNav (src/components/results/ResultsNav.tsx): shared breadcrumb + tabs (النتائج/مركز النتائج/الدرجات) on student-results, results-center, grades; returns to existing stack instance (state kept). results-center course/level views are URL params (view, course) pushed to history; filters persisted in URL on both pages.
- 2026-11: Level sheet excludes students from other levels/departments enrolled to repeat a course (listed in 'excluded'); publish unaffected.
- 2026-11: Notifications: FCM sent in chunks of 100 (FCM multicast limit) via asyncio.to_thread; push delivery moved to background task (_push_bg) updating notification_history status; API returns immediately. Fixes failures for role/faculty/department/all audiences.
- 2026-11: Notifications send waits up to 25s for push (3 parallel FCM chunks of 100), then continues in background (Cloud Run-safe). Prod backend is Cloud Run api.ahgaff.net (not Emergent deploy).
- 2026-11: Dead push tokens (FCM Unregistered/SenderIdMismatch/invalid token, Expo DeviceNotRegistered) auto-deleted after each send; history stores removed_devices. Prod had 2465 registered devices (>500 FCM cap) — root cause of bulk send failures.
- 2026-11: Results publish notification (_notify_students) awaited in publish request, push via task with 25s bounded wait; dead-token purge centralized in firebase_service._purge_dead (applies to all senders).
- 2026-11: result_batches.push {status,devices,students_with_device,success,failure,removed} recorded on publish; shown in ResultsHistory (PushLine) with 5s auto-refresh while sending.
- 2026-11: Partial publish: POST /rc/publish accepts course_ids; previously approved courses (grade_imports.course_ids, latest per dept/level/semester_id) auto-included; non-approved courses appear as 'لم تصدر بعد'; no GPA until complete. Preview returns approved flag. UI: course checklist in RcPublishModal + 'اعتماد هذا المقرر ← النتائج' button inside course sheet (needs rc_approve+manage_results). Test test_partial_publish added.
- 2026-11: report-warnings: filters level (server), section + student search (client + export), row checkboxes; exports (PDF/Excel) honor level/section/q/student_ids; /reports/warnings accepts section,q,student_ids; scope guard unchanged. Excel columns cleaned.
- 2026-11: Absence final outcome (university rule): absence_engine.outcome_of → first/takmili/repeat/dismiss with excess hours; faculty setting dismiss_absence_percent (default 50) in general-settings; rc_engine blocks rounds for repeat/dismiss, takmili=second round; council decision second_uncapped has deduct_pct (default 10%). New report /report-absence-summary (GET /api/reports/absence-summary?fmt=json|pdf|xlsx) replicating official 'المحصلة النهائية للغياب' sheet (services/absence_sheet_export.py). Tests: tests/test_absence_outcomes.py (official sheet numbers). Note: tests/test_absence_engine.py has 2 pre-existing failures (excused-limit era).
- 2026-11: Dismiss default 50.9%. ResultsNav on results-center: hides /grades (إفادات) link, adds /report-absence-summary link.
- 2026-11: Students with status 'repeat' excluded from results-center sheets (_build) and absence summary.
- 2026-11: Absence summary KPIs now count students (counts) + course cells (cell_counts); clickable outcome filter (param outcome); summary export view=summary (PDF/Excel brief: student, worst outcome, course lists).
- 2026-11: Student requests system: routes/student_requests.py (/api/student-requests: types CRUD [manage_request_types], student submit/my/cancel/reply, staff list/detail/decide [manage_student_requests], attachments via storage_service, scope via student_excuses._in_scope). Builtin type absence_excuse listed for students. Portal page /student-requests (tabs: الطلبات / النماذج وحقولها). Student app handoff: /app/memory/handoffs/STUDENT_APP_REQUESTS.md.

## 2026-11-28
- دمج مراجعة أعذار الغياب في صفحة «طلبات الطلاب» كتبويب «أعذار الغياب» (/student-excuses يحوّل إلى /student-requests?tab=excuses)، وإزالة البند المستقل من القائمة.
- تحديث وثيقة STUDENT_APP_REQUESTS.md: تبرير الغياب نموذج داخل «طلباتي» (Bottom Sheet) لا صفحة مستقلة؛ نسخة للتحميل في frontend/public.

## 2026-11-28 — الإنتاج المرئي (عقود المعلمين + الأستوديو)
- routes/video_production.py + services/vp_pdf.py؛ صلاحيات vp_view / vp_manage_contracts / vp_studio / vp_payments؛ صفحة /video-production (العقود والمتابعة، الأستوديو ومسيرة التسجيل، الإعدادات).
- العقد ببنوده (الافتراضي 450,000: توصيف/محتوى/تسجيل مرئي بالتناسب/بنك أسئلة)، اعتماد/إنهاء/إلغاء/إعادة فتح، دفعات بسقف المستحق، PDF بصياغة العقد الرسمي.
- حجوزات متعددة الأستوديوهات بمنع التعارض ومهلة دنيا، مسيرة الجزء: طلب ← مؤكد ← تصوير ← مونتاج ← سحابة (رابط) ← منصة (رابط) + توقف بسبب؛ المحاضرة مكتملة = كل الأجزاء مصوّرة + الملحقات مستلمة. PDF نموذج تسجيل محاضرة.
- واجهة المعلم /video-production/my/* موثقة في memory/handoffs/TEACHER_APP_VIDEO_PRODUCTION.md (نسخة تحميل في frontend/public). اختبار: iteration_212 + tests/test_video_production.py (13 passed).
- 2026-11-28: مراحل الإنتاج ديناميكية من الإعدادات (pipeline_steps: الاسم، مرحلة التصوير، تتطلب رابطاً، إشعار المعلم، الترتيب) + مؤشر إنجاز لكل جزء (pct) وللعقد (production_percent)؛ إجراء advance/back؛ حماية: لا حذف لمرحلة عليها تسجيلات ولا تغيير لترتيب/مرحلة التصوير أثناء وجود تسجيلات؛ أقصى مدة للجزء افتراضياً 60 دقيقة. اختبار iteration_213 + tests/test_video_production.py (9 passed).
- 2026-11-28 (2): الإنتاج المرئي — الساعات المطلوبة = ثلثا (ساعات أسبوعية × أسابيع الفصل) بدل عدد المحاضرات؛ البنود مبالغ مقطوعة تُستحق بقبول الإدارة (كامل/جزئي)؛ دورة العقد: مسودة ← إرسال للمدرس ← موافقة/إعادة بملاحظة من التطبيق ← تعميد ← ساري (الملحق المالي يعيده للمدرس)؛ الدفعات: صرف ← إشعار ← تأكيد المدرس = سند استلام VR (أو اعتراض)؛ كشف حساب PDF؛ العقد/الكشف/النموذج بكليشة سجل الخطابات المختارة؛ موظف الأستوديو (vp_studio) لا يرى أي مبالغ (مفروض من الخادم)؛ إظهار/إخفاء التبويب لكل مدرس (vp_teacher_flags). اختبار iteration_214 + tests/test_vp_contract_flow.py (11) + test_video_production.py (9).

### ⏸ مهمة «الإنتاج المرئي» متوقفة مؤقتاً بطلب المستخدم (سيعود إليها)
- الحالة: البوابة + الخادم مكتملة ومختبرة (iteration_212–214)، وثيقة تطبيق المدرس: memory/handoffs/TEACHER_APP_VIDEO_PRODUCTION.md.
- مقترحات معلّقة لم تُنفذ: سند صرف رسمي PDF لكل دفعة، تنبيه تأخر العقود/عدم رد المدرس، تقرير مستحقات شامل، جدول أسبوعي للأستوديو، مسؤول ومهلة لكل مرحلة.
- في الإنتاج: يجب اختيار «كليشة التعليم عن بعد» من إعدادات الإنتاج المرئي.

## 2026-11-28 — إصلاح كشف المحصلة النهائية للغياب
- دمج المقررات المكررة لكل شعبة (نفس الاسم والرمز في القسم والمستوى) في عمود واحد بدل أعمدة «غير مسجّل»؛ الساعات الفعلية تُعرض كمدى عند اختلافها بين الشعب (مثل 36–39).
- إضافة عمود «رقم القيد» في الشاشة وExcel وPDF (الكشف التفصيلي).
- 2026-11-28: مركز النتائج — زر «استعلام عن طالب» (RcStudentLookup + GET /api/rc/student-lookup): بحث بالاسم/رقم القيد ضمن النطاق، ثم كل مقررات الطالب في الفصل (السعي، الأدوار، الغياب، الأهلية، الدرجة، النتيجة) والضغط يفتح كشف المقرر.
- 2026-11-28: المحصلة النهائية للغياب — بحث باسم الطالب أو رقم قيده (as-student-search) يصفّي الجدول، والتصدير PDF/Excel وملخصه يتبعان البحث (باراميتر q).
- 2026-11-28: الإنتاج المرئي — تحميل PDF من تطبيق المدرس عبر ?token= (العقد، كشف الحساب، نموذج التسجيل) + سند استلام PDF لكل دفعة مؤكدة (/contracts/{id}/payments/{pid}/receipt) وروابط جاهزة pdf_url/statement_url/receipt_url في my/contracts.

## 2026-11-28 — نص عقد الإنتاج المرئي من الإعدادات
- إعداد contract_template (عنوان، مقدمة، مواد قابلة للإضافة/الحذف/الترتيب، خاتمة، خانات توقيع) يحرره من لديه VP_MANAGE_CONTRACTS فقط؛ متغيرات {course_name}... و{items} لقائمة المبالغ.
- GET /api/video-production/settings/contract-template (الافتراضي + المتغيرات)، GET /settings/contract-preview (PDF بالنص المحفوظ).
- الواجهة: src/components/vp/ContractTemplateEditor.tsx داخل VpSettings. اختبارات VP: 20 passed (تتطلب REACT_APP_BACKEND_URL في البيئة).
- أزيلت عبارة «تعميد الأمين العام» من العقد.

## 2026-11-28 — عقود الموظفين (شؤون الموظفين)
- صلاحية جديدة hr_manage_contracts (تُسند فردياً). صفحة /hr-contracts (العقود، نماذج العقود، الإعدادات) و/hr-my-contracts للموظف + زر في لوحة الموظف.
- backend: routes/hr_contracts.py (prefix /api/hr/contracts)، services/hr_contract_pdf.py (النموذج الافتراضي من ملف المستخدم «عقد الموظفين.doc»). مجموعات: hr_contracts, hr_contract_templates, hr_contract_settings, hr_counters.
- التسلسل: مسودة → إرسال → موافقة الموظف/إعادته بملاحظة → تعميد الإدارة → ساري → منتهٍ (مع استرجاع للتعديل).
- كشف الحساب يدوي: استحقاق راتب لكل شهر (بلا تكرار)، مكافأة/بدل/إضافي، خصم بسبب، سلفة ودفعة تحتاجان تأكيد الموظف → سند HR-RC-YYYY-####. منع الدفع فوق الرصيد ومنع حذف استحقاق يجعل الرصيد سالباً.
- PDF: العقد، كشف الحساب، السند بكليشة سجل الخطابات. وثيقة تطبيق الموظف: memory/handoffs/EMPLOYEE_APP_CONTRACTS.md
- اختبارات: tests/test_hr_contracts.py + tests/test_hr_contracts_extended.py (29 passed مع VP). iteration_215. إصلاح z-index لقائمة HrSelect داخل النوافذ.

## 2026-11-29 — حد الإعادة وحد الفصل لكل كلية
- حقل جديد faculties.repeat_absence_percent (افتراضي 50.9) و dismiss_absence_percent صار 75 افتراضياً (خيارات 70/75/75.9).
- المحصلة: تجاوز بلا عذر/بعذر/الإجمالي = تكميلي · الإجمالي > حد الإعادة = إعادة · > حد الفصل = فصل.
- ترحيل مرة واحدة migrate_repeat_dismiss_limits: حد الفصل القديم لكل كلية صار حد الإعادة، والفصل 75.
- اختبارات test_absence_outcomes محدثة (6 passed). ما زال اختباران قديمان في test_absence_engine يفشلان (قاعدة البعذر القديمة) بانتظار قرار المستخدم.

## 2026-11-29 — كشف رصد المستوى (مركز النتائج)
- زر «كشف رصد المستوى» (view=entry) → RcEntrySheet.tsx: طلاب المستوى × المقررات (سعي/أول/ثان/تصفية/مجموع)، المقرر المكرر بين الشعب عمود واحد، فلتر مقرر واحد/الكل والشعبة والبحث، حفظ عند الخروج من الخانة عبر PUT /rc/courses/{cid}/marks (نفس بيانات كشف المقرر).
- backend routes/rc_level_entry.py: GET /rc/entry-sheet، GET /rc/entry-sheet/course/{cid}، GET /rc/entry-sheet/export (xlsx بنفس شكل ملف الكلية)، POST /rc/entry-sheet/import (معاينة/حفظ، يقرأ ورقة «السعي والأدوار»، لا يستبدل المرصود، يحاكي الأهلية).
- اختبارات tests/test_rc_entry_sheet.py (11 passed). iteration_216.
- 2026-11-29: كشف رصد المستوى — الطلاب الضيوف (قسم/مستوى مختلف في ملفهم) مخفيون افتراضياً في «كل المقررات» مع مفتاح إظهارهم في قسم مطوي بآخر الكشف ووسم (القسم · المستوى)؛ في «مقرر واحد» يظهر كل المسجلين. خانة غير مسجّل رمادية فارغة. التصدير يتبع الفلتر (guests).
- 2026-11-29: محصلة الغياب — مفتاح guests (افتراضي مخفي) يضيف طلاب الأقسام/المستويات الأخرى في قسم بآخر الكشف مع (القسم · المستوى)، guests_total/home_students، والتصدير يتبعه. كشف الدور الأول للمستوى كان يستبعدهم أصلاً (قائمة excluded).
- 2026-11-30: عقود الموظفين — أنواع التعاقد: شهري (مع ساعات إضافية اختيارية) · بالساعة (إدارة/موظف→اعتماد/سحب من البصمة، حد شهري وكلي، منع تكرار اليوم) · عمل مقطوع (مراحل مجموعها = الإجمالي، تسليم الموظف بملاحظة/ملف ثم اعتماد أو اعتماد مباشر، طلب تعديل، إلغاء اعتماد). استحقاقات تلقائية hours/milestone في كشف الحساب. نماذج افتراضية مولدة للساعة والمقطوع. routes/hr_contracts_work.py، HcWork.tsx. اختبارات 18 passed، iteration_217.

## 2026-11-30 — مسار مركز النتائج (Workflow)
- routes/rc_workflow.py: status · absence (freeze/unfreeze/publish/unpublish، rc_absence_freeze بلقطة course_profiles) · stage (approve/reopen لـ coursework/first/second/exc، فردي/جماعي مع معاينة) · final-lock (rc_level_locks) · GET /rc/my-absence للطالب.
- services/absence_freeze.py: apply_frozen في _build وفي /reports/absence-summary.
- results_center: stage_block يمنع الرصد بعد اعتماد المرحلة/الإقفال النهائي، تعديل درجة مرصودة يتطلب rc_edit_marks (منح تلقائي لمن لديه rc_enter_*)، publish يتطلب اعتماد الدور الأول، القرارات ممنوعة بعد الإقفال النهائي.
- صلاحيات جديدة: rc_edit_marks, rc_approve_stages, rc_reopen_stages, rc_final_lock, rc_approve_absence, rc_publish_absence.
- الواجهة: RcWorkflow.tsx (شريط 6 خطوات في المركز وكشف الرصد + أزرار مراحل في كشف المقرر).
- وثيقة الطالب: memory/handoffs/STUDENT_APP_ABSENCE_SUMMARY.md. اختبارات 46 passed. iteration_218.
- 2026-11-30 (إعادة تصميم بطلب المستخدم): أُلغيت المربعات الستة. RcStepper: خط سير رفيع في مركز النتائج (6 خطوات + «الخطوة التالية»)، الغياب → صفحة المحصلة بفلاتر مُمررة وتشغيل تلقائي، والبقية → كشف الرصد. RcAbsenceBar داخل صفحة المحصلة (اعتماد/فك/نشر/إيقاف). RcApprovalBar داخل كشف الرصد (اختيار المرحلة، زر اعتماد يتفعّل عند وجود مقررات جاهزة ويتحدّث بعد كل حفظ، فتح، تصدير الدور Excel/PDF، إقفال نهائي، اعتماد ونقل إلى النتائج — نُقل من رأس المركز). كشف الرصد وكشف المقرر بلا تغيير. تصدير الدور: GET /rc/entry-sheet/export?round=&fmt= (services/rc_round_export.py، PDF أفقي بكليشة الكلية unit_faculty_ids أو الافتراضية + أسطر توقيع رئيس القسم/المسجل/العميد). اختبارات 37 passed، iteration_219.
- 2026-11-30 (صفحة واحدة بتبويبات): مركز النتائج = تبويبات متسلسلة ?view=elig|entry|first|second|exc|final (setParams بلا صفحات جديدة) + شريحة «المقررات» للبطاقات/كشف المقرر الفردي. elig: RcEligibility (محصلة الغياب للمستوى + RcAbsenceBar + تصدير). entry: كشف الرصد كما هو + اعتماد السعي فقط. first/second/exc: RcLevelSheet(round) + RcApprovalBar للدور داخله (اعتماد/فتح/تصدير الدرجات) + تصدير النتيجة. final: الإقفال والنقل. backend: /rc/level-sheet(/export)?round= — _lcell/_llabel: الثاني لمن له مقرر دور ثانٍ فقط، التصفية لمن له تصفية فقط، فصل/إعادة بالغياب يظهر في الأول. حُذف زرا «كشف رصد المستوى/كشف الدور الأول» من الرأس. اختبارات 74 passed، iteration_220. مؤجل: تبويب «ملخصات» (فلاتر نجاح/دور/رسوب/يحتاج درجة).
- 2026-12-01: «سجل العمليات» في صفحة النتائج ← «النشر للطلاب» (ResultsPublishPanel): اختيار الكلية/القسم/المستوى ثم نشر كل المسودات غير المنشورة في النطاق دفعة واحدة (GET/POST /api/results/publish-scope، _publish_one مشترك مع نشر الرفعة)، والسجل القديم قابل للطي تحته. كشف المقرر الفردي في مركز النتائج للاطلاع فقط (زر «الرصد من السعي والأدوار»). تبويب الدور الأول = المؤهلون فقط (eligible)، الثاني = in_second، التصفية = in_exc. تلوين رؤوس المقررات في كشوف الأدوار. «تكميلي» ← «دور ثانٍ» في كل النصوص (المفتاح takmili باقٍ). iteration_221.
- 2026-12-01 (تبسيط النشر): أُلغيت لوحة «النشر للطلاب» في صفحة النتائج وعاد زر «سجل العمليات» (السجل فقط). النشر صار من مركز النتائج ← تبويب «الإقفال والنشر»: «نشر للطلاب» (RcPublishModal → POST /rc/publish {publish:true} ينشر مباشرة عبر _publish_one دون مسودة) + «إيقاف/استئناف العرض» (PauseBtn → /results/pauses للقسم) + تنبيه في نافذة النشر إن كان العرض موقوفاً. سبب «النتائج معلّقة» عند المستخدم غالباً: العرض موقوف لقسم التعليم عن بعد. endpoint /results/publish-scope باقٍ بلا واجهة. iteration_222.
- 2026-12-01: كشوف الأدوار: خانة المقرر تُظهر التقدير فقط («هـ» لغير الناجح/المحروم/الراسب/التصفية) والقرار (فصل/إعادة/دور ثان/تصفية/راسب) في عمود النتيجة فقط (cell.att للغياب).
- 2026-12-01: 📊 تبويب «الملخصات» في مركز النتائج (?view=sum): بطاقات الحالات (ناجح/دور ثانٍ/تصفية/راسب/إعادة غياب/فصل غياب/غير مكتمل) كفلاتر + «ينقصه ≤» + بحث + ما ينقص كل مقرر (E.need: آخر دور رُصد). 🧪 مختبر الرأفة: محاكاة على النطاق (درجة مقترحة، أقصى مقررات، فقط لمن تتغير حالته، تعديل المقترح لكل طالب) ← اعتماد كدرجات رأفة في rc_marks.grace.{field} مستقلة عن الدرجة الأصلية (E.compute يطبقها بسقف الخانة) بصلاحية rc_grace وسجل rc_grace وتراجع. routes/rc_summaries.py. الفصل الأكاديمي بالمعدل غير مفعّل (بانتظار القاعدة). iteration_223.
- 2026-12-01: حُذف زر «إيقاف عرض النتائج» ونافذته من صفحة النتائج (بقي في مركز النتائج ← الإقفال والنشر)، وبقي شريط التنبيه «العرض موقوف» مع إرشاد للاستئناف من المركز. بقية الصفحة كما هي.
- 2026-12-02: عقد الإنتاج المرئي: خانة واحدة للبحث والاختيار (TeacherPick مع تطبيع الهمزات/التاء) + GET /api/video-production/teachers يعيد كل معلمي الجامعة النشطين (بصلاحية vp_manage_contracts) بلا تقييد بنطاق المستخدم؛ نطاق العقد نفسه يبقى مقيداً بقسم المقرر.
- 2026-12-02: النشر من مركز النتائج (/rc/publish) صار يرسل للطالب نفس كشف الدور: الحالة = _llabel (ناجح/دور ثانٍ/تصفية/راسب/فصل/إعادة/غير مكتمل) على آخر دور معتمد لكل المقررات (first→second→exc)، والمعدل الفصلي بالنقاط (Σ المرجحة ÷ الوحدات) مع تقديره E.points_letter، فارغ لغير المكتمل. التراكمي لا يُرسل (بطلب المستخدم). «دور ثان» ← «دور ثانٍ» في عمود النتيجة. جُرّب على بيانات مؤقتة: 3.75 = الكشف.
- 2026-12-02: نافذة النشر: لا يُختار إلا مقرر سعيه معتمد ودوره الأول معتمد (first_ok في preview) أو منشور سابقاً؛ الشارات «منشور سابقاً/الدور الأول معتمد/غير معتمد/السعي غير معتمد». المقررات المنشورة سابقاً (قبل مسار الاعتماد) مستثناة من شرط الدور الأول. رسالة «تم النشر: تحدّثت نتيجة n طالب» أو «لا تغييرات جديدة». سبب شكوى المستخدم: النشر فشل 400 لأن 28 مقرراً اختيرت ومعظمها دوره الأول غير معتمد، فبقي التطبيق على النشر القديم (20 من 28).
- 2026-12-02: إصلاح: النشر الجزئي كان يضيف «لم تصدر بعد» لكل مقررات المستوى لكل طالب حتى غير المسجل فيها (مثل «النحو 1 متممة»)؛ صار يضيف فقط المقررات غير المنشورة المسجل فيها الطالب، و«صدرت n من m» تُحسب من مقرراته هو، ومن صدرت كل مقرراته تُحسب حالته ومعدله كاملاً. جُرّب على بيانات مؤقتة.
- 2026-12-02: ✍️ توقيع المدرس الإلكتروني على عقد الإنتاج المرئي: POST /my/contracts/{id}/accept يتطلب {signature: data:image/png;base64, biometric: verified|unavailable, device} — تُحفظ الصورة في vp_signatures والميتا في vp_contracts.teacher_signature (وقت/جهاز/IP/SHA-256 لمضمون العقد/رمز تحقق 10 خانات). PDF العقد يطبع التوقيع + سطر التحقق + تنبيه عند عدم المطابقة. send/recall/restore يُلغي التوقيع. لوحة الإدارة (ContractDetail) تعرض صورة التوقيع والرمز. وثيقة تطبيق المعلم محدّثة (react-native-signature-canvas + expo-local-authentication). لا توجد صفحة توقيع ويب للمعلم في النظام (التوقيع من تطبيق المعلم).
- 2026-12-02: مواصفة توقيعات العقد (من مطوّر تطبيق المعلم): إعدادات الإنتاج المرئي ← «توقيع الطرف الأول وختم الكلية» (POST /video-production/settings/first-party/{signature|stamp} PNG ≤500KB في vp_assets، GET /video-production/assets/{id}). الإرسال/الملحق يلتقط first_party_signature {name,title,signature_image_id,stamp_image_id,signed_at} ويُمنع بدونهما. PDF: sign_table بعمودين حسب الحالة + «عُمِّد بتاريخ» + «بصمة الوثيقة» (16)، وسطور التوقيع المخصصة غير الافتراضية تُطبع تحته. كشف الحساب والسند: fp_block. biometric يقبل success/none.

## 2026-12-03 — توقيع عقود الموظفين إلكترونياً + ملاحق التعديل
- إصلاح لفّ أسطر PDF العربية (vp_pdf._para يقيس على عرض الإطار الفعلي) — كلمة أول السطر لم تعد تنزل منفردة.
- عقود الموظفين: توقيع وختم مستقلان لشؤون الموظفين (إعدادات عقود الموظفين)، لقطة تُحفظ عند الإرسال، شرط للإرسال.
- موافقة الموظف = توقيع بالإصبع (إلزامي) + بصمة الجهاز (WebAuthn على الويب / expo-local-authentication في التطبيق) إن توفرت؛ حفظ الوقت والجهاز وSHA-256 للمضمون.
- ملاحق تعديل للعقود المعمّدة (routes/hr_contracts_sign.py): العقد يبقى سارياً حتى توقيع الملحق وتعميده؛ PDF للملحق؛ سجل الملاحق.
- كشف «له وما عليه» يحمل توقيع المسؤول والختم.
- وثيقة تطبيق الموظف محدثة: memory/handoffs/EMPLOYEE_APP_CONTRACTS.md (+ frontend/public).
- اختبارات: tests/test_hr_contract_sign.py + conftest.py (يضمن أصول الطرف الأول أثناء الاختبار)؛ iteration_224 واجهة 100%.

## 2026-12-03 — استثناءات الأهلية (مركز النتائج)
- صلاحية جديدة rc_override_eligibility. نطاقات: طالب (كل مقرراته في الفصل) · مقرر كامل · مستوى كامل. الأخص يغلب (طالب > مقرر > مستوى).
- يختار صاحب الصلاحية القرار الجديد؛ السبب إلزامي؛ إلغاء ناعم (active=false)؛ لا إضافة/إلغاء بعد اعتماد المحصلة إلا بفكها.
- يُطبَّق داخل absence_engine.course_profiles (services/elig_override.py) فيسري على كشف الأهلية والأدوار والنشر؛ الساعات والنسب لا تُمس؛ الطالب يرى القرار فقط.
- واجهة: RcEligOverrides داخل تبويب الحضور والأهلية + علامة «مستثنى» في الخانة التي تغيّر قرارها. اختبارات: tests/test_rc_elig_overrides.py، iteration_225 (100%).

## 2026-12-03 — تخصيص لائحة الدرجات لقسم أو مستوى
- rc_settings_scoped (_id = "dep|level" أو "dep|*") يخزن البنود المخصّصة فقط؛ النافذ = الكلية ⊕ القسم ⊕ المستوى (بحسب قسم المقرر ومستواه) عبر _course_settings في results_center.
- PUT /rc/settings مع department_id (+level) و custom_keys؛ مسموح دائماً ويُعاد الحساب؛ حارس وحيد: لا تقل درجة السعي/النهائي عن درجات مرصودة. حراس لائحة الكلية القديمة بلا تغيير.
- الواجهة: RcSettingsModal باختيار النطاق ومفاتيح «موروث/مخصّص» وقائمة التخصيصات القائمة. اختبارات tests/test_rc_settings_scoped.py، iteration_226 (100%).

## 2026-12-03 — سند الاستلام بتوقيع المدرس تلقائياً + أسماء ملفات PDF
- تأكيد المدرس للدفعة يحفظ payments.signature_id = توقيع العقد؛ PDF السند يعرض توقيع المستلم + «أكّد الاستلام إلكترونياً» بجانب توقيع المحاسب والختم (vp_pdf._receipt_signs).
- _dl_name: «النوع - الرقم - الاسم - تاريخ التصدير (Asia/Aden).pdf» لعقد/كشف/سند الإنتاج المرئي وعقود الموظفين (عقد/ملحق/كشف/سند)؛ الواجهة تقرأ الاسم من Content-Disposition (vpUi.serverName).
- وثيقتا تطبيق المعلم والموظف محدثتان (memory/handoffs + frontend/public).

## 2026-12-04 — برنامج التصوير (الإنتاج المرئي)
- routes/vp_plan.py: صلاحية vp_manage_plan؛ برنامج لكل عقد (teacher_accepted/issued) بفترات حرة وحصص أسبوعية/مفردة؛ معاينة + منع تعارض (محاضرات المدرس قراءة فقط من lectures، الأستوديو، تصوير آخر للمدرس)؛ الحفظ يُبقي المطابق ويلغي المحذوف وينشئ الجديد (source=plan, confirmed) بترقيم تلقائي وعناوين من lecture_titles.
- المدرس (اختياري): /my/sessions/{id}/details حتى details_done، /ready، الإلغاء الفوري يُشعر المسؤولين، /my/contracts/{id}/lecture-titles، /my/agenda لبطاقة الجدول اليومي.
- الأستوديو: PUT /sessions/{id}/details (+done)، عمود وفلتر «البيانات». تذكير واحد اختياري بعد التصوير (vp_plan_settings.title_reminder، افتراضياً موقوف).
- الواجهة: app/vp-plan.tsx + VpPlanEditor، زر في الإنتاج المرئي والجدول الأسبوعي والقائمة الجانبية. وثيقة تطبيق المعلم محدثة. iteration_227 (100%).

## 2026-12-04 — مدير الأستوديو + المونتاج + سجل الانقطاعات
- المسيرة الافتراضية: filmed → raw (تسليم الخام) → editing → edited؛ ترحيل لمرة واحدة (migrate_vp_pipeline_v2 في startup) فقط إن كانت المحفوظة هي القديمة؛ cloud/published ← edited (legacy_status محفوظ).
- routes/vp_studio_ops.py + صلاحيتان: vp_studio_manager، vp_editor. البيانات الداخلية في vp_session_ops (rec/handoff/review/internal_note) — لا تصل للمدرس.
- صفحات: /vp-studio-manager (لوحة اليوم، الإنجاز، المتأخرات 7 أيام، الإعدادات: الإرجاع 10ث، أسباب الانقطاع، ملاحظات جاهزة)، /vp-recorder?id= (تصوير جارٍ بالضغط + تعديل ±، ملفات متعددة، فرق البداية، يدوي، تسليم للمونتاج)، /vp-editing (استلمت/بدأت/أنجزت/إرجاع، CSV/EDL للعلامات). النقل في المسيرة يدوي.
- ملاحظات للمدرس vp_studio_notes (تنبيه/فنية/شكر، موعد أو عقد، حذف ناعم، seen_at). وثيقة تطبيق المعلم محدثة.

## 2026-12-05 — إخفاء المبالغ في تطبيق المدرس
- خيار المدرس محفوظ في الخادم: `GET/PUT /api/video-production/my/preferences` {show_amounts}، ويرجع أيضاً `prefs` ضمن `my/contracts` (المجموعة vp_teacher_prefs).
- قواعد العرض موثّقة لوكيل تطبيق المدرس في memory/handoffs/TEACHER_APP_VIDEO_PRODUCTION.md (قسم 2026-12-05):
  - المبالغ مخفية مع زر 👁 «عرض»، والتسمية «الحقوق المالية».
  - التقدّم بعدد المحاضرات مع الساعات، والإشعارات تبقى مع المبلغ.
- الإنجاز يُحتسب بالدقائق الفعلية مقابل required_hours، والمحاضرة وحدة تنظيمية فقط.

## 2026-12-07 — صلاحيات الإنتاج المرئي + عزل الأستوديوهات + طيّ العقود المكتملة
- **موظف الأستوديو** (vp_studio فقط) يرى في /video-production:
  - تبويب «مواعيد الأستوديو» فقط؛
  - شريط «تصوير اليوم»، وزر «🎥 تصوير جارٍ» على كل صف وداخل الموعد.
- **الإعدادات:** يعدّلها مسؤول العقود ومدير الأستوديو فقط، و`PUT /settings` يرفض موظف الأستوديو.
- **العزل:** للأستوديو الواحد `staff_ids` (من الإعدادات ← 👥 الموظفون).
  - الموظف المُسنَد يرى أستوديوهاته فقط، ومعها الطلبات التي بلا أستوديو.
  - الموظف غير المُسنَد يرى الكل، والمدير والمونتاج يريان الكل.
- **طيّ العقد المكتمل:** `POST /contracts/{id}/app-collapse` ← يظهر للمدرس بطاقة ملخص في آخر القائمة.
  - تُرفض عند وجود دفعات معلّقة.
  - إعادة فتح العقد تلغي الطيّ.
- **ترحيل المسيرة:** يحوّل أي مسيرة فيها cloud/published، والمواعيد في المراحل المحذوفة تصبح «أُنجز المونتاج» (`legacy_status`).

## 2026-12-08 — قفل التسجيل + إعادة التصوير
- **زر «تصوير جارٍ»:** يظهر لموعد مؤكد لم يُنهَ تصويره فقط (`status=confirmed` و`!rec_ended`).
- **«⏹ إنهاء»:**
  - يطلب تأكيداً، ثم `POST /sessions/{id}/rec/end` يضبط `rec.ended_at` و`session.rec_ended`.
  - بعده يُقفل التسجيل، ويبقى تصحيح السجل متاحاً حتى التسليم للمونتاج.
  - بعد التسليم يصبح السجل للقراءة فقط، إلا إذا أعاده المونتاج (returned).
- **إعادة التصوير:** `POST /sessions/{id}/reshoot` (vp_studio أو vp_studio_manager)، بسبب إلزامي، وبعد التصوير فقط.
  - تُنشئ موعداً جديداً مؤكداً فيه `reshoot_of` / `reshoot_of_ref` / `reshoot_reason`.
  - يُضاف إلى الأصلي `reshoots[]`.
  - الإعادة لا تُحتسب في ساعات العقد ولا في أجزاء المحاضرة.

## 2026-12-09 — إصلاحات البرنامج والعزل والتصفح
- **العزل:** الإسناد لأستوديو يعزل أي مستخدم مهما كانت صلاحياته الأخرى، ما عدا المدير العام ومدير الأستوديو والمونتاج.
- **برنامج التصوير:** موعد البرنامج الذي بدأت مراحله يظهر «منفَّذ» ولا يتعارض مع نفسه. كان هذا التعارض يمنع الحفظ فتضيع الفترات الجديدة.
- **/vp-plan:** قائمة المدرسين صارت منسدلة مع البحث.
- **العقود:** 10 عقود في الصفحة مع تسلسل صفحات، والبحث كما هو.

## 2026-12-09 — مرفقات المدرس على الموعد
- **الملف:** routes/vp_files.py، والتخزين عبر storage_service (Object Storage، ومعه بديل احتياطي في Mongo).
- **الحدود:**
  - ≤10MB للملف؛
  - 5 ملفات + 5 روابط للموعد؛
  - الأنواع: PDF / Word / PowerPoint / Excel / JPG / PNG.
- **مدة السماح:** يضيف ويحذف حتى `materials_delivered`.
- **الإشعار:** يصل لمنشئ العقد ومعتمِده ولموظفي الأستوديو المُسنَدين.
- **في البوابة:** بطاقة «📎 مرفقات المدرس» في تفاصيل الموعد، وعدد المرفقات في جدول الأستوديو.

## 2026-12-10 — صفحة برنامج التصوير الجديدة (/vp-plan)
- **الروزنامة:** روزنامة أسبوعية لكل المدرسين تبدأ بالسبت، مع تنقّل وتصفية بالأستوديو (`GET /plan/week`).
- **اختيار المدرس:** قائمة منسدلة مع بحث، وتعرض محاضراته من الحضور بالرمادي (`GET /contracts/{id}/plan/lectures`).
- **إضافة حصة بضغطة خانة:** أسبوعية تُحفظ في `plan.template`، أو مفردة في فترة «مواعيد مفردة» وتُعتمد فوراً بعد الكشف.
- **التوليد:** «توليد واعتماد» من/إلى يضيف فترة من الحصص الأسبوعية.
  - الكشف قبل التوليد، ولا يُولَّد شيء مع أي اعتراض.
  - التوليد المتداخل لا يكرّر المواعيد (dedupe في _expand).
- **الحذف:**
  - حذف موعد = skip في كل الفترات.
  - حذف حصة أسبوعية = إزالتها من القالب والفترات، فتُلغى مواعيدها القادمة غير المصوَّرة.
- **ما لم يتغيّر:** محرّك الخطة (vp_plan) والاعتذار ومزايا المدرس. VpPlanEditor القديم لم يعد مستخدماً.

## 2026-12-11 — مسيرة المصور التلقائية
- **المسيرة:** طلب حجز ← حجز مؤكد ← تم التصوير ← مرفوع للسحابة / مُسلَّم ← قيد المونتاج ← تم المونتاج. ترحيل v3 يغيّر أسماء الخطوات الافتراضية.
- **صفحة المصور:** أثناء التصوير تظهر أزرار التسجيل فقط. بعد «⏹ إنهاء» تظهر «مهام المصور»:
  - «✓ تم التصوير»: `POST /sessions/{id}/filmed`، والمدة الفعلية = مدة الملفات (`files[].dur`) − الانقطاعات.
  - ثم ☁️ سحابة أو 🤝 مباشر عبر handoff (`mode`)، فتصبح الحالة raw.
- **المونتاج يحدّث المرحلة تلقائياً:** receive/start ← editing، وdone ← edited، وreturn ← filmed.
- **النقل اليدوي** بعد التصوير (advance/back) للمدير العام ومدير الأستوديو فقط.
- **المونتاج:** صفحته تفتح على «⏳ منتظر الاستلام».

## 2026-12-12 — إعدادات الأستوديوهات + فلاتر العقود + كشف الحساب
- **الأستوديوهات:** زر «✕ حذف» لكل أستوديو.
  - يُرفض الحذف إن كان عليه مواعيد نشطة، والبديل إلغاء «يعمل».
  - الاسم الفارغ مرفوض.
- **تبويب العقود بلا مبالغ:** بطاقات الأرقام صارت فلاتر قابلة للنقر، والافتراضي «بانتظار المدرس/التعميد».
- **تبويب «💰 كشف الحساب»:** للمدير العام وvp_payments فقط.
  - يعرض لكل عقد: القيمة والمستحق والمستلم والمعلّق والمتبقي، مع صف إجمالي.
  - تصدير CSV وكشف PDF لكل عقد.

## 2026-12-13 — 📺 شاشة المدرس (توقف/استئناف من أمام الكاميرا)
- **الربط:** المصور يضغط «📺 ربط شاشة المدرس» فيظهر رمز من 6 أرقام (`POST /sessions/{id}/screen`).
  - يكتبه المدرس في `/vp-screen` (بلا تسجيل دخول، ويُحفظ في localStorage).
- **جهاز المصور:** ينشر الحالة كل ثانية عبر `PUT /sessions/{id}/live`، ويستلم منه أمراً واحداً مع `age_ms`.
  - يطبّقه بالإرجاع نفسه (10 ثوانٍ)، ويكتب في السجل `ev.by` = teacher أو remote، مع تنبيه أحمر وصوت.
- **نقاط الشاشة العامة:** `GET /screen/{code}` و`POST /screen/{code}/cmd` (بحد أقصى 5 أوامر معلّقة).
  - الرمز يبطل بإنهاء التسجيل أو بعد 12 ساعة.
- **النافذة العائمة:** Document Picture-in-Picture في Chrome وEdge.
- **الريموت اللاسلكي والدوّاسة:** PageDown/PageUp/الأسهم/B/./Space/Enter تعمل في الشاشة وفي صفحة المصور.

## 2026-12-13 — نموذج «عقد إضافي»
- **ما أُضيف:** نموذج لمرة واحدة بالترحيل hc_seed_extra، بعنوان «عقد إضافي»، اسمه في القائمة «عقد إضافي (راتب شهري)»، ونوعه pay_type=monthly، ونصّه نسخة من بنود عقد العمل الشهري.
- **الفرق بين المصطلحين:** نموذج العقد = نص العقد وبنوده. نوع التعاقد = طريقة احتساب الأجر (شهري / بالساعة / مقطوع).

## 2026-12-13 — تجاوز الطلاب غير المسجلين عند رفع الدرجات بالإكسل
- **في رفع المقرر وكشف رصد المستوى:** الطالب غير المسجّل في المقرر حالته `skipped`، فلا يُعدّ «مرفوضاً» ولا يظهر في قائمة المشاكل، ويظهر عدده فقط.
- **ملاحظة:** اختباران في test_rc_entry_sheet.py (test_save_sync_and_eligibility وtest_import_preview_and_commit) كانا يفشلان قبل هذا التعديل، ويحتاجان مراجعة بيانات الاختبار.

## 2026-12-13 — إجراءات جماعية في صفحتي العقود
- مكوّن مشترك في `frontend/src/components/corr/BulkBar.tsx`، يستدعي مسارات كل عقد الحالية واحداً تلو الآخر، دون أي تعديل في الخلفية.
- **عقود الأساتذة:** إرسال، تعميد، إنهاء، إخفاء أو إظهار في تطبيق المدرس.
- **عقود الموظفين:** إرسال، تعميد.
- يُنفَّذ الإجراء على العقود الصالحة ويُتجاوز الباقي مع ملخص. يُمسح التحديد عند تغيير الفلتر.
- **كشف رصد المستوى بالإكسل:** لون وإطار لكل مقرر، وخانات غير المسجّلين رمادية.

## 2026-12-13 — شاشة المدرس /vp-screen
- يبدأ المدرس التصوير بزر «بدء التصوير»، ولا يظهر الزر إلا وصفحة المصور مفتوحة ومتصلة.
- ينهي التصوير بزر «إنهاء التصوير» بضغطتين للتأكيد، دون نافذة تأكيد على جهاز المصور.
- بعد الإنهاء تبقى الشاشة مربوطة. صفحة المصور للجلسة التالية تعيد استخدام نفس الرمز تلقائياً (`localStorage vp_rec_screen`، ومسار الخلفية `POST /sessions/{sid}/screen {reuse}`)، وزر «رمز جديد» عند الحاجة.
- لا يُنقل الرمز من جلسة فيها تصوير جارٍ ومتصل.

## 2026-12-13 — صفحة المقررات
- البطاقات الأربع صارت شريطاً واحداً مضغوطاً: إجمالي المقررات، إجمالي تسجيلات الطلاب مع توضيح طريقة الحساب، إجمالي المحاضرات.
- «نتائج التصفية» تظهر فوق الجدول عند التصفية فقط.
- شارة «شعبة X» بارزة بجوار اسم المقرر.
- اسم المدرس يظهر كاملاً على سطرين بدل قطعه.

## 2026-12-13 — قرار ما بعد الدور الأول بنسبة الساعات الراسبة (لافتة فقط)
- يشمل من دخل الدور الأول. الساعات الراسبة تشمل المحروم أو الممنوع بالغياب.
- أكثر من `r1_repeat_pct` (افتراضياً 50) = إعادة، وأكثر من `r1_dismiss_pct` (افتراضياً 75) = فصل، وما دون ذلك دور ثانٍ.
- النسبتان في إعدادات لائحة الدرجات، وتقبلان التخصيص بالقسم أو المستوى.
- تظهر في كشف المستوى بكل أدواره وفي التصدير. لا تغيّر النتائج ولا المعدل.
- تُخفى اللافتة إذا كان قرار الغياب أشد أو مساوياً.
- الاختبارات: `tests/test_rc_r1_decision.py` و`tests/test_rc_r1_level_api.py`.

## 2026-12-13 — كشف المستوى: نتائج سابقة، مقررات مستثناة، تصدير الملخصات
- **النتائج السابقة:** مجموعة `rc_prior_results`. السعي والامتحان لطالب غير مسجّل في المقرر هذا الفصل ونجح فيه سابقاً. تُحسب في ساعات ومعدل الفصل وقرار ما بعد الدور الأول وبيان الاعتماد، وتظهر بعلامة «س».
  - الإدخال من خانة الكشف أو برفع Excel مع نموذج جاهز.
  - المسارات: `/api/rc/prior-results` (GET، PUT، DELETE)، و`/import`، و`/template`.
- **المقررات المستثناة:** مجموعة `rc_level_excluded`، والمسار `/api/rc/level-excluded`.
  - تُستبعد عبر `_collect(with_excluded=False)` من كل الأدوار والمعدل والملخصات والاعتماد والمراحل.
  - كشف رصد المستوى ما زال يتضمنها.
- **تصدير الملخصات:** المسار `/api/rc/summaries/export` بصيغتي xlsx وpdf، حسب الحالات المحددة وحد النقص والبحث.
- **الاختبارات:** `tests/test_rc_level_extras.py`.

## 2026-12-13 — متابعات مركز النتائج
- **تصدير الملخصات حسب المقرر:** المعامل `group=course`، قسم لكل مقرر.
- **البحث التلقائي عن النتائج السابقة:** `POST /rc/prior-results/auto`، يبحث في الفصول السابقة المعتمدة والمنشورة التي تبدأ قبل الفصل الحالي.
  - المطابقة بمقرر الخطة أو الرمز أو الاسم، والنجاح محسوب من `rc_marks`.
  - لا يستبدل الموجود، ويعرضه بحالة «مُدخلة سابقاً».
- **قائمة النتائج السابقة المدخلة:** `GET /rc/prior-results/export` بصيغتي PDF وxlsx، مع من أدخلها وتاريخ الإدخال.
- **ملاحظة المقررات المستثناة:** تظهر أسفل تصدير كشف المستوى (xlsx وpdf) وفي الواجهة.
- **الاختبارات:** `tests/test_rc_level_extras2.py`.
- 2026-12-13: تقرير المجلس للطباعة (`/rc/summaries/export?group=council&fmt=pdf`) فيه ملخص الحالات، ومن ينقصه درجات حسب المقرر، ومساحة لقرار المجلس، وتوقيعات مقرر اللجنة ورئيس القسم وعميد الكلية. يلتزم بفلاتر الملخصات.
- 2026-12-13: قرار ما بعد الدور الأول (فصل أو إعادة) صار يظهر في عمودي المعدل الفصلي والتراكمي بدل شارة الاسم. الناجح تظهر درجاته.
- 2026-12-13: إدخال النتائج السابقة انتقل إلى كشف رصد السعي والأدوار (`RcEntrySheet`): خانة «+ سابق» وزر «النتائج السابقة»، لمن لديه صلاحية `rc_approve`.
  - في كشف المستوى تبقى علامة «س» للعرض فقط.
  - شعب المقرر الواحد تُطابق بـ `_norm` من `rc_level_entry`، وتُحفظ نتيجة سابقة واحدة على أول شعبة.
  - لا تظهر خانة «+ سابق» للمقرر المستثنى.
- 2026-12-13: تقرير النصاب: الساعات الافتراضية = عدد أسابيع الفترة × ساعات المقرر الأسبوعية، بلا أي خصم: لا إجازة تحضير، ولا غياب بعذر، ولا إلغاء من الكلية، ولا حالة «لا محاضرات».
  - الملاحظات تبقى للعلم فقط. حُدّث شرح الكشف في الواجهة وفي PDF.
- 2026-12-13: كشف المستوى (كل الأدوار): بحث بالاسم أو رقم القيد مع تطبيع الحروف العربية، وعمود «رقم القيد»، وإضافة رقم القيد في صفوف مختبر الرأفة.
- 2026-12-13: إصلاح: رسالة «الطالب ليس من طلاب هذا المستوى» عند إدخال نتيجة سابقة لطالب محروم في كل مقرراته. التحقق صار يستخدم كل طلاب المستوى (`_level_sheet(all_students=True)`). الاختبار: `tests/test_rc_prior_deprived_student.py`.
- 2026-12-13: خطاب الساعات الإضافية: يُحفظ لكل أستاذ `course_ids` و`courses`. لا يُعد تكراراً إذا كانت مقررات الخطاب السابق مختلفة. خيار جديد `ignore_previous` للخطابات القديمة التي لم تُحفظ فيها المقررات (إدراج دون وسم).
- 2026-12-13: كشف الساعات الإضافية: إشارة لكل مقرر: «مشمول في خطاب N»، أو «جديد — غير مشمول»، أو «تعليمه كمرفوع؟» للخطابات القديمة التي لم تُحفظ فيها المقررات. للعلم فقط، ولا تغيّر الاحتساب.
  - تعليم مقررات الخطاب القديم: `PUT /reports/teacher-workload/raised-courses`، ممنوع على المدرس.
  - رفع الخطاب صار يحترم فلتر مقررات الأستاذ (`course_ids`). الفلتر جزء من مفتاح الفترة وحالة الخطاب.
  - `linked_report` صار يحفظ `teacher_id` و`hide_empty` و`course_ids` لإعادة بناء الجدول.
- 2026-12-13: كشف النصاب مع اختيار مقررات محددة للأستاذ: يبقى النصاب = النصاب الأسبوعي × الأسابيع، وتُحسب المقررات المختارة فقط. التقرير المجمّع (`build_custom_workload_report`) يبقى بنصاب المقررات المختارة عبر `selected_quota=True`.
- 2026-12-13: إصلاح: استثناء الأهلية «دور أول» لم يكن يفتح رصد الدور الأول للطالب المرشح أو المحروم، لأن الشرط في `rc_engine.compute` كان يفحص حالة الحضور رغم وجود الاستثناء. صار الاستثناء يغلب حالة الحضور. الاختبار: `tests/test_rc_override_opens_first.py`.
- 2026-12-14: خيار «احتساب غير المرصود صفراً» في إعدادات لائحة الدرجات (`blank_as_zero`، مطفأ افتراضياً، يقبل التخصيص بالقسم أو المستوى).
  - في كشف المستوى وتصديره فقط (`_level_sheet` + `_zeroed`): خانة الطالب الفارغة في مقرر مرصود لغيره تُحسب صفراً بعلامة «ص» وتصدر الحالة وقرار ما بعد الدور الأول.
  - المقرر الذي لا درجات فيه لأي طالب يبقى «غير مكتمل»، ويُذكر اسمه في الكشف (`pending_courses`) وفي ملاحظة التصدير.
  - لا يغيّر `rc_marks` ولا الاعتماد/النشر ولا الملخصات (ما زالت تعرض «غير مكتمل»).
  - الاختبار: `tests/test_rc_blank_as_zero.py`. تشغيل الاختبارات يحتاج `MONGO_URL`/`DB_NAME`/`REACT_APP_BACKEND_URL` في البيئة.
  - لم يُفحص بعد: شكل الواجهة (زر الإعداد، علامة «ص»، سطر المقررات الناقصة) بلقطة شاشة.
  - معلّق: تشخيص اختلاف 28/22/21 والمقرر المكرر على البيانات الحقيقية (لا وصول لقاعدة النشر).
- 2026-12-14 (تعديل): قاعدة `blank_as_zero` صارت بحسب الطالب لا المقرر: من رُصدت له درجة في خانة (مثلاً الدور الأول) في أي مقرر، تُحسب خاناته الفارغة من نفس النوع في بقية المقررات صفراً (السعي يتبع الدور الأول). من لم تُرصد له أي درجة يبقى «غير مكتمل».
  - تنبيه `unmarked_zero_courses`: مقررات لم يُرصد امتحانها لأي طالب واحتُسبت صفراً (احتمال مقرر مكرر).
  - إعدادات اللائحة: استُبدل «موروث/مخصّص» بـ«كما في الكلية/كما في القسم» و«خاص بهذا النطاق».
  - لم تُفحص الواجهة بلقطة شاشة.
- 2026-12-15: حجب نتيجة الوافد المتعثر في رسوم التغذية (الجزء الأكاديمي فقط؛ حساب المتعثرين والإرسال في نظام الوافدين خارج هذا المشروع).
  - `routes/result_blocks.py`: `POST /api/internal/result-blocks/sync` (Bearer `RESULT_BLOCKS_SECRET`، `{reason:"feeding_arrears", student_ids:[أرقام القيد], confirm_empty?}`) قائمة كاملة replace، و`GET /api/internal/result-blocks/config` يعيد `months` و`enabled` لنظام الوافدين.
  - حماية: القائمة الفارغة تُرفض (400) إلا مع `confirm_empty=true`؛ قائمة لا يطابق منها أي رقم قيد تُرفض؛ غير المطابق يُعاد في `unmatched` ويُعرض في اللوحة.
  - التخزين بلا حذف: `result_blocks` (active/lifted_at)، `result_block_exempt` (استثناء يدوي منفصل لا تمسه المزامنة)، `result_block_settings`، `result_block_syncs` (سجل).
  - `/students/me/results` و`/students/me/grades` تعيدان `paused:true` برسالة الحجب؛ إيقاف الكلية/القسم العام له الأولوية. إشعار نشر النتيجة لا يُمنع (قرار المستخدم).
  - الإدارة: `GET /results/blocks`، `PUT /results/blocks/settings` (تفعيل، أشهر، رسالة مع `{n}`)، `POST /results/blocks/exempt`. الواجهة: زر «حجب متأخرات التغذية» في صفحة النتائج (`ResultBlocksPanel`)، مع تنبيه تأخر المزامنة فوق 36 ساعة.
  - الاختبار: `tests/test_result_blocks.py` (المزامنة اختُبرت باستدعاء الدالة مباشرة لأن `RESULT_BLOCKS_SECRET` لم يُضبط بعد؛ عبر HTTP اختُبر الرفض فقط).
  - 2026-12-15: ضُبط `RESULT_BLOCKS_SECRET` واختُبرت المزامنة كاملة عبر HTTP (حجب، رفض الفارغة، رفع الحجب). المتبقي: تنفيذ الجزء الخاص بنظام الوافدين عندهم، والنشر.
- 2026-12-15 (إعادة بناء حجب النتائج — يلغي وصف البند السابق حيث تعارض):
  - صفحة جديدة `/result-blocks` «حجب النتائج» (تبويب في شريط مركز النتائج `ResultsNav`)؛ أُزيل زر النافذة من صفحة النتائج. المكوّنات: `ResultBlocksPanel` و`ResultBlocksSettings`.
  - المزامنة: `POST /api/internal/result-blocks/sync` بجسم `{reason, students:[{student_id (رقم القيد), arrears_months, arrears_amount?}], confirm_empty?}` — كل الوافدين مع أشهر المتأخرات، استبدال كامل. قرار الحجب هنا: `arrears_months >= months`.
  - سجل واحد لكل طالب في `result_blocks`: `in_feed`, `arrears_months`, `manual` (حجب الإدارة), `lifted` (رفع الإدارة، يصمد أمام المزامنة). `result_block_exempt` لم يعد مستخدماً.
  - `POST /results/blocks/action {action: block|lift|auto, student_db_ids}` فردي وجماعي بلا سبب إلزامي؛ حجب طالب محجوب من الوافدين لا يكرره بل يعلّمه «مطلوب من الإدارة أيضاً»؛ رفع الحجب عن طالب من الموقع فقط يخرجه من القائمة.
  - `GET /results/blocks` بفلاتر (q, state, source, status الحالة الأكاديمية, months_min) وترقيم؛ `GET /results/blocks/search` للبحث وإضافة طالب.
  - الإعدادات: `enabled`, `sync_enabled` (إيقاف/تشغيل المزامنة يدوياً؛ المزامنة الموقوفة ترد `applied:false`), `months`, `message`, `manual_message`.
  - المفتاح: `POST /results/blocks/key/rotate` (مدير النظام فقط) يولّد مفتاحاً يُعرض مرة واحدة وتُحفظ بصمته؛ يحل محل `RESULT_BLOCKS_SECRET` الذي يبقى مستخدماً ما لم يُولَّد مفتاح من الموقع.
  - وثيقة مطوّر الوافدين: `/app/memory/WAFIDEEN_SYNC_SPEC.md`.
  - الاختبار: `tests/test_result_blocks.py` (9) عبر HTTP كاملة + تجربة الواجهة (بحث، حجب، رفع جماعي). لم تُجرَّب من الواجهة: توليد المفتاح، الفلاتر، حفظ الإعدادات.
- 2026-12-15 (عكس اتجاه ربط حجب النتائج — يلغي ما سبق عن نقطة الاستقبال والمفتاح المولَّد):
  - زر «مزامنة متأخرات التغذية» في `/result-blocks` ← `POST /api/results/blocks/sync` (manage_results على مستوى الجامعة) يجلب `GET WAFIDEEN_FEEDING_URL` بـ Bearer `WAFIDEEN_FEEDING_KEY` ويطبّق استبدالاً كاملاً. الفشل/القائمة الفارغة/عدم المطابقة: لا تغيير، والخطأ يُعرض (برمز 400 لأن 502 يستبدله الوسيط بصفحة HTML).
  - أُزيلت: `/internal/result-blocks/sync` و`/config`، توليد المفتاح من الموقع، زر إيقاف المزامنة، `arrears_amount`. `RESULT_BLOCKS_SECRET` لم يعد مستخدماً.
  - الاختبار: `tests/test_result_blocks.py` (8، برد وافدين مُحاكى داخل العملية). اتصال حقيقي من المعاينة وصل لنظام الوافدين وردّ 503 (لا مفتاح مضبوط عندهم) — لم تُختبر مزامنة حقيقية ناجحة بعد، ولم يُتحقق أن «الرقم الجامعي» عندهم = رقم القيد عندنا.
- 2026-12-15: مفتاح مزامنة الوافدين يُدخل من صفحة «حجب النتائج» ← الإعدادات (`PUT /api/results/blocks/key`، role=admin فقط)، يُحفظ في `result_block_settings.feed_key` ولا يُعاد عرضه؛ له الأولوية على `WAFIDEEN_FEEDING_KEY` في البيئة. اختُبر بالخادم (9) ومن الشاشة (حفظ ثم مزامنة ← رد الوافدين 503 لا مفتاح عندهم). المفتاح يُخزَّن نصاً في قاعدة البيانات (غير مشفّر).
- 2026-12-15: إصلاح: رسالة «المفتاح غير مُدخل» كانت تظهر على الموقع الحقيقي رغم إدخال المفتاح لأن `WAFIDEEN_FEEDING_URL` غير موجود في بيئة النشر؛ صار الرابط ثابتاً في الكود (`FEED_URL`) ومتغير البيئة اختيارياً. السبب مرجّح لا مثبت من سجلات الإنتاج.
- 2026-12-15: رابط الوافدين يُدخله مدير النظام من الإعدادات (`PUT /results/blocks/key {url}` ← `feed_url`)، وله الأولوية على البيئة والثابت. اختُبر بالخادم (9)؛ لم يُجرَّب حقل الرابط من الشاشة.
- 2026-12-15: إشعار مسبق يدوي: زر «إشعار المحدد» في حجب النتائج (`POST /results/blocks/notify`) يرسل نص `notify_message` (قابل للتعديل في الإعدادات) لمن يُحدَّد؛ يتجاوز المحجوب من الإدارة ومن بلا حساب؛ يسجّل `notified_at/notified_count`. اختُبر بالخادم (10): إشعار داخل التطبيق يُنشأ؛ التنبيه الفوري على الجهاز (push) لم يُختبر، والزر لم يُجرَّب من الشاشة.
- 2026-12-15: الخريج (`students.status == graduated` عندنا) لا يُحجب بمتأخرات التغذية (حالة exempt «خريج — لا يُحجب»)؛ حجب الإدارة اليدوي يبقى سارياً عليه. «خريج مقيم» حالة في نظام الوافدين لا تصلنا — يُعفى فقط إن كانت حالته عندنا خريج. اختبار الخادم (11).
- 2026-12-16: كشف رصد السعي والأدوار:
  - استيراد Excel يكتب فوق الدرجة المختلفة (يحتاج rc_edit_marks) بعد معاينة قائمة الاختلافات `diffs` (فارغة←جديد، قديم←جديد) وتأكيد؛ الخانات الفارغة في الملف لا تمسح. `stats.exists` استُبدل بـ `stats.changed`. المعاينة صارت تفحص اعتماد المرحلة وتغيّر الأهلية عند تعديل السعي.
  - «مسح الكل»: `GET/POST /rc/entry-sheet/wipe` (تأكيد بكتابة «مسح») و`POST /rc/entry-sheet/wipe/{id}/undo`؛ سجل `rc_level_wipes`؛ المعتمد/المقفل لا يُمسح؛ التراجع يتخطى ما رُصد بعد المسح.
  - الاختبار: `tests/test_rc_import_overwrite_wipe.py` (3). الواجهة (نافذة المسح وقائمة الاختلافات) لم تُجرَّب من الشاشة. `tests/test_rc_entry_sheet.py::test_import_preview_and_commit` القديم يتوقع `exists` ويعتمد بيانات ثابتة — ما زال فاشلاً.
  - سبب عدم كتابة درجات الأدوار في بلاغ المستخدم لم يُثبت على بياناته (مرجّح: درجة مرصودة سابقاً لا تُستبدل، أو طالب غير مؤهل/سعيه غير مرصود).
- 2026-12-16: نطاق شؤون الموظفين الافتراضي لمن لم يُضبط له `hr_scope` صار «وحدته وما تبعها» بدل «كل الجامعة» (`hr_scope_units(unset="MY_UNIT")`). العزل خارج شؤون الموظفين (خطابات، سندات، لوحة الإدارة عبر `hr_scope_faculty_ids`) بقي على الافتراضي القديم (بلا قيد) لأن تغييره أخفى خطابات العمداء. 14 اختباراً في test_hr_phase3/test_real_enforcement كانت فاشلة قبل التغيير وبعده بلا فرق.
- 2026-12-16: إصلاح استيراد كشف الرصد: ملف المستخدم ترويسته مقسومة على صفين («دور» ثم «أول/ثان/تصفية») فكانت أعمدة الأدوار لا تُقرأ إطلاقاً (السبب الحقيقي لـ«لا يكتب درجات الأدوار»). `_parse` يدمج الصفين الآن؛ تحقق على ملف المستخدم نفسه: 32 عموداً (8 مقررات × 4). لم يُختبر الحفظ الفعلي لهذا الملف لأن طلابه غير موجودين في المعاينة.
- 2026-12-16: `blank_as_zero` يشمل كشف الرصد: الطالب المؤهل للدور الأول الذي لم تُرصد درجته فيه (وله دور أول مرصود في مقرر آخر بالمستوى) تُفتح له خانة الدور الثاني (`z2`)، وعند رصدها يُحفظ `first_exam=0` فعلياً في rc_marks بسجل via=auto_zero ضمن نفس العملية (`zero_first_ids`, `zero_second_ok` في results_center). يعمل في الرصد اليدوي واستيراد Excel. اختبار الخادم (6 في test_rc_blank_as_zero + 71 مجاورة). الواجهة لم تُجرَّب؛ خانات الطالب في المقررات الأخرى تُفتح بعد إعادة تحميل الكشف.
- 2026-12-16: إعدادات عقود الموظفين معزولة بالجهة: `hr_contract_settings` صار وثيقة لكل وحدة تنظيمية (`_id` = معرّف الوحدة) بجانب «main» العامة.
  - `GET/PUT /hr/contracts/settings?unit_id=` و`POST /settings/first-party/{kind}?unit_id=`: المقيَّد النطاق يضبط وحدات نطاقه فقط (الافتراضي رأس نطاقه، ولا يرى ولا يعدّل العامة)؛ النطاق الكامل يضبط العامة أو أي وحدة.
  - العقد يأخذ إعدادات أقرب وحدة (وحدة الموظف أو أحد آبائها) لها إعدادات خاصة، وإلا العامة (`owner_of_emp`, `_settings_c`) — في لقطة التوقيع عند الإرسال، PDF العقد/الملحق/كشف الحساب/السند، والتعبئة المسبقة.
  - الجهة بلا إعدادات خاصة تبقى على إعدادات الأعلى إلى أن تحفظ أو ترفع توقيعاً؛ بعدها يلزمها ممثلها وتوقيعها وختمها قبل الإرسال.
  - لم يُعزل: نماذج العقود (مشتركة)، وقائمة الكليشات. الاختبار: `tests/test_hr_contract_settings_scope.py` (4) + 20 اختبار عقود سابق؛ الواجهة: فُتح تبويب الإعدادات واختيرت جهة (مدير النظام فقط). لم يُختبر إرسال عقد فعلي بتوقيع جهة فرعية.
- 2026-12-16: تقرير النصاب (`teacher_overtime.compute_workload`):
  - محاضرات المقرر المسندة لسجل مدرس قديم/محذوف/غير نشط تُحسب لمدرس المقرر الحالي؛ تُستبعد فقط المسندة لمدرس آخر نشط أو ضمن التقرير (`_other_teachers`). سبب بلاغ سعيد البطاطي (إنتاج: 11 س حُسبت 7) — مرجّح من قراءة الإنتاج عبر API، حقل teacher_id لم يُقرأ مباشرة.
  - ساعات الإجازة الرسمية لم تعد تُضاف للمنفَّذ (`holiday_hours` = 0 في المخرجات؛ ملاحظة «إجازة رسمية X س غير محتسبة»). لا تُخصم من الافتراضية. إجازة التحضير (prep) لم تُمس.
  - الاختبار: `tests/test_workload_orphan_lectures_holiday.py` (3)؛ حُدّث توقعان قديمان للإجازة. `test_iter199_scope_notifications_workload` فاشل لأسباب صلاحيات إشعارات لا علاقة لها.
- 2026-12-16: الإنابة/التبادل = محاضرة فردية لا تحويل مقرر:
  - تقرير النصاب: مقرر يظهر عند المنيب فقط بسبب محاضرات `swap_id` يُعلَّم `cover: true` — افتراضي 0، نقص 0، ساعات أسبوعية 0، ولا يؤثر على بداية محاضراته؛ تُحسب ساعاته المنفَّذة فقط بملاحظة «إنابة/تبادل عن …». صاحب المقرر يبقى المقرر عنده كاملاً.
  - حالة العملية بعد الموعد بحسب التحضير: executed / partial / not_executed (تُعاد تسويتها عند كل عرض للقائمة، فتُصحَّح السجلات القديمة «منفَّذ» تلقائياً). الواجهة: شارتان وفلتر «غير المنفّذة».
  - التبادل بين أسبوعين: أُزيل شرط الأسبوع نفسه؛ الحد 21 يوماً بين المحاضرتين (`SWAP_SPAN_DAYS`)، وقائمة المرشحين توسّعت لنفس المدى. لم يُختبر إنشاء تبادل عابر للأسابيع عبر API.
  - الاختبار: `tests/test_workload_orphan_lectures_holiday.py` (5). `tests/test_lecture_swaps_flow.py` يفشل عند `/lecture-swaps/teachers` لرئيس القسم (صلاحية — قبل هذا التعديل ولم يُمس ذلك المسار).
- 2026-12-16: قالب تعبئة التراكمي السابق: `GET /rc/prev-totals/template` (رقم القيد، الاسم، النقاط، الوحدات — معبأ بما رُفع سابقاً) وزر «تنزيل قالب التعبئة» في نافذة الرفع؛ الاستيراد يتعرف على عمود الاسم ويتجاوز السطور غير المعبأة، والملف القديم بثلاثة أعمدة ما زال مقبولاً. اختبار: tests/test_rc_prev_totals_template.py (2). الزر لم يُجرَّب من الشاشة.
- 2026-12-16: تمييز بصري في كشوف مركز النتائج (RcLevelSheet للأدوار الثلاثة + RcEntrySheet): خط سفلي أوضح لكل طالب، تظليل متناوب أقوى (#f1f5fa)، فاصل عمودي 2px بين المقررات، وتظليل أصفر للصف عند مرور المؤشر (`tr.rcz:hover`). عرض فقط، لا تغيير في البيانات ولا التصدير. جُرّب بلقطة شاشة على بيانات اختبار.
- 2026-12-16: حجب النتائج: فلاتر الكلية/القسم/المستوى (`options` من الطلاب الموجودين في القائمة) و«تحديد الكل» عبر كل الصفحات (`ids_only`)؛ التحديد يبقى عند تقليب الصفحات. اختبار الخادم (13)؛ لم تُجرَّب من الشاشة.
- 2026-12-16: كشوف نتائج المستوى (الأول/الثاني/التصفية) وتصديرها: شُعب المقرر الواحد تُدمج في عمود واحد (`merge_sections` عند نقطتي العرض والتصدير فقط؛ الحساب الداخلي و`rc_level_extras` بلا تغيير). لا دمج عند تسجيل مزدوج أو اختلاف الساعات. تحقق على رد الإنتاج (الشريعة م2): 18→6 عموداً بلا فقد خانات. هذا أيضاً تفسير بلاغ 28/22/21 السابق (شُعب لا مقررات مكررة) — مرجّح لذلك المستوى.

## ديسمبر 2026 — مركز النتائج (تحديثات)
- دمج شُعب المقرر: بطاقة/كشف/اعتماد واحد للمقرر في مركز النتائج فقط (`_siblings`, `merge_sheets`, `merge_by_name` في results_center.py · rc_workflow.py). الشُعب لا تُمس في التحضير والحضور.
- كشوف الأدوار: بطاقات فلترة بالحالة + تحديد طلاب + تصدير المحدد/المعروض (POST `/rc/level-sheet/export`, `/rc/entry-sheet/export` مع `student_ids`).
- فصل «النشر» عن «الإقفال» كخطوتين (تبويبا `publish` و`final`).
- درجات سابقة لغير المسجّلين تُرصد مباشرة في كشف السعي والأدوار ومن Excel (`PUT /rc/prior-results/cell`)، وتُمسح/تُسترجع مع «مسح الكل».
- اختيار الفصل: يتذكر آخر فصل (localStorage `rc_semester_id`) + شريط تنبيه لغير الفصل الحالي. منع أرشفة فصل لم يكتمل نشر نتائجه.
- إدارة المستخدمين: نطاق إداري إضافي (وحدات) مع النطاق الأكاديمي.

## ديسمبر 2026 — اجتماعات ومجالس الجامعة (المرحلتان 1 و2 منجزتان)
- المسار `/meetings` · الخادم: `routes/meetings.py` (المجالس), `routes/meeting_sessions.py` (الجلسات), `services/meeting_pdf.py` · المجموعات: `councils`, `council_sessions` · الصلاحية: `manage_councils`.
- العزل: كل مجلس مغلق؛ المحتوى لأعضائه المرتبطين بحساب فقط (حتى مدير النظام إن لم يكن عضواً). صاحب `manage_councils` يعرّف المجلس وأعضاءه ضمن نطاقه فقط؛ مستوى الجامعة/الأمناء لمدير النظام.
- الجلسة: draft → invited → held → pending_sign → approved. نصاب آلي، جدول أعمال، مداولات نص حر، قرار وتصويت وتحفظات، ترقيم قرارات سنوي، مرفقات، توقيع ورقي (رفع نسخة) أو إلكتروني للرئيس وأمين السر، تصديق المحضر السابق، ترحيل البنود المؤجلة، PDF بكليشة الجهة.
- مجلس الكلية القديم (`/faculty-board`) لم يُمس.
- المرحلة 3 منجزة (`routes/meeting_followup.py`, `CouncilFollowup.tsx`, مجموعة `council_referrals`): سجل القرارات وحالة التنفيذ والمتأخر، مستخرج قرار PDF، الإحالة لمجلس أعلى (عنوان+نص القرار+مرفقات البند فقط) وإدراجها/الاعتذار، دعوة الأعضاء بإشعار داخل النظام عند «توجيه الدعوة» مع إعادة الإرسال.
- منجز أيضاً: ملحق المحضر (`POST /meetings/sessions/{id}/addenda` للرئيس فقط، غير قابل للحذف، يمنع إلغاء الاعتماد)، لوحة «مجالسي» (`GET /meetings/my-summary`, `MeetingsSummary.tsx` في الرئيسية وصفحة المجالس)، ربط اختياري لجلسة مجلس الكلية القديم بجلسة حقيقية (`council_session_id` في `faculty_board_sessions`, `GET /meetings/my-sessions`).
- المتبقي: دعوة بالبريد الإلكتروني، بحث شامل عبر مجالسي، بطاقة مجالسي في واجهة المدرس.
- تنبيه: /app/backend مستودع git متداخل قديم — انظر LEARNINGS.md.
- اختبارات: `backend/tests/test_meetings_councils.py`, `test_meetings_isolation.py` · تقرير: `/app/test_reports/iteration_246.json`.
- صلاحيتان جديدتان (ديسمبر 2026): `manage_result_blocks` (صفحة الحجب فقط؛ غير المربوط بكلية/قسم = الجامعة كلها في الحجب فقط — `_user_scope` في result_blocks.py) و`manage_university_councils` (تعريف مجالس مستوى الجامعة: الأمناء/الجامعة/لجانها). اختبار: `tests/test_perm_blocks_and_top_councils.py`.
- دخول المدرس للويب (ديسمبر 2026): مسموح فقط إن كان رئيس/نائب/أمين سر مجلس (`routes/auth.py`)، ومحصور في `/meetings` (حارس في `app/_layout.tsx` + `(tabs)/_layout.tsx` + `login.tsx`). الأعضاء العاديون: تطبيق فقط. المتبقي: شاشة المجالس (اطلاع + توقيع) في `teacher-app`.
- استثناء مقرر = استثناء كل شُعبه (`excluded_ids` في results_center.py، `_groups` في rc_level_extras.py).

## 2026-12-19 — المجالس: دخول المدرس المحرر + الهجري + الدعوة + الذكاء
- المدرس رئيس/نائب/أمين سر مجلس يدخل الويب لصفحة /meetings فقط (tests/test_meetings_teacher_web.py).
- التاريخ الهجري (أم القرى) تلقائياً في محضر PDF، مستخرج القرار، الدعوة، وشاشة الجلسة (`hdate` في services/meeting_pdf.py، `hijri` في mtUi.tsx).
- منتقي تاريخ/وقت `PickField` بدل الإدخال النصي (الجلسة، جلسة جديدة، موعد التنفيذ).
- «بيانات الجلسة»: قسم بنود جدول الأعمال `AgendaDraft` + نافذة الدعوة `InviteModal` (نص قابل للتعديل، إرسال للحسابات، واتساب، بريد، نسخ) — SessionInvite.tsx؛ GET /meetings/sessions/{id}/invite-text، و`invite_text` يُحفظ على الجلسة.
- «جدول الأعمال»: بنود مطوية (accordion) + مساعد صياغة `AiAssist` كمقترح يُعتمد/يُرفض — POST /meetings/sessions/{id}/ai (claude-sonnet-5-5 عبر EMERGENT_LLM_KEY).
- اختبار: iteration_247 (12/12 backend + واجهة). tests/test_meetings_invite_ai.py.
- مؤجل: (ج) اطلاع/توقيع الأعضاء في تطبيق المدرس.
- 2026-12-19: إعادة النظر في قرار سابق: تحت بند التصديق «بنود المحضر السابق» (GET /meetings/sessions/{id}/prev-items) → «تصويب في المحضر» (يضاف لتعديلات التصديق) أو «إعادة طرح البند» (بند مستقل `reopens` + `reopen_effect` confirm/amend/revoke). عند الاعتماد يُسجَّل `superseded` على القرار القديم (يُزال عند إلغاء الاعتماد)، والمعدَّل/الملغى يخرج من المتأخرات. tests/test_meetings_reopen.py.
- 2026-12-19: عقود الموظفين: سند الاستلام يحمل توقيع الموظف المعتمد في العقد تلقائياً عند التأكيد (`signature_id`، والسندات القديمة عبر توقيع العقد) + توقيع/ختم الطرف الأول. الدفعة تُربط بفترة (شهر/مرحلة) بسقف المستحق عنها، والفترة قابلة للمسح للصرف دون ربط. `_periods`/`_summary` في hr_contracts.py، ملخص وجدول فترات في HcLedger، تبويب «المستلم والمدفوع» (HcPayReport) + GET /hr/contracts/payments-report (fmt=xlsx). اختبار: tests/test_hr_contracts.py::test_periods_and_signed_receipt (تشغيل: PYTHONPATH=tests مع REACT_APP_BACKEND_URL).
- 2026-12-19: حجب النتائج: الصفحة تفتح على «محجوب»، مسميات الحالات عربية؛ رسالة الحجب للطالب تظهر فقط إذا وُجدت له نتيجة منشورة تُحجب (student_results.py).
- 2026-12-19: مرشد الأحقاف: متاح افتراضياً لكل مستخدمي الويب (إعداد all_web_users، مفتاح في assistant-settings)؛ أدوات قراءة جديدة student_overview/search_teachers/teacher_overview/find_lectures مع روابط فتح مباشرة، والأدوات تُتاح بالصلاحية أيضاً (perms) لا بالدور فقط؛ assistant_screens.json زامن 18 شاشة ناقصة (meetings بشرط العضوية)؛ قاعدة المعرفة أُعيد بناؤها (79 بطاقة جديدة/محدّثة) عبر tools.build_assistant_knowledge.
- 2026-12-20: المقررات: إصلاح سباق الطلبات (كان طلب «كل الفصول» قبل معرفة الفصل النشط يصل متأخراً ويغلب) — baseReady + عدّاد طلبات في (tabs)/courses.tsx. صياغة المجالس بالذكاء تستخدم مفتاح/مزوّد إعدادات المرشد.
- 2026-12-20: 🗓️ الجدول الأسبوعي تابع للفصل (services/schedule_scope.py): حصر مركزي على مجموعة weekly_schedule (ScopedDatabase/ScopedSchedule مثبّت في server.py) — كل قراءة عامة تُحصر في فصل السياق (النشط افتراضياً، أو ترويسة X-Schedule-Semester)، والاستعلام بـ _id/course_id/semester_id لا يُمس، والخانات بلا فصل تظهر في كل الفصول. الخانة تُختم بفصل مقررها عند الإدراج + backfill عند الإقلاع. ScheduleSemesterMiddleware: جدول الفصل غير النشط للقراءة فقط (400 لأي كتابة على /weekly-schedule). قوائم المقررات في الجدول (sections/auto-generate/master-view) محصورة بمقررات الفصل، ورفض إدراج مقرر من فصل آخر، واستعادة نسخة احتياطية من فصل آخر مرفوضة، والنسخ تُنسب لفصلها. الواجهة: شريط اختيار الفصل في weekly-schedule.tsx (setScheduleSemester في api.ts). اختبار: tests/test_schedule_semester_scope.py. ملاحظة للاختبارات القديمة: test_weekly_schedule_groups/test_schedule_time_shifting تستخدم مقررات «الفصل الثاني» المغلق في المعاينة فتُرفض الآن؛ تنجح عند جعل ذلك الفصل نشطاً (65/67، والفاشلان سابقان للتعديل). مؤجل: زر «نسخ جدول الفصل السابق».
- 2026-12-20: ⏱ «الوقت ملك المحاضرة» (المراحل 1–3) في الجدول الأسبوعي: كل خانة تحفظ actual_start_time/actual_end_time (المرجع الوحيد)؛ الفترات قالب اقتراح/أعمدة عرض فقط. services/schedule_scope.py: retime/display/template + ختم الوقت عند الإدراج وإعادة حسابه عند تغيير slot_number/duration_minutes/pinned_start_time (مركزياً في ScopedSchedule) + backfill_times عند الإقلاع (يثبّت القائم على وقته الفعلي) + refresh_display بعد حفظ قالب الفترات (لا يمس القائم). أُلغيت الإزاحة التلقائية (_resolve_day_times يرجع []). التعارض بالدقيقة: _time_conflicts/_assert_time_free في weekly_schedule.py (PUT، _check_slot_placement للنقل/التبديل/المعاينة) + شبكة أمان مركزية عند كل إدراج (TimeOverlap ⊂ DuplicateKeyError) + _cover لخرائط الانشغال (توليد تلقائي، إدراج تلقائي، الأماكن الصالحة). توليد محاضرات المقرر يحفظ الوقت المُدخل كما هو. حقلا computed_* صارا مؤشر عرض «يختلف عن العمود». اختبار: tests/test_schedule_own_time.py (5)، واختبارات الإزاحة القديمة عُلّمت skip. تشغيل اختبارات الجدول القديمة يتطلب جعل «الفصل الثاني» نشطاً مؤقتاً في المعاينة (/tmp/run_old.py نمط). معلّق: زر «نسخ جدول الفصل السابق»؛ إخفاء زر «مزامنة الأوقات».
- 2026-12-20: مركز النتائج/كشف السعي والأدوار: شريط فلتر الحالة (ناجح/راسب/تصفية/دور ثانٍ/غير مكتمل) حسب المقرر المختار أو أشد حالة عند «كل المقررات»، وفلتر لافتة نسبة الرسوب (إعادة/فصل) + عمود «الحالة» — RcEntrySheet.tsx، GET /rc/entry-sheet/r1 (يعيد استعمال _level_sheet). اختبار: tests/test_rc_entry_status_filter.py.
- 2026-12-20: «ملخص الدور الأول Excel» في تبويب الملخصات (نموذج الكلية): GET /rc/summaries/round1 (json أو fmt=xlsx) في rc_level_extras.py — درجات السعي/الفصلي للمقررات غير الناجحة فقط (مظللة)، رموز الحرمان (م س / م غ / م غ إعادة|فصل)، الساعات، نسبة الرسوب، الموقف (معدل الناجح)، عمود توصية المجلس فارغ.
- 2026-12-20: مركز النتائج: تبويب «الملخصات» صار ثلاثة كشوف بنموذج الكلية (RcSummarySheets.tsx): الدور الأول / الدور الثاني (درجات المقررات غير الناجحة فقط) / النهائي العام (كل المقررات) + بطاقات الموقف كفلتر + Excel — GET /rc/summaries/sheet?kind=first|second|final&fmt=xlsx&pos= (rc_level_extras.py:_summary_sheet). الجدول القديم (ما ينقص الطالب) ومختبر الرأفة وتقرير المجلس انتقلت لتبويب جديد «الرأفة» (view=grace، RcSummaries.tsx كما هو). قاعدة نسبة الرسوب صارت تُطبَّق أيضاً على المحروم بالسعي في كل مقرراته (حُذف شرط in1 في _level_sheet).
- 2026-12-20: قاعدة «إعادتان متواليتان = فصل» في _level_sheet (results_center.py): المعيد = students.status=='repeat' أو له نتيجة سابقة مرحّلة (rc_prior_results) في المستوى؛ إن خرجت نتيجته «إعادة» (بالنسبة أو بالغياب) تصير r1 = dismiss مع reason/second_repeat. تظهر في كشوف الأدوار، فلتر السعي والأدوار، والملخصات. اختبار: test_rc_entry_status_filter.py::test_second_consecutive_repeat_is_dismissal.
- 2026-12-21: لائحة خاصة بمقرر بعينه (سقف سعي مختلف): نطاق رابع في rc_settings_scoped بمعرّف dep|level|c:norm(name) (يشمل كل شعب المقرر)، البنود المسموحة COURSE_KEYS (درجة السعي، نسب النجاح، السقوف). _course_settings = كلية ⊕ قسم ⊕ مستوى ⊕ مقرر. GET/PUT /rc/settings بمعامل course؛ RcSettingsModal: قائمة «مقرر» ثالثة بعد اختيار المستوى. اختبار: tests/test_rc_course_settings.py.
- 2026-12-21: المقررات المشتركة (shared_links) في مركز النتائج: لكل قسم/مستوى مشارك كشف مستقل بطلابه ولائحته واعتماده. معرّف الكشف vid = cid للأصلي و«cid~dep~level» للمشارك (results_center: vid/rid/view_course/scope_courses/_in_view/is_shared). rc_marks/rc_decisions بالمعرّف الحقيقي؛ rc_sheets والاعتمادات والاستثناء والنتائج السابقة بمعرّف الكشف. الكشف الأصلي يستبعد طلاب المواقع المشاركة. اختبار: tests/test_rc_shared_courses.py. ملاحظة: test_rc_entry_sheet::test_import_preview_and_commit قديم (مفتاح exists) وفاشل قبل هذا التعديل. معلّق: «الشُعب المقسمة إلى مجموعات» في مركز النتائج — بانتظار توضيح المستخدم.
- 2026-12-21: الساعات المعتمدة = 0 مسموحة: نموذج المقررات كان يحوّل 0 إلى 3 (|| 3) عند الفتح والحفظ منذ أبريل/يونيو؛ صار ?? . إنشاء المقرر ومركز النتائج (credits) يحترمان الصفر. زر «تعديل» داخل المقرر يفتح النموذج الموحّد (/courses?edit=id) ويعود للمقرر.
- 2026-12-21: merge_sections: شعبة بالاسم نفسه وساعات مختلفة بلا طلاب في الكشف تُضم لعمود المقرر (لا عمود فارغ)؛ إن كان للساعتين المختلفتين طلاب تبقيان منفصلتين (قاعدة قديمة مختبرة).
- 2026-12-21: مقرر بلا سعي: coursework_max=0 مسموح (كلية/قسم/مستوى/مقرر)؛ E.no_cw يجعل السعي 0 حكماً في _build واستعلام الطالب، والنجاح = نسبة الامتحان من 100.
- 2026-12-21: dup_skips (results_center): طالب مسجل في شعبتين لمقرر واحد — تُهمل خانته الفارغة في كشف المستوى/الملخصات/كشف الرصد (كانت تُحسب صفراً «ص» وتفصل عمود المقرر).
- 2026-12-22: 🩺 تشخيص مركز النتائج: routes/rc_diagnose.py (GET /rc/level-check — فحص ثابت القواعد: double_marks/double_enrol/credits_mismatch/credits_missing/credits_zero/over_max/cw_zero/cw_below_pass/cw_missing/repeat_excluded/guests/no_students/excluded)، زر «فحص المستوى» في السعي والأدوار (RcLevelCheck.tsx)، أدوات المساعد rc_level_check و rc_student_why (assistant_tools.py)، والمساعد يستلم current_query (معرّفات الصفحة). student-lookup يعيد eligible/reasons/rule. اختبار: tests/test_rc_level_check.py. التالي (مطلوب من المستخدم): تشخيص الجدول الأسبوعي واليومي والمحاضرات بالأسلوب نفسه.
- 2026-12-22: 🩺 الفحص الأكاديمي: routes/academic_diagnose.py — GET /diagnose/academic (area=schedule|lectures|workload|students|structure|all، نطاق كلية/قسم، الفصل النشط) و GET /diagnose/impact (kind=course|teacher|student: المرتبط + لكل إجراء auto/todo). صفحة /academic-check (قائمة جانبية «الفحص الأكاديمي»، assistant_screens.json). أدوات المساعد academic_check و change_impact. تعارض الجدول يُفحص بتداخل الوقت الفعلي لا برقم الفترة. اختبار: tests/test_academic_diagnose.py. قراءة فقط.
- 2026-12-22: الاعتماد مع نواقص الرصد: POST /rc/workflow/stage يقبل allow_missing (نقص الرصد مانع ليّن بتأكيد صريح؛ ترتيب المراحل مانع صلب)، status يعيد stages[st].missing، RcWorkflow: زر «اعتماد مع النواقص». النشر: المقرر غير المرصود يُكتب «لم يُرصد السعي/لم تُرصد الدرجة» (_unmarked) وحالة الطالب «غير مكتمل». عدّاد حالات السعي والأدوار يطابق الملخص (stOf). اختبار: tests/test_rc_approve_incomplete.py.
- 2026-12-22: 🗓️ مهمة جارية (بانتظار قرارات المستخدم): بناء الجدول الأسبوعي لكلية الشريعة والقانون (الإنتاج api.ahgaff.net، الفصل الثاني النشط 6af1a60b56513dc73c35179b) من PDF المستخدم (aSc Timetables، 28 صفحة = 28 شعبة، 374 محاضرة). الاستخراج حتمي (النصوص صور: تُقرأ من content stream + تجزئة smask) — الناتج في memory/shariah_schedule/rows.json (class/day/period/time/course/teacher/room) والسكربتات بجواره. لم يُكتب شيء في الإنتاج. نتائج المطابقة (قراءة فقط): لا مقررات للفصل الثاني في الإنتاج (0) والجدول فارغ؛ الخطة الدراسية term=2 موجودة للأقسام الثلاثة م2-5 والقسم العام م1؛ القاعات كلها مطابقة؛ 43 مدرساً مطابقاً و20 بأقرب اسم؛ الفترة 4 في النظام 15:45 والملف 15:55. حساب المهمة المؤقت بصلاحيات: view/manage_schedule, view/manage_curriculum, shift_day (لا manage_courses). لا تُخزَّن كلمة المرور.
- 2026-12-22 (تابع مهمة جدول الشريعة): قرارات المستخدم: م1 = «القسم العام - شريعة-تريم»؛ الماجستير مستبعد؛ اسم الخطة يُعتمد (فقه المعاملات -1، أحاديث الأحكام)؛ الخانة بمدرسَين = الاسم الأول فقط؛ المحاضرة الرابعة بوقت الملف 15:55 (pinned_start_time). ✅ نُفّذ في الإنتاج: توليد 188 مقرراً للفصل الثاني من الخطة (POST /curriculum/generate-offerings بـ sections_map) بلا مدرسين — السجل في memory/shariah_schedule/generate_log.json. ⏳ المتبقي بعد تأكيد المستخدم لمطابقة أسماء المدرسين (22 اسماً، منها اثنان غير مؤكدين: «عبدالله بن حامد باعلوي»→«د/ عبدالله بن حامد»، «عمر بن حامد باعلوي»→«د. عمر حامد محمد باعلوي»): (1) PUT /courses/{id} teacher_id لـ162 مقرراً، (2) POST /weekly-schedule لـ364 خانة من plan.json (plan.py يبنيها) ثم PUT pinned_start_time=15:55 لخانات الفترة 4، (3) مقارنة GET /weekly-schedule مع plan.json خانة خانة + /weekly-schedule/conflicts. لا توليد محاضرات.
- 2026-12-22: 🐞 فهارس weekly_schedule الفريدة (معلم/قاعة/شعبة × يوم × فترة) لم تكن تشمل semester_id → جدول الفصل الأول (المغلق) يمنع إنشاء خانات الفصل الثاني (409 «تعارض معلم» من DuplicateKey). أُصلح في server.py (إضافة semester_id + إسقاط القديمة عند الإقلاع). مهمة جدول الشريعة متوقفة على نشر هذا الإصلاح: بعد النشر شغّل /tmp/slots.py (نسخة في memory/shariah_schedule/slots.py؛ PROD_PW من المستخدم) ثم pinned_start_time=15:55 للفترة 4 ثم التحقق. المدرسون أُسندوا للـ162 مقرراً ✅.
- 2026-12-22: ✅ جدول الشريعة (الفصل الثاني) كُتب في الإنتاج بعد نشر إصلاح الفهارس: 364/364 خانة مطابقة (الخانتان المعلقتان أُضيفتا بعد تعديل تفضيلات المدرسَين بإذن المستخدم) للملف (مقرر/مدرس/قاعة/وقت)، 0 تعارض. الفترات 4/5/6 مثبتة بوقت الملف (15:55، 17:45، 19:30). خانتان معلقتان بسبب تفضيلات المدرس: (الشريعة م4 ب، الخميس ف2، فقه القضاء، عمر محمد الخطيب «غير متاح») و(الشريعة والقانون م5، الاثنين ف2، فقه النوازل 2، علوي سالم أبو فطيم «حد 3 يومياً»). لم تُولَّد محاضرات.
- 2026-12-23: 🆕 أداة «رفع البرنامج الأسبوعي» (المرحلتان 1+2) — على المعاينة فقط حتى النشر. backend/routes/schedule_upload.py (/api/schedule-upload/*: template, batches, names, sheets, rows, ack, generate-offerings, commit, rollback) + frontend/app/schedule-upload.tsx + src/components/schedule/UploadBatch.tsx + بند في SideMenu (manage_schedule). نموذج: ورقة لكل شعبة، أيام×فترات، الخانة 3 أسطر (مقرر/مدرس/قاعة) + سطر «مجموعة:» اختياري. الكتابة حصراً عبر create/update/delete_schedule_slot القائمة. التغيير الوحيد في كود قائم: ContextVar `_PREF_ACK` في weekly_schedule.py (افتراضي False) لتجاوز تفضيلات المدرس بعد موافقة منفردة داخل الأداة فقط. مجموعات جديدة: schedule_upload_batches, schedule_upload_aliases. التراجع يحذف خانات الدفعة ويعطّل (soft) المقررات المولَّدة بلا استعمال؛ إسناد المدرسين يبقى. اختبار: tests/test_schedule_upload.py (3 passed) + iteration_248 (100%). غير مختبر: مستخدم مقيَّد النطاق (لا يوجد حساب اختبار بصلاحية manage_schedule غير admin)، ملفات كبيرة (مئات الخانات)، المحاضرات المشتركة بين الشعب (تظهر كتعارض مدرس/قاعة وتُضاف يدوياً).
- Backlog أداة الرفع: P1 معاينة أثر التعديل اليدوي على الجدول/الخطة قبل الحفظ (المرحلة 3) · P2 قراءة PDF إلى النموذج نفسه (المرحلة 4) · P2 دعم المحاضرة المشتركة بين الشعب في الملف.
- 2026-12-23: 🆕 تقرير «إحصائية الطلبة» (كلية × قسم × مستوى × حالة الطالب): routes/student_counts_report.py (/api/reports/student-counts + /export) + frontend/app/student-counts.tsx + بند في SideMenu. قراءة فقط، ضمن نطاق المستخدم. أعمدة: المقيدون/مستمر/إعادة/مجمَّد/مفصول (حالات النظام الحالية). اختبار ذاتي: curl + لقطة شاشة؛ الطباعة وتصدير Excel لم يُفتحا بصرياً. معلّق: المستخدم يريد أعمدة (منتظمون/منقطعون/موقفو قيد/ناجحون/راسبون) — «منقطع» ليست حالة في النظام.
- 2026-12-24: استيراد كشف الرصد (rc_level_entry.entry_import): المعاينة تشرح الآن ما يمنع الرصد — warnings (عمود فيه درجات وعنوانه ناقص، مقرر ينقصه عمود سعي/دور أول) + skipped_list (سبب كل خانة متجاوَزة). عرضها في RcEntrySheet ImportModal.
- 2026-12-24: 🆕 تحويل PDF → Excel بنموذج الرفع: routes/schedule_upload_pdf.py (/api/schedule-upload/pdf POST/GET/download؛ مهمة خلفية، مجموعة schedule_pdf_jobs). الصفحة النصية تُقرأ مباشرة إن أمكن وإلا بالرؤية (claude-sonnet-5-5 عبر EMERGENT_LLM_KEY، صفحة تلو صفحة). الخانات غير المؤكدة صفراء + ورقة «ملاحظات القراءة». بطاقة في schedule-upload.tsx (su-pdf-*). اختُبر بصفحة واحدة مصطنعة نظيفة فقط (curl) — لم يُختبر بملف ممسوح حقيقي ولا من الواجهة. أيضاً: _times يقبل ترتيب الوقتين معكوساً، والفترات المسائية المكتوبة بلا «م» تُصحَّح بالتسلسل؛ ترتيب أيام النموذج canon_days.
- 2026-12-24: 📊 مركز الإحصاء (تصوّر، لم يُنفَّذ): 6 محاور (طلبة/نتائج/حضور/مدرسون/جدول وقاعات/خطة) + لقطات دورية + نماذج رسمية. قرارات المستخدم: «منقطع» = مفصول + متسرب (حالة «متسرب» غير موجودة في النظام بعد)؛ صلاحية جديدة خاصة بالمركز. مرجعان من المستخدم: نموذج التقرير السنوي للوزارة 2020-2021 (83 جدولاً؛ الفصل 2 طلبة، الفصل 3 هيئة تدريس: مؤهل/لقب/جنس/جنسية/نوع العقد ثابت-متفرغ جزئي-متعاقد بالساعات/حالة وظيفية مستمر-منتدب-متفرغ علمياً-منقطع-متقاعد-متوفى-إنهاء خدمة/ترقيات) + تعميم بيانات هيئة التدريس والكادر الإداري (استمارة). سجل المدرس الحالي فيه فقط: الاسم، القسم/الكلية، الهاتف، التخصص، اللقب academic_title، النصاب → يلزم توسيع ملف المدرس قبل إحصاءات الهيئة التدريسية. سجل الطالب ينقصه للتقرير الوزاري: الجنس/الجنسية/نظام الدراسة (تحقق أولاً).
- 2026-12-24: تصحيح: الشؤون الإدارية (routes/hr*.py، مجموعة employees) فيها سجل موظفين يشمل الأكاديميين (category=academic مع teacher_id) وحقول: gender, nationality, birth_date, qualification(نص حر), specialization, grade, contract_type(دائم/متعاقد/جزئي/بالساعة/متعاون-زائر), status(تجربة/على رأس العمل/إجازة/موقوف/منتهية خدمته), hire_date + employee_history + استيراد Excel (hr.py IMPORT_COLUMNS). إحصاءات الهيئة التدريسية والكادر الإداري تُبنى على employees لا على teachers. الناقص: محل الميلاد، تاريخ/جامعة/بلد المؤهل، اللقب العلمي كقائمة، حالات (منتدب/متفرغ علمياً/منقطع/متقاعد/متوفى)، صفة الانتماء (منتمٍ/منتدب من جهة أخرى)، سجل الترقيات. قرار المستخدم: قوائم الوزارة + مسميات إضافية (منتمٍ/منتدب من جهة أخرى). لا يوجد كشف Excel للمدرسين.
- 2026-12-24: 🆕 مركز الإحصاء (المرحلة 1: طلبة + كادر) — معاينة فقط حتى النشر. routes/stats_center.py (/api/stats-center/students|students/names|staff|staff/list|staff/{id}|staff/sheet|export) + app/stats-center.tsx + src/components/stats/{StatTable,StaffData}.tsx + بند SideMenu. صلاحيتان جديدتان: view_stats_center, manage_stats_center (فئة «مركز الإحصاء»). مجموعة جديدة stats_staff_profiles (employee_id → مؤهل/لقب/انتماء/حالة وظيفية/تفاصيل المؤهل) — لا تعديل على employees/students/RC. 5 جداول طلبة (انضباط مع ناجح/راسب اختياري من rc_summaries._students للفصل النشط، جنس/جنسية، وافدون، سنة الالتحاق، متخرجون) مع النقر لعرض الأسماء + 7 جداول كادر. «منقطعون» = مفصول (قرار المستخدم؛ «منسحب» ليست حالة في النظام). اختبار: iteration_249 (19 pytest + UI، 100%)، tests/test_stats_center.py. لم يُختبر: مستخدم مقيَّد النطاق، الطباعة، بيانات الإنتاج. Backlog: لقطات دورية للمقارنة بين الفصول/الأعوام · نظام الدراسة (عام/موازي/نفقة) غير موجود للطالب · سجل الترقيات والتعيينات · محاور النتائج/الحضور/الجدول/الخطة · جدول المجالس · نماذج الوزارة بالشكل الحرفي.
- 2026-12-24: مركز الإحصاء — أُضيف: (1) اللقطات والمقارنة: مجموعة stats_snapshots، /api/stats-center/snapshots (GET يُنشئ لقطة تلقائية شهرية عند أول فتح، POST يدوية مع ناجح/راسب، DELETE ناعم)، /trend?key=&col= (آخر 6 لقطات + الحالي + التغير/الاتجاه)؛ لغير المقيَّدين بنطاق فقط. (2) نماذج الوزارة: /ministry (7 جداول m_36,37,38,39,41,51,74 بأعمدة نموذج التقرير السنوي) + /ministry/docx (Word أفقي). واجهة: تبويبان جديدان في stats-center.tsx + components/stats/Trends.tsx. اختبار ذاتي: curl + لقطة شاشة (7 جداول، جدول التطور يظهر)؛ ملف Word لم يُفتح في Word نفسه (تحقق بنيوي فقط). غير مبني: جداول الوزارة التي تحتاج «نظام الدراسة» أو تطور 3 أعوام (تنتظر تراكم اللقطات)، تعبئة قالب الوزارة الأصلي نفسه.
- 2026-12-24: مركز الإحصاء — إعادة تنظيم الواجهة: كل تبويب قائمة عناوين تُفتح بالضغط وتجلب جدولها وحده (/catalog + ?key= على students/staff/ministry؛ components/stats/Section.tsx)، «بيانات الكادر» مجموعات حسب الكلية/الوحدة والقسم مع تصفية الفئة والوحدة. الهوية البصرية: منتقي كليشة (/stats-center/letterheads[/{id}] للقراءة من letterheads عبر visible_filter/resolve_letterhead) تُطبَّق على الطباعة (ترويسة/تذييل الكليشة أو شعار+اسم الجامعة) وExcel (اسم الجامعة+شعار) وWord (رأس/تذييل الصفحة)؛ شعار assets/university_logo.jpeg احتياطي. اختبار ذاتي: لقطة شاشة للأقسام والمجموعات + curl؛ شكل الطباعة/Word بالكليشة لم يُعاين بصرياً (كليشة المعاينة بلا صور).
- 2026-12-24: مركز الإحصاء — تصدير PDF حقيقي من الخادم: routes/stats_center_pdf.py (/api/stats-center/pdf?tab=students|staff|ministry|trend&key=&sign=&letterhead_id=) reportlab + Amiri (Almarai يُظهر مربعات مع reportlab — لا تستعمله)، ترويسة/تذييل الكليشة أو شعار+اسم الجامعة في كل صفحة، رؤوس متعددة الصفوف، بدون key = كل جداول التبويب في ملف واحد (جدول لكل صفحة). خانات التوقيع (أعدّه/راجعه/اعتمده) بمربع اختيار تسري على PDF والطباعة. أزرار: PDF لكل جدول + «كل جداول التبويب (PDF)». اختبار ذاتي: curl + معاينة صفحتين كصورة؛ الأزرار من الواجهة لم تُضغط.
- 2026-12-24: 🔗 توحيد مصدر بيانات الكادر (بإذن المستخدم؛ لا مساس بالدوام/المتابعة/المواقع/العقود): سجل الموظفين هو مكان الإدخال الوحيد. hr.py: حقول جديدة اختيارية (STAFF_EXTRA: qualification_level, academic_rank, affiliation, end_reason, exact_specialization, qualification_date/university/country, birth_place, home_institution) + قوائم QUAL_LEVELS/ACADEMIC_RANKS/AFFILIATIONS/END_REASONS في /hr/employees/meta + حالتان جديدتان (seconded منتدب، sabbatical متفرغ علمياً) + أعمدة الاستيراد؛ update لا يمسح الحقول الجديدة إن لم تُرسل؛ _push_rank يكتب اللقب إلى teachers.academic_title. staff_identity: مزامنة المعلم→الموظف تنقل اللقب إلى academic_rank ولا تعيد الحالة إلى active إلا من ended. stats_center: _staff يقرأ من employees فقط، job_status مشتقة (_job_status: suspended=منقطع، ended+end_reason)، حُذفت نقاط الإدخال (PUT staff/{id}, staff/sheet)، تبويب «اكتمال بيانات الكادر» للقراءة مع رابط /hr-employees?employeeId=. ترحيل عند الإقلاع unify_staff_source (يملأ الفارغ فقط: من stats_staff_profiles، ومن نص المؤهل الواضح، ومن لقب المعلم). EmployeeFormModal: الحقول الجديدة. اختبار: tests/test_staff_unified_source.py (3) + test_stats_center.py (15) ناجحة؛ اختبارات HR قديمة تفشل (hr_cards, geofencing, letters, hr_dashboard — الأخير قديم مؤكداً، والبقية لم تُتتبَّع). صلاحية manage_stats_center صارت للّقطات فقط.

## 2026-12-23 — دمج «إحصائية الطلبة» في مركز الإحصاء
- جدول جديد `s_status` (الطلبة حسب الحالة: مقيدون/مستمر/إعادة/مجمَّد/مفصول/منسحب) في تبويب الطلبة بمركز الإحصاء، مع عرض الأسماء والتصدير.
- حُذف عنصر «إحصائية الطلبة» من القائمة الجانبية؛ `/student-counts` يحوّل إلى `/stats-center`.
- مسارات `/api/reports/student-counts*` صارت تتطلب صلاحية مركز الإحصاء (view/manage_stats_center).

## 2026-12-24 — إكمال الموظف لبياناته من تطبيق «أستاذ الأحقاف»
- توسعة «طلبات تعديل البيانات» القائمة (`routes/hr_profile_requests.py`) بدل بناء مسار جديد: حقول إحصائية (درجة المؤهل، اللقب العلمي للأكاديمي، الجنس، الجنسية، محل الميلاد، تفاصيل المؤهل)، قوائم معتمدة، مرفقات (`/my/attachment`, `/attachment/{id}`)، مرفق إلزامي للقب العلمي، اعتماد جزئي (`rejected:{field:سبب}`)، `/my` يعيد missing / field_status / readonly. اللقب المعتمد يُدفع لملف المعلم.
- مركز الإحصاء: `POST /stats-center/staff/remind` (+`?dry=true`) وزر «ذكّر الناقصين» (صلاحية manage_stats_center، مرة كل 12 ساعة).
- وثيقة وكيل التطبيق: `/app/memory/TEACHER_APP_PROFILE_API.md`.
- اختبارات: `backend/tests/test_hr_profile_self_update.py` (4 ناجحة) + مركز الإحصاء والمصدر الموحد (21 ناجحاً معاً).
- لم يُختبر: زر التذكير الفعلي (جُرّب dry فقط)، فتح المرفق من المتصفح، وصول إشعار الدفع للتطبيق.

## 2026-12-24 — حملة «طلب تحديث البيانات» تفتحها الإدارة
- `hr_profile_campaign` (وثيقة واحدة `_id=current`): enabled + start/end + message + fields. المسارات: GET/PUT `/hr/profile-requests/campaign`، POST `/campaign/notify` (+dry).
- الحقول الإحصائية (CAMPAIGN_FIELDS) لا تظهر للموظف ولا تُقبل منه إلا والحملة مفتوحة؛ الافتراضي مغلق. الحقول القديمة (هاتف/بريد/عنوان…) بلا تغيير. الاعتماد من HR لا يتأثر بإغلاق الحملة.
- لوحة الإعداد أعلى صفحة «طلبات تعديل البيانات». زر تذكير مركز الإحصاء يستعمل المنطق نفسه (يتطلب حملة مفتوحة).
- الوثيقة محدَّثة: `frontend/public/EMPLOYEE_APP_PROFILE_COMPLETION.md`. الاختبارات: 22 ناجحاً (self_update + stats_center + unified_source).

## 2026-12-24 — إيقاف حجب متأخرات الوافدين مع بقاء حجب الإدارة
- إعداد جديد `feed_enabled` (افتراضي True) في `result_block_settings`؛ عند إيقافه حالة الطالب `arrears_off` (غير محجوب) ويبقى `manual` حاجباً. PUT `/results/blocks/settings` يقبل `feed_enabled` اختيارياً.
- مفتاح «حجب متأخرات الوافدين» في إعدادات صفحة حجب النتائج. أُصلح أيضاً رد الحفظ الذي كان يعرض نص رسالة الطالب بدل «تم حفظ الإعدادات».
- `test_result_blocks.py`: 14 ناجحاً (منها test_feed_off_keeps_manual).
- يلزم بعد النشر: إيقاف المفتاح من الإنتاج يدوياً (لم يُغيَّر إعداد الإنتاج).
- (تعديل لاحق اليوم) ثلاثة مفاتيح في إعدادات حجب النتائج: `enabled` (للكل) ثم `feed_enabled` (حجب/رفع عن الوافدين) و`manual_enabled` (حجب/رفع من قبل الإدارة). حالة `manual_off` جديدة؛ عند رفع حجب الإدارة يعود الطالب لحكم المتأخرات. 14 اختباراً ناجحاً.

## 2026-12-24 — درجة مرصودة لغير مسجّل ولم ينجح بها + أداة تشخيص حالة طالب
- السبب: `rc_prior_results` كانت تُحتسب عند `ok=True` فقط؛ غير الناجحة تُهمل في كشف المستوى والنشر.
- الإصلاح: `results_center.prior_row()`؛ متى اكتمل الدور الأول تُعامل كأي مقرر في `_level_sheet` (هـ ← الدور التالي، تدخل نسبة الرسوب) وفي `publish`. الناقصة تبقى مهملة.
- أداة: `GET /rc/student-explain` (في `rc_diagnose.py`) + `RcStudentExplain.tsx` داخل «استعلام وتشخيص طالب» بمركز النتائج: ملاحظات بالسبب والحل، مقارنة المنشور بالرصد الحالي، وزر «نسخ تقرير للمبرمج». قراءة فقط.
- اختبارات: test_rc_prior_inline (8) و test_rc_level_extras وبقية rc (60 ناجحاً)؛ `test_rc_entry_sheet` فيه اختباران يفشلان لاعتمادهما على بيانات المعاينة (قديم).
- (2026-12-24) المعيدون (status=repeat) صاروا يدخلون كشوف مركز النتائج: أُزيل الاستثناء من `_build`، وأضيف `repeat` للصفوف (entry-sheet / level-sheet / كشف المقرر) بشارة «معيد» في الواجهة و«(معيد)» في التصدير. قاعدة «الإعادة الثانية على التوالي = فصل» قائمة كما هي. فحص المستوى: `repeat_excluded` ← `repeaters` (للعلم). اختبارات rc: 165 ناجحاً (عدا test_rc_entry_sheet المعتمد على بيانات المعاينة).
- (2026-12-24) «تتبّع طالب» في معاينة استيراد كشف الرصد: `trace_reg` في POST `/rc/entry-sheet/import` يعيد `trace` (صفوفه في الملف، ملاحظات، ولكل مقرر: ما في الملف + مصير كل خانة وسببه). صندوق في نافذة الاستيراد بعد المعاينة. سبب مشكلة الطالبة 429101 في الإنتاج لم يُحدَّد بعد (ينتظر التتبّع أو الملف).

## 2026-12-24 — أيام الراحة الأسبوعية (OFF) للموظف/المدرس
- حقل `employees.off_days` (أسماء أيام). `PUT /hr/work-settings/off-days {employee_ids, off_days}` بصلاحية hr_manage_work_settings؛ `GET /hr/work-settings` يعيد `off_days`. واجهة: `OffDaysManager.tsx` في صفحة إعدادات الدوام.
- `hr_common.is_off_day` مطبَّق في: الكشف اليومي (holiday + ملاحظة OFF)، التقرير الشهري (due/unmarked + off_count)، /my (is_work_day=False, off_day)، check-in (400)، الغياب التلقائي، فحوصات التواجد، مؤشرات التقييم، تقرير HR السنوي، لوحة القيادة، ملخص التنبيهات. حساب أيام الإجازات لم يتغير (قرار المستخدم).
- إصلاح قديم: `/hr/attendance/mark` كان يعيد 500 (data.employee_id غير موجود) منذ مرحلة النطاق (ب).
- اختبارات: test_hr_off_days.py + test_hr_shifts_presence.py (40 ناجحاً).

## 2026-12-24 — قراءة PDF لجدول فيه عدة شعب في صفحة واحدة
- السبب (ليس المفتاح): صفحة واحدة فيها 4 شعب متجاورة بأوقات تختلف لكل يوم؛ المسار النصي يرمي IllegalCharacterError، ورد النموذج يُقطع عند max_tokens=8000.
- `schedule_upload_pdf.py`: PROMPT جديد يعيد `sections[]` (ورقة Excel لكل شعبة)، `time` لكل خانة، `room` من رأس الشعبة؛ max_tokens=32000؛ المسار النصي يُتخطى عند تعدد الشعب أو أي خطأ؛ `_hm_range`.
- `schedule_upload.py`: سطر اختياري داخل الخانة «الوقت: 08:00-09:30» يغلب وقت العمود.
- تحقق: ملف «الدراسات الإسلامية م2+3أ+3ب+4» قُرئ 66 خانة مطابقة للأصل (مراجعة يدوية على الصورة)، ثم رُفع Excel الناتج كدفعة فقُرئت الأوقات الخاصة. test_schedule_upload.py: 3 ناجحة.

## 2026-12-24 — تحرير اسم المقرر ورمزه في الخطة الدراسية + سريانه للمولَّد
- `curriculum.tsx`: مكوّن `InlineText` لتحرير الاسم والرمز في مكانهما (مثل الساعات). الساعات والشعب بلا تغيير.
- `PUT /curriculum/courses/{id}`: يرفض الفارغ والرمز المكرر في القسم (409)؛ عند تغيّر الاسم/الرمز `_sync_offering_identity` يحدّث `courses` المولَّدة (curriculum_course_id) في الفصول غير المغلقة فقط، وينسخ تخصيص لائحة مركز النتائج للاسم الجديد. يعيد synced_offerings / kept_closed.
- اختبار: `test_curriculum_rename_sync.py` (ناجح) + تجربة التحرير في المتصفح.

## 2026-12-24 — قراءة PDF للبرنامج الأسبوعي بمفتاح المؤسسة الخاص فقط
- `schedule_upload_pdf.own_vision_key`: يأخذ المفتاح الخاص من إعدادات المرشد (provider_keys) لمزوّد يقرأ الصور (مزوّد المرشد المختار أولاً ثم anthropic/gemini/openai). لا رجوع للمفتاح الموحّد. `GET /schedule-upload/pdf-key` + سطر حالة في بطاقة PDF.
- تحقق: بلا مفتاح خاص ← رسالة واضحة؛ بمفتاح خاص وهمي ← رفض من Anthropic مباشرة (يثبت التوجيه). لم يُختبر بمفتاح خاص حقيقي.

## 2026-12-24 — 🧠 البناء الذكي للجدول من PDF (بديل مسار Excel)
- `routes/schedule_smart.py`: POST `/schedule-upload/smart` (PDF ← قراءة ← `_make_batch` ← `_resolve`)، GET `/schedule-upload/smart/{batch}` (ملخص + ما طوبق تلقائياً + القرارات المطلوبة فقط)، POST `.../rows` (إسناد مدرس لخانات بلا مدرس/تركها)، POST `.../build` (توليد المقررات من الخطة ثم commit؛ `skip_pending` لبناء الجاهز).
- `_resolve`: قسم الورقة (fuzzy/القسم المختار)، مرشح وحيد بالقواعد، ثم LLM نصي بمفتاح المرشد (خاص أولاً؛ يعمل مع DeepSeek) للمطابقة: high ← alias تلقائي، low ← اقتراح مع «رأي الأداة»، not_courses بلا مدرس ← تخطٍّ. القراءة البصرية بمفتاح خاص يقرأ الصور (own_vision_key).
- واجهة: `components/schedule/SmartBuild.tsx` أول الصفحة؛ مسار Excel تحت «عرض الطريقة اليدوية». قائمة «آخر الملفات» تفتح الدفعات الذكية للاستكمال. التراجع عبر rollback القائم.
- إعادة استعمال المحرك القائم كله (_analyze/commit/rollback) بلا تغيير سلوكه؛ التغييرات فيه: `_make_batch` مستخرجة، حد المرشحين 12→80، `_run(after=)`.
- تحقق E2E على المعاينة (fixture مؤقت حُذف): ملف الدراسات الإسلامية ← 43ث، 66 خانة، 35 مطابقة تلقائية، 10 خانات أنشطة تُخطّيت، 5 قرارات أسماء + 2 بلا مدرس؛ بناء 53 خانة بأوقات الملف + 29 مقرراً مولَّداً، ثم rollback نظيف. المتصفح: فتح الدفعة، تأكيد اسم، بناء جزئي (39). سكربتات: memory/girls_schedule/.
- غير مختبر: الإنتاج (بياناته ومفتاحه الخاص)، Gemini/OpenAI للقراءة، DeepSeek للمطابقة، ملفات متعددة الصفحات، التعارضات وتفضيلات المدرسين في المسار الذكي (أزرارها تعتمد نقاط المحرك القائمة).
- PROD_PW (حساب 22222) محفوظ كسرّ ولم يُستعمل للكتابة؛ نطاقه الشريعة فقط.

## 2026-12-24 — البناء الذكي: Word/Excel + تنبيه يوم راحة المدرس
- `schedule_smart.py`: يقبل ‎.docx و‎.xlsx (غير ‎.doc/.xls). `_docx_blocks`/`_xlsx_blocks` ← نص شبكي ← `_read_text` بمفتاح المرشد (نصي؛ لا يحتاج مفتاح صور؛ max_tokens 8000 لـ DeepSeek). Excel بنموذج الأداة (A1=«الكلية») يُقرأ مباشرة بلا ذكاء. `P._run(units=, unit=)` و`P._parse_reply`.
- يوم الراحة: `_analyze` يضيف حالة `off:{teacher}:{day}` (تحتاج موافقة) من employees.off_days المرتبط بـ teacher_id؛ `POST /weekly-schedule` يعيد `warning` غير مانع ويعرضه `weekly-schedule.tsx`.
- إصلاح: خانة مقررها غير مولَّد وعليها حالة غير موافَق عليها كانت تُعدّ «جاهزة».
- تحقق E2E (fixture مؤقت حُذف): docx (23ث) و xlsx (21ث) أعطيا نتيجة PDF نفسها (56 خانة/39 جاهزة/7 قرارات)؛ حالة OFF ظهرت وعُدّت معلّقة حتى الموافقة؛ الإضافة اليدوية أعادت التنبيه في يوم الراحة فقط. لم يُختبر في المتصفح رفع docx/xlsx ولا نافذة التنبيه، ولا نقل/تعديل خانة قائمة إلى يوم الراحة (لا تنبيه فيه).
- (2026-12-25) ملف IT م4 أولاد (إنجليزي، أعمدة ساعية، خانات مدموجة): قراءة بصرية صحيحة 9/9 (memory/girls_schedule/it_read.json). أُضيف حذف Boys/Girls/بنين/بنات من «الشعبة» في `_book`. لم تُختبر المطابقة لأن بيانات كلية الحاسبات غير موجودة في المعاينة.
- (2026-12-25) خطأ «لم تُقرأ أي خانة»: Gemini/OpenAI ينسخان أيام الملف الإنجليزي (Saturday…) وعناوين الفترات («8 - 9») حرفياً، فلا يتعرّف عليها `_parse_sheet`. الإصلاح في `schedule_upload_pdf.py`: `_day` (إنجليزي→عربي) و`_period` (يبني «الأولى 08:00-09:00») + قاعدة في PROMPT. تحقق: IT و الدراسات الإسلامية × Gemini و OpenAI ← كل الخانات المقروءة تُحلَّل (9/9 و 66/66). السبب مُعاد إنتاجه على المعاينة لا مؤكَّد من سجل الإنتاج.
- (2026-12-26) البناء الذكي: مقرر في الملف ليس في الخطة ← قرار ثلاثي (هو هذا المقرر / أضفه كمقرر جديد / اتركه). الجديد يُنشأ عند البناء فقط: `created_from_import` (وسم «من الاستيراد»)، رمز مؤقت `IMP-<مستوى><nn>` قابل للتعديل (الرمز إلزامي في النموذج)، ساعات = مجموع مدد خاناته (قابلة للتعديل قبل البناء)، لا يُضاف للخطة، التراجع يحذفه. الملفات: `schedule_upload.py` (`NEW`, `create_new_courses`, `_analyze` new/hours)، `schedule_smart.py` (`POST /smart/{id}/course`)، `SmartBuild.tsx`. اختبار: `test_schedule_upload.py::test_new_course_from_file` (4 passed). الواجهة لم تُختبر بالمتصفح.
- (2026-12-27) تنبيه الاشتراك عند توليد المحاضرات (إضافة فقط، لا تغيير في منطق التوليد/التعارض القائم): `routes/share_detect.py` (`for_course`, `for_slots`) ← حقل `share_candidates` في معاينة `POST /lectures/generate-semester` و`POST /weekly-schedule/generate-lectures` (dry_run). المعيار: المدرس والوقت نفسه + (القاعة نفسها أو اسم المقرر نفسه). «نعم» في الواجهة (`ShareCandidates.tsx` داخل `course-lectures.tsx` و`weekly-schedule.tsx`) ينادي الأداة القائمة `/courses-tools/merge-shared`؛ الأساسي المقترح: صاحب الدرجات ثم الأكثر محاضرات؛ إن كان للاثنين درجات يُمنع الدمج من هنا. اختبار: `tests/test_share_detect.py` (2 passed). الواجهة لم تُختبر بالمتصفح. ملاحظة: الفهرس الفريد `uniq_teacher_day_slot` يمنع خانتين للمدرس في الفترة نفسها، فتنبيه الجدول الأسبوعي يلتقط فقط الأوقات الحرة المتداخلة؛ الرفض عند «وضع الخانة» في الجدول لم يُمس (غير مطلوب). اختبارات قديمة فاشلة قبل هذا العمل: test_weekly_schedule_groups / test_generate_custom_slots_and_teacher_block / test_generate_semester_duplicate_detection (بيانات/أدوات معطلة 410).
- (2026-12-28) البناء الذكي + المحاضرة المشتركة: خانات الملف بالمدرس/اليوم/الفترة نفسها لشعب أو مستويات مختلفة (والقاعة نفسها أو اسم المقرر نفسه) ← قرار `share` (نعم + اختيار الأساس / لا=تعارض كما كان). «نعم»: تُكتب خانة مشتركة عبر `create_schedule_slot(merge_with=…)` على مقرر الأساس؛ التابع لا يُولَّد له مقرر. `schedule_upload.py::_analyze` (shares, sg, share_of, merge) و`_run_commit`؛ `schedule_smart.py` `POST /smart/{id}/share`؛ `SmartBuild.tsx`. اختبار: `test_schedule_upload.py::test_shared_lecture_from_file` (5 passed). غير منفَّذ: التطابق مع خانة قائمة أصلاً في الجدول (ملف لكل مستوى يُرفع منفرداً) يبقى تعارضاً — التراجع عن الدفعة كان سيحذف الخانة القائمة مع المجموعة. لم تُختبر حالة مستويين بمقررين مختلفين ولا الواجهة بالمتصفح.
- (2026-12-29) البناء الذكي: الانضمام لخانة قائمة كمحاضرة مشتركة (`_join_existing`/`_unjoin`, `joined_slot_ids`) — التراجع يحذف الشعبة المضمومة فقط. إعادة رفع ملف مبني: الخانات المطابقة (ومنها أعضاء مجموعة مشتركة) = «موجودة». اختبارات `test_schedule_upload.py` 6 passed. معلوم: الأداة تضيف فقط — لا تعدّل ولا تحذف خانات قائمة عند إعادة الرفع بملف معدَّل (مقترح «وضع التحديث» لم يُطلب بعد). خلل قائم: استثناء داخل `_run_commit` يترك الدفعة عالقة «committing».
- (2026-12-30) البناء الذكي — وضع التحديث: `mode` على الدفعة (`sync`/`add`)، سؤال `mode` عند وجود خانات قائمة لشعب الملف ليست فيه؛ `sync` يمسح على قدر شعب الملف فقط (خانات المجموعات الطلابية لا تُمس)، مع `removals` + `impact` (قاعدة `_sync_future_lectures` القائمة) وتأكيد `confirm_remove`. محاضرة مشتركة مع شعبة خارج الملف ← قرار `xshare` (all/detach/keep). التراجع يعيد `removed_slots`. «طلب تحديث» = `GET /schedule-upload/template?with_schedule=true` + رفع بـ`mode=sync`. `POST /smart/{id}/mode`. اختبارات: `test_schedule_upload.py` 8 passed؛ واجهة: iteration_250 (100%) — لم يُختبر بالمتصفح: قرار xshare و`ShareCandidates` في معاينات التوليد. قيود: خلية بمجموعتين متوازيتين لا يمثّلها الملف؛ الوقت المخصص للخانة لا يُصدَّر؛ المحاضرات المحذوفة لا تعود بالتراجع.
- (2026-12-31) وضع الخانة بحسب الوقت: عمود بلا اسم فترة (ملفات AI: `_period` لم يعد يخترع «الأولى/الثانية») ← `_make_batch._by_time` يضعها في فترة النظام التي يبدأ فيها وقتها (سبب تشويش IT: 10:00 كانت تُوضع في الفترة 3). الأعمدة التي تسمّي الفترة صراحة كما كانت. ملف «طلب التحديث» يكتب «الوقت: a-z» للخانة المخالفة لرأس العمود (RTL والهوية كما هما). اختبارات 9 passed + تحقق على PDF الـIT (Gemini/OpenAI). جدول IT المبني سابقاً يُصحَّح بإعادة رفع الأصل في وضع التحديث.
- (2027-01-01) (أ) `_by_time` صار يختار فترة النظام الأكثر تقاطعاً مع وقت الخانة دائماً (حتى لو سمّى الملف/النموذج الفترة) — النسخة السابقة (شرط غياب اسم الفترة) لم تكفِ: Word/AI قد يضيف «الأولى…». (ب) قرار `noteacher` يشمل الخانة بلا مدرس و/أو بلا قاعة (كان يسقط إلى «اتركها» فقط إن غابت القاعة أيضاً)؛ `/smart/{id}/rows` يقبل `room_id`. (ج) حذف المسودات والمتراجَع عنها من «آخر الملفات المرفوعة» (`DELETE /batches/{id}` يقبل rolled_back). Word: لم يُعَد إنتاج «تعذّرت قراءتها» على المعاينة (docx يحاكي IT قُرئ 9/9) — يلزم نص الرسالة/الملف من المستخدم؛ Word يُقرأ بمفتاح المرشد (قد يكون DeepSeek في الإنتاج). زر الحذف لم يُختبر بالمتصفح (القائمة فارغة في المعاينة).
- (2027-01-02) ترتيب الأيام في التصدير: كل قراءة `working_days` في `weekly_schedule.py` (export-visual pdf/excel وغيرها) و`schedule_import.py` تمر عبر `canon_days` (السبت أولاً مهما كان ترتيب الحفظ — سبب كلية البنات: ترتيب محفوظ قديم). تحقق: export-visual/excel بترتيب مخزَّن مبعثر ← السبت أولاً. قيد الانتظار: قالب «كلية البنات» (عدة شعب في ورقة واحدة) — نموذج مبدئي للمعاينة في `frontend/public/mock_girls.html` (يُحذف بعد الاعتماد)؛ لم يُنفَّذ بانتظار موافقة المستخدم وأجوبته (اتجاه الوقت، القاعة في الرأس، اختيار الشعب، الصيغة، النطاق).
- (2027-01-03) قالب «الشعب المتجاورة» (قالب كلية البنات، لكل الكليات): `routes/schedule_combined.py` — `GET /weekly-schedule/export-combined/{groups|pdf|excel}?faculty_id&department_id&groups=lvl:sec,…`؛ ≤4 شعب في الورقة من قسم واحد، الأيام من السبت، شريط وقت فوق كل محاضرة (البداية يميناً، برتقالي إن خالف وقت الفترة)، القاعة في الرأس فقط إن كانت موحدة للشعبة وإلا داخل الخانة، «—» للفارغ، امتداد للمحاضرة الطويلة؛ PDF بخط Amiri (Tajawal/Cairo ينقصها أشكال الحروف الموصولة) + شعار `assets/university_logo.jpeg`. الواجهة: نطاق «شعب القسم متجاورة» في نافذة تصدير `weekly-schedule.tsx` (`export-scope-combined`, `export-combined-group-*`). اختبار `tests/test_schedule_combined.py`. عيّنة مؤقتة: `frontend/public/sample_combined.pdf|xlsx` (تُحذف بعد اطلاع المستخدم). لم يُتحقق بالمتصفح من قائمة الشعب والتنزيل (قائمة الأقسام في نافذة التصدير ظهرت فارغة في جلسة الأتمتة حتى للنطاق القديم «حسب القسم»).
- (2027-01-04) قالب الشعب المتجاورة: القاعة تُكرَّر في كل خانة (لا رأس قاعة)، لون خفيف مميّز لرأس كل شعبة (`TINTS`)، ملاءمة تلقائية لحجم الخط (`fit`) ضمن A4 أفقي صفحة واحدة، شعار أكبر.
- (2027-01-05) البناء الذكي + المجموعات: (1) خانة بعدة محاضرات متوازية: فاصل «———» في خلية النموذج (`_make_batch` يقسمها، `_book` يكتبها، PROMPT يطلب عنصراً لكل مجموعة بنفس p وgroup منفصل عن اسم المقرر). (2) مجموعة غير معرّفة ← قرار `groups` (`POST /smart/{id}/groups`, `mkgroups` على الدفعة) وتُنشأ فارغة عند البناء (`create_groups`: key=name=الحرف، قائدها مدرس الخانة)؛ التراجع لا يحذف المجموعات. (3) Lab/Tutorial تبقى في اسم المقرر (مقرران منفصلان في الخطة). (4) `.doc` القديم ما زال مرفوضاً برسالة أوضح (التحويل يحتاج LibreOffice غير متاح في الإنتاج؛ مثبَّت في المعاينة للاختبار فقط). اختبار: `test_parallel_groups_in_one_cell` (10 passed). تحقق على ملف IT م2 بنات (محوَّل PDF/docx): 20 محاضرة والمجموعات صحيحة؛ مقابلة القاعات بالمحاضرات المتوازية تختلف بين قراءة PDF وdocx (الأحد/الخميس) — غموض في الملف. واجهة قرار المجموعات لم تُختبر بالمتصفح.
- (2027-01-06) الخانات الحرة (نشاط/مكتبة…): سجل مستقل `schedule_free_slots` (حذف ناعم `deleted`) — `routes/schedule_free.py` (`GET/POST/DELETE /weekly-schedule/free-slots`, `visible`, `inject`). ليست مقرراً ولا مدرساً ولا تدخل `weekly_schedule`؛ تُخفى إن وُضعت محاضرة حقيقية في موقعها. تظهر في: القالب المتجاور (رمادي مائل)، export-visual pdf/excel (نص عادي)، ملف «طلب التحديث» (سطر «خانة حرة»)، ولوحة `FreeSlotsPanel.tsx` في صفحة الجدول الأسبوعي (إضافة/حذف). الأداة الذكية: `rows.free` — زر «خانة حرة» في قرار بلا مدرس، وغير المقررات (AI not_courses) تصير حرة تلقائياً مع «تجاهلها»؛ تُكتب عند البناء (`_write_free`) والتراجع يزيلها؛ وضع sync يطابق السجل للملف. اختبار `test_free_slot_export_only` (14 passed مع البقية) + لوحة الإدارة جُرّبت بالمتصفح. غير منفَّذ: رسمها داخل خلايا شبكة الجدول على الشاشة (تظهر في اللوحة فقط)، والجدول الشامل/اليومي لا يعرضانها.
- (2027-01-07) ⏱ التعارض بالوقت الفعلي في كل النظام: كان فحص رقم الفترة القديم باقياً بجانب فحص التداخل الزمني (`_time_conflicts`). الآن `_period_clash/_first_clash` في `weekly_schedule.py` (create / update / `_check_slot_placement`): خانتان في رقم الفترة نفسه تتعارضان فقط إن تداخل وقتاهما الفعليان (بلا وقت محفوظ = كالسابق). `ScheduleSlotCreate.pinned_start_time` جديد. الفهارس الفريدة الأربعة في `server.py` أضيف لها `actual_start_time` (تُسقط وتُعاد عند الإقلاع). `schedule_upload._hit` بالوقت أولاً، والبناء يمرّر pin/dur عند الإنشاء. اختبار `test_same_period_actual_time`. ملاحظة: `test_weekly_schedule_groups.py` و`test_schedule_time_shifting.py` تفشلان لبيانات seed قديمة (فصل آخر/معرّفات ثابتة) — غير متعلقة.
- الأداة الذكية (نفس الفترة): لا خانة حرة تلقائية — بطاقة «بلا مدرس» بثلاثة خيارات (إسناد/حرة/ترك)؛ الرقم المجرد بعد الاسم ترقيم مقرر لا مجموعة؛ المستوى من اسم الملف؛ مربعات نص Word (القاعة/القسم/المستوى) تُقرأ؛ الوقت حتى 7 ساعات؛ الخانة المدموجة تمتد على فتراتها؛ إعادة محاولة القراءة 3 مرات؛ بحث في قوائم المدرسين.
- (2027-01-07) build `2027.01.07-6` (يظهر في `/api/health` وصفحة رفع الجدول). الإنتاج = خادم خارجي (api.ahgaff.net على Cloud Run/Railway عبر GitHub، الواجهة app.ahgaff.net) — لا يُنشر من Emergent. إصلاحات: (1) `generate_missing` كان يتخطى التوليد إن وُجد مقرر محذوف ناعماً (تراجع/حذف مسودة) → المقرر يبقى «غير مولَّد» والبناء 409؛ الآن يتجاهل المحذوف (`test_regenerate_after_discard`). (2) `/lectures/all-schedule` وتقارير lesson-completion/warnings: أزيل سقف 500 مقرر (الإنتاج 704 نشطة: 471 ف1 + 233 ف2 → كانت تحجب أقسام الشريعة). (3) `/lectures/day-diagnose` + زر «تشخيص اليوم» للمدير. (4) dedupe اليدوي يشمل `actual_start_time`. (5) بطاقة التعارض تعرض وقت المحاضرة القائمة؛ المشتركة مع قائمة تشترط الوقت نفسه. (6) صفحة المقررات: «مسند عبر المجموعات». ملاحظة: تعارضات IT م2 مع م1 (قاعة 302 ود. حسن الفلق) حقيقية في ملفات الكلية.
- (2027-01-07) build `2027.01.07-7`: 🩹 بناء الدفعة مهمة خلفية داخل الخادم؛ في الإنتاج (Cloud Run) ماتت مهمة بعد كتابة 45/45 خانة فبقيت الدفعة «committing» بلا تراجع. الآن: `created_slot_ids` تُسجَّل أولاً بأول + نبضة `beat`؛ `_batch()` يشفي الدفعة المتوقفة (>3 دقائق) تلقائياً عند فتحها (`_stale/_heal`: committing→committed بما كُتب، rolling_back→committed لإعادة المحاولة)؛ مرحلة تثبيت الأوقات تتخطى ما ثُبِّت عند الإنشاء. اختبار `test_heal_stuck_commit`.
- (2027-01-07) بُني جدول قسم المحاسبة (كلية الإدارة) ف2 م1–م4 في الإنتاج بطلب المستخدم من ملف Excel أعددته من ملفات Word الأربعة: 47 خانة + 12 خانة حرة OFF. دفعة الإنتاج `6b2ef34762f1c71cd60625e9` عالقة committing (تُشفى بعد نشر -7). مسودة باقية `6b2ef6ccf8d6ea8551075ae3` (6 خانات م2 تنتظر قرار المستخدم، mode=add). لا تُحفظ كلمة مرور الإنتاج في أي ملف.
- (2027-01-07) build `2027.01.07-8`: 👥 توزيع تلقائي على المجموعات — `course_groups.inherit_groups(db, course_ids=None)`: طالب مسجَّل بلا مجموعة يأخذ مجموعته من مقرر فصل آخر لنفس القسم/المستوى/الشعبة له مفاتيح المجموعات نفسها (أولوية: اسم مماثل، ثم أكثر تطابقاً، ثم الأحدث)؛ لا يغيّر موزَّعاً ولا يمسّ المصدر. يُستدعى بعد: auto-enroll (مقرر/الكل)، sync-enrollments، إنشاء مجموعات الأداة الذكية؛ ويدوياً `POST /courses/groups/inherit`. اختبار `test_inherit_groups_from_previous_semester`.
- (2027-01-08) build `2027.01.07-11`: (1) سجل النشاط يعرض الاسم الكامل دائماً (`/activity-logs` يضيف `full_name`، `by_user` بالاسم)؛ stats يتجاهل timestamps النصية. (2) 🛡 «مراقبة التعديلات» للمدير فقط: `routes/change_watch.py` (`GET /admin/change-watch?days`, `POST /admin/change-watch/analyze`) + صفحة `app/change-watch.tsx` + بند في SideMenu (adminOnly). يجمع activity_logs المؤثرة حسب المستخدم (جدول/مقررات/محاضرات/حضور/درجات/صلاحيات/طلاب)، «حلّل» يفحص الحالة الفعلية لما مسّه (تعارضات القسم، مقرر بلا مدرس، خانات بلا محاضرات قادمة، بلا تسجيل، طلاب بلا مجموعة، حذف، عمليات درجات حساسة) مع حل ثابت لكل ملاحظة ثم شرح بمفتاح المرشد (`assistant._build_chat`). قراءة فقط. اختبار `test_change_watch.py`. (3) زر «توزيع الطلاب على المجموعات (من الفصل السابق)» في قائمة صفحة المقررات.
- (2027-01-08) build `2027.01.07-12`: «مراقبة التعديلات» أُعيد بناؤها بعد ملاحظة المستخدم (كانت تشبه السجل العام وتعدّ الدخول): تستثني login/logout والطلاب، `min_ops=5`، عدّاد إضافة/تعديل/حذف، و`GET /admin/change-watch/user` يفصّل كل عملية (العنصر باسمه عبر `_labels`، ملخص السجل اليدوي، وحقول الطلب). الوسيط `ActivityLog` في server.py صار ينسخ جسم طلب JSON (حتى 8KB، بلا كلمات مرور/رموز) إلى `details.body` للسجلات التلقائية — العمليات الأقدم بلا قيم.
- (2027-01-08) build `2027.01.07-13`: تعميم قالب المجموعات على عدة مقررات — `GET /group-templates/{id}/targets?course_id`, `POST /group-templates/{id}/apply-many` (افتراضي: لغير الموزَّعين فقط وبلا مدرسين) + لوحة «طبّق على مقررات أخرى» في `CourseGroupsModal.tsx`. منطق التطبيق في `_apply_tpl` (يستعمله التطبيق المفرد أيضاً). اختبار `test_group_template_apply_many`. الواجهة غير مجرّبة بالمتصفح.
