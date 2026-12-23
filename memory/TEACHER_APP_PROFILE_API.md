# إكمال بيانات الموظف من تطبيق «أستاذ الأحقاف» — وثيقة الربط لوكيل التطبيق

## الفكرة
الموظف لا يكتب في ملفه مباشرة. يرسل **طلب تعديل** بالحقول التي يريدها، وتعتمده الشؤون الإدارية في النظام (كله أو بعضه)، ثم يُحفظ في سجل الموظفين. سجل الموظفين هو المصدر الوحيد، ومركز الإحصاء يقرأ منه.

- العنوان الأساسي: نفس عنوان النظام الذي يستعمله التطبيق اليوم، وكل المسارات تحت `/api`.
- المصادقة: نفس رمز الدخول الحالي `Authorization: Bearer <token>`.
- لا يُرسَل رقم الموظف: النظام يعرف الموظف من حسابه.
- رسائل الخطأ تأتي في `detail` بالعربية وتُعرض للمستخدم كما هي.

## من يفتح الباب: الشؤون الإدارية (حملة تحديث البيانات)
الحقول الإحصائية (المؤهل، اللقب، الجنس، الجنسية، محل الميلاد…) **لا تظهر للموظف إلا حين تفتح الشؤون الإدارية «طلب تحديث البيانات»** من النظام: دائماً أو لمدة محددة، ومع تحديد الحقول المطلوبة. خارج ذلك يبقى للموظف طلب تعديل الهاتف والبريد والعنوان ونحوها كالمعتاد.

التطبيق لا يحسب شيئاً من ذلك بنفسه؛ يقرأ من `GET /my`:
```json
"campaign": {"active": true, "message": "قبل نهاية الفصل", "start_date": null, "end_date": "2027-01-31", "fields": ["gender","qualification_level","academic_rank"]}
```
- `campaign.active = false` ⇒ **تُخفى بطاقة «أكمل بياناتك»**، و`missing` تأتي فارغة، و`fields` لا تحوي الحقول الإحصائية.
- `campaign.active = true` ⇒ تُعرض البطاقة إن كانت `missing` غير فارغة، مع `message` وتاريخ الانتهاء `end_date` إن وُجدا.
- النموذج يُبنى دائماً من `fields` العائدة في `/my` (لا من `/meta`)، فيظهر ويختفي ما تقرره الإدارة تلقائياً.
- إرسال حقل غير مفتوح يعيد 400: «غير متاح للتعديل حالياً».

## المسارات

### 1) القوائم والتعريفات — `GET /api/hr/profile-requests/meta`
```json
{
  "fields": {"phone": "رقم الهاتف", "qualification_level": "درجة المؤهل", "academic_rank": "اللقب العلمي", "...": "..."},
  "options": {"gender": ["ذكر","أنثى"], "qualification_level": ["دكتوراه","ماجستير","..."], "academic_rank": ["أستاذ","أستاذ مشارك","..."]},
  "academic_only": ["academic_rank"],
  "attachment_required": ["academic_rank"],
  "required": ["gender","nationality","qualification_level","academic_rank"],
  "recommended": ["birth_place","exact_specialization","qualification_university","qualification_country","qualification_date"],
  "attachment_types": ["application/pdf","image/jpeg","image/png","image/webp"],
  "attachment_max_mb": 10,
  "statuses": {"pending": "بانتظار الاعتماد", "approved": "معتمد", "rejected": "مرفوض", "cancelled": "ملغى"}
}
```
**القوائم تُجلب من هنا دائماً ولا تُكتب داخل التطبيق.** الحقل الذي له مفتاح في `options` يُعرض قائمة اختيار، والحقل المنتهي بـ `_date` يُرسل بصيغة `YYYY-MM-DD`، والباقي نص.

### 2) بياناتي وحالة طلباتي — `GET /api/hr/profile-requests/my`
```json
{
  "profile": {"id": "...", "full_name": "...", "category": "academic"},
  "fields": {"...": "الحقول المتاحة لهذا الموظف (اللقب العلمي للأكاديمي فقط)"},
  "current": {"phone": "777...", "qualification_level": "", "...": "..."},
  "missing": ["gender","qualification_level"],
  "recommended_missing": ["birth_place"],
  "has_pending": true,
  "pending_fields": ["gender"],
  "field_status": {"gender": {"decision": "pending|approved|rejected", "reason": "", "value": "ذكر", "request_id": "..."}},
  "readonly": [{"label": "الحالة الوظيفية", "value": "على رأس العمل"}, {"label": "نوع التعاقد", "value": "ثابت"}],
  "items": [{"id": "...", "status": "approved", "status_label": "معتمد جزئياً", "created_at": "...", "decision_note": "",
             "changes_view": [{"field": "gender", "label": "الجنس", "old": "", "new": "ذكر", "decision": "approved", "reason": ""}],
             "attachments": [{"id": "...", "name": "cert.jpg"}]}]
}
```
- `profile = null` ⇒ الحساب بلا ملف إداري: تُخفى الميزة.
- `missing` = ما يلزم للإحصاء (بطاقة «أكمل بياناتك»). `recommended_missing` = مستحسن.
- `readonly` = بيانات تديرها الشؤون الإدارية، للعرض فقط.

### 3) رفع مرفق — `POST /api/hr/profile-requests/my/attachment`
`multipart/form-data` بحقل واحد اسمه `file` (PDF أو صورة، حتى 10MB). الرد: `{"id": "...", "name": "cert.jpg"}`. يُحتفظ بـ `id` لإرساله مع الطلب.

### 4) إرسال الطلب — `POST /api/hr/profile-requests/my`
```json
{"changes": {"qualification_level": "دكتوراه", "academic_rank": "أستاذ مساعد", "gender": "ذكر"}, "note": "اختياري", "attachment_ids": ["<id من الخطوة 3>"]}
```
تُرسل **الحقول التي تغيّرت فقط**. الرد: `{"message": "...", "id": "..."}`.
أخطاء 400 المتوقعة: لا تغييرات فعلية · قيمة ليست من القائمة · صيغة تاريخ خاطئة · **لديك طلب معلّق** · مرفق مطلوب (عند تعديل اللقب العلمي) · حقل لا يُعدَّل لهذا الموظف.

### 5) إلغاء طلب معلّق — `POST /api/hr/profile-requests/{id}/cancel`

### 6) عرض مرفق — `GET /api/hr/profile-requests/attachment/{id}` (يعيد الملف نفسه)

## القواعد
1. طلب معلّق واحد لكل موظف. ما دام `has_pending = true` يُعطَّل زر الإرسال ويُعرض الطلب مع زر «إلغاء».
2. لا شيء يُكتب في الملف قبل الاعتماد؛ `current` لا تتغير حتى ذلك الحين.
3. الشؤون الإدارية قد تعتمد بعض الحقول وترفض أخرى بسبب، وقد تصحّح القيمة قبل الاعتماد. النتيجة لكل حقل في `field_status` و`changes_view`.
4. اللقب العلمي للأكاديميين فقط ويلزمه مرفق. المرفق اختياري لغيره.
5. الحالة الوظيفية، نوع التعاقد، صفة الانتماء، جهة الانتداب، الوحدة: لا تُعدَّل من التطبيق.

## الإشعارات (نوعها `hr_profile`)
- «تم اعتماد تعديل بياناتك» / «لم يُعتمد طلب تعديل بياناتك»: فيها `request_id`.
- «أكمل بياناتك» (تذكير من مركز الإحصاء): بيانات الدفع فيها `kind = "profile_incomplete"`.
عند النقر على أي منها تُفتح شاشة «بياناتي».

## المطلوب في التطبيق
1. **بطاقة «أكمل بياناتك»** في الرئيسية حين `missing` غير فارغة، بعدد الحقول الناقصة؛ تختفي عند الاكتمال.
2. **شاشة «بياناتي»**: قسم للعرض فقط (`readonly`)، ثم الحقول من `fields` والناقصة أولاً، وبجانب كل حقل شارته من `field_status`: معتمد / قيد المراجعة / مرفوض مع السبب.
3. **نموذج التعبئة**: قوائم من `options`، منتقي تاريخ لحقول `_date`، رفع مرفق (كاميرا أو ملف) ويصير إلزامياً عند تغيير حقل من `attachment_required`.
4. **بعد الإرسال**: إعادة جلب `/my` وعرض الطلب المعلّق.
5. **لا تخزين محلي للقيم كأنها معتمدة**؛ المعتمد هو ما يعود في `current`.
