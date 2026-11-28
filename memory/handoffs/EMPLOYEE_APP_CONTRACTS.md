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
