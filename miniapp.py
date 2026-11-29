# -*- coding: utf-8 -*-
"""
miniapp.py — مینی‌اپ تلگرام اطلس‌سلف (صفحهٔ HTML + API) در یک فایل پایتون.

• صفحهٔ HTML مینی‌اپ داخل همین فایل (MINIAPP_HTML) است و روی /miniapp سرو می‌شود.
• همهٔ داده‌ها از دیتابیس کنار فایل‌ها (data/users/<id>.json و data/config.json) خوانده می‌شود
  و هر تغییر هم با db_store.update_user (همان قفل و همان فایل ربات‌ها) روی همان دیتابیس اعمال می‌شود.
• سایت ادمین (adminapp.py) هم روی /admin از همین نقطهٔ ورود سرو می‌شود.
• مسیرها:  GET /miniapp ، GET /logo ،
           POST /api/me ، /api/features ، /api/op ، /api/ops ، /api/photo ، /api/avatar ، /api/emoji
• دو روش اجرا (هر دو از همین کد):
    1) WSGI (cPanel/Passenger): passenger_wsgi.py مستقیم miniapp.wsgi_app را صدا می‌زند (بدون پروکسی داخلی).
    2) سرور مستقل: app.py خودش miniapp.serve_ports() را بالا می‌آورد؛ یا مستقیم  python miniapp.py
• python miniapp.py --export  ← فایل miniapp.html را از روی همین فایل می‌سازد (برای آپلود جدا در public_html).

نکته: اگر هاست به api.telegram.org دسترسی ندارد، متغیر TELEGRAM_API_BASE را روی یک رلهٔ دلخواه بگذار؛
و در هر حال اگر تلگرام در دسترس نبود، درخواست‌های مینی‌اپ معطل نمی‌مانند (فقط عکس پروفایل/ایموجی نمایش داده نمی‌شود).
"""
import os
import re
import sys
import json
import hmac
import time
import base64
import hashlib
import threading
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(_BASE_DIR)          # db_store مسیر data/ را نسبت به پوشهٔ جاری می‌خواند
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

import env_config as _env

_TOKEN_RE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")


def _log(msg):
    """لاگ امن: روی هاست‌هایی که خروجی ascii است هم هرگز کرش نمی‌کند."""
    try:
        text = _TOKEN_RE.sub("«توکن»", str(msg))
        try:
            print(text, flush=True)
        except UnicodeEncodeError:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(text.encode(enc, "replace").decode(enc, "replace"), flush=True)
    except Exception:
        pass


_VERSION = "2026-11-10-live"
_DATA_DIR = os.path.join(_BASE_DIR, "data")
_USERS_DIR = os.path.join(_DATA_DIR, "users")
_PHOTO_DIR = os.path.join(_DATA_DIR, "profile_tmp")   # عکس موقتِ پروفایل از مینی‌اپ؛ core_bot بعد از اعمال پاکش می‌کند
_CONFIG_FILE = os.path.join(_DATA_DIR, "config.json")
_LOCK_FILE = os.path.join(_DATA_DIR, ".lock")          # همان قفلی که db_store و ربات‌ها استفاده می‌کنند
_WAKE_FILE = os.path.join(_DATA_DIR, ".core_wake")

try:
    import fcntl
except ImportError:  # ویندوز
    fcntl = None

_db_mod = [None]
_db_err = [""]
_db_imp_lock = threading.Lock()
_fb_tlock = threading.RLock()


def _dbs():
    """db_store را یک‌بار import می‌کند و همهٔ مسیرهایش را «مطلق» می‌کند تا حتی اگر cwd پروسه عوض شد،
    مینی‌اپ و ربات‌ها روی همان پوشهٔ data/ کار کنند. اگر import نشد، None (و نوشتن با روش محلیِ هم‌قفل انجام می‌شود)."""
    if _db_mod[0] is not None:
        return _db_mod[0]
    with _db_imp_lock:
        if _db_mod[0] is not None:
            return _db_mod[0]
        try:
            import db_store as m
            m.DATA_DIR = _DATA_DIR
            m.USERS_DIR = _USERS_DIR
            m.MISC_DIR = os.path.join(_DATA_DIR, "misc")
            m.CONFIG_FILE = _CONFIG_FILE
            m.LOCK_FILE = _LOCK_FILE
            m.WAKE_FILE = _WAKE_FILE
            _db_mod[0] = m
            _db_err[0] = ""
        except Exception as ex:
            _db_err[0] = f"{type(ex).__name__}: {str(ex)[:120]}"
            _log(f"[BUG] miniapp: import db_store ناموفق: {_db_err[0]}")
    return _db_mod[0]


def _update_user(uid, fn):
    """خواندن‌-تغییر-نوشتن فایل «یک» کاربر. اول با db_store.update_user (قفل بین‌پروسه‌ای + صف HuggingFace)،
    و اگر db_store در دسترس نبود با همان قفل و همان نوشتن اتمیک (تا تغییر کاربر هیچ‌وقت گم نشود)."""
    key = str(int(uid))
    path = os.path.join(_USERS_DIR, f"{key}.json")
    with _fb_tlock:
        os.makedirs(_USERS_DIR, exist_ok=True)
        fd = open(_LOCK_FILE, "a+")
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_EX)
            cur = _json_file(path)
            if not isinstance(cur, dict):
                cur = {}
            fn(cur)
            tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(tmp, path)
            return cur
        finally:
            try:
                if fcntl:
                    fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                fd.close()


def _signal_core():
    """به core_bot خبر می‌دهد وضعیت یک سلف عوض شده تا همان لحظه آن را اعمال کند."""
    try:
        os.makedirs(_DATA_DIR, exist_ok=True)
        with open(_WAKE_FILE, "w") as f:
            f.write(str(time.time()))
    except Exception:
        pass

_TG_BASE = (_env.get("TELEGRAM_API_BASE") or "https://api.telegram.org").rstrip("/")
_tg_down_until = [0.0]


def _tg_is_down():
    return time.time() < _tg_down_until[0]


def _tg_open(url, timeout=5):
    """urlopen برای Bot API با «قطع‌کنندهٔ مدار»: اگر شبکه به تلگرام نمی‌رسد، ۴۵ ثانیه فوراً خطا می‌دهد
    تا درخواست‌های مینی‌اپ پشت تایم‌اوت تلگرام گیر نکنند."""
    if _tg_is_down():
        raise OSError("telegram unreachable (cooldown)")
    try:
        return urllib.request.urlopen(url, timeout=min(timeout, 5))
    except urllib.error.HTTPError:
        raise
    except Exception:
        _tg_down_until[0] = time.time() + 45
        raise


# ───── لوگو ─────
_LOGO_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"}


_BANNER_TYPES = {".gif": "image/gif", ".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def _find_banner():
    """تصویر بنر بالای مینی‌اپ: فایل miniapp_banner.* (gif ، webp ، png ، jpg) کنار app.py یا داخل assets/ ، static/ ، data/.
    اگر چند فرمت باشد اولویت با gif است (بنر متحرک)."""
    dirs = [_BASE_DIR] + [os.path.join(_BASE_DIR, d) for d in ("assets", "static", "data")]
    for ext in (".gif", ".webp", ".png", ".jpg", ".jpeg"):
        for d in dirs:
            fp = os.path.join(d, "miniapp_banner" + ext)
            if os.path.isfile(fp):
                return fp, ext
    return None


_CAT_SLUGS = ["cat_profile", "cat_message", "cat_security", "cat_media", "cat_voice", "cat_tools"]


def _find_cat_img(slug):
    """تصویر اختصاصی هر دسته‌بندی: فایل cat_xxx.* (webp ، png ، jpg ، gif) کنار app.py یا داخل assets/ ، static/ ، data/.
    نام‌ها: cat_profile ، cat_message ، cat_security ، cat_media ، cat_voice ، cat_tools"""
    if slug not in _CAT_SLUGS:
        return None
    dirs = [_BASE_DIR] + [os.path.join(_BASE_DIR, d) for d in ("assets", "static", "data")]
    for ext in (".webp", ".png", ".jpg", ".jpeg", ".gif"):
        for d in dirs:
            fp = os.path.join(d, slug + ext)
            if os.path.isfile(fp):
                return fp, ext
    return None


def _find_font():
    """فونت وزیرمتن: فایل Vazirmatn.woff2 کنار app.py یا داخل assets/ ، static/ ، data/."""
    dirs = [_BASE_DIR] + [os.path.join(_BASE_DIR, d) for d in ("assets", "static", "data")]
    for d in dirs:
        fp = os.path.join(d, "Vazirmatn.woff2")
        if os.path.isfile(fp):
            return fp
    return None


def _find_logo():
    """لوگوی پروژه را بدون هیچ تغییری پیدا می‌کند: اولویت با miniapp_logo.* ، بعد هر فایلی که اسمش logo دارد
    (کنار app.py یا داخل assets/ ، static/ ، data/). اگر نبود None (مینی اپ بدون لوگو هم درست نمایش داده می‌شود)."""
    dirs = [_BASE_DIR] + [os.path.join(_BASE_DIR, d) for d in ("assets", "static", "data")]
    cands = []
    for d in dirs:
        try:
            for fn in sorted(os.listdir(d)):
                ext = os.path.splitext(fn)[1].lower()
                low = fn.lower()
                if ext in _LOGO_TYPES and "logo" in low:
                    cands.append((0 if low.startswith("miniapp_logo") else 1, os.path.join(d, fn), ext))
        except OSError:
            continue
    cands.sort(key=lambda c: c[0])
    return (cands[0][1], cands[0][2]) if cands else None



def _json_file(path):
    """همیشه مستقیم از روی دیسک می‌خواند (هیچ کشی در کار نیست)، پس آخرین تغییرِ ربات‌ها همان لحظه دیده می‌شود."""
    for i in (0, 1):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except Exception:
            if i == 0:
                time.sleep(0.05)   # احتمال خواندن هم‌زمان با جایگزینی فایل
    return None


def _bot_tokens():
    """توکن ربات‌هایی که مینی‌اپ از آن‌ها باز می‌شود: مستر و پنل + (اختیاری) MINIAPP_BOT_TOKENS با جداکنندهٔ کاما."""
    toks = []
    for name in ("MASTER_BOT_TOKEN", "PANEL_BOT_TOKEN"):
        t = _env.get(name)
        if t and t not in toks:
            toks.append(t)
    for t in (_env.get("MINIAPP_BOT_TOKENS") or "").replace(";", ",").split(","):
        t = t.strip()
        if t and t not in toks:
            toks.append(t)
    return toks


def _auth(init_data, max_age=86400):
    """اعتبارسنجی initData مینی اپ تلگرام (HMAC). خروجی: (کاربر یا None ، دلیل شکست).
    دلیل‌ها: no_init / bad_format / no_tokens / bad_hash / expired"""
    if not init_data:
        return None, "no_init"
    try:
        pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        got = pairs.pop("hash", "")
        if not got:
            return None, "bad_format"
        toks = _bot_tokens()
        if not toks:
            return None, "no_tokens"
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        ok = False
        for tok in toks:
            secret = hmac.new(b"WebAppData", tok.encode(), hashlib.sha256).digest()
            calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
            if hmac.compare_digest(calc, got):
                ok = True
                break
        if not ok:
            return None, "bad_hash"
        if time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None, "expired"
        user = json.loads(pairs.get("user", "{}"))
        if isinstance(user, dict) and user.get("id"):
            return user, ""
        return None, "bad_format"
    except Exception:
        return None, "bad_format"


def _verify_init_data(init_data, max_age=86400):
    """سازگار با کد قبلی: فقط خودِ کاربر (یا None)."""
    return _auth(init_data, max_age)[0]


_IRAN_TZ = timezone(timedelta(hours=3, minutes=30))
_inv_cache = {"ts": 0.0, "map": {}}
_bot_cache = {"ts": 0.0, "name": "", "busy": False}
_bot_lock = threading.Lock()


def _invite_counts():
    """تعداد زیرمجموعه‌ی موفق هر کاربر (دقیقاً مثل منوی «شارژ رایگان» ربات: invited_by + fjoin_passed). هر ۶۰ ثانیه یک‌بار محاسبه می‌شود."""
    now = time.time()
    if now - _inv_cache["ts"] < 60:
        return _inv_cache["map"]
    m = {}
    try:
        names = os.listdir(_USERS_DIR)
    except OSError:
        names = []
    for fn in names:
        if not fn.endswith(".json"):
            continue
        rec = _json_file(os.path.join(_USERS_DIR, fn))
        if isinstance(rec, dict) and rec.get("invited_by") and rec.get("fjoin_passed"):
            k = str(rec["invited_by"])
            m[k] = m.get(k, 0) + 1
    _inv_cache.update(ts=now, map=m)
    return m


def _master_refresh():
    name = ""
    tok = _env.get("MASTER_BOT_TOKEN")
    if tok:
        try:
            with _tg_open(f"{_TG_BASE}/bot{tok}/getMe", timeout=4) as r:
                name = (json.loads(r.read()).get("result") or {}).get("username") or ""
        except Exception:
            name = ""
    with _bot_lock:
        _bot_cache["busy"] = False
        if name:
            _bot_cache.update(ts=time.time(), name=name)
        else:   # ۱۰ دقیقه بعد دوباره تلاش
            _bot_cache["ts"] = time.time() - 86400 + 600


def _master_username():
    """یوزرنیم ربات مستر (برای لینک دعوت). هرگز درخواست را معطل نمی‌کند: مقدار کش‌شده (یا AtlasSelfBot) فوراً برمی‌گردد
    و به‌روزرسانی از getMe در پس‌زمینه انجام می‌شود."""
    now = time.time()
    with _bot_lock:
        if now - _bot_cache["ts"] >= 86400 and not _bot_cache["busy"]:
            _bot_cache["busy"] = True
            threading.Thread(target=_master_refresh, daemon=True, name="tg-getme").start()
        return _bot_cache["name"] or "AtlasSelfBot"


_ACTIVATION_COST = 30   # همان ACTIVATION_COST در master_bot.py (هزینه‌ی فعال‌سازی / لاگین مجدد)
_avatar_cache = {}


def _tg_api(tok, method, params, timeout=5):
    url = f"{_TG_BASE}/bot{tok}/{method}?" + urllib.parse.urlencode(params)
    with _tg_open(url, timeout=timeout) as r:
        return json.loads(r.read())


def _avatar_bytes(uid):
    """عکس پروفایل واقعی کاربر از طریق Bot API (وقتی photo_url در initData نیست). کش یک‌ساعته؛ None اگر عکسی نبود/در دسترس نبود."""
    hit = _avatar_cache.get(uid)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    data = None
    for name in ("MASTER_BOT_TOKEN", "PANEL_BOT_TOKEN"):
        tok = _env.get(name)
        if not tok:
            continue
        try:
            photos = (_tg_api(tok, "getUserProfilePhotos", {"user_id": uid, "limit": 1}).get("result") or {}).get("photos") or []
            if not photos:
                continue
            sizes = sorted(photos[0], key=lambda x: x.get("width", 0))
            pick = next((x for x in sizes if x.get("width", 0) >= 160), sizes[-1])
            path = (_tg_api(tok, "getFile", {"file_id": pick["file_id"]}).get("result") or {}).get("file_path")
            if not path:
                continue
            with _tg_open(f"{_TG_BASE}/file/bot{tok}/{path}", timeout=6) as r:
                data = r.read(400000)
            if data:
                break
        except Exception:
            continue
    if data is None and _tg_is_down():
        return None
    if len(_avatar_cache) > 500:
        _avatar_cache.clear()
    _avatar_cache[uid] = (time.time(), data)
    return data


_emoji_cache = {}
_EMOJI_MAX_LIST = 200          # سقف تعداد ایموجی در پاسخ api/me (ثبت تا ۱۰۰۰۰ مورد ممکن است)


def _user_emojis(rec):
    """ایموجی‌های پریمیوم ثبت‌شده‌ی «همین کاربر» از فایل خودش (premium_emoji_map در data/users/<id>.json).
    خروجی: [{id, t: متن/ایموجی عادی ثبت‌شده، fb: ایموجی عادی معادل}]"""
    m = rec.get("premium_emoji_map") if isinstance(rec, dict) else None
    out = []
    if isinstance(m, dict):
        for trig, info in m.items():
            if isinstance(info, dict) and info.get("id") and str(trig):
                out.append({"id": str(info["id"]), "t": str(trig), "fb": str(info.get("fallback") or "")})
    return out


def _u16len(t):
    return len(str(t).encode("utf-16-le")) // 2


def _ents_c(text, ents):
    """entityهای ایموجی پریمیوم یک متن → [[offset, length, id], ...] (offset بر اساس UTF-16 مثل خود تلگرام و جاوااسکریپت).
    فقط موارد معتبر و بدون هم‌پوشانی؛ برای نمایش همان ایموجی پریمیوم در مینی‌اپ."""
    out, n, last = [], _u16len(text), 0
    if not isinstance(ents, (list, tuple)):
        return out
    rows = []
    for e in ents:
        try:
            if isinstance(e, dict) and e.get("custom_emoji_id"):
                rows.append((int(e["offset"]), int(e["length"]), str(e["custom_emoji_id"])))
        except Exception:
            continue
    for o, l, cid in sorted(rows):
        if o < last or l <= 0 or o + l > n or not cid.isdigit():
            continue
        out.append([o, l, cid])
        last = o + l
    return out


def _clip(text, ents, n=1500):
    text = str(text or "")
    if len(text) > n:
        text = text[:n] + "…"
        lim = _u16len(text[:-1])
        ents = [e for e in (ents or []) if isinstance(e, dict) and _safe_int(e.get("offset"), 10**9) + _safe_int(e.get("length"), 10**9) <= lim]
    return text, ents or []


def _safe_int(v, d=0):
    try:
        return int(v)
    except Exception:
        return d


def _emap_ents(text, emap):
    """تریگرهای ثبت‌شده‌ی «ثبت ایموجی» داخل متن (مثل emap_entities در core_bot): برای متن‌هایی که entity ذخیره‌شده ندارند."""
    out, i, n, u = [], 0, len(text), 0
    items = [(t, v) for t, v in emap.items() if t and isinstance(v, dict) and v.get("id")] if isinstance(emap, dict) else []
    while i < n:
        hit = None
        for trg, info in items:
            if not text.startswith(trg, i):
                continue
            if any(c.isalpha() for c in trg):
                a = i + len(trg)
                if not ((i == 0 or text[i - 1].isspace()) and (a >= n or text[a].isspace())):
                    continue
            hit = (trg, info)
            break
        if hit:
            tl = _u16len(hit[0])
            out.append({"type": "CUSTOM_EMOJI", "offset": u, "length": tl, "custom_emoji_id": str(hit[1]["id"])})
            i += len(hit[0])
            u += tl
        else:
            u += 2 if ord(text[i]) > 0xFFFF else 1
            i += 1
    return out


def _all_emoji_ids(rec):
    """همه‌ی آیدی‌های ایموجی پریمیومی که «خودِ همین کاربر» در دیتابیسش دارد: لیست ایموجی + منشی + محتوا + کامنت اول + بنرها."""
    ids = {e["id"] for e in _user_emojis(rec)}
    if not isinstance(rec, dict):
        return ids

    def grab(ents):
        for e in (ents if isinstance(ents, (list, tuple)) else []):
            if isinstance(e, dict) and e.get("custom_emoji_id"):
                ids.add(str(e["custom_emoji_id"]))
    grab(rec.get("monshi_entities"))
    grab(rec.get("first_comment_entities"))
    ce = rec.get("content_ents")
    for v in (ce.values() if isinstance(ce, dict) else []):
        grab(v)
    bs = rec.get("tabchi_banners")
    for b in (bs.values() if isinstance(bs, dict) else []):
        if isinstance(b, dict):
            grab(b.get("entities"))
    return ids


def _banners_payload(rec):
    """بنرهای ثبت‌شده با همان بخش‌هایی که پنل دارد: محتوا (با ایموجی پریمیوم) ، حالت ارسال ، چت‌های ثبت‌شده و زمان هر کدام."""
    bs = rec.get("tabchi_banners")
    if not isinstance(bs, dict):
        return []
    emap = rec.get("premium_emoji_map") if rec.get("premium_emoji_status") else {}
    out = []
    for n in sorted(bs.keys(), key=lambda x: _safe_int(x))[:_LIST_MAX]:
        b = bs[n]
        if not isinstance(b, dict):
            continue
        text = str(b.get("text") or "")
        ents = b.get("entities") or []
        if not ents and emap:
            ents = _emap_ents(text, emap)
        text, ents = _clip(text, ents)
        mt = b.get("media_type")
        tg = b.get("targets") if isinstance(b.get("targets"), dict) else {}
        targets = []
        for cid, ti in list(tg.items())[:200]:
            if isinstance(ti, dict):
                targets.append({"id": str(cid), "t": str(ti.get("title") or cid)[:60], "i": _safe_int(ti.get("interval"))})
            else:
                targets.append({"id": str(cid), "t": str(cid), "i": _safe_int(ti)})
        out.append({"n": str(n), "text": text, "e": _ents_c(text, ents),
                    "media": (_MEDIA_LABELS.get(mt, "رسانه") if mt else ""),
                    "mode": str(b.get("mode") or "کپی"), "targets": targets})
    return out


_MEDIA_LABELS = {"photo": "عکس", "video": "ویدیو", "document": "فایل", "animation": "گیف", "audio": "آهنگ", "voice": "ویس", "video_note": "ویدیو گرد", "sticker": "استیکر"}


def _emoji_bytes(cid):
    """تصویر یک ایموجی پریمیوم از Bot API: webp (ثابت) ، webm (ویدیویی) ، یا thumbnail برای tgs. خروجی (content_type, bytes) یا None. کش در حافظه."""
    hit = _emoji_cache.get(cid)
    if hit:
        return hit
    res = None
    for name in ("MASTER_BOT_TOKEN", "PANEL_BOT_TOKEN") * 2:   # هر توکن تا دو بار امتحان می‌شود تا خطای لحظه‌ای باعث نبودن شکل ایموجی نشود
        tok = _env.get(name)
        if not tok:
            continue
        try:
            st = (_tg_api(tok, "getCustomEmojiStickers", {"custom_emoji_ids": json.dumps([cid])}).get("result") or [None])[0]
            if not st:
                continue
            if st.get("is_video"):
                fid, ctype = st.get("file_id"), "video/webm"
            elif st.get("is_animated"):
                fid, ctype = (st.get("thumbnail") or {}).get("file_id"), "image/webp"
            else:
                fid, ctype = st.get("file_id"), "image/webp"
            if not fid:
                continue
            path = (_tg_api(tok, "getFile", {"file_id": fid}).get("result") or {}).get("file_path")
            if not path:
                continue
            with _tg_open(f"{_TG_BASE}/file/bot{tok}/{path}", timeout=8) as r:
                data = r.read(600000)
            if data:
                res = (ctype, data)
                break
        except Exception:
            continue
    if res:
        if len(_emoji_cache) > 400:
            _emoji_cache.clear()
        _emoji_cache[cid] = res
    return res


def _parse_ts(v):
    """paused_at ممکن است عدد (unix) یا رشته‌ی «YYYY-MM-DD HH:MM:SS» (به وقت ایران) باشد."""
    if isinstance(v, (int, float)) and v > 0:
        return int(v)
    if isinstance(v, str) and v:
        try:
            return int(datetime.strptime(v, "%Y-%m-%d %H:%M:%S").replace(tzinfo=_IRAN_TZ).timestamp())
        except Exception:
            return None
    return None


def _account_payload(user):
    """فقط اطلاعات غیرحساس خود کاربر؛ شماره فقط ۴ رقم آخر، و سشن هرگز برنمی‌گردد.
    هر چیزی که در دیتابیس نیست، در خروجی هم نیست (مقدار ساختگی گذاشته نمی‌شود)."""
    uid = int(user["id"])
    rec = _json_file(os.path.join(_USERS_DIR, f"{uid}.json"))
    out = {"ok": True, "master": _master_username(), "account": None, "now": int(time.time()),
           "user": {"id": uid, "first_name": user.get("first_name") or "", "last_name": user.get("last_name") or "",
                    "username": user.get("username") or "", "photo_url": user.get("photo_url") or ""}}
    if not (isinstance(rec, dict) and rec):
        return out
    # اگر initData نام/یوزرنیم نداشت، از اطلاعاتی که موقع ثبت‌نام ذخیره شده پر می‌شود
    if not out["user"]["first_name"] and rec.get("first_name"):
        out["user"]["first_name"] = str(rec.get("first_name"))
    if not out["user"]["username"] and rec.get("username"):
        out["user"]["username"] = str(rec.get("username")).lstrip("@")
    _em = _user_emojis(rec)
    out["emojis"] = _em[:_EMOJI_MAX_LIST]
    out["emojis_total"] = len(_em)
    out["emojis_on"] = bool(rec.get("premium_emoji_status"))
    cfg = _json_file(_CONFIG_FILE) or {}
    try:
        drain = int((cfg.get("module_prices") or {}).get("full_package", 3))
    except Exception:
        drain = 3
    try:
        price = int(cfg.get("price_per_mah", 20))
    except Exception:
        price = 20
    mah = int(rec.get("mah_balance", 0) or 0)
    status = rec.get("status", "inactive")
    now_ts = int(time.time())
    now = datetime.now(_IRAN_TZ)
    # تست رایگان ماهانه (۱۰۰ میلی‌آمپر، هر ۳۰ روز)
    test = {"available": True, "days_left": 0, "mah": 100, "last_ts": None}
    lt = rec.get("last_test_date")
    if lt:
        try:
            dt = datetime.strptime(lt, "%Y-%m-%d %H:%M:%S").replace(tzinfo=_IRAN_TZ)
            test["last_ts"] = int(dt.timestamp())
            if (now - dt).days < 30:
                test.update(available=False, days_left=30 - (now - dt).days)
        except Exception:
            pass
    # زمان باقی‌مانده / انقضا: دقیقاً مثل حلقه‌ی کسر ساعتی core_bot — هر ۳۶۰۰ ثانیه از last_drain_time به اندازه‌ی drain کم می‌شود
    # و وقتی موجودی کمتر از drain شد سلف خودکار خاموش می‌شود. فقط وقتی سلف «فعال» است مصرف و انقضا معنی دارد.
    expires_ts = remaining_sec = None
    if status == "active" and drain > 0:
        ld = rec.get("last_drain_time")
        base = int(ld) if isinstance(ld, (int, float)) and ld > 0 else now_ts
        expires_ts = max(base + 3600 * (mah // drain + 1), now_ts)
        remaining_sec = expires_ts - now_ts
    paused_ts = _parse_ts(rec.get("paused_at")) if status == "paused" else None
    digits = "".join(ch for ch in str(rec.get("phone") or "") if ch.isdigit())
    dev = " · ".join(x for x in (str(rec.get("device_model") or ""), str(rec.get("system_version") or "")) if x)
    blocked = {str(x) for x in (cfg.get("blocked_users") or [])}
    out["account"] = {
        "status": status,
        "connected": bool(rec.get("session")) and not rec.get("session_revoked"),
        "revoked": bool(rec.get("session_revoked")),
        "blocked": str(uid) in blocked,
        "phone_tail": digits[-4:] if len(digits) >= 4 else "",
        "device": dev,
        "mah": mah, "drain": drain, "price": price, "activation_cost": _ACTIVATION_COST,
        "expires_ts": expires_ts, "remaining_sec": remaining_sec, "paused_ts": paused_ts,
        "join_date": rec.get("join_date") or "",
        "invited_by": rec.get("invited_by") or None,
        "invites": _invite_counts().get(str(uid), 0), "invite_reward": 100,
        "test": test,
    }
    _po, _pn = _power_flags(rec, str(uid) in blocked)
    out["account"]["can_power_off"], out["account"]["can_power_on"] = _po, _pn
    return out


# ───── API تنظیمات و عملیات (مینی‌اپ) ─────
# فقط عملیاتی که واقعاً در کد پشتیبانی می‌شود اینجا ثبت شده؛ بقیه‌ی قابلیت‌ها «ops» ندارند و در مینی‌اپ کنترلی برایشان نمایش داده نمی‌شود.
# هر کدام دقیقاً همان نوشتنی را انجام می‌دهد که دکمه‌ی متناظر در panel_bot / master_bot انجام می‌دهد؛ core_bot با حلقه‌ی همگام‌سازی (~۱ ثانیه) خودش برمی‌دارد.
_FEATURE_TOGGLES = {   # کلید قابلیت مینی‌اپ: (کلید دیتابیس, پیش‌فرض وقتی کلید نیست, برچسب)
    "p_filter":        ("filter_status", False, "فیلتر کلمات"),
    "p_autoreply":     ("auto_reply_status", False, "پاسخ‌خودکار"),
    "p_react":         ("auto_react_status", False, "ریکت خودکار"),
    "p_forcejoin":     ("force_join_status", False, "عضویت اجباری"),
    "p_monshi":        ("monshi_status", False, "منشی"),
    "p_tabchi":        ("tabchi_status", False, "تبچی"),
    "p_comment":       ("first_comment_status", False, "کامنت اول"),
    "p_locks":         ("locks_pv", False, "قفل پیوی"),
    "p_premium_emoji": ("premium_emoji_status", False, "تبدیل خودکار به ایموجی پریمیوم"),
}
_FEATURE_COUNTS = {    # قابلیت: (کلید دیتابیس لیست, برچسب)
    "p_filter": ("global_filter_words", "کلمه‌ی فیلترشده"),
    "p_autoreply": ("auto_reply_words", "پاسخ ثبت‌شده"),
    "p_content": ("content_words", "محتوای ثبت‌شده"),
    "p_tabchi": ("tabchi_banners", "بنر ثبت‌شده"),
    "p_comment": ("first_comment_channels", "کانال در لیست"),
    "p_forcejoin": ("force_join_channels", "کانال اجباری"),
    "p_premium_emoji": ("premium_emoji_map", "ایموجی ثبت‌شده"),
    "p_react": ("auto_react", "ریکت ثبت‌شده"),
    "p_nosy": ("nosy_list", "نفر در لیست"),
}
_STATS = {   # قابلیت: [(برچسب, کلید دیتابیس)]
    "p_autoreply": [("تعداد پاسخ‌ها", "auto_reply_words")],
    "p_react": [("تعداد ریکت‌ها", "auto_react")],
    "p_friend": [("دوست‌ها", "friends"), ("دشمن‌ها", "enemies")],
    "p_content": [("محتواهای ثبت‌شده", "content_words")],
    "p_premium_emoji": [("ایموجی ثبت‌شده", "premium_emoji_map")],
    "p_locks": [("معاف از قفل پیوی", "locks_pv_exceptions")],
    "p_filter": [("کلمات ثبت‌شده", "global_filter_words")],
}
# ───── ساختار هر بخش پنل در مینی‌اپ: همان دکمه‌ها/لیست‌های panel_bot (کلید دیتابیس هم‌نام با دکمه‌ی پنل) ─────
def _T(i, path, label, dflt=False, session=None):
    return {"id": i, "path": path, "label": label, "def": dflt, "session": session}


def _O(*vals):
    return [{"v": v, "l": str(v)} for v in vals]


def _OL(pairs):
    return [{"v": v, "l": l} for v, l in pairs]


_FONTS = [(1, "12345"), (2, "𝟏𝟐𝟑𝟒𝟓"), (3, "¹²³⁴⁵"), (4, "₁₂₃₄₅"), (5, "۱۲۳۴۵"), (6, "❶❷❸❹❺"), (7, "①②③④⑤"), (8, "𝟙𝟚𝟛𝟜𝟝"), (9, "𝟭𝟮𝟯𝟰𝟱"), (10, "𝟷𝟸𝟹𝟺𝟻"), (11, "１２３４５")]
_TEXT_MODES = ["بولد", "کج", "مونو", "خط‌خورده", "زیرخط", "اسپویلر", "تدریجی"]


_LOCK_TYPES = ["لینک", "یوزرنیم", "عکس", "ریپلای", "استیکر", "گیف", "فوروارد", "هایدلینک"]   # ترتیب نمایش در مینی‌اپ
_ACTION_TYPES = ["تایپ", "ویس", "عکس", "ویدیو", "گرد", "سند", "بازی", "استیکر"]
_PANEL = {   # groups = دکمه‌های روشن/خاموش ، lists = لیست + دکمه‌ی پاکسازی ، choice = انتخاب یکی ، info = نمایش فقط‌خواندنی
    "p_locks": {"groups": [{"title": "", "hint": "",
                            "items": [_T(f"t{i}", f"locks_pv_types.{n}", "قفل " + ("GIF" if n == "گیف" else n)) for i, n in enumerate(_LOCK_TYPES)]}],
                "lists": [{"id": "exc", "title": "لیست استثناها", "kind": "exc", "key": "locks_pv_exceptions",
                           "clear": [("locks_pv_exceptions", []), ("locks_pv_exception_names", {})],
                           "empty": "هنوز کسی به لیست استثنا اضافه نشده.", "add": ".افزودن استثنا (یوزرنیم یا آیدی عددی)"}]},
    "p_filter": {"lists": [{"id": "w", "title": "کلمات فیلترشده", "kind": "plain", "key": "global_filter_words",
                            "clear": [("global_filter_words", [])], "empty": "هنوز کلمه‌ای فیلتر نشده."}]},
    "p_autoreply": {"lists": [{"id": "r", "title": "لیست پاسخ‌ها (کلمه ⬅ پاسخ)", "kind": "map", "key": "auto_reply_words",
                               "clear": [("auto_reply_words", {})], "empty": "هنوز پاسخی ثبت نشده."}]},
    "p_forcejoin": {"lists": [{"id": "c", "title": "لیست عضویت اجباری", "kind": "fj", "key": "force_join_channels",
                               "clear": [("force_join_channels", [])], "empty": "هنوز چیزی اضافه نشده."}]},
    "p_react": {"lists": [{"id": "r", "title": "لیست ریکت‌ها", "kind": "react", "key": "auto_react",
                           "clear": [("auto_react", {})], "empty": "هنوز کسی به لیست ریکت‌ها اضافه نشده."}]},
    "p_readall": {"groups": [{"title": "چت‌هایی که سین می‌خورند", "items": [
        _T("contacts", "auto_seen.contacts", "مخاطبین"), _T("strangers", "auto_seen.strangers", "غریبه‌ها")]}]},
    "p_guard": {"groups": [{"title": "", "grid": True,
                            "items": [_T("pvd", "guardian_config.pv.delete", "ذخیره حذف پیوی"), _T("pve", "guardian_config.pv.edit", "ذخیره ویرایش پیوی"),
                                      _T("gd", "guardian_config.group.delete", "ذخیره حذف گروه"), _T("ge", "guardian_config.group.edit", "ذخیره ویرایش گروه"),
                                      _T("pvt", "guardian_config.pv.ttl", "ذخیره عکس/ویدیو تایمی")]}],
                "lists": [{"id": "g", "title": "گروه‌های تحت نظارت", "kind": "plain", "key": "guardian_targets",
                           "clear": [("guardian_targets", [])], "empty": "لیست خالی است؛ یعنی نگهبان روی همه‌ی گروه‌ها فعال است."}]},
    "p_action": {"choices": [{"id": "act", "path": "action_pv", "title": "اکشن در پیوی", "options": _O(*_ACTION_TYPES), "toggle_same": True}],
                 "groups": [{"title": "", "btn": True, "items": [_T("online", "always_online_status", "همیشه آنلاین")]}]},
    "p_comment": {"info": [("first_comment_text", "متن کامنت", "کامنت اول 🥇", "first_comment_entities")],
                  "lists": [{"id": "ch", "title": "کانال‌های ثبت‌شده", "kind": "chan", "key": "first_comment_channels",
                             "clear": [("first_comment_channels", [])], "empty": "هنوز کانالی ثبت نشده."}]},
    "p_content": {"lists": [{"id": "c", "title": "لیست محتواها (دستور ⬅ متن)", "kind": "map", "key": "content_words", "ents": "content_ents",
                             "clear": [("content_words", {}), ("content_ents", {})], "empty": "هنوز محتوایی ثبت نشده."}]},
    "p_monshi": {"info": [("monshi_text", "متن منشی", "سلام! در اسرع وقت پاسخ می‌دهم. 🌹", "monshi_entities"), ("monshi_delay", "تایم ارسال دوباره (ثانیه)", 60)]},
    "p_tabchi": {"groups": [{"title": "", "items": [_T("antirip", "tabchi_antirip", "ضد ریپ / فاصله امن", True)]}],
                 "lists": [{"id": "b", "title": "بنرهای ثبت‌شده", "kind": "banners", "key": "tabchi_banners",
                            "clear": [("tabchi_banners", {})], "empty": "هنوز هیچ بنری ثبت نشده."}]},
    "p_textmode": {"choices": [{"id": "mode", "path": "text_mode", "title": "استایل پیام‌ها", "options": _O(*_TEXT_MODES), "off": "❌ خاموش کردن استایل"}]},
    "p_profile": {"groups": [{"title": "", "items": [_T("namefont", "name_font_status", "فونت چرخشی اسم", False, "name_font_session")]}]},   # روشن/خاموش بالای بخش مدیریت پروفایل؛ هر بار روشن‌شدن یک session تازه می‌سازد تا سلف «نام» فعلی را از نو بگیرد
    "p_clock": {"groups": [{"title": "روشن/خاموش", "items": [_T("name", "clock_status", "ساعت اسم", False, "clock_session"), _T("bio", "bio_clock_status", "ساعت بیو", False, "bio_clock_session")]}],
                "choices": [{"id": "font", "attach": "name", "path": "font", "def": 1, "title": "فونت ساعت اسم", "options": _OL(_FONTS), "activate": ("clock_status", "clock_session")},
                            {"id": "bfont", "attach": "bio", "path": "bio_font", "def": 1, "title": "فونت ساعت بیو", "options": _OL(_FONTS), "activate": ("bio_clock_status", "bio_clock_session")},
                            {"id": "colon", "after": True, "path": "clock_colon", "def": 0, "title": "نوع دو نقطه", "options": _OL([(0, ":"), (1, "⦂"), (2, "بدون دو نقطه")])},
                            {"id": "h12", "after": True, "path": "clock_12h", "def": False, "title": "فرمت ساعت", "options": _OL([(False, "۲۴ ساعته"), (True, "۱۲ ساعته")])}]},
    "p_friend": {"lists": [
        {"id": "f", "title": "لیست دوست", "kind": "people", "key": "friends", "clear": [("friends", {})], "empty": "هنوز دوستی تنظیم نشده."},
        {"id": "e", "title": "لیست دشمن", "kind": "people", "key": "enemies", "clear": [("enemies", {})], "empty": "هنوز دشمنی تنظیم نشده."},
        {"id": "fr", "title": "جواب‌های دوست", "kind": "freplies", "key": "friend_replies", "clear": [("friend_replies", [])], "empty": "هنوز جوابی برای دوست‌ها ثبت نشده."},
        {"id": "er", "title": "جواب‌های دشمن", "kind": "ereplies", "key": "enemy_replies", "clear": [("enemy_replies", [])], "empty": "هنوز جوابی برای دشمن‌ها ثبت نشده."}]},
    "p_spam": {"lists": [{"id": "s", "title": "اسپم‌های در حال اجرا", "kind": "spams", "key": "active_spams", "clear": None,
                          "empty": "الان هیچ اسپمی در حال اجرا نیست."}]},
    "p_nosy": {"lists": [{"id": "n", "title": "فضول‌ها (جدیدترین‌ها)", "kind": "nosy", "key": "nosy_list", "clear": None,
                          "empty": "هنوز فضولی ثبت نشده."}]},
}
_LIST_MAX = 100


def _pget(d, path, dflt=None):
    for p in path.split("."):
        if not isinstance(d, dict) or p not in d:
            return dflt
        d = d[p]
    return d


def _pset(d, path, val):
    ps = path.split(".")
    for p in ps[:-1]:
        n = d.get(p)
        if not isinstance(n, dict):
            n = {}
            d[p] = n
        d = n
    d[ps[-1]] = val


def _list_items(ls, rec):
    """آیتم‌های یک لیست دقیقاً از همان کلید دیتابیسی که پنل می‌خواند. خروجی: (آیتم‌ها, تعداد کل)"""
    v, kind, out = rec.get(ls["key"]), ls["kind"], []
    seq = v if isinstance(v, (list, tuple, set)) else []
    dct = v if isinstance(v, dict) else {}
    if kind == "plain":
        out = [{"t": str(x)} for x in seq]
    elif kind == "map":
        ek = rec.get(ls.get("ents")) if ls.get("ents") else None
        ek = ek if isinstance(ek, dict) else {}
        emap_ = rec.get("premium_emoji_map") if rec.get("premium_emoji_status") else {}
        for k, r in dct.items():
            it = {"t": str(k), "s": str(r)}
            if emap_:   # اگه «کلمه» ایموجی ثبت‌شده داشته باشد، شکل ایموجی پریمیوم نشان داده می‌شود
                _te = _emap_ents(it["t"], emap_)
                if _te:
                    _t1, _e1 = _clip(it["t"], _te)
                    it["t"], it["te"] = _t1, _ents_c(_t1, _e1)
            if ek.get(k):
                _t2, _e2 = _clip(str(r), ek.get(k))
                it["s"], it["se"] = _t2, _ents_c(_t2, _e2)
            elif emap_:
                _se = _emap_ents(it["s"], emap_)
                if _se:
                    _t2, _e2 = _clip(it["s"], _se)
                    it["s"], it["se"] = _t2, _ents_c(_t2, _e2)
            out.append(it)
    elif kind == "exc":
        names = rec.get("locks_pv_exception_names")
        names = names if isinstance(names, dict) else {}
        for e in seq:
            nm = names.get(str(e))
            out.append({"t": str(nm or e), "s": str(e) if nm else ""})
    elif kind == "chan":
        out = [{"t": str(c) if str(c).lstrip("-").isdigit() else "@" + str(c)} for c in seq]
    elif kind == "fj":
        for c in seq:
            if isinstance(c, dict):
                out.append({"t": str(c.get("label") or c.get("link") or ""), "s": str(c.get("link") or "")})
    elif kind == "react":
        for info in dct.values():
            if isinstance(info, dict):
                out.append({"t": ("@" + str(info["username"])) if info.get("username") else str(info.get("name") or "؟"), "s": str(info.get("value") or "")})
    elif kind == "nosy":
        rows = sorted((x for x in dct.values() if isinstance(x, dict)), key=lambda x: x.get("ts", 0), reverse=True)
        out = [{"t": str(x.get("name") or "بدون نام")[:30], "s": ("@" + str(x["username"])) if x.get("username") else "بدون یوزرنیم"} for x in rows]
    elif kind == "people":
        out = [{"t": str(x.get("name") or "بدون نام")[:25], "s": ("@" + str(x["username"])) if x.get("username") else "بدون یوزرنیم"} for x in dct.values() if isinstance(x, dict)]
    elif kind in ("freplies", "ereplies"):
        r0 = rec.get("friend_replies" if kind == "freplies" else "enemy_replies")
        if r0 is None:
            r0 = _default_replies("DEFAULT_FRIEND_REPLIES" if kind == "freplies" else "DEFAULT_ENEMY_REPLIES")
        emap_ = rec.get("premium_emoji_map") if rec.get("premium_emoji_status") else {}
        out = []
        for r in r0:   # جواب‌هایی که ایموجی ثبت‌شده دارند با شکل ایموجی پریمیوم نمایش داده می‌شوند
            it = {"t": str(r)}
            if emap_:
                _te = _emap_ents(it["t"], emap_)
                if _te:
                    _t1, _e1 = _clip(it["t"], _te)
                    it["t"], it["te"] = _t1, _ents_c(_t1, _e1)
            out.append(it)
    elif kind == "spams":
        def _sk(x):
            try:
                return int(x)
            except Exception:
                return 0
        out = [{"t": f"اسپم {n} — {x.get('chat_title', '؟')}", "s": f"{x.get('sent', 0)}/{x.get('total', 0)}"} for n, x in sorted(dct.items(), key=lambda kv: _sk(kv[0])) if isinstance(x, dict)]
    elif kind == "banners":
        def _k(x):
            try:
                return int(x)
            except Exception:
                return 0
        out = [{"t": f"بنر شماره {b}"} for b in sorted(dct.keys(), key=_k)]
    return out[:_LIST_MAX], len(out)


_feat_cache = {"data": None}
_oplog = {}
_oplog_lock = threading.Lock()
_op_seq = [0]


class _OpReject(Exception):
    pass


def _catalog():
    """دسته‌بندی‌ها و قابلیت‌ها (DATA داخل خود MINIAPP_HTML). یک‌بار خوانده و کش می‌شود."""
    if _feat_cache["data"] is not None:
        return _feat_cache["data"]
    data = {"cats": [], "features": []}
    try:
        for line in MINIAPP_HTML.split("\n"):
            if line.startswith("var DATA = "):
                d = json.loads(line[len("var DATA = "):].rstrip().rstrip(";"))
                if isinstance(d, dict) and isinstance(d.get("features"), list):
                    data = d
                break
    except Exception as ex:
        _log(f"[BUG] miniapp catalog: {type(ex).__name__}: {str(ex)[:150]}")
    _feat_cache["data"] = data
    return data


def _count_of(rec, key):
    v = rec.get(key)
    try:
        return len(v) if isinstance(v, (list, dict, set, tuple)) else 0
    except Exception:
        return 0


def _user_blocked(uid):
    cfg = _json_file(_CONFIG_FILE) or {}
    return str(uid) in {str(x) for x in (cfg.get("blocked_users") or [])}


_dflt_cache = {}


def _default_replies(name):
    """لیست پیش‌فرض جواب‌ها را بدون import کردن db_store (که سنگین است) از متن db_store.py می‌خواند."""
    if name in _dflt_cache:
        return _dflt_cache[name]
    val = []
    try:
        import ast
        with open(os.path.join(_BASE_DIR, "db_store.py"), "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
                val = list(ast.literal_eval(node.value))
                break
    except Exception:
        val = []
    _dflt_cache[name] = val
    return val


def _feature_state(key, rec):
    """وضعیت و عملیات‌های «واقعاً قابل‌انجام» یک قابلیت برای این کاربر."""
    ops, st = [], {}
    if key in _FEATURE_TOGGLES:
        sk, dflt, label = _FEATURE_TOGGLES[key]
        on = bool(rec.get(sk, dflt))
        st["on"] = on
        ops.append({"type": "toggle", "label": label})
    if key in _FEATURE_COUNTS:
        ck, clabel = _FEATURE_COUNTS[key]
        st["count"] = _count_of(rec, ck)
        st["count_label"] = clabel
    _sl = _STATS.get(key)   # ردیف‌های آمار بالای صفحه‌ی قابلیت (مثل «تعداد پاسخ‌ها»)
    if _sl:
        st["stats"] = [[lab, _count_of(rec, k2)] for lab, k2 in _sl]
    if key == "p_textmode":   # دکمهٔ «لینک‌دار»: متن‌ها با لینکِ ثبت‌شده ارسال می‌شوند
        ops.append({"type": "textlink"})
        st["textlink"] = {"on": rec.get("text_mode") == "link", "url": str(rec.get("text_link") or "")}
    if key == "p_premium_emoji":
        ops += [{"type": "emoji_delete"}, {"type": "emoji_clear"}]
    if key == "p_tabchi":   # همان کارهای بخش «بنرها» در پنل: حالت بنر ، حذف بنر ، حذف چت از بنر
        ops += [{"type": "banner_mode"}, {"type": "banner_delete"}, {"type": "banner_chat_delete"}]
        st["banners"] = _banners_payload(rec)
    sp = _PANEL.get(key)
    if sp:
        if sp.get("groups"):
            ops.append({"type": "sub"})
            st["groups"] = [{"title": g.get("title", ""), "hint": g.get("hint", ""), "grid": bool(g.get("grid")), "btn": bool(g.get("btn")),
                             "items": [{"id": it["id"], "label": it["label"], "on": bool(_pget(rec, it["path"], it["def"]))} for it in g["items"]]}
                            for g in sp["groups"]]
        if sp.get("choices"):
            ops.append({"type": "choice"})
            st["choices"] = [{"id": c["id"], "title": c["title"], "options": c["options"], "value": rec.get(c["path"], c.get("def")), "attach": c.get("attach", ""), "after": bool(c.get("after")),
                              "toggle_same": bool(c.get("toggle_same")), "off": c.get("off") or ""} for c in sp["choices"]]
        if sp.get("buttons"):
            ops.append({"type": "button"})
            st["buttons"] = [{"id": b["id"], "label": b["label"]} for b in sp["buttons"]]
        if sp.get("info"):
            st["info"] = []
            for _it in sp["info"]:
                k, lab, d = _it[0], _it[1], _it[2]
                txt = str(rec.get(k, d))
                if k == "first_comment_text" and (not txt.strip() or (txt == "اول! 🚀" and not rec.get("first_comment_entities"))):
                    txt = d   # پیش‌فرض قدیمی ← پیش‌فرض جدید («کامنت اول» با ایموجی)
                row = [lab, txt]
                if len(_it) > 3:
                    _t2, _e2 = _clip(txt, rec.get(_it[3]) or [])
                    row = [lab, _t2, _ents_c(_t2, _e2)]
                st["info"].append(row)
        if sp.get("lists"):
            st["lists"] = []
            for ls in sp["lists"]:
                items, total = _list_items(ls, rec)
                if ls.get("clear"):
                    ops.append({"type": "list_clear", "id": ls["id"]})
                st["lists"].append({"id": ls["id"], "title": ls["title"], "empty": ls["empty"], "add": ls.get("add", ""),
                                    "clearable": bool(ls.get("clear")), "items": items, "total": total})
    return ops, st


def _power_flags(rec, blocked):
    """امکان روشن/خاموش‌کردن سلف (همان شرط‌های دکمه‌ی «خاموش/روشن» ربات مستر)."""
    if blocked or not rec.get("session") or rec.get("session_revoked"):
        return False, False
    stt = rec.get("status")
    return stt == "active", (stt == "paused" and int(rec.get("mah_balance", 0) or 0) > 0)


def _oplog_add(uid, op, key, state, msg):
    with _oplog_lock:
        _op_seq[0] += 1
        e = {"id": f"{int(time.time())}-{_op_seq[0]}", "op": op, "key": key, "state": state, "message": msg, "ts": int(time.time())}
        lst = _oplog.setdefault(int(uid), [])
        lst.append(e)
        del lst[:-20]
        if len(_oplog) > 2000:
            _oplog.clear()
    return e


def _rate_ok(uid):
    now = time.time()
    with _oplog_lock:
        lst = [e for e in _oplog.get(int(uid), []) if now - e["ts"] < 60]
    return len(lst) < 30


def _run_op(uid, body):
    """اجرای یک عملیات. خروجی (کد HTTP, dict). حالت‌ها: done = در دیتابیس ذخیره شد ، rejected = انجام نشد (دلیل در message)."""
    op = str(body.get("op", ""))
    key = str(body.get("key", ""))
    path = os.path.join(_USERS_DIR, f"{int(uid)}.json")
    rec = _json_file(path)
    if not (isinstance(rec, dict) and rec):
        e = _oplog_add(uid, op, key, "rejected", "سلف ساخته نشده")
        return 404, {"ok": False, "op": e}
    if _user_blocked(uid):
        e = _oplog_add(uid, op, key, "rejected", "این حساب مسدود است")
        return 403, {"ok": False, "op": e}
    if not _rate_ok(uid):
        return 429, {"ok": False, "op": {"state": "rejected", "message": "درخواست‌ها زیاد است؛ کمی صبر کن"}}
    out = {}

    def apply(cur):
        if op == "toggle":
            if key not in _FEATURE_TOGGLES:
                raise _OpReject("این قابلیت دکمه‌ی روشن/خاموش ندارد")
            sk, dflt, label = _FEATURE_TOGGLES[key]
            val = body.get("value")
            new = (not bool(cur.get(sk, dflt))) if val is None else bool(val)
            if key == "p_premium_emoji" and new and not cur.get("premium_emoji_map"):
                raise _OpReject("اول باید حداقل یک ایموجی پریمیوم ثبت کنی")
            cur[sk] = new
            out["msg"] = f"{label} {'روشن' if new else 'خاموش'} شد"
        elif op == "textlink":
            if key != "p_textmode":
                raise _OpReject("این عملیات برای این قابلیت وجود ندارد")
            url = str(body.get("url", "") or "").strip()
            if not url:
                raise _OpReject("لینک را بنویس")
            if len(url) > 500 or re.search(r"\s", url):
                raise _OpReject("لینک نامعتبر است")
            if url.startswith("@"):
                url = "https://t.me/" + url[1:]
            elif re.match(r"^(t\.me|telegram\.me)/", url, re.I):
                url = "https://" + url
            elif not re.match(r"^[a-z][a-z0-9+.\-]*://", url, re.I) and "." in url:
                url = "https://" + url
            if not re.match(r"^(https?|tg)://[^\s/]+", url, re.I):
                raise _OpReject("لینک نامعتبر است؛ مثل https://t.me/example بنویس")
            cur["text_mode"] = "link"
            cur["text_link"] = url
            out["msg"] = "حالت لینک‌دار فعال شد؛ پیام‌هایت با این لینک ارسال می‌شود"
        elif op == "emoji_delete":
            cid = str(body.get("id", ""))
            m = cur.get("premium_emoji_map")
            hits = [k for k, v in (m.items() if isinstance(m, dict) else []) if isinstance(v, dict) and str(v.get("id")) == cid]
            if not cid or not hits:
                raise _OpReject("این ایموجی در لیست ثبت‌شده‌ها نبود")
            for k in hits:
                m.pop(k, None)
            if not m:
                cur["premium_emoji_status"] = False
            out["msg"] = "ایموجی از لیست حذف شد"
        elif op == "emoji_clear":
            if not cur.get("premium_emoji_map"):
                raise _OpReject("لیست ایموجی‌ها از قبل خالی است")
            cur["premium_emoji_map"] = {}
            cur["premium_emoji_status"] = False
            out["msg"] = "همه‌ی ایموجی‌ها پاک شدند"
        elif op in ("banner_mode", "banner_delete", "banner_chat_delete"):
            if key != "p_tabchi":
                raise _OpReject("این عملیات برای این قابلیت وجود ندارد")
            bs = cur.get("tabchi_banners")
            bn = str(body.get("b", ""))
            if not isinstance(bs, dict) or not isinstance(bs.get(bn), dict):
                raise _OpReject("این بنر پیدا نشد")
            if op == "banner_mode":
                bs[bn]["mode"] = "فور" if bs[bn].get("mode", "کپی") == "کپی" else "کپی"
                out["msg"] = f"حالت بنر {bn}: {bs[bn]['mode']}"
            elif op == "banner_delete":
                bs.pop(bn, None)
                out["msg"] = f"بنر {bn} حذف شد"
            else:
                cid = str(body.get("c", ""))
                tg = bs[bn].get("targets")
                if not isinstance(tg, dict) or cid not in tg:
                    raise _OpReject("این چت در لیست بنر نبود")
                tg.pop(cid, None)
                out["msg"] = "چت از بنر حذف شد"
        elif op == "sub":
            it = next((i for g in (_PANEL.get(key) or {}).get("groups", []) for i in g["items"] if i["id"] == str(body.get("id", ""))), None)
            if not it:
                raise _OpReject("این دکمه برای این قابلیت وجود ندارد")
            if it["path"].startswith("guardian_config.") and not isinstance(cur.get("guardian_config"), dict):
                cur["guardian_config"] = {"pv": {"delete": False, "edit": False, "ttl": False}, "group": {"delete": False, "edit": False, "ttl": False}}
            val = body.get("value")
            new = (not bool(_pget(cur, it["path"], it["def"]))) if val is None else bool(val)
            if new and it.get("session") and not _pget(cur, it["path"], False):
                cur[it["session"]] = os.urandom(4).hex()
            _pset(cur, it["path"], new)
            if it["path"].startswith("auto_seen."):
                cur["auto_seen"] = {k: v for k, v in cur["auto_seen"].items() if k in ("contacts", "strangers")}
            out["msg"] = f"{it['label']} {'روشن' if new else 'خاموش'} شد"
        elif op == "choice":
            ch = next((c for c in (_PANEL.get(key) or {}).get("choices", []) if c["id"] == str(body.get("id", ""))), None)
            val = body.get("value")
            if not ch:
                raise _OpReject("این گزینه برای این قابلیت وجود ندارد")
            if str(val) == "__off__" and ch.get("off"):
                cur[ch["path"]] = None
                out["msg"] = f"{ch['title']} خاموش شد"
            else:
                opt = next((o for o in ch["options"] if str(o["v"]).lower() == str(val).lower()), None)
                if not opt:
                    raise _OpReject("مقدار نامعتبر")
                same = cur.get(ch["path"]) == opt["v"]
                cur[ch["path"]] = None if (same and ch.get("toggle_same")) else opt["v"]
                if ch.get("activate"):
                    sk, sess = ch["activate"]
                    if not cur.get(sk):
                        cur[sess] = os.urandom(4).hex()
                    cur[sk] = True
                out["msg"] = f"{ch['title']}: " + ("خاموش شد" if cur[ch["path"]] is None else opt["l"])
        elif op == "button":
            bt = next((b for b in (_PANEL.get(key) or {}).get("buttons", []) if b["id"] == str(body.get("id", ""))), None)
            if not bt:
                raise _OpReject("این دکمه وجود ندارد")
            for k2, v2 in bt["set"].items():
                cur[k2] = v2
            out["msg"] = bt["label"] + " ✓"
        elif op == "list_clear":
            ls = next((l for l in (_PANEL.get(key) or {}).get("lists", []) if l["id"] == str(body.get("id", ""))), None)
            if not ls or not ls.get("clear"):
                raise _OpReject("این لیست قابل پاکسازی نیست")
            if ls["kind"] in ("freplies", "ereplies"):
                nonempty = cur.get(ls["key"]) is None or bool(cur.get(ls["key"]))
            else:
                nonempty = any(cur.get(k) for k, _ in ls["clear"])
            if not nonempty:
                raise _OpReject("لیست از قبل خالی است")
            for k, empty in ls["clear"]:
                cur[k] = type(empty)()
            out["msg"] = "لیست پاکسازی شد"
        elif op == "profile":
            fld = str(body.get("field", ""))
            old = cur.get("profile_req")
            if isinstance(old, dict) and old.get("id") and (time.time() - float(old.get("ts", 0) or 0)) < 45 \
                    and (cur.get("profile_res") or {}).get("id") != old.get("id"):
                raise _OpReject("درخواست قبلی هنوز در حال انجام است؛ چند ثانیه صبر کن")
            if cur.get("status") != "active" or not cur.get("session") or cur.get("session_revoked"):
                raise _OpReject("سلف الان روشن و متصل نیست")
            req = {"id": os.urandom(6).hex(), "field": fld, "ts": int(time.time())}
            if fld == "name":
                fn = str(body.get("first", "")).strip()   # فقط نام؛ نام خانوادگی دیگر پشتیبانی نمی‌شود
                if not fn or len(fn) > 64:
                    raise _OpReject("نام باید ۱ تا ۶۴ حرف باشد")
                req.update(first=fn)
            elif fld == "bio":
                v = str(body.get("value", "")).strip()
                if len(v) > 70:
                    raise _OpReject("بیو حداکثر ۷۰ کاراکتر است")
                req["value"] = v
            elif fld == "username":
                v = str(body.get("value", "")).replace("@", "").strip()
                if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", v):
                    raise _OpReject("یوزرنیم باید ۵ تا ۳۲ حرف انگلیسی/عدد/_ باشد و با حرف شروع شود")
                req["value"] = v
            elif fld == "photo":
                if not os.path.exists(os.path.join(_PHOTO_DIR, f"{int(uid)}.jpg")):
                    raise _OpReject("عکس پیدا نشد؛ دوباره انتخاب کن")
            else:
                raise _OpReject("عملیات نامعتبر")
            cur["profile_req"] = req
            out["msg"] = "درخواست ثبت شد؛ چند ثانیه‌ی دیگر اعمال می‌شود"
            out["signal"] = True
            out["req_id"] = req["id"]
        elif op == "power":
            can_off, can_on = _power_flags(cur, False)
            val = str(body.get("value", ""))
            if val == "off":
                if not can_off:
                    raise _OpReject("سلف الان روشن نیست")
                cur["status"] = "paused"
                cur["paused_at"] = datetime.now(_IRAN_TZ).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
                out["msg"] = "سلف موقتاً خاموش شد"
            elif val == "on":
                if int(cur.get("mah_balance", 0) or 0) <= 0:
                    raise _OpReject("میلی‌آمپر کافی نداری")
                if not can_on:
                    raise _OpReject("سلف الان قابل روشن‌شدن نیست")
                cur["status"] = "active"
                cur["last_drain_time"] = int(time.time())
                out["msg"] = "سلف روشن شد"
            else:
                raise _OpReject("مقدار نامعتبر")
            out["signal"] = True
        else:
            raise _OpReject("این عملیات پشتیبانی نمی‌شود")

    try:
        new = _update_user(int(uid), apply)
    except _OpReject as r:
        e = _oplog_add(uid, op, key, "rejected", str(r))
        return 200, {"ok": False, "op": e}
    except Exception as ex:
        _log(f"[BUG] miniapp op {op}: {type(ex).__name__}: {str(ex)[:150]}")
        e = _oplog_add(uid, op, key, "rejected", "خطای داخلی؛ دوباره امتحان کن")
        return 500, {"ok": False, "op": e}
    if out.get("signal"):
        try:
            _signal_core()
        except Exception:
            pass
    e = _oplog_add(uid, op, key, "done", out.get("msg", ""))
    res = {"ok": True, "op": e}
    if out.get("req_id"):
        res["req_id"] = out["req_id"]
    fk = key if key in _FEATURE_TOGGLES or key in _FEATURE_COUNTS or key in _PANEL else ("p_premium_emoji" if op.startswith("emoji") else "")
    if fk:
        ops, st = _feature_state(fk, new)
        res["feature"] = {"key": fk, "ops": ops, "state": st}
    if op.startswith("emoji"):
        em = _user_emojis(new)
        res["emojis"] = em[:_EMOJI_MAX_LIST]
        res["emojis_total"] = len(em)
    if op == "power":
        co, cn = _power_flags(new, False)
        res["power"] = {"can_off": co, "can_on": cn, "status": new.get("status")}
    return 200, res


def _api_features(user):
    cat = _catalog()
    rec = _json_file(os.path.join(_USERS_DIR, f"{int(user['id'])}.json")) if user else None
    has = isinstance(rec, dict) and bool(rec)
    feats = []
    for f in cat.get("features", []):
        g = dict(f)
        g["ops"], g["state"] = (_feature_state(f.get("key"), rec) if has else ([], {}))
        feats.append(g)
    ver = hashlib.sha1(json.dumps(cat, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    return {"ok": True, "version": ver, "user_ok": bool(user), "account": has, "cats": cat.get("cats", []), "features": feats}




# ───── هستهٔ HTTP (مستقل از WSGI/http.server) ─────
_HDR_JSON = {"Cache-Control": "no-store"}
_MAX_BODY = 700000


def _resp(code, body, ctype, extra=None):
    h = {"Content-Type": ctype, "Content-Length": str(len(body)), "X-Content-Type-Options": "nosniff",
         # مینی‌اپ می‌تواند روی دامنهٔ دیگری (public_html) باشد؛ احراز هویت با initData امضاشدهٔ تلگرام است (کوکی/سشن در کار نیست)
         "Access-Control-Allow-Origin": "*"}
    h.update(extra or {})
    return code, h, body


def _jresp(code, obj):
    return _resp(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", _HDR_JSON)


def _small_json(raw):
    try:
        if len(raw) > 8192:
            return {}
        d = json.loads(raw or b"{}")
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _h_settings(path, raw):
    """/api/features (دسته‌بندی‌ها + وضعیت قابلیت‌ها) ، /api/op (اجرای عملیات) ، /api/ops (وضعیت عملیات‌های اخیر)."""
    body = _small_json(raw)
    user, why = _auth(str(body.get("initData", "")))
    if path.endswith("/api/features"):
        res = _api_features(user)
        if not user:
            res["reason"] = why
        return _jresp(200, res)
    if not user:
        return _jresp(401, {"ok": False, "reason": why})
    uid = int(user["id"])
    if path.endswith("/api/ops"):
        with _oplog_lock:
            lst = list(_oplog.get(uid, []))
        oid = str(body.get("id", ""))
        if oid:
            hit = next((e for e in lst if e["id"] == oid), None)
            return _jresp(200 if hit else 404, {"ok": bool(hit), "op": hit})
        return _jresp(200, {"ok": True, "ops": lst[::-1]})
    if body.get("op") == "profile_poll":
        rec = _json_file(os.path.join(_USERS_DIR, f"{uid}.json")) or {}
        rid, r = str(body.get("id", "")), (rec.get("profile_res") or {})
        done = bool(rid) and r.get("id") == rid
        return _jresp(200, {"ok": True, "done": done, "result_ok": bool(r.get("ok")) if done else False,
                            "op": {"message": str(r.get("msg", "")) if done else ""}})
    code, res = _run_op(uid, body)
    return _jresp(code, res)


def _h_photo(raw):
    """عکس پروفایل از مینی‌اپ (JPEG کوچک‌شده در مرورگر، base64). فقط ذخیرهٔ موقت + ثبت درخواست؛ اعمالش با core_bot است."""
    rej = lambda m: {"ok": False, "op": {"state": "rejected", "message": m}}
    if not raw or len(raw) > 600000:
        return _jresp(413, rej("حجم عکس زیاد است"))
    try:
        body = json.loads(raw)
        user, why = _auth(str(body.get("initData", "")))
        raw_img = base64.b64decode(str(body.get("img", "")).split(",", 1)[-1], validate=False)
    except Exception:
        return _jresp(400, rej("عکس نامعتبر"))
    if not user:
        return _jresp(401, {"ok": False, "reason": why})
    if len(raw_img) < 500 or len(raw_img) > 400000 or raw_img[:3] != b"\xff\xd8\xff":
        return _jresp(400, rej("فقط عکس JPEG معتبر قابل قبول است"))
    uid = int(user["id"])
    if not _rate_ok(uid):
        return _jresp(429, rej("درخواست‌ها زیاد است؛ کمی صبر کن"))
    try:
        os.makedirs(_PHOTO_DIR, exist_ok=True)
        tmp = os.path.join(_PHOTO_DIR, f"{uid}.jpg.part")
        with open(tmp, "wb") as fh:
            fh.write(raw_img)
        os.replace(tmp, os.path.join(_PHOTO_DIR, f"{uid}.jpg"))
    except Exception:
        return _jresp(500, rej("ذخیرهٔ عکس ناموفق بود"))
    code, res = _run_op(uid, {"op": "profile", "key": "p_profile", "field": "photo"})
    return _jresp(code, res)


_NO_STORE = {"Cache-Control": "no-store"}


def _stat_sig(path):
    """امضای سبک یک فایل (زمان تغییر + حجم). فقط یک stat است؛ بسیار ارزان."""
    try:
        st = os.stat(path)
        return f"{st.st_mtime_ns}:{st.st_size}:{st.st_ino}"
    except OSError:
        return "-"


def _h_sync(raw):
    """چک لحظه‌ای دیتابیس برای «همین کاربر»: امضای فایل خودش + config.json. مرورگر هر چند ثانیه می‌پرسد؛
    اگر امضا عوض شده بود (یعنی ربات یا ادمین چیزی را تغییر داده) آخرین داده را دوباره می‌گیرد.
    بدون نخ پس‌زمینه و بدون کش درون‌حافظه‌ای، پس با چند پروسهٔ Passenger هم درست کار می‌کند."""
    user, why = _auth(str(_small_json(raw).get("initData", "")))
    if not user:
        return _jresp(401, {"ok": False, "reason": why})
    uid = int(user["id"])
    u = _stat_sig(os.path.join(_USERS_DIR, f"{uid}.json"))
    c = _stat_sig(_CONFIG_FILE)
    sig = hashlib.sha1(f"{u}|{c}".encode()).hexdigest()[:16]
    return _jresp(200, {"ok": True, "sig": sig, "account": u != "-", "now": int(time.time())})


def _status():
    """عیب‌یابی اتصال به دیتابیس (بدون هیچ اطلاعات حساس: فقط بله/خیر و تعداد)."""
    try:
        files = [fn for fn in os.listdir(_USERS_DIR) if fn.endswith(".json")]
    except OSError:
        files = None
    can_write = False
    try:
        can_write = os.path.isdir(_USERS_DIR) and os.access(_USERS_DIR, os.W_OK)
    except Exception:
        pass
    return {"ok": True, "svc": "atlas-miniapp", "v": _VERSION, "now": int(time.time()),
            "data_dir": os.path.isdir(_DATA_DIR), "users_dir": files is not None, "users": len(files or []),
            "config": os.path.isfile(_CONFIG_FILE), "writable": can_write,
            "bot_tokens": len(_bot_tokens()), "standalone": True,
            "telegram_down": _tg_is_down()}


def _page(init):
    """صفحهٔ مینی‌اپ. اگر initData داده شده باشد، اطلاعات حساب/قابلیت‌ها/عملیات‌ها همین‌جا از فایل‌های کنار برنامه
    خوانده و داخل خودِ HTML گذاشته می‌شود؛ یعنی بارگذاری اولیه هیچ درخواست جداگانه‌ای لازم ندارد."""
    if init is None:
        return MINIAPP_HTML
    boot = {}
    for a in ("api/me", "api/features", "api/ops"):
        try:
            _c, _h, b = handle("POST", "/" + a, json.dumps({"initData": init}).encode())
            boot[a] = json.loads(b)
        except Exception:
            boot[a] = {"ok": False, "reason": "server"}
    js = json.dumps(boot, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", " ").replace("\u2029", " ")
    return MINIAPP_HTML.replace("<head>", "<head><script>window.BOOT=" + js + ";</script>", 1)


def handle(method, path, raw=b"", ip=""):
    """نقطهٔ ورود مشترک. خروجی: (کد, دیکشنری هدر, بایت‌های بدنه)."""
    method = (method or "GET").upper()
    try:   # سایت/مینی‌اپ ادمین (adminapp.py) روی /admin ؛ همین نقطهٔ ورود، پس با WSGI و سرور مستقل هر دو کار می‌کند
        import adminapp as _adm
        if _adm.is_admin_path(path):
            return _adm.handle(method, path, raw, ip)
    except ImportError:
        pass
    qs = urllib.parse.parse_qs((path or "").split("?", 1)[1]) if "?" in (path or "") else {}
    path = (path or "/").split("?", 1)[0].rstrip("/")
    try:
        if method == "OPTIONS":   # preflight مرورگر برای POST از دامنهٔ دیگر (CORS)
            return 204, {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                         "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400",
                         "Content-Length": "0"}, b""
        if method in ("GET", "HEAD"):
            if path in ("/miniapp", "/miniapp.html") or path.endswith("/miniapp"):
                return _resp(200, _page(qs.get("tgd", [None])[0]).encode("utf-8"), "text/html; charset=utf-8", _NO_STORE)
            if path.endswith("/miniapp/banner") or path == "/banner" or path.endswith("/banner"):
                found = _find_banner()
                if found:
                    try:
                        with open(found[0], "rb") as f:
                            return _resp(200, f.read(), _BANNER_TYPES[found[1]], {"Cache-Control": "public, max-age=600"})
                    except OSError:
                        pass
                return _resp(404, b"no banner", "text/plain")
            if path.endswith("/font") or path.endswith("/Vazirmatn.woff2"):
                fp = _find_font()
                if fp:
                    try:
                        with open(fp, "rb") as f:
                            return _resp(200, f.read(), "font/woff2", {"Cache-Control": "public, max-age=86400", "Access-Control-Allow-Origin": "*"})
                    except OSError:
                        pass
                return _resp(404, b"no font", "text/plain")
            if "/cat/" in path:
                found = _find_cat_img(path.rsplit("/cat/", 1)[1])
                if found:
                    try:
                        with open(found[0], "rb") as f:
                            return _resp(200, f.read(), _BANNER_TYPES[found[1]], {"Cache-Control": "public, max-age=600"})
                    except OSError:
                        pass
                return _resp(404, b"no image", "text/plain")
            if path.endswith("/miniapp/logo") or path == "/logo" or path.endswith("/logo"):
                found = _find_logo()
                if found:
                    try:
                        with open(found[0], "rb") as f:
                            return _resp(200, f.read(), _LOGO_TYPES[found[1]], {"Cache-Control": "public, max-age=3600"})
                    except OSError:
                        pass
                return _resp(404, b"no logo", "text/plain")
            if path.endswith("/api/status") or path.endswith("/api/ping"):
                return _jresp(200, _status())
            return _resp(200, b"OK", "text/plain")
        if method != "POST":
            return _resp(405, b"method not allowed", "text/plain")
        if path.endswith("/miniapp") or path.endswith("/miniapp.html"):
            try:
                _d = json.loads(raw or b"{}")
                act = str(_d.get("_a", "")) if isinstance(_d, dict) else ""
            except Exception:
                act = ""
            if not act.startswith("api/"):
                return _resp(400, b"{}", "application/json")
            return handle("POST", "/" + act, raw)
        if path.endswith("/api/ping"):
            return _jresp(200, _status())
        if path.endswith("/api/sync"):
            return _h_sync(raw)
        if path.endswith("/api/avatar"):
            user = _verify_init_data(str(_small_json(raw).get("initData", "")))
            data = _avatar_bytes(int(user["id"])) if user else None
            if not data:
                return _resp(404, b"", "text/plain", _NO_STORE)
            return _resp(200, data, "image/jpeg", {"Cache-Control": "private, max-age=3600"})
        if path.endswith(("/api/features", "/api/op", "/api/ops")):
            return _h_settings(path, raw)
        if path.endswith("/api/photo"):
            return _h_photo(raw)
        if path.endswith("/api/emoji"):
            body = _small_json(raw)
            user = _verify_init_data(str(body.get("initData", "")))
            cid = str(body.get("id", ""))
            # فقط ایموجی‌هایی که خودِ همین کاربر در دیتابیس خودش دارد (ثبت‌شده‌ها + منشی + محتوا + کامنت اول + بنرها)
            rec = _json_file(os.path.join(_USERS_DIR, f"{int(user['id'])}.json")) if user else None
            if not cid.isdigit() or cid not in _all_emoji_ids(rec):
                return _resp(404, b"", "text/plain", _NO_STORE)
            got = _emoji_bytes(cid)
            if not got:
                return _resp(404, b"", "text/plain", _NO_STORE)
            return _resp(200, got[1], got[0], {"Cache-Control": "private, max-age=86400"})
        if path.endswith("/api/me"):
            user, why = _auth(str(_small_json(raw).get("initData", "")))
            if not user:
                return _jresp(401, {"ok": False, "reason": why})
            return _jresp(200, _account_payload(user))
        return _resp(404, b"{}", "application/json")
    except Exception as ex:
        _log(f"[BUG] miniapp {method} {path}: {type(ex).__name__}: {str(ex)[:200]}")
        return _jresp(500, {"ok": False, "op": {"state": "rejected", "message": "خطای داخلی سرور"}})


# ───── WSGI (cPanel / Passenger) ─────
_STATUS = {200: "OK", 204: "No Content", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
           405: "Method Not Allowed", 413: "Payload Too Large", 429: "Too Many Requests", 500: "Internal Server Error"}


def wsgi_app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/") or "/"
    if environ.get("QUERY_STRING"):
        path += "?" + environ["QUERY_STRING"]
    try:
        n = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        n = 0
    raw = b""
    if n > 0:
        raw = environ["wsgi.input"].read(min(n, _MAX_BODY))
    ip = (environ.get("HTTP_X_FORWARDED_FOR") or environ.get("REMOTE_ADDR") or "").split(",")[0].strip()
    code, headers, body = handle(method, path, raw, ip)
    if method == "HEAD":
        body = b""
    hl = [(k, v) for k, v in headers.items() if k.lower() != "content-length"]
    hl.append(("Content-Length", str(len(body))))
    start_response(f"{code} {_STATUS.get(code, 'OK')}", hl)
    return [body]


# ───── سرور مستقل (http.server) ─────
class _Handler(BaseHTTPRequestHandler):
    timeout = 30   # اتصال‌های بی‌حرکت برای همیشه نخ را نگه ندارند

    def _go(self):
        try:
            n = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            n = 0
        raw = self.rfile.read(min(n, _MAX_BODY)) if n > 0 else b""
        code, headers, body = handle(self.command, self.path, raw, (self.headers.get("X-Forwarded-For") or self.client_address[0] or "").split(",")[0].strip())
        if self.command == "HEAD":
            body = b""
        self.send_response(code)
        for k, v in headers.items():
            if k.lower() != "content-length":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    do_GET = do_POST = do_HEAD = do_OPTIONS = _go

    def log_message(self, *args):
        pass


def serve_ports(log=None):
    """روی همهٔ پورت‌های رایج هم‌زمان گوش می‌دهد (هاست‌ها پورت عمومی متفاوتی دارند؛ مثلاً HuggingFace = 7860). خروجی: لیست پورت‌های بالا آمده."""
    log = log or _log
    candidates = []
    for name in ("PORT", "SERVER_PORT", "APP_PORT"):
        v = _env.get(name)
        if v.isdigit() and 0 < int(v) < 65536:
            candidates.append(int(v))
    candidates += [7860, 8000, 7861]
    started = []
    for port in dict.fromkeys(candidates):
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
        except OSError:
            continue
        threading.Thread(target=srv.serve_forever, daemon=True, name=f"miniapp-{port}").start()
        started.append(port)
    if started:
        log(f"[START] 🌐 مینی اپ روی پورت(های) {', '.join(map(str, started))} بالا آمد (آدرس: /miniapp و پنل ادمین: /admin).")
    else:
        log("[WARN] هیچ پورتی برای مینی اپ آزاد نبود.")
    return started


def export_html(path=None):
    path = path or os.path.join(_BASE_DIR, "miniapp.html")
    html = MINIAPP_HTML
    fb = _find_banner()      # بنر داخل خود فایل گذاشته می‌شود تا miniapp.html تنهایی هم عکس را نشان بدهد
    try:
        if fb and os.path.getsize(fb[0]) <= 4 * 1024 * 1024:
            with open(fb[0], "rb") as bf:
                uri = "data:" + _BANNER_TYPES[fb[1]] + ";base64," + base64.b64encode(bf.read()).decode()
            html = html.replace('<img class="vb-img" id="vbimg"', '<img class="vb-img" id="vbimg" src="' + uri + '"', 1)
    except OSError:
        pass
    cd = {}      # عکس دسته‌بندی‌ها هم داخل خود فایل گذاشته می‌شود
    for slug in _CAT_SLUGS:
        fc = _find_cat_img(slug)
        try:
            if fc and os.path.getsize(fc[0]) <= 4 * 1024 * 1024:
                with open(fc[0], "rb") as bf:
                    cd[slug] = "data:" + _BANNER_TYPES[fc[1]] + ";base64," + base64.b64encode(bf.read()).decode()
        except OSError:
            pass
    try:
        ff = _find_font()
        if ff:
            with open(ff, "rb") as bf:
                html = html.replace('var FONTDATA="";', 'var FONTDATA="data:font/woff2;base64,' + base64.b64encode(bf.read()).decode() + '";', 1)
    except OSError:
        pass
    if cd:
        html = html.replace("var CATDATA={};", "var CATDATA=" + json.dumps(cd) + ";", 1)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    return path




# db_store را از همین الان در پس‌زمینه بالا بیاور (ساخت پوشه‌ها، قفل، مسیر مطلق) تا اولین کلیک کاربر معطل نشود
# (دیگر هیچ نخ پس‌زمینه‌ای و هیچ import سنگینی نیست؛ مینی‌اپ فقط با فایل‌های کنار خودش کار می‌کند)


# ═══════════════ صفحهٔ HTML مینی‌اپ ═══════════════
# (برای ویرایش ظاهر مینی‌اپ فقط همین متن را عوض کن؛ DATA = فهرست قابلیت‌ها هم همین‌جاست)
MINIAPP_HTML = r'''<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#e6f6ee">
<meta name="color-scheme" content="light">
<title>AtlasSelf</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{
  --bg:#e6f6ee; --bg2:#bfeacf; --sf:#ffffff; --sf2:#f1f9f4; --line:#d0e8da;
  --tx:#10281c; --mu:#5a6f7d; --ink:#054a27;
  --g1:#0e8a3f; --g2:#1fc257; --y:#fec608; --tint:#e2f5ea; --on:#06301a;
  --grad:linear-gradient(135deg,#1fc257,#8ee05c);
  --accent:linear-gradient(90deg,#1fc257,#fec608);
  --sh:0 8px 24px rgba(40,100,140,.12); --sh2:0 1px 5px rgba(40,100,140,.08);
  --warn:#d9822b; --bad:#d64545; color-scheme:light;
  --top:calc(env(safe-area-inset-top,0px) + var(--tg-content-safe-area-inset-top,0px));
  --bot:calc(env(safe-area-inset-bottom,0px) + var(--tg-safe-area-inset-bottom,0px));
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent;min-width:0}
html,body{margin:0;height:100%;max-width:100%;overflow-x:hidden}
body{font-family:Vazirmatn,"IRANSansX","Samim","Noto Sans Arabic",Tahoma,system-ui,sans-serif;font-size:14px;line-height:1.7;
  background:var(--bg);color:var(--tx);-webkit-font-smoothing:antialiased;overscroll-behavior:none;font-variant-numeric:tabular-nums}
button{font:inherit;color:inherit;border:0;background:none;cursor:pointer;padding:0}
svg.i{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
#app{height:100vh;height:100dvh;height:var(--tg-viewport-stable-height,100dvh);display:flex;flex-direction:column;
  background:radial-gradient(120% 45% at 80% 0%,var(--bg2),transparent 72%),radial-gradient(90% 40% at 0% 100%,rgba(142,224,92,.28),transparent 70%),var(--bg)}
main{flex:1;overflow-y:auto;overflow-x:hidden;padding:calc(var(--top) + 12px) 14px calc(var(--bot) + 92px);-webkit-overflow-scrolling:touch}
.wrap{max-width:520px;margin:0 auto}
.page{display:none}.page.on{display:block;animation:fade .25s ease both}
@keyframes fade{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes rise{from{opacity:0;transform:translateY(10px) scale(.98)}to{opacity:1;transform:none}}
.st{animation:rise .35s cubic-bezier(.2,.8,.3,1) both;animation-delay:calc(var(--n,0)*28ms)}

/* hero */
[hidden]{display:none!important}
.hero{position:relative;overflow:hidden;border-radius:24px;padding:18px 18px 16px;background:var(--sf);border:1px solid var(--line);box-shadow:var(--sh)}
.hero:before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:var(--accent)}
.hero:after{content:"";position:absolute;width:200px;height:200px;border-radius:50%;right:-70px;top:-90px;background:radial-gradient(circle,rgba(68,199,93,.18),transparent 70%)}
.hero>*{position:relative;z-index:1}
.hb{display:flex;align-items:center;gap:12px;direction:ltr}
.lg{flex:none;width:54px;height:54px;border-radius:16px;background:var(--sf2);border:1px solid var(--line);display:grid;place-items:center;overflow:hidden}
.lg img{width:100%;height:100%;object-fit:contain;padding:3px;display:block}
.wm{text-align:left}
.brand{direction:ltr;font-size:29px;font-weight:900;letter-spacing:-.8px;line-height:1.1;color:var(--ink)}
.brand i{font-style:normal;background:linear-gradient(90deg,#1f9f3e,#52c93f);-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{direction:ltr;font-size:9.5px;letter-spacing:3px;color:var(--mu);font-weight:700;margin-top:3px}
.hrow{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:13px;padding-top:11px;border-top:1px dashed var(--line)}
.tagl{font-weight:700;font-size:13px}.cnt{font-size:11.5px;color:var(--mu)}
.pill{display:inline-flex;align-items:center;gap:6px;padding:4px 11px;border-radius:999px;background:var(--tint);font-size:11.5px;font-weight:600}
.dot{width:7px;height:7px;border-radius:50%;background:#aab}
.dot.on{background:var(--g2);box-shadow:0 0 0 3px rgba(68,199,93,.25)}.dot.off{background:var(--y);box-shadow:0 0 0 3px rgba(243,216,74,.3)}.dot.bad{background:var(--bad)}

h2{font-size:13.5px;font-weight:800;margin:18px 2px 8px;display:flex;align-items:center;gap:7px}
h2:before{content:"";width:3px;height:13px;border-radius:2px;background:linear-gradient(var(--g2),var(--y))}

/* summary */
.sum{display:flex;align-items:center;gap:11px;margin-bottom:10px;padding:12px;border-radius:22px;background:var(--sf);border:1px solid var(--line);box-shadow:var(--sh2)}
.av{flex:none;width:52px;height:52px;border-radius:50%;overflow:hidden;display:grid;place-items:center;background:var(--grad);color:var(--on);font-weight:800;font-size:20px;border:2px solid var(--sf);box-shadow:0 0 0 1.5px var(--line)}
.av img{width:100%;height:100%;object-fit:cover;display:block}
.si{flex:1;overflow:hidden}
.si b{display:block;font-size:14.5px;line-height:1.5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.si>span{display:block;direction:ltr;text-align:right;color:var(--mu);font-size:11.5px;line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.si .pill{margin-top:6px;padding:2px 9px;font-size:11px}
.bal{flex:none;text-align:center;padding:8px 12px;border-radius:16px;background:var(--tint);border:1px solid var(--line)}
.bal b{display:block;font-size:19px;line-height:1.3}.bal span{font-size:10.5px;color:var(--mu)}
.hero{margin-bottom:0}
/* tile icon */
.ti{flex:none;width:38px;height:38px;border-radius:12px;display:grid;place-items:center;background:var(--tint);color:var(--g1);border:1px solid var(--line)}
.ti svg{width:20px;height:20px}
.press{transition:transform .12s ease}.press:active{transform:scale(.96)}

/* features */
.search{position:sticky;top:calc(-12px);z-index:5;margin:-2px -14px 0;padding:calc(var(--top) + 2px) 14px 8px;background:linear-gradient(var(--bg) 85%,transparent)}
.sbox{display:flex;align-items:center;gap:9px;background:var(--sf);border:1px solid var(--line);border-radius:15px;padding:0 13px;box-shadow:var(--sh2);color:var(--mu)}
.sbox svg{width:18px;height:18px}
.sbox input{flex:1;border:0;outline:0;background:none;color:var(--tx);font:inherit;font-size:14px;height:44px}
.sbox input::placeholder{color:var(--mu)}
.cats{display:flex;gap:7px;overflow-x:auto;margin:9px -14px 0;padding:0 14px 2px;scrollbar-width:none}
.cats::-webkit-scrollbar{display:none}
.cat{flex:none;padding:6px 13px;border-radius:999px;background:var(--sf);border:1px solid var(--line);font-size:12px;color:var(--mu);font-weight:600;transition:.2s}
.cat.on{background:var(--grad);color:var(--on);border-color:transparent;font-weight:700}
.fgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.fc{display:flex;align-items:center;gap:8px;text-align:right;background:var(--sf);border:1px solid var(--line);border-radius:14px;padding:8px 9px;box-shadow:var(--sh2);min-height:52px}
.fc .ti{width:34px;height:34px;border-radius:11px}.fc .ti svg{width:18px;height:18px}
.fc .t{flex:1;overflow:hidden}
.fc b{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:12.5px;line-height:1.5;font-weight:700}
.fc small{display:block;color:var(--mu);font-size:10.5px;line-height:1.4}
.fc small[data-s=on],.fc small[data-s=off]{font-weight:700}
.fc small[data-s=on]{color:var(--g1)}
.fc small[data-s=on]:before,.fc small[data-s=off]:before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;margin-inline-end:5px;vertical-align:middle;position:relative;top:-1px}
.fc small[data-s=on]:before{background:var(--g2);box-shadow:0 0 0 2px rgba(68,199,93,.22)}
.fc small[data-s=off]:before{background:var(--mu);opacity:.5}
.fc small[data-s=cmd]{font-family:ui-monospace,Menlo,Consolas,monospace;letter-spacing:.2px}
.rc{font-size:11.5px;color:var(--mu);margin:8px 2px 8px}
/* دسته‌بندی‌های داشبورد: شیشه‌ای روشن */
.cc{position:relative;margin-bottom:12px;border-radius:28px;overflow:hidden;background:linear-gradient(180deg,#ffffff,#f4fbf7);border:1px solid var(--line);box-shadow:0 10px 26px rgba(40,100,140,.10);scroll-margin-top:calc(var(--top) + 10px);transition:border-color .25s,box-shadow .25s}
.cc.open{border-color:rgba(31,194,87,.55);box-shadow:0 14px 34px rgba(31,150,80,.18)}
.cc-h{display:flex;align-items:stretch;gap:10px;width:100%;padding:10px;text-align:right}
.cc-tx{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:center;padding:2px 6px 2px 0}
.cc-tx b{display:block;font-size:17px;font-weight:900;line-height:1.5;color:var(--ink)}
.cc-tx small{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:11px;line-height:1.7;color:var(--mu)}
.cc-row{display:flex;align-items:center;gap:8px;margin-top:8px}
.cc-n{display:inline-flex;align-items:center;gap:6px;padding:3px 11px;border-radius:999px;background:#fff6cf;border:1px solid rgba(240,180,0,.5);font-size:10.5px;font-weight:800;color:#6f5300}
.cc-n:before{content:"";width:6px;height:6px;border-radius:50%;background:var(--y)}
.cc-go{flex:none;width:32px;height:32px;border-radius:12px;display:grid;place-items:center;background:var(--grad);color:var(--on);box-shadow:0 4px 12px rgba(68,199,93,.32);transition:transform .5s cubic-bezier(.22,1,.36,1)}
.cc-go svg{width:17px;height:17px}
.cc.open .cc-go{transform:rotate(180deg)}
.cc-art{flex:none;width:44%;max-width:176px;aspect-ratio:200/130;border-radius:22px;overflow:hidden;background:linear-gradient(145deg,var(--p1),var(--p2));border:1px solid rgba(31,194,87,.22);box-shadow:inset 0 1px 0 #fff}
.cc-art svg{display:block;width:100%;height:100%}
.cc-h{position:relative}
.cc-cover{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;z-index:0;border-radius:inherit;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;pointer-events:none}
.cc-h.hasimg{padding:0}
.cc-h.hasimg>.cc-art{display:none}
.cc-h.hasimg>.cc-tx{position:relative;z-index:1;max-width:52%;padding:12px 16px 12px 0;margin-inline-start:0}
.cc-h.hasimg{min-height:110px}
.cc-b{display:grid;grid-template-rows:0fr;opacity:0;visibility:hidden;transition:grid-template-rows .5s cubic-bezier(.22,1,.36,1),opacity .3s ease,visibility 0s linear .5s}
.cc.open .cc-b{grid-template-rows:1fr;opacity:1;visibility:visible;transition:grid-template-rows .5s cubic-bezier(.22,1,.36,1),opacity .45s ease .05s,visibility 0s}
/* پس‌زمینه‌ی پشت قابلیت‌ها = ادامه‌ی عمودیِ خودِ عکس دسته: لبه‌ی پایینِ عکس (۴۸ نقطه‌ی رنگ از چپ به راست) به پایین کشیده می‌شود، پس هیچ درز و رنگ سفیدی بین عکس و قابلیت‌ها نمی‌ماند.
   لایه‌ی --be (دقیقاً رنگ لبه‌ی عکس) در ۱۱۰ پیکسل اول کم‌کم محو می‌شود و لایه‌ی --bs (رنگ نرم و میانگین‌گرفته‌ی پایین عکس) جایش را می‌گیرد تا سایه/بازتاب کف عکس به شکل لکه‌ی عمودی کشیده نشود. */
.cc-b{position:relative;overflow:hidden;background:linear-gradient(180deg,rgba(255,255,255,0) 90px,var(--bt,rgba(255,255,255,0))),linear-gradient(90deg,var(--bs,var(--p2),var(--p2)))}
.cc-b:before{content:"";position:absolute;left:0;right:0;top:0;height:110px;background:linear-gradient(90deg,var(--be,var(--p2),var(--p2)));-webkit-mask-image:linear-gradient(180deg,#000,rgba(0,0,0,0));mask-image:linear-gradient(180deg,#000,rgba(0,0,0,0));pointer-events:none}
.cc-in{position:relative;z-index:1}
.cc-in{min-height:0;overflow:hidden}
.cc-pad{transform:translateY(-6px);transition:transform .5s cubic-bezier(.22,1,.36,1)}
.cc.open .cc-pad{transform:none}
.cc-pad{padding:2px 10px 12px}
.ftg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
/* آیتم‌های اضافه: باز/بسته شدن نرم با انیمیشن ارتفاع + محو شدن (به‌جای display:none ناگهانی) */
.ftx{display:grid;grid-template-rows:0fr;opacity:0;visibility:hidden;transition:grid-template-rows .45s cubic-bezier(.22,1,.36,1),opacity .35s ease,visibility 0s linear .45s}
.cc.all .ftx{grid-template-rows:1fr;opacity:1;visibility:visible;transition:grid-template-rows .45s cubic-bezier(.22,1,.36,1),opacity .4s ease .05s,visibility 0s}
.ftx-in{min-height:0;overflow:hidden}
.ftx-in>.ftg{padding-top:8px;transform:translateY(-8px);transition:transform .45s cubic-bezier(.22,1,.36,1)}
.cc.all .ftx-in>.ftg{transform:none}
.ft{position:relative;display:flex;flex-direction:column;justify-content:space-between;gap:10px;min-height:128px;padding:12px;text-align:right;border-radius:22px;overflow:hidden;background:rgba(255,255,255,.85);border:1px solid var(--line);box-shadow:0 4px 14px rgba(40,100,140,.07);animation:fade .3s ease both;transition:border-color .25s,background .25s}
.ft:before{content:"";position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle at 90% 0%,rgba(142,224,92,.28),transparent 55%)}
.ft[data-s=on]{border-color:rgba(31,194,87,.6);background:linear-gradient(160deg,#ffffff,#e4f8eb)}
.ft-top{position:relative;z-index:1;display:flex;align-items:center;justify-content:space-between;gap:8px}
.ft-ic{flex:none;width:46px;height:46px;border-radius:16px;display:grid;place-items:center;color:var(--g1);background:linear-gradient(145deg,#ebf9f0,#d3f0de);border:1px solid rgba(31,194,87,.28);box-shadow:inset 0 1px 0 #fff}
.ft[data-s=on] .ft-ic{background:var(--grad);color:var(--on);border-color:#fff;box-shadow:0 5px 14px rgba(31,194,87,.35)}
.ft-ic svg{width:23px;height:23px}
.ft-tag{display:inline-flex;align-items:center;gap:5px;height:24px;padding:0 10px;border-radius:999px;font-size:10.5px;font-weight:800;color:var(--mu);background:var(--sf2);border:1px solid var(--line);white-space:nowrap}
.ft[data-s=on] .ft-tag{color:var(--g1);background:rgba(31,194,87,.14);border-color:rgba(31,194,87,.45)}
.ft[data-s=on] .ft-tag:before{content:"";width:6px;height:6px;border-radius:50%;background:var(--g2);box-shadow:0 0 0 2px rgba(68,199,93,.28)}
.ft[data-s=cmd] .ft-tag,.ft[data-s=cfg] .ft-tag{color:var(--g1);background:var(--tint);border-color:rgba(31,194,87,.3)}
.ft-t{position:relative;z-index:1;display:block}
.ft-t b{display:block;font-size:14px;font-weight:800;line-height:1.5;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ft-t small{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:10.5px;line-height:1.55;color:var(--mu)}
.cc-more{display:flex;align-items:center;justify-content:center;gap:7px;width:100%;height:44px;margin-top:9px;border-radius:16px;background:#fff;border:1.5px solid rgba(31,194,87,.5);color:var(--g1);font-size:12.5px;font-weight:800;box-shadow:0 3px 10px rgba(31,194,87,.12)}
.cc-more svg{width:16px;height:16px;transition:transform .45s cubic-bezier(.22,1,.36,1)}
.cc-more span{display:inline-block;transition:opacity .15s ease,transform .15s ease}
.cc-more span.sw{opacity:0;transform:translateY(4px)}
.cc-more{transition:background .25s,box-shadow .25s,transform .15s}
.cc.all .cc-more svg{transform:rotate(180deg)}
.totop{position:fixed;left:50%;bottom:calc(var(--bot) + 86px);z-index:19;width:46px;height:46px;border-radius:50%;display:grid;place-items:center;color:var(--on);background:var(--grad);box-shadow:0 8px 20px rgba(40,140,80,.35);opacity:0;pointer-events:none;transform:translateX(-50%) scale(.8);transition:opacity .25s,transform .25s}
.totop.on{opacity:1;pointer-events:auto;transform:translateX(-50%) scale(1)}
.totop svg{width:22px;height:22px}
.empty{grid-column:1/-1;text-align:center;color:var(--mu);padding:34px 0}

/* account */
.link{display:flex;align-items:center;gap:11px;width:100%;text-align:right;padding:9px 11px;margin-top:8px;border-radius:16px;background:var(--sf);border:1px solid var(--line);box-shadow:var(--sh2)}
.link .ti{background:var(--grad);color:var(--on);border:0;border-radius:50%}
.link small{display:block;color:var(--mu);font-size:11px;line-height:1.4}
.link b{display:block;direction:ltr;text-align:right;font-size:13.5px;line-height:1.5}
.link .go{margin-inline-start:auto;color:var(--g2)}
.link .go svg{width:18px;height:18px;transform:scaleX(-1)}

/* account */
.ac{background:var(--sf);border:1px solid var(--line);border-radius:20px;padding:14px;box-shadow:var(--sh2);margin-bottom:10px}
.ac h3{margin:0 0 10px;font-size:13px;font-weight:800;display:flex;align-items:center;gap:8px}
.ac h3 .ti{width:28px;height:28px;border-radius:9px}.ac h3 .ti svg{width:15px;height:15px}
.pf{display:flex;align-items:center;gap:12px}
.pf .av{width:62px;height:62px;font-size:24px}
.pf .info{flex:1;overflow:hidden}.pf .nm{font-size:16px;font-weight:800;line-height:1.5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pf .un{color:var(--mu);font-size:12px;direction:ltr;text-align:right;line-height:1.4}
.idc{display:inline-flex;align-items:center;gap:5px;margin-top:6px;padding:2px 9px;border-radius:999px;border:1px dashed var(--line);font-size:11px;color:var(--mu);direction:ltr}
.idc svg{width:12px;height:12px}
.ring{position:relative;width:132px;height:132px;margin:2px auto 10px}
.ring svg{transform:rotate(-90deg);width:100%;height:100%}
.ring .c{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.ring b{font-size:22px;line-height:1.2}.ring span{font-size:10.5px;color:var(--mu)}
.kv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.k{padding:9px 10px;border-radius:14px;background:var(--sf2);border:1px solid var(--line)}
.k span{display:block;color:var(--mu);font-size:10.5px;line-height:1.5}.k b{display:block;font-size:13px;line-height:1.6}
.k.wide{grid-column:1/-1}.k small{display:block;color:var(--mu);font-size:10.5px;line-height:1.7;margin-top:2px}
.warn{margin-bottom:10px;padding:9px 12px;border-radius:13px;background:rgba(243,216,74,.18);border:1px solid rgba(217,170,40,.5);font-size:12px;line-height:1.9}
.row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:9px 0;border-top:1px dashed var(--line);font-size:12.5px}
.row:first-of-type{border-top:0;padding-top:0}
.row span{color:var(--mu)}.row b{font-weight:700;text-align:left}
.tag{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;background:var(--tint)}
.tag.warn2{background:rgba(243,216,74,.25)}.tag.bad2{background:rgba(214,69,69,.14);color:var(--bad)}
.lk{display:flex;align-items:center;gap:8px;margin-top:8px;padding:6px 6px 6px 10px;border-radius:13px;background:var(--sf2);border:1px solid var(--line)}
.lk code{flex:1;direction:ltr;text-align:left;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px;color:var(--g1);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;padding:8px 14px;border-radius:12px;font-size:12px;font-weight:700;background:var(--grad);color:var(--on)}
.btn.ghost{background:var(--sf2);color:var(--tx);border:1px solid var(--line)}
.btn svg{width:15px;height:15px}.btns{display:flex;gap:8px;margin-top:10px}.btns .btn{flex:1}
.note{margin-top:6px;padding:10px 12px;border-radius:14px;background:var(--sf2);border:1px solid var(--line);font-size:12px;color:var(--mu);line-height:1.9;text-align:right}
.skel{height:13px;border-radius:7px;margin:10px 0;background:linear-gradient(90deg,var(--sf2),var(--line),var(--sf2));background-size:200% 100%;animation:sk 1.2s infinite}
@keyframes sk{to{background-position:-200% 0}}

/* nav */
nav{position:fixed;left:12px;right:12px;bottom:calc(var(--bot) + 8px);max-width:496px;margin:0 auto;z-index:20;display:grid;grid-template-columns:repeat(3,1fr);gap:4px;padding:5px;border-radius:22px;
  background:color-mix(in srgb,var(--sf) 88%,transparent);border:1px solid var(--line);box-shadow:var(--sh);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
nav button{display:flex;flex-direction:column;align-items:center;gap:1px;padding:7px 0 6px;border-radius:17px;font-size:11px;font-weight:600;color:var(--mu);transition:background .25s,color .25s}
nav button svg{width:21px;height:21px}
nav button.on{background:var(--grad);color:var(--on);font-weight:700;box-shadow:0 3px 10px rgba(68,199,93,.3)}

/* sheet */
.ov{position:fixed;inset:0;background:rgba(2,12,6,.55);opacity:0;pointer-events:none;transition:opacity .3s;z-index:30;-webkit-backdrop-filter:blur(2px);backdrop-filter:blur(2px)}
.ov.on{opacity:1;pointer-events:auto}
.sheet{position:fixed;left:0;right:0;bottom:0;z-index:31;display:flex;flex-direction:column;max-width:560px;margin:0 auto;
  max-height:84%;min-height:0;background:var(--sf);border-radius:26px 26px 0 0;box-shadow:0 -10px 36px rgba(0,0,0,.28);
  transform:translateY(105%);visibility:hidden;transition:transform .36s cubic-bezier(.2,.9,.25,1),max-height .3s ease,min-height .3s ease,border-radius .3s,visibility 0s .36s;will-change:transform}
.sheet.on{transform:none;visibility:visible;transition:transform .36s cubic-bezier(.2,.9,.25,1),max-height .3s ease,min-height .3s ease,border-radius .3s}
.sheet.drag{transition:none}
.sheet.full{max-height:calc(100% - var(--top) - 6px);min-height:calc(100% - var(--top) - 6px);border-radius:22px 22px 0 0}
.shh{flex:none;padding:8px 14px 10px;touch-action:none;cursor:grab;border-bottom:1px solid transparent;transition:border-color .2s}
.sheet.scrolled .shh{border-color:var(--line)}
.grab{width:40px;height:4.5px;border-radius:3px;background:var(--line);margin:0 auto 10px}
.sh-top{display:flex;align-items:center;gap:10px}
.sh-top .ti{width:44px;height:44px;border-radius:14px}.sh-top .ti svg{width:23px;height:23px}
.tt{flex:1;overflow:hidden}.tt b{display:block;font-size:16px;line-height:1.5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tt small{display:block;color:var(--mu);font-size:11.5px;line-height:1.4}
.ib{flex:none;width:36px;height:36px;border-radius:12px;display:grid;place-items:center;background:var(--sf2);border:1px solid var(--line);color:var(--tx)}
.ib svg{width:18px;height:18px}.ib:active{transform:scale(.92)}
.shb{flex:1;overflow-y:auto;overscroll-behavior:contain;padding:2px 14px calc(var(--bot) + 18px);-webkit-overflow-scrolling:touch}
.sh-d{margin:2px 0 4px;padding:11px 13px;border-radius:15px;background:var(--sf2);border:1px solid var(--line);color:var(--mu);font-size:13px;line-height:1.95}
.sh-meta{display:flex;gap:7px;flex-wrap:wrap;margin:10px 0 2px}
.chp{display:inline-flex;align-items:center;gap:5px;padding:3px 10px;border-radius:999px;background:var(--tint);font-size:11px;font-weight:600}
.sh-h2{display:flex;align-items:center;justify-content:space-between;margin:16px 2px 6px}
.sh-h2 b{font-size:13.5px}
.mini{font-size:11.5px;font-weight:700;color:var(--g1);padding:4px 10px;border-radius:999px;background:var(--tint)}
.cmd{display:flex;flex-wrap:wrap;align-items:center;gap:2px 8px;width:100%;text-align:right;margin-top:6px;padding:7px 10px;border-radius:11px;background:var(--sf2);border:1px solid var(--line);cursor:pointer;-webkit-tap-highlight-color:transparent;transition:background .2s,border-color .2s}
.cmd:active{background:var(--tint)}
.cmd.ok{background:var(--tint);border-color:var(--g2)}
.cmd code{flex:1;min-width:0;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;color:var(--g1);font-weight:700;word-break:break-word;line-height:1.55}
.cmd code small{display:block;color:var(--mu);font-weight:400;font-family:inherit;font-size:10.5px;line-height:1.5}
.cmd svg{width:15px;height:15px;color:var(--mu);opacity:.6;flex:none}
.opc{margin-top:6px;padding:4px 13px;border-radius:15px;background:var(--sf2);border:1px solid var(--line)}
.opc .row{padding:10px 0}
.sw{position:relative;flex:none;width:48px;height:28px;border-radius:999px;background:var(--line);transition:background .2s,opacity .2s}
.sw i{position:absolute;top:3px;inset-inline-start:3px;width:22px;height:22px;border-radius:50%;background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.28);transition:inset-inline-start .2s}
.sw.on{background:var(--grad)}.sw.on i{inset-inline-start:23px}
.gbtns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:6px}
.gb{min-height:48px;padding:8px 10px;border-radius:15px;border:1px solid var(--line);font:inherit;font-size:12.5px;font-weight:700;line-height:1.5;text-align:center;transition:.2s}
.gb.on{color:var(--g1);background:rgba(68,199,93,.13);border-color:rgba(68,199,93,.35)}
.gb.off{color:var(--bad);background:rgba(214,69,69,.11);border-color:rgba(214,69,69,.3)}
.gb:last-child:nth-child(odd){grid-column:1/-1}
.gb.busy{opacity:.45;pointer-events:none}
.sw.busy,.pe-x.busy,.mini.busy{opacity:.45;pointer-events:none}
.pe{position:relative}
.pe-x{position:absolute;top:6px;inset-inline-end:6px;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;background:var(--sf);border:1px solid var(--line);color:var(--mu);font-size:14px;line-height:1;box-shadow:var(--sh2)}
.mini.bad{color:var(--bad);background:rgba(214,69,69,.12)}
/* premium emoji grid */
.pegrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:6px}
.pe{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;aspect-ratio:1/1;padding:14px 8px 12px;border-radius:22px;background:var(--sf2);border:1px solid var(--line);box-shadow:var(--sh2);text-align:center;overflow:hidden}
.pe-c{flex:1;min-height:0;width:100%;display:grid;place-items:center}
.pe-c img,.pe-c video{width:86px;height:86px;object-fit:contain;display:block}
.pe-f{font-size:68px;line-height:1;opacity:.95}
.pe-s{display:block;max-width:100%;color:var(--mu);font-size:11.5px;font-weight:600;line-height:1.5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pe-s i{font-style:normal;font-size:15px;vertical-align:-1px}
.pe-t{display:block;max-width:100%;padding:3px 9px;border-radius:999px;background:var(--tint);font-size:11px;font-weight:700;line-height:1.5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ch2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:6px}
.chb{padding:10px 8px;border-radius:13px;background:var(--sf2);border:1px solid var(--line);font-size:12.5px;font-weight:700;text-align:center;transition:.2s}
.chb.on{background:var(--grad);color:var(--on);border-color:transparent}
.fp{padding:2px 0 12px}
.fph{display:flex;justify-content:space-between;align-items:center;width:100%;padding:9px 12px;border-radius:12px;background:var(--sf);border:1px solid var(--line);font-size:12.5px;font-weight:700}
.fph em{font-style:normal;color:var(--g1);margin-inline-start:6px}.fph i{display:inline-block;transition:transform .2s;font-style:normal;color:var(--mu)}.fph.cl i{transform:rotate(180deg)}
.fpb{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;margin-top:8px;overflow:hidden}
.fpb.anim{animation:fpd .28s ease both}@keyframes fpd{from{opacity:0;transform:translateY(-8px);max-height:0}to{opacity:1;transform:none;max-height:420px}}
.chb.bad{grid-column:1/-1;background:rgba(214,69,69,.12);color:var(--bad);border-color:rgba(214,69,69,.3)}
.calc{margin-top:6px;padding:10px;border-radius:18px;background:var(--sf2);border:1px solid var(--line)}
.cdisp{direction:ltr;text-align:right;min-height:52px;padding:10px 14px;margin-bottom:8px;border-radius:14px;background:var(--sf);border:1px solid var(--line);font-size:26px;font-weight:800;line-height:1.5;word-break:break-all;font-family:ui-monospace,Menlo,Consolas,monospace}
.ckeys{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;direction:ltr}
.ck{padding:14px 0;border-radius:14px;background:var(--sf);border:1px solid var(--line);font-size:18px;font-weight:700}
.ck:active{transform:scale(.94)}.ck.op{background:var(--tint);color:var(--g1)}.ck.eq{background:var(--grad);color:var(--on);border-color:transparent}.ck.cl{background:rgba(214,69,69,.12);color:var(--bad)}
.chb.busy{opacity:.45;pointer-events:none}
.tlbox{display:flex;gap:8px;margin-top:6px;margin-bottom:2px}
.tlbox input{flex:1;min-width:0;padding:10px 12px;border-radius:13px;background:var(--sf2);border:1px solid var(--line);font:inherit;font-size:13px;color:inherit;direction:ltr;text-align:left}
.tlbox .chb{padding:10px 18px}
.lst{margin-top:6px;border-radius:15px;background:var(--sf2);border:1px solid var(--line);overflow:hidden}
.li{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 12px;border-top:1px dashed var(--line);font-size:12.5px;line-height:1.7}
.li:first-child{border-top:0}
.li b{font-weight:700;word-break:break-word}
.li span{color:var(--mu);font-size:11.5px;direction:ltr;text-align:left;word-break:break-all;max-width:55%}
.li-e{padding:14px 12px;text-align:center;color:var(--mu);font-size:12.5px}
.clr{display:flex;width:100%;align-items:center;justify-content:center;gap:6px;margin-top:8px;padding:11px;border-radius:14px;font-size:13px;font-weight:700;background:rgba(214,69,69,.12);color:var(--bad);border:1px solid rgba(214,69,69,.3)}
.clr.busy{opacity:.45;pointer-events:none}
.pbox{margin-top:6px;padding:12px;border-radius:18px;background:var(--sf2);border:1px solid var(--line)}
.pbox .pt{font-size:13px;font-weight:800;margin:0 0 8px}
.pin{display:block;width:100%;height:44px;padding:0 13px;border-radius:13px;border:1px solid var(--line);background:var(--sf);color:var(--tx);font:inherit;font-size:14px;outline:0}
.pin:focus{border-color:var(--g2)}
.pin+.pin{margin-top:8px}
.pbox .btn{width:100%;margin-top:10px;padding:11px 14px;font-size:13px}
.pbox .btn.busy{opacity:.5;pointer-events:none}
.pnote{margin-top:6px;color:var(--mu);font-size:11px;line-height:1.7}
.pcnt{float:left;direction:ltr;color:var(--mu);font-size:11px;font-weight:600}
.pph{display:flex;align-items:center;gap:12px}
.pph .pv{flex:none;width:64px;height:64px;border-radius:50%;overflow:hidden;display:grid;place-items:center;background:var(--sf);border:1px dashed var(--line);color:var(--mu);font-size:22px}
.pph .pv img{width:100%;height:100%;object-fit:cover;display:block}
.pph .btn{margin-top:0;flex:1}
.tbox{margin-top:2px;padding:11px 13px;border-radius:14px;background:var(--sf2);border:1px solid var(--line);font-size:13px;line-height:1.9;white-space:pre-wrap;word-break:break-word;min-height:44px}
.sh-hint{margin:2px 2px 4px;color:var(--mu);font-size:11.5px;line-height:1.8}
.gd{margin:8px 0 0;padding:0;list-style:none}
.gd li{position:relative;padding:8px 28px 8px 12px;margin-top:6px;border-radius:12px;background:var(--sf2);border:1px solid var(--line);color:var(--mu);font-size:12.5px;line-height:1.9}
.gd li::before{content:"";position:absolute;right:12px;top:17px;width:6px;height:6px;border-radius:50%;background:var(--g2)}
.hint.pn{border-style:solid;background:var(--tint);color:inherit}
.hint{margin-top:12px;padding:9px 12px;border-radius:12px;background:var(--sf2);border:1px dashed var(--line);color:var(--mu);font-size:12px;line-height:1.9}
/* ایموجی پریمیوم داخل متن‌ها (منشی / محتوا / کامنت اول / بنر) */
.pe-i,.li span.pe-i{display:inline-block;width:1.4em;height:1.4em;max-width:none;line-height:1.4em;text-align:center;vertical-align:-.32em;overflow:hidden;direction:ltr;word-break:normal;font-size:inherit;color:inherit}
.pe-i img,.pe-i video{width:100%;height:100%;object-fit:contain;display:block}
/* تبچی: طراحی ویژه */
.tb-top{padding:2px 2px 0}.tb-top .tt b{font-size:22px;font-weight:900}
.tb-sec{margin:20px 4px 8px;color:var(--mu);font-size:12.5px;font-weight:700}
.tb-ban{display:flex;align-items:center;gap:10px;width:100%;margin-top:10px;padding:16px 18px;border-radius:22px;text-align:right;background:rgba(31,194,87,.12);border:1px solid rgba(31,194,87,.4)}
.tb-ban:active{transform:scale(.985)}
.tb-tx{flex:1}.tb-tx b{display:block;font-size:15px;font-weight:800;line-height:1.6}.tb-tx small{display:block;margin-top:2px;color:var(--mu);font-size:12.5px;line-height:1.8}
.tb-n{flex:none;min-width:40px;height:40px;padding:0 8px;border-radius:13px;display:grid;place-items:center;background:rgba(31,194,87,.2);border:1px solid rgba(31,194,87,.4);font-size:16px;font-weight:700}
.tb-ch{flex:none;color:var(--g1);font-size:26px;line-height:1;font-weight:700}
.tb-card{margin-top:10px;padding:16px 16px 14px;border-radius:22px;background:var(--sf2);border:1px solid var(--line)}
.tb-card>b{display:block;font-size:15px;font-weight:800;line-height:1.7}
.tb-card p{margin:6px 0 12px;color:var(--mu);font-size:12.5px;line-height:2}
.tb-t2{display:flex;align-items:center;justify-content:space-between;gap:10px;margin:6px 2px 8px}.tb-t2 b{font-size:16px;font-weight:800}
.chb.tb-b{display:block;width:100%;margin-top:8px;padding:14px 12px;border-radius:16px;background:rgba(31,194,87,.11);border:1px solid rgba(31,194,87,.4);font-size:13.5px;font-weight:700}
.tb-bg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.tb-bg .chb.tb-b{margin-top:0}
.chb.tb-b small{display:block;color:var(--mu);font-weight:600;font-size:11px}
.tb-bx{margin-top:2px}.tb-bx .chp{margin-inline-end:6px}
.tb-back{margin-top:14px}
/* حساب: کارت ارزش موجودی و فهرست اطلاعات */
.vc{background:linear-gradient(135deg,#ffffff,#e8f7ee 70%,#fff7d0);border-color:rgba(31,194,87,.4)}
.vc-top{display:flex;align-items:center;gap:12px;direction:rtl}
.vc-ic{flex:none;width:46px;height:46px;border-radius:15px;display:grid;place-items:center;background:var(--grad);color:var(--on)}
.vc-ic svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.vc-tx small{display:block;color:var(--mu);font-size:11.5px}.vc-tx b{display:block;font-size:24px;line-height:1.35;color:var(--ink)}.vc-tx b i{font-style:normal;font-size:13px;color:var(--mu);font-weight:700}
.vc-bar{height:9px;margin:12px 0 5px;border-radius:99px;background:rgba(31,194,87,.15);overflow:hidden}
.vc-bar i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#1fc257,#fec608);transition:width .9s cubic-bezier(.2,.8,.3,1)}
.vc-bar.warn i{background:linear-gradient(90deg,#fec608,#f2a900)}.vc-bar.bad i{background:linear-gradient(90deg,#ec4a4f,#f07a55)}
.vc-cap{color:var(--mu);font-size:10.5px;margin-bottom:10px}
.vc-t3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}.vc-t3 .k{background:rgba(255,255,255,.75);text-align:center;padding:9px 4px}
.vc-t3 .k b{font-size:13.5px;color:var(--ink)}.vc-t3 .k small{display:inline;font-size:9.5px;color:var(--mu);margin:0}
.il{padding:4px 12px}
.ir{display:flex;align-items:center;gap:11px;padding:11px 0;border-top:1px solid var(--line)}.ir:first-child{border-top:0}
.ir .ti{width:38px;height:38px;border-radius:12px;flex:none}.ir .ti svg{width:19px;height:19px}
.ir .it{flex:1;min-width:0}.ir .it b{display:block;font-size:13.5px;line-height:1.5}.ir .it small{display:block;color:var(--mu);font-size:10.5px;line-height:1.5}
.ir .iv{flex:none;max-width:48%;text-align:left;font-size:12.5px;font-weight:700;color:var(--ink);direction:rtl}
/* داشبورد: کارت حساب + بنر سلف */
.sum{position:relative;z-index:6;overflow:hidden;gap:10px;padding:8px 12px;margin-bottom:12px;border-radius:22px;background:linear-gradient(135deg,#ffffff,#e8f7ee 70%,#fff7d0);border:1px solid rgba(31,194,87,.4);box-shadow:var(--sh);color:var(--tx)}
.sum:before{content:"";position:absolute;width:180px;height:180px;border-radius:50%;right:-60px;top:-90px;background:radial-gradient(circle,rgba(254,198,8,.28),transparent 70%);pointer-events:none}
.sum>*{position:relative}
.sum .av{width:42px;height:42px;font-size:17px;border:0;background:var(--grad);color:var(--on);box-shadow:0 0 0 2px #fff,0 0 0 3.5px #fec608,0 0 10px rgba(254,198,8,.4)}
.sum .si b{color:var(--ink);font-size:14.5px}.sum .si>span{color:var(--mu)}
.sc-r{flex:none;display:flex;flex-direction:column;align-items:flex-end;gap:7px}
.sum .bal{display:flex;align-items:center;gap:7px;padding:5px 11px;border-radius:999px;background:#fff6cc;border:1px solid rgba(240,180,0,.6);text-align:initial;color:var(--ink)}
.sum .bal b{display:block;font-size:15px;line-height:1.4;color:var(--ink)}
.sc-r{flex-direction:row;align-items:center;gap:10px}
.stb{display:inline-block;vertical-align:middle;flex:none;width:13px;height:13px;border-radius:50%;background:#9aa9a0;transition:background .25s,box-shadow .25s}
.stb.on{background:#2fd35a;box-shadow:0 0 0 3px rgba(47,211,90,.3),0 0 10px rgba(47,211,90,.8)}
.stb.off{background:#ec4a4f;box-shadow:0 0 0 3px rgba(236,74,79,.3),0 0 10px rgba(236,74,79,.75)}
.bat{width:22px;height:22px;color:#e6a800;flex:none}
.sum .pill{margin:0;padding:3px 10px;font-size:10.5px;background:var(--tint);border:1px solid rgba(31,194,87,.4);color:var(--ink);white-space:nowrap}
.vb{position:relative;overflow:hidden;margin-top:0;border-radius:28px;background:#eaf6ee;border:1px solid var(--line);box-shadow:0 12px 34px rgba(15,61,30,.18);line-height:0}
.vb-img{display:block;width:100%;height:auto;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
.vb-hot{position:absolute;display:block;border-radius:999px;background:transparent;-webkit-tap-highlight-color:transparent}
.vb-start{left:18%;width:64%;top:75.8%;height:10.2%}
.toast{position:fixed;left:50%;bottom:calc(var(--bot) + 30px);transform:translate(-50%,18px) scale(.96);opacity:0;z-index:60;display:flex;align-items:center;gap:8px;max-width:calc(100% - 40px);padding:11px 20px;border-radius:999px;background:#0f2e1a;color:#fff;font-size:13px;font-weight:700;line-height:1.4;box-shadow:0 10px 28px rgba(0,0,0,.35);border:1px solid rgba(116,224,138,.35);transition:opacity .22s,transform .26s cubic-bezier(.2,.9,.25,1);pointer-events:none;white-space:nowrap}
.toast.on{opacity:1;transform:translate(-50%,0) scale(1)}
@media (max-width:350px){.brand{font-size:25px}.lg{width:46px;height:46px}.av{width:44px;height:44px}.bal{padding:7px 9px}.bal b{font-size:17px}}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}
</style>
</head>
<body>
<div id="app">
<main id="main"><div class="wrap">
    <div class="sum st">
      <div class="av" id="av"></div>
      <div class="si"><b id="sname">…</b><span id="suser"></span></div>
      <div class="sc-r">
        <span class="stb" id="stb" role="img" aria-label="وضعیت سلف"></span><div class="bal" role="img" aria-label="شارژ به میلی‌آمپر"><b id="sbal">—</b><svg class="bat" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="6.8" width="16" height="10.4" rx="2.8" fill="none" stroke="currentColor" stroke-width="1.8"/><rect x="20.2" y="10.4" width="1.9" height="3.2" rx=".95" fill="currentColor"/><path d="M11.6 8.6 8.6 12.4h2.7l-.9 3.2 3.1-4h-2.7z" fill="currentColor"/></svg></div>
      </div>
    </div>
  <section class="page on" id="p-home">
    <div class="vb st" style="--n:1">
      <img class="vb-img" id="vbimg" alt="AtlasSelf" draggable="false">
      <button class="vb-hot vb-start press" id="vbgo" type="button" aria-label="همین حالا شروع کنید"></button>
    </div>
    <h2>دسته‌بندی قابلیت‌ها</h2>
    <div id="catlist"></div>
  </section>

  <section class="page" id="p-feat">
    <div class="search">
      <div class="sbox"><svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <input id="q" type="search" placeholder="جست‌وجوی قابلیت یا دستور" autocomplete="off" enterkeyhint="search"></div>
      <div class="cats" id="cats"></div>
    </div>
    <div class="rc" id="rc"></div>
    <div class="fgrid" id="grid"></div>
  </section>

  <section class="page" id="p-acc">
    <div id="acc"></div>
  </section>
</div></main>

<nav>
  <button data-t="home" class="on"><svg class="i" viewBox="0 0 24 24"><rect x="3.5" y="3.5" width="7" height="9" rx="2"/><rect x="13.5" y="3.5" width="7" height="5" rx="2"/><rect x="13.5" y="11.5" width="7" height="9" rx="2"/><rect x="3.5" y="15.5" width="7" height="5" rx="2"/></svg>داشبورد</button>
  <button data-t="feat"><svg class="i" viewBox="0 0 24 24"><path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/></svg>قابلیت‌ها</button>
  <button data-t="acc"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4.5 20.5c1.2-4 4.2-5.8 7.5-5.8s6.3 1.8 7.5 5.8"/></svg>حساب کاربری</button>
</nav>
<button class="totop" id="totop" type="button" aria-label="رفتن به بالا"><svg class="i" viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></svg></button>
</div>
<div class="ov" id="ov"></div><div class="sheet" id="sheet"></div><div class="toast" id="toast"></div>

<script>
var DATA = {"cats":["پروفایل","پیام و تعامل","امنیت و مدیریت","سرچ و رسانه","زبان و ویس","ابزار و سرگرمی"],"features":[{"key":"p_clock","name":"ساعت","icon":"⏰","desc":"از این بخش ساعت را روی اسم یا بیو فعال کن، فونت را انتخاب کن یا هر دو را خاموش کن.","cmds":[],"cat":"پروفایل"},{"key":"p_action","name":"اکشن","icon":"🎭","desc":"هر وقت کسی در پیوی برایت پیام بفرستد، وانمود می‌شود که داری یک کار انجام می‌دهی (مثلاً تایپ یا فرستادن عکس). فقط برای پیوی است.","cmds":[],"cat":"پروفایل"},{"key":"p_profile","name":"مدیریت پروفایل","icon":"👤","desc":"بدون نیاز به رفتن به پروفایل، اطلاعات حسابت رو مستقیم از همین چت تغییر بده.","cmds":[],"cat":"پروفایل"},{"key":"p_copyprofile","name":"کپی پروفایل","icon":"👥","desc":"روی پیام هر کسی ریپلای کن و دستور رو بفرست؛ عکس پروفایل، اسم (نام و نام خانوادگی) و بیوگرافی‌اش روی اکانت خودت کپی می‌شه.","cmds":[[".کپی پروفایل","ریپلای؛ عکس + اسم + بیو"],[".کپی عکس","ریپلای"],[".کپی اسم","ریپلای"],[".کپی بیو","ریپلای"]],"cat":"پروفایل"},{"key":"p_readall","name":"سین خودکار","icon":"👁️","desc":"هر دسته‌ای را فعال کنی، از همان لحظه با آمدن هر پیام از طرف آن دسته، کل آن چت سین می‌خورد.","cmds":[],"cat":"پیام و تعامل"},{"key":"p_monshi","name":"منشی","icon":"🤖","desc":"وقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ تایمی که تنظیم می‌کنی، از ارسال دوباره برای همون فرد جلوگیری می‌کنه.","cmds":[[".منشی متن [متن]",""],[".منشی متن","ریپلای روی یک پیام"],[".منشی تایم [ثانیه]",""],[".منشی روشن",""],[".منشی خاموش",""]],"cat":"پیام و تعامل"},{"key":"p_tabchi","name":"تبچی","icon":"📢","desc":"","cmds":[[".ثبت بنر","ریپلای روی پیام بنر"],[".تایم بنر [شماره] [ثانیه]","داخل همان چتی که می‌خواهی ارسال شود"],[".تایم بنر 1 30","مثال"]],"cat":"پیام و تعامل"},{"key":"p_autoreply","name":"پاسخ خودکار","icon":"💬","desc":"هر کلمه‌ای رو که ثبت کنی، وقتی کسی دقیقاً همون کلمه رو برات بفرسته، پاسخی که تعیین کردی خودکار براش ارسال می‌شه.","cmds":[[".افزودن پاسخ کلمه = پاسخ",""],[".حذف پاسخ کلمه",""]],"cat":"پیام و تعامل"},{"key":"p_react","name":"ریکت","icon":"❤️","desc":"روی پیام یه نفر ریپلای کن و ریکتش رو تنظیم کن. از اون به بعد، هرجا (پیوی یا گروه) پیامی ازون فرد ببینی، خودکار همون ریکت رو می‌زنی.","cmds":[[".ریکت 🤣","ریپلای روی پیام همان فرد؛ ایموجی پریمیوم هم می‌شود"],[".حذف ریکت","ریپلای روی پیام همان فرد"]],"cat":"پیام و تعامل"},{"key":"p_friend","name":"دوست و دشمن","icon":"🤝","desc":"هر کسی رو که تنظیم دوست کنی، توی هر چتی که پیام بده، یکی از جواب‌هایی که ثبت کردی به‌صورت تصادفی روی پیامش ریپلای می‌شه. دشمن هم دقیقاً همین‌طوره، با جواب‌های جداگانه.","cmds":[[".تنظیم دوست","ریپلای روی پیام فرد"],[".حذف دوست","ریپلای روی پیام فرد"],[".افزودن جواب دوست [متن]",""],[".حذف جواب دوست [متن یا شماره]",""],[".تنظیم دشمن","ریپلای روی پیام فرد"],[".حذف دشمن","ریپلای روی پیام فرد"],[".افزودن جواب دشمن [متن]",""],[".حذف جواب دشمن [متن یا شماره]",""]],"cat":"پیام و تعامل"},{"key":"p_comment","name":"کامنت اول","icon":"📝","desc":"متن دلخواهت را برای ارسال به‌عنوان اولین کامنت تنظیم کن و کانال‌ها را ثبت کن.","cmds":[[".کامنت اول","باز کردن بخش کامنت اول در پنل"],[".متن کامنت (متن)",""],[".کامنت افزودن @channel",""],[".کامنت حذف @channel",""]],"cat":"پیام و تعامل"},{"key":"p_content","name":"محتوا","icon":"📋","desc":"یک دستور دلخواه برای متن‌های پرتکرارت ثبت کن؛ بعد از ارسال همون دستور، پیامت خودکار با متن جایگزین ویرایش می‌شه.","cmds":[[".محتوا متن نقطه‌دار = متن جواب",""],[".محتوا .شماره کارت = 603733.....","مثال"],[".محتوا حذف .شماره کارت",""]],"cat":"پیام و تعامل"},{"key":"p_premium_emoji","name":"ایموجی پریمیوم","icon":"💎","desc":"هر ایموجی ساده‌ای که ثبت کنی، از این به بعد وقتی توی چت بفرستیش خودکار به ایموجی پریمیوم واقعی تبدیل می‌شه.","cmds":[[".ثبت ایموجی (پریمیوم) (ساده)",""],[".حذف ایموجی (ایموجی)","ایموجی عادی یا پریمیوم"]],"cat":"پیام و تعامل","guide":["ایموجی‌های ثبت‌شده در همین بخش نمایش داده می‌شوند و بعد از ثبت، لیست به‌روزرسانی می‌شود.","برای حذف همه موارد از دکمه «پاکسازی لیست ایموجی» استفاده کن."]},{"key":"p_textmode","name":"حالت متن","icon":"✨","desc":"استایل پیام‌هایی را که می‌فرستی عوض می‌کند؛ برای برگشت به حالت عادی، حالت را خاموش کن.","cmds":[],"cat":"پیام و تعامل"},{"key":"p_spam","name":"اسپم","icon":"💣","desc":"هر متنی رو با هر سرعتی که بخوای، پشت‌سرهم توی همین چت می‌فرسته.","cmds":[[".اسپم [تعداد] [سرعت] [متن]",""],[".اسپم 10 سریع سلام","مثال"],[".حذف اسپم [شماره]","توقف اسپم در حال اجرا"]],"cat":"پیام و تعامل","guide":["سرعت یا یک عدد (ثانیه) است یا یکی از: سریع، متوسط، آهسته."]},{"key":"p_schedule","name":"زمان‌دار","icon":"⏱️","desc":"پیامت ذخیره می‌شود و دقیقاً در زمان مشخص‌شده در همین چت ارسال می‌شود.","cmds":[[".زماندار [زمان] [متن پیام]",""],[".زماندار 60 سلام","مثال"],[".زماندار 10m سلام","مثال"],[".زماندار 2h سلام","مثال"]],"cat":"پیام و تعامل","guide":["واحدها: s ثانیه، m دقیقه، h ساعت، d روز.","اگر واحد ننویسی، عدد به‌صورت ثانیه حساب می‌شود."]},{"key":"p_guard","name":"نگهبان چت","icon":"🛡️","desc":"هر وقت کسی توی پیوی یا گروه‌هایی که توشونی، پیامشو ویرایش یا پاک کنه، همون لحظه یه کپی از نسخه‌ی اصلیش رو توی «پیام‌های ذخیره‌شده» برات می‌فرسته. با دکمه‌های پایین، هر کدوم رو جدا برای پیوی و گروه روشن/خاموش کن.","cmds":[[".نگهبان افزودن","اضافه‌کردن همین گروه به لیست"],[".نگهبان حذف","حذف همین گروه از لیست"]],"cat":"امنیت و مدیریت"},{"key":"p_locks","name":"قفل‌ها","icon":"🔐","desc":"دکمه‌ی اول، همه‌ی پیوی رو کاملاً می‌بنده. دکمه‌های پایین‌تر، فقط پیام‌هایی با اون نوع خاص محتوا رو پاک می‌کنن (مثلاً فقط پیام‌های حاوی لینک). افرادی که توی لیست استثنا باشن، از همه‌ی این قفل‌ها معافن.","cmds":[[".افزودن استثنا (یوزرنیم یا آیدی عددی)",""],[".حذف استثنا (یوزرنیم یا آیدی عددی)",""]],"cat":"امنیت و مدیریت"},{"key":"p_filter","name":"فیلتر کلمات","icon":"🚫","desc":"هر کلمه‌ای که فیلتر کنی، توی هر گروه و پیویی که دسترسی داری، وقتی کسی بفرستدش خودکار پاک می‌شه.","cmds":[[".فیلتر کلمه [کلمه]",""],[".حذف فیلتر [کلمه]",""]],"cat":"امنیت و مدیریت"},{"key":"p_forcejoin","name":"عضویت اجباری","icon":"🛑","desc":"تا وقتی کسی در کانال‌های لیست عضو نشود، پیام‌هایش در پیویت پاک می‌شود و به‌جایش پیامی با دکمه‌ی عضویت و بررسی برایش می‌رود.","cmds":[[".افزودن اجباری [لینک] [اسم دکمه]",""],[".حذف اجباری [اسم یا لینک]",""]],"cat":"امنیت و مدیریت"},{"key":"p_mute","name":"سکوت","icon":"🔇","desc":"روی پیام یک نفر ریپلای کن؛ پیام‌های بعدیِ او در همان چت خودکار پاک می‌شوند.","cmds":[[".سکوت","با ریپلای روی پیام همان فرد"],[".ازادی","برداشتن سکوت (با ریپلای)"]],"cat":"امنیت و مدیریت"},{"key":"p_tag","name":"تگ","icon":"🎯","desc":"همه‌ی اعضای گروه (یا فقط ادمین‌ها) رو خبر می‌کنه.","cmds":[[".تگ",""],[".تگ [متن]",""],[".تگ","با ریپلای روی یک پیام"],[".تگ ادمین [متن]",""]],"cat":"امنیت و مدیریت"},{"key":"p_purge","name":"حذف","icon":"🧹","desc":"آخرین پیام‌های داخل چت رو پاک می‌کنه.","cmds":[[".حذف [تعداد]",""]],"cat":"امنیت و مدیریت"},{"key":"p_info","name":"آیدی","icon":"🆔","desc":"اطلاعات کامل هر کسی رو (نام، یوزرنیم، آیدی عددی) بهت می‌ده.","cmds":[[".ایدی","با ریپلای روی پیام همان فرد"]],"cat":"امنیت و مدیریت"},{"key":"p_nosy","name":"فضول‌ها","icon":"👀","desc":"","cmds":[],"cat":"امنیت و مدیریت"},{"key":"p_logo","name":"لوگوساز","icon":"🎨","desc":"متنی که بخواهی را روی یکی از ۱۰ مدل پس‌زمینه‌ی آماده می‌گذارد و برایت عکس می‌فرستد.","cmds":[[".لوگو [متن] [شماره مدل]",""],[".لوگو AtlasSelf 4","مثال"]],"cat":"سرچ و رسانه"},{"key":"p_music","name":"سرچ آهنگ","icon":"🎵","desc":"اسم آهنگ یا خواننده را بنویس؛ پیدا می‌کند و خودِ آهنگ را در همین چت می‌فرستد.","cmds":[[".اهنگ [اسم]",""],[".اهنگ تتلو","مثال"]],"cat":"سرچ و رسانه"},{"key":"p_roundvideo","name":"ساخت ویدیو گرد","icon":"⭕","desc":"ویدیوی ریپلای‌شده را به ویدیو گرد (ویدیو مسیج) تبدیل می‌کند؛ ویدیوی اصلی دست‌نخورده می‌ماند.","cmds":[[".ویدیو مسیج","ریپلای روی ویدیو"]],"cat":"سرچ و رسانه"},{"key":"p_dl","name":"دانلودر","icon":"📥","desc":"به‌راحتی در هر چتی هر چیزی را با لینک دانلود کن. ویدیو از اینستاگرام، یوتیوب، تیک‌تاک و پینترست؛ موزیک از اسپاتیفای، اپل‌موزیک، ساندکلاد و یوتیوب‌موزیک؛ و پیام‌های تلگرامِ محدودشده.","cmds":[[".دانلود [لینک]","اینستاگرام، یوتیوب، تیک‌تاک، پینترست"],[".تلگرام [لینک]","پیام گروه یا کانالی که فوروارد/دانلودش بسته است"],[".موزیک [لینک]","اسپاتیفای، اپل‌موزیک، ساندکلاد، یوتیوب‌موزیک"],[".موزیک توقف","توقف دانلود پلی‌لیست"]],"cat":"سرچ و رسانه"},{"key":"p_screen","name":"اسکرین","icon":"📸","desc":"یک پیام را به‌شکل اسکرین‌شات می‌سازد و می‌فرستد.","cmds":[[".اسکرین","ریپلای روی پیام موردنظر"]],"cat":"سرچ و رسانه"},{"key":"p_qr","name":"کیوآر کد","icon":"⬛","desc":"متن، لینک یا عکسی که بدهی را به کیوآرکد تبدیل می‌کند؛ برعکسش هم می‌تواند محتوای یک کیوآرکد را از روی عکس بخواند.","cmds":[[".کیوار ساخت [متن یا لینک]",""],[".کیوار خواندن","ریپلای روی عکس کیوآرکد"]],"cat":"سرچ و رسانه"},{"key":"p_translate","name":"ترجمه","icon":"🌍","desc":"روی هر پیامی ریپلای کنی، متنش را به هر زبانی که بخواهی ترجمه می‌کند و پیام را ادیت می‌زند. بیش از ۵۰ زبان پشتیبانی می‌شود.","cmds":[[".ترجمه [زبان]","ریپلای روی پیام"],[".ترجمه انگلیسی","مثال"],[".ترجمه روسی","مثال"]],"cat":"زبان و ویس"},{"key":"p_tts","name":"تبدیل متن به ویس","icon":"🎤","desc":"هر متنی بنویسی را به یک ویس با صدای طبیعی تبدیل می‌کند و در همین چت می‌فرستد.","cmds":[[".ویس [متن]",""],[".ویس سلام","مثال"]],"cat":"زبان و ویس"},{"key":"p_calc","name":"ماشین حساب","icon":"🧮","desc":"ماشین‌حساب هوشمند با دکمه‌های شیشه‌ای.","cmds":[],"cat":"ابزار و سرگرمی"},{"key":"p_crypto","name":"قیمت ارز","icon":"💰","desc":"قیمت لحظه‌ای دلار، طلا، سکه و بیش از ۵۰ ارز و رمزارز را می‌آورد.","cmds":[[".ارز","لیست کامل"],[".دلار",""],[".طلا","۱۸ عیار، ۲۴ عیار، مثقال، اونس"],[".سکه","امامی، بهار آزادی، نیم، ربع، گرمی"],[".طلا۱۸",""],[".طلا۲۴",""],[".مثقال",""],[".اونس",""],[".امامی",""],[".بهار",""],[".نیم",""],[".ربع",""],[".گرمی",""],[".تتر","USDT"],[".بیتکوین","BTC"],[".اتریوم","ETH"],[".ترون","TRX"],[".دوج","DOGE"],[".سولانا","SOL"],[".شیبا","SHIB"],[".کاردانو","ADA"],[".ریپل","XRP"],[".تون","TON"],[".نات‌کوین","NOT"],[".پپ","PEPE"],[".لایت‌کوین","LTC"],[".بیت‌کوین‌کش","BCH"],[".بایننس‌کوین","BNB"],[".پولکادات","DOT"],[".چین‌لینک","LINK"],[".استلار","XLM"],[".مونرو","XMR"],[".اتریوم‌کلاسیک","ETC"],[".فایل‌کوین","FIL"],[".اپتوس","APT"],[".آربیتروم","ARB"],[".اپتیمیزم","OP"],[".آوالانچ","AVAX"],[".نئو","NEO"],[".وی‌چین","VET"],[".الگورند","ALGO"],[".کازماس","ATOM"],[".تزوس","XTZ"],[".آیوتا","IOTA"],[".زدکش","ZEC"],[".دش","DASH"],[".ایاس","EOS"],[".کوانتوم","QTUM"],[".ویوز","WAVES"],[".زیلیکا","ZIL"],[".انجین‌کوین","ENJ"],[".دیسنترالند","MANA"],[".سندباکس","SAND"],[".اپیکوین","APE"],[".چیلیز","CHZ"],[".گالا","GALA"],[".فلوکی","FLOKI"],[".بونک","BONK"],[".وردکوین","WLD"],[".رندر","RENDER"],[".هدرا","HBAR"]],"cat":"ابزار و سرگرمی"},{"key":"p_cheat","name":"تقلب","icon":"🎲","desc":"همان دفعه‌ی اول نتیجه‌ی دلخواهت را می‌آورد (تاس با هر عدد، بقیه‌ی بازی‌ها همیشه برنده).","cmds":[[".تاس [1 تا 6]",""],[".فوتبال","گل می‌شود"],[".بسکتبال","توپ در سبد"],[".بولینگ","استرایک"],[".دارت","وسط هدف"],[".کازینو","۷۷۷ جکپات"]],"cat":"ابزار و سرگرمی"},{"key":"p_anim","name":"انیمیشن","icon":"💖","desc":"پیام را با انیمیشن چت ویرایش می‌کند.","cmds":[[".قلب",""]],"cat":"ابزار و سرگرمی"},{"key":"p_meow","name":"میو","icon":"😺","desc":"","cmds":[[".میو روشن",""],[".میو خاموش",""]],"cat":"ابزار و سرگرمی"},{"key":"p_proxy","name":"پروکسی","icon":"🔌","desc":"جدیدترین پروکسی‌های تلگرام را از چند کانال معتبر جمع می‌کند.","cmds":[[".پروکسی",""]],"cat":"ابزار و سرگرمی"}]};
var UI = {"p_locks":{"toggle":"قفل پیوی","groups":[{"title":"","hint":"","items":[{"id":"t0","label":"قفل لینک"},{"id":"t1","label":"قفل یوزرنیم"},{"id":"t2","label":"قفل عکس"},{"id":"t3","label":"قفل ریپلای"},{"id":"t4","label":"قفل استیکر"},{"id":"t5","label":"قفل GIF"},{"id":"t6","label":"قفل فوروارد"},{"id":"t7","label":"قفل هایدلینک"}]}],"lists":[{"id":"exc","title":"لیست استثناها","empty":"هنوز کسی به لیست استثنا اضافه نشده.","clear":true}],"stats":[["معاف از قفل پیوی","0"]]},"p_filter":{"toggle":"فیلتر کلمات","lists":[{"id":"w","title":"کلمات فیلترشده","empty":"هنوز کلمه‌ای فیلتر نشده.","clear":true}],"stats":[["کلمات ثبت‌شده","0"]]},"p_autoreply":{"toggle":"پاسخ‌خودکار","lists":[{"id":"r","title":"لیست پاسخ‌ها (کلمه ⬅ پاسخ)","empty":"هنوز پاسخی ثبت نشده.","clear":true}],"stats":[["تعداد پاسخ‌ها","0"]]},"p_forcejoin":{"toggle":"عضویت اجباری","lists":[{"id":"c","title":"لیست عضویت اجباری","empty":"هنوز چیزی اضافه نشده.","clear":true}]},"p_react":{"toggle":"ریکت خودکار","lists":[{"id":"r","title":"لیست ریکت‌ها","empty":"هنوز کسی به لیست ریکت‌ها اضافه نشده.","clear":true}],"stats":[["تعداد ریکت‌ها","0"]]},"p_readall":{"groups":[{"title":"چت‌هایی که سین می‌خورند","hint":"","items":[{"id":"contacts","label":"مخاطبین"},{"id":"strangers","label":"غریبه‌ها"}]}]},"p_guard":{"groups":[{"title":"","hint":"","grid":true,"items":[{"id":"pvd","label":"ذخیره حذف پیوی"},{"id":"pve","label":"ذخیره ویرایش پیوی"},{"id":"gd","label":"ذخیره حذف گروه"},{"id":"ge","label":"ذخیره ویرایش گروه"},{"id":"pvt","label":"ذخیره عکس/ویدیو تایمی"}]}],"lists":[{"id":"g","title":"گروه‌های تحت نظارت","empty":"لیست خالی است؛ یعنی نگهبان روی همه‌ی گروه‌ها فعال است.","clear":true}]},"p_action":{"groups":[{"title":"","hint":"","btn":true,"items":[{"id":"online","label":"همیشه آنلاین"}]}],"choices":[{"id":"act","title":"اکشن در پیوی","options":[{"v":"تایپ","l":"تایپ"},{"v":"ویس","l":"ویس"},{"v":"عکس","l":"عکس"},{"v":"ویدیو","l":"ویدیو"},{"v":"گرد","l":"گرد"},{"v":"سند","l":"سند"},{"v":"بازی","l":"بازی"},{"v":"استیکر","l":"استیکر"}],"toggle_same":true,"off":""}]},"p_comment":{"toggle":"کامنت اول","info":[["متن کامنت","کامنت اول 🥇"]],"lists":[{"id":"ch","title":"کانال‌های ثبت‌شده","empty":"هنوز کانالی ثبت نشده.","clear":true}]},"p_content":{"lists":[{"id":"c","title":"لیست محتواها (دستور ⬅ متن)","empty":"هنوز محتوایی ثبت نشده.","clear":true}],"stats":[["محتواهای ثبت‌شده","0"]]},"p_monshi":{"toggle":"منشی","info":[["متن منشی","سلام! در اسرع وقت پاسخ می‌دهم. 🌹"],["تایم ارسال دوباره (ثانیه)","60"]]},"p_tabchi":{"toggle":"تبچی","groups":[{"title":"","hint":"","items":[{"id":"antirip","label":"ضد ریپ / فاصله امن"}]}],"lists":[{"id":"b","title":"بنرهای ثبت‌شده","empty":"هنوز هیچ بنری ثبت نشده.","clear":true}]},"p_textmode":{"choices":[{"id":"mode","title":"استایل پیام‌ها","options":[{"v":"بولد","l":"بولد"},{"v":"کج","l":"کج"},{"v":"مونو","l":"مونو"},{"v":"خط‌خورده","l":"خط‌خورده"},{"v":"زیرخط","l":"زیرخط"},{"v":"اسپویلر","l":"اسپویلر"},{"v":"تدریجی","l":"تدریجی"}],"toggle_same":false,"off":"❌ خاموش کردن استایل"}]},"p_profile":{"groups":[{"title":"","hint":"","items":[{"id":"namefont","label":"فونت چرخشی اسم"}]}]},"p_clock":{"groups":[{"title":"روشن/خاموش","hint":"","items":[{"id":"name","label":"ساعت اسم"},{"id":"bio","label":"ساعت بیو"}]}],"choices":[{"id":"font","title":"فونت ساعت اسم","options":[{"v":1,"l":"12345"},{"v":2,"l":"𝟏𝟐𝟑𝟒𝟓"},{"v":3,"l":"¹²³⁴⁵"},{"v":4,"l":"₁₂₃₄₅"},{"v":5,"l":"۱۲۳۴۵"},{"v":6,"l":"❶❷❸❹❺"},{"v":7,"l":"①②③④⑤"},{"v":8,"l":"𝟙𝟚𝟛𝟜𝟝"},{"v":9,"l":"𝟭𝟮𝟯𝟰𝟱"},{"v":10,"l":"𝟷𝟸𝟹𝟺𝟻"},{"v":11,"l":"１２３４５"}],"toggle_same":false,"off":"","def":1,"attach":"name","after":false},{"id":"bfont","title":"فونت ساعت بیو","options":[{"v":1,"l":"12345"},{"v":2,"l":"𝟏𝟐𝟑𝟒𝟓"},{"v":3,"l":"¹²³⁴⁵"},{"v":4,"l":"₁₂₃₄₅"},{"v":5,"l":"۱۲۳۴۵"},{"v":6,"l":"❶❷❸❹❺"},{"v":7,"l":"①②③④⑤"},{"v":8,"l":"𝟙𝟚𝟛𝟜𝟝"},{"v":9,"l":"𝟭𝟮𝟯𝟰𝟱"},{"v":10,"l":"𝟷𝟸𝟹𝟺𝟻"},{"v":11,"l":"１２３４５"}],"toggle_same":false,"off":"","def":1,"attach":"bio","after":false},{"id":"colon","title":"نوع دو نقطه","options":[{"v":0,"l":":"},{"v":1,"l":"⦂"},{"v":2,"l":"بدون دو نقطه"}],"toggle_same":false,"off":"","def":0,"attach":"","after":true},{"id":"h12","title":"فرمت ساعت","options":[{"v":false,"l":"۲۴ ساعته"},{"v":true,"l":"۱۲ ساعته"}],"toggle_same":false,"off":"","def":false,"attach":"","after":true}]},"p_friend":{"lists":[{"id":"f","title":"لیست دوست","empty":"هنوز دوستی تنظیم نشده.","clear":true},{"id":"fr","title":"جواب‌های دوست","empty":"هنوز جوابی برای دوست‌ها ثبت نشده.","clear":true},{"id":"e","title":"لیست دشمن","empty":"هنوز دشمنی تنظیم نشده.","clear":true},{"id":"er","title":"جواب‌های دشمن","empty":"هنوز جوابی برای دشمن‌ها ثبت نشده.","clear":true}],"stats":[["دوست‌ها","0"],["دشمن‌ها","0"]]},"p_spam":{"lists":[{"id":"s","title":"اسپم‌های در حال اجرا","empty":"الان هیچ اسپمی در حال اجرا نیست.","clear":false}]},"p_nosy":{"lists":[{"id":"n","title":"فضول‌ها (جدیدترین‌ها)","empty":"هنوز فضولی ثبت نشده.","clear":false}]},"p_premium_emoji":{"toggle":"تبدیل خودکار به ایموجی پریمیوم","stats":[["ایموجی ثبت‌شده","0"]]}};
var IC = {
 p_textmode:'<path d="M3 19 9 5l6 14M5.2 14h7.6"/><path d="M19 10v7M19 10c-2 0-3 1.3-3 3.5s1 3.5 3 3.5"/>',
 p_clock:'<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity=".16"/><path d="M12 6.8V12l3.4 2"/><circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none"/>',
 p_guard:'<path d="M12 3 5 6v5.5c0 4.4 3 7.8 7 9.5 4-1.7 7-5.1 7-9.5V6z" fill="currentColor" fill-opacity=".16"/><path d="m9 12 2.2 2.2L15.5 10"/>',
 p_ping:'<path d="M3 12h4l3-7 4 14 3-7h4"/>',
 p_logo:'<rect x="3" y="4" width="18" height="16" rx="3" fill="currentColor" fill-opacity=".16"/><circle cx="9" cy="10" r="1.7" fill="currentColor" stroke="none"/><path d="m4 18 5-5 4 4 3-3 4 4"/>',
 p_locks:'<rect x="5" y="11" width="14" height="10" rx="2.5" fill="currentColor" fill-opacity=".16"/><path d="M8 11V8a4 4 0 0 1 8 0v3M12 16.5v1.5"/><circle cx="12" cy="15.4" r="1.4" fill="currentColor" stroke="none"/>',
 p_action:'<path d="M3.5 4.5h17v7.5a8.5 8.5 0 0 1-17 0z" fill="currentColor" fill-opacity=".16"/><path d="M7.2 10.2c.8-1.1 2.2-1.1 3 0M13.8 10.2c.8-1.1 2.2-1.1 3 0"/><path d="M7.8 14.6c2.3 2.2 5.9 2.2 8.4 0"/><path d="M3.5 4.5c2.5 1.2 5 1.7 8.5 1.7s6-.5 8.5-1.7"/>',
 p_monshi:'<rect x="4" y="8" width="16" height="12" rx="4" fill="currentColor" fill-opacity=".16"/><path d="M12 8V5M2.5 12.5v4M21.5 12.5v4M9.5 17h5"/><circle cx="12" cy="3.8" r="1.4" fill="currentColor" stroke="none"/><circle cx="9" cy="13" r="1.3" fill="currentColor" stroke="none"/><circle cx="15" cy="13" r="1.3" fill="currentColor" stroke="none"/>',
 p_filter:'<path d="M4 5h16l-6.2 7.6V19l-3.6 2v-8.4z" fill="currentColor" fill-opacity=".16"/><circle cx="19" cy="19.5" r="1.7" fill="currentColor" stroke="none"/>',
 p_autoreply:'<path d="M21 12a8 8 0 0 1-11.5 7.2L4 20.5l1.4-4.5A8 8 0 1 1 21 12z" fill="currentColor" fill-opacity=".16"/><circle cx="8.5" cy="12" r="1.1" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none"/><circle cx="15.5" cy="12" r="1.1" fill="currentColor" stroke="none"/>',
 p_forcejoin:'<circle cx="9" cy="8" r="3.5" fill="currentColor" fill-opacity=".16"/><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5"/><path d="M17 11l2 2 3.5-3.5"/>',
 p_dl:'<path d="M4 16h16v4H4z" fill="currentColor" fill-opacity=".16"/><path d="M12 4v11M7.5 10.5 12 15l4.5-4.5"/><path d="M5 20h14"/>',
 p_react:'<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.3 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z" fill="currentColor" fill-opacity=".16"/><circle cx="19.5" cy="4.5" r="1.7" fill="currentColor" stroke="none"/>',
 p_spam:'<path d="M21 3 3.5 10.5l7 3 3 7z" fill="currentColor" fill-opacity=".16"/><path d="M21 3 10.5 13.5"/><path d="M3 4h4M2 7h2.5"/>',
 p_info:'<rect x="3" y="5" width="18" height="14" rx="3" fill="currentColor" fill-opacity=".16"/><circle cx="9" cy="11" r="2"/><path d="M6 16c.5-1.7 1.7-2.4 3-2.4s2.5.7 3 2.4M14.5 10h4M14.5 13.5h3"/>',
 p_tag:'<circle cx="12" cy="12" r="3.5" fill="currentColor" fill-opacity=".16"/><path d="M15.5 12v1.5a2.5 2.5 0 0 0 5 0V12a8.5 8.5 0 1 0-3.4 6.8"/>',
 p_purge:'<path d="M6.5 7l1 13h9l1-13z" fill="currentColor" fill-opacity=".16"/><path d="M4 7h16M10 7V4h4v3M10.5 11v6M13.5 11v6"/>',
 p_translate:'<rect x="2.5" y="3" width="12" height="12" rx="3" fill="currentColor" fill-opacity=".16" stroke="none"/><path d="M4 6h9M8.5 4v2M6 6c.5 3 2.5 5.5 5.5 7M11.5 6C10.5 10 8 13 4.5 14.5"/><path d="m13 20 4-9 4 9M14.5 17h5"/>',
 p_anim:'<path d="M11 3.5l1.9 5 5 1.9-5 1.9-1.9 5-1.9-5-5-1.9 5-1.9z" fill="currentColor" fill-opacity=".16"/><path d="M18.5 14.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" fill="currentColor" stroke="none"/>',
 p_cheat:'<rect x="2.5" y="7" width="19" height="11" rx="5.5" fill="currentColor" fill-opacity=".16"/><path d="M8 10.5v4M6 12.5h4"/><circle cx="15.5" cy="11.5" r="1.1" fill="currentColor" stroke="none"/><circle cx="18" cy="14" r="1.1" fill="currentColor" stroke="none"/>',
 p_tts:'<rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" fill-opacity=".16"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/>',
 p_music:'<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5" fill="currentColor" fill-opacity=".16"/><circle cx="17.5" cy="16" r="2.5" fill="currentColor" fill-opacity=".16"/><path d="M9 9.5l11-2"/>',
 p_tabchi:'<path d="M4 10v4h3l8 4V6L7 10z" fill="currentColor" fill-opacity=".16"/><path d="M7 14l1.4 5h2.6l-1-4.2"/><path d="M18.5 9.5a4 4 0 0 1 0 5"/>',
 p_comment:'<path d="M4 5h16v11H9l-5 4z" fill="currentColor" fill-opacity=".16"/><path d="M8 9.5h8M8 12.5h5"/><circle cx="19" cy="5" r="2.2" fill="currentColor" stroke="none"/>',
 p_crypto:'<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity=".16"/><path d="M14.5 9.2c-.5-1-1.5-1.5-2.7-1.5-1.5 0-2.6.8-2.6 2 0 3 5.8 1.5 5.8 4.5 0 1.2-1.2 2-2.7 2-1.3 0-2.4-.6-3-1.6M12 6v1.7M12 16.3V18"/>',
 p_readall:'<path d="M2.5 12.5l4 4L14 8.5"/><path d="M10 15.8l1 1L20.5 7.5"/>',
 p_proxy:'<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity=".16"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/><circle cx="18" cy="6" r="1.6" fill="currentColor" stroke="none"/>',
 p_qr:'<rect x="4" y="4" width="6" height="6" rx="1" fill="currentColor" fill-opacity=".16"/><rect x="14" y="4" width="6" height="6" rx="1" fill="currentColor" fill-opacity=".16"/><rect x="4" y="14" width="6" height="6" rx="1" fill="currentColor" fill-opacity=".16"/><path d="M14 14h2.5v2.5M20 14v.01M14 20h2.5M20 17.5V20h-1.5"/>',
 p_profile:'<circle cx="12" cy="8" r="4" fill="currentColor" fill-opacity=".16"/><path d="M4.5 20.5c1.2-4 4.2-5.8 7.5-5.8s6.3 1.8 7.5 5.8z" fill="currentColor" fill-opacity=".16"/><circle cx="19" cy="4.5" r="1.8" fill="currentColor" stroke="none"/>',
 p_schedule:'<circle cx="12" cy="13.5" r="7.5" fill="currentColor" fill-opacity=".16"/><path d="M12 9.5v4l2.5 1.5M9.5 3h5M12 3v3"/><circle cx="12" cy="13.5" r="1.1" fill="currentColor" stroke="none"/>',
 p_screen:'<circle cx="12" cy="12" r="3.2" fill="currentColor" fill-opacity=".16"/><path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/>',
 p_friend:'<circle cx="9" cy="8.5" r="3.2" fill="currentColor" fill-opacity=".16"/><circle cx="17" cy="9.5" r="2.5"/><path d="M3 20c.5-3.5 3-5.2 6-5.2s5.5 1.7 6 5.2M16 14.5c2.6 0 4.5 1.4 5 4.5"/><circle cx="19.5" cy="4" r="1.5" fill="currentColor" stroke="none"/>',
 p_mute:'<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z" fill="currentColor" fill-opacity=".16"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
 p_expire:'<rect x="3" y="7.5" width="16" height="9" rx="2.5"/><path d="M21.5 11v2M7 10.5v3M10.5 10.5v3"/>',
 p_content:'<rect x="5" y="4" width="14" height="17" rx="2.5" fill="currentColor" fill-opacity=".16"/><rect x="9" y="2.3" width="6" height="3.4" rx="1.2" fill="currentColor" stroke="none"/><path d="M8.5 10h7M8.5 14h7M8.5 17.5h4"/>',
 p_premium_emoji:'<path d="M6.5 4h11L21 9.5 12 20 3 9.5z" fill="currentColor" fill-opacity=".16"/><path d="M3 9.5h18M9 4l-1.5 5.5L12 20l4.5-10.5L15 4"/><circle cx="12" cy="2.2" r="0" fill="currentColor" stroke="none"/>',
 p_calc:'<rect x="5" y="3" width="14" height="18" rx="3" fill="currentColor" fill-opacity=".16"/><rect x="8" y="6" width="8" height="3.5" rx="1" fill="currentColor" stroke="none"/><path d="M8.5 13h.01M12 13h.01M15.5 13h.01M8.5 17h.01M12 17h.01M15.5 17h.01"/>',
 p_nosy:'<circle cx="7" cy="16" r="3.5" fill="currentColor" fill-opacity=".16"/><circle cx="17" cy="16" r="3.5" fill="currentColor" fill-opacity=".16"/><path d="M10.5 16h3M5 12.7 7 5h2.5l1.2 4.5M19 12.7 17 5h-2.5l-1.2 4.5"/><circle cx="7" cy="16" r="1" fill="currentColor" stroke="none"/><circle cx="17" cy="16" r="1" fill="currentColor" stroke="none"/>',
 p_roundvideo:'<circle cx="12" cy="12" r="8.5" fill="currentColor" fill-opacity=".16"/><path d="m10 9 5 3-5 3z" fill="currentColor" stroke="none"/>',
 p_copyprofile:'<circle cx="8.5" cy="7.5" r="3.3" fill="currentColor" fill-opacity=".16"/><path d="M2.5 19.5c.6-3.4 3-5.2 6-5.2"/><rect x="12.5" y="11.5" width="9" height="9" rx="2.5" fill="currentColor" fill-opacity=".16"/><circle cx="17" cy="16" r="1.4" fill="currentColor" stroke="none"/>',
 p_meow:'<path d="M5 10V4.5L9 7.5h6l4-3V10a7 7 0 0 1-14 0z" fill="currentColor" fill-opacity=".16"/><circle cx="9.5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="14.5" cy="12" r="1" fill="currentColor" stroke="none"/><path d="M10.5 15c.9.7 2.1.7 3 0M2.5 13.5H5M19 13.5h2.5"/>',
 p_miniapp:'<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
 close:'<path d="M6 6l12 12M18 6 6 18"/>', expand:'<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', shrink:'<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>', share:'<path d="M12 15V4M8 8l4-4 4 4M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6"/>', gift:'<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13M5 12v8h14v-8M8.5 8a2.5 2.5 0 1 1 0-5C11 3 12 8 12 8s1-5 3.5-5a2.5 2.5 0 1 1 0 5"/>', check:'<path d="m5 12.5 4.5 4.5L19 7.5"/>', wallet:'<path d="M4 7.5A2.5 2.5 0 0 1 6.5 5H19v3"/><rect x="3" y="8" width="18" height="12" rx="3"/><path d="M16 14h.01"/>', chev:'<path d="m9 6 6 6-6 6"/>', down:'<path d="m6 9 6 6 6-6"/>', copy:'<rect x="9" y="9" width="11" height="11" rx="2.5"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>'
};
function svg(k){return '<svg class="i" viewBox="0 0 24 24">'+(IC[k]||IC.p_info)+'</svg>'}
var LINKS = [
  ["p_monshi","آیدی ربات","@AtlasSelfBot","https://t.me/AtlasSelfBot"],
  ["p_profile","مالک و مدیریت","@Im_Iliiya","https://t.me/Im_Iliiya"],
  ["p_autoreply","گپ پشتیبانی","@AtlasSelfGap","https://t.me/AtlasSelfGap"],
  ["p_tabchi","چنل رسمی","@AtlasSelf","https://t.me/AtlasSelf"]
];
var tg = window.Telegram && window.Telegram.WebApp;
/* ═══ اتصال به سرور سلف ═══
   این فایل می‌تواند روی هاست جدا (public_html) باشد و سرور سلف (app.py) جای دیگری اجرا شود.
   وقتی صفحه را خودِ miniapp.py سرو می‌کند (مثل /atls/miniapp یا /atls/miniapp.html) باید «خالی» بماند:
   آدرس‌ها نسبی هستند و به خودِ همین آدرس صفحه می‌روند. فقط اگر این HTML روی هاست دیگری است آدرس سلف را بنویس،
   مثال: var ATLAS_API = "https://example.com/atls"؛ برای تست هم می‌شود ?api=https://... به لینک اضافه کرد. */
var ATLAS_API = "";
var API_BASE = (function(){
  var b = ATLAS_API;
  try{
    var m = location.search.match(/[?&]api=([^&]+)/);
    if(!b && m){ b = decodeURIComponent(m[1]); try{localStorage.setItem("atlas_api",b)}catch(e){} }
    if(!b){ try{b = localStorage.getItem("atlas_api")||""}catch(e){} }
  }catch(e){}
  b = String(b||"").trim().replace(/\/+$/,"");
  return /^https?:\/\//i.test(b) ? b : "";
})();
function apiURL(p){ return API_BASE ? API_BASE+"/"+p : p }
/* وضعیت اتصال به سرور/دیتابیس؛ دلیل شکست به کاربر نشان داده می‌شود (نه یک صفحهٔ خالی و بی‌صدا) */
var NET={reason:"",noacc:false};
function apiFetch(p,init){
  /* بارگذاری اولیه از داده‌ای است که سرور داخل خودِ صفحه گذاشته (BOOT)؛ درخواستی در کار نیست */
  if(window.BOOT&&window.BOOT[p]){
    var b=window.BOOT[p]; delete window.BOOT[p];
    return Promise.resolve(new Response(JSON.stringify(b),{status:200,headers:{"Content-Type":"application/json"}}));
  }
  /* بقیه (ذخیره‌ی تغییر، همگام‌سازی) به همین آدرس صفحه می‌رود، نه به آدرس جدا */
  var body={}; try{ body=JSON.parse(init.body) }catch(e){}
  body._a=p;
  var ni={}; for(var k in init) ni[k]=init[k];
  ni.body=JSON.stringify(body);
  var target=API_BASE?API_BASE+"/miniapp":location.pathname;
  return fetch(target,ni).then(function(r){
    var ct=(r.headers&&r.headers.get("content-type"))||"";
    if(ct.indexOf("json")<0) NET.reason="nojson:"+r.status;
    return r;
  });
}
function whyText(r,init,why){
  var c=(r&&r.reason)||why||"";
  if(!init) return "مینی‌اپ بیرون از تلگرام باز شده؛ برای اتصال به دیتابیس آن را با دکمه‌ی «باز کردن مینی اپ» از داخل ربات باز کن (در مرورگر معمولی امضای تلگرام وجود ندارد).";
  if(c==="bad_hash") return "امضای تلگرام با توکن ربات‌های سرور نمی‌خواند. MASTER_BOT_TOKEN و PANEL_BOT_TOKEN را روی هاست چک کن؛ اگر مینی‌اپ به ربات دیگری وصل است توکنش را در MINIAPP_BOT_TOKENS بگذار.";
  if(c==="no_tokens") return "روی سرور هیچ توکن رباتی تنظیم نشده (فایل .env یا متغیرهای محیطی هاست).";
  if(c==="expired") return "نشست مینی‌اپ منقضی شده؛ آن را ببند و دوباره از داخل تلگرام باز کن.";
  if(c.indexOf("nojson")===0) return "سرور پاسخ درستی نداد (کد "+c.split(":")[1]+"). برنامه‌ی پایتون را ری‌استارت کن و لاگ هاست را ببین.";
  if(c==="net") return "ارتباط با سرور برقرار نشد.";
  return "";
}
/* initData تلگرام: اول از خود SDK ، اگر خالی بود از hash آدرس (tgWebAppData) */
function getInit(){
  var i = (tg&&tg.initData)||"";
  if(i) return i;
  try{ var m = location.hash.match(/[#&]tgWebAppData=([^&]+)/); if(m) return decodeURIComponent(m[1]) }catch(e){}
  return "";
}
/* کاربر تلگرام: اول initDataUnsafe ، بعد user داخل خود initData */
function getTgUser(){
  var u = tg&&tg.initDataUnsafe&&tg.initDataUnsafe.user;
  if(u) return u;
  try{ var j = new URLSearchParams(getInit()).get("user"); if(j) return JSON.parse(j) }catch(e){}
  return null;
}
var $ = function(id){return document.getElementById(id)};
var fa = function(n){try{return Number(n).toLocaleString("fa-IR")}catch(e){return n}};
/* متن + entityهای ایموجی پریمیوم ([[offset,length,id]] بر پایه‌ی UTF-16) → HTML؛ ایموجی پریمیوم همان شکل خودش را نگه می‌دارد */
function rich(t,e){
  t=String(t==null?"":t); if(!Array.isArray(e)||!e.length) return esc(t);
  var out="",pos=0; e.slice().sort(function(a,b){return a[0]-b[0]}).forEach(function(x){
    var o=x[0],l=x[1]; if(o<pos||l<=0||o+l>t.length) return;
    out+=esc(t.slice(pos,o))+'<span class="pe-i" data-id="'+esc(x[2])+'">'+esc(t.slice(o,o+l))+'</span>'; pos=o+l; });
  return out+esc(t.slice(pos));
}
var fd = function(s){return String(s).replace(/\d/g,function(d){return "۰۱۲۳۴۵۶۷۸۹"[d]})};
var esc = function(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})};
var F = DATA.features, byKey = {}; F.forEach(function(f){byKey[f.key]=f});
(function(){var im=$("vbimg"),base=location.pathname.replace(/\/+$/,""),i=0;
  var c=[API_BASE?API_BASE+"/miniapp/banner":base+"/banner","miniapp_banner.gif","miniapp_banner.webp","miniapp_banner.png","miniapp_banner.jpg"];
  im.onerror=function(){ if(++i<c.length) im.src=c[i]; };
  if(!im.getAttribute("src")) im.src=c[0]})();
var curCat="همه", sheetOpen=false;

function setStat(on){var e=$("stb"); if(!e) return; e.className="stb "+(on?"on":"off");
  e.setAttribute("aria-label",on?"سلف روشن است":"سلف خاموش است");
}
function haptic(t){try{tg&&tg.HapticFeedback&&tg.HapticFeedback.impactOccurred(t||"light")}catch(e){}}
function openLink(u){ if(tg&&tg.openTelegramLink){tg.openTelegramLink(u)} else {window.open(u,"_blank")} }
(function(){
  if(tg){ try{tg.ready();tg.expand()}catch(e){} }
  document.documentElement.setAttribute("data-theme","light");
  try{ if(tg){ var c="#e6f6ee"; tg.setHeaderColor(c); tg.setBackgroundColor(c); tg.setBottomBarColor&&tg.setBottomBarColor(c);
    tg.disableVerticalSwipes&&tg.disableVerticalSwipes(); tg.BackButton&&tg.BackButton.onClick(sheetBack); } }catch(e){}
})();

function go(t){
  haptic(); closeSheet();
  document.querySelectorAll(".page").forEach(function(p){p.classList.toggle("on",p.id==="p-"+t)});
  document.querySelectorAll("nav button").forEach(function(b){b.classList.toggle("on",b.dataset.t===t)});
  $("main").scrollTop=0;
}
document.querySelectorAll("nav button").forEach(function(b){b.addEventListener("click",function(){go(b.dataset.t)})});



var CATICON={"پروفایل":"p_profile","پیام و تعامل":"p_react","امنیت و مدیریت":"p_guard","سرچ و رسانه":"p_music","زبان و ویس":"p_translate","ابزار و سرگرمی":"p_cheat"};
/* زیرنویس کارت: قابلیت دکمه‌دار = روشن/خاموش ، قابلیت دستوری = «دستور» ، بقیه = بدون زیرنویس */
function fcOn(k){
  var s=FS&&FS[k]; if(!s) return null; var st=s.state||{}, ops=s.ops||[];   /* FS بعداً در همین فایل ساخته می‌شود */
  if(ops.some(function(o){return o.type==="toggle"})) return !!st.on;
  var any=null;
  if(st.groups&&st.groups.length){ any=st.groups.some(function(g){return g.items.some(function(i){return i.on})}) }
  (st.choices||[]).forEach(function(c){ if(c.off||c.toggle_same){ any=!!any||c.value!=null } });
  return any;
}
function fcSub(f){
  var o=fcOn(f.key);
  if(o!==null) return {k:o?"on":"off",t:o?"روشن":"خاموش"};
  if(f.cmds.length) return {k:"cmd",t:"دستور"};
  return null;
}
function fcSubHTML(f){var s=fcSub(f); return s?'<small data-s="'+s.k+'">'+s.t+'</small>':''}
function fcHTML(f){return ftHTML(f,0)}  /* همان شکل کارت قابلیت‌های داخل دسته‌بندی */
function updTiles(){
  document.querySelectorAll(".fc[data-k]").forEach(function(el){
    var f=byKey[el.dataset.k]; if(!f) return;
    var t=el.querySelector(".t"); if(t) t.innerHTML='<b>'+esc(f.name)+'</b>'+fcSubHTML(f);
  });
  document.querySelectorAll(".ft[data-k]").forEach(function(el){
    var f=byKey[el.dataset.k]; if(!f) return;
    var st=fcSub(f), g=el.querySelector(".ft-tag"); el.setAttribute("data-s",st?st.k:"cfg"); if(g) g.textContent=st?st.t:"تنظیم";
  });
}
var CATMETA = {"پروفایل":{"d":"ظاهر، هویت، نام، بیو و شخصی‌سازی","p1":"#e4f7ec","p2":"#c9eed8"},"پیام و تعامل":{"d":"پیام‌ها، تعامل، منشی، پاسخ خودکار و ایموجی پریمیوم","p1":"#e6f8f1","p2":"#d4f1e6"},"امنیت و مدیریت":{"d":"قفل‌ها، نگهبان، فیلتر، مدیریت و امنیت اکانت","p1":"#e7f8e8","p2":"#cdeed3"},"سرچ و رسانه":{"d":"سرچ، دانلود، رسانه و اسکرین","p1":"#f0f9dc","p2":"#e0f2b8"},"زبان و ویس":{"d":"ترجمه و تبدیل متن به ویس","p1":"#e3f7ee","p2":"#fff4c8"},"ابزار و سرگرمی":{"d":"ماشین‌حساب، قیمت ارز، تقلب و سرگرمی","p1":"#fff7d3","p2":"#e3f6c9"}};
var CATART = {"پروفایل":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c0g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c0y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c0s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c0r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c0r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c0sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c0r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c0r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><rect x=\"20\" y=\"30\" width=\"54\" height=\"72\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.6\" stroke=\"url(#c0s)\" stroke-width=\"1.5\" filter=\"url(#c0sh)\" transform=\"rotate(-10 47.0 66.0)\"/><rect x=\"70\" y=\"14\" width=\"74\" height=\"96\" rx=\"14\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c0s)\" stroke-width=\"1.5\" filter=\"url(#c0sh)\" transform=\"rotate(4 107.0 62.0)\"/><circle cx=\"107\" cy=\"48\" r=\"17\" fill=\"url(#c0g)\" transform=\"rotate(4 107 62)\"/><circle cx=\"107\" cy=\"43\" r=\"6.5\" fill=\"#fff\" transform=\"rotate(4 107 62)\"/><path d=\"M96 60 C97 51 117 51 118 60 Z\" fill=\"#fff\" transform=\"rotate(4 107 62)\"/><rect x=\"88\" y=\"76\" width=\"38\" height=\"6\" rx=\"3\" fill=\"#054a27\" fill-opacity=\".75\" transform=\"rotate(4 107 62)\"/><rect x=\"94\" y=\"88\" width=\"26\" height=\"5\" rx=\"2.500\" fill=\"#1fc257\" fill-opacity=\".35\" transform=\"rotate(4 107 62)\"/><circle cx=\"146\" cy=\"26\" r=\"13\" fill=\"url(#c0y)\" stroke=\"#fff\" stroke-width=\"3\" filter=\"url(#c0sh)\"/><path d=\"m140.500 26 4.500 4.500 7.500-8.500\" stroke=\"#054a27\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><circle cx=\"170\" cy=\"78\" r=\"4\" fill=\"#1fc257\" fill-opacity=\"0.6\"/><circle cx=\"26\" cy=\"112\" r=\"3\" fill=\"#fec608\" fill-opacity=\"0.8\"/><circle cx=\"176\" cy=\"112\" r=\"3\" fill=\"#8ee05c\" fill-opacity=\"0.8\"/></svg>","پیام و تعامل":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c1g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c1y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c1s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c1r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c1r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c1sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c1r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c1r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><path d=\"M44 20 H116 A16 16 0 0 1 132 36 V62 A16 16 0 0 1 116 78 H84 L64 96 V78 H44 A16 16 0 0 1 28 62 V36 A16 16 0 0 1 44 20 Z\" fill=\"url(#c1g)\" filter=\"url(#c1sh)\"/><circle cx=\"54\" cy=\"49\" r=\"6\" fill=\"#fff\"/><circle cx=\"80\" cy=\"49\" r=\"6\" fill=\"#fff\" fill-opacity=\".9\"/><circle cx=\"106\" cy=\"49\" r=\"6\" fill=\"#fff\" fill-opacity=\".8\"/><rect x=\"98\" y=\"72\" width=\"76\" height=\"40\" rx=\"14\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c1s)\" stroke-width=\"1.5\" filter=\"url(#c1sh)\" transform=\"rotate(0 136.0 92.0)\"/><rect x=\"110\" y=\"84\" width=\"48\" height=\"6\" rx=\"3\" fill=\"#054a27\" fill-opacity=\".75\"/><rect x=\"110\" y=\"96\" width=\"30\" height=\"6\" rx=\"3\" fill=\"#1fc257\" fill-opacity=\".35\"/><circle cx=\"158\" cy=\"32\" r=\"15\" fill=\"url(#c1y)\" stroke=\"#fff\" stroke-width=\"3\" filter=\"url(#c1sh)\"/><path d=\"M158 41 C150 35 148 29 152 27 C155 25.500 157 27 158 29 C159 27 161 25.500 164 27 C168 29 166 35 158 41 Z\" fill=\"#054a27\"/><circle cx=\"22\" cy=\"100\" r=\"4\" fill=\"#fec608\" fill-opacity=\"0.8\"/><circle cx=\"180\" cy=\"76\" r=\"3\" fill=\"#1fc257\" fill-opacity=\"0.6\"/></svg>","امنیت و مدیریت":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c2g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c2y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c2s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c2r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c2r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c2sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c2r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c2r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><rect x=\"14\" y=\"44\" width=\"52\" height=\"48\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.8\" stroke=\"url(#c2s)\" stroke-width=\"1.5\" filter=\"url(#c2sh)\" transform=\"rotate(-6 40.0 68.0)\"/><rect x=\"24\" y=\"58\" width=\"32\" height=\"7\" rx=\"3.500\" fill=\"#1fc257\" fill-opacity=\".2\"/><circle cx=\"48\" cy=\"61.500\" r=\"6.500\" fill=\"url(#c2g)\"/><rect x=\"24\" y=\"74\" width=\"32\" height=\"7\" rx=\"3.500\" fill=\"#1fc257\" fill-opacity=\".2\"/><circle cx=\"32\" cy=\"77.500\" r=\"6.500\" fill=\"url(#c2y)\"/><path d=\"M104 12 L148 29 V64 C148 90 129 106 104 117 C79 106 60 90 60 64 V29 Z\" fill=\"url(#c2g)\" stroke=\"#fff\" stroke-width=\"3.500\" stroke-linejoin=\"round\" filter=\"url(#c2sh)\"/><path d=\"M95 62 V55 A9 9 0 0 1 113 55 V62\" stroke=\"#fff\" stroke-width=\"5\" fill=\"none\" stroke-linecap=\"round\"/><rect x=\"88\" y=\"60\" width=\"32\" height=\"28\" rx=\"7\" fill=\"#fff\"/><circle cx=\"104\" cy=\"72\" r=\"4.200\" fill=\"#054a27\"/><rect x=\"102.500\" y=\"74\" width=\"3\" height=\"8\" rx=\"1.500\" fill=\"#054a27\"/><rect x=\"146\" y=\"50\" width=\"42\" height=\"50\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c2s)\" stroke-width=\"1.5\" filter=\"url(#c2sh)\" transform=\"rotate(6 167.0 75.0)\"/><rect x=\"154\" y=\"76\" width=\"7\" height=\"14\" rx=\"3.500\" fill=\"#1fc257\"/><rect x=\"164\" y=\"66\" width=\"7\" height=\"24\" rx=\"3.500\" fill=\"#1fc257\"/><rect x=\"174\" y=\"54\" width=\"7\" height=\"36\" rx=\"3.500\" fill=\"#fec608\"/><circle cx=\"40\" cy=\"24\" r=\"4\" fill=\"#1fc257\" fill-opacity=\"0.6\"/><circle cx=\"176\" cy=\"20\" r=\"3.5\" fill=\"#fec608\" fill-opacity=\"0.9\"/></svg>","سرچ و رسانه":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c3g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c3y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c3s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c3r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c3r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c3sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c3r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c3r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><rect x=\"16\" y=\"40\" width=\"64\" height=\"52\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.8\" stroke=\"url(#c3s)\" stroke-width=\"1.5\" filter=\"url(#c3sh)\" transform=\"rotate(-8 48.0 66.0)\"/><circle cx=\"62\" cy=\"55\" r=\"5.500\" fill=\"url(#c3y)\" transform=\"rotate(-8 48 66)\"/><path d=\"M22 86 L40 62 L52 76 L60 68 L76 86 Z\" fill=\"url(#c3g)\" transform=\"rotate(-8 48 66)\"/><rect x=\"86\" y=\"12\" width=\"74\" height=\"52\" rx=\"13\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c3s)\" stroke-width=\"1.5\" filter=\"url(#c3sh)\" transform=\"rotate(5 123.0 38.0)\"/><circle cx=\"123\" cy=\"38\" r=\"15\" fill=\"url(#c3g)\" transform=\"rotate(5 123 38)\"/><path d=\"M119 30 L132 38 L119 46 Z\" fill=\"#fff\" transform=\"rotate(5 123 38)\"/><circle cx=\"110\" cy=\"88\" r=\"21\" fill=\"#fff\" fill-opacity=\".6\" stroke=\"url(#c3g)\" stroke-width=\"7\" filter=\"url(#c3sh)\"/><path d=\"M99 82 A12 12 0 0 1 110 76\" stroke=\"#fff\" stroke-width=\"3\" fill=\"none\" stroke-linecap=\"round\"/><line x1=\"126\" y1=\"104\" x2=\"142\" y2=\"120\" stroke=\"#054a27\" stroke-width=\"8\" stroke-linecap=\"round\"/><rect x=\"150\" y=\"92\" width=\"5\" height=\"10\" rx=\"2.500\" fill=\"#1fc257\"/><rect x=\"158\" y=\"80\" width=\"5\" height=\"22\" rx=\"2.500\" fill=\"#fec608\"/><rect x=\"166\" y=\"88\" width=\"5\" height=\"14\" rx=\"2.500\" fill=\"#1fc257\"/><rect x=\"174\" y=\"74\" width=\"5\" height=\"28\" rx=\"2.500\" fill=\"#fec608\"/><rect x=\"182\" y=\"86\" width=\"5\" height=\"16\" rx=\"2.500\" fill=\"#1fc257\"/><circle cx=\"30\" cy=\"22\" r=\"3.5\" fill=\"#fec608\" fill-opacity=\"0.9\"/></svg>","زبان و ویس":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c4g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c4y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c4s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c4r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c4r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c4sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c4r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c4r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><rect x=\"24\" y=\"59.0\" width=\"6\" height=\"10\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"38\" y=\"53.0\" width=\"6\" height=\"22\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"52\" y=\"57.0\" width=\"6\" height=\"14\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"66\" y=\"47.0\" width=\"6\" height=\"34\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"80\" y=\"54.0\" width=\"6\" height=\"20\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"94\" y=\"41.0\" width=\"6\" height=\"46\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"108\" y=\"51.0\" width=\"6\" height=\"26\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"122\" y=\"45.0\" width=\"6\" height=\"38\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"136\" y=\"55.0\" width=\"6\" height=\"18\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"150\" y=\"50.0\" width=\"6\" height=\"28\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"164\" y=\"58.0\" width=\"6\" height=\"12\" rx=\"3\" fill=\"url(#c4g)\" fill-opacity=\".35\"/><rect x=\"86\" y=\"12\" width=\"34\" height=\"62\" rx=\"17\" fill=\"url(#c4g)\" stroke=\"#fff\" stroke-width=\"3.500\" filter=\"url(#c4sh)\"/><line x1=\"95\" y1=\"28\" x2=\"111\" y2=\"28\" stroke=\"#fff\" stroke-opacity=\".75\" stroke-width=\"2\" stroke-linecap=\"round\"/><line x1=\"95\" y1=\"38\" x2=\"111\" y2=\"38\" stroke=\"#fff\" stroke-opacity=\".75\" stroke-width=\"2\" stroke-linecap=\"round\"/><line x1=\"95\" y1=\"48\" x2=\"111\" y2=\"48\" stroke=\"#fff\" stroke-opacity=\".75\" stroke-width=\"2\" stroke-linecap=\"round\"/><line x1=\"95\" y1=\"58\" x2=\"111\" y2=\"58\" stroke=\"#fff\" stroke-opacity=\".75\" stroke-width=\"2\" stroke-linecap=\"round\"/><path d=\"M76 60 A27 27 0 0 0 130 60\" stroke=\"#054a27\" stroke-width=\"5\" fill=\"none\" stroke-linecap=\"round\"/><line x1=\"103\" y1=\"87\" x2=\"103\" y2=\"104\" stroke=\"#054a27\" stroke-width=\"5\" stroke-linecap=\"round\"/><line x1=\"88\" y1=\"106\" x2=\"118\" y2=\"106\" stroke=\"#054a27\" stroke-width=\"5\" stroke-linecap=\"round\"/><rect x=\"24\" y=\"18\" width=\"40\" height=\"40\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c4s)\" stroke-width=\"1.5\" filter=\"url(#c4sh)\" transform=\"rotate(-9 44.0 38.0)\"/><text x=\"44\" y=\"46\" font-size=\"24\" text-anchor=\"middle\" fill=\"#054a27\" font-family=\"sans-serif\" transform=\"rotate(-9 44 38)\">文</text><rect x=\"142\" y=\"70\" width=\"40\" height=\"40\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.9\" stroke=\"url(#c4s)\" stroke-width=\"1.5\" filter=\"url(#c4sh)\" transform=\"rotate(8 162.0 90.0)\"/><text x=\"162\" y=\"98\" font-size=\"24\" font-weight=\"800\" text-anchor=\"middle\" fill=\"#1fc257\" font-family=\"sans-serif\" transform=\"rotate(8 162 90)\">A</text><circle cx=\"166\" cy=\"28\" r=\"4\" fill=\"#fec608\" fill-opacity=\"0.9\"/><circle cx=\"30\" cy=\"108\" r=\"3\" fill=\"#1fc257\" fill-opacity=\"0.6\"/></svg>","ابزار و سرگرمی":"<svg viewBox=\"0 0 200 130\" preserveAspectRatio=\"xMidYMid slice\" xmlns=\"http://www.w3.org/2000/svg\" aria-hidden=\"true\"><defs><linearGradient id=\"c5g\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#1fc257\"/><stop offset=\"1\" stop-color=\"#8ee05c\"/></linearGradient><linearGradient id=\"c5y\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fec608\"/><stop offset=\"1\" stop-color=\"#ffe888\"/></linearGradient><linearGradient id=\"c5s\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\"/><stop offset=\"1\" stop-color=\"#1fc257\" stop-opacity=\".35\"/></linearGradient><radialGradient id=\"c5r1\" cx=\".4\" cy=\".5\" r=\".6\"><stop offset=\"0\" stop-color=\"#8ee05c\" stop-opacity=\".55\"/><stop offset=\"1\" stop-color=\"#8ee05c\" stop-opacity=\"0\"/></radialGradient><radialGradient id=\"c5r2\" cx=\".85\" cy=\".1\" r=\".5\"><stop offset=\"0\" stop-color=\"#fec608\" stop-opacity=\".45\"/><stop offset=\"1\" stop-color=\"#fec608\" stop-opacity=\"0\"/></radialGradient><filter id=\"c5sh\" x=\"-30%\" y=\"-30%\" width=\"160%\" height=\"170%\"><feDropShadow dx=\"0\" dy=\"5\" stdDeviation=\"4.500\" flood-color=\"#0e8a3f\" flood-opacity=\".22\"/></filter></defs><rect width=\"200\" height=\"130\" fill=\"url(#c5r1)\"/><rect width=\"200\" height=\"130\" fill=\"url(#c5r2)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"92\" ry=\"26\" fill=\"none\" stroke=\"#1fc257\" stroke-opacity=\".3\" stroke-width=\"1.2\" transform=\"rotate(-14 100 68)\"/><ellipse cx=\"100\" cy=\"68\" rx=\"70\" ry=\"17\" fill=\"none\" stroke=\"#fec608\" stroke-opacity=\".55\" stroke-width=\"1.2\" stroke-dasharray=\"3 5\" transform=\"rotate(-14 100 68)\"/><rect x=\"66\" y=\"10\" width=\"68\" height=\"106\" rx=\"14\" fill=\"#fff\" fill-opacity=\"0.85\" stroke=\"url(#c5s)\" stroke-width=\"1.5\" filter=\"url(#c5sh)\" transform=\"rotate(0 100.0 63.0)\"/><rect x=\"75\" y=\"19\" width=\"50\" height=\"20\" rx=\"6\" fill=\"#054a27\"/><rect x=\"102\" y=\"26\" width=\"16\" height=\"5\" rx=\"2.500\" fill=\"#8ee05c\"/><rect x=\"75\" y=\"47\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"93\" y=\"47\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"111\" y=\"47\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"url(#c5g)\"/><rect x=\"75\" y=\"62\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"93\" y=\"62\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"111\" y=\"62\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"url(#c5g)\"/><rect x=\"75\" y=\"77\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"93\" y=\"77\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"111\" y=\"77\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"url(#c5g)\"/><rect x=\"75\" y=\"92\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"93\" y=\"92\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"#cfeedb\"/><rect x=\"111\" y=\"92\" width=\"14\" height=\"10\" rx=\"3.500\" fill=\"url(#c5y)\"/><rect x=\"140\" y=\"58\" width=\"44\" height=\"44\" rx=\"12\" fill=\"#fff\" fill-opacity=\"0.9\" stroke=\"url(#c5s)\" stroke-width=\"1.5\" filter=\"url(#c5sh)\" transform=\"rotate(12 162.0 80.0)\"/><circle cx=\"151\" cy=\"69\" r=\"4\" fill=\"#1fc257\" transform=\"rotate(12 162 80)\"/><circle cx=\"173\" cy=\"69\" r=\"4\" fill=\"#1fc257\" transform=\"rotate(12 162 80)\"/><circle cx=\"162\" cy=\"80\" r=\"4\" fill=\"#1fc257\" transform=\"rotate(12 162 80)\"/><circle cx=\"151\" cy=\"91\" r=\"4\" fill=\"#1fc257\" transform=\"rotate(12 162 80)\"/><circle cx=\"173\" cy=\"91\" r=\"4\" fill=\"#1fc257\" transform=\"rotate(12 162 80)\"/><circle cx=\"36\" cy=\"88\" r=\"22\" fill=\"url(#c5y)\" stroke=\"#fff\" stroke-width=\"3\" filter=\"url(#c5sh)\"/><circle cx=\"36\" cy=\"88\" r=\"15\" fill=\"none\" stroke=\"#fff\" stroke-opacity=\".8\" stroke-width=\"2\"/><text x=\"36\" y=\"96\" font-size=\"20\" font-weight=\"800\" text-anchor=\"middle\" fill=\"#054a27\" font-family=\"sans-serif\">$</text><path d=\"M44 18 l3 7 7 3 -7 3 -3 7 -3 -7 -7 -3 7 -3 z\" fill=\"#1fc257\"/></svg>"};
var SHORT = {"p_clock":"ساعت روی اسم و بیو","p_action":"اکشن خودکار در پیوی","p_profile":"تنظیم مستقیم اسم و بیو","p_copyprofile":"کپی پروفایل از Reply","p_readall":"Seen خودکار پیام‌ها","p_monshi":"پاسخ خودکار منشی","p_tabchi":"ارسال همگانی پیام","p_autoreply":"پاسخ به کلمات ثبت‌شده","p_react":"ریکت خودکار روی پیام‌ها","p_friend":"پاسخ ویژه دوست و دشمن","p_comment":"کامنت اول در کانال‌ها","p_content":"ذخیره متن‌های پرتکرار","p_premium_emoji":"ایموجی پریمیوم خودکار","p_textmode":"تغییر استایل پیام‌ها","p_spam":"ارسال پشت‌سرهم پیام","p_schedule":"ارسال پیام زمان‌دار","p_guard":"ضد ویرایش و حذف پیام","p_locks":"قفل لینک، عکس و بیشتر","p_filter":"حذف کلمات ممنوعه","p_forcejoin":"عضویت اجباری در کانال","p_mute":"سکوت کاربر در چت","p_tag":"تگ اعضا و ادمین‌ها","p_purge":"حذف پیام‌های خودت","p_info":"اطلاعات کامل کاربر","p_nosy":"گزارش فضول‌ها","p_logo":"ساخت لوگو با متن","p_music":"جست‌وجو و ارسال آهنگ","p_roundvideo":"ساخت ویدیو گرد","p_dl":"دانلود با لینک","p_screen":"اسکرین‌شات از پیام","p_qr":"ساخت و خواندن QR","p_translate":"ترجمه پیام به هر زبان","p_tts":"تبدیل متن به ویس","p_calc":"ماشین‌حساب هوشمند","p_crypto":"قیمت ارز، طلا و رمزارز","p_cheat":"تقلب در بازی‌ها","p_anim":"انیمیشن روی پیام","p_meow":"ارسال خودکار «میو»","p_proxy":"پروکسی تلگرام"};
var CCSTATE = {}, FT_SHOW = 4;
/* عکس اختصاصی دسته‌بندی‌ها: فایل را با همین نام کنار فایل‌ها بگذار (webp / png / jpg / gif) تا کل کادر دسته را بگیرد.
   cat_profile = پروفایل ، cat_message = پیام و تعامل ، cat_security = امنیت و مدیریت ، cat_media = سرچ و رسانه ، cat_voice = زبان و ویس ، cat_tools = ابزار و سرگرمی */
var CATIMG = {"پروفایل":"cat_profile","پیام و تعامل":"cat_message","امنیت و مدیریت":"cat_security","سرچ و رسانه":"cat_media","زبان و ویس":"cat_voice","ابزار و سرگرمی":"cat_tools"};
var FONTDATA="";   /* در miniapp.html خروجی‌گرفته‌شده، فونت وزیرمتن اینجا جاسازی می‌شود */
(function(){
  var base=location.pathname.replace(/\/+$/,"");
  var c=[]; if(FONTDATA) c.push(FONTDATA);
  c.push(API_BASE?API_BASE+"/miniapp/font":base+"/font","Vazirmatn.woff2","https://cdn.jsdelivr.net/npm/vazirmatn@33.0.3/fonts/webfonts/Vazirmatn[wght].woff2");
  var i=0;
  (function next(){
    if(i>=c.length||!window.FontFace) return;
    var f=new FontFace("Vazirmatn",'url("'+c[i++]+'") format("woff2")',{weight:"100 900",display:"swap"});
    f.load().then(function(ff){document.fonts.add(ff)}).catch(next);
  })();
})();
var CATDATA={};   /* در miniapp.html خروجی‌گرفته‌شده، عکس دسته‌ها اینجا جاسازی می‌شود تا فایل تنها هم عکس‌ها را نشان بدهد */
/* پس‌زمینه‌ی پشت قابلیت‌ها: لبه‌ی پایینِ عکسِ دسته در ۴۸ نقطه از چپ به راست خوانده می‌شود (لایه‌ی دقیق --be) + یک رنگ نرمِ میانگینِ پایین عکس (--bs) و از همان‌جا به پایین ادامه پیدا می‌کند.
   اگر مرورگر اجازه‌ی خواندن پیکسل ندهد (عکس از دامنه‌ی دیگر)، مقدارهای از پیش‌محاسبه‌شده‌ی CATFALL استفاده می‌شود تا هیچ‌وقت پس‌زمینه سفید نماند. */
var CATCOL={};
var CATFALL={"cat_profile":{"e":"rgb(217,240,228) 1.0%,rgb(216,239,227) 3.1%,rgb(214,239,226) 5.2%,rgb(210,237,225) 7.3%,rgb(206,234,222) 9.4%,rgb(204,232,220) 11.5%,rgb(204,230,219) 13.5%,rgb(202,230,219) 15.6%,rgb(200,230,218) 17.7%,rgb(199,228,218) 19.8%,rgb(198,228,218) 21.9%,rgb(198,228,216) 24.0%,rgb(198,228,216) 26.0%,rgb(206,230,218) 28.1%,rgb(219,233,220) 30.2%,rgb(217,233,219) 32.3%,rgb(206,230,218) 34.4%,rgb(199,228,218) 36.5%,rgb(198,228,218) 38.5%,rgb(200,230,218) 40.6%,rgb(200,229,218) 42.7%,rgb(206,234,222) 44.8%,rgb(209,235,222) 46.9%,rgb(210,235,222) 49.0%,rgb(212,236,224) 51.0%,rgb(212,237,225) 53.1%,rgb(214,238,225) 55.2%,rgb(215,238,226) 57.3%,rgb(215,238,226) 59.4%,rgb(216,238,226) 61.5%,rgb(216,238,226) 63.5%,rgb(216,238,226) 65.6%,rgb(216,239,227) 67.7%,rgb(216,239,227) 69.8%,rgb(216,239,227) 71.9%,rgb(216,239,227) 74.0%,rgb(217,240,228) 76.0%,rgb(217,240,228) 78.1%,rgb(217,240,228) 80.2%,rgb(217,240,228) 82.3%,rgb(218,240,228) 84.4%,rgb(218,240,228) 86.5%,rgb(218,240,228) 88.5%,rgb(218,240,229) 90.6%,rgb(219,241,229) 92.7%,rgb(219,241,229) 94.8%,rgb(219,241,229) 96.9%,rgb(220,241,229) 99.0%","s":"rgb(214,238,225) 8.3%,rgb(221,239,225) 25.0%,rgb(214,237,224) 41.7%,rgb(227,244,235) 58.3%,rgb(225,244,233) 75.0%,rgb(222,242,231) 91.7%","bt":"rgb(233,246,238)"},"cat_message":{"e":"rgb(220,241,230) 1.0%,rgb(217,240,228) 3.1%,rgb(216,238,226) 5.2%,rgb(214,236,224) 7.3%,rgb(214,237,224) 9.4%,rgb(214,238,226) 11.5%,rgb(217,240,227) 13.5%,rgb(220,242,228) 15.6%,rgb(222,244,232) 17.7%,rgb(223,248,238) 19.8%,rgb(225,252,240) 21.9%,rgb(226,253,241) 24.0%,rgb(226,253,241) 26.0%,rgb(226,252,240) 28.1%,rgb(224,250,238) 30.2%,rgb(222,247,234) 32.3%,rgb(222,244,230) 34.4%,rgb(215,240,228) 36.5%,rgb(207,234,222) 38.5%,rgb(202,231,216) 40.6%,rgb(202,232,218) 42.7%,rgb(203,233,219) 44.8%,rgb(204,234,222) 46.9%,rgb(212,238,224) 49.0%,rgb(217,240,228) 51.0%,rgb(220,242,229) 53.1%,rgb(221,244,229) 55.2%,rgb(221,244,229) 57.3%,rgb(221,244,229) 59.4%,rgb(221,244,229) 61.5%,rgb(221,244,229) 63.5%,rgb(221,244,229) 65.6%,rgb(221,244,230) 67.7%,rgb(221,243,230) 69.8%,rgb(221,243,230) 71.9%,rgb(221,242,230) 74.0%,rgb(221,243,230) 76.0%,rgb(221,242,229) 78.1%,rgb(221,242,228) 80.2%,rgb(222,243,229) 82.3%,rgb(221,242,229) 84.4%,rgb(221,241,230) 86.5%,rgb(221,241,230) 88.5%,rgb(221,241,230) 90.6%,rgb(221,241,230) 92.7%,rgb(221,241,230) 94.8%,rgb(221,241,230) 96.9%,rgb(221,241,230) 99.0%","s":"rgb(211,236,222) 8.3%,rgb(210,240,225) 25.0%,rgb(209,237,223) 41.7%,rgb(223,245,232) 58.3%,rgb(223,244,232) 75.0%,rgb(222,242,231) 91.7%","bt":"rgb(230,246,237)"},"cat_security":{"e":"rgb(220,241,230) 1.0%,rgb(220,241,229) 3.1%,rgb(220,242,229) 5.2%,rgb(220,242,228) 7.3%,rgb(222,242,228) 9.4%,rgb(224,241,228) 11.5%,rgb(226,242,227) 13.5%,rgb(229,242,227) 15.6%,rgb(232,244,227) 17.7%,rgb(234,245,226) 19.8%,rgb(224,242,224) 21.9%,rgb(217,240,222) 24.0%,rgb(216,238,225) 26.0%,rgb(218,240,226) 28.1%,rgb(222,240,226) 30.2%,rgb(226,242,226) 32.3%,rgb(226,240,226) 34.4%,rgb(222,239,224) 36.5%,rgb(218,239,224) 38.5%,rgb(214,238,225) 40.6%,rgb(213,238,224) 42.7%,rgb(213,236,224) 44.8%,rgb(214,236,223) 46.9%,rgb(214,236,224) 49.0%,rgb(215,236,224) 51.0%,rgb(216,236,224) 53.1%,rgb(216,236,224) 55.2%,rgb(216,236,224) 57.3%,rgb(216,237,225) 59.4%,rgb(216,238,224) 61.5%,rgb(217,238,226) 63.5%,rgb(218,238,226) 65.6%,rgb(218,238,226) 67.7%,rgb(217,238,226) 69.8%,rgb(218,238,227) 71.9%,rgb(218,238,227) 74.0%,rgb(218,239,227) 76.0%,rgb(218,239,227) 78.1%,rgb(219,239,228) 80.2%,rgb(219,239,228) 82.3%,rgb(219,240,227) 84.4%,rgb(220,240,228) 86.5%,rgb(220,240,229) 88.5%,rgb(220,240,229) 90.6%,rgb(220,242,228) 92.7%,rgb(221,241,230) 94.8%,rgb(221,241,230) 96.9%,rgb(221,242,230) 99.0%","s":"rgb(218,239,226) 8.3%,rgb(218,238,224) 25.0%,rgb(221,239,228) 41.7%,rgb(221,240,229) 58.3%,rgb(221,241,230) 75.0%,rgb(222,242,230) 91.7%","bt":"rgb(232,245,237)"},"cat_media":{"e":"rgb(221,241,230) 1.0%,rgb(222,242,230) 3.1%,rgb(225,244,230) 5.2%,rgb(225,243,229) 7.3%,rgb(222,240,229) 9.4%,rgb(222,239,229) 11.5%,rgb(222,238,228) 13.5%,rgb(221,238,228) 15.6%,rgb(219,237,227) 17.7%,rgb(218,236,225) 19.8%,rgb(216,236,224) 21.9%,rgb(216,234,224) 24.0%,rgb(215,234,224) 26.0%,rgb(216,234,226) 28.1%,rgb(216,234,226) 30.2%,rgb(216,234,226) 32.3%,rgb(215,234,226) 34.4%,rgb(216,233,226) 36.5%,rgb(218,233,224) 38.5%,rgb(219,234,226) 40.6%,rgb(219,234,228) 42.7%,rgb(219,234,228) 44.8%,rgb(218,234,228) 46.9%,rgb(218,234,228) 49.0%,rgb(219,234,230) 51.0%,rgb(220,236,232) 53.1%,rgb(220,237,232) 55.2%,rgb(221,237,233) 57.3%,rgb(221,237,233) 59.4%,rgb(221,237,232) 61.5%,rgb(221,238,232) 63.5%,rgb(221,238,232) 65.6%,rgb(220,239,230) 67.7%,rgb(220,239,230) 69.8%,rgb(220,239,230) 71.9%,rgb(220,239,230) 74.0%,rgb(220,240,231) 76.0%,rgb(220,240,231) 78.1%,rgb(220,240,231) 80.2%,rgb(220,240,231) 82.3%,rgb(220,240,230) 84.4%,rgb(220,240,230) 86.5%,rgb(220,240,229) 88.5%,rgb(220,240,229) 90.6%,rgb(220,240,230) 92.7%,rgb(221,241,230) 94.8%,rgb(220,241,230) 96.9%,rgb(221,241,230) 99.0%","s":"rgb(220,239,227) 8.3%,rgb(210,233,220) 25.0%,rgb(217,235,226) 41.7%,rgb(223,239,233) 58.3%,rgb(223,240,232) 75.0%,rgb(222,242,231) 91.7%","bt":"rgb(232,244,237)"},"cat_voice":{"e":"rgb(218,240,228) 1.0%,rgb(218,240,228) 3.1%,rgb(217,240,229) 5.2%,rgb(217,240,229) 7.3%,rgb(216,240,229) 9.4%,rgb(215,240,228) 11.5%,rgb(211,238,224) 13.5%,rgb(202,233,217) 15.6%,rgb(178,224,200) 17.7%,rgb(168,218,191) 19.8%,rgb(164,216,188) 21.9%,rgb(162,215,187) 24.0%,rgb(162,214,186) 26.0%,rgb(162,212,186) 28.1%,rgb(171,216,192) 30.2%,rgb(184,222,202) 32.3%,rgb(187,224,206) 34.4%,rgb(186,224,206) 36.5%,rgb(187,224,206) 38.5%,rgb(186,224,206) 40.6%,rgb(188,224,208) 42.7%,rgb(189,224,207) 44.8%,rgb(191,225,208) 46.9%,rgb(200,230,216) 49.0%,rgb(209,234,224) 51.0%,rgb(216,240,228) 53.1%,rgb(221,242,230) 55.2%,rgb(224,244,232) 57.3%,rgb(223,243,232) 59.4%,rgb(222,244,232) 61.5%,rgb(222,242,231) 63.5%,rgb(222,242,231) 65.6%,rgb(222,242,231) 67.7%,rgb(222,242,231) 69.8%,rgb(222,242,231) 71.9%,rgb(222,242,231) 74.0%,rgb(222,242,231) 76.0%,rgb(222,242,231) 78.1%,rgb(222,242,231) 80.2%,rgb(222,242,231) 82.3%,rgb(222,242,231) 84.4%,rgb(222,242,231) 86.5%,rgb(221,242,230) 88.5%,rgb(221,241,230) 90.6%,rgb(221,241,230) 92.7%,rgb(221,241,230) 94.8%,rgb(221,241,230) 96.9%,rgb(221,241,230) 99.0%","s":"rgb(214,240,225) 8.3%,rgb(202,236,213) 25.0%,rgb(209,237,222) 41.7%,rgb(222,243,231) 58.3%,rgb(222,242,231) 75.0%,rgb(222,242,231) 91.7%","bt":"rgb(229,245,236)"},"cat_tools":{"e":"rgb(220,241,230) 1.0%,rgb(220,242,230) 3.1%,rgb(221,242,231) 5.2%,rgb(219,242,229) 7.3%,rgb(212,240,226) 9.4%,rgb(206,238,222) 11.5%,rgb(212,240,224) 13.5%,rgb(220,244,230) 15.6%,rgb(222,245,230) 17.7%,rgb(218,242,228) 19.8%,rgb(204,238,218) 21.9%,rgb(192,233,209) 24.0%,rgb(190,232,206) 26.0%,rgb(188,232,204) 28.1%,rgb(186,230,202) 30.2%,rgb(186,231,202) 32.3%,rgb(197,234,212) 34.4%,rgb(204,238,218) 36.5%,rgb(204,238,218) 38.5%,rgb(204,236,216) 40.6%,rgb(198,230,208) 42.7%,rgb(200,230,209) 44.8%,rgb(200,233,214) 46.9%,rgb(200,233,213) 49.0%,rgb(200,233,214) 51.0%,rgb(202,234,215) 53.1%,rgb(204,234,218) 55.2%,rgb(206,236,220) 57.3%,rgb(207,236,220) 59.4%,rgb(208,236,220) 61.5%,rgb(208,236,221) 63.5%,rgb(208,236,222) 65.6%,rgb(209,237,223) 67.7%,rgb(210,237,223) 69.8%,rgb(210,238,224) 71.9%,rgb(212,238,224) 74.0%,rgb(213,238,224) 76.0%,rgb(214,238,224) 78.1%,rgb(214,238,226) 80.2%,rgb(215,239,226) 82.3%,rgb(216,240,228) 84.4%,rgb(216,239,227) 86.5%,rgb(218,240,228) 88.5%,rgb(218,241,229) 90.6%,rgb(220,240,229) 92.7%,rgb(220,241,230) 94.8%,rgb(221,241,230) 96.9%,rgb(222,242,230) 99.0%","s":"rgb(217,240,227) 8.3%,rgb(213,241,224) 25.0%,rgb(211,239,222) 41.7%,rgb(215,239,226) 58.3%,rgb(219,241,229) 75.0%,rgb(221,242,230) 91.7%","bt":"rgb(230,245,236)"}};
function catBgSet(cc,k){ cc.style.setProperty("--be",k.e); cc.style.setProperty("--bs",k.s); cc.style.setProperty("--bt",k.bt); }
function catSample(im){
  var W=96, H=Math.max(8,Math.round(W*im.naturalHeight/im.naturalWidth)), cv=document.createElement("canvas"); cv.width=W; cv.height=H;
  var cx=cv.getContext("2d"); cx.drawImage(im,0,0,W,H);
  var d=cx.getImageData(0,0,W,H).data;
  function avg(x0,x1,y0,y1){ var r=0,g=0,b=0,n=0; for(var y=y0;y<y1;y++) for(var x=x0;x<x1;x++){ var i=(y*W+x)*4; r+=d[i]; g+=d[i+1]; b+=d[i+2]; n++ } return [r/n,g/n,b/n] }
  function rgb(c){ return "rgb("+Math.round(c[0])+","+Math.round(c[1])+","+Math.round(c[2])+")" }
  function strip(N,y0,y1){ var o=[]; for(var i=0;i<N;i++) o.push(rgb(avg(Math.floor(i*W/N),Math.floor((i+1)*W/N),y0,y1))+" "+((i+.5)/N*100).toFixed(1)+"%"); return o.join(",") }
  var ry=H-Math.max(2,Math.round(H*.2)), m=avg(0,W,ry,H);
  return {e:strip(48,H-1,H), s:strip(6,ry,H), bt:rgb(m.map(function(v){return v+(255-v)*.35}))};
}
function catBg(cc,im,slug){
  var k=CATCOL[slug];
  if(!k){ try{ k=catSample(im) }catch(e){ k=CATFALL[slug] } if(k) CATCOL[slug]=k; }
  if(k) catBgSet(cc,k);
}
function catImgLoad(){
  var base=location.pathname.replace(/\/+$/,"");
  document.querySelectorAll("#catlist .cc").forEach(function(cc){
    var slug=CATIMG[cc.dataset.c], h=cc.querySelector(".cc-h"); if(!slug||!h||h.querySelector(".cc-cover")) return;
    var c=[API_BASE?API_BASE+"/miniapp/cat/"+slug:base+"/cat/"+slug].concat([".webp",".png",".jpg",".gif"].map(function(x){return slug+x}));
    if(CATDATA[slug]) c=[CATDATA[slug]];
    var i=0;
    var im=new Image(); im.className="cc-cover"; im.alt=""; im.draggable=false;
    im.onload=function(){ if(im.naturalWidth&&im.naturalHeight) h.style.aspectRatio=im.naturalWidth+"/"+im.naturalHeight; h.insertBefore(im,h.firstChild); h.classList.add("hasimg"); h.setAttribute("aria-label",cc.dataset.c); catBg(cc,im,slug); };
    im.onerror=function(){ if(++i<c.length) im.src=c[i]; };
    im.src=c[0];
  });
}
function shortOf(f){ return SHORT[f.key] || String(f.desc||"").split(/[.،؛\n]/)[0].slice(0,30) }
function ftHTML(f,i){
  var st=fcSub(f);
  return '<button class="ft press'+(i>=FT_SHOW?' x':'')+'" type="button" data-k="'+f.key+'" data-s="'+(st?st.k:"cfg")+'"><span class="ft-top"><span class="ft-ic">'+svg(f.key)+'</span><span class="ft-tag">'+(st?st.t:"تنظیم")+'</span></span>'
   +'<span class="ft-t"><b>'+esc(f.name)+'</b><small>'+esc(shortOf(f))+'</small></span></button>';
}
function moreTxt(n,all){ return all?"بستن":"باز" }
function buildCatalog(){
$("vbgo").addEventListener("click",function(){haptic();openLink(LINKS[0][3])});
$("catlist").innerHTML = DATA.cats.map(function(c,i){
  var items=F.filter(function(f){return f.cat===c}), m=CATMETA[c]||{d:"",p1:"#e4f7ec",p2:"#c9eed8"}, S=CCSTATE[c]||{}, rest=Math.max(0,items.length-FT_SHOW);
  return '<div class="cc st'+(S.open?' open':'')+(S.all?' all':'')+'" style="--n:'+i+';--p1:'+m.p1+';--p2:'+m.p2+'" data-c="'+esc(c)+'">'
   +'<button class="cc-h press" type="button" aria-expanded="'+(S.open?'true':'false')+'"><span class="cc-tx"><b>'+esc(c)+'</b><small>'+esc(m.d)+'</small><span class="cc-row"><span class="cc-go">'+svg("down")+'</span></span></span>'
   +'<span class="cc-art" aria-hidden="true">'+(CATART[c]||"")+'</span></button>'
   +'<div class="cc-b"><div class="cc-in"><div class="cc-pad"><div class="ftg">'+items.slice(0,FT_SHOW).map(ftHTML).join("")+'</div>'
   +(rest?'<div class="ftx" aria-hidden="'+(S.all?'false':'true')+'"><div class="ftx-in"><div class="ftg">'+items.slice(FT_SHOW).map(function(f,j){return ftHTML(f,j)}).join("")+'</div></div></div>':'')
   +(rest?'<button class="cc-more press" type="button" data-n="'+rest+'"><span>'+moreTxt(rest,S.all)+'</span>'+svg("down")+'</button>':'')+'</div></div></div></div>'}).join("");
}
buildCatalog(); catImgLoad();
$("catlist").addEventListener("click",function(e){
  var mb=e.target.closest(".cc-more");
  if(mb){ haptic(); var cc=mb.closest(".cc"), c=cc.dataset.c, all=!cc.classList.contains("all");
    cc.classList.toggle("all",all); (CCSTATE[c]=CCSTATE[c]||{}).all=all;
    var fx=cc.querySelector(".ftx"); if(fx) fx.setAttribute("aria-hidden",all?"false":"true");
    var sp=mb.firstChild; sp.classList.add("sw");
    setTimeout(function(){ sp.textContent=moreTxt(+mb.dataset.n, all); sp.classList.remove("sw") },150);
    return; }
  var h=e.target.closest(".cc-h"); if(!h) return; haptic();
  var cc=h.parentNode, c=cc.dataset.c, was=cc.classList.contains("open");
  cc.classList.toggle("open",!was); h.setAttribute("aria-expanded",was?"false":"true"); (CCSTATE[c]=CCSTATE[c]||{}).open=!was;
  if(!was){ setTimeout(function(){var r=cc.getBoundingClientRect(); if(r.top<0||r.top>window.innerHeight*.45) cc.scrollIntoView({behavior:"smooth",block:"start"})},120); }
});
(function(){ var m=$("main"), b=$("totop");
  m.addEventListener("scroll",function(){ b.classList.toggle("on", m.scrollTop>520) },{passive:true});
  b.addEventListener("click",function(){ haptic(); m.scrollTo({top:0,behavior:"smooth"}) });
})();
document.addEventListener("click",function(e){var b=e.target.closest(".fc,.ft");if(b)openSheet(b.dataset.k)});
function renderCats(){
  $("cats").innerHTML = ["همه"].concat(DATA.cats).map(function(c){return '<button class="cat'+(c===curCat?' on':'')+'" data-c="'+esc(c)+'">'+esc(c)+'</button>'}).join("");
}
function norm(s){return String(s).toLowerCase().replace(/[\u200c\u064b-\u065f]/g,"").replace(/ي/g,"ی").replace(/ك/g,"ک")}
function renderGrid(){
  var q = norm($("q").value.trim());
  var list = F.filter(function(f){
    if(curCat!=="همه" && f.cat!==curCat) return false;
    if(!q) return true;
    return norm(f.name+" "+f.desc+" "+(f.open||"")+" "+(f.guide||[]).join(" ")+" "+f.cmds.map(function(c){return c[0]+" "+c[1]}).join(" ")).indexOf(q)>-1;
  });
  $("rc").textContent = fa(list.length)+" قابلیت"+(q||curCat!=="همه"?" پیدا شد":"");
  $("grid").innerHTML = list.length ? list.map(fcHTML).join("") : '<div class="empty">چیزی پیدا نشد</div>';
}
$("cats").addEventListener("click",function(e){var b=e.target.closest(".cat");if(!b)return;curCat=b.dataset.c;haptic();renderCats();renderGrid()});
$("q").addEventListener("input",renderGrid);
renderCats(); renderGrid();

/* ایموجی پریمیوم: شبکه‌ی ایموجی‌های ثبت‌شده‌ی خود کاربر (داده از api/me → emojis ، تصویر از api/emoji) */
var PE={list:null,img:{}};
var TL={open:false,v:null};   /* کادر لینکِ حالت «لینک‌دار» */
function peCan(){var f=FS.p_premium_emoji; return !!(f&&f.ops&&f.ops.some(function(o){return o.type==="emoji_delete"}))}
function peHTML(){
  var L=PE.list; if(!Array.isArray(L)) return "";
  var can=peCan();
  var h='<div class="sh-h2"><b>ایموجی‌های ثبت‌شده‌ی تو</b>'+'</div>';
  if(!L.length) return h+'<div class="hint pn" style="margin-top:0">هنوز ایموجی پریمیومی ثبت نکرده‌ای. با دستور «ثبت ایموجی» در پایین همین صفحه شروع کن.</div>';
  return h+'<div class="pegrid">'+L.map(function(e,i){
    return '<div class="pe st" style="--n:'+Math.min(i,8)+'"><div class="pe-c" data-id="'+esc(e.id)+'"><span class="pe-f">'+esc(e.fb||e.t||"💎")+'</span></div><b class="pe-t" dir="auto">ایموجی پریمیوم '+fa(i+1)+'</b><span class="pe-s" dir="auto">ایموجی عادی: <i>'+esc(e.t||"—")+'</i></span>'+(can?'<button class="pe-x" data-op="emoji_delete" data-id="'+esc(e.id)+'" aria-label="حذف">×</button>':'')+'</div>'}).join("")+'</div>';
}
function peMount(el,url,isVideo){
  el.innerHTML=isVideo?'<video src="'+url+'" autoplay loop muted playsinline></video>':'<img alt="" src="'+url+'">';
}
var PEQ=[], PEACT=0, PETRY={};
function peLoadImgs(){
  var init=getInit();
  document.querySelectorAll("#pesec .pe-c, #sheet .pe-i").forEach(function(el){
    var id=el.dataset.id, c=PE.img[id];
    if(c){ if(c!=="x") peMount(el,c.url,c.v); return }
    if(!init) return; PE.img[id]="x"; PETRY[id]=0; PEQ.push(id);
  });
  pePump();
}
/* دریافت تصویر ایموجی‌ها: هم‌زمان حداکثر ۴ درخواست؛ اگه یکی خطا خورد (شبکه/تلگرام) چند بار دوباره امتحان می‌شود تا شکل واقعی حتماً بیاید */
function pePump(){
  var init=getInit();
  while(init&&PEACT<4&&PEQ.length){
    (function(id){
      PEACT++;
      apiFetch("api/emoji",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init,id:id})})
       .then(function(r){return r.ok?r.blob():null}).then(function(b){
         if(!b||b.size<50||!/^(image|video)\//.test(b.type)) throw new Error("emoji");
         var o={url:URL.createObjectURL(b),v:/^video\//.test(b.type)}; PE.img[id]=o;
         document.querySelectorAll('#pesec .pe-c[data-id="'+id+'"], #sheet .pe-i[data-id="'+id+'"]').forEach(function(x){peMount(x,o.url,o.v)});
       }).catch(function(){
         PETRY[id]=(PETRY[id]||0)+1;
         if(PETRY[id]<5) setTimeout(function(){PEQ.push(id);pePump()},1200*PETRY[id]);
         else delete PE.img[id];
       }).then(function(){PEACT--;pePump()});
    })(PEQ.shift());
  }
}
function peRefresh(){
  var s=$("pesec"); if(!s||!sheetOpen||$("sheet").dataset.k!=="p_premium_emoji") return;
  s.innerHTML=peHTML(); peLoadImgs(); opsRefresh();
}
/* ───── اتصال واقعی به سرور: وضعیت قابلیت‌ها ، اجرای عملیات ، وضعیت عملیات ───── */
var FS={}, DEMO=/[?&]demo=1/.test(location.search);
function opsHTML(k){
  var s=FS[k]; if(!s) return "";
  if(k==="p_tabchi") return tabchiHTML();
  var st=s.state||{}, tgl=(s.ops||[]).filter(function(o){return o.type==="toggle"})[0], rows="", h="";
  if(tgl) rows+='<div class="row"><span>'+esc(tgl.label)+'</span><button class="sw'+(st.on?' on':'')+'" role="switch" aria-checked="'+(!!st.on)+'" data-op="toggle" data-k="'+esc(k)+'"><i></i></button></div>';
  if(st.count!=null&&k!=="p_premium_emoji"&&!st.lists) rows+='<div class="row"><span>'+esc(st.count_label||"تعداد")+'</span><b>'+fa(st.count)+'</b></div>';
  (st.stats||[]).forEach(function(r){rows+='<div class="row"><span>'+esc(r[0])+'</span><b>'+fa(r[1])+'</b></div>'});
  var tb=""; if(k==="p_premium_emoji"&&peCan()&&PE.list&&PE.list.length) tb+='<button class="clr" data-op="emoji_clear">🗑 پاکسازی لیست ایموجی</button>';
  (st.info||[]).forEach(function(r){tb+='<div class="sh-h2"><b>'+esc(r[0])+'</b></div><div class="tbox" dir="auto">'+rich(r[1],r[2])+'</div>'});
  if(rows) h+='<div class="sh-h2"><b>وضعیت و تنظیم</b></div><div class="opc">'+rows+'</div>';
  h+=tb;
  var chHTML=function(c){
    var tlBox="", tlBtn="";
    if(k==="p_textmode"&&c.id==="mode"&&st.textlink){   /* دکمهٔ «لینک‌دار»: با کلیک، کادر لینک بالای دکمه‌ها باز می‌شود */
      if(TL.v===null) TL.v=st.textlink.url||"";
      if(TL.open) tlBox='<div class="tlbox"><input id="tl-url" type="text" inputmode="url" autocomplete="off" spellcheck="false" maxlength="500" placeholder="https://t.me/example" value="'+esc(TL.v)+'"><button class="chb on" data-tl="save">ثبت</button></div>';
      tlBtn='<button class="chb'+(st.textlink.on?' on':'')+'" data-tl="toggle">لینک‌دار'+(st.textlink.on?' ✓':'')+'</button>';
    }
    return '<div class="sh-h2"><b>'+esc(c.title)+'</b></div>'+tlBox+'<div class="ch2">'+c.options.map(function(o){var on=String(c.value)===String(o.v);return '<button class="chb'+(on?' on':'')+'" data-op="choice" data-k="'+esc(k)+'" data-id="'+esc(c.id)+'" data-v="'+esc(o.v)+'">'+esc(o.l)+(on?' ✓':'')+'</button>'}).join("")+tlBtn
     +(c.off?'<button class="chb bad" data-op="choice" data-k="'+esc(k)+'" data-id="'+esc(c.id)+'" data-v="__off__">'+esc(c.off)+'</button>':'')+'</div>'};
  var fpHTML=function(c){var cur=c.options.filter(function(o){return String(o.v)===String(c.value)})[0], op=FPO[c.id]!==false, an=(FPANIM===c.id);
    return '<div class="fp"><button class="fph'+(op?'':' cl')+'" data-fp="'+esc(c.id)+'"><span>فونت<em>'+esc(cur?cur.l:"")+'</em></span><i>▲</i></button>'
     +(op?'<div class="fpb'+(an?' anim':'')+'">'+c.options.map(function(o){var on=String(c.value)===String(o.v);return '<button class="chb'+(on?' on':'')+'" data-op="choice" data-k="'+esc(k)+'" data-id="'+esc(c.id)+'" data-v="'+esc(o.v)+'">'+esc(o.l)+'</button>'}).join("")+'</div>':'')+'</div>'};
  var chs=st.choices||[], attached={};
  chs.forEach(function(c){ if(c.attach) attached[c.attach]=c });
  chs.filter(function(c){return !c.attach&&!c.after}).forEach(function(c){h+=chHTML(c)});
  (st.groups||[]).forEach(function(g){
    h+=((g.btn&&!g.title)?'':'<div class="sh-h2"><b>'+esc(g.title||"تنظیمات")+'</b></div>')+(g.hint?'<div class="sh-hint">'+esc(g.hint)+'</div>':'')
     +(g.btn?'<div class="ch2">'+g.items.map(function(it){return '<button class="chb'+(it.on?' on':'')+'" style="grid-column:1/-1" data-op="sub" data-k="'+esc(k)+'" data-id="'+esc(it.id)+'" aria-pressed="'+(!!it.on)+'">'+esc(it.label)+(it.on?' ✓':'')+'</button>'}).join("")+'</div>'
     :g.grid?'<div class="gbtns">'+g.items.map(function(it){return '<button class="gb '+(it.on?'on':'off')+'" data-op="sub" data-k="'+esc(k)+'" data-id="'+esc(it.id)+'" aria-pressed="'+(!!it.on)+'">'+(it.on?'✓ ':'✗ ')+esc(it.label)+'</button>'}).join("")+'</div>'
     :'<div class="opc">'+g.items.map(function(it){return '<div class="row"><span>'+esc(it.label)+'</span><button class="sw'+(it.on?' on':'')+'" role="switch" aria-checked="'+(!!it.on)+'" data-op="sub" data-k="'+esc(k)+'" data-id="'+esc(it.id)+'"><i></i></button></div>'+(it.on&&attached[it.id]?fpHTML(attached[it.id]):'')}).join("")+'</div>'); });
  (st.lists||[]).forEach(function(l){
    h+='<div class="sh-h2"><b>'+esc(l.title)+'</b><span class="chp">'+fa(l.total)+' مورد</span></div>';
    h+=l.items.length?'<div class="lst">'+l.items.map(function(x){return '<div class="li"><b dir="auto">'+rich(x.t,x.te)+'</b>'+(x.s?'<span dir="auto">'+rich(x.s,x.se)+'</span>':'')+'</div>'}).join("")
        +(l.total>l.items.length?'<div class="li-e">… و '+fa(l.total-l.items.length)+' مورد دیگر</div>':'')+'</div>':'<div class="lst"><div class="li-e">'+esc(l.empty)+'</div></div>';
    if(l.clearable) h+='<button class="clr" data-op="list_clear" data-k="'+esc(k)+'" data-id="'+esc(l.id)+'">🗑 پاکسازی لیست</button>';
  });
  chs.filter(function(c){return c.after}).forEach(function(c){h+=chHTML(c)});
  (st.buttons||[]).forEach(function(b){ h+='<button class="clr" data-op="button" data-k="'+esc(k)+'" data-id="'+esc(b.id)+'">'+esc(b.label)+'</button>' });
  return h;
}
var FPO={},FPANIM="";
function opsRefresh(){ var s=$("opsec"); if(s&&sheetOpen){ s.innerHTML=opsHTML($("sheet").dataset.k); try{peLoadImgs()}catch(e){} } FPANIM=""; try{updTiles()}catch(e){} }
/* ───── تبچی: روشن/خاموش ، بنرها ، راهنمای ثبت ؛ زیرصفحه‌های بنرها دقیقاً مثل پنل (لیست بنرها ← بنر ← چت‌ها ← جزئیات چت) ───── */
var TB={v:"main",b:"",c:""};
function tbCmd(txt){return '<button class="cmd" data-c="'+esc(mainCmd(txt))+'"><code dir="rtl">\u200f'+esc(txt)+'</code>'+svg("copy")+'</button>'}
function tbBack(to){return '<button class="clr tb-back" data-tb="'+to+'">بازگشت</button>'}
function tbSheet(){
  return '<div class="shh" id="shh"><div class="grab"></div><div class="sh-top tb-top"><div class="tt"><b>تبچی</b></div><button class="ib" id="sc" aria-label="بستن">'+svg("close")+'</button></div></div>'
   +'<div class="shb" id="shb"><div id="opsec">'+opsHTML("p_tabchi")+'</div></div>';
}
function tabchiHTML(){
  var s=FS.p_tabchi; if(!s) return "";
  var st=s.state||{}, ops=s.ops||[], has=function(t){return ops.some(function(o){return o.type===t})};
  var B=Array.isArray(st.banners)?st.banners:[], v=TB.v, h="";
  var cur=B.filter(function(x){return x.n===TB.b})[0], chat=null;
  if((v==="banner"||v==="chats"||v==="chat")&&!cur) v=TB.v="list";
  if(v==="chat"){ chat=cur.targets.filter(function(t){return t.id===TB.c})[0]; if(!chat) v=TB.v="chats" }
  if(v==="list"){
    h+='<div class="tb-t2"><b>بنرها</b><span class="chp">'+fa(B.length)+' بنر</span></div>';
    if(!B.length) h+='<div class="hint pn" style="margin-top:0">هنوز هیچ بنری ثبت نشده. با «.ثبت بنر» (ریپلای روی یه پیام) شروع کن.</div>'+tbCmd(".ثبت بنر");
    else {
      h+='<div class="tb-bg">'+B.map(function(b){return '<button class="chb tb-b" data-tb="b:'+esc(b.n)+'">بنر شماره '+fa(b.n)+'</button>'}).join("")+'</div>';
      if(has("list_clear")) h+='<button class="clr" data-op="list_clear" data-k="p_tabchi" data-id="b">🗑 حذف همه بنرها</button>';
    }
    return h+tbBack("main");
  }
  if(v==="banner"){
    h+='<div class="tb-t2"><b>بنر شماره '+fa(cur.n)+'</b></div>'
     +'<div class="tbox tb-bx" dir="auto">'+(cur.media?'<span class="chp">'+esc(cur.media)+'</span>':'')+(cur.text?rich(cur.text,cur.e):(cur.media?'':'—'))+'</div>';
    if(has("banner_mode")) h+='<button class="chb tb-b" data-op="banner_mode">حالت بنر: '+esc(cur.mode)+'</button>';
    h+='<button class="chb tb-b" data-tb="chats">چت‌های ثبت‌شده: '+fa(cur.targets.length)+'</button>';
    if(has("banner_delete")) h+='<button class="clr" data-op="banner_delete">🗑 حذف بنر</button>';
    return h+tbBack("list");
  }
  if(v==="chats"){
    h+='<div class="tb-t2"><b>چت‌های ثبت‌شده برای بنر '+fa(cur.n)+'</b></div>';
    if(!cur.targets.length) h+='<div class="hint pn" style="margin-top:0">هنوز هیچ چتی برای بنر '+fa(cur.n)+' ثبت نشده. توی چت موردنظر بزن:</div>'+tbCmd(".تایم بنر "+cur.n+" 30");
    else h+=cur.targets.map(function(t){return '<button class="chb tb-b" data-tb="c:'+esc(t.id)+'">'+esc(t.t)+'<small>هر '+fa(t.i)+' ثانیه</small></button>'}).join("");
    return h+tbBack("banner");
  }
  if(v==="chat"){
    var cnt=B.filter(function(b){return b.targets.some(function(t){return t.id===chat.id})}).length;
    h+='<div class="tb-t2"><b>جزئیات چت</b></div><div class="opc">'
     +'<div class="row"><span>نام گروه/پیوی/کانال</span><b dir="auto">'+esc(chat.t)+'</b></div>'
     +'<div class="row"><span>بنر</span><b>'+fa(cnt)+' بنر ثبت‌شده</b></div>'
     +'<div class="row"><span>زمان</span><b>'+fa(chat.i)+' ثانیه</b></div></div>';
    if(has("banner_chat_delete")) h+='<button class="clr" data-op="banner_chat_delete">🗑 حذف این چت</button>';
    return h+tbBack("chats");
  }
  var tgl=ops.filter(function(o){return o.type==="toggle"})[0], ar=null;
  (st.groups||[]).forEach(function(g){g.items.forEach(function(i){if(i.id==="antirip") ar=i})});
  var sw=function(on,label,at){return '<div class="row"><span>'+esc(label)+'</span><button class="sw'+(on?' on':'')+'" role="switch" aria-checked="'+(!!on)+'" '+at+'><i></i></button></div>'};
  h+='<div class="tb-sec">روشن و خاموش</div><div class="opc">'
   +(tgl?sw(st.on,tgl.label,'data-op="toggle" data-k="p_tabchi"'):'')
   +(ar?sw(ar.on,ar.label,'data-op="sub" data-k="p_tabchi" data-id="antirip"'):'')+'</div>'
   +'<button class="tb-ban press" data-tb="list"><span class="tb-tx"><b>بنرها</b><small>مشاهده و مدیریت بنرها، چت‌ها و زمان ارسال</small></span><span class="tb-n">'+fa(st.count!=null?st.count:B.length)+'</span><span class="tb-ch">‹</span></button>'
   +'<div class="tb-sec">راهنمای ثبت</div>'
   +'<div class="tb-card"><b>ثبت بنر</b><p>روی پیامی که می‌خواهی بنر باشد ریپلای کن و این دستور را بفرست. بنر در اولین شماره خالی ذخیره می‌شود.</p>'+tbCmd(".ثبت بنر")+'</div>'
   +'<div class="tb-card"><b>ثبت بنر در چت مقصد</b><p>این دستور را داخل همان چتی بفرست که می‌خواهی بنر در آن ارسال شود. عدد ۱ شماره بنر و ۳۰ زمان ارسال بر حسب ثانیه است (حداقل ۳۰).</p>'+tbCmd(".تایم بنر [شماره] [ثانیه]")+'<div class="sh-hint" style="margin-top:10px">مثال:</div>'+tbCmd(".تایم بنر 1 30")+'<div class="sh-hint" style="margin-top:8px">یعنی بنر ۱ هر ۳۰ ثانیه در همین چت ارسال شود.</div></div>';
  return h;
}
function sheetBack(){
  if(sheetOpen&&$("sheet").dataset.k==="p_tabchi"&&TB.v!=="main"){ TB.v={list:"main",banner:"list",chats:"banner",chat:"chats"}[TB.v]||"main"; opsRefresh(); var b=$("shb"); if(b) b.scrollTop=0; return }
  closeSheet();
}
function confirmAsk(msg,cb){ if(tg&&tg.showConfirm){try{tg.showConfirm(msg,function(ok){ok&&cb()});return}catch(e){}} if(confirm(msg)) cb(); }
function handleOp(body,j){
  if(!j||!j.op){toast("پاسخ نامعتبر از سرور");return}
  haptic(j.ok?"medium":"light"); toast((j.ok?"✓ ":"")+(j.op.message||(j.ok?"انجام شد":"انجام نشد")));
  if(j.ok&&body.op==="banner_delete") TB.v="list"; else if(j.ok&&body.op==="banner_chat_delete") TB.v="chats";
  if(j.ok&&body.op==="textlink") TL.open=false;
  if(j.feature){FS[j.feature.key]={ops:j.feature.ops,state:j.feature.state}; opsRefresh()}
  if(j.emojis){PE.list=j.emojis; peRefresh()}
  if(body.op==="power"&&j.ok&&!DEMO) loadAcc();
  if(body.op==="profile"&&j.ok&&j.req_id) profPoll(j.req_id,0);
}
function doOp(body,btn){
  var init=getInit();
  if(!DEMO&&init&&FS[body.key]&&FS[body.key].local&&body.op!=="power"&&!/^emoji/.test(body.op)){
    toast(NET.noacc?"سلف ساخته نشده؛ اول از ربات سلف بساز":"به دیتابیس وصل نیستم؛ دوباره تلاش می‌کنم… چند ثانیه بعد امتحان کن"); if(!NET.noacc) loadFeatures(); return;
  }
  var _loc=DEMO||!init||(FS[body.key]&&FS[body.key].local);
  if(_loc&&body.op!=="power"&&!/^emoji/.test(body.op)){ if(btn)btn.classList.add("busy"); setTimeout(function(){if(btn)btn.classList.remove("busy");handleOp(body,demoOp(body))},150); return }
  if(DEMO){ if(btn)btn.classList.add("busy"); setTimeout(function(){if(btn)btn.classList.remove("busy");handleOp(body,demoOp(body))},250); return }
  if(!init){toast("برای تغییر تنظیمات، مینی‌اپ را از داخل تلگرام باز کن");return}
  if(btn) btn.classList.add("busy");
  var b={initData:init}; for(var k in body) b[k]=body[k];
  apiFetch("api/op",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)})
   .then(function(r){return r.json()}).then(function(j){if(btn)btn.classList.remove("busy");handleOp(body,j)})
   .catch(function(){if(btn)btn.classList.remove("busy");toast("ارتباط با سرور برقرار نشد")});
}
function demoOp(b){
  var f=FS[b.key]; if(b.op==="toggle"&&f){f.state.on=!f.state.on; return {ok:true,op:{message:f.ops[0].label+(f.state.on?" روشن شد":" خاموش شد")},feature:{key:b.key,ops:f.ops,state:f.state}}}
  if(b.op==="choice"&&f){var c=f.state.choices.filter(function(x){return x.id===b.id})[0]; if(!c) return {ok:false,op:{message:"گزینه نامعتبر"}};
    var o=c.options.filter(function(x){return String(x.v)===String(b.value)})[0];
    if(b.value==="__off__") c.value=null; else if(o) c.value=(String(c.value)===String(o.v)&&c.toggle_same)?null:o.v;
    return {ok:true,op:{message:c.title+": "+(c.value==null?"خاموش":(o?o.l:""))},feature:{key:b.key,ops:f.ops,state:f.state}}}
  if(b.op==="button"&&f){var bt=f.state.buttons.filter(function(x){return x.id===b.id})[0];
    if(f.state.groups) f.state.groups.forEach(function(g){g.items.forEach(function(it){it.on=false})});
    return {ok:true,op:{message:(bt?bt.label:"")+" ✓"},feature:{key:b.key,ops:f.ops,state:f.state}}}
  if(b.op==="sub"&&f){f.state.groups.forEach(function(g){g.items.forEach(function(it){if(it.id===b.id){it.on=!it.on}})}); return {ok:true,op:{message:"تغییر ذخیره شد"},feature:{key:b.key,ops:f.ops,state:f.state}}}
  if(b.op==="list_clear"&&f){f.state.lists.forEach(function(l){if(l.id===b.id){l.items=[];l.total=0}}); return {ok:true,op:{message:"لیست پاکسازی شد"},feature:{key:b.key,ops:f.ops,state:f.state}}}
  if(b.op==="emoji_delete"){PE.list=PE.list.filter(function(e){return e.id!==b.id}); return {ok:true,op:{message:"ایموجی از لیست حذف شد"},emojis:PE.list}}
  if(b.op==="emoji_clear"){PE.list=[]; return {ok:true,op:{message:"همه‌ی ایموجی‌ها پاک شدند"},emojis:[]}}
  return {ok:false,op:{message:"در حالت نمایشی فعال نیست"}};
}
var FSIG=function(l){return l.map(function(f){return f.key+":"+f.name+":"+f.cmds.length}).join("|")};
function applyFeatures(j){
  if(!j||!j.ok||!Array.isArray(j.features)||!j.features.length) return;
  if(FSIG(j.features)!==FSIG(F)){ DATA={cats:j.cats,features:j.features}; F=DATA.features; NFEAT=F.length; buildCatalog(); renderCats(); renderGrid(); }
  byKey={}; F.forEach(function(f){byKey[f.key]=f});
  FS={}; j.features.forEach(function(f){ if((f.ops&&f.ops.length)||(f.state&&Object.keys(f.state).length)) FS[f.key]={ops:f.ops||[],state:f.state||{}} });
  initLocalFS(); opsRefresh(); peRefresh();
}
function loadFeatures(){
  if(DEMO){ DEMO_FS(); initLocalFS(); return }
  var init=getInit(); if(!init) return;
  apiFetch("api/features",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init})})
   .then(function(r){return r.json()}).then(function(j){ if(j&&j.reason&&!j.user_ok) NET.reason=j.reason; applyFeatures(j) }).catch(function(){ if(!NET.reason) NET.reason="net" });
}
function initLocalFS(){
  Object.keys(UI).forEach(function(k){ if(FS[k]) return; var u=UI[k], st={}, ops=[];
    if(u.toggle){ops.push({type:"toggle",label:u.toggle}); st.on=false}
    if(u.groups){ops.push({type:"sub"}); st.groups=u.groups.map(function(g){return {title:g.title,hint:g.hint,grid:!!g.grid,btn:!!g.btn,items:g.items.map(function(i){return {id:i.id,label:i.label,on:false}})}})}
    if(u.choices){ops.push({type:"choice"}); st.choices=u.choices.map(function(c){return {id:c.id,title:c.title,options:c.options,value:(c.def===undefined?null:c.def),toggle_same:c.toggle_same,off:c.off,attach:c.attach||'',after:!!c.after}})}
    if(u.buttons){ops.push({type:"button"}); st.buttons=u.buttons}
    if(u.stats) st.stats=u.stats.map(function(r){return [r[0],r[1]]});
    if(u.info) st.info=u.info.map(function(l){return Array.isArray(l)?[l[0],l[1]]:[l,"—"]});
    if(u.lists) st.lists=u.lists.map(function(l){ if(l.clear) ops.push({type:"list_clear",id:l.id}); return {id:l.id,title:l.title,empty:l.empty,clearable:!!l.clear,items:[],total:0}});
    FS[k]={ops:ops,state:st,local:true}; });
  try{updTiles()}catch(e){}
}
function DEMO_FS(){
  FS.p_locks={ops:[{type:"toggle",label:"قفل پیوی"},{type:"sub"},{type:"list_clear",id:"exc"}],state:{on:false,stats:[["معاف از قفل پیوی",2]],groups:[{title:"",hint:"",items:["لینک","یوزرنیم","عکس","ریپلای","استیکر","GIF","فوروارد","هایدلینک"].map(function(n,i){return {id:"t"+i,label:"قفل "+n,on:i%3===0}})}],lists:[{id:"exc",title:"لیست استثناها",empty:"هنوز کسی به لیست استثنا اضافه نشده.",clearable:true,total:2,items:[{t:"علی رضایی",s:"123456789"},{t:"@sara_m",s:""}]}]}};
  FS.p_premium_emoji={ops:[{type:"toggle",label:"تبدیل خودکار به ایموجی پریمیوم"},{type:"emoji_delete"},{type:"emoji_clear"}],state:{on:true,count:6,count_label:"ایموجی ثبت‌شده"}};
}
function loadOps(){
  var init=getInit(); if(!init||DEMO) return;
  apiFetch("api/ops",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init})})
   .then(function(r){return r.json()}).then(function(j){
     if(!j||!j.ok||!j.ops||!j.ops.length||!$("acc")||$("opscard")) return;
     var NM={textlink:"ثبت لینک",button:"اجرای دکمه",toggle:"تغییر تنظیم",sub:"تغییر تنظیم",choice:"انتخاب",list_clear:"پاکسازی لیست",emoji_delete:"حذف ایموجی",emoji_clear:"پاکسازی ایموجی‌ها",banner_mode:"حالت بنر",banner_delete:"حذف بنر",banner_chat_delete:"حذف چت از بنر",power:"روشن/خاموش سلف"};
     var h='<div id="opscard">'+card("p_expire","آخرین عملیات‌ها",j.ops.slice(0,5).map(function(e){
       return row(esc(NM[e.op]||e.op)+' · '+esc(e.message||""),tag(e.state==="done"?"انجام شد":"انجام نشد",e.state==="done"?"":"bad2"))}).join(""))+'</div>';
     $("acc").insertAdjacentHTML("beforeend",h);
   }).catch(function(){});
}
var SH={y:0,dy:0,on:false,t:0};
function openSheet(k){
  var f=byKey[k]; if(!f) return; haptic();
  var n=f.cmds.length;
  var cmds=f.cmds.map(function(c,i){return '<button class="cmd" data-i="'+i+'"><code>'+esc(c[0])+(c[1]?'<small>'+esc(c[1])+'</small>':'')+'</code>'+svg("copy")+'</button>'}).join("");
  var guide=(f.guide&&f.guide.length)?'<div class="sh-h2"><b>راهنمای استفاده</b></div><ul class="gd">'+f.guide.map(function(g){return '<li>'+esc(g)+'</li>'}).join("")+'</ul>':"";
  var opn=f.open?'<div class="sh-h2"><b>باز کردن بخش در پنل</b></div><button class="cmd" data-o="1"><code>'+esc(f.open)+'<small>فقط بخش همین قابلیت را در پنل باز می‌کند</small></code>'+svg("copy")+'</button>':"";
  var tail='';
  if(k==="p_tabchi") TB={v:"main",b:"",c:""};
  $("sheet").innerHTML=(k==="p_tabchi")?tbSheet():('<div class="shh" id="shh"><div class="grab"></div><div class="sh-top"><span class="ti">'+svg(k)+'</span><div class="tt"><b>'+esc(f.name)+'</b><small>'+esc(f.cat)+'</small></div>'
   +'<button class="ib" id="sx" aria-label="تمام‌صفحه">'+svg("expand")+'</button><button class="ib" id="sc" aria-label="بستن">'+svg("close")+'</button></div></div>'
   +'<div class="shb" id="shb">'
   +'<div class="sh-meta"><span class="chp">'+esc(f.cat)+'</span>'+(fcSub(f)&&fcSub(f).k!=="cmd"?'<span class="chp">'+fcSub(f).t+'</span>':'')+'</div>'
   +(f.desc?'<div class="sh-d" style="margin-top:10px">'+esc(f.desc)+'</div>':'')
   +(cmds?'<div class="sh-h2"><b>دستورها</b>'+'</div>'+cmds:'')
   +guide
   +(k==="p_calc"?calcHTML():"")
   +(k==="p_premium_emoji"?'<div id="pesec">'+peHTML()+'</div>':'')
   +'<div id="opsec">'+opsHTML(k)+'</div>'
   +(k==="p_profile"?profHTML():"")
   +opn+tail+'</div>');
  var sh=$("sheet"); sh.dataset.k=k; sh.classList.remove("full","scrolled","drag"); sh.style.transform="";
  setFull(n>=7||k==="p_profile"||k==="p_tabchi"||(f.guide&&f.guide.length>1&&n>=4)||(k==="p_premium_emoji"&&PE.list&&PE.list.length>3));
  sh.setAttribute("role","dialog"); sh.setAttribute("aria-modal","true");
  $("shb").scrollTop=0; $("main").style.overflow="hidden";
  sh.classList.add("on"); $("ov").classList.add("on"); sheetOpen=true;
  peLoadImgs();
  try{tg&&tg.BackButton&&tg.BackButton.show()}catch(e){}
}
/* مدیریت پروفایل: کادرهای ثبت نام / بیو / یوزرنیم / عکس */
var PF={photo:""};
function profHTML(){
  return '<div id="profsec">'
   +'<div class="sh-h2"><b>ثبت اطلاعات پروفایل</b></div>'
   +'<div class="pbox"><div class="pt">نام</div><input class="pin" id="pf-fn" maxlength="64" placeholder="نام" autocomplete="off"><button class="btn" data-pf="name">ثبت نام</button></div>'
   +'<div class="pbox"><div class="pt">بیو<span class="pcnt" id="pf-bc">0/70</span></div><input class="pin" id="pf-bio" maxlength="70" placeholder="متن بیو" autocomplete="off"><button class="btn" data-pf="bio">ثبت بیو</button><div class="pnote">حداکثر ۷۰ کاراکتر.</div></div>'
   +'<div class="pbox"><div class="pt">یوزرنیم</div><input class="pin" id="pf-un" dir="ltr" maxlength="33" placeholder="username" autocomplete="off" autocapitalize="off" spellcheck="false" style="text-align:left"><button class="btn" data-pf="username">ثبت یوزرنیم</button><div class="pnote">۵ تا ۳۲ حرف انگلیسی، عدد یا _ ؛ با حرف شروع شود.</div></div>'
   +'<div class="pbox"><div class="pt">عکس پروفایل</div><div class="pph"><div class="pv" id="pf-pv">📷</div><button class="btn ghost" data-pf="pick" type="button">انتخاب عکس</button></div><input type="file" id="pf-file" accept="image/*" hidden><button class="btn" data-pf="photo" id="pf-pbtn" disabled style="opacity:.5">ثبت عکس</button></div>'
   +'</div>';
}
function profBusy(b,v){ if(b) b.classList.toggle("busy",!!v) }
function profPoll(id,n){
  var init=getInit(); if(!init||n>14){ if(n>14) toast("هنوز نتیجه نرسید؛ کمی بعد دوباره باز کن"); return }
  setTimeout(function(){
    apiFetch("api/op",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init,op:"profile_poll",id:id})})
     .then(function(r){return r.json()}).then(function(j){
       if(j&&j.done){ haptic(j.result_ok?"medium":"light"); toast((j.result_ok?"✓ ":"")+(j.op.message||"انجام شد")); if(j.result_ok) loadFeatures(); }
       else profPoll(id,n+1);
     }).catch(function(){profPoll(id,n+1)});
  },1000);
}
function profSubmit(f,btn){
  var v=function(i){return ($(i)&&$(i).value||"").trim()};
  if(f==="name"){ if(!v("pf-fn")){toast("نام را وارد کن");return} doOp({op:"profile",key:"p_profile",field:"name",first:v("pf-fn")},btn) }
  else if(f==="bio"){ doOp({op:"profile",key:"p_profile",field:"bio",value:v("pf-bio")},btn) }
  else if(f==="username"){ var u=v("pf-un").replace(/^@/,""); if(!/^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(u)){toast("یوزرنیم نامعتبر است");return} doOp({op:"profile",key:"p_profile",field:"username",value:u},btn) }
  else if(f==="photo"){ profUpload(btn) }
}
function profUpload(btn){
  var init=getInit();
  if(!PF.photo){toast("اول یک عکس انتخاب کن");return}
  if(DEMO||!init||(FS.p_profile&&FS.p_profile.local)){toast("برای تغییر عکس، مینی‌اپ را از داخل تلگرام باز کن");return}
  profBusy(btn,1);
  apiFetch("api/photo",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init,img:PF.photo})})
   .then(function(r){return r.json()}).then(function(j){profBusy(btn,0);handleOp({op:"profile"},j)})
   .catch(function(){profBusy(btn,0);toast("ارتباط با سرور برقرار نشد")});
}
function profPick(file){
  if(!file) return;
  var fr=new FileReader();
  fr.onload=function(){ var im=new Image(); im.onload=function(){
    var S=640, c=document.createElement("canvas"); c.width=c.height=S; var x=c.getContext("2d");
    var m=Math.min(im.width,im.height), sx=(im.width-m)/2, sy=(im.height-m)/2; x.fillStyle="#fff"; x.fillRect(0,0,S,S); x.drawImage(im,sx,sy,m,m,0,0,S,S);
    PF.photo=c.toDataURL("image/jpeg",.88);
    var pv=$("pf-pv"); if(pv) pv.innerHTML='<img alt="" src="'+PF.photo+'">';
    var b=$("pf-pbtn"); if(b){b.disabled=false;b.style.opacity=""}
  }; im.onerror=function(){toast("این فایل عکس نیست")}; im.src=fr.result };
  fr.readAsDataURL(file);
}
var CALC={s:""};
function calcHTML(){
  var K=[["7","8","9","÷"],["4","5","6","×"],["1","2","3","-"],["C","0","=","+"]];
  return '<div class="sh-h2"><b>ماشین حساب</b></div><div class="calc"><div class="cdisp" id="cdisp">'+(CALC.s||"0")+'</div><div class="ckeys">'+K.map(function(r){return r.map(function(k){return '<button class="ck '+(k==="C"?"cl":k==="="?"eq":/[÷×\-+]/.test(k)?"op":"")+'" data-ck="'+k+'">'+k+'</button>'}).join("")}).join("")+'</div></div>';
}
function calcEval(e){ e=e.replace(/×/g,"*").replace(/÷/g,"/").trim(); if(!e||e.length>60||!/^[0-9+\-*\/().\s]+$/.test(e)) return "Error";
  try{ var r=Function('"use strict";return ('+e+')')(); if(typeof r!=="number"||!isFinite(r)||Math.abs(r)>1e15) return "Error"; r=Math.round(r*1e10)/1e10; return String(r)}catch(x){return "Error"} }
function calcKey(k){ if(k==="C") CALC.s=""; else if(k==="=") CALC.s=calcEval(CALC.s); else CALC.s+=k; var d=$("cdisp"); if(d) d.textContent=CALC.s||"0"; }
function setFull(v){
  var sh=$("sheet"); sh.classList.toggle("full",!!v);
  var x=$("sx"); if(x) x.innerHTML=svg(v?"shrink":"expand");
}
function closeSheet(){
  if(!sheetOpen) return; sheetOpen=false;
  var sh=$("sheet"); sh.classList.remove("on","drag"); sh.style.transform=""; $("ov").classList.remove("on");
  $("main").style.overflow="";
  try{tg&&tg.BackButton&&tg.BackButton.hide()}catch(e){}
}
$("ov").addEventListener("click",closeSheet);
document.addEventListener("keydown",function(e){if(e.key==="Escape")sheetBack()});
$("sheet").addEventListener("click",function(e){
  if(e.target.closest("#sc")){haptic();closeSheet();return}
  if(e.target.closest("#sx")){haptic();setFull(!$("sheet").classList.contains("full"));return}
  var fp=e.target.closest("[data-fp]"); if(fp){haptic();var fid=fp.dataset.fp;FPO[fid]=(FPO[fid]===false);FPANIM=FPO[fid]?fid:"";opsRefresh();return}
  var tb=e.target.closest("[data-tb]");
  if(tb){ haptic(); var a=tb.dataset.tb;
    if(a.indexOf("b:")===0){TB.v="banner";TB.b=a.slice(2)} else if(a.indexOf("c:")===0){TB.v="chat";TB.c=a.slice(2)} else TB.v=a;
    opsRefresh(); var sb=$("shb"); if(sb) sb.scrollTop=0; return }
  var tlb=e.target.closest("[data-tl]");
  if(tlb){ haptic();
    if(tlb.dataset.tl==="toggle"){ TL.open=!TL.open; opsRefresh(); if(TL.open){ var tu=$("tl-url"); if(tu) tu.focus() } }
    else { var tv=(($("tl-url")||{}).value||"").trim(); if(!tv){ toast("اول لینک را بنویس"); return } TL.v=tv; doOp({op:"textlink",key:"p_textmode",url:tv},tlb) }
    return }
  var op=e.target.closest("[data-op]");
  if(op){ haptic(); var t=op.dataset.op;
    if(t==="toggle") doOp({op:"toggle",key:op.dataset.k},op);
    else if(t==="sub"){ FPO={}; FPANIM=op.dataset.id==="name"?"font":op.dataset.id==="bio"?"bfont":""; doOp({op:"sub",key:op.dataset.k,id:op.dataset.id},op); }
    else if(t==="choice") doOp({op:"choice",key:op.dataset.k,id:op.dataset.id,value:op.dataset.v},op);
    else if(t==="button") doOp({op:"button",key:op.dataset.k,id:op.dataset.id},op);
    else if(t==="list_clear") confirmAsk("همه‌ی موارد این لیست پاک شود؟",function(){doOp({op:"list_clear",key:op.dataset.k,id:op.dataset.id},op)});
    else if(t==="banner_mode") doOp({op:"banner_mode",key:"p_tabchi",b:TB.b},op);
    else if(t==="banner_delete") confirmAsk("این بنر حذف شود؟",function(){doOp({op:"banner_delete",key:"p_tabchi",b:TB.b},op)});
    else if(t==="banner_chat_delete") confirmAsk("این چت از بنر حذف شود؟",function(){doOp({op:"banner_chat_delete",key:"p_tabchi",b:TB.b,c:TB.c},op)});
    else if(t==="emoji_delete") doOp({op:"emoji_delete",id:op.dataset.id},op);
    else if(t==="emoji_clear") confirmAsk("همه‌ی ایموجی‌های ثبت‌شده پاک شود؟",function(){doOp({op:"emoji_clear"},op)});
    return }
  var pf=e.target.closest("[data-pf]"); if(pf){ haptic(); if(pf.dataset.pf==="pick"){var fi=$("pf-file"); fi&&fi.click()} else if(!pf.disabled) profSubmit(pf.dataset.pf,pf); return }
  var ck=e.target.closest("[data-ck]"); if(ck){haptic();calcKey(ck.dataset.ck);return}
  var b=e.target.closest(".cmd"); if(!b) return;
  var ff=byKey[$("sheet").dataset.k]; copyText(b.dataset.c||(b.dataset.o?ff.open:mainCmd(ff.cmds[+b.dataset.i][0])));
  b.classList.add("ok"); clearTimeout(b._t); b._t=setTimeout(function(){b.classList.remove("ok")},1400);
});
$("sheet").addEventListener("change",function(e){ if(e.target&&e.target.id==="pf-file"){ profPick(e.target.files&&e.target.files[0]); e.target.value="" } });
$("sheet").addEventListener("input",function(e){ if(e.target&&e.target.id==="tl-url") TL.v=e.target.value; if(e.target&&e.target.id==="pf-bio"){ var c=$("pf-bc"); if(c) c.textContent=e.target.value.length+"/70" } });
$("sheet").addEventListener("scroll",function(){},true);
document.addEventListener("scroll",function(e){var s=$("sheet"); if(e.target&&e.target.id==="shb") s.classList.toggle("scrolled",e.target.scrollTop>4)},true);
/* کشیدن هدر: بالا = تمام‌صفحه ، پایین = کوچک/بستن */
(function(){
  var sh=$("sheet");
  sh.addEventListener("pointerdown",function(e){ if(!e.target.closest("#shh")||e.target.closest(".ib")) return; SH.on=true; SH.y=e.clientY; SH.dy=0; SH.t=Date.now(); sh.classList.add("drag"); try{sh.setPointerCapture(e.pointerId)}catch(_){} });
  sh.addEventListener("pointermove",function(e){ if(!SH.on) return; SH.dy=e.clientY-SH.y; if(SH.dy>0) sh.style.transform="translateY("+SH.dy+"px)"; });
  function end(){ if(!SH.on) return; SH.on=false; sh.classList.remove("drag"); sh.style.transform="";
    var fast=(Date.now()-SH.t)<260, dy=SH.dy, full=sh.classList.contains("full");
    if(dy<-40 && !full) setFull(true);
    else if(dy>(fast?30:90)){ if(full) setFull(false); else closeSheet(); } }
  sh.addEventListener("pointerup",end); sh.addEventListener("pointercancel",end);
})();
/* در دستورهای قالبی فقط «بخش اصلی» کپی می‌شود (مثلاً «.تایم بنر [شماره] [ثانیه]» ← «.تایم بنر»)؛ مثال‌ها («.تایم بنر 1 30» ، «.ریکت 🤣») کامل کپی می‌شوند. متن کادر همیشه کامل نمایش داده می‌شود. */
var CMD_TPL={".افزودن پاسخ کلمه = پاسخ":".افزودن پاسخ",".حذف پاسخ کلمه":".حذف پاسخ",".محتوا متن نقطه‌دار = متن جواب":".محتوا",".محتوا حذف .شماره کارت":".محتوا حذف"};
function mainCmd(s){
  try{
    s=String(s==null?"":s); if(CMD_TPL[s]) return CMD_TPL[s];
    var m=s.search(/[\[\(]|@channel/);
    if(m<0) return s;
    var s1=s.slice(0,m).replace(/\s+$/,""); return s1.length>1?s1:s;
  }catch(e){return s}
}
function copyText(t,quiet){
  var done=function(){haptic("medium");if(!quiet)toast("کپی شد ✓")};
  function fb(){var a=document.createElement("textarea");a.value=t;a.style.cssText="position:fixed;opacity:0";document.body.appendChild(a);a.select();try{document.execCommand("copy");done()}catch(e){toast("کپی نشد")}a.remove()}
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(done,fb)} else fb();
}
var tt; function toast(m){var t=$("toast");t.setAttribute("role","status");t.textContent=m;t.classList.add("on");clearTimeout(tt);tt=setTimeout(function(){t.classList.remove("on")},1800)}

var AVT={url:"",letter:"?",tried:false,blob:""};
function setSummary(name,uname,photo){
  $("sname").textContent=name||"کاربر"; $("suser").textContent=uname?"@"+uname:"";
  AVT.letter=((name||"?").trim()[0]||"?"); if(photo&&!AVT.url) AVT.url=photo; paintAv();
}
var STAT={active:["فعال و در حال کار","on"],paused:["خاموش","off"],inactive:["متصل نیست","bad"]};
var NFEAT=F.length, ACC={exp:0,skew:0,tm:null};
function fmtRem(h){ if(h<0) return "نامحدود"; var d=Math.floor(h/24),r=Math.floor(h%24); return d>0?fa(d)+" روز و "+fa(r)+" ساعت":(r>0?fa(r)+" ساعت":"کمتر از یک ساعت"); }
function fmtSec(s){ if(s<=0) return "کمتر از یک دقیقه"; if(s<3600) return fa(Math.max(1,Math.floor(s/60)))+" دقیقه"; var d=Math.floor(s/86400),h=Math.floor((s%86400)/3600),m=Math.floor((s%3600)/60);
  return d>0?fa(d)+" روز و "+fa(h)+" ساعت":fa(h)+" ساعت و "+fa(m)+" دقیقه"; }
function jdate(ts,withTime){ try{ var o={timeZone:"Asia/Tehran",year:"numeric",month:"2-digit",day:"2-digit"}; if(withTime){o.hour="2-digit";o.minute="2-digit";o.hour12=false}
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian",o).format(new Date(ts*1000)).replace(/[،,]\s*/," — ")}catch(e){return ""} }
function row(k,v){return '<div class="row"><span>'+k+'</span><b>'+v+'</b></div>'}
function tag(txt,cls){return '<span class="tag'+(cls?' '+cls:'')+'">'+txt+'</span>'}
function ltr(v){return '<span style="direction:ltr;display:inline-block">'+v+'</span>'}
function card(icon,title,body){return '<div class="ac st"><h3><span class="ti">'+svg(icon)+'</span>'+title+'</h3>'+body+'</div>'}
function profileCard(name,uname,uid,pill){
  return pill&&pill.indexOf('class="stb')<0?'<div class="ac st" style="text-align:center">'+pill+'</div>':'';
}
/* عکس پروفایل: ۱) photo_url تلگرام  ۲) اگر نبود/باز نشد، از سرور (Bot API)  ۳) حرف اول نام */
function paintAv(){
  ["av","av2"].forEach(function(id){var av=$(id); if(!av) return;
    var src=AVT.blob||AVT.url;
    if(src){ av.innerHTML='<img alt="" referrerpolicy="no-referrer" src="'+esc(src)+'">'; av.firstChild.onerror=function(){ if(AVT.url&&!AVT.blob){AVT.url="";paintAv();avatarFallback()} else av.textContent=AVT.letter }; }
    else av.textContent=AVT.letter; });
}
function avatarFallback(){
  var init=getInit(); if(AVT.tried||!init||AVT.blob) return; AVT.tried=true;
  apiFetch("api/avatar",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init})})
   .then(function(r){return r.ok?r.blob():null}).then(function(b){ if(b&&b.size>100){AVT.blob=URL.createObjectURL(b);paintAv()} }).catch(function(){});
}
function setAvatarInfo(first,photo){ AVT.letter=((first||"?").trim()[0]||"?"); if(photo) AVT.url=photo; paintAv(); if(!AVT.url) avatarFallback(); }
function tickRem(){ var el=$("remv"); if(!el||!ACC.exp) return; var rem=ACC.exp-(Date.now()/1000+ACC.skew); el.textContent=fmtSec(rem); }
function renderAcc(r,u,why){
  var first=(r&&r.user&&r.user.first_name)||(u&&u.first_name)||"", last=(r&&r.user&&r.user.last_name)||(u&&u.last_name)||"";
  var name=[first,last].filter(Boolean).join(" ")||"کاربر";
  var uname=(r&&r.user&&r.user.username)||(u&&u.username)||"";
  var uid=(r&&r.user&&r.user.id)||(u&&u.id)||"";
  var photo=(r&&r.user&&r.user.photo_url)||(u&&u.photo_url)||"";
  setSummary(name,uname,photo); AVT.letter=((first||name).trim()[0]||"?");
  var bot=(r&&r.master)||"AtlasSelfBot", botUrl="https://t.me/"+bot, html="";
  clearInterval(ACC.tm); ACC.exp=0;
  if(!r||!r.ok){
    setStat(0); $("sbal").textContent="—";
    var _w=whyText(r,getInit(),why)||"برای دیدن اطلاعات کامل حساب، مینی اپ را از داخل تلگرام و با دکمه‌ی «باز کردن مینی اپ» باز کن.";
    $("acc").innerHTML=profileCard(name,uname,uid,"")+'<div class="warn" style="text-align:center">'+esc(_w)+'</div>'+supportCard(botUrl);
    setAvatarInfo(first||name,photo); return;
  }
  var a=r.account; NET.noacc=!a;
  if(!a){
    setStat(0); $("sbal").textContent="—";
    $("acc").innerHTML=profileCard(name,uname,uid,tag("سلف ساخته نشده","bad2"))
     +'<div class="note" style="text-align:center">این حساب هنوز در ربات ثبت نشده. از <b>@'+esc(bot)+'</b> شروع کن؛ بعد از ساخت سلف، همه‌ی اطلاعات اینجا نمایش داده می‌شود.</div>'
     +'<div class="btns"><button class="btn" data-u="'+botUrl+'">شروع از ربات</button></div>'+supportCard(botUrl);
    setAvatarInfo(first||name,photo); return;
  }
  var st=STAT[a.status]||STAT.inactive, active=a.status==="active";
  setStat(a.status==="active"); $("sbal").textContent=fa(a.mah);
  var potH=a.drain>0?a.mah/a.drain:-1, pct=a.drain>0?Math.max(0,Math.min(1,a.mah/(a.drain*720))):1;
  var C=2*Math.PI*66, col=pct<.12?"var(--bad)":(pct<.3?"var(--warn)":"url(#gg)");
  var monthly=a.drain*720*a.price, value=a.mah*a.price;
  var remSec=active&&a.remaining_sec!=null?a.remaining_sec:null;
  var low=(remSec!=null&&remSec<86400)||(!active&&potH>=0&&potH<24&&a.mah>=0&&a.status==="paused");
  if(active&&a.expires_ts){ ACC.exp=a.expires_ts; ACC.skew=(r.now||0)-Date.now()/1000; }
  html+=a.blocked?'<div class="warn st" style="background:rgba(214,69,69,.12);border-color:rgba(214,69,69,.45)">این حساب مسدود شده و سلف اجرا نمی‌شود. برای پیگیری با پشتیبانی در ارتباط باش.</div>':"";
  var conn=a.revoked?"نیاز به اتصال مجدد":(a.connected?"متصل":"متصل نیست"), connOk=!a.revoked&&a.connected;
  var head=active&&connOk?"سلف روشن و متصل":(a.status==="paused"?"سلف خاموش است":(connOk?"سلف متصل است":"سلف متصل نیست"));
  var okAll=active&&connOk;
  html+=profileCard(name,uname,"",'<span class="stb '+(okAll?'on':'off')+'" role="img" aria-label="'+(okAll?'سلف روشن است':'سلف خاموش است')+'"></span>');
  var barCls=pct<.12?"bad":(pct<.3?"warn":"");
  html+='<div class="ac st vc">'
   +(low?'<div class="warn">'+(active?'موجودی کمتر از ۲۴ ساعت کار سلف است. برای ادامه، از ربات شارژ کن.':'موجودی برای کمتر از ۲۴ ساعت کار سلف کافی است.')+'</div>':'')
   +'<div class="vc-top"><span class="vc-ic"><svg viewBox="0 0 24 24"><rect x="2.5" y="6.8" width="17" height="10.4" rx="2.6"/><path d="M21.5 10.4v3.2"/><path d="M11.6 8.6 8.6 12.4h2.7l-.9 3.2 3.1-4h-2.7z" fill="currentColor" stroke="none"/></svg></span>'
   +'<div class="vc-tx"><small>ارزش موجودی</small><b>'+fa(value)+' <i>تومان</i></b></div></div>'
   +'<div class="vc-bar '+barCls+'"><i id="vcb" style="width:0"></i></div>'
   +'<div class="vc-cap">'+fa(a.mah)+' میلی‌آمپر از '+fa(a.drain*720)+' (یک ماه مصرف ۲۴ ساعته)</div>'
   +'<div class="vc-t3">'
   +'<div class="k"><span>شارژ</span><b>'+fa(a.mah)+' <small>mAh</small></b></div>'
   +'<div class="k"><span>'+(active?'زمان باقی‌مانده':'کار با شارژ فعلی')+'</span><b id="remv">'+(active&&remSec!=null?fmtSec(remSec):fmtRem(potH))+'</b></div>'
   +'<div class="k"><span>مصرف ساعتی</span><b>'+fa(a.drain)+' <small>mAh/ساعت</small></b></div></div></div>';
  var prem=(getTgUser()||{}).is_premium;
  var exp=(active&&a.expires_ts)?fd(jdate(a.expires_ts,true)):(a.status==="paused"?"خاموش — بدون مصرف":"—");
  var IR=function(ic,t,sub,val,cp){return '<div class="ir'+(cp?' press':'')+'"'+(cp?' data-copy="'+esc(cp)+'"':'')+'><span class="ti">'+svg(ic)+'</span><span class="it"><b>'+t+'</b>'+(sub?'<small>'+sub+'</small>':'')+'</span><span class="iv">'+val+'</span></div>'};
  html+='<h2>اطلاعات حساب</h2><div class="ac st il">'
   +IR("p_profile","Telegram ID","شناسه‌ی عددی حساب",ltr(esc(uid)),String(uid))
   +IR("p_ping","وضعیت سرویس","",'<span class="stb '+(okAll?'on':'off')+'" role="img" aria-label="'+(okAll?'روشن':'خاموش')+'"></span>')
   +(a.join_date?IR("p_schedule","تاریخ عضویت","ثبت‌نام در ربات",fd(esc(a.join_date))):"")
   +'</div>'
   +'<div class="btns" style="margin:0 0 12px">'+(a.can_power_off?'<button class="btn ghost" data-pw="off">خاموش کردن سلف</button>':'')+(a.can_power_on?'<button class="btn" data-pw="on">روشن کردن سلف</button>':'')+'<button class="btn" data-u="'+botUrl+'">مدیریت سلف در ربات</button></div>';
  var tst=a.test.available?tag("آماده‌ی دریافت",""):tag(fa(a.test.days_left)+" روز دیگر","warn2");
  var link=botUrl+"?start="+uid;
  html+=card("gift","شارژ رایگان",
    row("تست رایگان ماهانه ("+fa(a.test.mah)+" میلی‌آمپر)",tst)
   +(a.test.last_ts?row("آخرین تست رایگان",fd(jdate(a.test.last_ts,false))):"")
   +row("دعوت موفق",fa(a.invites)+" نفر")
   +row("جایزه‌ی کسب‌شده",fa(a.invites*a.invite_reward)+" میلی‌آمپر")
   +'<div class="note" style="margin-top:8px">به‌ازای هر دوستی که با لینک تو وارد شود، '+fa(a.invite_reward)+' میلی‌آمپر هدیه می‌گیری.</div>'
   +'<div class="lk"><code>'+esc(link)+'</code><button class="btn ghost" style="padding:6px 10px" data-copy="'+esc(link)+'">'+svg("copy")+'کپی</button></div>'
   +'<div class="btns"><button class="btn" data-share="'+esc(link)+'">'+svg("share")+'اشتراک لینک دعوت</button>'+(a.test.available?'<button class="btn ghost" data-u="'+botUrl+'">دریافت تست رایگان</button>':'')+'</div>');
  html+=supportCard(botUrl);
  $("acc").innerHTML=html; setAvatarInfo(first||name,photo);
  setTimeout(function(){var el=$("vcb");if(el)el.style.width=Math.max(pct*100,pct>0?3:0).toFixed(1)+"%"},60);
  if(ACC.exp) ACC.tm=setInterval(tickRem,30000);
}
function supportCard(botUrl){
  return '<h2>ارتباط و پشتیبانی</h2><div id="links">'+LINKS.map(function(l,i){return '<button class="link press st" style="--n:'+(i+1)+'" data-u="'+(i===0?botUrl:l[3])+'"><span class="ti">'+svg(l[0])+'</span><span><small>'+l[1]+'</small><b>'+l[2]+'</b></span><span class="go">'+svg("chev")+'</span></button>'}).join("")+'</div>';
}
document.addEventListener("click",function(e){
  var pw=e.target.closest("[data-pw]"); if(pw){haptic();var v=pw.dataset.pw; var go=function(){doOp({op:"power",value:v},pw)}; if(v==="off") confirmAsk("سلف موقتاً خاموش شود؟ تا روشن‌کردن دوباره مصرف موجودی متوقف می‌شود.",go); else go(); return}
  var c=e.target.closest("[data-copy]"); if(c){copyText(c.dataset.copy);return}
  var s=e.target.closest("[data-share]"); if(s){haptic();openLink("https://t.me/share/url?url="+encodeURIComponent(s.dataset.share)+"&text="+encodeURIComponent("با اطلس‌سلف، سلف تلگرامت رو بساز 🚀"));return}
  var b=e.target.closest("[data-u]"); if(b){haptic();openLink(b.dataset.u)}
});
function peDemo(){
  PE.list=[{id:"d1",t:"❤️",fb:"❤️"},{id:"d2",t:"سلام",fb:"👋"},{id:"d3",t:"🔥",fb:"🔥"},{id:"d4",t:"ok",fb:"👌"},{id:"d5",t:"خنده",fb:"😂"},{id:"d6",t:"⭐",fb:"⭐"}];
}
function loadAcc(silent){
  if(/[?&]demo=1/.test(location.search)) peDemo();
  var u=getTgUser(), init=getInit();
  if(!silent) $("acc").innerHTML='<div class="ac"><div class="skel" style="width:50%"></div><div class="skel" style="width:132px;height:132px;border-radius:50%;margin:14px auto"></div><div class="skel"></div><div class="skel"></div></div>';
  if(!init){ if(!silent) renderAcc(null,u); return }
  var ctl="AbortController" in window?new AbortController():null, to=setTimeout(function(){ctl&&ctl.abort()},9000);
  NET.reason="";
  apiFetch("api/me",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init}),signal:ctl?ctl.signal:undefined})
   .then(function(r){return r.json()}).then(function(j){
     clearTimeout(to);
     if(silent&&!(j&&j.ok)) return;   // خطای لحظه‌ای هنگام همگام‌سازی، صفحه‌ی درست را خراب نکند
     PE.list=(j&&Array.isArray(j.emojis))?j.emojis:null; renderAcc(j,u); peRefresh(); loadOps();
   }).catch(function(){ clearTimeout(to); if(!silent) renderAcc(null,u,NET.reason||"net") });
}
(function(){var u=getTgUser(); if(u) setSummary(u.first_name,u.username,u.photo_url)})();
var _init0=getInit();
if(_init0&&!DEMO&&!window.BOOT&&!/[?&]tgd=/.test(location.search)){
  /* صفحه با initData دوباره از سرور گرفته می‌شود تا سرور اطلاعات حساب را از فایل‌های کنار خودش داخل صفحه بگذارد */
  location.replace(location.pathname+"?tgd="+encodeURIComponent(_init0)+location.hash);
}else{
  initLocalFS();
  loadAcc();
  loadFeatures();
}
/* ═══ همگام‌سازی لحظه‌ای با دیتابیس ═══
   هر ۸ ثانیه فقط امضای فایل «همین کاربر» (و config) از سرور پرسیده می‌شود (یک stat ارزان).
   اگر ربات، ادمین یا هر پروسهٔ دیگری چیزی را عوض کرده باشد، آخرین داده بی‌صدا دوباره گرفته و نمایش داده می‌شود.
   به‌علاوه هر ۴۵ ثانیه یک بازخوانی کامل (برای مقادیری مثل تعداد دعوت‌ها که به فایل کاربر وابسته نیستند). */
var SYNC={sig:"",busy:false,last:Date.now(),warned:false};
function syncTick(force){
  var init=getInit(); if(!init||DEMO||SYNC.busy) return;
  if(document.visibilityState==="hidden"&&!force) return;
  SYNC.busy=true;
  apiFetch("api/sync",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:init})})
   .then(function(r){return r.json()}).then(function(j){
     SYNC.busy=false;
     if(!j||!j.ok){ if(j&&j.reason==="expired"&&!SYNC.warned){SYNC.warned=true;toast("نشست منقضی شد؛ مینی‌اپ را ببند و دوباره باز کن")} return }
     var now=Date.now(), changed=SYNC.sig&&j.sig!==SYNC.sig;
     SYNC.sig=j.sig;
     if(changed||now-SYNC.last>45000){ SYNC.last=now; loadAcc(true); loadFeatures(); }
   }).catch(function(){SYNC.busy=false});
}
if(getInit()&&!DEMO){
  setInterval(syncTick,8000);
  document.addEventListener("visibilitychange",function(){ if(document.visibilityState==="visible") syncTick(true) });
}
</script>
</body>
</html>
'''


if __name__ == "__main__":
    if "--export" in sys.argv:
        print("saved:", export_html())
    else:
        if not serve_ports():
            sys.exit(1)
        while True:
            time.sleep(3600)
