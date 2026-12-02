"""PDF عقود الموظفين وكشف الحساب وسند الاستلام — بكليشة سجل الخطابات"""
from .vp_pdf import _doc, _dots, _fill, _money, _para, _styles, fp_block, sign_table

HC_VARS = {
    "day": "اليوم", "date": "تاريخ العقد", "ref_no": "رقم العقد", "employee_name": "اسم الموظف", "national_id": "رقم الهوية", "address": "العنوان",
    "phone": "الهاتف", "email": "البريد", "job_title": "المسمى الوظيفي", "unit_name": "الإدارة / القسم / الوحدة", "manager_name": "المسؤول المباشر",
    "work_place": "مكان العمل", "start_date": "تاريخ المباشرة", "duration_text": "مدة العقد (نص تلقائي)", "end_date": "تاريخ الانتهاء",
    "probation": "فترة التجربة", "work_days": "أيام العمل", "work_start": "بدء الدوام", "work_end": "انتهاء الدوام", "salary": "الراتب الشهري",
    "currency": "العملة", "pay_day": "يوم صرف الراتب", "pay_method": "طريقة الصرف", "first_party_org": "جهة العمل",
    "first_party_name": "ممثل جهة العمل", "first_party_title": "صفة الممثل", "pay_type": "نوع التعاقد", "hourly_rate": "سعر الساعة",
    "max_hours_month": "الحد الشهري للساعات", "max_hours_total": "الحد الكلي للساعات", "piece_total": "مبلغ العمل المقطوع",
    "work_description": "وصف العمل المطلوب", "delivery_date": "موعد التسليم النهائي", "milestones": "جدول مراحل التسليم (سطر مستقل)",
}

HC_TEMPLATE = {
    "name": "عقد عمل موظف",
    "title": "عقد عمل",
    "intro": "إنه في يوم: {day} الموافق: {date}م، تم الاتفاق والتراضي بين كلٍّ من:",
    "clauses": [
        {"title": "", "body": "وبعد إقرار الطرفين بأهليتهما للتعاقد، فقد اتفقا على البنود الآتية:"},
        {"title": "المادة (1): موضوع العقد والمسمى الوظيفي", "body": "يوافق الطرف الأول على تعيين الطرف الثاني للعمل لدى كلية التعليم عن بُعد بالوظيفة الآتية:\nالمسمى الوظيفي: {job_title}\nالإدارة / القسم / الوحدة: {unit_name}\nالمسؤول المباشر: {manager_name}\nمكان العمل: {work_place}\nويلتزم الطرف الثاني بأداء المهام والمسؤوليات المرتبطة بوظيفته، وما يُكلف به من أعمال ذات صلة بطبيعة عمله واختصاصه، وفقًا لتوجيهات الإدارة واللوائح والتعليمات المعمول بها في الكلية."},
        {"title": "المادة (2): تاريخ بدء العمل ومدة العقد", "body": "يبدأ الطرف الثاني مباشرة العمل اعتبارًا من تاريخ: {start_date}م.\nتكون مدة العقد: {duration_text}.\nيجوز الاتفاق على تجديد العقد أو تعديل مدته كتابةً وفقًا للأنظمة والقوانين النافذة."},
        {"title": "المادة (3): فترة التجربة", "body": "يخضع الطرف الثاني لفترة تجربة مدتها: {probation}، تبدأ من تاريخ مباشرته للعمل، وذلك في حال الاتفاق على إخضاعه لها وإثبات ذلك في هذا العقد.\nوتكون فترة التجربة وفقًا لأحكام قانون العمل اليمني، وبما لا يتجاوز المدة القانونية المقررة."},
        {"title": "المادة (4): ساعات وأيام العمل", "body": "يلتزم الطرف الثاني بالدوام وفق الجدول الآتي:\nأيام العمل: {work_days}\nوقت بدء الدوام: {work_start}    وقت انتهاء الدوام: {work_end}\nويجوز تعديل جدول الدوام وفقًا لمتطلبات العمل، بعد إبلاغ الطرف الثاني وبما لا يخالف أحكام قانون العمل.\nوفي حال استدعت طبيعة العمل تكليف الموظف بمهام خارج أوقات الدوام المعتادة، مثل تغطية المحاضرات المباشرة أو متابعة الاختبارات أو تنفيذ أعمال فنية وإدارية عاجلة، فيتم تنظيم ذلك بالتنسيق مع المسؤول المباشر، وتسوية ساعات العمل الإضافية وفقًا للقانون والاتفاق المعتمد."},
        {"title": "المادة (5): الأجر والمستحقات المالية", "body": "يستحق الطرف الثاني مقابل عمله الأجر الآتي:\nالراتب الأساسي الشهري: {salary} {currency}\nويُصرف الراتب في موعد أقصاه يوم {pay_day} من كل شهر، عن طريق {pay_method}."},
        {"title": "المادة (6): واجبات الطرف الثاني والتزاماته", "body": "يلتزم الطرف الثاني بما يأتي:\n1. أداء المهام الوظيفية المكلف بها بدقة وأمانة وانتظام، وبما يحقق مصلحة الكلية وأهدافها.\n2. الالتزام بمواعيد الدوام والحضور والانصراف، وعدم التغيب أو التأخر دون إذن أو عذر مقبول.\n3. تنفيذ توجيهات المسؤول المباشر والإدارة المختصة، والتعاون مع بقية الموظفين بما يضمن حسن سير العمل.\n4. المحافظة على ممتلكات الكلية وأجهزتها ومعداتها ومواردها، واستخدامها للأغراض الوظيفية فقط.\n5. المحافظة على سرية المعلومات والبيانات التي يطلع عليها بحكم عمله، وعدم إفشائها أو تداولها أو استخدامها خارج نطاق العمل دون تصريح.\n6. المحافظة على خصوصية بيانات الطلاب وأعضاء هيئة التدريس والموظفين، وعدم مشاركة بيانات الدخول أو كلمات المرور أو الصلاحيات الممنوحة له مع أي شخص آخر.\n7. الالتزام باللوائح والتعليمات الإدارية والأكاديمية والفنية المعتمدة في الكلية.\n8. الإبلاغ عن أي خلل أو مشكلة أو تقصير يؤثر في سير العمل، وعدم إخفاء الأخطاء أو المشكلات المتعلقة بالمهام المسندة إليه.\n9. تقديم تقارير العمل والإنجازات المطلوبة منه في المواعيد المحددة.\n10. عدم استخدام اسم الجامعة أو الكلية أو صفتها الرسمية في أي التزام أو تصريح أو تعامل مع جهة خارجية دون تفويض.\n11. عدم استغلال الوظيفة أو الصلاحيات الممنوحة له لتحقيق مصالح شخصية أو الإضرار بمصالح الكلية.\n12. تسليم جميع العهد والمستندات والأجهزة والملفات والصلاحيات التي بحوزته عند انتهاء علاقته بالعمل أو عند طلب الإدارة ذلك."},
        {"title": "المادة (7): واجبات الطرف الأول", "body": "يلتزم الطرف الأول بما يأتي:\n1. تمكين الطرف الثاني من أداء مهامه وتوفير ما يلزم لذلك بحسب الإمكانات المتاحة وطبيعة الوظيفة.\n2. صرف الأجر والمستحقات المالية المتفق عليها في المواعيد المحددة.\n3. توضيح المهام والمسؤوليات والتوجيهات المتعلقة بالوظيفة.\n4. توفير بيئة عمل مناسبة، واحترام الحقوق الوظيفية للطرف الثاني وفقًا للقوانين واللوائح المعمول بها.\n5. النظر في الملاحظات والمقترحات والشكاوى المتعلقة بالعمل من خلال القنوات الإدارية المعتمدة."},
        {"title": "المادة (8): السرية وحقوق العمل", "body": "1. يلتزم الطرف الثاني بالمحافظة على سرية جميع المعلومات والبيانات والوثائق والسجلات المتعلقة بالجامعة والكلية والطلاب والموظفين، سواء حصل عليها أثناء العمل أو بسببه.\n2. لا يجوز نسخ أو نقل أو نشر أو مشاركة الملفات والبيانات والمواد الداخلية دون إذن من الجهة المختصة.\n3. تؤول حقوق استخدام الأعمال والمواد والملفات التي يُنتجها الطرف الثاني ضمن مهامه الوظيفية ولحساب الكلية إلى الجامعة، وفقًا للقوانين والاتفاقات المعمول بها.\n4. يستمر الالتزام بالمحافظة على السرية بعد انتهاء علاقة العمل."},
        {"title": "المادة (9): إنهاء العقد", "body": "يجوز إنهاء علاقة العمل في الحالات والإجراءات التي يجيزها قانون العمل واللوائح النافذة، مع مراعاة أحكام الإشعار والتعويضات وتسوية المستحقات المالية المقررة قانونًا.\nوعند انتهاء علاقة العمل، يلتزم الطرف الثاني بما يأتي:\n1. تسليم ما بعهدته من أجهزة وممتلكات ووثائق وملفات تخص الكلية.\n2. تسليم المهام والملفات والأعمال المفتوحة إلى الشخص الذي تحدده الإدارة.\n3. إعادة أي وثائق أو بيانات أو صلاحيات تخص الكلية، وعدم الاحتفاظ بنسخ منها دون تصريح."},
        {"title": "المادة (10): أحكام عامة", "body": "1. يُعد هذا العقد ملزمًا للطرفين من تاريخ التوقيع عليه.\n2. لا يجوز تعديل أي بند من بنود هذا العقد إلا بموجب اتفاق كتابي معتمد من الطرفين.\n3. يُعد الوصف الوظيفي وجدول الدوام وأي ملاحق معتمدة لهذا العقد جزءًا لا يتجزأ منه.\n4. في كل ما لم يرد بشأنه نص في هذا العقد، يُرجع إلى قانون العمل اليمني واللوائح والأنظمة المعمول بها.\n5. في حال نشوء خلاف حول تفسير أو تنفيذ هذا العقد، يسعى الطرفان إلى تسويته وديًا، وإلا فيُحال إلى الجهات المختصة وفقًا للقانون."},
        {"title": "المادة (11): الإقرار والموافقة", "body": "يقر الطرف الثاني بأنه قد اطلع على جميع بنود هذا العقد وفهم مضمونها، ووافق عليها، والتزم بما ورد فيها، كما يقر بصحة البيانات والمعلومات التي قدمها للطرف الأول."},
    ],
    "closing": "",
    "signatures": ["الطرف الأول – جهة العمل\nالاسم: {first_party_name}\nالصفة: {first_party_title}\nالتوقيع: ......................\nالختم الرسمي:\nالتاريخ: ......................",
                   "الطرف الثاني – الموظف\nالاسم: {employee_name}\nالتوقيع: ......................\nالبصمة: ......................\nالتاريخ: ......................"],
}

_GEN = HC_TEMPLATE["clauses"]
HOURLY_TEMPLATE = {
    "name": "عقد عمل بالساعة", "title": "عقد عمل بالساعة", "intro": HC_TEMPLATE["intro"],
    "clauses": [
        _GEN[0],
        {"title": "المادة (1): موضوع العقد", "body": "يتعاقد الطرف الأول مع الطرف الثاني للعمل بنظام الساعات لدى كلية التعليم عن بُعد في الآتي:\nالمسمى / طبيعة العمل: {job_title}\nالإدارة / القسم / الوحدة: {unit_name}\nالمسؤول المباشر: {manager_name}\nوصف العمل: {work_description}"},
        {"title": "المادة (2): مدة العقد", "body": "يبدأ العمل اعتبارًا من تاريخ: {start_date}م، وتكون مدة العقد: {duration_text}."},
        {"title": "المادة (3): الأجر وطريقة احتساب الساعات", "body": "1. يستحق الطرف الثاني أجرًا قدره ({hourly_rate} {currency}) عن كل ساعة عمل فعلية معتمدة.\n2. لا تتجاوز ساعات العمل المعتمدة ({max_hours_month}) ساعة في الشهر، و({max_hours_total}) ساعة طوال مدة العقد، ما لم توافق الإدارة كتابيًا على غير ذلك.\n3. تُثبت الساعات بإحدى الطرق الآتية: سجل الحضور والانصراف (البصمة)، أو بيان ساعات يرفعه الطرف الثاني ويعتمده المسؤول المباشر، أو قيد من الإدارة المختصة.\n4. لا تُحتسب إلا الساعات المعتمدة، ويُصرف الأجر عن طريق {pay_method}."},
        _GEN[6] | {"title": "المادة (4): واجبات الطرف الثاني والتزاماته"},
        {"title": "المادة (5): واجبات الطرف الأول", "body": "1. تمكين الطرف الثاني من أداء العمل وتوضيح المهام المطلوبة.\n2. اعتماد الساعات المرفوعة أو رفضها مع بيان السبب في وقت مناسب.\n3. صرف مستحقات الساعات المعتمدة في المواعيد المتفق عليها."},
        _GEN[8] | {"title": "المادة (6): السرية وحقوق العمل"},
        {"title": "المادة (7): إنهاء العقد", "body": "يجوز لأي من الطرفين إنهاء العقد بإشعار كتابي مسبق، مع تسوية مستحقات الساعات المعتمدة حتى تاريخ الإنهاء، وتسليم ما بعهدة الطرف الثاني من أجهزة ووثائق وملفات."},
        _GEN[10] | {"title": "المادة (8): أحكام عامة"},
        _GEN[11] | {"title": "المادة (9): الإقرار والموافقة"},
    ],
    "closing": "", "signatures": HC_TEMPLATE["signatures"],
}
PIECE_TEMPLATE = {
    "name": "عقد عمل مقطوع", "title": "عقد عمل مقطوع (بالإنجاز)", "intro": HC_TEMPLATE["intro"],
    "clauses": [
        _GEN[0],
        {"title": "المادة (1): موضوع العقد", "body": "يتعهد الطرف الثاني بتنفيذ العمل الآتي لصالح كلية التعليم عن بُعد:\nوصف العمل: {work_description}\nالإدارة / الجهة المستفيدة: {unit_name}\nالمسؤول عن المتابعة والاستلام: {manager_name}"},
        {"title": "المادة (2): مدة التنفيذ وموعد التسليم", "body": "يبدأ التنفيذ من تاريخ: {start_date}م، ويلتزم الطرف الثاني بالتسليم النهائي في موعد أقصاه: {delivery_date}م، وفق مراحل التسليم الواردة في المادة (3)."},
        {"title": "المادة (3): قيمة العقد ومراحل الاستحقاق", "body": "يستحق الطرف الثاني مبلغًا إجماليًا مقطوعًا قدره ({piece_total} {currency})، يُستحق على مراحل حسب الإنجاز المعتمد كالآتي:\n{milestones}\nلا تُستحق قيمة أي مرحلة إلا بعد تسليمها واعتماد إنجازها من الطرف الأول، ويُصرف المستحق عن طريق {pay_method}."},
        {"title": "المادة (4): التزامات الطرف الثاني", "body": "1. تنفيذ العمل بجودة عالية ووفق المواصفات والتوجيهات المعتمدة.\n2. تسليم كل مرحلة في موعدها مع ما يثبت الإنجاز (ملفات أو تقارير أو ملاحظات).\n3. إجراء التعديلات المطلوبة على أي مرحلة لا تُعتمد خلال مدة معقولة.\n4. عدم إسناد العمل أو جزء منه إلى غيره دون موافقة كتابية من الطرف الأول."},
        {"title": "المادة (5): التزامات الطرف الأول", "body": "1. توفير المعلومات والمتطلبات اللازمة للتنفيذ.\n2. مراجعة ما يُسلَّم واعتماده أو بيان ملاحظاته عليه في وقت مناسب.\n3. صرف قيمة كل مرحلة بعد اعتماد إنجازها."},
        _GEN[8] | {"title": "المادة (6): السرية وحقوق العمل"},
        {"title": "المادة (7): التأخير وإنهاء العقد", "body": "1. في حال التأخر عن مواعيد التسليم دون عذر مقبول، يحق للطرف الأول إنذار الطرف الثاني كتابيًا، ثم إنهاء العقد إذا استمر التأخير.\n2. عند إنهاء العقد يستحق الطرف الثاني قيمة المراحل المعتمدة فقط، ويسلّم ما أنجزه من أعمال وملفات."},
        _GEN[10] | {"title": "المادة (8): أحكام عامة"},
        _GEN[11] | {"title": "المادة (9): الإقرار والموافقة"},
    ],
    "closing": "", "signatures": HC_TEMPLATE["signatures"],
}
SEED_TEMPLATES = {"monthly": HC_TEMPLATE, "hourly": HOURLY_TEMPLATE, "piece": PIECE_TEMPLATE}
PAY_AR = {"monthly": "راتب شهري", "hourly": "بالساعة", "piece": "عمل مقطوع"}

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def contract_ctx(c: dict, st: dict) -> dict:
    from datetime import date
    f = c.get("fields") or {}
    cd = c.get("contract_date") or ""
    try:
        day = AR_DAYS[date.fromisoformat(cd).weekday()]
    except ValueError:
        day = ""
    fixed = f.get("duration_type") == "fixed"
    dmy = " / ".join(reversed(cd.split("-"))) if cd else ""
    return {"day": _dots(day, 10), "date": _dots(dmy, 14), "ref_no": c.get("ref_no", ""), "employee_name": _dots(c.get("employee_name")),
            "national_id": _dots(c.get("national_id"), 15), "address": _dots(c.get("address"), 20), "phone": _dots(c.get("phone"), 15), "email": _dots(c.get("email"), 20),
            "job_title": _dots(f.get("job_title"), 25), "unit_name": _dots(f.get("unit_name"), 25), "manager_name": _dots(f.get("manager_name"), 25),
            "work_place": _dots(f.get("work_place"), 25), "start_date": _dots(f.get("start_date"), 14), "end_date": _dots(f.get("end_date"), 14),
            "duration_text": f"محددة المدة، تبدأ من {_dots(f.get('start_date'), 12)}م وتنتهي في {_dots(f.get('end_date'), 12)}م" if fixed else "غير محددة المدة",
            "probation": _dots(f.get("probation"), 12), "work_days": _dots(f.get("work_days"), 25), "work_start": _dots(f.get("work_start"), 8),
            "work_end": _dots(f.get("work_end"), 8), "salary": _money(float(f.get("salary") or 0)) if f.get("salary") else _dots("", 15),
            "currency": st.get("currency", "ريال يمني"), "pay_day": _dots(f.get("pay_day"), 6), "pay_method": _dots(f.get("pay_method"), 15),
            "first_party_org": st.get("first_party_org") or "جامعة الأحقاف – كلية التعليم عن بُعد",
            "first_party_name": _dots(f.get("first_party_name") or st.get("first_party_name"), 25),
            "first_party_title": _dots(f.get("first_party_title") or st.get("first_party_title"), 25),
            "pay_type": PAY_AR.get(f.get("pay_type") or "monthly", ""), "hourly_rate": _money(float(f.get("hourly_rate") or 0)) if f.get("hourly_rate") else _dots("", 10),
            "max_hours_month": f"{float(f['max_hours_month']):g}" if f.get("max_hours_month") else "—", "max_hours_total": f"{float(f['max_hours_total']):g}" if f.get("max_hours_total") else "—",
            "piece_total": _money(float(f.get("piece_total") or 0)) if f.get("piece_total") else _dots("", 15), "work_description": _dots(f.get("work_description"), 30),
            "delivery_date": _dots(f.get("delivery_date"), 14)}


def contract_pdf(c: dict, st: dict, lh: dict = None) -> bytes:
    from reportlab.platypus import Spacer
    S = _styles()
    t = c.get("text") or HC_TEMPLATE
    ctx = contract_ctx(c, st)

    def story(W):
        P = lambda x, s="p": _para(x, S[s], W)
        s = [P(_fill(t.get("title") or "عقد عمل", ctx), "t"), P(f"رقم العقد: {c.get('ref_no', '')}", "c")]
        if t.get("intro"):
            s.append(P(_fill(t["intro"], ctx)))
        s += [P("الطرف الأول: جهة العمل", "h"), P(f"الجهة: {ctx['first_party_org']}."),
              P(f"ويمثلها في هذا العقد: {ctx['first_party_name']}    الصفة الوظيفية: {ctx['first_party_title']}"), P("ويُشار إليها لاحقًا بـ (الطرف الأول)"),
              P("الطرف الثاني: الموظف", "h"), P(f"الاسم الكامل: {ctx['employee_name']}    رقم الهوية / البطاقة الشخصية: {ctx['national_id']}"),
              P(f"العنوان: {ctx['address']}    رقم الهاتف: {ctx['phone']}    البريد الإلكتروني: {ctx['email']}"), P("ويُشار إليه لاحقًا بـ (الطرف الثاني)")]
        for cl in t.get("clauses") or []:
            if cl.get("title"):
                s.append(P(_fill(cl["title"], ctx), "h"))
            for line in (cl.get("body") or "").split("\n"):
                if line.strip() == "{milestones}":
                    s += [P(f"    {i}. {m['name']}: ({_money(m['amount'])} {ctx['currency']})" + (f" — موعد التسليم {m['due_date']}" if m.get("due_date") else "")) for i, m in enumerate(c.get("milestones") or [], 1)]
                elif line.strip():
                    s.append(P(_fill(line, ctx)))
        if t.get("closing"):
            s += [Spacer(1, 8), P(_fill(t["closing"], ctx), "c")]
        s.append(Spacer(1, 14))
        s += sign_table(c, W, S, who="الموظف", role="الطرف الثاني — الموظف", name=c.get("employee_name") or "")
        extra = [x for x in t.get("signatures") or [] if x.strip() and not x.strip().startswith(("الطرف الأول", "الطرف الثاني"))]
        s += [P(_fill(x, ctx)) for x in extra]
        if c.get("amendments"):
            s += [Spacer(1, 6), P("ملحقات معمّدة على هذا العقد: " + "، ".join(f"ملحق ({a['no']}) بتاريخ {a['issued_at'][:10]}" for a in c["amendments"]) + " — والنص أعلاه شامل لتعديلاتها.")]
        return s

    return _doc(story, c.get("ref_no", "contract"), lh)


def statement_pdf(c: dict, st: dict, lh: dict = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.platypus import Spacer, Table, TableStyle
    from .pdf_pages import _ar
    S = _styles()
    cur = st.get("currency", "ريال يمني")
    b = c["balance"]

    def story(W):
        P = lambda x, s_="p": _para(x, S[s_], W)
        data, bal = [[_ar(h) for h in ("الرصيد", "رقم السند", "عليه", "له", "البيان", "التاريخ")]], 0.0
        for x in c["ledger_rows"]:
            bal += x["credit"] - x["debit"]
            data.append([_money(bal), x.get("receipt_no", ""), _money(x["debit"]) if x["debit"] else "", _money(x["credit"]) if x["credit"] else "", _ar(x["desc"]), x.get("date", "")])
        data.append([_money(b["balance"]), "", _money(b["debit"]), _money(b["credit"]), _ar("الإجمالي"), ""])
        t = Table(data, colWidths=[W * .14, W * .13, W * .13, W * .13, W * .33, W * .14], repeatRows=1)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri"), ("FONTNAME", (0, 0), (-1, 0), "Amiri-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Amiri-Bold"),
                               ("FONTSIZE", (0, 0), (-1, -1), 10), ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("ALIGN", (4, 1), (4, -1), "RIGHT"),
                               ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94a3b8")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                               ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9"))]))
        f = c.get("fields") or {}
        out = [P("كشف حساب موظف", "t"), P(f"رقم العقد: {c['ref_no']}", "c"),
               P(f"الموظف: {c.get('employee_name', '')}    المسمى الوظيفي: {f.get('job_title') or '—'}    الوحدة: {f.get('unit_name') or '—'}"),
               P(f"نوع التعاقد: {PAY_AR.get(f.get('pay_type') or 'monthly')}    " + ("    ".join(x for x in (
                   f"الراتب الشهري: {_money(float(f['salary']))}" if f.get("salary") else "", f"سعر الساعة: {_money(float(f['hourly_rate']))}" if f.get("hourly_rate") else "",
                   f"قيمة العمل: {_money(float(f['piece_total']))}" if f.get("pay_type") == "piece" else "") if x)) + f" {cur}    تاريخ المباشرة: {f.get('start_date') or '—'}"), Spacer(1, 6), t, Spacer(1, 8),
               P(f"له: {_money(b['credit'])}    عليه: {_money(b['debit'])}    الرصيد المتبقي للموظف: {_money(b['balance'])} {cur}", "h")]
        if b.get("pending"):
            out.append(P(f"مبالغ صُرفت ولم يؤكد الموظف استلامها بعد: {_money(b['pending'])} {cur} (غير محتسبة أعلاه)."))
        out += [Spacer(1, 6), P("الدفعات والسلف المستلمة أعلاه مؤكدة إلكترونياً من الموظف، ويُعد تأكيده سند استلام برقمه الموضح."), Spacer(1, 16)]
        fp = c.get("_fp") or {}
        sig = Table([[_ar("الموظف: ......................"), _ar("المحاسب: ......................"), "" if fp.get("sig") or fp.get("stamp") else _ar("يعتمد: ......................")]], colWidths=[W / 3] * 3)
        sig.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 10.5), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        return out + [sig] + fp_block(fp, W, S)

    return _doc(story, f"statement-{c['ref_no']}", lh)


def receipt_pdf(c: dict, x: dict, st: dict, lh: dict = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.platypus import Spacer, Table, TableStyle
    from .pdf_pages import _ar
    S = _styles()
    cur = st.get("currency", "ريال يمني")
    kind = "سلفة" if x["kind"] == "advance" else "دفعة"

    def story(W):
        P = lambda t_, s_="p": _para(t_, S[s_], W)
        rows = [[_ar(str(v)), _ar(k)] for k, v in (("رقم السند", x.get("receipt_no", "")), ("المبلغ", f"{_money(x['amount'])} {cur}"), ("النوع", kind),
                                                    ("تاريخ الصرف", x.get("date", "")), ("تاريخ تأكيد الاستلام", (x.get("received_at") or "")[:16].replace("T", " ")),
                                                    ("البيان", x.get("note") or "—"), ("الموظف", c.get("employee_name", "")), ("العقد", c["ref_no"]))]
        t = Table(rows, colWidths=[W * 0.65, W * 0.35])
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri"), ("FONTNAME", (1, 0), (1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 11.5),
                               ("ALIGN", (0, 0), (-1, -1), "RIGHT"), ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94a3b8")),
                               ("BACKGROUND", (1, 0), (1, -1), colors.HexColor("#F1F5F9")), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return [P("سند استلام", "t"), Spacer(1, 6),
                P(f"أقرّ أنا {c.get('employee_name', '')} باستلامي مبلغ ({_money(x['amount'])} {cur}) {kind} من {st.get('first_party_org') or 'كلية التعليم عن بُعد'} بموجب عقد العمل رقم {c['ref_no']}."),
                Spacer(1, 8), t, Spacer(1, 10), P("تم تأكيد الاستلام إلكترونياً من الموظف، ويُعد هذا السند جزءاً من كشف حسابه."), Spacer(1, 24),
                Table([[_ar("المستلم: ......................"), _ar("المحاسب: ......................")]], colWidths=[W / 2] * 2,
                      style=TableStyle([("FONTNAME", (0, 0), (-1, -1), "Amiri-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 11), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))]

    return _doc(story, x.get("receipt_no", "receipt"), lh)


def amendment_pdf(c: dict, a: dict, st: dict, lh: dict = None) -> bytes:
    """ملحق تعديل عقد العمل: قائمة التعديلات + توقيع الطرفين"""
    from reportlab.platypus import Spacer
    S = _styles()
    st_map = {"sent": "sent", "returned": "returned", "accepted": "employee_accepted", "issued": "issued"}
    sc = {"status": st_map.get(a.get("status"), "sent"), "_fp": a.get("_fp"), "_sig": a.get("_sig"), "_hash": a.get("_hash"), "issued_at": a.get("issued_at")}

    def story(W):
        P = lambda x, s_="p": _para(x, S[s_], W)
        org = st.get("first_party_org") or "جامعة الأحقاف – كلية التعليم عن بُعد"
        out = [P(f"ملحق تعديل رقم ({a['no']})", "t"), P(f"على عقد العمل رقم: {c['ref_no']}", "c"), Spacer(1, 6),
               P(f"يُلحق هذا الملحق بعقد العمل المبرم بين {org} (الطرف الأول) والسيد/ة {c.get('employee_name', '')} (الطرف الثاني)، "
                 "ويُعد جزءاً لا يتجزأ منه، وقد اتفق الطرفان على التعديلات الآتية:"),
               P("سبب / وصف التعديل:", "h"), P(a.get("note") or "—"), P("التعديلات:", "h")]
        out += [P(f"{i}. {x}") for i, x in enumerate(a.get("changes") or [], 1)]
        out += [Spacer(1, 4), P("وتبقى بقية بنود العقد الأصلي سارية دون تغيير، ويسري هذا الملحق من تاريخ تعميده."), Spacer(1, 14)]
        return out + sign_table(sc, W, S, who="الموظف", role="الطرف الثاني — الموظف", name=c.get("employee_name") or "")

    return _doc(story, f"amendment-{a['no']}-{c['ref_no']}", lh)
