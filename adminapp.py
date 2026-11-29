# -*- coding: utf-8 -*-
"""
adminapp.py — سایت/مینی‌اپ ادمین اطلس‌سلف (صفحهٔ HTML + API) در یک فایل پایتون، دقیقاً هم‌شکل miniapp.py.

• صفحهٔ HTML پنل داخل همین فایل (ADMIN_HTML) است و روی /admin سرو می‌شود.
• بدون Flask و بدون پروسهٔ جدا: miniapp.handle هر مسیر /admin... را به adminapp.handle می‌دهد؛ پس
  هم با passenger_wsgi.py (Start/Restart اپ در cPanel) و هم با SERVE_WEB=1 در app.py خودکار بالا می‌آید.
• ورود (دو راه):
    1) از داخل تلگرام: دکمهٔ «باز کردن مینی اپ ادمین» (متغیر ADMIN_MINIAPP_URL) → initData امضاشده، فقط اگر آیدی == ADMIN_ID.
  بعد از ورود یک توکن امضاشدهٔ ۱۲ ساعته (HMAC) صادر می‌شود؛ کوکی/سشن در کار نیست (روی چند پروسه هم کار می‌کند).
• لاگ زنده، وضعیت ربات‌ها و درخواست ریستارت از طریق فایل‌های data/ بین app.py (ربات‌ها) و این سایت رد و بدل می‌شود:
    data/admin_logs.jsonl      ← app.py خروجی ربات‌ها را اینجا می‌نویسد
    data/.bots_status.json     ← app.py هر ۵ ثانیه وضعیت سرویس‌ها را اینجا می‌نویسد
    data/.restart_<script>.req ← سایت درخواست ریستارت می‌گذارد، app.py انجام می‌دهد
• python adminapp.py --export  ← فایل admin.html را از روی همین فایل می‌سازد (برای آپلود جدا).
"""
import os
import re
import sys
import json
import hmac
import time
import hashlib
import base64
import shutil
import platform
import threading
import urllib.parse

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(_BASE_DIR)          # backup.py و db_store مسیر data/ را نسبت به پوشهٔ جاری می‌خوانند
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

import env_config as _env

try:
    import fcntl
except ImportError:  # ویندوز
    fcntl = None

_VERSION = "2026-11-13-admin"
_DATA_DIR = os.path.join(_BASE_DIR, "data")
LOG_FILE = os.path.join(_DATA_DIR, "admin_logs.jsonl")
_LOG_LOCK_FILE = os.path.join(_DATA_DIR, ".admin_logs.lock")
STATUS_FILE = os.path.join(_DATA_DIR, ".bots_status.json")
RESTART_PREFIX = os.path.join(_DATA_DIR, ".restart_")

LOG_MAX = 3000
_LOG_TRIM_BYTES = 1_500_000
SERVICES = [("master_bot.py", "ربات فروشگاه"), ("core_bot.py", "سلف‌ربات‌ها"), ("panel_bot.py", "ربات پنل")]
SERVICE_LABEL = dict(SERVICES)
SRC_LABELS = dict(SERVICES, **{"app.py": "سایت"})
_PROC_START = time.time()
STATUS_STALE = 25            # ثانیه: بیشتر از این وضعیت قدیمی باشد یعنی app.py (ربات‌ها) روشن نیست
TOKEN_TTL = 12 * 3600
_MAX_BODY = 700000            # هم‌اندازه با miniapp._MAX_BODY (تکه‌های آپلود رسانه تا ~۵۲۵ کیلوبایت)
_SMALL_BODY = 20000          # بدنهٔ همهٔ درخواست‌ها به‌جز آپلود تکه‌ای رسانه

# ارسال عکس/ویدیو از پنل: مرورگر فایل را تکه‌تکه (UP_CHUNK) آپلود می‌کند تا از سقف بدنهٔ درخواست هاست رد نشود
_UP_DIR = os.path.join(_DATA_DIR, "admin_uploads")
UP_CHUNK = 384 * 1024
UP_TTL = 2 * 3600            # پوشهٔ آپلودهای نیمه‌کاره/مانده بعد از این مدت پاک می‌شود
MEDIA_MAX = {"photo": 10 * 1024 * 1024, "video": 50 * 1024 * 1024, "animation": 15 * 1024 * 1024, "voice": 15 * 1024 * 1024, "audio": 50 * 1024 * 1024}
_AUDIO_EXT = (".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".weba", ".webm")
MEDIA_EXT = {"photo": (".jpg", ".jpeg", ".png", ".webp"), "video": (".mp4", ".mov", ".m4v", ".webm", ".mkv"), "animation": (".gif",),
             "voice": _AUDIO_EXT, "audio": _AUDIO_EXT}                 # ویس و موزیک
MAX_PARTS = MEDIA_MAX["video"] // UP_CHUNK + 2
_UP_RE = re.compile(r"^[0-9a-f]{24}$")
_JOB_RE = re.compile(r"^([0-9a-f]{8})~(\d+_\d+_[0-9a-f]{6})$")

_TOKEN_RE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")        # توکن ربات تلگرام هرگز در لاگ نمایش داده نشود
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_tlock = threading.RLock()
_LOGIN_FAILS = {}            # ip -> (تعداد خطا، زمان آخرین خطا)
_last_id = [0]
_add_count = [0]


def _log(msg):
    try:
        print(_TOKEN_RE.sub("«توکن»", str(msg)), flush=True)
    except Exception:
        pass


# ═══════════════ لاگ مشترک (فایل) ═══════════════
def _level_of(line):
    low = line.lower()
    if "[bug]" in low or "traceback" in low or "⛔" in line or "crash" in low:
        return "error"
    if "[swallowed]" in low or "⚠️" in line or "warning" in low:
        return "warn"
    return "info"


class _FLock:
    """قفل بین‌پروسه‌ای روی فایل لاگ (app.py و سایت هر دو می‌نویسند)."""
    def __enter__(self):
        os.makedirs(_DATA_DIR, exist_ok=True)
        _tlock.acquire()
        self.fd = open(_LOG_LOCK_FILE, "a+")
        if fcntl:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX)
            except OSError:
                pass
        return self

    def __exit__(self, *a):
        try:
            if fcntl:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            self.fd.close()
        finally:
            _tlock.release()


def _read_lines():
    try:
        with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def add_log(src, line):
    """یک خط لاگ (از app.py یا خودِ سایت). هرگز استثنا نمی‌دهد."""
    try:
        line = _TOKEN_RE.sub("«توکن»", _ANSI_RE.sub("", str(line).rstrip()))
        if not line.strip():
            return
        with _FLock():
            _last_id[0] = max(_last_id[0] + 1, int(time.time() * 1000000))
            rec = {"id": _last_id[0], "t": int(time.time()), "src": src, "lvl": _level_of(line), "msg": line[:2000]}
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            _add_count[0] += 1
            if _add_count[0] % 200 == 0:
                try:
                    if os.path.getsize(LOG_FILE) > _LOG_TRIM_BYTES:
                        keep = _read_lines()[-LOG_MAX:]
                        tmp = LOG_FILE + f".{os.getpid()}.tmp"
                        with open(tmp, "w", encoding="utf-8") as f:
                            f.write("\n".join(keep) + "\n")
                        os.replace(tmp, LOG_FILE)
                except OSError:
                    pass
    except Exception:
        pass


def _parse_logs():
    out = []
    for ln in _read_lines()[-LOG_MAX:]:
        try:
            e = json.loads(ln)
            if isinstance(e, dict) and "id" in e:
                out.append(e)
        except Exception:
            continue
    return out


def clear_logs():
    with _FLock():
        try:
            open(LOG_FILE, "w").close()
        except OSError:
            pass


# ═══════════════ وضعیت ربات‌ها (app.py می‌نویسد، سایت می‌خواند) ═══════════════
def write_status(started, services, pid=None, stopped=False):
    """services: {script: {"status": ..., "restarts": n}}"""
    try:
        os.makedirs(_DATA_DIR, exist_ok=True)
        tmp = STATUS_FILE + f".{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"pid": pid or os.getpid(), "started": int(started), "ts": time.time(),
                       "stopped": bool(stopped), "services": services}, f, ensure_ascii=False)
        os.replace(tmp, STATUS_FILE)
    except Exception:
        pass


def read_status():
    """خروجی: dict وضعیت یا None اگر ربات‌ها (app.py) روشن نیستند."""
    try:
        with open(STATUS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("stopped") or time.time() - float(d.get("ts", 0)) > STATUS_STALE:
            return None
        return d
    except Exception:
        return None


def pop_restart_requests():
    """app.py این را صدا می‌زند؛ لیست اسکریپت‌هایی که ادمین از سایت ریستارتشان خواسته (و فایل درخواست پاک می‌شود)."""
    out = []
    for sc, _lb in SERVICES:
        p = RESTART_PREFIX + sc + ".req"
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
            out.append(sc)
    return out


# ═══════════════ ابزارهای مشترک با miniapp ═══════════════
_mini_mod = [None]


def _m():
    if _mini_mod[0] is None:
        import miniapp
        _mini_mod[0] = miniapp
    return _mini_mod[0]


def _db():
    return _m()._dbs()


def _admin_password():
    return _env.get("ADMIN_PASSWORD")


def _admin_id():
    return _env.get("ADMIN_ID")


# ═══════════════ توکن ورود (HMAC، بدون سشن) ═══════════════
def _key():
    mat = "|".join(_env.get(n) for n in ("SESSION_KEY", "ADMIN_PASSWORD", "MASTER_BOT_TOKEN", "PANEL_BOT_TOKEN"))
    if not mat.replace("|", ""):
        return None
    return hashlib.sha256(("atlas-admin|" + mat).encode("utf-8")).digest()


def _make_token():
    k = _key()
    if not k:
        return ""
    exp = int(time.time()) + TOKEN_TTL
    sig = hmac.new(k, f"v1.{exp}".encode(), hashlib.sha256).hexdigest()[:40]
    return f"v1.{exp}.{sig}"


def _check_token(t):
    try:
        k = _key()
        v, exp, sig = str(t or "").split(".")
        if not k or v != "v1" or int(exp) < time.time():
            return False
        good = hmac.new(k, f"v1.{exp}".encode(), hashlib.sha256).hexdigest()[:40]
        return hmac.compare_digest(good, sig)
    except Exception:
        return False


# ═══════════════ پاسخ‌ها ═══════════════
_STATUS_TXT = {200: "OK", 204: "No Content", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
               405: "Method Not Allowed", 409: "Conflict", 429: "Too Many Requests", 500: "Internal Server Error",
               503: "Service Unavailable"}
_NO_STORE = {"Cache-Control": "no-store"}


def _resp(code, body, ctype, extra=None):
    h = {"Content-Type": ctype, "Content-Length": str(len(body)), "X-Content-Type-Options": "nosniff",
         "Access-Control-Allow-Origin": "*"}   # احراز هویت با توکن امضاشده است، نه کوکی
    h.update(extra or {})
    return code, h, body


def _jresp(code, obj):
    return _resp(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", _NO_STORE)


def _err(code, text):
    return _jresp(code, {"ok": False, "error": text})


def _body(raw, limit=_SMALL_BODY):
    try:
        if len(raw) > limit:
            return {}
        d = json.loads(raw or b"{}")
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# ═══════════════ ورود ═══════════════
def _h_login(body, ip):
    init = str(body.get("initData", "") or "")
    pw = str(body.get("password", "") or "")
    if not _key():
        return _err(503, "هیچ توکن ربات/رمزی روی سرور تنظیم نشده؛ ADMIN_PASSWORD یا توکن ربات‌ها را در .env بگذار.")
    if init:
        user, why = _m()._auth(init)
        if not user:
            return _err(401, "امضای تلگرام معتبر نیست (" + str(why) + ").")
        if not _admin_id() or str(user.get("id")) != str(_admin_id()):
            return _err(403, "این حساب تلگرام ادمین نیست.")
        return _jresp(200, {"ok": True, "token": _make_token(), "via": "telegram"})
    ap = _admin_password()
    if not ap:
        return _err(503, "رمز ورود تنظیم نشده؛ متغیر ADMIN_PASSWORD را در تنظیمات سرور بگذار (یا از داخل تلگرام وارد شو).")
    fails, last = _LOGIN_FAILS.get(ip, (0, 0))
    if fails >= 5 and time.time() - last < 300:
        return _err(429, "تلاش بیش از حد؛ ۵ دقیقه بعد دوباره امتحان کن.")
    if hmac.compare_digest(pw.encode("utf-8"), ap.encode("utf-8")):   # رمز فقط روی سرور (ADMIN_PASSWORD) است، نه داخل HTML
        _LOGIN_FAILS.pop(ip, None)
        return _jresp(200, {"ok": True, "token": _make_token(), "via": "password"})
    _LOGIN_FAILS[ip] = (fails + 1 if time.time() - last < 300 else 1, time.time())
    return _err(401, "رمز اشتباه است.")


# ═══════════════ کاربران ═══════════════
def _user_ids(db):
    return sorted((k for k in db if k not in ("config", "reseller_market") and str(k).isdigit()), key=int)


def _blocked_ids(db):
    return {str(x) for x in (db.get("config", {}) or {}).get("blocked_users", [])}


def _user_public(uid, d, blocked):
    bal = d.get("mah_balance", 0)
    return {
        "id": uid, "name": d.get("first_name") or "نامشخص", "username": d.get("username") or "",
        "phone": d.get("phone") or "", "status": d.get("status") or "inactive",
        "balance": bal if isinstance(bal, (int, float)) else 0,
        "join_date": d.get("join_date") or "", "blocked": uid in blocked,
        "active_modules": d.get("active_modules") or [], "has_full_package": bool(d.get("has_full_package")),
    }


def _h_users(body):
    """لیست کاربران (فقط فیلدهای ایمن؛ سشن و اطلاعات حساس هرگز برگردانده نمی‌شود)."""
    dbm = _db()
    if not dbm:
        return _err(500, "دیتابیس در دسترس نیست.")
    q = str(body.get("q", "") or "").strip().lower()
    db = dbm.load_db()
    out = []
    for uid in _user_ids(db):
        d = db.get(uid) or {}
        name, uname, phone = str(d.get("first_name") or ""), str(d.get("username") or ""), str(d.get("phone") or "")
        if q and q not in name.lower() and q not in uname.lower() and q not in phone and q not in uid:
            continue
        out.append({"id": uid, "name": name or "نامشخص", "username": uname, "status": d.get("status") or "inactive"})
    out.sort(key=lambda u: (u["name"].lower(), u["id"]))
    return _jresp(200, {"total": len(out), "users": out[:200]})


def _h_user(uid):
    dbm = _db()
    db = dbm.load_db()
    d = db.get(uid)
    if not d:
        return _err(404, "کاربر پیدا نشد.")
    return _jresp(200, _user_public(uid, d, _blocked_ids(db)))


def _h_balance(uid, body):
    """شارژ یا کسر موجودی (مثبت = شارژ، منفی = کسر؛ موجودی هیچ‌وقت منفی نمی‌شود)."""
    try:
        amount = int(body.get("amount", 0))
    except (TypeError, ValueError):
        return _err(400, "مقدار نامعتبر است.")
    if amount == 0 or abs(amount) > 10 ** 9:
        return _err(400, "مقدار باید بین ۱ و ۱,۰۰۰,۰۰۰,۰۰۰ باشد.")
    dbm = _db()
    db = dbm.load_db()
    d = db.get(uid)
    if not d:
        return _err(404, "کاربر پیدا نشد.")
    d["mah_balance"] = max(0, int(d.get("mah_balance", 0) or 0) + amount)
    dbm.save_db(db)
    add_log("app.py", f"[SITE] 💳 موجودی کاربر {uid} از پنل {'+' if amount > 0 else ''}{amount} شد.")
    return _jresp(200, _user_public(uid, d, _blocked_ids(db)))


def _h_block(uid):
    """بلاک/انبلاک کاربر (بلاک یعنی سلفش دیگر روشن نمی‌شود)."""
    if _admin_id() and uid == str(_admin_id()):
        return _err(400, "نمی‌توانی ادمین را بلاک کنی.")
    dbm = _db()
    db = dbm.load_db()
    if uid not in db:
        return _err(404, "کاربر پیدا نشد.")
    blocked = list(_blocked_ids(db))
    if uid in blocked:
        blocked.remove(uid)
    else:
        blocked.append(uid)
    db.setdefault("config", {})["blocked_users"] = blocked
    dbm.save_db(db)
    dbm.signal_core()
    add_log("app.py", f"[SITE] 🚫 وضعیت بلاک کاربر {uid} از پنل تغییر کرد.")
    return _jresp(200, _user_public(uid, db[uid], set(blocked)))


def _h_user_status(uid, body):
    """روشن/خاموش کردن اجباری سلف کاربر از طریق پنل."""
    action = body.get("action")
    if action not in ("activate", "pause"):
        return _err(400, "درخواست نامعتبر است.")
    dbm = _db()
    db = dbm.load_db()
    d = db.get(uid)
    if not d:
        return _err(404, "کاربر پیدا نشد.")
    if action == "pause":
        d["status"] = "paused"
        d["paused_at"] = int(time.time())
    else:
        if not d.get("session"):
            return _err(400, "این کاربر نشست فعالی ندارد؛ باید خودش دوباره وارد شود.")
        if int(d.get("mah_balance", 0) or 0) <= 0:
            return _err(400, "موجودی کاربر کافی نیست.")
        d["status"] = "active"
        d["last_drain_time"] = int(time.time())
    dbm.save_db(db)
    dbm.signal_core()
    return _jresp(200, _user_public(uid, d, _blocked_ids(db)))


def _ipc_put(uid, job):
    """درخواست را در صف فایلی ipc_queue می‌گذارد (بدون انتظار). خروجی: (req, نام فایل صف, خطا)."""
    ipc = os.path.join(_BASE_DIR, "ipc_queue")
    os.makedirs(ipc, exist_ok=True)
    req = os.urandom(4).hex()
    job = dict(job, req=req)
    fn = f"{uid}_{int(time.time() * 1000)}_{os.urandom(3).hex()}"
    try:
        with open(os.path.join(ipc, fn + ".tmp"), "w", encoding="utf-8") as f:
            json.dump(job, f)
        os.replace(os.path.join(ipc, fn + ".tmp"), os.path.join(ipc, fn + ".json"))
    except OSError as e:
        return None, None, type(e).__name__
    return req, fn, ""


def _ipc_call(uid, job, timeout=45):
    """درخواست به سلفِ در حال اجرای همان کاربر (core_bot) از طریق صف فایلی ipc_queue و انتظار برای جواب. خروجی: (dict, خطا)."""
    ipc = os.path.join(_BASE_DIR, "ipc_queue")
    req, fn, e = _ipc_put(uid, job)
    if req is None:
        return None, e
    res_fp = os.path.join(ipc, f"res_{req}.json")
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.4)
        if os.path.exists(res_fp):
            try:
                with open(res_fp, "r", encoding="utf-8") as f:
                    res = json.load(f)
            except Exception:
                continue
            try:
                os.remove(res_fp)
            except OSError:
                pass
            return res, ""
    try:
        os.remove(os.path.join(ipc, fn + ".json"))
    except OSError:
        pass
    return None, "timeout"


_NO_SELF = "جواب نیامد؛ مطمئن شو ربات‌ها (python3 app.py) اجرا هستند. (روشن بودن سلف کاربر لازم نیست.)"


def _h_chats(uid, body=None):
    """چت‌های اکانت تلگرامی کاربر، صفحه‌ای (پیش‌فرض ۱۰ تا ۱۰ تا) از طریق core_bot. فقط وقتی ادمین «ورود به تلگرام» را بزند صدا زده می‌شود."""
    body = body or {}
    try:
        off = max(0, int(body.get("offset", 0) or 0)); lim = min(max(1, int(body.get("limit", 10) or 10)), 50); fid = max(0, int(body.get("folder", 0) or 0))
    except (TypeError, ValueError):
        return _err(400, "ورودی نامعتبر است.")
    res, e = _ipc_call(uid, {"type": "list_chats", "offset": off, "limit": lim, "folder": fid}, timeout=90 if fid else 40)
    if res is None:
        return _err(504, _NO_SELF)
    if res.get("error"):
        return _err(502, "این کاربر نشست فعالی ندارد؛ باید دوباره وارد شود." if res["error"] == "NoSession" else "خواندن چت‌ها از تلگرام ناموفق بود (" + str(res["error"]) + ").")
    return _jresp(200, {"ok": True, "chats": res.get("chats", []), "more": bool(res.get("more")), "folders": res.get("folders") or []})


_PHOTO_CACHE = {}            # (uid, chat) -> (زمان، mime، داده‌ی base64؛ خالی = بدون عکس)
_PHOTO_LOCK = threading.Lock()
_PHOTO_TTL, _PHOTO_NEG_TTL, _PHOTO_MAX = 6 * 3600, 1800, 2000
_PHOTO_DEAD = {}             # uid -> تا چه زمانی core_bot جواب «chat_photo» نمی‌دهد (برای جلوگیری از انتظارهای طولانی)


def _h_chatphoto(uid, body):
    """عکس پروفایل یک چت (پیوی/گروه/کانال/ربات) از اکانت کاربر، کوچک و به‌صورت base64 (از طریق core_bot)، با کش."""
    try:
        chat = int(body.get("chat"))
    except (TypeError, ValueError):
        return _err(400, "چت نامعتبر است.")
    key, now = (uid, chat), time.time()
    with _PHOTO_LOCK:
        hit = _PHOTO_CACHE.get(key)
    if hit and now - hit[0] < (_PHOTO_TTL if hit[2] else _PHOTO_NEG_TTL):
        return _jresp(200, {"ok": True, "mime": hit[1], "data": hit[2]})
    if _PHOTO_DEAD.get(uid, 0) > now:
        return _err(504, _NO_SELF)
    res, e = _ipc_call(uid, {"type": "chat_photo", "chat": chat}, timeout=25)
    if res is None:
        _PHOTO_DEAD[uid] = time.time() + 300
        return _err(504, _NO_SELF)
    _PHOTO_DEAD.pop(uid, None)
    err = res.get("error") or ""
    if err and err != "no_photo":
        return _err(502, "خواندن عکس پروفایل ناموفق بود (" + str(err) + ").")
    mime, data = res.get("mime", "") or "image/jpeg", (res.get("data", "") if not err else "")
    with _PHOTO_LOCK:
        if len(_PHOTO_CACHE) >= _PHOTO_MAX:
            for k in sorted(_PHOTO_CACHE, key=lambda k: _PHOTO_CACHE[k][0])[:_PHOTO_MAX // 4]:
                _PHOTO_CACHE.pop(k, None)
        _PHOTO_CACHE[key] = (time.time(), mime, data)
    return _jresp(200, {"ok": True, "mime": mime, "data": data})


def _h_messages(uid, body):
    """آخرین پیام‌های یک چت از اکانت کاربر (فقط خواندن)."""
    try:
        chat = int(body.get("chat"))
        limit = max(1, min(int(body.get("limit", 40)), 100))
    except (TypeError, ValueError):
        return _err(400, "چت نامعتبر است.")
    res, e = _ipc_call(uid, {"type": "chat_history", "chat": chat, "limit": limit})
    if res is None:
        return _err(504, _NO_SELF)
    if res.get("error"):
        return _err(502, "خواندن پیام‌ها از تلگرام ناموفق بود (" + str(res["error"]) + ").")
    return _jresp(200, {"ok": True, "messages": res.get("messages", [])})


def _h_delmsg(uid, body):
    """حذف یک پیام از چتِ اکانت کاربر (از طریق core_bot)."""
    try:
        chat, msg = int(body.get("chat")), int(body.get("msg"))
    except (TypeError, ValueError):
        return _err(400, "پیام نامعتبر است.")
    res, e = _ipc_call(uid, {"type": "delete_msg", "chat": chat, "msg": msg})
    if res is None:
        return _err(504, _NO_SELF)
    if not res.get("ok"):
        add_log("app.py", f"[SITE] ⚠️ حذف پیام از پنل برای {uid} ناموفق: {res.get('error')}")
        return _err(502, "حذف ناموفق بود (" + str(res.get("error")) + ").")
    add_log("app.py", f"[SITE] 🗑 پیام {msg} از چت {chat} اکانت {uid} از پنل حذف شد.")
    return _jresp(200, {"ok": True})


_ACT_ERR = {"MessageNotModified": "متن جدید با متن قبلی یکسان است.", "MessageAuthorRequired": "فقط پیام‌های خودِ اکانت قابل ویرایش است.",
            "MessageEditTimeExpired": "زمان ویرایش این پیام گذشته است.", "ChatAdminRequired": "برای این کار اکانت باید ادمین چت باشد.",
            "ReactionInvalid": "این ریاکشن در این چت مجاز نیست.", "MessageIdInvalid": "پیام پیدا نشد (شاید حذف شده).",
            "ChatForwardsRestricted": "فوروارد در این چت ممنوع است.", "ChatWriteForbidden": "اکانت اجازهٔ ارسال در چت مقصد را ندارد.",
            "FloodWait": "تلگرام موقتاً محدود کرده؛ چند دقیقه بعد دوباره امتحان کن.", "empty": "متن خالی است."}
_ACT_LBL = {"edit": "ویرایش", "forward": "فوروارد", "pin": "پین", "unpin": "برداشتن پین", "react": "ریاکشن"}


_CA_LBL = {"search": "جست‌وجو", "info": "اطلاعات چت",
           "block": "بلاک", "unblock": "آنبلاک", "leave": "ترک چت", "join": "عضویت", "poll": "ارسال نظرسنجی"}
_CA_ERR = {"UserAlreadyParticipant": "اکانت از قبل عضو این چت است.", "InviteHashExpired": "لینک دعوت منقضی شده است.", "InviteHashInvalid": "لینک دعوت نامعتبر است.",
           "UsernameNotOccupied": "چنین یوزرنیمی وجود ندارد.", "UsernameInvalid": "یوزرنیم نامعتبر است.", "ChannelsTooMuch": "اکانت در تعداد زیادی کانال/گروه عضو است.",
           "InviteRequestSent": "درخواست عضویت ارسال شد؛ منتظر تأیید ادمین بماند.", "ChatAdminRequired": "برای ارسال نظرسنجی/این کار باید ادمین بود.",
           "ChatWriteForbidden": "اکانت اجازهٔ ارسال در این چت را ندارد.", "bad_poll": "نظرسنجی باید حداقل ۲ گزینه داشته باشد.",
           "FloodWait": "تلگرام موقتاً محدود کرده؛ چند دقیقه بعد دوباره امتحان کن.", "UserIdInvalid": "این گزینه فقط برای چت خصوصی/ربات است.",
           "PeerIdInvalid": "چت پیدا نشد."}


def _h_chatact(uid, body):
    """عملیات سطح چت: جست‌وجو، آرشیو، اطلاعات، بلاک، ترک/عضویت، نظرسنجی (از طریق core_bot)."""
    act = str(body.get("action", ""))
    if act not in _CA_LBL:
        return _err(400, "عملیات نامعتبر است.")
    job = {"type": "chat_action", "action": act}
    try:
        if act == "join":
            t = str(body.get("chat", "") or "").strip()
            if not t or len(t) > 200 or not re.match(r"^(https?://)?(t\.me/|telegram\.me/)?[+@\w/\-]+$", t):
                return _err(400, "لینک یا یوزرنیم نامعتبر است.")
            job["chat"] = t
        else:
            job["chat"] = int(body.get("chat"))
        if act == "search":
            job["q"] = str(body.get("q", "") or "").strip()[:100]
            if not job["q"]:
                return _err(400, "عبارت جست‌وجو خالی است.")
        elif act == "poll":
            q = str(body.get("question", "") or "").strip()
            opts = [str(x).strip() for x in (body.get("options") or []) if str(x).strip()]
            if not q or len(q) > 255 or len(opts) < 2 or len(opts) > 10 or any(len(x) > 100 for x in opts):
                return _err(400, "سؤال (حداکثر ۲۵۵ حرف) و ۲ تا ۱۰ گزینه (هرکدام حداکثر ۱۰۰ حرف) لازم است.")
            job.update({"question": q, "options": opts, "anon": bool(body.get("anon", True)), "multi": bool(body.get("multi", False))})
    except (TypeError, ValueError):
        return _err(400, "ورودی نامعتبر است.")
    res, e = _ipc_call(uid, job, timeout=60)
    if res is None:
        return _err(504, _NO_SELF)
    if not res.get("ok"):
        add_log("app.py", f"[SITE] ⚠️ {_CA_LBL[act]} از پنل برای {uid} ناموفق: {res.get('error')}")
        return _err(502, _CA_ERR.get(res.get("error"), "انجام نشد (" + str(res.get("error")) + ")."))
    add_log("app.py", f"[SITE] ✅ {_CA_LBL[act]} برای اکانت {uid} از پنل انجام شد.")
    out = {"ok": True}
    out.update(res.get("data") or {})
    return _jresp(200, out)


def _h_msgact(uid, body):
    """ویرایش / فوروارد / پین / آن‌پین / ریاکشن روی پیام (از طریق core_bot)."""
    act = str(body.get("action", ""))
    if act not in _ACT_LBL:
        return _err(400, "عملیات نامعتبر است.")
    try:
        chat, msg = int(body.get("chat")), int(body.get("msg"))
        job = {"type": "msg_action", "action": act, "chat": chat, "msg": msg}
        if act == "forward":
            job["to"] = int(body.get("to"))
        elif act == "edit":
            text = str(body.get("text", "") or "")
            if not text.strip():
                return _err(400, "متن خالی است.")
            if len(text) > 4096:
                return _err(400, "متن بیش از ۴۰۹۶ حرف است.")
            n16, ents = len(text.encode("utf-16-le")) // 2, []
            for x in (body.get("ents") or [])[:100]:
                o, l, ce = int(x[0]), int(x[1]), str(x[2])
                if o < 0 or l <= 0 or l > 16 or o + l > n16 or not _ID_RE.match(ce):
                    raise ValueError
                ents.append([o, l, ce])
            job["text"], job["ents"] = text, ents
        elif act == "react":
            em = str(body.get("emoji", "") or "")
            if len(em) > 16:
                return _err(400, "ایموجی نامعتبر است.")
            job["emoji"] = em
    except (TypeError, ValueError, IndexError):
        return _err(400, "ورودی نامعتبر است.")
    res, e = _ipc_call(uid, job, timeout=60)
    if res is None:
        return _err(504, _NO_SELF)
    if not res.get("ok"):
        add_log("app.py", f"[SITE] ⚠️ {_ACT_LBL[act]} از پنل برای {uid} ناموفق: {res.get('error')}")
        return _err(502, _ACT_ERR.get(res.get("error"), "انجام نشد (" + str(res.get("error")) + ")."))
    add_log("app.py", f"[SITE] ✅ {_ACT_LBL[act]} پیام {msg} در چت {chat} اکانت {uid} از پنل انجام شد.")
    return _jresp(200, {"ok": True})


def _h_send(uid, body):
    """ارسال پیام متنی از اکانت کاربر به یک چت (از طریق core_bot)."""
    try:
        chat = int(body.get("chat"))
    except (TypeError, ValueError):
        return _err(400, "چت نامعتبر است.")
    text = str(body.get("text", "") or "")
    if not text.strip():
        return _err(400, "متن خالی است.")
    if len(text) > 4096:
        return _err(400, "متن بیش از ۴۰۹۶ حرف است.")
    ents, n16 = [], len(text.encode("utf-16-le")) // 2
    try:
        for x in (body.get("ents") or [])[:100]:       # ایموجی پریمیوم: [offset, length, custom_emoji_id] (واحد UTF-16)
            o, l, ce = int(x[0]), int(x[1]), str(x[2])
            if o < 0 or l <= 0 or l > 16 or o + l > n16 or not _ID_RE.match(ce):
                raise ValueError
            ents.append([o, l, ce])
    except (TypeError, ValueError, IndexError):
        return _err(400, "ایموجی پریمیوم نامعتبر است.")
    try:
        reply = max(0, int(body.get("reply", 0) or 0))
    except (TypeError, ValueError):
        reply = 0
    res, e = _ipc_call(uid, {"type": "send_text", "chat": chat, "text": text, "ents": ents, "reply": reply})
    if res is None:
        return _err(504, _NO_SELF)
    if not res.get("ok"):
        add_log("app.py", f"[SITE] ⚠️ ارسال پیام از پنل برای {uid} ناموفق: {res.get('error')}")
        return _err(502, "ارسال ناموفق بود (" + str(res.get("error")) + ").")
    add_log("app.py", f"[SITE] ✉️ پیام متنی از طرف اکانت {uid} به چت {chat} از پنل ارسال شد." + (f" ({len(ents)} ایموجی پریمیوم)" if ents else ""))
    return _jresp(200, {"ok": True})


_MEDIA_ERR = {"too_big": "فایل بزرگ‌تر از ۱۵ مگابایت است.", "animated_sticker": "استیکر متحرک (tgs) در مرورگر قابل نمایش نیست.",
              "no_media": "این پیام رسانه‌ای ندارد."}


def _h_media(uid, body):
    """دانلود یک رسانه‌ی پیام (عکس/ویدیو/گیف/استیکر/ویس/موزیک) به‌صورت base64 (از طریق core_bot)."""
    try:
        chat, msg = int(body.get("chat")), int(body.get("msg"))
    except (TypeError, ValueError):
        return _err(400, "پیام نامعتبر است.")
    res, e = _ipc_call(uid, {"type": "get_media", "chat": chat, "msg": msg}, timeout=60)
    if res is None:
        return _err(504, _NO_SELF)
    if res.get("error"):
        return _err(502, _MEDIA_ERR.get(res["error"], "دانلود ناموفق بود (" + str(res["error"]) + ")."))
    return _jresp(200, {"ok": True, "mime": res.get("mime", ""), "data": res.get("data", "")})


# ───── ارسال عکس/ویدیو از اکانت کاربر ─────
_SEND_ERR = {"expired": "سلف این کاربر به‌موقع جواب نداد؛ ارسال لغو شد. وضعیتش را «فعال» کن و دوباره بفرست.",
             "bad_file": "فایل آپلودشده پیدا نشد؛ دوباره بفرست.", "bad_kind": "نوع فایل نامعتبر است.",
             "FloodWait": "تلگرام موقتاً محدود کرده؛ چند دقیقه بعد دوباره امتحان کن.",
             "SlowmodeWait": "این چت حالت آهسته (Slow mode) دارد؛ کمی بعد دوباره بفرست.",
             "ChatWriteForbidden": "اکانت اجازهٔ ارسال پیام در این چت را ندارد.",
             "ChatSendPhotosForbidden": "ارسال عکس در این چت ممنوع است.", "ChatSendVideosForbidden": "ارسال ویدیو در این چت ممنوع است.",
             "ChatSendMediaForbidden": "ارسال رسانه در این چت ممنوع است.", "UserBannedInChannel": "اکانت در این چت محدود شده است.",
             "MediaEmpty": "فایل برای تلگرام معتبر نیست.", "StickersetInvalid": "مجموعهٔ استیکر/ایموجی پیدا نشد.", "ChatSendStickersForbidden": "ارسال استیکر در این چت ممنوع است.", "ChatSendGifsForbidden": "ارسال گیف در این چت ممنوع است.", "PhotoInvalidDimensions": "ابعاد عکس برای تلگرام مجاز نیست.",
             "ChatSendVoicesForbidden": "ارسال ویس در این چت ممنوع است.", "ChatSendAudiosForbidden": "ارسال موزیک در این چت ممنوع است.",
             "VoiceMessagesForbidden": "این کاربر دریافت پیام صوتی را در تنظیمات حریم خصوصی‌اش بسته است.", "AudioTitleEmpty": "عنوان موزیک نامعتبر است.",
             "AudioContentUrlEmpty": "فایل صوتی برای تلگرام معتبر نیست.", "bad_audio": "فایل صوتی خراب است یا قابل خواندن نیست."}


def _up_cleanup():
    """پوشه‌های آپلود قدیمی (کنسل‌شده/نیمه‌کاره) را پاک می‌کند."""
    try:
        now = time.time()
        for n in os.listdir(_UP_DIR):
            p = os.path.join(_UP_DIR, n)
            try:
                if now - os.path.getmtime(p) > UP_TTL:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
    except OSError:
        pass


def _up_dir(uid, up, create=False):
    """پوشهٔ آپلودِ این کاربر؛ اگر مال کاربر دیگری باشد None."""
    if not _UP_RE.match(up or ""):
        return None
    d = os.path.join(_UP_DIR, up)
    meta = os.path.join(d, "meta.json")
    if create:
        os.makedirs(d, exist_ok=True)
        if not os.path.exists(meta):
            with open(meta, "w", encoding="utf-8") as f:
                json.dump({"uid": str(uid), "t": time.time()}, f)
    try:
        with open(meta, "r", encoding="utf-8") as f:
            return d if str(json.load(f).get("uid")) == str(uid) else None
    except Exception:
        return None


def _sniff_ok(kind, h):
    """بررسی سادهٔ سرآیند فایل (که واقعاً عکس/ویدیو باشد، نه فایل دلخواه)."""
    if kind == "animation":
        return h[:4] == b"GIF8"
    if kind in ("voice", "audio"):
        return (h[:3] == b"ID3" or (h[0:1] == b"\xff" and (h[1] & 0xE0) == 0xE0) or h[:4] == b"OggS" or h[:4] == b"fLaC"
                or (h[:4] == b"RIFF" and h[8:12] == b"WAVE") or h[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide", b"skip")
                or h[:4] == b"\x1aE\xdf\xa3" or h[:4] == b"#!AM")
    if kind == "photo":
        return h[:3] == b"\xff\xd8\xff" or h[:8] == b"\x89PNG\r\n\x1a\n" or (h[:4] == b"RIFF" and h[8:12] == b"WEBP")
    return h[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide", b"skip") or h[:4] == b"\x1aE\xdf\xa3"


def _h_upload(uid, body):
    """دریافت یک تکه از فایل عکس/ویدیو (base64) و ذخیره در data/admin_uploads/<شناسه>/."""
    try:
        i, n = int(body.get("i")), int(body.get("n"))
    except (TypeError, ValueError):
        return _err(400, "تکهٔ نامعتبر.")
    if not (0 <= i < n <= MAX_PARTS):
        return _err(400, "تعداد تکه‌ها نامعتبر است (فایل بیش از حد بزرگ است).")
    try:
        data = base64.b64decode(str(body.get("data", "") or ""), validate=True)
    except Exception:
        return _err(400, "دادهٔ تکه نامعتبر است.")
    if not data or len(data) > UP_CHUNK:
        return _err(400, "اندازهٔ تکه نامعتبر است.")
    up = str(body.get("up", "") or "")
    if i == 0 and _UP_RE.match(up) and not os.path.isdir(os.path.join(_UP_DIR, up)):
        _up_cleanup()
    d = _up_dir(uid, up, create=True)
    if not d:
        return _err(403, "شناسهٔ آپلود نامعتبر است.")
    fp = os.path.join(d, f"{i}.part")
    try:
        with open(fp + ".tmp", "wb") as f:
            f.write(data)
        os.replace(fp + ".tmp", fp)
    except OSError as e:
        return _err(500, "ذخیرهٔ فایل روی سرور ناموفق بود (" + type(e).__name__ + ").")
    return _jresp(200, {"ok": True})


def _h_send_media(uid, body):
    """وقتی همهٔ تکه‌ها آپلود شد: فایل را سر هم می‌کند و برای ارسال به سلف (core_bot) می‌سپارد. جواب فوری است؛ نتیجه با mediajob پیگیری می‌شود."""
    try:
        chat, n = int(body.get("chat")), int(body.get("n"))
    except (TypeError, ValueError):
        return _err(400, "چت نامعتبر است.")
    kind = str(body.get("kind", "") or "")
    if kind not in MEDIA_MAX or not (1 <= n <= MAX_PARTS):
        return _err(400, "نوع یا اندازهٔ فایل نامعتبر است.")
    caption = str(body.get("caption", "") or "")
    if len(caption) > 1024:
        return _err(400, "کپشن بیش از ۱۰۲۴ حرف است.")
    title = str(body.get("title", "") or "").strip()[:128]
    performer = str(body.get("performer", "") or "").strip()[:128]
    ext = os.path.splitext(str(body.get("name", "") or "").lower())[1]
    if ext not in MEDIA_EXT[kind]:
        return _err(400, "فرمت فایل پشتیبانی نمی‌شود (" + "، ".join(MEDIA_EXT[kind]) + ").")
    d = _up_dir(uid, str(body.get("up", "") or ""))
    if not d:
        return _err(403, "شناسهٔ آپلود نامعتبر است.")

    def _dim(k, mx):
        try:
            return max(0, min(int(float(body.get(k) or 0)), mx))
        except (TypeError, ValueError):
            return 0
    out, size = os.path.join(d, "file" + ext), 0
    try:
        with open(out, "wb") as fo:
            for k in range(n):
                with open(os.path.join(d, f"{k}.part"), "rb") as fi:
                    chunk = fi.read()
                size += len(chunk)
                if size > MEDIA_MAX[kind]:
                    raise OverflowError
                fo.write(chunk)
    except OverflowError:
        shutil.rmtree(d, ignore_errors=True)
        return _err(400, "حجم فایل بیشتر از حد مجاز است (عکس ۱۰، گیف ۱۵، ویس ۱۵، موزیک ۵۰ و ویدیو ۵۰ مگابایت).")
    except OSError:
        shutil.rmtree(d, ignore_errors=True)
        return _err(400, "آپلود ناقص بود؛ دوباره بفرست.")
    for k in range(n):
        try:
            os.remove(os.path.join(d, f"{k}.part"))
        except OSError:
            pass
    with open(out, "rb") as f:
        head = f.read(16)
    if size < 64 or not _sniff_ok(kind, head):
        shutil.rmtree(d, ignore_errors=True)
        return _err(400, "محتوای فایل با نوع انتخاب‌شده (" + {"photo": "عکس", "video": "ویدیو", "animation": "گیف", "voice": "ویس", "audio": "موزیک"}[kind] + ") نمی‌خواند.")
    job = {"type": "send_media", "chat": chat, "path": out, "kind": kind, "caption": caption, "exp": time.time() + 600,
           "width": _dim("width", 20000), "height": _dim("height", 20000), "duration": _dim("duration", 86400),
           "title": title, "performer": performer}
    req, fn, e = _ipc_put(uid, job)
    if req is None:
        shutil.rmtree(d, ignore_errors=True)
        return _err(500, "ثبت درخواست ارسال ناموفق بود (" + str(e) + ").")
    return _jresp(200, {"ok": True, "job": req + "~" + fn})


def _h_media_job(uid, body):
    """پیگیری ارسال رسانه: done=False و queued=True یعنی سلف هنوز درخواست را برنداشته؛ با cancel=True از صف برداشته می‌شود."""
    m = _JOB_RE.match(str(body.get("job", "") or ""))
    if not m or not m.group(2).startswith(f"{uid}_"):
        return _err(400, "شناسهٔ پیگیری نامعتبر است.")
    req, fn = m.groups()
    ipc = os.path.join(_BASE_DIR, "ipc_queue")
    job_fp, res_fp = os.path.join(ipc, fn + ".json"), os.path.join(ipc, f"res_{req}.json")
    if body.get("cancel"):
        try:
            os.remove(job_fp)
            return _jresp(200, {"ok": True, "cancelled": True})
        except OSError:
            return _jresp(200, {"ok": True, "cancelled": False})
    if os.path.exists(res_fp):
        try:
            with open(res_fp, "r", encoding="utf-8") as f:
                res = json.load(f)
        except Exception:
            return _jresp(200, {"ok": True, "done": False, "queued": False})
        try:
            os.remove(res_fp)
        except OSError:
            pass
        if not res.get("ok"):
            e = str(res.get("error"))
            add_log("app.py", f"[SITE] ⚠️ ارسال رسانه از پنل برای {uid} ناموفق: {e}")
            return _err(502, _SEND_ERR.get(e, "ارسال ناموفق بود (" + e + ")."))
        add_log("app.py", f"[SITE] 🖼 عکس/ویدیو/گیف/ویس/موزیک از طرف اکانت {uid} از پنل ارسال شد.")
        return _jresp(200, {"ok": True, "done": True})
    return _jresp(200, {"ok": True, "done": False, "queued": os.path.exists(job_fp)})


# ───── ایموجی پریمیوم / استیکر / گیف ─────
_ID_RE = re.compile(r"^\d{1,20}$")
_FID_RE = re.compile(r"^[A-Za-z0-9_-]{10,500}$")
_SHORT_RE = re.compile(r"^[A-Za-z0-9_]{3,64}$")
_TG_KINDS = ("tgs", "webm", "webp", "mp4", "gif")
_CACHE_DIR = os.path.join(_DATA_DIR, "tg_cache")      # فایل ایموجی/استیکر/گیف‌های دانلودشده (کلید = آیدی سند تلگرام)
_cache_n = [0]


def _cache_get(key):
    try:
        with open(os.path.join(_CACHE_DIR, key + ".json"), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if d.get("mime") and d.get("data") else None
    except Exception:
        return None


def _cache_put(key, item):
    try:
        os.makedirs(_CACHE_DIR, exist_ok=True)
        fp = os.path.join(_CACHE_DIR, key + ".json")
        with open(fp + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"mime": item["mime"], "data": item["data"]}, f)
        os.replace(fp + ".tmp", fp)
        _cache_n[0] += 1
        if _cache_n[0] % 200 == 0:                    # کش بی‌نهایت بزرگ نشود: بیش از ۴۰۰۰ فایل → قدیمی‌ترین ۱۰۰۰ تا پاک
            names = sorted(os.listdir(_CACHE_DIR), key=lambda n: os.path.getmtime(os.path.join(_CACHE_DIR, n)))
            if len(names) > 4000:
                for n in names[:1000]:
                    try:
                        os.remove(os.path.join(_CACHE_DIR, n))
                    except OSError:
                        pass
    except OSError:
        pass


def _tg_ipc(uid, job, timeout=30):
    """(جواب, پاسخ خطا) — پاسخ خطا آماده برگرداندن است؛ اگر None بود یعنی موفق."""
    res, e = _ipc_call(uid, job, timeout=timeout)
    if res is None:
        return None, _err(504, _NO_SELF)
    if res.get("error"):
        return None, _err(502, _SEND_ERR.get(str(res["error"]), "تلگرام خطا داد (" + str(res["error"]) + ")."))
    return res, None


def _h_emoji(uid, body):
    """فایل ایموجی‌های پریمیوم (با کش روی دیسک) برای نمایش شکل اصلی‌شان در پیام‌ها."""
    ids = [str(x) for x in (body.get("ids") or []) if _ID_RE.match(str(x))][:30]
    items, miss = {}, []
    for i in dict.fromkeys(ids):
        c = _cache_get(i)
        if c:
            items[i] = c
        else:
            miss.append(i)
    if miss:
        res, er = _tg_ipc(uid, {"type": "emoji_files", "ids": miss}, timeout=40)
        if er is not None and not items:
            return er
        for k, v in ((res or {}).get("items") or {}).items():
            if _ID_RE.match(str(k)) and isinstance(v, dict) and v.get("mime") and v.get("data"):
                _cache_put(str(k), v)
                items[str(k)] = {"mime": v["mime"], "data": v["data"]}
    return _jresp(200, {"ok": True, "items": items})


def _h_tgsets(uid, body):
    kind = "emoji" if body.get("kind") == "emoji" else "sticker"
    res, er = _tg_ipc(uid, {"type": "tg_sets", "kind": kind})
    if er is not None:
        return er
    out = {"ok": True, "sets": res.get("sets", [])}
    if "premium" in res:
        out["premium"] = bool(res["premium"])
    return _jresp(200, out)


def _h_tgset(uid, body):
    name = str(body.get("name", "") or "")
    job = {"type": "tg_set", "name": name if name in ("recent", "faved", "gifs") else ""}
    if not job["name"]:
        sid, ah = str(body.get("id", "") or ""), str(body.get("ah", "") or "0")
        short = re.sub(r"[?#].*$", "", re.sub(r"^.*/(?:addstickers|addemoji)/", "", str(body.get("short", "") or "").strip()))
        if _ID_RE.match(sid) and _ID_RE.match(ah):
            job.update(id=sid, ah=ah)
        elif _SHORT_RE.match(short):
            job.update(short=short)
        else:
            return _err(400, "اسم مجموعه نامعتبر است (فقط حروف انگلیسی، عدد و _ یا لینک t.me/addstickers/…).")
    res, er = _tg_ipc(uid, job, timeout=40)
    if er is not None:
        return er
    return _jresp(200, {"ok": True, "items": res.get("items", []), "set": res.get("set")})


def _h_tgfiles(uid, body):
    """پیش‌نمایش استیکر/گیف‌ها (با کش)."""
    want, items, miss = [], {}, []
    for it in (body.get("items") or [])[:16]:
        try:
            key, fid, kind = str(it["key"]), str(it["fid"]), str(it["kind"])
        except (TypeError, KeyError):
            continue
        if _ID_RE.match(key) and _FID_RE.match(fid) and kind in _TG_KINDS:
            want.append(key)
            c = _cache_get(key)
            if c:
                items[key] = c
            else:
                miss.append({"key": key, "fid": fid, "kind": kind})
    if miss:
        res, er = _tg_ipc(uid, {"type": "tg_files", "items": miss}, timeout=45)
        if er is not None and not items:
            return er
        for k, v in ((res or {}).get("items") or {}).items():
            if str(k) in want and isinstance(v, dict) and v.get("mime") and v.get("data"):
                _cache_put(str(k), v)
                items[str(k)] = {"mime": v["mime"], "data": v["data"]}
    return _jresp(200, {"ok": True, "items": items})


def _h_send_tg(uid, body, job_type, label):
    try:
        chat = int(body.get("chat"))
    except (TypeError, ValueError):
        return _err(400, "چت نامعتبر است.")
    fid = str(body.get("fid", "") or "")
    if not _FID_RE.match(fid):
        return _err(400, "شناسهٔ فایل نامعتبر است.")
    res, e = _ipc_call(uid, {"type": job_type, "chat": chat, "fid": fid}, timeout=40)
    if res is None:
        return _err(504, _NO_SELF)
    if res.get("error") or not res.get("ok"):
        add_log("app.py", f"[SITE] ⚠️ ارسال {label} از پنل برای {uid} ناموفق: {res.get('error')}")
        return _err(502, _SEND_ERR.get(str(res.get("error")), "ارسال ناموفق بود (" + str(res.get("error")) + ")."))
    add_log("app.py", f"[SITE] 🎴 {label} از طرف اکانت {uid} به چت {chat} از پنل ارسال شد.")
    return _jresp(200, {"ok": True})


# ═══════════════ وضعیت / لاگ / تنظیمات / بکاپ ═══════════════
def _h_status():
    st = read_status()
    svc = []
    for script, label in SERVICES:
        s = ((st or {}).get("services") or {}).get(script) or {}
        svc.append({"label": label, "status": s.get("status", "unknown") if st else "stopped", "restarts": int(s.get("restarts", 0) or 0)})
    return _jresp(200, {"uptime": int(time.time() - (st["started"] if st else _PROC_START)),
                        "bots_alive": bool(st), "services": svc})


def _h_logs(body, qs):
    src = body if body else {}
    try:
        after = max(0, int(src.get("after", (qs.get("after") or ["0"])[0])))
        limit = max(1, min(int(src.get("limit", (qs.get("limit") or ["500"])[0])), 1500))
    except (TypeError, ValueError):
        return _err(400, "پارامتر نامعتبر")
    allrows = _parse_logs()
    last = max([after] + [e["id"] for e in allrows[-1:]])
    rows = [e for e in allrows if e["id"] > after]
    return _jresp(200, {"last": last, "logs": rows[-limit:]})


def _logs_download():
    rows = _parse_logs()
    lines = [f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e['t']))} [{SRC_LABELS.get(e['src'], e['src'])}] {e['msg']}" for e in rows]
    name = time.strftime("logs_%Y%m%d_%H%M%S.txt")
    return _resp(200, ("\n".join(lines) + "\n").encode("utf-8"), "text/plain; charset=utf-8",
                 {"Content-Disposition": f"attachment; filename={name}", **_NO_STORE})


ENV_VARS = [("API_ID", True), ("API_HASH", True), ("MASTER_BOT_TOKEN", True), ("PANEL_BOT_TOKEN", True), ("ADMIN_ID", True),
            ("ADMIN_PASSWORD", False), ("ADMIN_MINIAPP_URL", False), ("MINIAPP_URL", False), ("HF_TOKEN", False),
            ("HF_REPO_ID", False), ("SESSION_KEY", False), ("CARD_NAME", False), ("CARD_NUMBER", False)]


def _backup_info():
    try:
        import backup
        files = backup._backups()
        if not files:
            return {"count": 0, "latest": "", "size": 0}
        return {"count": len(files), "latest": os.path.basename(files[-1]), "size": os.path.getsize(files[-1])}
    except Exception:
        return {"count": 0, "latest": "", "size": 0}


def _h_settings():
    try:
        import backup
        users = backup.count_users()
    except Exception:
        users = 0
    st = read_status()
    port = _env.get("PORT") or _env.get("SERVER_PORT") or _env.get("APP_PORT") or "WSGI"
    svc = []
    for sc, lb in SERVICES:
        s = ((st or {}).get("services") or {}).get(sc) or {}
        svc.append({"script": sc, "label": lb, "status": s.get("status", "unknown") if st else "stopped"})
    started = int(st["started"]) if st else int(_PROC_START)
    return _jresp(200, {
        "port": port, "python": platform.python_version(), "platform": f"{platform.system()} {platform.release()}",
        "uptime": int(time.time() - started), "started": started, "bots_alive": bool(st),
        "log_count": len(_read_lines()), "log_max": LOG_MAX, "users": users, "services": svc,
        "backups": _backup_info(),
        "env": [{"name": n, "required": req, "set": bool(_env.get(n))} for n, req in ENV_VARS],
    })


def _h_restart(script):
    """درخواست ریستارت دستی یکی از ربات‌ها؛ app.py (که ربات‌ها را اجرا می‌کند) آن را انجام می‌دهد."""
    if script not in SERVICE_LABEL:
        return _err(404, "سرویس نامعتبر است.")
    st = read_status()
    if not st:
        return _err(409, "ربات‌ها الان اجرا نیستند؛ از ترمینال «nohup python3 app.py > bots.log 2>&1 &» را بزن.")
    s = (st.get("services") or {}).get(script) or {}
    if s.get("status") == "config_error":
        return _err(409, "این سرویس به‌خاطر پیکربندی ناقص متوقف شده؛ متغیرها را درست کن و app.py را دوباره اجرا کن.")
    try:
        os.makedirs(_DATA_DIR, exist_ok=True)
        with open(RESTART_PREFIX + script + ".req", "w") as f:
            f.write(str(time.time()))
    except OSError as e:
        return _err(500, type(e).__name__)
    add_log("app.py", f"[SITE] 🔄 ریستارت {script} از پنل درخواست شد.")
    return _jresp(200, {"ok": True})


def _h_backups():
    import backup
    out = []
    for p in reversed(backup._backups()):
        try:
            out.append({"name": os.path.basename(p), "size": os.path.getsize(p), "t": int(os.path.getmtime(p))})
        except OSError:
            pass
    return _jresp(200, {"backups": out})


def _backup_download(name):
    if not re.fullmatch(r"data_\d{8}_\d{6}\.zip", name):
        return _resp(404, b"not found", "text/plain")
    try:
        with open(os.path.join(_BASE_DIR, "backups", name), "rb") as f:
            data = f.read()
    except OSError:
        return _resp(404, b"not found", "text/plain")
    return _resp(200, data, "application/zip", {"Content-Disposition": f"attachment; filename={name}", **_NO_STORE})


def _h_backup_now():
    import backup
    try:
        path = backup.make_backup()
    except Exception as e:
        add_log("app.py", f"[BUG] [SITE] بکاپ دستی ناموفق: {type(e).__name__}: {str(e)[:100]}")
        return _err(500, "ساخت بکاپ ناموفق بود.")
    if not path:
        return _err(400, "دیتابیس خالی است؛ بکاپی ساخته نشد.")
    add_log("app.py", f"[SITE] 💾 بکاپ دستی ساخته شد: {os.path.basename(path)}")
    return _jresp(200, {"ok": True, "name": os.path.basename(path)})


def _h_clear_logs():
    clear_logs()
    return _jresp(200, {"ok": True})


# ═══════════════ مسیریابی ═══════════════
_RE_USER = re.compile(r"^/api/users/(\d+)(?:/(balance|block|status|chats|chatphoto|messages|send|media|upload|sendmedia|mediajob|emoji|tgsets|tgset|tgfiles|sendsticker|sendgif|delmsg|msgact|chatact))?$")
_RE_RESTART = re.compile(r"^/api/services/([A-Za-z0-9_.]+)/restart$")
_RE_BACKUP_DL = re.compile(r"^/api/backups/([A-Za-z0-9_.]+)$")


def is_admin_path(path):
    p = (path or "").split("?", 1)[0].rstrip("/")
    return p.endswith("/admin") or p.endswith("/admin.html") or "/admin/" in (p + "/")


def handle(method, path, raw=b"", ip=""):
    """نقطهٔ ورود (miniapp.handle این را صدا می‌زند). خروجی: (کد, دیکشنری هدر, بایت‌های بدنه)."""
    method = (method or "GET").upper()
    full = path or "/"
    qs = urllib.parse.parse_qs(full.split("?", 1)[1]) if "?" in full else {}
    p = full.split("?", 1)[0].rstrip("/")
    i = p.find("/admin")
    sub = p[i + 6:] if i >= 0 else p
    if sub.startswith(".html"):
        sub = sub[5:]
    try:
        if method == "OPTIONS":
            return 204, {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                         "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400",
                         "Content-Length": "0"}, b""
        body = {}
        if method == "POST":
            body = _body(raw, _MAX_BODY)
            if sub == "":      # روش «همه‌چیز به آدرس صفحه»: {"_a": "api/…"} (برای هاست‌هایی که مسیر /api را مسدود می‌کنند)
                act = str(body.get("_a", ""))
                if not act.startswith("api/"):
                    return _err(400, "bad request")
                sub = "/" + act
            if len(raw) > _SMALL_BODY and not sub.endswith("/upload"):
                return _err(400, "bad request")          # فقط آپلود تکه‌ای رسانه بدنهٔ بزرگ می‌گیرد
        elif method in ("GET", "HEAD"):
            if sub == "":
                return _resp(200, ADMIN_HTML.encode("utf-8"), "text/html; charset=utf-8", _NO_STORE)
        else:
            return _err(405, "method not allowed")

        if sub == "/api/ping":
            return _jresp(200, {"ok": True, "svc": "atlas-admin", "v": _VERSION})
        if sub == "/api/login" and method == "POST":
            return _h_login(body, ip)

        token = body.get("t") if method == "POST" else (qs.get("t") or [""])[0]
        if not _check_token(token):
            return _err(401, "نیاز به ورود")

        if method == "POST":
            m = _RE_USER.match(sub)
            if sub == "/api/users":
                return _h_users(body)
            if m:
                uid, act = m.group(1), m.group(2)
                if act is None:
                    return _h_user(uid)
                return {"balance": lambda: _h_balance(uid, body), "block": lambda: _h_block(uid),
                        "status": lambda: _h_user_status(uid, body), "chats": lambda: _h_chats(uid, body), "chatphoto": lambda: _h_chatphoto(uid, body), "messages": lambda: _h_messages(uid, body), "send": lambda: _h_send(uid, body), "delmsg": lambda: _h_delmsg(uid, body), "msgact": lambda: _h_msgact(uid, body), "chatact": lambda: _h_chatact(uid, body), "media": lambda: _h_media(uid, body),
                        "upload": lambda: _h_upload(uid, body), "sendmedia": lambda: _h_send_media(uid, body),
                        "mediajob": lambda: _h_media_job(uid, body),
                        "emoji": lambda: _h_emoji(uid, body), "tgsets": lambda: _h_tgsets(uid, body), "tgset": lambda: _h_tgset(uid, body),
                        "tgfiles": lambda: _h_tgfiles(uid, body), "sendsticker": lambda: _h_send_tg(uid, body, "send_sticker", "استیکر"),
                        "sendgif": lambda: _h_send_tg(uid, body, "send_gif", "گیف")}[act]()
            if sub == "/api/status":
                return _h_status()
            if sub == "/api/logs":
                return _h_logs(body, {})
            if sub == "/api/logs/clear":
                return _h_clear_logs()
            if sub == "/api/settings":
                return _h_settings()
            m = _RE_RESTART.match(sub)
            if m:
                return _h_restart(m.group(1))
            if sub == "/api/backups":
                return _h_backups()
            if sub == "/api/backup":
                return _h_backup_now()
        else:
            if sub == "/api/logs/download":
                return _logs_download()
            m = _RE_BACKUP_DL.match(sub)
            if m:
                return _backup_download(m.group(1))
        return _err(404, "not found")
    except Exception as ex:
        _log(f"[BUG] adminapp {method} {path}: {type(ex).__name__}: {str(ex)[:200]}")
        return _err(500, "خطای داخلی سرور")


# ───── WSGI ─────
def wsgi_app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/") or "/"
    if environ.get("QUERY_STRING"):
        path += "?" + environ["QUERY_STRING"]
    try:
        n = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        n = 0
    raw = environ["wsgi.input"].read(min(n, _MAX_BODY)) if n > 0 else b""
    ip = (environ.get("HTTP_X_FORWARDED_FOR") or environ.get("REMOTE_ADDR") or "").split(",")[0].strip()
    code, headers, body = handle(method, path, raw, ip)
    if method == "HEAD":
        body = b""
    hl = [(k, v) for k, v in headers.items() if k.lower() != "content-length"]
    hl.append(("Content-Length", str(len(body))))
    start_response(f"{code} {_STATUS_TXT.get(code, 'OK')}", hl)
    return [body]


def export_html(path=None):
    path = path or os.path.join(_BASE_DIR, "admin.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(ADMIN_HTML)
    return path


# ═══════════════ صفحهٔ HTML پنل ادمین ═══════════════
# (برای ویرایش ظاهر پنل فقط همین متن را عوض کن؛ بعد از تغییر:  python adminapp.py --export  تا admin.html هم به‌روز شود)
ADMIN_HTML = r'''<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Iliya SaaS — پنل ادمین</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root {
    --g900:#0e3b21; --g800:#14532d; --g700:#1b6b34; --g600:#2e8b3e; --g500:#3fa142; --g400:#78b25d; --g300:#aed77f;
    --g200:#d3efa5; --g100:#e9f8cf; --g50:#f6fce3; --bg:#fcfdee; --lime:#b5e61d; --lime2:#d6f34e; --yellow:#f6f27a;
    --ink:#17321f; --muted:#5f7566; --line:#e1efc4; --shadow:0 4px 18px rgba(31,107,52,.10); --shadow-lg:0 10px 30px rgba(31,107,52,.18);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body { margin: 0; font-family: Vazirmatn, Tahoma, "Segoe UI", Arial, sans-serif; color: var(--ink); display: flex; min-height: 100vh;
         background: radial-gradient(900px 500px at 85% -10%, rgba(214,243,78,.35), transparent 60%), radial-gradient(800px 500px at -10% 110%, rgba(120,178,93,.25), transparent 60%), linear-gradient(180deg, #fcfdee, #eef9d6); background-attachment: fixed; }
  ::selection { background: var(--lime); color: var(--g900); }
  /* در حالت راست‌به‌چپ، اولین عنصر فلکس سمت راست قرار می‌گیرد */
  .sidebar { width: 230px; flex: none; position: sticky; top: 0; height: 100vh; overflow-y: auto; padding: 18px 14px; display: flex; flex-direction: column; gap: 6px;
             background: linear-gradient(180deg, var(--g800), var(--g900)); box-shadow: 4px 0 24px rgba(14,59,33,.25); }
  .brand { display: flex; align-items: center; gap: 10px; padding: 6px 6px 16px; margin-bottom: 8px; border-bottom: 1px solid rgba(255,255,255,.12); color: #fff; }
  .brand .logo { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; font: 800 22px/1 Arial, sans-serif; color: var(--g900);
                 background: linear-gradient(135deg, var(--lime2), var(--g400)); box-shadow: 0 0 0 3px rgba(214,243,78,.25), 0 4px 12px rgba(0,0,0,.25); }
  .brand b { display: block; font-size: 16px; letter-spacing: .3px; }
  .brand small { display: block; font-size: 11px; color: var(--g300); letter-spacing: 1.5px; }
  .sidebar button { background: transparent; color: #dff3c4; border: 0; border-radius: 12px; padding: 11px 14px; font: inherit; text-align: right; cursor: pointer; transition: background .2s, color .2s, transform .15s; }
  .sidebar button:hover { background: rgba(255,255,255,.10); color: #fff; transform: translateX(-3px); }
  .sidebar button.active { background: linear-gradient(135deg, var(--lime2), var(--yellow)); color: var(--g900); font-weight: bold; box-shadow: 0 4px 14px rgba(181,230,29,.35); transform: none; }
  .sidebar button.logout { margin-top: auto; background: rgba(255,255,255,.06); color: #ffd6d6; border: 1px solid rgba(255,255,255,.12); }
  .sidebar button.logout:hover { background: #b91c1c; color: #fff; }
  .content { flex: 1; min-width: 0; padding: 28px 32px; max-width: 1200px; }
  .page { display: none; }
  .page.active { display: block; animation: fadeUp .35s ease; }
  @keyframes fadeUp { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
  h2 { margin: 0 0 16px; font-size: 22px; color: var(--g800); display: flex; align-items: center; gap: 8px; }
  h2::after { content: ""; flex: 1; height: 3px; border-radius: 3px; background: linear-gradient(90deg, var(--lime), transparent); opacity: .7; margin-right: 8px; }
  .inp { padding: 10px 14px; border: 1.5px solid var(--g200); border-radius: 12px; font: inherit; max-width: 260px; background: #fff; color: var(--ink); transition: border-color .2s, box-shadow .2s; }
  .inp:focus { outline: 0; border-color: var(--g500); box-shadow: 0 0 0 4px rgba(120,178,93,.25); }
  .btn { background: linear-gradient(135deg, var(--g500), var(--g700)); color: #fff; border: 0; border-radius: 12px; padding: 10px 18px; font: inherit; cursor: pointer; box-shadow: 0 3px 10px rgba(27,107,52,.25); transition: transform .15s, box-shadow .2s, filter .2s; }
  .btn:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(27,107,52,.32); filter: brightness(1.05); }
  .btn:active { transform: translateY(0); }
  .btn.red { background: linear-gradient(135deg, #ef4444, #b91c1c); box-shadow: 0 3px 10px rgba(185,28,28,.25); }
  .urow { display: flex; align-items: center; justify-content: space-between; gap: 10px; background: rgba(255,255,255,.92); border: 1px solid var(--line); border-radius: 14px; padding: 13px 18px; margin-bottom: 10px; box-shadow: var(--shadow); transition: transform .15s, box-shadow .2s, border-color .2s; }
  .urow:hover { transform: translateY(-2px); box-shadow: var(--shadow-lg); border-color: var(--g300); }
  .urow .info { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .drow { display: flex; padding: 9px 0; border-bottom: 1px dashed var(--line); } .drow b { width: 120px; color: var(--g700); }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
  .btn.sm { padding: 8px 14px; font-size: 14px; }
  .btn:disabled { opacity: .55; cursor: default; transform: none; box-shadow: none; }
  /* ───── لاگ‌ها ───── */
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; padding: 12px; background: rgba(255,255,255,.75); border: 1px solid var(--line); border-radius: 14px; }
  .toolbar .inp { max-width: 220px; padding: 8px 12px; }
  select.inp { background: #fff; }
  .chips { display: flex; gap: 6px; }
  .chip { border: 1.5px solid var(--g200); background: #fff; color: var(--g800); border-radius: 18px; padding: 6px 14px; font: inherit; font-size: 13px; cursor: pointer; transition: all .2s; }
  .chip:hover { border-color: var(--g400); }
  .chip.on { background: var(--g800); color: #fff; border-color: var(--g800); }
  .chip.on.c-error { background: #dc2626; border-color: #dc2626; } .chip.on.c-warn { background: #d97706; border-color: #d97706; }
  .chk { display: flex; align-items: center; gap: 5px; font-size: 14px; color: var(--g800); cursor: pointer; }
  .chk input, .chk { accent-color: var(--g500); }
  .logbox { background: #0b2315; color: #e3f4d2; border-radius: 14px; border: 1px solid var(--g800); box-shadow: var(--shadow-lg); height: calc(100vh - 250px); min-height: 280px; overflow: auto; padding: 8px 0;
            font: 12.5px/1.65 ui-monospace, Menlo, Consolas, monospace; direction: ltr; text-align: left; }
  .ll { display: flex; gap: 8px; padding: 1px 12px; white-space: pre-wrap; word-break: break-word; border-right: 3px solid transparent; }
  .ll:hover { background: rgba(214,243,78,.06); }
  .ll .tm { color: #6f9a79; flex: none; } .ll .sr { flex: none; color: var(--lime2); min-width: 78px; }
  .ll .ms { flex: 1; unicode-bidi: plaintext; }
  .ll.error { color: #fca5a5; border-right-color: #ef4444; background: rgba(239,68,68,.10); }
  .ll.warn { color: #fcd34d; border-right-color: #f59e0b; }
  .logempty { color: #6f9a79; text-align: center; padding: 40px 0; direction: rtl; font-family: Vazirmatn, Tahoma, Arial, sans-serif; }
  .live { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--lime); box-shadow: 0 0 0 0 rgba(181,230,29,.7); animation: pulse 1.6s infinite; }
  .live.off { background: #9ca3af; animation: none; box-shadow: none; }
  @keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(181,230,29,.7); } 70% { box-shadow: 0 0 0 9px rgba(181,230,29,0); } 100% { box-shadow: 0 0 0 0 rgba(181,230,29,0); } }
  /* ───── تنظیمات ───── */
  .grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; align-items: start; }
  .panel { background: rgba(255,255,255,.92); border: 1px solid var(--line); border-radius: 18px; padding: 20px; box-shadow: var(--shadow); position: relative; overflow: hidden; }
  .panel::before { content: ""; position: absolute; top: 0; right: 0; left: 0; height: 4px; background: linear-gradient(90deg, var(--lime), var(--g500)); }
  .panel h3 { margin: 4px 0 14px; font-size: 16px; color: var(--g800); }
  .kv { display: flex; justify-content: space-between; gap: 10px; padding: 8px 0; border-bottom: 1px dashed var(--line); font-size: 14px; }
  .kv:last-child { border-bottom: 0; } .kv span:first-child { color: var(--muted); } .kv span:last-child { unicode-bidi: plaintext; font-weight: 600; }
  .field { display: block; width: 100%; max-width: none; margin-bottom: 10px; }
  .msg { padding: 9px 14px; border-radius: 12px; margin-top: 10px; font-size: 14px; display: none; }
  .msg.ok { background: #e3f7c4; color: #1b5e20; border: 1px solid var(--g300); } .msg.err { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; }
  .srow { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 9px 0; border-bottom: 1px dashed var(--line); }
  .srow:last-child { border-bottom: 0; } .srow .l { display: flex; align-items: center; gap: 10px; }
  .envrow { display: flex; justify-content: space-between; padding: 6px 0; font-size: 13.5px; } .envrow code { direction: ltr; color: var(--g700); background: var(--g50); padding: 1px 8px; border-radius: 6px; }
  .warnbox { background: #fff8c5; color: #7a5b00; border: 1px solid var(--yellow); padding: 10px 14px; border-radius: 12px; margin-bottom: 12px; font-size: 14px; }
  .btn.green { background: linear-gradient(135deg, var(--lime), var(--g500)); color: var(--g900); font-weight: bold; box-shadow: 0 3px 10px rgba(120,178,93,.35); }
  .btn.orange { background: linear-gradient(135deg, #f59e0b, #d97706); box-shadow: 0 3px 10px rgba(217,119,6,.25); }
  .btn.gray { background: linear-gradient(135deg, #6b7f70, #4b5d51); box-shadow: 0 3px 10px rgba(75,93,81,.25); }
  .d-err { background: #fee2e2; color: #991b1b; padding: 9px 14px; border-radius: 12px; margin: 10px 0; display: none; }
  .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 14px; margin-bottom: 14px; }
  .card { background: rgba(255,255,255,.94); border: 1px solid var(--line); border-radius: 18px; padding: 18px; box-shadow: var(--shadow); position: relative; overflow: hidden; transition: transform .2s, box-shadow .2s; }
  .card::before { content: ""; position: absolute; top: 0; right: 0; left: 0; height: 4px; background: linear-gradient(90deg, var(--lime), var(--g500)); }
  .card:hover { transform: translateY(-3px); box-shadow: var(--shadow-lg); }
  .card .name { font-weight: bold; margin: 4px 0 10px; color: var(--g800); }
  .badge { display: inline-block; padding: 4px 12px; border-radius: 14px; font-size: 13px; color: #fff; }
  .ok { background: linear-gradient(135deg, var(--g500), var(--g700)); } .warn { background: #d97706; } .bad { background: #dc2626; } .off { background: #7b8a80; }
  .muted { color: var(--muted); font-size: 14px; line-height: 1.9; }
  .alert { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; padding: 10px 14px; border-radius: 12px; margin-bottom: 12px; }
  a { color: var(--g700); }
  ::-webkit-scrollbar { width: 10px; height: 10px; } ::-webkit-scrollbar-thumb { background: var(--g300); border-radius: 8px; } ::-webkit-scrollbar-track { background: transparent; }
  @media (max-width: 768px) {
    body { flex-direction: column; }
    .sidebar { width: 100%; height: auto; position: static; flex-direction: row; flex-wrap: nowrap; overflow-x: auto; overflow-y: hidden; padding: 10px; gap: 6px; align-items: center; }
    .sidebar button { white-space: nowrap; flex: none; padding: 9px 14px; }
    .sidebar button:hover { transform: none; }
    .sidebar button.logout { margin-top: 0; margin-right: auto; }
    .brand { border: 0; margin: 0; padding: 0 6px 0 10px; flex: none; } .brand small { display: none; } .brand .logo { width: 34px; height: 34px; font-size: 19px; }
    .content { padding: 18px 14px; }
    .toolbar .inp { max-width: none; flex: 1 1 140px; }
    .logbox { height: calc(100vh - 360px); }
  }
  @font-face { font-family: Vazirmatn; src: local("Vazirmatn"), url("font"), url("Vazirmatn.woff2"); font-display: swap; }
  /* ───── ورود ───── */
  .lgwrap { position: fixed; inset: 0; z-index: 50; display: none; align-items: center; justify-content: center; padding: 16px;
            background: radial-gradient(700px 450px at 80% 0%, rgba(214,243,78,.55), transparent 60%), radial-gradient(700px 450px at 0% 100%, rgba(120,178,93,.45), transparent 60%), linear-gradient(180deg, #fcfdee, #e9f8cf); }
  .lgwrap.show { display: flex; }
  .lgbox { background: rgba(255,255,255,.92); padding: 32px 28px; border-radius: 22px; border: 1px solid #e1efc4; box-shadow: 0 18px 50px rgba(27,107,52,.20); width: 100%; max-width: 340px; text-align: center; position: relative; overflow: hidden; animation: fadeUp .4s ease; }
  .lgbox::before { content: ""; position: absolute; top: 0; right: 0; left: 0; height: 5px; background: linear-gradient(90deg, var(--lime), var(--g500)); }
  .lgbox .logo { width: 64px; height: 64px; margin: 4px auto 14px; border-radius: 20px; display: grid; place-items: center; font: 800 36px/1 Arial, sans-serif; color: var(--g900);
                 background: linear-gradient(135deg, var(--lime2), var(--g400)); box-shadow: 0 0 0 5px rgba(214,243,78,.3), 0 8px 20px rgba(27,107,52,.3); }
  .lgbox h2 { justify-content: center; margin-bottom: 18px; } .lgbox h2::after { display: none; }
  .lgbox input { width: 100%; max-width: none; margin-bottom: 12px; text-align: center; }
  .lgbox .btn { width: 100%; font-weight: bold; }
  .lgbox .alert { display: none; font-size: 14px; }
  .badge.stopped, .badge.gray { background: #7b8a80; }
  #app { display: flex; width: 100%; min-height: 100vh; }
  @media (max-width: 768px) { #app { flex-direction: column; } }
  /* ───── ظاهر چت‌ها (شبیه تلگرام) ───── */
  .clist { background: #fff; border: 1px solid var(--line); border-top: 0; border-radius: 0 0 16px 16px; padding: 6px; box-shadow: var(--shadow); }
  .csearch { background: #fff; border: 1px solid var(--line); border-bottom: 0; border-radius: 16px 16px 0 0; padding: 10px 12px 4px; }
  .csearch .inp { width: 100%; max-width: none; box-sizing: border-box; border-radius: 22px; background: #f1f3f1; border: 1.5px solid transparent; padding: 9px 16px; }
  .csearch .inp:focus { background: #fff; border-color: var(--g500); box-shadow: none; }
  .chips.ftabs { flex-wrap: nowrap; overflow-x: auto; gap: 0; margin: 0; padding: 0 6px; background: #fff; border: 1px solid var(--line); border-top: 0; border-bottom: 1px solid var(--line); border-radius: 0; scrollbar-width: none; }
  .ftabs .chip { flex: none; background: transparent; border: 0; border-bottom: 3px solid transparent; border-radius: 0; padding: 10px 14px 8px; color: var(--muted); font-size: 14px; font-weight: 600; white-space: nowrap; }
  .ftabs .chip:hover { background: #f4f7f3; }
  .ftabs .chip.on { background: transparent; color: var(--g600); border-bottom-color: var(--g500); }
  .tabbadge { display: inline-block; min-width: 18px; height: 18px; line-height: 18px; padding: 0 5px; margin-inline-start: 6px; border-radius: 9px; background: #4fae4e; color: #fff; font-size: 11px; text-align: center; }
  .ftabs .chip:not(.on) .tabbadge { background: #a8b5ac; }
  .crow { display: flex; align-items: center; gap: 12px; padding: 8px 10px; border-radius: 12px; cursor: pointer; transition: background .12s; }
  .crow:hover { background: #f1f5f0; } .crow:active { background: #e6eee3; }
  .crow .cav { width: 54px; height: 54px; font-size: 21px; }
  .cmid { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .ctitle { font-size: 15px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; unicode-bidi: plaintext; text-align: start; }
  .csub { font-size: 13px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; unicode-bidi: plaintext; text-align: start; }
  .ctop, .cbot { display: flex; align-items: center; gap: 8px; }
  .ctop .ctitle, .cbot .csub { flex: 1; min-width: 0; }
  .ctime { font-size: 12px; color: var(--muted); flex: none; direction: ltr; } .ctime.un { color: #4fae4e; }
  .csub .me { color: var(--g700); }
  .cunread { min-width: 22px; height: 22px; padding: 0 7px; border-radius: 11px; background: #4fae4e; color: #fff; font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; flex: none; }
  .crow, .chead { direction: ltr; } .crow .ctitle, .crow .csub, .chead .ctitle, .chead .csub { text-align: left; } .chips.ftabs { direction: ltr; }
  .split .chead .chbtn:first-child { display: none; }
  .crow.sel, .crow.sel:hover { background: #4fae4e; }
  .crow.sel .ctitle, .crow.sel .csub, .crow.sel .ctime, .crow.sel .csub .me { color: #fff; }
  .crow.sel .cunread { background: #fff; color: #4fae4e; }
  .ctitle { font-size: 16px; } .crow .csub { font-size: 14.5px; }
  .clist, .msgs, .chips.ftabs { scrollbar-width: thin; }
  .mwrap { position: relative; }
  .tobot { position: absolute; right: 16px; bottom: 14px; width: 42px; height: 42px; border-radius: 50%; border: 0; background: #fff; color: #707579; font-size: 20px; box-shadow: 0 2px 8px rgba(0,0,0,.25); cursor: pointer; align-items: center; justify-content: center; }
  .msg-b.sticker { background: transparent; box-shadow: none; padding: 0; } .msg-b.sticker::after { display: none; }
  .msg-b.sticker .mfoot { background: rgba(60,90,60,.38); border-radius: 10px; padding: 0 7px; width: fit-content; margin-left: auto; } .msg-b.sticker .mtime { color: #fff; }
  .cph { display: none; align-items: center; justify-content: center; background: radial-gradient(rgba(255,255,255,.22) 1.6px, transparent 1.8px) 0 0 / 26px 26px, linear-gradient(160deg, #d7e6b0 0%, #b9d9a3 55%, #a3cfa0 100%); }
  .cph span { background: rgba(60,90,60,.38); color: #fff; padding: 4px 14px; border-radius: 14px; font-size: 13.5px; }
  .chatbox.split { display: flex; direction: ltr; align-items: stretch; height: min(680px, 78vh); border: 1px solid var(--line); border-radius: 16px; overflow: hidden; background: #fff; box-shadow: var(--shadow); }
  .chatbox.split > * { direction: rtl; }
  .split .lcol { width: 360px; flex: none; display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--line); }
  .split .csearch, .split .chips.ftabs, .split .clist { border-left: 0; border-right: 0; border-radius: 0; box-shadow: none; }
  .split .csearch { border-top: 0; } .split .clist { flex: 1; min-height: 0; overflow-y: auto; border-bottom: 0; }
  .split .cview { flex: 1; min-width: 0; min-height: 0; flex-direction: column; }
  .split .cph { flex: 1; }
  .split .chead { border: 0; border-bottom: 1px solid var(--line); border-radius: 0; }
  .split .mwrap { flex: 1; min-height: 0; display: flex; flex-direction: column; } .split .msgs { flex: 1; max-height: none; border: 0; }
  .split .composer { border: 0; border-top: 1px solid var(--line); border-radius: 0; }
  .chead { display: flex; align-items: center; gap: 12px; padding: 8px 12px; background: #fff; border: 1px solid var(--line); border-bottom: 0; border-radius: 16px 16px 0 0; }
  .chbtn { border: 0; background: transparent; font-size: 20px; width: 38px; height: 38px; border-radius: 50%; cursor: pointer; color: var(--g800); flex: none; } .chbtn:hover { background: #eef3ec; }
  .cav { width: 40px; height: 40px; border-radius: 50%; flex: none; overflow: hidden; display: flex; align-items: center; justify-content: center; color: #fff; font-weight: 700; font-size: 16px; user-select: none; box-shadow: 0 1px 4px rgba(0,0,0,.18); }
  .cav img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .ftabs { flex-wrap: wrap; margin: 4px 0 12px; }
  .msgs { direction: ltr; display: flex; flex-direction: column; gap: 3px; max-height: min(560px, 65vh); min-height: 240px; overflow-y: auto; padding: 12px 10px; background: radial-gradient(rgba(255,255,255,.22) 1.6px, transparent 1.8px) 0 0 / 26px 26px, linear-gradient(160deg, #d7e6b0 0%, #b9d9a3 55%, #a3cfa0 100%); border: 1px solid var(--line); border-radius: 0; }
  .msg-b { direction: rtl; position: relative; max-width: min(78%, 520px); padding: 6px 10px 5px; border-radius: 16px; font-size: 14.5px; line-height: 1.55; box-shadow: 0 1px 1px rgba(0,0,0,.14); }
  .msg-b.in { align-self: flex-start; background: #fff; margin-left: 9px; } .msg-b.out { align-self: flex-end; background: #eeffde; margin-right: 9px; }
  .msg-b { display: flow-root; font-size: 15px; line-height: 1.45; padding: 6px 10px; }
  .mfoot.inl { float: inline-end; display: inline-flex; margin-top: 8px; margin-bottom: -3px; margin-inline-start: 12px; }
  .dsep { position: sticky; top: 4px; z-index: 2; }
  .msg-b.run-start { margin-top: 7px; }
  .msg-b.tail.in { border-bottom-left-radius: 0; } .msg-b.tail.out { border-bottom-right-radius: 0; }
  .msg-b.tail::after { content: ""; position: absolute; bottom: 0; width: 9px; height: 14px; background-repeat: no-repeat; }
  .msg-b.tail.in::after { left: -9px; background-image: url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%229%22 height=%2214%22 viewBox=%220 0 9 14%22><path fill=%22%23ffffff%22 d=%22M9 0V14H2.5C0.6 14.1 0 13.3 0.9 12.5C4.5 9.8 8 6.5 9 2Z%22/></svg>'); }
  .msg-b.tail.out::after { right: -9px; background-image: url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%229%22 height=%2214%22 viewBox=%220 0 9 14%22><path fill=%22%23eeffde%22 d=%22M0 0V14H6.5C8.4 14.1 9 13.3 8.1 12.5C4.5 9.8 1 6.5 0 2Z%22/></svg>'); }
  .mtext { white-space: pre-wrap; word-break: break-word; unicode-bidi: plaintext; } .mfrom { font-size: 13px; font-weight: 600; margin-bottom: 1px; unicode-bidi: plaintext; }
  .mmedia { font-size: 13px; color: var(--muted); }
  .mfoot { display: flex; align-items: center; justify-content: flex-end; gap: 8px; direction: ltr; margin-top: 2px; }
  .mtime { font-size: 11px; color: #7d8f80; } .msg-b.out .mtime { color: #5aa55a; }
  .mdel { border: 0; background: transparent; cursor: pointer; font-size: 12px; padding: 0; opacity: 0; transition: opacity .15s; } .msg-b:hover .mdel { opacity: .75; } .mdel:hover { opacity: 1; }
  @media (hover: none) { .mdel { opacity: .6; } }
  .cmenu div { display: flex; gap: 8px; align-items: center; } .srch-r { border-bottom: 1px solid var(--line); padding: 8px 12px; cursor: default; } .srch-r small { color: var(--muted); display: block; } .mf { display: block; margin: 0 12px 8px; } .mf label { display: block; font-size: 12.5px; color: var(--muted); margin-bottom: 3px; } .mf input[type=text], .mf input[type=datetime-local], .mf textarea { width: 100%; padding: 8px 12px; border: 1px solid var(--line); border-radius: 10px; font: inherit; } .mbtns { display: flex; gap: 8px; padding: 6px 12px 12px; justify-content: flex-start; }
  .composer .btn.on { background: #e3f7c4; }
  .mact { border: 0; background: transparent; cursor: pointer; font-size: 12px; padding: 0 1px; opacity: 0; transition: opacity .15s; } .msg-b:hover .mact { opacity: .75; } .mact:hover { opacity: 1; }
  @media (hover: none) { .mact { opacity: .6; } }
  .mreply { border-right: 3px solid var(--g500); background: rgba(46,139,62,.10); border-radius: 6px; padding: 2px 8px; margin-bottom: 4px; font-size: 12.5px; color: #3b5a43; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .mrx { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; } .mrx span { background: rgba(46,139,62,.14); border-radius: 12px; padding: 0 7px; font-size: 13px; } .mrx span.me { background: rgba(46,139,62,.34); }
  .rbar { direction: rtl; display: none; align-items: center; gap: 8px; background: #f3fae4; border: 1px solid var(--line); border-bottom: 0; padding: 6px 12px; font-size: 13px; color: #3b5a43; } .rbar b { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; } .rbar button { border: 0; background: transparent; cursor: pointer; font-size: 16px; }
  .rpick { position: absolute; z-index: 20; background: #fff; border: 1px solid var(--line); border-radius: 22px; box-shadow: var(--shadow-lg); padding: 4px 8px; display: flex; gap: 4px; direction: ltr; } .rpick button { border: 0; background: transparent; cursor: pointer; font-size: 22px; padding: 2px 3px; border-radius: 8px; } .rpick button:hover { background: #eef6dc; }
  .fwd-ov { position: fixed; inset: 0; background: rgba(0,0,0,.4); z-index: 60; display: flex; align-items: center; justify-content: center; padding: 16px; } .fwd-box { background: #fff; border-radius: 16px; width: min(420px, 100%); max-height: 80vh; display: flex; flex-direction: column; overflow: hidden; box-shadow: var(--shadow-lg); direction: rtl; } .fwd-box h4 { margin: 0; padding: 12px 16px; } .fwd-box input { margin: 0 12px 8px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 10px; font: inherit; } .fwd-list { overflow-y: auto; padding: 0 6px 10px; } .fwd-list div { padding: 9px 12px; border-radius: 10px; cursor: pointer; } .fwd-list div:hover { background: #eef6dc; }
  .dsep { align-self: center; direction: rtl; background: rgba(60,90,60,.38); color: #fff; font-size: 12.5px; padding: 3px 12px; border-radius: 12px; margin: 8px 0 4px; }
  audio.maud { width: 260px; max-width: 100%; display: block; margin: 2px 0; } .mtitle { font-size: 12px; color: var(--muted); margin-bottom: 2px; }
  .attach-prev .athumb { width: 56px; height: 56px; border-radius: 8px; background: var(--g100); flex: none; display: flex; align-items: center; justify-content: center; font-size: 26px; }
  .attach-prev audio { max-width: 190px; height: 34px; } .rec-on { background: #dc2626 !important; color: #fff !important; animation: pulse 1.2s infinite; }
  .mimg { max-width: 100%; max-height: 320px; border-radius: 10px; display: block; } .mimg.stk { max-height: 160px; }
  .mholder { margin-bottom: 4px; } .mbig { font-size: 56px; line-height: 1.2; }
  .composer { direction: ltr; display: flex; gap: 6px; margin-top: 0; align-items: flex-end; background: #fff; border: 1px solid var(--line); border-top: 0; border-radius: 0 0 16px 16px; padding: 8px 10px; }
  .composer .btn { background: transparent; box-shadow: none; color: #707579; width: 40px; height: 40px; padding: 0; border-radius: 50%; font-size: 21px; display: flex; align-items: center; justify-content: center; flex: none; filter: none; }
  .composer .btn:hover { background: #f1f3f4; transform: none; }
  .composer .cb-emo { order: 0; } .composer .ced { order: 1; } .composer .cb-att { order: 2; } .composer .cb-mic { order: 3; }
  .composer .cb-send { order: 4; background: #4fae4e; color: #fff; width: 44px; height: 44px; font-size: 19px; } .composer .cb-send:hover { background: #43a043; }
  .composer .cb-mic.rec-on { width: auto; border-radius: 20px; padding: 0 12px; font-size: 14px; }
  .composer .ced { direction: rtl; min-height: 44px; padding: 11px 16px; border-radius: 22px; background: #f4f6f4; border: 1.5px solid transparent; align-self: center; box-sizing: border-box; }
  .composer .ced:focus { background: #fff; border-color: var(--g400); box-shadow: none; } .composer textarea { flex: 1; max-width: none; resize: vertical; }
  .ced { flex: 1; max-width: none; min-height: 56px; max-height: 160px; overflow-y: auto; white-space: pre-wrap; word-break: break-word; unicode-bidi: plaintext; outline: none; cursor: text; text-align: start; }
  .ced:empty:before { content: attr(data-ph); color: var(--muted); pointer-events: none; }
  .cemo { display: inline-block; width: 1.4em; height: 1.4em; vertical-align: -0.3em; line-height: 1.4em; overflow: hidden; text-align: center; }
  .cemo > img, .cemo > video, .cemo > .tgs { width: 100%; height: 100%; display: block; object-fit: contain; }
  .cemo-ed { margin: 0 1px; user-select: all; }
  .tgs { display: inline-block; } .tgs svg { width: 100%; height: 100%; display: block; }
  .mholder .tgs.stk { width: 160px; height: 160px; }
  .picker { margin-top: 10px; padding: 10px; background: #fff; border: 1px solid var(--line); border-radius: 12px; }
  .psets { flex-wrap: nowrap; overflow-x: auto; margin: 8px 0; padding-bottom: 4px; } .psets .chip { white-space: nowrap; flex: none; }
  .padd { display: flex; gap: 6px; margin: 6px 0; } .padd input { flex: 1; max-width: none; direction: ltr; }
  .pnote { font-size: 12px; margin: 4px 0; }
  .pgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(52px, 1fr)); gap: 6px; max-height: 260px; overflow-y: auto; }
  .pgrid.big { grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); }
  .pcell { aspect-ratio: 1; display: flex; align-items: center; justify-content: center; border-radius: 10px; cursor: pointer; background: var(--g100); overflow: hidden; font-size: 24px; }
  .pcell:hover { outline: 2px solid var(--g700); }
  .pcell img, .pcell video, .pcell .tgs { width: 100%; height: 100%; object-fit: contain; display: block; }
  .attach-prev { display: none; align-items: center; gap: 10px; margin-top: 10px; padding: 8px 10px; background: #fff; border: 1px solid var(--line); border-radius: 12px; }
  .attach-prev .thumb { width: 56px; height: 56px; object-fit: cover; border-radius: 8px; background: #000; flex: none; }
  .attach-prev .ainfo { flex: 1; min-width: 0; font-size: 13px; } .attach-prev .ainfo b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; direction: ltr; text-align: right; }
  .pbox { display: none; margin-top: 10px; } .pbox .ptxt { font-size: 12px; color: var(--muted); margin-bottom: 4px; }
  .pbar { height: 8px; background: var(--g100); border-radius: 8px; overflow: hidden; border: 1px solid var(--g200); } .pbar i { display: block; height: 100%; width: 0; background: var(--g700); transition: width .2s; }
</style>
</head>
<body>
<div class="lgwrap" id="lg">
  <div class="lgbox">
    <div class="logo">A</div>
    <h2>ورود به پنل</h2>
    <div class="alert" id="lg-err"></div>
    <input id="lg-pw" type="password" class="inp" placeholder="رمز عبور" autocomplete="current-password">
    <button id="lg-go" class="btn">ورود</button>
    <p class="muted" style="margin:12px 0 0;font-size:13px">داخل تلگرام (دستور <b>.ادمین</b>) بدون رمز وارد می‌شوی.</p>
  </div>
</div>
<div id="app">
  <nav class="sidebar">
    <div class="brand"><div class="logo">A</div><div><b>Iliya SaaS</b><small>PANEL</small></div></div>
    <button data-page="home" class="active">صفحه اصلی</button>
    <button data-page="users">مدیریت کاربران</button>
    <button data-page="logs">لاگ‌ها</button>
    <button data-page="backups">بکاپ‌ها</button>
    <button data-page="settings">تنظیمات</button>
    <button id="logout-btn" class="logout">⎋ خروج</button>
  </nav>
  <main class="content">
    <section id="home" class="page active">
      <h2>🚀 وضعیت سیستم</h2>
      <div id="banner"></div>
      <div class="cards" id="cards"></div>
      <p class="muted">زمان فعالیت: <b id="uptime">—</b></p>
    </section>
    <section id="users" class="page">
      <h2>👥 مدیریت کاربران</h2>
      <div id="u-main">
        <input id="u-search" class="inp" style="width:100%;max-width:none" placeholder="🔍 جستجو (نام، یوزرنیم، آیدی یا شماره)">
        <p class="muted" id="u-count"></p>
        <div id="u-list"></div>
        <div id="u-detail" style="display:none"></div>
      </div>
    </section>
    <section id="logs" class="page">
      <h2>📜 لاگ‌ها <span class="live" id="l-live"></span></h2>
      <div class="toolbar">
        <select id="l-src" class="inp">
          <option value="">همه‌ی بخش‌ها</option>
          <option value="master_bot.py">ربات فروشگاه</option>
          <option value="core_bot.py">سلف‌ربات‌ها</option>
          <option value="panel_bot.py">ربات پنل</option>
          <option value="app.py">سایت</option>
        </select>
        <div class="chips" id="l-lvl">
          <button class="chip on" data-l="">همه</button>
          <button class="chip c-error" data-l="error">خطا</button>
          <button class="chip c-warn" data-l="warn">هشدار</button>
          <button class="chip" data-l="info">اطلاعات</button>
        </div>
        <input id="l-q" class="inp" placeholder="🔍 جستجو در لاگ">
        <label class="chk"><input type="checkbox" id="l-auto" checked> اسکرول خودکار</label>
        <label class="chk"><input type="checkbox" id="l-live-on" checked> زنده</label>
        <span style="flex:1"></span>
        <a class="btn sm gray" id="l-dl" href="#" style="text-decoration:none">⬇️ دانلود</a>
        <button class="btn sm red" id="l-clear">🗑 پاک کردن</button>
      </div>
      <div class="logbox" id="l-box"><div class="logempty">در حال بارگذاری…</div></div>
      <p class="muted" id="l-count"></p>
    </section>
    <section id="backups" class="page">
      <h2>💾 بکاپ‌ها</h2>
      <p class="muted">از پوشه‌ی دیتابیس (data) هر ۱ ساعت خودکار بکاپ گرفته می‌شود و ۵ تای آخر نگه داشته می‌شود (با ساخته شدن بکاپ ششم، قدیمی‌ترین پاک می‌شود). اینجا می‌توانی همین حالا بکاپ بسازی یا فایل‌ها را روی گوشی/کامپیوترت دانلود کنی تا اگر هاست پاک شد، نسخه‌ی بیرونی داشته باشی.</p>
      <div class="actions" style="margin-top:0"><button class="btn green" id="bk2-now">💾 ساخت بکاپ جدید</button></div>
      <div class="msg" id="bk2-msg"></div>
      <div id="bk2-list"></div>
    </section>
    <section id="settings" class="page">
      <h2>⚙️ تنظیمات</h2>
      <div class="grid2">
        <div class="panel">
          <h3>🖥 اطلاعات سرور</h3>
          <div id="s-info"></div>
        </div>
        <div class="panel">
          <h3>🔁 مدیریت سرویس‌ها</h3>
          <div id="s-services"></div>
          <div class="msg" id="s-svc-msg"></div>
        </div>
        <div class="panel">
          <h3>🧰 نگهداری</h3>
          <div id="s-maint"></div>
          <div class="actions" style="margin:12px 0 0">
            <button class="btn sm green" id="bk-now">💾 بکاپ‌گیری همین حالا</button>
            <button class="btn sm red" id="lg-clear2">🗑 پاک کردن لاگ‌ها</button>
          </div>
          <div class="msg" id="m-msg"></div>
        </div>
        <div class="panel">
          <h3>🔐 متغیرهای محیطی</h3>
          <div id="s-env"></div>
          <p class="muted">فقط وضعیت تنظیم‌شدن نمایش داده می‌شود، نه مقدار.</p>
        </div>
      </div>
    </section>
  </main>
</div>
<script>
var $ = function (id) { return document.getElementById(id); };
var tg = window.Telegram && window.Telegram.WebApp;
if (tg) { try { tg.ready(); tg.expand(); } catch (e) {} }

/* آدرس سلف: وقتی این صفحه را خودِ adminapp.py سرو می‌کند (مثل /admin) باید «خالی» بماند.
   فقط اگر این HTML روی هاست دیگری است آدرس سلف را بنویس، مثال: var ADMIN_API = "https://example.com/admin"
   (برای تست هم می‌شود ?api=https://... به لینک اضافه کرد). */
var ADMIN_API = "";
var API_BASE = (function () {
  var b = ADMIN_API;
  try {
    var m = location.search.match(/[?&]api=([^&]+)/);
    if (!b && m) { b = decodeURIComponent(m[1]); try { localStorage.setItem("atlas_admin_api", b); } catch (e) {} }
    if (!b) { try { b = localStorage.getItem("atlas_admin_api") || ""; } catch (e) {} }
  } catch (e) {}
  b = String(b || "").trim().replace(/\/+$/, "");
  return /^https?:\/\//i.test(b) ? b : "";
})();
var TARGET = API_BASE ? API_BASE + "/admin" : location.pathname;
var GETBASE = TARGET.replace(/\.html$/, "").replace(/\/+$/, "");

/* ───── توکن ورود ───── */
var TOKEN = "";
try { TOKEN = sessionStorage.getItem("atlas_admin_t") || ""; } catch (e) {}
function setToken(t) { TOKEN = t || ""; try { if (t) sessionStorage.setItem("atlas_admin_t", t); else sessionStorage.removeItem("atlas_admin_t"); } catch (e) {} }
function getInit() {
  var i = (tg && tg.initData) || "";
  if (i) return i;
  try { var m = location.hash.match(/[#&]tgWebAppData=([^&]+)/); if (m) return decodeURIComponent(m[1]); } catch (e) {}
  return "";
}
function dlURL(path) { return GETBASE + "/api/" + path + (path.indexOf("?") < 0 ? "?" : "&") + "t=" + encodeURIComponent(TOKEN); }

function rawPost(path, body) {
  var b = {}; for (var k in (body || {})) b[k] = body[k];
  b._a = "api/" + path; b.t = TOKEN;
  return fetch(TARGET, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })
    .then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "پاسخ نامعتبر از سرور (کد " + r.status + ")" }; })
        .then(function (j) { return { status: r.status, j: j }; });
    }, function () { return { status: 0, j: { ok: false, error: "ارتباط با سرور برقرار نشد." } }; });
}
function api(path, body) {
  return rawPost(path, body).then(function (r) {
    if (r.status === 401) { setToken(""); showLogin(); return new Promise(function () {}); }
    return r;
  });
}

/* ───── ورود ───── */
function showLogin(msg) {
  $("lg").classList.add("show");
  clearInterval(homeTimer); clearInterval(logTimer);
  var e = $("lg-err"); if (msg) { e.textContent = msg; e.style.display = "block"; } else e.style.display = "none";
}
function afterLogin(r) {
  if (r.status === 200 && r.j.token) { setToken(r.j.token); $("lg").classList.remove("show"); start(); return true; }
  return false;
}
function pwLogin() {
  rawPost("login", { password: $("lg-pw").value }).then(function (r) {
    if (!afterLogin(r)) showLogin(r.j.error || "خطا");
    else $("lg-pw").value = "";
  });
}
function boot() {
  function viaTelegram() {
    var init = getInit();
    if (!init) { showLogin(); return; }
    rawPost("login", { initData: init }).then(function (r) {
      if (!afterLogin(r)) showLogin(r.status === 403 || r.status === 401 ? (r.j.error || "") : "");
    });
  }
  if (!TOKEN) { viaTelegram(); return; }
  rawPost("status").then(function (r) { if (r.status === 200) { $("lg").classList.remove("show"); start(); } else { setToken(""); viaTelegram(); } });
}
$("lg-go").addEventListener("click", pwLogin);
$("lg-pw").addEventListener("keydown", function (e) { if (e.key === "Enter") pwLogin(); });
$("logout-btn").addEventListener("click", function () { setToken(""); showLogin(); });

/* ───── ناوبری ───── */
document.querySelectorAll(".sidebar button[data-page]").forEach(function (b) {
  b.addEventListener("click", function () {
    document.querySelectorAll(".sidebar button, .page").forEach(function (e) { e.classList.remove("active"); });
    b.classList.add("active");
    $(b.dataset.page).classList.add("active");
    if (b.dataset.page === "users") loadUsers();
    if (b.dataset.page === "settings") loadSettings();
    if (b.dataset.page === "backups") loadBackups();
    if (b.dataset.page === "logs") { logsReload(); }
    pageChanged();
  });
});
var LABELS = { running: ["روشن", "ok"], restarting: ["در حال راه‌اندازی مجدد", "warn"], config_error: ["پیکربندی ناقص", "bad"], stopped: ["خاموش", "off"], unknown: ["در حال شروع", "off"] };
function fmt(s) {
  var d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return (d ? d + " روز و " : "") + h + " ساعت و " + m + " دقیقه";
}
var homeTimer = null;
function refresh() {
  api("status").then(function (r) {
    var data = r.j; if (!data || !data.services) return;
    var html = "", bad = false;
    data.services.forEach(function (s) {
      var l = LABELS[s.status] || LABELS.unknown;
      if (s.status === "config_error") bad = true;
      html += '<div class="card"><div class="name">' + s.label + '</div><span class="badge ' + l[1] + '">' + l[0] + "</span>" +
              (s.restarts ? '<div class="muted">ری‌استارت: ' + s.restarts + " بار</div>" : "") + "</div>";
    });
    $("cards").innerHTML = html;
    $("banner").innerHTML = !data.bots_alive ? '<div class="warnbox">ربات‌ها الان اجرا نیستند (سایت کار می‌کند). برای روشن کردن، در ترمینال داخل پوشه‌ی برنامه بزن: <code style="direction:ltr;display:inline-block">nohup python3 app.py &gt; bots.log 2&gt;&amp;1 &amp;</code></div>'
      : (bad ? '<div class="alert">⚠️ پیکربندی ناقص است؛ لاگ سرور را ببین.</div>' : "");
    $("uptime").textContent = fmt(data.uptime);
  });
}
function start() {
  refresh(); clearInterval(homeTimer); homeTimer = setInterval(refresh, 10000);
  var a = activePage();
  if (a === "users") loadUsers(); else if (a === "logs") logsReload(); else if (a === "settings") loadSettings(); else if (a === "backups") loadBackups();
  pageChanged();
}

/* ───── ابزار مشترک ───── */
var CTYPES = { private: "خصوصی", bot: "ربات", group: "گروه", supergroup: "سوپرگروه", channel: "کانال" };
var MEDIA = { photo: "عکس", video: "ویدیو", voice: "ویس", audio: "موزیک", document: "فایل", sticker: "استیکر", animation: "گیف", video_note: "ویدیو مسیج", contact: "مخاطب", location: "مکان", poll: "نظرسنجی" };
var USTATUS = { active: ["فعال", "ok"], paused: ["خاموش", "warn"], inactive: ["متصل نیست", "bad"] };
function mk(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
function badge(st) { var l = USTATUS[st] || [st, "off"]; return mk("span", "badge " + l[1], l[0]); }
function note(id, ok, text) { var e = $(id); e.className = "msg " + (ok ? "ok" : "err"); e.textContent = text; e.style.display = "block"; clearTimeout(e._t); e._t = setTimeout(function () { e.style.display = "none"; }, 6000); }
function activePage() { var a = document.querySelector(".page.active"); return a ? a.id : ""; }
function two(n) { return n < 10 ? "0" + n : "" + n; }
function hhmmss(t) { var d = new Date(t * 1000); return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds()); }
function fmtBytes(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }

/* ───── ایموجی پریمیوم / استیکر / گیف: نمایش ───── */
var LOTTIE_URL = "https://cdnjs.cloudflare.com/ajax/libs/lottie-web/5.12.2/lottie_light.min.js", _lottieP = null;
function loadLottie() {
  if (window.lottie) return Promise.resolve(window.lottie);
  if (!_lottieP) _lottieP = new Promise(function (res, rej) {
    var sc = document.createElement("script"); sc.src = LOTTIE_URL;
    sc.onload = function () { res(window.lottie); }; sc.onerror = function () { _lottieP = null; rej(new Error("lottie")); };
    document.head.appendChild(sc);
  });
  return _lottieP;
}
function gunzipB64(b64) {   /* فایل tgs یک JSON فشرده‌ی gzip است */
  if (typeof DecompressionStream === "undefined") return Promise.reject(new Error("no-ds"));
  var bin = atob(b64), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
}
var tgsObs = ("IntersectionObserver" in window) ? new IntersectionObserver(function (es) {
  es.forEach(function (e) { var a = e.target._anim; if (a) { if (e.isIntersecting) a.play(); else a.pause(); } });
}, { threshold: 0.1 }) : null;
function tgsEl(b64, hover, fallback) {   /* استیکر/ایموجی متحرک (tgs) با lottie؛ اگر نشد، همان ایموجی ساده می‌ماند */
  var box = mk("span", "tgs"); if (fallback) box.textContent = fallback;
  Promise.all([loadLottie(), gunzipB64(b64)]).then(function (x) {
    var data = JSON.parse(x[1]); box.textContent = "";
    var anim = x[0].loadAnimation({ container: box, renderer: "svg", loop: true, autoplay: !hover && !tgsObs, animationData: data });
    box._anim = anim;
    if (hover) { box.parentNode && box.parentNode.addEventListener("mouseenter", function () { anim.play(); }); box.parentNode && box.parentNode.addEventListener("mouseleave", function () { anim.goToAndStop(0, true); }); }
    else if (tgsObs) tgsObs.observe(box);
  }).catch(function () {});
  return box;
}
function tgMediaEl(mime, b64, opt) {   /* opt: { hover, alt } */
  opt = opt || {};
  if (mime === "application/x-tgsticker") return tgsEl(b64, opt.hover, opt.alt);
  var src = "data:" + mime + ";base64," + b64;
  if (mime.indexOf("video/") === 0) {
    var v = document.createElement("video"); v.src = src; v.autoplay = true; v.loop = true; v.muted = true; v.playsInline = true; v.setAttribute("playsinline", "");
    return v;
  }
  var im = document.createElement("img"); im.src = src; im.alt = opt.alt || ""; return im;
}
var EMO = {}, EMOBAD = {};   /* آیدی ایموجی پریمیوم → {mime,data} (حافظهٔ مرورگر) */
function fetchEmoji(uid, ids) {
  var need = []; ids.forEach(function (i) { if (!EMO[i] && !EMOBAD[i] && need.indexOf(i) < 0) need.push(i); });
  var chain = Promise.resolve();
  for (var p = 0; p < need.length; p += 30) (function (part) {
    chain = chain.then(function () {
      return api("users/" + uid + "/emoji", { ids: part }).then(function (r) {
        var it = (r.status === 200 && r.j.items) || {};
        part.forEach(function (i) { if (it[i]) EMO[i] = it[i]; else EMOBAD[i] = 1; });
      });
    });
  })(need.slice(p, p + 30));
  return chain;
}
function hydrateEmoji(uid, root) {   /* جای هر ایموجی پریمیوم (span با data-eid) شکل اصلی‌اش را می‌گذارد */
  var els = Array.prototype.slice.call(root.querySelectorAll("[data-eid]:not([data-done])"));
  if (!els.length) return;
  fetchEmoji(uid, els.map(function (e) { return e.getAttribute("data-eid"); })).then(function () {
    els.forEach(function (e) {
      var d = EMO[e.getAttribute("data-eid")]; e.setAttribute("data-done", "1");
      if (d) { e.textContent = ""; e.appendChild(tgMediaEl(d.mime, d.data, { alt: e.getAttribute("data-alt") || "" })); }
    });
  });
}
function richText(m) {   /* متن پیام با ایموجی‌های پریمیوم (offset/length بر اساس UTF-16 است، همان‌طور که جاوااسکریپت می‌شمارد) */
  var d = mk("div", "mtext"), t = m.text || "", pos = 0;
  var en = (m.ents || []).filter(function (e) { return e[0] >= 0 && e[1] > 0 && e[0] + e[1] <= t.length; }).sort(function (a, b) { return a[0] - b[0]; });
  if (!en.length) { d.textContent = t; return d; }
  en.forEach(function (e) {
    if (e[0] < pos) return;
    if (e[0] > pos) d.appendChild(document.createTextNode(t.slice(pos, e[0])));
    var ch = t.slice(e[0], e[0] + e[1]), sp = mk("span", "cemo", ch); sp.setAttribute("data-eid", e[2]); sp.setAttribute("data-alt", ch);
    d.appendChild(sp); pos = e[0] + e[1];
  });
  if (pos < t.length) d.appendChild(document.createTextNode(t.slice(pos)));
  return d;
}
function makeEditor() {   /* باکس پیام: contenteditable تا ایموجی پریمیوم داخل متن دیده شود؛ همان API یک textarea (value/placeholder/disabled) را دارد */
  var ed = document.createElement("div"); ed.className = "inp ced"; ed.contentEditable = "true"; ed.setAttribute("role", "textbox"); ed.maxLength = 4096;
  function ser() {
    var text = "", ents = [];
    (function walk(n) {
      for (var c = n.firstChild; c; c = c.nextSibling) {
        if (c.nodeType === 3) text += c.nodeValue.replace(/\u200b/g, "");
        else if (c.nodeType === 1) {
          if (c.tagName === "BR") text += "\n";
          else if (c.getAttribute("data-eid")) { var alt = c.getAttribute("data-alt") || "🙂"; ents.push([text.length, alt.length, c.getAttribute("data-eid")]); text += alt; }
          else { if (/^(DIV|P)$/.test(c.tagName) && text && text.slice(-1) !== "\n") text += "\n"; walk(c); }
        }
      }
    })(ed);
    return { text: text, ents: ents };
  }
  Object.defineProperty(ed, "value", { get: function () { return ser().text; }, set: function (v) { ed.textContent = v || ""; } });
  Object.defineProperty(ed, "placeholder", { get: function () { return ed.getAttribute("data-ph") || ""; }, set: function (v) { ed.setAttribute("data-ph", v); } });
  Object.defineProperty(ed, "disabled", { get: function () { return ed.contentEditable === "false"; }, set: function (b) { ed.contentEditable = b ? "false" : "true"; ed.style.opacity = b ? ".6" : ""; } });
  ed.ents = function () { return ser().ents; };
  ed.insertEmoji = function (eid, alt) {   /* ایموجی پریمیوم را جای مکان‌نما می‌گذارد */
    var sp = mk("span", "cemo cemo-ed", alt); sp.contentEditable = "false"; sp.setAttribute("data-eid", eid); sp.setAttribute("data-alt", alt);
    var frag = document.createDocumentFragment(); frag.appendChild(sp); var z = document.createTextNode("\u200b"); frag.appendChild(z);
    ed.focus(); var sel = window.getSelection(), r;
    if (sel.rangeCount && ed.contains(sel.anchorNode)) r = sel.getRangeAt(0); else { r = document.createRange(); r.selectNodeContents(ed); r.collapse(false); }
    r.deleteContents(); r.insertNode(frag); r.setStartAfter(z); r.collapse(true); sel.removeAllRanges(); sel.addRange(r);
    return sp;
  };
  ed.addEventListener("input", function () { if (!ed.querySelector("[data-eid]") && !ed.textContent.replace(/\u200b/g, "")) ed.innerHTML = ""; });
  return ed;
}

/* ───── مدیریت کاربران ───── */
function loadUsers() {
  api("users", { q: $("u-search").value }).then(function (r) {
    var data = r.j; if (!data || !data.users) return;
    var list = $("u-list"); list.innerHTML = "";
    $("u-count").textContent = data.total ? ("تعداد: " + data.total + (data.total > data.users.length ? " (۲۰۰ مورد اول نمایش داده شد؛ جستجو کن)" : "")) : "کاربری پیدا نشد.";
    data.users.forEach(function (u) {
      var row = mk("div", "urow"), info = mk("div", "info");
      info.appendChild(mk("b", "", u.name));
      info.appendChild(mk("span", "muted", u.username ? "@" + u.username : u.id));
      info.appendChild(badge(u.status));
      var btn = mk("button", "btn", "ورود به اکانت");
      btn.addEventListener("click", function () { openUser(u.id); });
      row.appendChild(info); row.appendChild(btn); list.appendChild(row);
    });
  });
}
function openUser(id) {
  api("users/" + id).then(function (r) {
    var u = r.j;
    if (r.status !== 200) { alert(u.error || "خطا"); return; }
    var d = $("u-detail"); d.innerHTML = "";
    var back = mk("button", "btn red", "بازگشت");
    back.addEventListener("click", function () { d.style.display = "none"; $("u-list").style.display = "block"; $("u-search").style.display = "block"; $("u-count").style.display = "block"; loadUsers(); });
    d.appendChild(back); d.appendChild(mk("h3", "", u.name));

    var err = mk("div", "d-err");
    var rows = [["آیدی", u.id], ["یوزرنیم", u.username ? "@" + u.username : "ندارد"], ["شماره", u.phone || "ندارد"],
                ["موجودی", Number(u.balance).toLocaleString() + " میلی‌آمپر"], ["تاریخ عضویت", u.join_date || "نامشخص"], ["بلاک", u.blocked ? "بله" : "خیر"]];
    rows.forEach(function (x) { var e = mk("div", "drow"); e.appendChild(mk("b", "", x[0])); e.appendChild(mk("span", "", x[1])); d.appendChild(e); });
    var st = mk("div", "drow"); st.appendChild(mk("b", "", "وضعیت سلف")); st.appendChild(badge(u.status)); d.appendChild(st);
    d.appendChild(err);

    function act(path, body) {
      err.style.display = "none";
      api("users/" + id + path, body || {}).then(function (r) {
        if (r.status === 200) openUser(id); else { err.textContent = r.j.error || "خطا"; err.style.display = "block"; }
      });
    }
    var acts = mk("div", "actions");
    var chargeAmt = mk("input", "inp"); chargeAmt.type = "number"; chargeAmt.placeholder = "مقدار میلی‌آمپر"; chargeAmt.style.maxWidth = "160px";
    var chargeBtn = mk("button", "btn sm green", "💳 شارژ");
    var deductBtn = mk("button", "btn sm orange", "➖ کسر شارژ");
    function doFund(sign) {
      var n = parseInt(chargeAmt.value, 10);
      if (!n || n <= 0) { err.textContent = "یک عدد مثبت وارد کن."; err.style.display = "block"; return; }
      act("/balance", { amount: sign * n });
    }
    chargeBtn.addEventListener("click", function () { doFund(1); });
    deductBtn.addEventListener("click", function () { doFund(-1); });
    var blockBtn = mk("button", "btn sm " + (u.blocked ? "green" : "red"), u.blocked ? "✅ انبلاک" : "🚫 بلاک");
    blockBtn.addEventListener("click", function () { act("/block"); });
    var statusBtn = mk("button", "btn sm gray", u.status === "active" ? "⏸ خاموش کردن سلف" : "▶️ روشن کردن سلف");
    statusBtn.addEventListener("click", function () { act("/status", { action: u.status === "active" ? "pause" : "activate" }); });
    acts.appendChild(chargeAmt); acts.appendChild(chargeBtn); acts.appendChild(deductBtn); acts.appendChild(blockBtn); acts.appendChild(statusBtn);
    d.appendChild(acts);
    d.appendChild(mk("h3", "", "💬 چت‌های اکانت تلگرام"));
    var chatBox = mk("div", "chatbox"), tgBtn = mk("button", "btn green", "🔐 ورود به تلگرام"); tgBtn.type = "button"; tgBtn.style.margin = "12px"; chatBox.appendChild(tgBtn); d.appendChild(chatBox);
    tgBtn.addEventListener("click", function () {   /* تا وقتی این دکمه زده نشود هیچ درخواستی به تلگرام/سلف کاربر فرستاده نمی‌شود */
    tgBtn.disabled = true; chatBox.innerHTML = ""; chatBox.appendChild(mk("p", "muted", "در حال ورود و خواندن چت‌ها…"));
    api("users/" + id + "/chats", { offset: 0, limit: 10 }).then(function (r) {
      chatBox.innerHTML = "";
      if (r.status !== 200) { chatBox.appendChild(mk("div", "d-err", r.j.error || "خطا")); chatBox.firstChild.style.display = "block"; return; }
      var all = r.j.chats || [];
      if (!all.length) { chatBox.appendChild(mk("p", "muted", "چتی پیدا نشد.")); return; }
      /* پوشه‌های ثبت‌شده در خودِ اکانت؛ اگر نداشت، پوشه‌های پیش‌فرض (پیوی/گروه/کانال/ربات) */
      var CA = { list: all, off: all.length, done: r.j.more === false || all.length < 10, busy: false, loaded: true }, CF = {};   /* صفحه‌بندی چت‌ها: ۱۰ تا ۱۰ تا */
      var TGF = r.j.folders || [], FOLDERS;
      if (TGF.length) { FOLDERS = [["all", "همه"]]; TGF.forEach(function (f) { var k = "f" + f.id; CF[k] = { id: f.id, list: [], off: 0, done: false, busy: false, loaded: false }; FOLDERS.push([k, f.title || "پوشه"]); }); }
      else FOLDERS = [["all", "همه"], ["private", "پیوی"], ["group", "گروه"], ["channel", "کانال"], ["bot", "ربات"]];
      function curS() { return CF[cur] || CA; }
      function folderOf(c) { return c.type === "supergroup" ? "group" : c.type; }
      var cur = "all", tabs = mk("div", "chips ftabs"), listEl = mk("div", "clist");
      /* ───── عکس پروفایل چت‌ها (تنبل: فقط وقتی ردیف دیده شد؛ حداکثر ۳ درخواست هم‌زمان) ───── */
      var AVCOL = ["#e17076", "#e5a24d", "#a695e7", "#7bc862", "#6ec9cb", "#65aadd", "#ee7aae", "#6a9a4a"];
      var PQ = [], PACT = 0, PFAIL = 0, PCACHE = {};
      function avInit(t) { var m = (t || "").replace(/^[^A-Za-z0-9\u0600-\u06FF\u00C0-\uFFFF]+/, ""); return (m ? Array.from(m)[0] : "؟").toUpperCase(); }
      function setAv(el, url) { var im = document.createElement("img"); im.alt = ""; im.src = url; im.addEventListener("load", function () { el.textContent = ""; el.appendChild(im); }); }
      function pumpPhotos() {
        while (PACT < 3 && PQ.length && PFAIL < 3) {
          (function (j) {
            if (!j.el.isConnected) return;
            if (PCACHE[j.c.id] !== undefined) { if (PCACHE[j.c.id]) setAv(j.el, PCACHE[j.c.id]); return; }
            PACT++;
            api("users/" + id + "/chatphoto", { chat: j.c.id }).then(function (r) {
              if (r.status === 200 && r.j.ok) {
                PFAIL = 0;
                var u = r.j.data ? "data:" + (r.j.mime || "image/jpeg") + ";base64," + r.j.data : "";
                PCACHE[j.c.id] = u; if (u) setAv(j.el, u);
              } else PFAIL++;
            }).catch(function () { PFAIL++; }).then(function () { PACT--; pumpPhotos(); });
          })(PQ.shift());
        }
      }
      var avObs = ("IntersectionObserver" in window) ? new IntersectionObserver(function (es) {
        es.forEach(function (en) {
          if (!en.isIntersecting) return;
          avObs.unobserve(en.target);
          PQ.push({ c: en.target._chat, el: en.target }); pumpPhotos();
        });
      }, { rootMargin: "200px" }) : null;
      function chatAvatar(c) {
        var a = mk("div", "cav", avInit(c.title));
        a.style.background = AVCOL[Math.abs(Number(c.id) || 0) % AVCOL.length];
        a._chat = c;
        if (PCACHE[c.id]) setAv(a, PCACHE[c.id]);
        else if (avObs) avObs.observe(a);
        else { PQ.push({ c: c, el: a }); pumpPhotos(); }
        return a;
      }
      var q = "", sbar = mk("div", "csearch"), sin = document.createElement("input");
      sin.className = "inp"; sin.type = "search"; sin.placeholder = "🔍 جستجو"; sin.autocomplete = "off";
      sin.addEventListener("input", function () { q = sin.value.trim().toLowerCase(); draw(); });
      sbar.appendChild(sin);
      function modal(title, fields, okLabel, cb) {   /* پنجرهٔ ساده‌ی فرم؛ مقدارها به cb داده می‌شود */
        var ov = mk("div", "fwd-ov"), bx = mk("div", "fwd-box"), inps = {};
        bx.appendChild(mk("h4", "", title));
        fields.forEach(function (f) {
          var w = mk("div", "mf"), el;
          if (f.type === "textarea") { el = document.createElement("textarea"); el.rows = 5; }
          else { el = document.createElement("input"); el.type = f.type || "text"; }
          if (f.ph) el.placeholder = f.ph;
          if (f.type === "checkbox") { el.checked = !!f.val; var l0 = mk("label", "", ""); l0.appendChild(el); l0.appendChild(document.createTextNode(" " + f.label)); w.appendChild(l0); }
          else { if (f.val) el.value = f.val; w.appendChild(mk("label", "", f.label)); w.appendChild(el); }
          inps[f.k] = el; bx.appendChild(w);
        });
        var bb = mk("div", "mbtns"), ok = mk("button", "btn green", okLabel || "تأیید"), no = mk("button", "btn gray", "انصراف"); ok.type = no.type = "button";
        ok.addEventListener("click", function () { var v = {}; Object.keys(inps).forEach(function (k) { v[k] = inps[k].type === "checkbox" ? inps[k].checked : inps[k].value; }); ov.remove(); cb(v); });
        no.addEventListener("click", function () { ov.remove(); });
        bb.appendChild(ok); bb.appendChild(no); bx.appendChild(bb); ov.appendChild(bx); document.body.appendChild(ov);
        ov.addEventListener("click", function (e) { if (e.target === ov) ov.remove(); });
        var f0 = bx.querySelector("input,textarea"); if (f0) f0.focus();
        return { close: function () { ov.remove(); }, box: bx };
      }
      function listModal(title, rows) {   /* rows: [[html-متن، کلیک یا null]] */
        var ov = mk("div", "fwd-ov"), bx = mk("div", "fwd-box cmenu"), ls = mk("div", "fwd-list");
        bx.appendChild(mk("h4", "", title)); bx.appendChild(ls); ov.appendChild(bx); document.body.appendChild(ov);
        ov.addEventListener("click", function (e) { if (e.target === ov) ov.remove(); });
        rows.forEach(function (r) { var d = mk("div", r[2] || "", r[0]); if (r[1]) d.addEventListener("click", function () { ov.remove(); r[1](); }); ls.appendChild(d); });
        return ov;
      }
      /* عضویت در چت با لینک/یوزرنیم */
      var jb = mk("button", "chbtn", "➕"); jb.type = "button"; jb.title = "عضویت در گروه/کانال با لینک یا یوزرنیم"; jb.style.margin = "0 6px";
      jb.addEventListener("click", function () {
        modal("➕ عضویت در چت", [{ k: "t", label: "لینک دعوت یا یوزرنیم", ph: "https://t.me/+xxxx  یا  @username" }], "عضویت", function (v) {
          if (!v.t.trim()) return;
          api("users/" + id + "/chatact", { action: "join", chat: v.t.trim() }).then(function (r) {
            if (r.status !== 200) { alert(r.j.error || "خطا"); return; }
            if (!all.some(function (x) { return x.id === r.j.id; })) all.unshift({ id: r.j.id, title: r.j.title, type: r.j.type, username: r.j.username, unread: 0, last: "", lm: "", lt: Math.floor(Date.now() / 1000), lo: false });
            draw(); alert("✅ عضو «" + r.j.title + "» شد.");
          });
        });
      });
      sbar.appendChild(jb);
      var wide = window.matchMedia("(min-width: 1100px)"), curCid = null;
      var lcol = mk("div", "lcol"), ph = mk("div", "cph");
      ph.appendChild(mk("span", "", "برای شروع، یک چت را انتخاب کن"));
      function tIcon(c) { return c.type === "channel" ? "📢 " : (c.type === "group" || c.type === "supergroup") ? "👥 " : c.type === "bot" ? "🤖 " : ""; }
      function markSel(id) { curCid = id; listEl.querySelectorAll(".crow").forEach(function (r) { r.classList.toggle("sel", id !== null && r._cid === id); }); }
      function onWide() {
        chatBox.classList.toggle("split", wide.matches);
        var open = chatView.style.display !== "none";
        if (wide.matches) { lcol.style.display = ""; ph.style.display = open ? "none" : "flex"; if (open) chatView.style.display = "flex"; }
        else { ph.style.display = "none"; lcol.style.display = open ? "none" : ""; if (open) chatView.style.display = "block"; }
      }
      function chatSub(c) { return (c.username ? "@" + c.username + " · " : "") + (CTYPES[c.type] || c.type); }
      function nameCol(n) { var h = 0, t = String(n || ""); for (var k = 0; k < t.length; k++) h = (h * 31 + t.charCodeAt(k)) | 0; return AVCOL[Math.abs(h) % AVCOL.length]; }
      function listTime(ts) {
        var d = new Date(ts * 1000), n = new Date(), df = (n - d) / 864e5;
        if (d.toDateString() === n.toDateString()) return d.toLocaleTimeString("fa-IR", { hour: "2-digit", minute: "2-digit" });
        if (df < 7) return d.toLocaleDateString("fa-IR", { weekday: "short" });
        return d.toLocaleDateString("fa-IR", d.getFullYear() === n.getFullYear() ? { day: "numeric", month: "short" } : { year: "2-digit", day: "numeric", month: "short" });
      }
      function dayLabel(ts) {
        var d = new Date(ts * 1000), n = new Date(), y = new Date(n.getTime() - 864e5);
        if (d.toDateString() === n.toDateString()) return "امروز";
        if (d.toDateString() === y.toDateString()) return "دیروز";
        return d.toLocaleDateString("fa-IR", d.getFullYear() === n.getFullYear() ? { day: "numeric", month: "long" } : { year: "numeric", day: "numeric", month: "long" });
      }
      function draw() {
        listEl.innerHTML = "";
        var qq = q.replace(/^@/, "");
        var rows = curS().list.filter(function (c) { return (cur === "all" || CF[cur] || folderOf(c) === cur) && (!q || (c.title || "").toLowerCase().indexOf(q) >= 0 || (c.username || "").toLowerCase().indexOf(qq) >= 0); });
        if (!rows.length) listEl.appendChild(mk("p", "muted", curS().loaded ? "چتی در این پوشه نیست." : "در حال خواندن چت‌های پوشه…"));
        rows.forEach(function (c, i) {
          var row = mk("div", "crow" + (c.id === curCid ? " sel" : "")), mid = mk("div", "cmid"); row._cid = c.id;
          var top = mk("div", "ctop"), bot = mk("div", "cbot");
          top.appendChild(mk("b", "ctitle", (c.pin ? "📌 " : "") + tIcon(c) + c.title));
          if (c.lt) top.appendChild(mk("span", "ctime" + (c.unread ? " un" : ""), listTime(c.lt)));
          var pv = c.last || (c.lm ? (MEDIA[c.lm] || c.lm) : ""), sb2 = mk("span", "csub", pv ? "" : chatSub(c));
          if (pv) { if (c.lo) sb2.appendChild(mk("span", "me", "شما: ")); sb2.appendChild(document.createTextNode(c.last ? pv : "📎 " + pv)); }
          bot.appendChild(sb2);
          if (c.unread) bot.appendChild(mk("span", "cunread", c.unread > 999 ? "999+" : String(c.unread)));
          mid.appendChild(top); mid.appendChild(bot);
          row.appendChild(chatAvatar(c)); row.appendChild(mid);
          row.addEventListener("click", function () { openChat(c); });
          listEl.appendChild(row);
        });
        if (!curS().done && curS().loaded) { var mbx = mk("button", "btn gray", "⬇️ چت‌های بیشتر"); mbx.type = "button"; mbx.style.cssText = "margin:8px auto;display:block"; mbx.addEventListener("click", moreChats); listEl.appendChild(mbx); }
      }
      function moreChats() {
        var S = curS(); if (S.busy || S.done) return; S.busy = true;
        api("users/" + id + "/chats", { offset: S.off, limit: 10, folder: S.id || 0 }).then(function (r) {
          S.busy = false;
          if (r.status !== 200) { alert(r.j.error || "خطا"); return; }
          S.loaded = true;
          var nx = r.j.chats || []; S.off += nx.length; if (nx.length < 10 || r.j.more === false) S.done = true;
          var have = {}; S.list.forEach(function (x) { have[x.id] = 1; });
          nx.forEach(function (x) { if (!have[x.id]) S.list.push(x); });
          var st = listEl.scrollTop; draw(); listEl.scrollTop = st;
          if (!S.done && (cur === "all" || CF[cur]) && !q && listEl.clientHeight > 0 && listEl.scrollHeight <= listEl.clientHeight + 20) moreChats();
        });
      }
      listEl.addEventListener("scroll", function () { if (!curS().done && !curS().busy && curS().loaded && listEl.scrollTop + listEl.clientHeight >= listEl.scrollHeight - 80) moreChats(); });
      FOLDERS.forEach(function (f) {
        var un = CF[f[0]] ? 0 : all.filter(function (c) { return c.unread && (f[0] === "all" || folderOf(c) === f[0]); }).length;
        var t = mk("button", "chip" + (f[0] === cur ? " on" : ""), f[1]);
        if (un) t.appendChild(mk("span", "tabbadge", String(un)));
        t.addEventListener("click", function () {
          cur = f[0]; tabs.querySelectorAll(".chip").forEach(function (x) { x.classList.remove("on"); }); t.classList.add("on"); draw();
          if (CF[cur] && !CF[cur].loaded) moreChats();   /* چت‌های پوشهٔ اکانت فقط وقتی تب باز شد خوانده می‌شود */
        });
        tabs.appendChild(t);
      });
      var chatView = mk("div", "cview"); chatView.style.display = "none";
      function openChat(c) {
        if (!wide.matches) lcol.style.display = "none"; ph.style.display = "none"; chatView.style.display = wide.matches ? "flex" : "block"; markSel(c.id); chatView.innerHTML = "";
        var bk = mk("button", "chbtn", "←"); bk.type = "button"; bk.title = "بازگشت به چت‌ها";
        bk.addEventListener("click", function () { chatView.style.display = "none"; lcol.style.display = ""; ph.style.display = wide.matches ? "flex" : "none"; markSel(null); });
        var rf = mk("button", "chbtn", "🔄"); rf.type = "button"; rf.title = "به‌روزرسانی";
        var head = mk("div", "chead"), hm = mk("div", "cmid");
        hm.appendChild(mk("b", "ctitle", tIcon(c) + c.title)); hm.appendChild(mk("span", "csub", chatSub(c)));
        var mn = mk("button", "chbtn", "⋮"); mn.type = "button"; mn.title = "امکانات چت";
        head.appendChild(bk); head.appendChild(chatAvatar(c)); head.appendChild(hm); head.appendChild(rf); head.appendChild(mn);
        chatView.appendChild(head);
        var mwrap = mk("div", "mwrap"), box = mk("div", "msgs"), tob = mk("button", "tobot", "↓");
        tob.type = "button"; tob.title = "رفتن به آخرین پیام"; tob.style.display = "none";
        mwrap.appendChild(box); mwrap.appendChild(tob); chatView.appendChild(mwrap);
        box.addEventListener("scroll", function () { tob.style.display = (box.scrollHeight - box.scrollTop - box.clientHeight > 240) ? "flex" : "none"; });
        tob.addEventListener("click", function () { if (box.scrollTo) box.scrollTo({ top: box.scrollHeight, behavior: "smooth" }); else box.scrollTop = box.scrollHeight; });
        var comp = mk("div", "composer"), ta = makeEditor(), sb = mk("button", "btn green cb-send", "➤"); sb.title = "ارسال"; sb.type = "button";
        ta.rows = 2; ta.placeholder = "پیام متنی…"; ta.maxLength = 4096;
        var cerr = mk("div", "d-err");
        var fi = document.createElement("input"); fi.type = "file"; fi.accept = "image/jpeg,image/png,image/webp,image/gif,video/mp4,video/quicktime,video/webm,video/x-matroska,audio/*,.mp4,.mov,.m4v,.webm,.mkv,.jpg,.jpeg,.png,.webp,.gif,.mp3,.m4a,.aac,.ogg,.oga,.opus,.wav,.flac"; fi.style.display = "none";
        var ab = mk("button", "btn gray cb-att", "📎"); ab.title = "پیوست عکس، ویدیو، موزیک یا فایل صوتی"; ab.type = "button";
        var mb = mk("button", "btn gray cb-mic", "🎤"); mb.title = "ضبط و ارسال ویس"; mb.type = "button";
        var prev = mk("div", "attach-prev"), pbox = mk("div", "pbox"), ptxt = mk("div", "ptxt"), pbar = mk("div", "pbar"), pfill = document.createElement("i");
        pbar.appendChild(pfill); pbox.appendChild(ptxt); pbox.appendChild(pbar);
        comp.appendChild(ab); comp.appendChild(mb); comp.appendChild(ta); comp.appendChild(sb); comp.appendChild(fi);
        chatView.appendChild(cerr); chatView.appendChild(prev); chatView.appendChild(pbox); chatView.appendChild(comp);
        var replyTo = null, editing = null, rbar = mk("div", "rbar"), rtxt = mk("b", "", ""), rx0 = mk("button", "", "✖"); rx0.type = "button"; rbar.appendChild(rtxt); rbar.appendChild(rx0);
        chatView.insertBefore(rbar, comp);
        function clearMode() { replyTo = null; editing = null; rbar.style.display = "none"; }
        rx0.addEventListener("click", function () { if (editing) ta.value = ""; clearMode(); });
        function startReply(m) { clearMode(); replyTo = m; rtxt.textContent = "↩️ پاسخ به: " + (m.text || (MEDIA[m.media] || m.media) || "پیام").slice(0, 60); rbar.style.display = "flex"; ta.focus(); }
        function startEdit(m) { clearMode(); editing = m; ta.value = m.text || ""; rtxt.textContent = "✏️ ویرایش پیام"; rbar.style.display = "flex"; ta.focus(); }
        function note2(t) { cerr.textContent = t; cerr.style.display = "block"; cerr.style.background = "#e3f7c4"; cerr.style.color = "#1b5e20"; clearTimeout(note2._t); note2._t = setTimeout(function () { cerr.style.display = "none"; cerr.style.background = ""; cerr.style.color = ""; }, 4000); }
        function ca(body, ok) { cerr.style.display = "none"; return api("users/" + id + "/chatact", Object.assign({ chat: c.id }, body)).then(function (r) { if (r.status === 200) { if (ok) ok(r.j); } else { cerr.textContent = r.j.error || "خطا"; cerr.style.display = "block"; } }); }
        var priv = c.type === "private" || c.type === "bot";
        mn.addEventListener("click", function () {
          var rows = [
            ["🔍 جست‌وجو در پیام‌های این چت", function () {
              modal("🔍 جست‌وجو در چت", [{ k: "q", label: "عبارت", ph: "کلمه یا جمله…" }], "جست‌وجو", function (v) {
                if (!v.q.trim()) return;
                ca({ action: "search", q: v.q.trim() }, function (j) {
                  var rs = (j.results || []).map(function (m) { var d = new Date(m.t * 1000).toLocaleString("fa-IR"); return [(m.out ? "شما" : (m.from || "—")) + ": " + (m.text || "📎") + "  ·  " + d, null, "srch-r"]; });
                  listModal("نتایج «" + v.q.trim() + "» (" + rs.length + ")", rs.length ? rs : [["نتیجه‌ای پیدا نشد.", null]]);
                });
              });
            }],
            ["ℹ️ اطلاعات چت", function () {
              ca({ action: "info" }, function (j) {
                var i = j.info || {}, L = [["شناسه: " + i.id], ["نام: " + (i.title || "—")], ["نوع: " + (CTYPES[i.type] || i.type)]];
                if (i.username) L.push(["یوزرنیم: @" + i.username]); if (i.members) L.push(["تعداد اعضا: " + i.members]); if (i.about) L.push(["توضیحات: " + i.about]);
                if (i.verified) L.push(["✔️ تأییدشده"]); if (i.scam) L.push(["⚠️ برچسب اسکم"]); if (i.restricted) L.push(["⛔ محدودشده"]);
                listModal("ℹ️ اطلاعات چت", L.map(function (x) { return [x[0], null, "srch-r"]; }));
              });
            }],
            ["📊 ارسال نظرسنجی", function () {
              modal("📊 نظرسنجی جدید", [{ k: "q", label: "سؤال" }, { k: "o", label: "گزینه‌ها (هر خط یک گزینه، ۲ تا ۱۰)", type: "textarea" }, { k: "a", label: "ناشناس", type: "checkbox", val: true }, { k: "m", label: "اجازهٔ چند پاسخ", type: "checkbox" }], "ارسال", function (v) {
                ca({ action: "poll", question: v.q, options: v.o.split("\n"), anon: v.a, multi: v.m }, function () { note2("📊 نظرسنجی ارسال شد."); load(); });
              });
            }]
          ];
          if (priv) { rows.push(["🚫 بلاک کردن", function () { if (confirm("این کاربر بلاک شود؟")) ca({ action: "block" }, function () { note2("🚫 بلاک شد."); }); }]); rows.push(["♻️ رفع بلاک", function () { ca({ action: "unblock" }, function () { note2("♻️ آنبلاک شد."); }); }]); }
          else rows.push(["🚪 ترک این چت", function () { if (confirm("اکانت از «" + c.title + "» خارج شود؟")) ca({ action: "leave" }, function () { all.splice(all.indexOf(c), 1); draw(); chatView.style.display = "none"; lcol.style.display = ""; ph.style.display = wide.matches ? "flex" : "none"; markSel(null); }); }]);
          listModal(tIcon(c) + c.title, rows);
        });
        function pickChat(cb) {
          var ov = mk("div", "fwd-ov"), bx = mk("div", "fwd-box"), q = document.createElement("input"), ls = mk("div", "fwd-list");
          q.placeholder = "جست‌وجوی چت…"; bx.appendChild(mk("h4", "", "↪️ فوروارد به…")); bx.appendChild(q); bx.appendChild(ls); ov.appendChild(bx); document.body.appendChild(ov);
          function fill() { ls.innerHTML = ""; var t = q.value.trim().toLowerCase(); all.filter(function (x) { return !t || (x.title || "").toLowerCase().indexOf(t) >= 0 || (x.username || "").toLowerCase().indexOf(t) >= 0; }).slice(0, 200).forEach(function (x) { var d = mk("div", "", tIcon(x) + x.title); d.addEventListener("click", function () { ov.remove(); cb(x); }); ls.appendChild(d); }); }
          q.addEventListener("input", fill); ov.addEventListener("click", function (e) { if (e.target === ov) ov.remove(); }); fill(); q.focus();
        }
        var att = null, sending = false, prevUrl = "";   /* att = { file, kind, w, h, d } */
        var CHUNK = 384 * 1024, MAXB = { photo: 10 * 1048576, video: 50 * 1048576, animation: 15 * 1048576, voice: 15 * 1048576, audio: 50 * 1048576 }, KLBL = { photo: "عکس", video: "ویدیو", animation: "گیف", voice: "ویس", audio: "موزیک" };
        function showErr(t) { cerr.textContent = t; cerr.style.display = "block"; }
        function clearAtt() {
          att = null; fi.value = ""; prev.style.display = "none"; prev.innerHTML = "";
          if (prevUrl) { try { URL.revokeObjectURL(prevUrl); } catch (e) {} prevUrl = ""; }
          ta.placeholder = "پیام متنی…"; ta.maxLength = 4096;
        }
        function fileKind(f) {
          var n = (f.name || "").toLowerCase(), t = f.type || "";
          if (/\.gif$/.test(n) || t === "image/gif") return "animation";
          if (/\.(jpe?g|png|webp)$/.test(n) || /^image\/(jpeg|png|webp)$/.test(t)) return "photo";
          if (/\.(mp3|m4a|aac|ogg|oga|opus|wav|flac|weba)$/.test(n) || /^audio\//.test(t)) return "audio";
          if (/\.(mp4|mov|m4v|webm|mkv)$/.test(n) || /^video\/(mp4|quicktime|webm|x-matroska|x-m4v)$/.test(t)) return "video";
          return "";
        }
        function probe(f, kind) {   /* ابعاد و مدت را مرورگر می‌خواند تا ویدیو در تلگرام درست (نه مربعی/بی‌مدت) نمایش داده شود */
          return new Promise(function (res) {
            var u = URL.createObjectURL(f), done = false;
            function fin(o) { if (done) return; done = true; try { URL.revokeObjectURL(u); } catch (e) {} res(o); }
            setTimeout(function () { fin({ w: 0, h: 0, d: 0 }); }, 4000);
            if (kind === "audio" || kind === "voice") { var au = document.createElement("audio"); au.preload = "metadata"; au.onloadedmetadata = function () { fin({ w: 0, h: 0, d: isFinite(au.duration) ? Math.round(au.duration) : 0 }); }; au.onerror = function () { fin({ w: 0, h: 0, d: 0 }); }; au.src = u; }
            else if (kind !== "video") { var im = new Image(); im.onload = function () { fin({ w: im.naturalWidth, h: im.naturalHeight, d: 0 }); }; im.onerror = function () { fin({ w: 0, h: 0, d: 0 }); }; im.src = u; }
            else { var v = document.createElement("video"); v.preload = "metadata"; v.muted = true; v.onloadedmetadata = function () { fin({ w: v.videoWidth, h: v.videoHeight, d: Math.round(v.duration) || 0 }); }; v.onerror = function () { fin({ w: 0, h: 0, d: 0 }); }; v.src = u; }
          });
        }
        function pick(f, forceKind) {
          cerr.style.display = "none"; if (!f || sending) return;
          var kind = forceKind || fileKind(f);
          if (!kind) { showErr("فقط عکس (JPG/PNG/WEBP)، گیف (GIF)، ویدیو (MP4/MOV/WEBM/MKV) و صوت (MP3/M4A/OGG/WAV/FLAC) قابل ارسال است."); fi.value = ""; return; }
          if (f.size > MAXB[kind]) { showErr(KLBL[kind] + " نباید بیشتر از " + (MAXB[kind] / 1048576) + " مگابایت باشد (فایل شما " + fmtBytes(f.size) + " است)."); fi.value = ""; return; }
          clearAtt(); att = { file: f, kind: kind, w: 0, h: 0, d: 0 };
          probe(f, kind).then(function (m) { if (att && att.file === f) { att.w = m.w; att.h = m.h; att.d = m.d; } });
          prevUrl = URL.createObjectURL(f);
          var th, isAu = (kind === "audio" || kind === "voice");
          if (isAu) { th = mk("div", "athumb", kind === "voice" ? "🎤" : "🎵"); } else { th = document.createElement(kind === "video" ? "video" : "img"); th.className = "thumb"; th.src = prevUrl; if (kind === "video") { th.muted = true; th.preload = "metadata"; } }
          var inf = mk("div", "ainfo"); inf.appendChild(mk("b", "", f.name)); inf.appendChild(mk("span", "muted", ({ photo: "🖼 عکس", video: "🎬 ویدیو", animation: "🎞 گیف", voice: "🎤 ویس", audio: "🎵 موزیک" }[kind]) + " — " + fmtBytes(f.size)));
          if (isAu) {
            var pl = document.createElement("audio"); pl.controls = true; pl.src = prevUrl; pl.preload = "metadata"; inf.appendChild(pl);
            if (kind === "audio" || forceKind === "voice") {   /* فایل صوتی را می‌شود به‌جای موزیک، به‌صورت ویس هم فرستاد */
              var lab = mk("label", "muted"); lab.style.cssText = "display:flex;gap:6px;align-items:center;margin-top:4px;cursor:pointer";
              var cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = (kind === "voice");
              cb.addEventListener("change", function () { if (att && att.file === f) att.kind = cb.checked ? "voice" : "audio"; });
              lab.appendChild(cb); lab.appendChild(document.createTextNode("ارسال به‌صورت ویس")); inf.appendChild(lab);
            }
          }
          var x = mk("button", "btn sm red", "✕"); x.type = "button"; x.addEventListener("click", function () { if (!sending) clearAtt(); });
          prev.innerHTML = ""; prev.appendChild(th); prev.appendChild(inf); prev.appendChild(x); prev.style.display = "flex";
          ta.placeholder = "کپشن (اختیاری)…"; ta.maxLength = 1024;
        }
        ab.addEventListener("click", function () { if (!sending && !rec) fi.click(); });
        /* ───── ضبط ویس با میکروفون مرورگر (نیاز به HTTPS و اجازهٔ میکروفون) ───── */
        var rec = null, recTimer = 0, recSec = 0;
        function recStop(cancel) { if (rec) { rec.cancel = !!cancel; try { rec.mr.stop(); } catch (e) {} } }
        function recReset() { clearInterval(recTimer); recTimer = 0; rec = null; mb.classList.remove("rec-on"); mb.textContent = "🎤"; ab.disabled = sending; }
        mb.addEventListener("click", function () {
          if (sending) return;
          if (rec) { recStop(false); return; }
          cerr.style.display = "none";
          if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) || !window.MediaRecorder) { showErr("مرورگر شما ضبط صدا را پشتیبانی نمی‌کند (یا صفحه با HTTPS باز نشده)."); return; }
          navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
            var mt = "", cands = ["audio/ogg;codecs=opus", "audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
            for (var i = 0; i < cands.length; i++) { if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(cands[i])) { mt = cands[i]; break; } }
            var mr = mt ? new MediaRecorder(stream, { mimeType: mt }) : new MediaRecorder(stream), chunks = [];
            rec = { mr: mr, cancel: false }; recSec = 0; clearAtt();
            mr.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
            mr.onstop = function () {
              try { stream.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {}
              var cancelled = rec && rec.cancel, dur = recSec; recReset();
              if (cancelled || !chunks.length) return;
              var type = (mr.mimeType || mt || "audio/webm").split(";")[0], ext = type.indexOf("ogg") >= 0 ? ".ogg" : (type.indexOf("mp4") >= 0 ? ".m4a" : ".webm");
              var blob = new Blob(chunks, { type: type }), f;
              try { f = new File([blob], "voice-" + Date.now() + ext, { type: type }); } catch (e) { f = blob; f.name = "voice-" + Date.now() + ext; }
              pick(f, "voice"); if (att && att.file === f && dur) att.d = dur;
            };
            mr.start(); mb.classList.add("rec-on"); mb.textContent = "⏹ 0:00"; ab.disabled = true;
            recTimer = setInterval(function () {
              recSec++; mb.textContent = "⏹ " + Math.floor(recSec / 60) + ":" + (recSec % 60 < 10 ? "0" : "") + (recSec % 60);
              if (recSec >= 600) recStop(false);   /* سقف ۱۰ دقیقه */
            }, 1000);
          }).catch(function () { showErr("دسترسی به میکروفون داده نشد."); });
        });
        fi.addEventListener("change", function () { pick(fi.files && fi.files[0]); });
        ta.addEventListener("paste", function (e) {   /* چسباندن عکس (Ctrl+V) از کلیپ‌بورد */
          var items = (e.clipboardData && e.clipboardData.items) || [];
          for (var i = 0; i < items.length; i++) if (items[i].kind === "file" && /^image\//.test(items[i].type)) { var f = items[i].getAsFile(); if (f) { e.preventDefault(); if (!f.name || f.name === "image.png") { try { f = new File([f], "paste-" + Date.now() + ".png", { type: f.type }); } catch (x) {} } pick(f); return; } }
          var tx = e.clipboardData && e.clipboardData.getData("text/plain");
          if (tx) { e.preventDefault(); document.execCommand("insertText", false, tx); }   /* فقط متن ساده (بدون استایل) */
        });
        function setBusy(b) { sending = b; sb.disabled = b; ab.disabled = b; mb.disabled = b; ta.disabled = b; }
        function setProg(txt, frac) { pbox.style.display = "block"; ptxt.textContent = txt; pfill.style.width = Math.round((frac || 0) * 100) + "%"; }
        function rndHex(n) { var a = new Uint8Array(n / 2), o = ""; (window.crypto || window.msCrypto).getRandomValues(a); for (var i = 0; i < a.length; i++) o += (a[i] < 16 ? "0" : "") + a[i].toString(16); return o; }
        function readB64(blob) {
          return new Promise(function (res, rej) { var r = new FileReader(); r.onload = function () { res(String(r.result).split(",")[1] || ""); }; r.onerror = function () { rej(new Error("خواندن فایل ناموفق بود.")); }; r.readAsDataURL(blob); });
        }
        function uploadParts(a, up, n) {   /* آپلود تکه‌تکه با ۲ بار تلاش مجدد برای هر تکه */
          function part(i, tries) {
            if (i >= n) return Promise.resolve();
            setProg("در حال آپلود روی سرور… " + Math.round(i / n * 100) + "٪", i / n * 0.8);
            return readB64(a.file.slice(i * CHUNK, (i + 1) * CHUNK)).then(function (b64) {
              return api("users/" + id + "/upload", { up: up, i: i, n: n, data: b64 });
            }).then(function (r) {
              if (r.status !== 200) {
                if (tries < 2 && (r.status === 0 || r.status >= 500)) return part(i, tries + 1);
                throw new Error(r.j.error || "آپلود ناموفق بود.");
              }
              return part(i + 1, 0);
            });
          }
          return part(0, 0);
        }
        function waitJob(job) {   /* تا وقتی سلف ارسال را تمام کند؛ اگر ۶۰ ثانیه برنداشت لغو می‌شود */
          var t0 = Date.now(), pickedAt = 0;
          return new Promise(function (resolve, reject) {
            (function tick() {
              api("users/" + id + "/mediajob", { job: job }).then(function (r) {
                if (r.status !== 200) { reject(new Error(r.j.error || "ارسال ناموفق بود.")); return; }
                if (r.j.done) { resolve(); return; }
                var el = Date.now() - t0;
                if (r.j.queued) {
                  setProg("در انتظار سلف کاربر…", 0.85);
                  if (el > 60000) {
                    api("users/" + id + "/mediajob", { job: job, cancel: true }).then(function (c) {
                      if (c.j && c.j.cancelled) reject(new Error("سلف این کاربر جواب نداد؛ ارسال لغو شد. مطمئن شو وضعیتش «فعال» و ربات‌ها (app.py) روشن‌اند."));
                      else setTimeout(tick, 1500);
                    });
                    return;
                  }
                } else {
                  if (!pickedAt) pickedAt = Date.now();
                  setProg("در حال ارسال به تلگرام…", 0.9);
                  if (Date.now() - pickedAt > 600000) { reject(new Error("ارسال بیش از حد طول کشید؛ وضعیت را در چت ببین.")); return; }
                }
                setTimeout(tick, 1500);
              });
            })();
          });
        }
        function sendMedia() {
          var a = att; if (!a || sending) return;
          cerr.style.display = "none"; setBusy(true);
          var up = rndHex(24), n = Math.max(1, Math.ceil(a.file.size / CHUNK)), cap = ta.value;
          if (cap.length > 1024) { showErr("کپشن بیش از ۱۰۲۴ حرف است."); setBusy(false); return; }
          setProg("در حال آماده‌سازی…", 0);
          uploadParts(a, up, n).then(function () {
            setProg("در حال ارسال به سلف…", 0.82);
            return api("users/" + id + "/sendmedia", { chat: c.id, up: up, n: n, kind: a.kind, name: a.file.name, caption: cap, width: a.w, height: a.h, duration: a.d, title: a.kind === "audio" ? (a.file.name || "").replace(/\.[^.]+$/, "").slice(0, 128) : "" });
          }).then(function (r) {
            if (r.status !== 200) throw new Error(r.j.error || "ارسال ناموفق بود.");
            return waitJob(r.j.job);
          }).then(function () {
            setProg("✅ ارسال شد", 1); setTimeout(function () { pbox.style.display = "none"; }, 1800);
            clearAtt(); ta.value = ""; setBusy(false); load();
          }).catch(function (e) { pbox.style.display = "none"; showErr(e.message || "خطا"); setBusy(false); });
        }

        /* ───── انتخاب ایموجی پریمیوم / استیکر / گیف ───── */
        var eb = mk("button", "btn gray cb-emo", "😊"); eb.type = "button"; eb.title = "ایموجی پریمیوم، استیکر و گیف";
        var pk = mk("div", "picker"); pk.style.display = "none";
        var pkTabs = mk("div", "chips"), pkAdd = mk("div", "padd"), pkSets = mk("div", "chips psets"), pkNote = mk("div", "muted pnote"), pkGrid = mk("div", "pgrid");
        var pkIn = mk("input", "inp"); pkIn.placeholder = "اسم مجموعه یا لینک t.me/addstickers/…"; pkIn.type = "text";
        var pkGo = mk("button", "btn sm gray", "افزودن"); pkGo.type = "button";
        pkAdd.appendChild(pkIn); pkAdd.appendChild(pkGo);
        pk.appendChild(pkTabs); pk.appendChild(pkSets); pk.appendChild(pkAdd); pk.appendChild(pkNote); pk.appendChild(pkGrid);
        pk.addEventListener("mousedown", function (e) { if (e.target.tagName !== "INPUT") e.preventDefault(); });   /* مکان‌نمای باکس پیام نپرد */
        comp.insertBefore(eb, comp.firstChild); chatView.appendChild(pk);
        var TABS = [["emoji", "😀 ایموجی پریمیوم"], ["sticker", "🧩 استیکر"], ["gif", "🎞 گیف"]];
        var pkTab = "", pkReq = 0, TGF = {}, SETS = {}, EXTRA = { emoji: [], sticker: [] }, pkQueue = [], pkTimer = 0, pkIO = null;
        function pkErr(t) { pkNote.textContent = t; pkNote.style.color = "#b3261e"; }
        function pkInfo(t) { pkNote.textContent = (t || "") + (pkTab === "emoji" && SETS.nonPremium ? "  ⚠️ این اکانت پریمیوم نیست؛ ایموجی پریمیوم به‌صورت ایموجی معمولی ارسال می‌شود." : ""); pkNote.style.color = ""; }
        function fillCell(cell, d, mode) { cell.textContent = ""; cell.appendChild(tgMediaEl(d.mime, d.data, { hover: mode !== "gif", alt: cell._it.emoji })); }
        function pkFlush() {
          pkTimer = 0;
          var batch = pkQueue.splice(0, 12); if (!batch.length) return;
          var mode = pkTab, req = pkReq;
          var done = function () { if (pkQueue.length) pkTimer = setTimeout(pkFlush, 60); };
          if (mode === "emoji") {
            fetchEmoji(id, batch.map(function (cl) { return cl._it.key; })).then(function () {
              if (req === pkReq) batch.forEach(function (cl) { var d = EMO[cl._it.key]; if (d) fillCell(cl, d, mode); }); done();
            });
          } else {
            var need = batch.filter(function (cl) { return !TGF[cl._it.key]; });
            var go = need.length ? api("users/" + id + "/tgfiles", { items: need.map(function (cl) { return { key: cl._it.key, fid: cl._it.fid, kind: cl._it.kind }; }) }).then(function (r) {
              var it = (r.status === 200 && r.j.items) || {}; for (var k in it) TGF[k] = it[k];
            }) : Promise.resolve();
            go.then(function () { if (req === pkReq) batch.forEach(function (cl) { var d = TGF[cl._it.key]; if (d) fillCell(cl, d, mode); }); done(); });
          }
        }
        function pkWatch(cell) {
          if (!("IntersectionObserver" in window)) { pkQueue.push(cell); if (!pkTimer) pkTimer = setTimeout(pkFlush, 60); return; }
          pkIO.observe(cell);
        }
        function pkSend(ep, it, label) {
          if (sending) return; cerr.style.display = "none"; setBusy(true); setProg("در حال ارسال " + label + "…", 0.5);
          api("users/" + id + "/" + ep, { chat: c.id, fid: it.fid }).then(function (r) {
            setBusy(false);
            if (r.status === 200) { setProg("✅ ارسال شد", 1); setTimeout(function () { pbox.style.display = "none"; }, 1500); load(); }
            else { pbox.style.display = "none"; showErr(r.j.error || "خطا"); }
          });
        }
        function showItems(items, mode) {
          pkReq++; pkQueue = []; clearTimeout(pkTimer); pkTimer = 0;
          if (pkIO) pkIO.disconnect();
          pkIO = ("IntersectionObserver" in window) ? new IntersectionObserver(function (es) {
            es.forEach(function (e) { if (e.isIntersecting) { pkIO.unobserve(e.target); pkQueue.push(e.target); } });
            if (pkQueue.length && !pkTimer) pkTimer = setTimeout(pkFlush, 60);
          }, { root: pkGrid, rootMargin: "120px" }) : null;
          pkGrid.innerHTML = ""; pkGrid.className = "pgrid" + (mode === "emoji" ? "" : " big"); pkGrid.scrollTop = 0;
          if (!items.length) { pkGrid.appendChild(mk("p", "muted", "موردی نیست.")); return; }
          items.forEach(function (it) {
            var cell = mk("div", "pcell", it.emoji || ""); cell._it = it;
            var d = mode === "emoji" ? EMO[it.key] : TGF[it.key]; if (d) fillCell(cell, d, mode);
            cell.addEventListener("click", function () {
              if (sending) return;
              if (mode === "emoji") { ta.insertEmoji(it.key, it.emoji || "🙂"); hydrateEmoji(id, ta); }
              else pkSend(mode === "gif" ? "sendgif" : "sendsticker", it, mode === "gif" ? "گیف" : "استیکر");
            });
            pkGrid.appendChild(cell); if (!d) pkWatch(cell);
          });
        }
        function openSet(spec, mode, extraChip) {
          var req = ++pkReq; pkInfo("در حال خواندن…"); pkGrid.innerHTML = "";
          api("users/" + id + "/tgset", spec).then(function (r) {
            if (req !== pkReq) return;
            if (r.status !== 200) { pkErr(r.j.error || "خطا"); return; }
            var st = r.j.set;
            if (st && mode !== "gif" && ((mode === "emoji") !== !!st.emoji)) { pkErr(st.emoji ? "این مجموعه ایموجی پریمیوم است؛ از تب «ایموجی پریمیوم» استفاده کن." : "این مجموعه استیکر است؛ از تب «استیکر» استفاده کن."); return; }
            pkInfo(st ? st.title + " — " + r.j.items.length + " مورد" : "");
            if (extraChip && st && !EXTRA[mode].some(function (x) { return x.id === st.id; })) { EXTRA[mode].push({ id: st.id, ah: st.ah, title: st.title }); drawSets(mode, st.id); }
            showItems(r.j.items, mode);
          });
        }
        function chip(label, on, fn) { var b = mk("button", "chip" + (on ? " on" : ""), label); b.type = "button"; b.addEventListener("click", function () { pkSets.querySelectorAll(".chip").forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); fn(); }); pkSets.appendChild(b); return b; }
        function drawSets(mode, activeId) {
          pkSets.innerHTML = "";
          var fixed = mode === "sticker" ? [["🕘 اخیر", { name: "recent" }], ["⭐ علاقه‌مندی", { name: "faved" }]] : [];
          fixed.forEach(function (f, i) { chip(f[0], !activeId && i === 0, function () { openSet(f[1], mode); }); });
          var seen = {}, all = ((SETS[mode] || []).concat(EXTRA[mode]));
          all.forEach(function (s) { if (seen[s.id]) return; seen[s.id] = 1; chip(s.title, s.id === activeId, function () { openSet({ id: s.id, ah: s.ah }, mode); }); });
        }
        function openTab(t) {
          pkTab = t; pkReq++; pkInfo(""); pkGrid.innerHTML = ""; pkSets.innerHTML = "";
          pkTabs.innerHTML = "";
          TABS.forEach(function (x) { var b = mk("button", "chip" + (x[0] === t ? " on" : ""), x[1]); b.type = "button"; b.addEventListener("click", function () { openTab(x[0]); }); pkTabs.appendChild(b); });
          pkAdd.style.display = t === "gif" ? "none" : "flex"; pkSets.style.display = t === "gif" ? "none" : "flex";
          if (t === "gif") { pkInfo("گیف‌های ذخیره‌شدهٔ این اکانت. برای آپلود فایل GIF از دکمهٔ 📎 استفاده کن."); openSet({ name: "gifs" }, "gif"); return; }
          var req = pkReq;
          var load = SETS[t] ? Promise.resolve() : api("users/" + id + "/tgsets", { kind: t }).then(function (r) {
            if (r.status !== 200) throw new Error(r.j.error || "خطا");
            SETS[t] = r.j.sets || []; if (t === "emoji" && r.j.premium === false) SETS.nonPremium = true;
          });
          load.then(function () {
            if (req !== pkReq) return;
            drawSets(t);
            if (t === "sticker") openSet({ name: "recent" }, t);
            else if (SETS[t].length) { pkSets.querySelector(".chip").classList.add("on"); openSet({ id: SETS[t][0].id, ah: SETS[t][0].ah }, t); }
            else pkInfo("مجموعه‌ای نصب نیست؛ اسم یا لینک یک مجموعه را پایین بنویس.");
          }).catch(function (e) { if (req === pkReq) pkErr(e.message || "خطا"); });
        }
        pkGo.addEventListener("click", function () { var v = pkIn.value.trim(); if (v && pkTab !== "gif") { openSet({ short: v }, pkTab, true); } });
        pkIn.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); pkGo.click(); } });
        eb.addEventListener("click", function () {
          if (pk.style.display === "none") { pk.style.display = "block"; openTab(pkTab || "emoji"); } else pk.style.display = "none";
        });
        function loadMedia(m, holder, btn) {
          if (btn) { btn.disabled = true; btn.textContent = "در حال دانلود…"; }
          api("users/" + id + "/media", { chat: c.id, msg: m.id }).then(function (r) {
            if (r.status !== 200) { holder.innerHTML = ""; holder.appendChild(mk("div", "mmedia", "⚠️ " + (r.j.error || "خطا"))); return; }
            var src = "data:" + r.j.mime + ";base64," + r.j.data, el;
            if (m.media === "voice" || m.media === "audio" || r.j.mime.indexOf("audio/") === 0) { el = document.createElement("audio"); el.src = src; el.controls = true; el.autoplay = false; el.className = "maud"; }
            else if (r.j.mime === "application/x-tgsticker") { el = tgsEl(r.j.data, false, m.emoji || "🙂"); el.className += " stk"; }
            else if (r.j.mime.indexOf("video/") === 0) {
              el = document.createElement("video"); el.src = src; el.className = "mimg";
              if (m.media === "animation" || m.media === "sticker" || m.media === "video_note") { el.autoplay = true; el.loop = true; el.muted = true; el.playsInline = true; }
              else el.controls = true;
            } else { el = document.createElement("img"); el.src = src; el.className = "mimg" + (m.media === "sticker" ? " stk" : ""); }
            holder.innerHTML = ""; holder.appendChild(el);
          });
        }
        function bubble(m) {
          var b = mk("div", "msg-b " + (m.out ? "out" : "in") + (m.media === "sticker" ? " sticker" : ""));
          if (!m.out && m.from && c.type !== "private") { var mf = mk("div", "mfrom", m.from); mf.style.color = nameCol(m.from); b.appendChild(mf); }
          if (m.media) {
            var holder = mk("div", "mholder");
            var can = ["photo", "video", "animation", "sticker", "video_note", "voice", "audio"].indexOf(m.media) >= 0;
            if ((m.media === "audio") && (m.title || m.performer)) holder.appendChild(mk("div", "mtitle", "🎵 " + [m.performer, m.title].filter(Boolean).join(" — ")));
            if (can) {
              if (m.media === "photo" || m.media === "sticker") { holder.appendChild(mk("div", "mmedia", "در حال بارگذاری…")); loadMedia(m, holder); }
              else { var _du = m.dur ? " (" + Math.floor(m.dur / 60) + ":" + (m.dur % 60 < 10 ? "0" : "") + (m.dur % 60) + ")" : "";
                var lb = mk("button", "btn sm gray", (m.media === "voice" || m.media === "audio" ? "▶ " + (MEDIA[m.media]) + _du + " — دانلود و پخش" : "▶ " + (MEDIA[m.media] || m.media) + " — دانلود و نمایش")); lb.addEventListener("click", function () { loadMedia(m, holder, lb); }); holder.appendChild(lb); }
            } else holder.appendChild(mk("div", "mmedia", "📎 " + (MEDIA[m.media] || m.media)));
            b.appendChild(holder);
          }
          if (m.rt) b.insertBefore(mk("div", "mreply", "↩️ " + (m.rtx || ("پیام #" + m.rt))), b.firstChild);
          var inlRt = null;
          if (m.text) {
            var fl = (m.text.match(/[A-Za-z\u0590-\u08FF]/) || [""])[0];
            b.style.direction = (fl && /[\u0590-\u08FF]/.test(fl)) ? "rtl" : "ltr";
            inlRt = richText(m); b.appendChild(inlRt);
          }
          else if (!m.media) b.appendChild(mk("div", "mmedia", "(پیام سرویسی/بدون متن)"));
          var foot = mk("div", "mfoot"), tm = mk("span", "mtime", new Date(m.t * 1000).toLocaleTimeString("fa-IR", { hour: "2-digit", minute: "2-digit" }));
          tm.title = new Date(m.t * 1000).toLocaleString("fa-IR");
          var del = mk("button", "mdel", "🗑"); del.type = "button"; del.title = "حذف پیام";
          del.addEventListener("click", function () {
            if (!confirm("این پیام حذف شود؟")) return;
            del.disabled = true; del.textContent = "…";
            api("users/" + id + "/delmsg", { chat: c.id, msg: m.id }).then(function (r) {
              if (r.status === 200) { b.remove(); }
              else { del.disabled = false; del.textContent = "🗑"; cerr.textContent = r.j.error || "خطا"; cerr.style.display = "block"; }
            });
          });
          function actBtn(ic, tip, fn) { var x = mk("button", "mact", ic); x.type = "button"; x.title = tip; x.addEventListener("click", function (ev) { ev.stopPropagation(); fn(x); }); foot.appendChild(x); return x; }
          function actDo(body, ok) { cerr.style.display = "none"; return api("users/" + id + "/msgact", Object.assign({ chat: c.id, msg: m.id }, body)).then(function (r) { if (r.status === 200) { if (ok) ok(); } else { cerr.textContent = r.j.error || "خطا"; cerr.style.display = "block"; } }); }
          actBtn("↩️", "پاسخ (ریپلای)", function () { startReply(m); });                                                  /* ۱) ریپلای */
          if (m.out && (m.text || m.media)) actBtn("✏️", "ویرایش پیام", function () { startEdit(m); });                    /* ۲) ویرایش */
          actBtn("↪️", "فوروارد به چت دیگر", function () { pickChat(function (to) { actDo({ action: "forward", to: to.id }, function () { note2("✅ به «" + to.title + "» فوروارد شد."); }); }); });   /* ۳) فوروارد */
          actBtn("📌", "پین / برداشتن پین", function () { if (confirm("پین شود؟ (برای برداشتن پین «لغو» بزن)")) actDo({ action: "pin" }, function () { note2("📌 پین شد."); }); else if (confirm("پین این پیام برداشته شود؟")) actDo({ action: "unpin" }, function () { note2("پین برداشته شد."); }); });   /* ۴) پین */
          actBtn("😍", "ریاکشن", function (x) {                                                                              /* ۵) ریاکشن */
            var old = document.querySelector(".rpick"); if (old) old.remove();
            var pk = mk("div", "rpick"); ["👍", "❤️", "🔥", "😂", "😮", "😢", "👎", "🎉"].forEach(function (e) { var eb = mk("button", "", e); eb.type = "button"; eb.addEventListener("click", function () { pk.remove(); actDo({ action: "react", emoji: e }, function () { load(); }); }); pk.appendChild(eb); });
            var rm = mk("button", "", "🚫"); rm.type = "button"; rm.title = "برداشتن ریاکشن"; rm.addEventListener("click", function () { pk.remove(); actDo({ action: "react", emoji: "" }, function () { load(); }); }); pk.appendChild(rm);
            var rc = x.getBoundingClientRect(), pr = mwrap.getBoundingClientRect();
            pk.style.top = Math.max(0, rc.top - pr.top - 44) + "px"; pk.style.left = Math.max(0, Math.min(rc.left - pr.left - 60, pr.width - 300)) + "px";
            mwrap.appendChild(pk);
            setTimeout(function () { document.addEventListener("click", function cl() { pk.remove(); document.removeEventListener("click", cl); }); }, 0);
          });
          foot.appendChild(del); foot.appendChild(tm);
          if (m.rx && m.rx.length) { var rxd = mk("div", "mrx"); m.rx.forEach(function (q) { rxd.appendChild(mk("span", q[2] ? "me" : "", q[0] + (q[1] > 1 ? " " + q[1] : ""))); }); b.appendChild(rxd); }
          if (inlRt && !m.media) { foot.classList.add("inl"); inlRt.appendChild(foot); } else b.appendChild(foot);
          return b;
        }
        function load() {
          box.innerHTML = ""; box.appendChild(mk("p", "muted", "در حال خواندن پیام‌ها…"));
          var PAGE = 10, oldest = 0, done = false, busy = false, seen = {};
          function fillMsgs() { setTimeout(function () { if (!done && !busy && oldest && box.clientHeight > 0 && box.scrollHeight <= box.clientHeight + 10) loadOlder(); }, 60); }   /* اگر ۱۰ پیام صفحه را پر نکرد، ۱۰ تای بعدی را بیاور */
          function renderBatch(ms, prepend) {
            var frag = document.createDocumentFragment();
            var lastDay = "", pb = null, pk2 = "";
            ms.forEach(function (m) {
              var dk = new Date(m.t * 1000).toDateString();
              if (dk !== lastDay) { lastDay = dk; pb = null; frag.appendChild(mk("div", "dsep", dayLabel(m.t))); }
              var bb = bubble(m), key = (m.out ? "o" : "i") + "|" + (m.out ? "" : (m.from || ""));
              if (pb && pk2 === key) pb.classList.remove("tail"); else bb.classList.add("run-start");
              bb.classList.add("tail"); pb = bb; pk2 = key;
              frag.appendChild(bb);
            });
            return frag;
          }
          function moreBtn() { return box.querySelector(".more-old"); }
          function loadOlder() {
            if (busy || done || !oldest) return;
            busy = true;
            var mb0 = moreBtn(); if (mb0) mb0.textContent = "در حال خواندن پیام‌های قدیمی‌تر…";
            api("users/" + id + "/messages", { chat: c.id, limit: PAGE, before: oldest }).then(function (r) {
              busy = false;
              var b0 = moreBtn(); if (b0) b0.remove();
              if (r.status !== 200) { var er = mk("div", "d-err", r.j.error || "خطا"); er.style.display = "block"; box.insertBefore(er, box.firstChild); return; }
              var raw = (r.j.messages || []).filter(function (x) { return x.id < oldest && !seen[x.id]; });   /* فقط پیام‌های واقعاً قدیمی‌تر و ندیده */
              if (!raw.length) { done = true; box.insertBefore(mk("p", "muted", "ابتدای چت."), box.firstChild); return; }
              if (raw.length < PAGE) done = true;
              raw.forEach(function (x) { seen[x.id] = 1; });
              oldest = raw[raw.length - 1].id;
              var h0 = box.scrollHeight, t0 = box.scrollTop;
              var fr = renderBatch(raw.slice().reverse());
              var fc = box.firstChild; box.insertBefore(fr, fc);
              if (!done) { var mb = mk("button", "btn gray more-old", "⬆️ پیام‌های قدیمی‌تر"); mb.type = "button"; mb.addEventListener("click", loadOlder); box.insertBefore(mb, box.firstChild); }
              else box.insertBefore(mk("p", "muted", "ابتدای چت."), box.firstChild);
              box.scrollTop = t0 + (box.scrollHeight - h0);
              hydrateEmoji(id, box); fillMsgs();
            });
          }
          box.onscroll = function () { if (box.scrollTop < 60 && !busy && !done && oldest) loadOlder(); };
          api("users/" + id + "/messages", { chat: c.id, limit: PAGE }).then(function (r) {
            box.innerHTML = "";
            if (r.status !== 200) { var er = mk("div", "d-err", r.j.error || "خطا"); er.style.display = "block"; box.appendChild(er); return; }
            var raw = r.j.messages || [];
            if (!raw.length) { box.appendChild(mk("p", "muted", "پیامی نیست.")); return; }
            oldest = raw[raw.length - 1].id; done = raw.length < PAGE;
            raw.forEach(function (x) { seen[x.id] = 1; });
            var ms = raw.slice().reverse();
            if (!done) { var mb = mk("button", "btn gray more-old", "⬆️ پیام‌های قدیمی‌تر"); mb.type = "button"; mb.addEventListener("click", loadOlder); box.appendChild(mb); }
            box.appendChild(renderBatch(ms));
            box.scrollTop = box.scrollHeight;
            hydrateEmoji(id, box); fillMsgs();
          });
        }
        function send() {
          if (att) { sendMedia(); return; }
          if (sending) return;
          var t = ta.value; if (!t.trim()) return;
          if (t.length > 4096) { showErr("متن بیش از ۴۰۹۶ حرف است."); return; }
          sb.disabled = true; cerr.style.display = "none";
          var en = ta.ents(), lead = t.length - t.replace(/^\s+/, "").length;   /* تلگرام فاصله‌های ابتدا/انتهای متن را حذف می‌کند؛ offsetها را هم‌گام می‌کنیم */
          t = t.replace(/^\s+/, "").replace(/\s+$/, "");
          en = en.map(function (x) { return [x[0] - lead, x[1], x[2]]; }).filter(function (x) { return x[0] >= 0 && x[0] + x[1] <= t.length; });
          var _ep = editing ? api("users/" + id + "/msgact", { action: "edit", chat: c.id, msg: editing.id, text: t, ents: en }) : api("users/" + id + "/send", { chat: c.id, text: t, ents: en, reply: replyTo ? replyTo.id : 0 });
          _ep.then(function (r) {
            sb.disabled = false;
            if (r.status === 200) { ta.value = ""; clearMode(); load(); } else { cerr.textContent = r.j.error || "خطا"; cerr.style.display = "block"; }
          });
        }
        rf.addEventListener("click", load);
        sb.addEventListener("click", send);
        ta.addEventListener("keydown", function (e) {
          if (e.key !== "Enter" || e.isComposing) return;
          e.preventDefault();
          if (e.shiftKey) document.execCommand("insertLineBreak"); else send();
        });
        load();
      }
      lcol.appendChild(sbar); lcol.appendChild(tabs); lcol.appendChild(listEl);
      chatBox.appendChild(lcol); chatBox.appendChild(ph); chatBox.appendChild(chatView);
      try { wide.addEventListener("change", onWide); } catch (e) { try { wide.addListener(onWide); } catch (e2) {} }
      onWide(); draw();
      if (!CA.done && listEl.clientHeight > 0 && listEl.scrollHeight <= listEl.clientHeight + 20) moreChats();
    });
    });
    $("u-list").style.display = "none"; $("u-search").style.display = "none"; $("u-count").style.display = "none"; d.style.display = "block";
  });
}
var _t; $("u-search").addEventListener("input", function () { clearTimeout(_t); _t = setTimeout(loadUsers, 300); });

/* ───── لاگ‌ها ───── */
var LOGBUF = [], LAST = 0, lvlFilter = "", logTimer = null, logBusy = false;
var SRCN = { "master_bot.py": "فروشگاه", "core_bot.py": "سلف‌ربات", "panel_bot.py": "پنل", "app.py": "سایت" };
function logMatches(e) {
  var s = $("l-src").value, q = $("l-q").value.trim().toLowerCase();
  return (!s || e.src === s) && (!lvlFilter || e.lvl === lvlFilter) && (!q || e.msg.toLowerCase().indexOf(q) !== -1);
}
function lineEl(e) {
  var r = mk("div", "ll " + e.lvl);
  r.appendChild(mk("span", "tm", hhmmss(e.t))); r.appendChild(mk("span", "sr", SRCN[e.src] || e.src)); r.appendChild(mk("span", "ms", e.msg));
  return r;
}
function logsRender() {
  var box = $("l-box"), rows = LOGBUF.filter(logMatches);
  box.innerHTML = "";
  if (!rows.length) { box.appendChild(mk("div", "logempty", LOGBUF.length ? "موردی با این فیلتر پیدا نشد." : "هنوز لاگی ثبت نشده.")); }
  var frag = document.createDocumentFragment(); rows.forEach(function (e) { frag.appendChild(lineEl(e)); }); box.appendChild(frag);
  $("l-count").textContent = rows.length + " خط نمایش داده شد (از " + LOGBUF.length + " خط در حافظه)";
  if ($("l-auto").checked) box.scrollTop = box.scrollHeight;
}
function logsAppend(list) {
  var box = $("l-box"), shown = 0, empty = box.querySelector(".logempty");
  if (empty) box.innerHTML = "";
  list.forEach(function (e) { LOGBUF.push(e); if (logMatches(e)) { box.appendChild(lineEl(e)); shown++; } });
  if (LOGBUF.length > 1500) { LOGBUF = LOGBUF.slice(-1500); logsRender(); return; }
  while (box.childElementCount > 1500) box.removeChild(box.firstChild);
  if (!box.childElementCount) logsRender();
  $("l-count").textContent = box.childElementCount + " خط نمایش داده شد (از " + LOGBUF.length + " خط در حافظه)";
  if (shown && $("l-auto").checked) box.scrollTop = box.scrollHeight;
}
function logsReload() { LOGBUF = []; LAST = 0; logsPoll(true); }
function logsPoll(full) {
  if (logBusy) return; logBusy = true;
  api("logs", { after: LAST, limit: full ? 800 : 500 }).then(function (r) {
    logBusy = false;
    var d = r.j; if (!d || !d.logs) return;
    LAST = d.last;
    if (full) { LOGBUF = d.logs; logsRender(); } else if (d.logs.length) logsAppend(d.logs);
  }, function () { logBusy = false; });
}
function pageChanged() {
  clearInterval(logTimer); logTimer = null;
  if (activePage() === "logs") { logTimer = setInterval(function () { if ($("l-live-on").checked) logsPoll(false); }, 2000); }
}
function logsClear() {
  if (!confirm("همه‌ی لاگ‌ها پاک شود؟")) return;
  api("logs/clear", {}).then(function () { LOGBUF = []; LAST = 0; logsPoll(true); if (activePage() === "settings") { note("m-msg", true, "لاگ‌ها پاک شد."); loadSettings(); } });
}
document.querySelectorAll("#l-lvl .chip").forEach(function (c) {
  c.addEventListener("click", function () {
    document.querySelectorAll("#l-lvl .chip").forEach(function (x) { x.classList.remove("on"); });
    c.classList.add("on"); lvlFilter = c.dataset.l; logsRender();
  });
});
$("l-src").addEventListener("change", logsRender);
var _lt; $("l-q").addEventListener("input", function () { clearTimeout(_lt); _lt = setTimeout(logsRender, 200); });
$("l-live-on").addEventListener("change", function () { $("l-live").className = "live" + (this.checked ? "" : " off"); });
$("l-clear").addEventListener("click", logsClear);
$("lg-clear2").addEventListener("click", logsClear);
$("l-dl").addEventListener("click", function () { this.href = dlURL("logs/download"); });

/* ───── تنظیمات ───── */
function kv(a, b) { var r = mk("div", "kv"); r.appendChild(mk("span", "", a)); r.appendChild(mk("span", "", b)); return r; }
function loadSettings() {
  api("settings").then(function (r) {
    var d = r.j; if (!d || d.port === undefined) return;
    var i = $("s-info"); i.innerHTML = "";
    [["پورت سایت", d.port], ["پایتون", d.python], ["سیستم‌عامل", d.platform], ["زمان فعالیت", fmt(d.uptime)],
     ["شروع", new Date(d.started * 1000).toLocaleString("fa-IR")], ["لاگ ذخیره‌شده", d.log_count + " خط (سقف " + d.log_max + ")"],
     ["تعداد کاربران", d.users], ["ربات‌ها (app.py)", d.bots_alive ? "اجرا" : "خاموش"]].forEach(function (x) { i.appendChild(kv(x[0], String(x[1]))); });

    var sv = $("s-services"); sv.innerHTML = "";
    d.services.forEach(function (s) {
      var l = LABELS[s.status] || LABELS.unknown, row = mk("div", "srow"), left = mk("div", "l");
      left.appendChild(mk("b", "", s.label)); left.appendChild(mk("span", "badge " + l[1], l[0]));
      var b = mk("button", "btn sm orange", "🔄 ریستارت");
      b.addEventListener("click", function () {
        if (!confirm("«" + s.label + "» ریستارت شود؟ چند ثانیه قطع می‌شود.")) return;
        b.disabled = true;
        api("services/" + s.script + "/restart", {}).then(function (r) {
          note("s-svc-msg", r.status === 200, r.status === 200 ? "درخواست ریستارت ثبت شد." : (r.j.error || "خطا"));
          setTimeout(loadSettings, 3000);
        });
      });
      row.appendChild(left); row.appendChild(b); sv.appendChild(row);
    });

    var m = $("s-maint"); m.innerHTML = "";
    m.appendChild(kv("تعداد بکاپ‌ها", d.backups.count + " فایل"));
    m.appendChild(kv("آخرین بکاپ", d.backups.latest ? (d.backups.latest + " — " + fmtBytes(d.backups.size)) : "ندارد"));

    var e = $("s-env"); e.innerHTML = "";
    d.env.forEach(function (v) {
      var x = mk("div", "envrow"); x.appendChild(mk("code", "", v.name));
      x.appendChild(mk("span", "badge " + (v.set ? "ok" : (v.required ? "bad" : "off")), v.set ? "تنظیم‌شده" : (v.required ? "تنظیم نشده (لازم)" : "تنظیم نشده")));
      e.appendChild(x);
    });
  });
}
function loadBackups() {
  api("backups").then(function (r) {
    var l = $("bk2-list"); l.innerHTML = "";
    if (!r.j.backups || !r.j.backups.length) { l.appendChild(mk("p", "muted", "هنوز بکاپی ساخته نشده.")); return; }
    r.j.backups.forEach(function (b) {
      var row = mk("div", "urow"), info = mk("div", "info");
      info.appendChild(mk("b", "", new Date(b.t * 1000).toLocaleString("fa-IR"))); info.appendChild(mk("span", "muted", fmtBytes(b.size)));
      var a = mk("a", "btn sm", "⬇️ دانلود"); a.href = "#"; a.style.textDecoration = "none";
      a.addEventListener("click", function () { a.href = dlURL("backups/" + b.name); });
      row.appendChild(info); row.appendChild(a); l.appendChild(row);
    });
  });
}
$("bk2-now").addEventListener("click", function () {
  var b = this; b.disabled = true;
  api("backup", {}).then(function (r) { b.disabled = false; note("bk2-msg", r.status === 200, r.status === 200 ? "بکاپ ساخته شد." : (r.j.error || "خطا")); loadBackups(); });
});
$("bk-now").addEventListener("click", function () {
  var b = this; b.disabled = true;
  api("backup", {}).then(function (r) { b.disabled = false; note("m-msg", r.status === 200, r.status === 200 ? "بکاپ ساخته شد: " + r.j.name : (r.j.error || "خطا")); loadSettings(); });
});

boot();
</script>
</body>
</html>
'''


if __name__ == "__main__":
    if "--export" in sys.argv:
        print("saved:", export_html())
    else:
        # اجرای مستقل: همان سرور مینی‌اپ (که /admin را هم سرو می‌کند)
        import miniapp
        if not miniapp.serve_ports():
            sys.exit(1)
        while True:
            time.sleep(3600)
