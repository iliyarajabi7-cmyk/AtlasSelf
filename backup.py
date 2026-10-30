"""
backup.py — بکاپ محلیِ خودکار از پوشه‌ی data/ (دیتابیس) + بازیابی خودکار اگر دیتابیس خالی شده باشد.

- موقع روشن شدن و بعد از آن هر ۶ ساعت، یک zip از data/ در پوشه‌ی backups/ ساخته می‌شود (آخرین ۸ تا نگه داشته می‌شوند).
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
KEEP = 8
INTERVAL = 6 * 3600


def _has_users():
    try:
        return any(n.endswith(".json") for n in os.listdir(USERS_DIR))
    except OSError:
        return False


def _backups():
    return sorted(glob.glob(os.path.join(BACKUP_DIR, "data_*.zip")))


def make_backup():
    if not _has_users():
        return None      # دیتابیس خالی را بکاپ نمی‌گیریم تا بکاپ سالم رو بازنویسی/جابه‌جا نکند
    os.makedirs(BACKUP_DIR, exist_ok=True)
    path = os.path.join(BACKUP_DIR, time.strftime("data_%Y%m%d_%H%M%S.zip"))
    tmp = path + ".tmp"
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
    for old in _backups()[:-KEEP]:
        try:
            os.remove(old)
        except OSError:
            pass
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
    while True:
        time.sleep(INTERVAL)
        try:
            make_backup()
        except Exception as e:
            print(f"[BUG] [DB] بکاپ ناموفق: {type(e).__name__}: {str(e)[:100]}", flush=True)


def start():
    restore_if_empty()
    print(f"[DB] {count_users()} کاربر در دیتابیس محلی پیدا شد.", flush=True)
    try:
        make_backup()
    except Exception as e:
        print(f"[BUG] [DB] بکاپ ناموفق: {type(e).__name__}: {str(e)[:100]}", flush=True)
    threading.Thread(target=_loop, daemon=True).start()
