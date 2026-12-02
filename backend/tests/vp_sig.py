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
