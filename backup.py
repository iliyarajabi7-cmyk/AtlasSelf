"""
backup.py — بکاپ محلیِ خودکار از پوشه‌ی data/ (دیتابیس) + بازیابی خودکار اگر دیتابیس خالی شده باشد.

- موقع روشن شدن و بعد از آن هر ۱ ساعت، یک zip از data/ در پوشه‌ی backups/ ساخته می‌شود.
- حداکثر ۵ بکاپ نگه داشته می‌شود؛ وقتی ششمی ساخته شد، قدیمی‌ترین بکاپ پاک می‌شود.
- اگر موقع روشن شدن، data/users خالی بود ولی بکاپ داشتیم (مثلاً با آپلود پروژه یا ری‌استارت هاست دیتابیس پاک شده)،
  آخرین بکاپ خودکار برگردانده می‌شود و در لاگ نوشته می‌شود.
"""
import glob
import os
import threading
import time
import zipfile

DATA_DIR = "data"
USERS_DIR = os.path.join(DATA_DIR, "users")
BACKUP_DIR = "backups"
KEEP = 5                 # حداکثر تعداد بکاپ‌های نگه‌داشته‌شده
INTERVAL = 60 * 60       # فاصله‌ی بکاپ خودکار (ثانیه) = ۱ ساعت

_LOCK = threading.Lock()   # جلوگیری از اجرای هم‌زمان بکاپ دستی و خودکار
_log = print               # app.py با start(log=applog) این را به لاگ سایت وصل می‌کند


def _has_users():
    try:
        return any(n.endswith(".json") for n in os.listdir(USERS_DIR))
    except OSError:
        return False


def _backups():
    return sorted(glob.glob(os.path.join(BACKUP_DIR, "data_*.zip")))


def _cleanup_tmp():
    """فایل‌های نیمه‌کاره‌ی .tmp که بر اثر قطع شدن وسط بکاپ مانده‌اند پاک می‌شوند."""
    for t in glob.glob(os.path.join(BACKUP_DIR, "data_*.zip.tmp")):
        try:
            os.remove(t)
        except OSError:
            pass


def _prune():
    """فقط KEEP تای آخر می‌مانند؛ قدیمی‌ترین‌ها (اسم فایل = زمان) حذف می‌شوند."""
    files = _backups()
    for old in files[:-KEEP] if len(files) > KEEP else []:
        try:
            os.remove(old)
        except OSError:
            pass


def make_backup():
    if not _has_users():
        return None      # دیتابیس خالی را بکاپ نمی‌گیریم تا بکاپ سالم رو بازنویسی/جابه‌جا نکند
    with _LOCK:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        path = os.path.join(BACKUP_DIR, time.strftime("data_%Y%m%d_%H%M%S.zip"))
        tmp = path + ".tmp"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for root, _, files in os.walk(DATA_DIR):
                    for fn in files:
                        if fn.endswith(".tmp") or fn == ".core_wake":
                            continue
                        full = os.path.join(root, fn)
                        try:
                            z.write(full, full)
                        except OSError:
                            pass
            os.replace(tmp, path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        _prune()
        return path


def restore_if_empty():
    """True یعنی دیتابیس از آخرین بکاپ برگردانده شد."""
    if _has_users():
        return False
    for b in reversed(_backups()):
        try:
            with zipfile.ZipFile(b) as z:
                z.extractall(".")
            if _has_users():
                print(f"[DB] ⚠️ دیتابیس خالی بود؛ از بکاپ {os.path.basename(b)} برگردانده شد.", flush=True)
                return True
        except Exception as e:
            print(f"[BUG] [DB] بازیابی از {b} ناموفق: {type(e).__name__}: {str(e)[:100]}", flush=True)
    return False


def count_users():
    try:
        return sum(1 for n in os.listdir(USERS_DIR) if n.endswith(".json"))
    except OSError:
        return 0


def _loop():
    nxt = time.monotonic() + INTERVAL
    while True:
        time.sleep(max(1, nxt - time.monotonic()))
        nxt += INTERVAL                      # فاصله‌ها با زمانِ ساخت بکاپ جابه‌جا نمی‌شوند
        try:
            make_backup()
        except Exception as e:
            _log(f"[BUG] [DB] بکاپ ناموفق: {type(e).__name__}: {str(e)[:100]}")


def start(log=None):
    global _log
    if log:
        _log = log
    _cleanup_tmp()
    restore_if_empty()
    print(f"[DB] {count_users()} کاربر در دیتابیس محلی پیدا شد.", flush=True)
    try:
        make_backup()
    except Exception as e:
        _log(f"[BUG] [DB] بکاپ ناموفق: {type(e).__name__}: {str(e)[:100]}")
    threading.Thread(target=_loop, daemon=True, name="backup-loop").start()
