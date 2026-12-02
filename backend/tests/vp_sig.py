"""صورة توقيع PNG للاختبارات"""
import base64
import io

from PIL import Image, ImageDraw


def sig_payload(bio="verified"):
    im = Image.new("RGBA", (400, 150), (255, 255, 255, 0))
    ImageDraw.Draw(im).line([(20, 100), (120, 40), (220, 110), (380, 30)], fill=(0, 0, 0, 255), width=5)
    b = io.BytesIO()
    im.save(b, "PNG")
    return {"signature": "data:image/png;base64," + base64.b64encode(b.getvalue()).decode(), "biometric": bio, "device": "pytest"}


def ensure_first_party(VP, headers):
    """يرفع توقيعاً وختماً تجريبيين إن لم يوجدا (شرط إرسال العقد) ← يعيد دالة الاستعادة"""
    import requests
    st = requests.get(f"{VP}/settings", headers=headers).json()
    prev = {k: st.get(k) or "" for k in ("signatory_signature_id", "college_stamp_id")}
    if all(prev.values()):
        return lambda: None
    for kind in ("signature", "stamp"):
        assert requests.post(f"{VP}/settings/first-party/{kind}", json={"image": sig_payload()["signature"]}, headers=headers).status_code == 200

    def restore():
        from pymongo import MongoClient
        import os
        MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]].vp_settings.update_one({"_id": "main"}, {"$set": prev})
    return restore
