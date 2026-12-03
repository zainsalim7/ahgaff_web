# تسليم لتطبيق الموظف — عقود العمل والمستحقات

كل المسارات تحت `/api/hr/contracts` وتتطلب `Authorization: Bearer <token>` لحساب الموظف (يُربط بملفه الإداري عبر `employees.user_id` أو `users.employee_record_id`).

## ما يبنيه تطبيق الموظف
1. **قائمة «عقودي»**: `GET /hr/contracts/my` → `{items: [...], has_profile}` (لا تظهر المسودات).
   - لكل عقد: `id, ref_no, status, status_ar, fields{job_title, unit_name, salary, start_date, ...}, text{title, intro, clauses[{title, body}], signatures}, ledger[], balance{credit, debit, balance, pending}`.
   - شارة تنبيه إذا `status == "sent"` (بانتظار الموافقة) أو وُجدت حركة `ledger[].status == "pending"`.
2. **تفاصيل العقد**: `GET /hr/contracts/{id}` — اعرض البنود (`text.clauses`) وسجل الحساب.
3. **الموافقة**: عند `status == "sent"`:
   - موافقة: `POST /hr/contracts/{id}/accept`
   - إعادة بملاحظة: `POST /hr/contracts/{id}/return` body `{"note": "..."}` (الملاحظة مطلوبة)
4. **الدفعات والسلف** (`ledger[].kind in ["payment","advance"]`):
   - تأكيد الاستلام: `POST /hr/contracts/{id}/ledger/{lid}/confirm` → `{receipt_no}`
   - اعتراض: `POST /hr/contracts/{id}/ledger/{lid}/dispute` body `{"note": "..."}`
5. **ملفات PDF** (`application/pdf`):
   - العقد: `GET /hr/contracts/{id}/pdf`
   - كشف الحساب: `GET /hr/contracts/{id}/statement`
   - السند: `GET /hr/contracts/{id}/ledger/{lid}/receipt` (للحركات المستلمة فقط)

## الحالات
`sent` بانتظار موافقة الموظف · `returned` أعاده الموظف · `employee_accepted` بانتظار التعميد · `issued` معمّد/ساري · `ended` منتهٍ

## أنواع الحركات
`accrual` استحقاق راتب (له) · `bonus` مكافأة/بدل/إضافي (له) · `deduction` خصم (عليه) · `advance` سلفة (عليه، تحتاج تأكيد) · `payment` دفعة (عليه، تحتاج تأكيد).
الرصيد = له − عليه، والمبالغ غير المؤكدة لا تُحتسب (تظهر في `balance.pending`).

## الإشعارات
نوع الإشعار `hr_contract` مع `data.contract_id` — افتح شاشة العقد عند الضغط.

## أنواع التعاقد (إضافة)
`fields.pay_type`: `monthly` راتب شهري (ويمكن معه `hourly_rate` لساعات إضافية) · `hourly` بالساعة · `piece` عمل مقطوع. الاسم العربي في `pay_type_ar`.

### الساعات (عندما `fields.hourly_rate > 0` والعقد `issued`)
- القائمة: `hours[]` = `{id, date, hours, note, source: admin|employee|attendance, status: pending|approved|rejected, reject_note}` و`hours_sum{approved, pending}`؛ الحدود `fields.max_hours_month` و`fields.max_hours_total`.
- رفع ساعات: `POST /hr/contracts/{id}/hours` body `{"date":"YYYY-MM-DD","hours":3.5,"note":"..."}` → `status: pending` (يعتمدها المسؤول). لا يُقبل يوم مكرر.
- حذف قيد بانتظار الاعتماد: `DELETE /hr/contracts/{id}/hours/{hid}`.
- الساعات المعتمدة تظهر تلقائياً في كشف الحساب بنوع `hours` (له).

### مراحل العمل المقطوع (`pay_type == "piece"`)
- `milestones[]` = `{id, name, amount, due_date, status: open|submitted|approved|rejected, submit_note, reject_note, has_file, file_name}`، و`milestones_done` مجموع المعتمد، و`fields.piece_total`.
- تسليم مرحلة (عندما `open` أو `rejected`): `POST /hr/contracts/{id}/milestones/{mid}/submit` multipart: `note` و/أو `file` (PDF/صورة/Word/Excel/ZIP حتى 20MB).
- تنزيل الملف: `GET /hr/contracts/{id}/milestones/{mid}/file`.
- اعتماد المرحلة من الإدارة يضيف مبلغها لكشف الحساب بنوع `milestone` (له).

---
## ✍️ التوقيع الإلكتروني على عقد العمل وملاحق التعديل (إلزامي — 2026-12-03)
الموافقة على العقد صارت **توقيعاً بالإصبع (إلزامي) + تأكيداً بالبصمة/الوجه إن دعمها الجوال** — نفس آلية تطبيق المعلم تماماً.

**شاشة التوقيع** (للعقد في حالة `sent` ولملحق التعديل `amendment.status == "sent"`):
1. زر «قراءة العقد» (`GET /hr/contracts/{id}/pdf`) أو «قراءة الملحق» (`GET /hr/contracts/{id}/amendment/pdf`). زر «أوافق وأوقّع» معطّل حتى يُفتح المستند مرة.
2. مربع رسم أبيض بعرض الشاشة (~200 ارتفاع) + «مسح» + إقرار «بتوقيعي أقرّ بأني قرأت البنود ووافقت عليها». مكتبة مقترحة: `react-native-signature-canvas`. التصدير: `data:image/png;base64,...` (< 300KB، ≥ 100×40). امنع الإرسال والمربع فارغ.
3. البصمة عبر `expo-local-authentication`:
   ```js
   const ok = (await LocalAuthentication.hasHardwareAsync()) && (await LocalAuthentication.isEnrolledAsync());
   let biometric = 'unavailable';
   if (ok) {
     const r = await LocalAuthentication.authenticateAsync({ promptMessage: 'أكّد هويتك لتوقيع العقد', cancelLabel: 'إلغاء' });
     if (!r.success) return; // ألغى ← لا يُرسل شيء
     biometric = 'verified';
   }
   ```
   البصمة نفسها لا تُرسل — فقط نتيجة التحقق.
4. الإرسال:
   - العقد: `POST /api/hr/contracts/{id}/accept`
   - ملحق التعديل: `POST /api/hr/contracts/{id}/amendment/accept`
   ```json
   {"signature": "data:image/png;base64,....", "biometric": "verified" | "unavailable", "device": "Galaxy A54 · Android 14"}
   ```
   - `200 {"ok": true, "code": "AB12CD34EF"}` ← «تم التوقيع ✓ رمز التحقق … — بانتظار تعميد الإدارة».
   - `400` برسائل: «ارسم توقيعك أولاً» / «صورة التوقيع غير صالحة» / «التوقيع صغير جداً — ارسمه بوضوح» / «العقد ليس بانتظار موافقتك» ← اعرضها كما هي.
   - ⚠️ **النسخ القديمة (زر موافقة بلا توقيع) ستتلقى 400** حتى تُحدَّث.
5. بعد التوقيع يظهر في العقد: `employee_signature: {at, biometric, code, device}`.

### ملاحق تعديل العقد
- عند تعديل عقد **معمّد** ترسل الإدارة «ملحق تعديل» — **يبقى العقد سارياً ببنوده الحالية** (الحالة تبقى `issued`، والكشف والساعات والدفعات تعمل) حتى يوقّع الموظف ويُعمَّد الملحق.
- في عنصر العقد: `amendment: {no, status: "sent"|"returned"|"accepted", status_ar, note, changes: [نصوص التعديلات], employee_note, employee_signature}`.
  اعرض بطاقة «ملحق تعديل رقم (no)» مع السبب `note` وقائمة `changes`، وزرّي «توقيع الملحق» و«إعادته بملاحظة».
- إعادة بملاحظة: `POST /api/hr/contracts/{id}/amendment/return {"note": "..."}` (الملاحظة إلزامية).
- بعد التعميد يختفي `amendment` ويُضاف إلى `amendments: [{no, note, changes, issued_at, ...}]`؛ PDF أي ملحق معمّد: `GET /api/hr/contracts/{id}/amendment/pdf?no=1`.
- إشعارات جديدة (`type: hr_contract`): «📝 ملحق تعديل على عقدك» و«✅ تم تعميد ملحق التعديل».

### ما يُطبع في PDF
- العقد والملحق: جدول توقيعين — **الطرف الأول** (توقيع مسؤول شؤون الموظفين + الاسم + الصفة + تاريخ الإرسال + ختم شؤون الموظفين، لقطة ثابتة لحظة الإرسال) و**الطرف الثاني** (توقيع الموظف + «وافق إلكترونياً في» + الجهاز + «تحقق بصمة: نعم/لا»)، و«بصمة الوثيقة» (SHA-256 مختصرة) و«عُمِّد بتاريخ».
- كشف «له وما عليه»: يُطبع في ذيله توقيع المسؤول والختم.
- استرجاع العقد للتعديل يمسح التوقيعين، وإعادة الإرسال تتطلب توقيعاً جديداً.

---
## 📄 اسم الملف عند التحميل (2026-12-03)
ملفات PDF (العقد، ملحق التعديل، كشف الحساب، سند الاستلام) تُرجع اسم الملف في ترويسة `Content-Disposition` (`filename*=UTF-8''...`) بالصيغة:
`{النوع} - {الرقم} - {اسم الموظف} - {تاريخ التصدير}.pdf` — استخدمه عند الحفظ/المشاركة بدل اسم ثابت (انظر مثال expo-file-system في وثيقة تطبيق المعلم).
