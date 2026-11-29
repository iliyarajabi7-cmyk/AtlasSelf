"""
لایه‌ی ذخیره‌سازی مشترک بین master_bot / core_bot / panel_bot

ساختار فایل‌ها (به‌جای یک database.json بزرگ):
    data/config.json            ← تنظیمات کلی فروشگاه (db["config"])
    data/users/<آیدی>.json      ← اطلاعات هر کاربر در یک فایل جدا
    data/misc/<کلید>.json       ← هر کلید دیگر (در صورت وجود)

روش کار:
  • load_db() مثل قبل یک dict کامل برمی‌گرداند، پس بقیه‌ی کد دست نخورده کار می‌کند.
  • save_db(db) فقط «تفاوت» بین چیزی که خوانده شده و چیزی که الان در db هست را حساب می‌کند و
    فقط فایل کاربرانی را که واقعاً تغییر کرده‌اند می‌نویسد؛ آن هم روی آخرین نسخه‌ی موجود در دیسک
    (merge) و زیر قفل. بنابراین تغییر یک پروسه، تغییر پروسه‌ی دیگر را پاک نمی‌کند.
  • مقدار mah_balance به‌صورت «اختلاف» اعمال می‌شود (مثلاً کسر ساعتی و شارژ ادمین همزمان، هر دو حفظ می‌شوند).
  • همگام‌سازی با HuggingFace فقط برای فایل‌های تغییرکرده و به‌صورت دسته‌ای (با تأخیر ~۱۵ ثانیه و با سقف ساعتی commit) انجام می‌شود.
"""
from errlog import swallowed as _swallowed
from errlog import bug as _bug
import atexit
import json
import os
import env_config as _env
import threading
import time

try:
    import fcntl
except ImportError:  # ویندوز
    fcntl = None

DATA_DIR = "data"
USERS_DIR = os.path.join(DATA_DIR, "users")
MISC_DIR = os.path.join(DATA_DIR, "misc")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
LOCK_FILE = os.path.join(DATA_DIR, ".lock")
INIT_LOCK_FILE = ".db_init.lock"
LEGACY_FILE = "database.json"

REPO_ID = _env.get("HF_REPO_ID")
HF_TOKEN = _env.get("HF_TOKEN") or None

# فیلدهایی که به‌صورت «اختلاف» (delta) merge می‌شوند
DELTA_FIELDS = {"mah_balance"}

_MISSING = object()
_tlock = threading.RLock()
_cache = {"canon": {}, "full": None}   # key -> (sig, canonical_text)


# ───────────────────────── ابزارهای کمکی ─────────────────────────
def _dumps_canon(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _key_path(key):
    key = str(key)
    if key == "config":
        return CONFIG_FILE
    safe = "".join(ch for ch in key if ch.isalnum() or ch in "-_")
    if key.isdigit():
        return os.path.join(USERS_DIR, f"{key}.json")
    return os.path.join(MISC_DIR, f"{safe}.json")


def _ensure_dirs():
    for d in (DATA_DIR, USERS_DIR, MISC_DIR):
        os.makedirs(d, exist_ok=True)


def _iter_files():
    """(کلید, مسیر) همه‌ی فایل‌های دیتابیس."""
    if os.path.exists(CONFIG_FILE):
        yield "config", CONFIG_FILE
    for d in (USERS_DIR, MISC_DIR):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for fn in names:
            if fn.endswith(".json"):
                yield fn[:-5], os.path.join(d, fn)


def _has_data():
    return any(True for _ in _iter_files())


class _FileLock:
    """قفل بین‌پروسه‌ای (flock) + قفل thread."""
    def __init__(self, path):
        self.path = path
        self.fd = None

    def __enter__(self):
        _tlock.acquire()
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            self.fd = open(self.path, "a+")
            if fcntl:
                fcntl.flock(self.fd, fcntl.LOCK_EX)
        except Exception:
            _tlock.release()
            raise
        return self

    def __exit__(self, *a):
        try:
            if fcntl and self.fd:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            if self.fd:
                self.fd.close()
        finally:
            _tlock.release()


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception:
        return default


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, path)


# ───────────────────────── خواندن ─────────────────────────
class _DB(dict):
    """dict معمولی + snapshot لحظه‌ی خواندن (برای محاسبه‌ی تفاوت هنگام ذخیره)."""
    _snap = None


def load_db():
    with _tlock:
        canon = _cache["canon"]
        seen = {}
        changed = False
        for key, path in _iter_files():
            try:
                st = os.stat(path)
            except OSError:
                continue
            sig = (st.st_mtime_ns, st.st_size, st.st_ino)
            seen[key] = sig
            old = canon.get(key)
            if old is not None and old[0] == sig:
                continue
            obj = _read_json(path, _MISSING)
            if obj is _MISSING:
                seen.pop(key, None)
                continue
            canon[key] = (sig, _dumps_canon(obj))
            changed = True
        for key in list(canon):
            if key not in seen:
                del canon[key]
                changed = True
        if changed or _cache["full"] is None:
            _cache["full"] = "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{t}" for k, (_, t) in canon.items()) + "}"
        db = _DB(json.loads(_cache["full"]))
        db._snap = {k: t for k, (_, t) in canon.items()}
        return db


_one_cache = {}   # path -> (sig, text)


def _load_one(path):
    try:
        st = os.stat(path)
    except OSError:
        return {}
    sig = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _one_cache.get(path)
    if hit and hit[0] == sig:
        return json.loads(hit[1])
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        obj = json.loads(text)
    except Exception:
        return {}
    if len(_one_cache) > 5000:
        _one_cache.clear()
    _one_cache[path] = (sig, text)
    return obj


def load_user(uid):
    """فقط فایل همین کاربر را می‌خواند (برای حلقه‌های پرتکرار؛ خیلی سبک‌تر از load_db)."""
    return _load_one(_key_path(str(uid)))


def load_config():
    return _load_one(CONFIG_FILE)


# ───────────────────────── ذخیره (diff + merge) ─────────────────────────
def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _merge(cur, old, new, top=False):
    """تغییرات old→new را روی cur اعمال می‌کند."""
    for k in set(old) | set(new):
        o = old.get(k, _MISSING)
        n = new.get(k, _MISSING)
        if o == n:
            continue
        if n is _MISSING:
            cur.pop(k, None)
        elif isinstance(o, dict) and isinstance(n, dict) and isinstance(cur.get(k), dict):
            _merge(cur[k], o, n)
        elif top and k in DELTA_FIELDS and _is_num(n) and _is_num(o if o is not _MISSING else 0) and _is_num(cur.get(k, 0)):
            base = o if o is not _MISSING else 0
            cur[k] = cur.get(k, 0) + (n - base)
        else:
            cur[k] = n


def save_db(db):
    try:
        _ensure_dirs()
        snap = getattr(db, "_snap", None)
        if snap is None:
            snap = {}
        with _FileLock(LOCK_FILE):
            new_snap = dict(snap)
            for key, val in list(db.items()):
                key = str(key)
                if not isinstance(val, (dict, list)):
                    continue
                text = _dumps_canon(val)
                if snap.get(key) == text:
                    continue
                path = _key_path(key)
                old = json.loads(snap[key]) if key in snap else {}
                if isinstance(val, dict) and isinstance(old, dict):
                    cur = _read_json(path, {})
                    if not isinstance(cur, dict):
                        cur = {}
                    _merge(cur, old, val, top=True)
                    out = cur
                else:
                    out = val
                _atomic_write(path, out)
                _mark_dirty(path)
                new_snap[key] = text
            # حذف صریح کلیدها (مثلاً db.pop("x"))
            for key in list(snap):
                if key not in db and key != "config":
                    path = _key_path(key)
                    try:
                        os.remove(path)
                        _mark_dirty(path, deleted=True)
                    except OSError:
                        pass
                    new_snap.pop(key, None)
            try:
                db._snap = new_snap
            except Exception as _swl:
                _swallowed(_swl)
    except Exception as e:
        _bug(f"[DB] Save Error: {e!r}")


def update_user(uid, fn):
    """خواندن‌-تغییر-نوشتن فقط فایل «یک» کاربر، زیر همان قفل بین‌پروسه‌ای save_db (برای مینی‌اپ/app.py).
    fn(dict) دیکشنری کاربر را درجا تغییر می‌دهد؛ اگر استثنا بدهد هیچ‌چیز نوشته نمی‌شود. خروجی: دیکشنری جدید کاربر.
    mah_balance را نباید با این تابع تغییر داد (آن فقط به‌صورت delta در save_db امن است)."""
    _ensure_dirs()
    key = str(uid)
    if not key.isdigit():
        raise ValueError("uid")
    with _FileLock(LOCK_FILE):
        path = _key_path(key)
        cur = _read_json(path, {})
        if not isinstance(cur, dict):
            cur = {}
        fn(cur)
        _atomic_write(path, cur)
        _mark_dirty(path)
    return cur


# ───────────────────────── همگام‌سازی HuggingFace ─────────────────────────
_hf_lock = threading.Lock()
_dirty_add = set()
_dirty_del = set()
_hf_thread = None
_hf_wake = threading.Event()
_hf_commit_times = []          # زمان commitهای ساعت اخیر (برای رعایت سقف HuggingFace)
HF_DEBOUNCE = 15               # ثانیه: بعد از اولین تغییر، این‌قدر صبر می‌کنیم تا تغییرها دسته‌ای آپلود شوند
HF_MAX_COMMITS_PER_HOUR = 35   # سهم هر پروسه (۳ پروسه ⇒ زیر سقف ۱۲۸ commit در ساعت)


def _mark_dirty(path, deleted=False):
    if not (HF_TOKEN and REPO_ID):
        return
    global _hf_thread
    with _hf_lock:
        if deleted:
            _dirty_add.discard(path)
            _dirty_del.add(path)
        else:
            _dirty_del.discard(path)
            _dirty_add.add(path)
        if _hf_thread is None:
            _hf_thread = threading.Thread(target=_hf_worker, daemon=True)
            _hf_thread.start()
    _hf_wake.set()


def mark_file_dirty(path, deleted=False):
    """فایل‌های غیر JSON (مثل عکس‌های پنل) را هم در صف همگام‌سازی HuggingFace می‌گذارد."""
    _mark_dirty(path, deleted=deleted)


def _hf_worker():
    while True:
        _hf_wake.wait()
        time.sleep(HF_DEBOUNCE)          # دسته‌ای کردن تغییرهای پشت‌سرهم
        _hf_wake.clear()
        now = time.time()
        _hf_commit_times[:] = [t for t in _hf_commit_times if now - t < 3600]
        if len(_hf_commit_times) >= HF_MAX_COMMITS_PER_HOUR:
            wait = 3600 - (now - _hf_commit_times[0]) + 1
            pass
            time.sleep(max(1, wait))
        if flush_hf():
            _hf_commit_times.append(time.time())


def flush_hf():
    """تغییرهای در صف را در یک commit آپلود می‌کند. True یعنی commit انجام شد."""
    if not (HF_TOKEN and REPO_ID):
        return False
    with _hf_lock:
        adds, dels = list(_dirty_add), list(_dirty_del)
        _dirty_add.clear()
        _dirty_del.clear()
    if not adds and not dels:
        return False
    try:
        from huggingface_hub import HfApi, CommitOperationAdd, CommitOperationDelete
        ops = []
        for p in adds:
            if os.path.exists(p):
                ops.append(CommitOperationAdd(path_in_repo=p.replace(os.sep, "/"), path_or_fileobj=p))
        for p in dels:
            ops.append(CommitOperationDelete(path_in_repo=p.replace(os.sep, "/")))
        if ops:
            HfApi().create_commit(repo_id=REPO_ID, repo_type="dataset", operations=ops,
                                  commit_message="DB update", token=HF_TOKEN)
            return True
    except Exception as e:
        _bug(_hf_err_text("آپلود", e))
        with _hf_lock:
            _dirty_add.update(adds)
            _dirty_del.update(dels)
        _hf_wake.set()
    return False


atexit.register(flush_hf)

# خاموش شدن سرور (SIGTERM): قبل از بسته شدن، تغییرهای آپلودنشده را بفرست
try:
    import signal as _signal
    if threading.current_thread() is threading.main_thread():
        _prev_term = _signal.getsignal(_signal.SIGTERM)

        def _on_term(signum, frame):
            try:
                flush_hf()
            finally:
                if callable(_prev_term):
                    _prev_term(signum, frame)
                else:
                    _signal.signal(signum, _signal.SIG_DFL)
                    os.kill(os.getpid(), signum)

        _signal.signal(_signal.SIGTERM, _on_term)
except Exception as _swl:
    _swallowed(_swl)


def _hf_err_text(what, e):
    msg = str(e)
    if "404" in msg or "RepositoryNotFound" in type(e).__name__ or "Repository Not Found" in msg:
        return (f"[DB] HF {what} ناموفق (404): مخزن «{REPO_ID}» پیدا نشد. HF_REPO_ID باید به شکل username/نام-مخزن باشد، "
                f"مخزن از نوع Dataset باشد و توکن HF_TOKEN دسترسی Write داشته باشد. تا درست نشود هیچ بکاپی روی HuggingFace نیست!")
    if "401" in msg or "403" in msg:
        return f"[DB] HF {what} ناموفق ({'401' if '401' in msg else '403'}): توکن HF_TOKEN نامعتبر است یا دسترسی Write ندارد."
    return f"[DB] HF {what} ناموفق: {type(e).__name__}: {' '.join(msg.split())[:120]}"


def pull_from_hf(force=False):
    """دانلود فایل‌های دیتابیس از HuggingFace. با force=True فایل‌های محلی بازنویسی می‌شوند."""
    if not (HF_TOKEN and REPO_ID):
        return False
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=REPO_ID, repo_type="dataset", token=HF_TOKEN, local_dir=".",
                          allow_patterns=["data/*", "data/**", LEGACY_FILE], force_download=bool(force))
        with _tlock:
            _cache["canon"].clear()
            _cache["full"] = None
        return True
    except Exception as e:
        _bug(_hf_err_text("دانلود", e))
        return False


# ───────────────────────── مهاجرت از database.json قدیمی ─────────────────────────
def migrate_legacy():
    if not os.path.exists(LEGACY_FILE) or _has_data():
        return False
    legacy = _read_json(LEGACY_FILE, None)
    if not isinstance(legacy, dict) or not legacy:
        return False
    _ensure_dirs()
    n = 0
    for key, val in legacy.items():
        if not isinstance(val, (dict, list)):
            continue
        path = _key_path(key)
        _atomic_write(path, val)
        _mark_dirty(path)
        n += 1
    try:
        os.replace(LEGACY_FILE, LEGACY_FILE + ".migrated")
    except OSError:
        pass
    pass
    return True

# ───────────────────────── سیگنال بیدارباش core ─────────────────────────
WAKE_FILE = os.path.join(DATA_DIR, ".core_wake")


def signal_core():
    """به core خبر می‌دهد وضعیت یک سلف عوض شده تا بلافاصله (نه بعد از چرخه‌ی ۶۰ ثانیه‌ای) بررسی کند."""
    try:
        _ensure_dirs()
        with open(WAKE_FILE, "w") as f:
            f.write(str(time.time()))
    except Exception as _swl:
        _swallowed(_swl)


def core_wake_stamp():
    try:
        return os.stat(WAKE_FILE).st_mtime_ns
    except OSError:
        return 0


# ───────────────────────── رمزنگاری session string ─────────────────────────
# اگه متغیر محیطی SESSION_KEY (یک رشته‌ی دلخواه و طولانی) تنظیم شده باشد، سشن‌ها به‌صورت رمزنگاری‌شده
# (Fernet) داخل دیتابیس و مخزن HuggingFace ذخیره می‌شوند. بدون آن مثل قبل متنی ذخیره می‌شود.
SESSION_KEY = _env.get("SESSION_KEY") or None
_ENC_PREFIX = "enc:"
_fernet = None
_warned = False


def _get_fernet():
    global _fernet
    if _fernet is None and SESSION_KEY:
        import base64, hashlib
        from cryptography.fernet import Fernet
        _fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(SESSION_KEY.encode()).digest()))
    return _fernet


def encrypt_session(s):
    global _warned
    if not s or str(s).startswith(_ENC_PREFIX):
        return s
    try:
        f = _get_fernet()
    except Exception as e:
        _bug(f"[DB] cryptography در دسترس نیست: {e!r}")
        f = None
    if f is None:
        if not _warned:
            _bug("⚠️ [DB] SESSION_KEY تنظیم نشده؛ سشن‌ها بدون رمزنگاری ذخیره می‌شوند.")
            _warned = True
        return s
    return _ENC_PREFIX + f.encrypt(str(s).encode()).decode()


def decrypt_session(s):
    if not s or not str(s).startswith(_ENC_PREFIX):
        return s
    try:
        f = _get_fernet()
        if f is None:
            _bug("❌ [DB] سشن رمزنگاری‌شده است ولی SESSION_KEY تنظیم نشده.")
            return None
        return f.decrypt(str(s)[len(_ENC_PREFIX):].encode()).decode()
    except Exception as e:
        _bug(f"❌ [DB] رمزگشایی سشن ناموفق (SESSION_KEY اشتباه؟): {e!r}")
        return None


def encrypt_existing_sessions():
    """سشن‌های متنیِ موجود را (فقط اگر SESSION_KEY تنظیم شده) یک‌بار رمزنگاری می‌کند."""
    if not SESSION_KEY:
        return
    db = load_db()
    changed = False
    for k, u in db.items():
        if isinstance(u, dict) and isinstance(u.get("session"), str) and u["session"] and not u["session"].startswith(_ENC_PREFIX):
            e = encrypt_session(u["session"])
            if e != u["session"]:
                u["session"] = e
                changed = True
    if changed:
        save_db(db)
        pass


def init_store():
    """ساخت پوشه‌ها، دانلود از HF (در صورت نبود داده‌ی محلی) و مهاجرت از فرمت قدیمی. امن برای اجرای همزمان چند پروسه."""
    try:
        with _FileLock(INIT_LOCK_FILE):
            _ensure_dirs()
            if not _has_data():
                pull_from_hf()
            if not _has_data():
                migrate_legacy()
            encrypt_existing_sessions()
    except Exception as e:
        _bug(f"[DB] init error: {e!r}")


init_store()


# جواب‌های پیش‌فرضِ بخش «دوست» (تا وقتی کاربر لیستش رو دستکاری نکرده)
DEFAULT_FRIEND_REPLIES = [
    'دوست دارم💘',
    'من خیلی خوش\u200cشانسم که تو رو توی زندگیم دارم ❤️',
    'نبض زندگیم با صدای نفس\u200cهات می\u200cزنه.',
    'زیباترین فرشته قلبم 🥹',
    'عاشقتم عزیزم❤️',
    'دچارت شده\u200cام، بیا و چاره\u200cام باش.',
    'وقتی تو هستی، درد\u200cهام یادم می\u200cره.',
    'باارزش\u200cترین فرد زندگی منی 💗',
    'بودنت برام آرامشه💖',
    'گرمای دستات آرامش منه.',
    'دورت بگردم 🫂',
    'وقتی تو هستی، غرق آرامشم.',
    'صندلیت رو کنار صندلیم بذار.',
    'دوست خوب منی، همیشه بمون ❤️',
    'تو برام خیلی عزیزی.',
    'کنار تو بودن بهترین حس دنیاست💕',
    'تو قرص آرامش منی.',
    'تو همیشه پشتمی ❤️',
    'حس بودنت قشنگ\u200cترین حس دنیاست💝',
    'تو دنیای منی.',
    'از ته دل دوستت دارم 🫶',
    'هیچ\u200cکس برام شبیه تو نمیشه.',
    'با تو حتی سکوت هم قشنگه.',
    'بودنت قشنگ\u200cترین دلیل حال خوبمه.',
    'تا نَفَس دارم، قلبم اقامتگاه توست ❤️']


def get_friend_replies(u):
    r = (u or {}).get("friend_replies")
    return list(DEFAULT_FRIEND_REPLIES) if r is None else list(r)


# جواب‌های پیش‌فرضِ بخش «دشمن» (تا وقتی کاربر لیستش رو دستکاری نکرده)
DEFAULT_ENEMY_REPLIES = [
    'مادرتو با ۲۰ درصد تخفیف داخل شنبه بازار فروختم😳🥀',
    'مادرت از ترس موساد به خانه امن پناه برد اما متاسفانه ردیاب موساد داخل کصش گیر کرده بود و رهگیری شد و بگا رفت😆🥀',
    'ناموس میلگرد😹🫵🏻',
    'با لندکروز کوبیدم به پراید مادر خرست🙏🏾🥀',
    'به برادرت گفتم کصننت گفت خدا قوت✋🏻',
    'وقتی میچصم ننت میگه بله قربان!😳',
    'کیرم تو اشهد قبل مرگ مادر خرست😹🥀',
    'مخ مادرتو با تاکوی چرب مکزیکی زدم.',
    'یه بمب اتمی خیکی ول دادم تو کص مادر خرست ما متاسفانه آب کص های خنساگر بمب رو خنسا کرد🙏🏾🥀🫠',
    'مادرت با باسنش دست میزنه🤪✋🏻',
    'بنظرت اگر مادرت چصمو بو کنه مست میشه؟',
    'دور مادرت تکه های گوه میچینم و وسط گوه ها فندک میگیرم تا مستقیم وارد پورتال دنیای گوه بشه😳🙏🏾',
    'سردار قاآنی نشست رو کون مادرت قان قان کرد فاز لایتنینگ مک\u200c کوئین گرفت😹🥀',
    'ولی لذت لیسیدن جنازه مادرت:)))))',
    'وایمیستم برای مادرت آقایی میکنم😍',
    'چنان وحشیانه و طولانی گوز گرم و تند میزنم\nکه مادرت از کونم به عنوان سشوار استفاده میکنه😳',
    'مادرت با فرید کنزو کلیپ خیانتی پر کرد:)',
    'قوانین فایت کلاب که مامانت تعیین کرده:\n۱:وقتی وارد کلاب شدم همه باید لخت باشن\n۲:هر نفر ۵ دقیقه وقت داره هر پوزیشنی میخواد روم پیاده کنه\n۳:آبتون فقط رو ممه هام باید ریخته شه(هدر بره اخراج)\n۴:هرکس بیشتر خستم کنه پنج دقیقه اضافه میدم\n۵:گنگ بنگ فقط در صورت اینکه بیشتر از ۱۰ نفر نباشید',
    'رو شکم مادرت رزمایش هسته ای برگزار کردم\n#تاکتیک_های_ناشناخته',
    'مادرتو با اشتراک ماهیانه سروش پلاس طاق زدم😹',
    'مادرت مواد داخل کصش جاساز می\u200cکنه می\u200cبره اونور آب!',
    'هوک چپ خوابوندم به غده لنفاوی مادرت😼',
    'ننت با یخمک جق میزنه😳',
    'مادرت با کونش سبزی پاک می\u200cکنه!',
    'نیرو دریایی مادرت نابود شده ، نیرو هواییش هم نابود شده! مادرت ۸۰ درصد از دیلدو بالستیک هاشو از دست داده.\n۶۵ درصد از دیلدو شاهد های مادرت نابود شدند! مادرت باید هرچه سریع تر توافق کند و خواهیم دید چه خواهد شد!',
    'فک میکنی چجوری نمازام سر وقته؟\nمادرت هر روز راس اذان یه گوز اتمی لاتی با بوی تن ماهی میزنه!',
    'مادرت تو کوچه برام سیس لاتی گرفت منم گوزیدم زیر چادرش کصش افتاد بیرون😹🥀',
    'با ننه ی خرست دم در دانشگاه شهید بهشتی کشتی گرفتم!😳',
    'مادرت زنگ خونمونو زد فرار کرد منم گرفتمش و کصشو کتک زدم🫠',
    'گوه تو مادرت رفیق😳🥀',
    'داشتم کص مادرتو لیس میزدم یهو خودمو تو آینه نگاه کردم دیدم سیاه شدم😹🥀',
    'زنجیر غذایی مادره پلنگتو قطع کردم✋🏻🐺',
    'مادرتو بردم شهربازی گمش کردم شرمنده🙏🏾',
    'اتش خشم مادرتو با شاشم خاموش کردم بعد کپسول اتش نشانیو کوبیدم تو سر ناموست\n#تاکتیک_های_ناشناخته',
    'چنان با پتک ۲۰ کیلویی کوبوندم تو کون مادرت تا ۱ سال کبود شد کونش!😳',
    'مادرتو بستم به صندلی شروع کردم ازش بازجویی کردن که بقیه جنده هارو لو بده داشت بهم دروغ میگفت که یه دونه از دیلدو های مادرتو انداختم تو اتیش بعد بهش چک ارتشی سوزنده زدم تو صورتش گفتم جنده خانم به عضای هر دروغی که بگی یدونه از دیلدو هاتو میندازم تو اتیش!😡😳',
    'اگر مادرت بگوزه هممون میمیریم💔',
    'مادرت با کونش حشیش می\u200cکشه😹🥀',
    'از مادرت جنده شکم پر درست کردم انداختم تو دیگ نذری ک خوب بار بیاد بعدش نذری مادرتو دادم به بکنای خوشتیپش🫡',
    'مادرت داشت گریه میکرد گوزیدم تو دستمال بعد با همون دستمال اشکاشو پاک کردم🫂',
    'رفیق کدوم سرویسمو میخوای این سری؟😍\nنصب ویندوز رو مادرت ۱۰۰\nجلوبندی ناموست ۱۵۰\nایزوگام کردن کص خوارت ۴۰۰\nتنظیم باد مادرت ۵۰\nریجیستر کردن دیلدوی ناموست ۱۵۰',
    'عجب قرقیزستان ناموسی هستی این مادر ارمنیت عجب کص افغانی ای داره چشمای هندیش مثل پاکستانیاست بدن ژاپنیش عجب امریکایی داره!',
    'غیرت پدرت پینگش بالاس هی از سرور ناموست کانکت و دیسکانکت میشه😰',
    'نصف طوفان های شن صحرای عربستان به دسته مادرته شاید بپرسه چرا و چجوری!؟\nمادرت چنان میگوزه باطعم تن ماهی شیلتون کله صحرا میره تو آسمون!😳',
    'مادرت آبگوزمو انداخته تو پاد هر روز میکشه میره ورزش😯',
    'مادرت یکی از اون دختراییه که تو روبیکا چص ناله میکنه!🥀😹',
    'احتمال حضوره:\nترامپ\nمسعود پزشکیان\nعباس عراقچی\nبنیامین نتانیاهو\nبر روی تخت اونم همراه با مادرت!\nویژه برنامه ی کون تپل خواهرت🔴',
]


def get_enemy_replies(u):
    r = (u or {}).get("enemy_replies")
    return list(DEFAULT_ENEMY_REPLIES) if r is None else list(r)
