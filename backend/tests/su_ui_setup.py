"""تهيئة بيانات معزولة لاختبار واجهة «رفع البرنامج الأسبوعي»: python3 su_ui_setup.py seed|clean  (الملف: /tmp/SUPTEST_ui.xlsx)"""
import sys
import test_schedule_upload as T

if sys.argv[1:] == ["clean"]:
    T._clean()
    print("cleaned")
else:
    g = T.ctx.__wrapped__() if hasattr(T.ctx, "__wrapped__") else T.ctx.__pytest_wrapped__.obj()
    c = next(g)
    TAG = T.TAG
    T1, T2, T3 = f"د/ علي صالح {TAG}", f"أ/ عمر محمد {TAG}", f"أ/ حسن سالم {TAG}"
    R1, R2 = f"قاعة {TAG} 901", f"قاعة {TAG} 902"
    a = {("السبت", 1): [f"فقه {TAG} -1", T1, R1], ("السبت", 3): [f"نحو {TAG}", T2, R1], ("الأحد", 1): [f"أصول {TAG}", T3, R2], ("الاثنين", 2): [f"النحو {TAG}", T2, R2]}
    b = {("السبت", 1): [f"نحو {TAG}", T1, R2], ("الأحد", 2): [f"فقه {TAG} - 1", T3, R1]}
    T.db.teacher_preferences.insert_one({"teacher_id": c["t"][T3], "max_daily_lectures": 3, "unavailable_periods": [{"day": "الأحد", "slot_number": 2}], "unavailable_days": [], "unavailable_slots": []})
    open("/tmp/SUPTEST_ui.xlsx", "wb").write(T._book([("م1 أ", "أ", a), ("م1 ب", "ب", b)]))
    f = T.db.faculties.find_one({"_id": T.ObjectId(c["fac"])})
    print("faculty:", f["name"], c["fac"], "| department: قسم SUPTEST | file: /tmp/SUPTEST_ui.xlsx")
