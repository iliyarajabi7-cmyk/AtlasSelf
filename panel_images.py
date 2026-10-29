"""
عکس‌های پنل (سراسری؛ مدیر ربات فروش تعیین می‌کند و برای همه‌ی کاربران است):
ذخیره، لیست، حذف، و ساخت عکس نهایی (با جایگذاری پروفایل کاربر). بین master_bot و panel_bot مشترک است.

ساختار دیتابیس (داخل db["config"]):
    panel_imgs = { "<id>": {"ts": 1700000000.0, "w": 1080, "h": 1350,
                            "no_profile": False, "x": None, "y": None, "size": 200} }
فایل عکس‌ها: data/panelimg/<id>.jpg   (با HuggingFace هم sync می‌شوند)
عکس‌های ساخته‌شده‌ی موقت: data/panelimg_tmp/<random>.jpg
"""
from errlog import bug as _bug
import io
import os
import time
import uuid

from PIL import Image, ImageDraw, ImageOps

from db_store import load_db, save_db, mark_file_dirty

IMG_DIR = os.path.join("data", "panelimg")
TMP_DIR = os.path.join("data", "panelimg_tmp")
MAX_IMGS = 15
MAX_SIDE = 1280
DEFAULT_SIZE = 200


def img_file(iid):
    return os.path.join(IMG_DIR, f"{iid}.jpg")


def _cfg(db):
    c = db.get("config")
    if not isinstance(c, dict):
        c = db["config"] = {}
    return c


def list_imgs(db):
    """[(id, entry)] به ترتیب آپلود (شماره‌ی ۱، ۲، ۳ ...)."""
    d = (db.get("config") or {}).get("panel_imgs") or {}
    if not isinstance(d, dict):
        return []
    return sorted(d.items(), key=lambda kv: (kv[1].get("ts", 0), kv[0]))


def add_image(raw):
    """عکس را کوچک/تبدیل به JPEG می‌کند، ذخیره می‌کند. (iid, None) یا (None, پیام_خطا)"""
    try:
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        return None, "فایل ارسالی عکس معتبری نیست."
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    db = load_db()
    cur = _cfg(db).get("panel_imgs") or {}
    if len(cur) >= MAX_IMGS:
        return None, f"حداکثر {MAX_IMGS} عکس می‌توانی داشته باشی؛ اول یکی را حذف کن."
    iid = uuid.uuid4().hex[:8]
    path = img_file(iid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, "JPEG", quality=88, optimize=True)
    mark_file_dirty(path)
    cur = dict(cur)
    cur[iid] = {"ts": time.time(), "w": im.width, "h": im.height, "no_profile": False,
                "x": None, "y": None, "size": DEFAULT_SIZE}
    _cfg(db)["panel_imgs"] = cur
    save_db(db)
    return iid, None


def update_image(iid, **fields):
    db = load_db()
    cur = _cfg(db).get("panel_imgs") or {}
    if iid not in cur:
        return False
    e = dict(cur[iid])
    e.update(fields)
    cur = dict(cur)
    cur[iid] = e
    _cfg(db)["panel_imgs"] = cur
    save_db(db)
    return True


def delete_image(iid):
    db = load_db()
    cur = _cfg(db).get("panel_imgs") or {}
    if iid not in cur:
        return False
    cur = dict(cur)
    cur.pop(iid)
    _cfg(db)["panel_imgs"] = cur
    save_db(db)
    path = img_file(iid)
    try:
        os.remove(path)
    except OSError:
        pass
    mark_file_dirty(path, deleted=True)
    return True


def _circle(profile_bytes, size):
    p = Image.open(io.BytesIO(profile_bytes)).convert("RGB")
    p = ImageOps.fit(p, (size, size), method=Image.LANCZOS)
    big = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = big.resize((size, size), Image.LANCZOS)
    return p, mask


def compose(iid, entry, profile_bytes=None):
    """عکس نهایی را در TMP_DIR می‌سازد و نام فایل را برمی‌گرداند (None اگر عکس اصلی نبود)."""
    src = img_file(iid)
    if not os.path.exists(src):
        return None
    im = Image.open(src).convert("RGB")
    if (not entry.get("no_profile")) and profile_bytes and entry.get("x") is not None and entry.get("y") is not None:
        try:
            size = max(16, min(int(entry.get("size") or DEFAULT_SIZE), 4000))
            p, mask = _circle(profile_bytes, size)
            im.paste(p, (int(entry["x"]), int(entry["y"])), mask)
        except Exception as e:
            _bug(f"[PANEL-IMG] جایگذاری پروفایل ناموفق: {e!r}")
    os.makedirs(TMP_DIR, exist_ok=True)
    name = uuid.uuid4().hex[:16] + ".jpg"
    im.save(os.path.join(TMP_DIR, name), "JPEG", quality=90)
    return name


def cleanup_tmp(max_age=900):
    try:
        now = time.time()
        for fn in os.listdir(TMP_DIR):
            fp = os.path.join(TMP_DIR, fn)
            try:
                if now - os.path.getmtime(fp) > max_age:
                    os.remove(fp)
            except OSError:
                pass
    except OSError:
        pass
