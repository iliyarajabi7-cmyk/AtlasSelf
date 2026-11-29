"""
app.py — ران‌کنندهٔ ربات‌ها + سرور مینی اپ.

- سه اسکریپت master_bot.py / core_bot.py / panel_bot.py را اجرا و در صورت کرش دوباره بالا می‌آورد.
- بکاپ خودکار دیتابیس (backup.py) را فعال می‌کند.
- سایت/مینی‌اپ ادمین (adminapp.py: صفحهٔ HTML + API) روی /admin؛ لاگ زنده، وضعیت و ریستارت ربات‌ها را از همین فایل می‌گیرد.
- مینی اپ (miniapp.py: صفحهٔ HTML + API، با داده‌ی همان دیتابیس data/) را روی /miniapp بالا می‌آورد
  (روی پورت PORT یا 7860 / 8000 / 7861). روی cPanel/Passenger مینی اپ مستقیم از passenger_wsgi.py سرو می‌شود.
"""
import os
import re
import json
import hmac
import hashlib
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
import sys
import time
import subprocess
import threading

import env_config as _env

try:
    import adminapp as _admin     # لاگ/وضعیت مشترک با سایت ادمین (فقط فایل می‌نویسد؛ اگر نبود ربات‌ها بی‌تأثیرند)
except Exception:
    _admin = None

CONFIG_EXIT_CODE = 78      # هم‌خوان با env_config.py: متغیر محیطی اجباری تنظیم نشده
SERVICES = ["master_bot.py", "core_bot.py", "panel_bot.py"]
_TOKEN_RE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")   # توکن ربات در لاگ چاپ نشود


def _fix_stdio():
    """روی بعضی هاست‌ها (cPanel) خروجی پایتون ascii است و چاپ متن فارسی UnicodeEncodeError می‌دهد."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_fix_stdio()


def applog(msg):
    try:
        print(_TOKEN_RE.sub("«توکن»", str(msg)), flush=True)
    except Exception:
        try:
            print(_TOKEN_RE.sub("<token>", str(msg)).encode("ascii", "replace").decode("ascii"), flush=True)
        except Exception:
            pass
    if _admin:
        _admin.add_log("app.py", msg)     # صفحهٔ «لاگ‌ها» در سایت ادمین


# ───── قفل تک‌نسخه‌ای ربات‌ها ─────
# فقط «یک» پروسه (یا Passenger یا ترمینال) اجازهٔ اجرای ربات‌ها را دارد؛ نسخهٔ دوم هم‌زمان با اولی
# باعث تداخل تلگرام (getUpdates)، فشار منابع هاست و ارور ۵۰۳ می‌شد.
try:
    import fcntl
except ImportError:
    fcntl = None
import signal
import atexit

_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.join(_DIR, "data")
BOTS_LOCK = os.path.join(_DATA, ".bots.lock")
BOTS_PIDS = os.path.join(_DATA, ".bots.pids")
_lock_fd = [None]
_stop = threading.Event()
_children = {}
_children_lock = threading.Lock()
STATUS = {}                # نام اسکریپت -> "running" | "restarting" | "config_error"  (سایت ادمین از روی فایل وضعیت نشان می‌دهد)
RESTARTS = {}              # نام اسکریپت -> تعداد دفعاتی که بعد از کرش دوباره بالا آمده
MANUAL_RESTART = set()     # اسکریپت‌هایی که ادمین از سایت ریستارتشان کرده (کرش حساب نمی‌شود)
START_TIME = time.time()
_status_thread = [None]


def _publish_status(stopped=False):
    if _admin:
        _admin.write_status(START_TIME, {sc: {"status": STATUS.get(sc, "unknown"), "restarts": RESTARTS.get(sc, 0)} for sc in SERVICES},
                            stopped=stopped)


def _status_loop():
    """هر ۲ ثانیه درخواست ریستارت سایت را انجام می‌دهد و هر ۵ ثانیه وضعیت را برای سایت ادمین می‌نویسد."""
    n = 0
    while True:
        try:
            if _admin:
                for sc in _admin.pop_restart_requests():
                    with _children_lock:
                        pr = _children.get(sc)
                    if pr is None or pr.poll() is not None:
                        applog(f"[SITE] ⚠️ درخواست ریستارت {sc} رسید ولی الان در حال بالا آمدن است.")
                        continue
                    MANUAL_RESTART.add(sc)
                    applog(f"[SITE] 🔄 ریستارت {sc} طبق درخواست مدیر انجام می‌شود.")
                    try:
                        pr.terminate()
                        threading.Timer(10, lambda p=pr: p.poll() is None and p.kill()).start()
                    except Exception:
                        MANUAL_RESTART.discard(sc)
                if n % 3 == 0:
                    _publish_status()
        except Exception:
            pass
        n += 1
        time.sleep(2)


def _start_status_thread():
    if _status_thread[0] is None and _admin:
        _status_thread[0] = threading.Thread(target=_status_loop, daemon=True, name="admin-status")
        _status_thread[0].start()


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def lock_holder():
    """(pid, role) نگهدارندهٔ فعلی قفل یا (None, '')."""
    try:
        with open(BOTS_LOCK, "r") as f:
            a = f.read().split()
        pid = int(a[0])
        return (pid, a[1] if len(a) > 1 else "") if _pid_alive(pid) else (None, "")
    except Exception:
        return None, ""


def bots_running():
    return _lock_fd[0] is not None


def try_bots_lock(role):
    """تلاش بدون انتظار برای گرفتن قفل. True = این پروسه مالک اجرای ربات‌هاست."""
    if _lock_fd[0] is not None:
        return True
    try:
        os.makedirs(_DATA, exist_ok=True)
        fd = open(BOTS_LOCK, "a+")
        if fcntl:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                fd.close()
                return False
        fd.seek(0)
        fd.truncate()
        fd.write(f"{os.getpid()} {role}\n")
        fd.flush()
        _lock_fd[0] = fd
        return True
    except Exception:
        return False


def _release_lock():
    fd = _lock_fd[0]
    _lock_fd[0] = None
    if fd is not None:
        try:
            if fcntl:
                fcntl.flock(fd, fcntl.LOCK_UN)
            fd.close()
        except Exception:
            pass


def _save_pids():
    try:
        with open(BOTS_PIDS, "w") as f:
            f.write(" ".join(str(p.pid) for p in _children.values()))
    except Exception:
        pass


def _reap_stale():
    """ربات‌های یتیم‌مانده از اجرای قبلی (مثلاً وقتی Passenger کشته شد) را می‌بندد تا دوتا نشوند."""
    try:
        with open(BOTS_PIDS, "r") as f:
            pids = [int(x) for x in f.read().split()]
    except Exception:
        return
    for pid in pids:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().decode("utf-8", "replace")
            if any(sc in cmd for sc in SERVICES):
                os.kill(pid, signal.SIGTERM)
                applog(f"[START] ربات یتیم قبلی (pid {pid}) بسته شد.")
        except Exception:
            pass
    try:
        os.remove(BOTS_PIDS)
    except OSError:
        pass


def stop_bots():
    """توقف تمیز ربات‌ها و آزاد کردن قفل (برای واگذاری به پروسهٔ دیگر)."""
    _stop.set()
    with _children_lock:
        procs = list(_children.values())
    for pr in procs:
        try:
            pr.terminate()
        except Exception:
            pass
    deadline = time.time() + 8
    for pr in procs:
        try:
            pr.wait(timeout=max(0.1, deadline - time.time()))
        except Exception:
            try:
                pr.kill()
            except Exception:
                pass
    try:
        os.remove(BOTS_PIDS)
    except OSError:
        pass
    _release_lock()
    _publish_status(stopped=True)
    applog("[START] ربات‌ها در این پروسه متوقف شدند.")


atexit.register(lambda: stop_bots() if bots_running() else None)


def start_bots(role):
    """اگر قفل آزاد بود ربات‌ها را در همین پروسه بالا می‌آورد. خروجی: True/False."""
    if not try_bots_lock(role):
        return False
    _reap_stale()
    _stop.clear()
    _start_status_thread()
    for sname in SERVICES:
        threading.Thread(target=run_script, args=(sname,), daemon=True, name=f"bot-{sname}").start()
    applog(f"[START] ربات‌ها در این پروسه ({role}) اجرا شدند.")
    return True


# ───── اجرای ربات‌ها ─────
def _pump(script_name, proc):
    for raw in iter(proc.stdout.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip()
        if line:
            try:
                print(_TOKEN_RE.sub("«توکن»", line), flush=True)
            except Exception:
                pass
            if _admin:
                _admin.add_log(script_name, line)     # صفحهٔ «لاگ‌ها» در سایت ادمین (با نام ربات)


def run_script(script_name):
    delay = 5
    while not _stop.is_set():
        started = time.time()
        rc = None
        try:
            applog(f"[START] ▶️ {script_name} اجرا شد")
            STATUS[script_name] = "running"
            env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            proc = subprocess.Popen([sys.executable, "-u", script_name],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
            with _children_lock:
                _children[script_name] = proc
                _save_pids()
            _pump(script_name, proc)
            rc = proc.wait()
        except Exception as e:
            applog(f"[BUG] کرش در اجرای {script_name}: {type(e).__name__}: {str(e)[:200]}")
            STATUS[script_name] = "restarting"
            RESTARTS[script_name] = RESTARTS.get(script_name, 0) + 1

        if _stop.is_set():
            return
        if script_name in MANUAL_RESTART:       # ریستارت دستی از سایت ادمین؛ کرش حساب نمی‌شود
            MANUAL_RESTART.discard(script_name)
            applog(f"[START] 🔄 {script_name} طبق درخواست مدیر ریستارت شد")
            delay = 5
            time.sleep(1)
            continue
        if rc == CONFIG_EXIT_CODE:
            STATUS[script_name] = "config_error"
            applog(f"[BUG] {script_name} به‌خاطر متغیر محیطی تنظیم‌نشده متوقف شد و ری‌استارت نمی‌شود. متغیرها را کامل کن و دوباره اجرا کن.")
            return
        if rc not in (None, 0):
            applog(f"[BUG] {script_name} با خطا متوقف شد (کد {rc}) و دوباره راه‌اندازی می‌شود.")
            STATUS[script_name] = "restarting"
            RESTARTS[script_name] = RESTARTS.get(script_name, 0) + 1

        # کرش‌های پشت‌سرهم → فاصلهٔ ری‌استارت دو برابر می‌شود (تا ۵ دقیقه)
        uptime = time.time() - started
        if uptime > 60:
            delay = 5
        time.sleep(delay)
        if uptime <= 60:
            delay = min(delay * 2, 300)


# ───── مینی اپ ─────
def start_health_server():
    import miniapp
    miniapp.serve_ports(log=applog)


if __name__ == "__main__":
    # فقط ربات‌ها (از ترمینال):  nohup python3 app.py > bots.log 2>&1 &
    # سایت/مینی‌اپ جداست و با passenger_wsgi.py (Start/Restart اپ در cPanel) بالا می‌آید.
    # اگر جایی غیر از cPanel (مثلاً HuggingFace) سایت هم لازم است: SERVE_WEB=1
    if not try_bots_lock("terminal"):
        pid, role = lock_holder()
        applog(f"[WARN] ربات‌ها همین الان در پروسهٔ دیگری (pid {pid}) اجرا هستند؛ نسخهٔ دوم اجرا نشد. "
               "برای راه‌اندازی دوباره اول آن را ببند: pkill -f \"python3 app.py\"")
        sys.exit(0)
    import backup
    backup.start(log=applog)   # اگر دیتابیس خالی بود از آخرین بکاپ برمی‌گردد (قبل از اجرای ربات‌ها)
    if os.environ.get("SERVE_WEB", "") == "1":
        start_health_server()
    _reap_stale()
    _stop.clear()
    _start_status_thread()
    for sname in SERVICES:
        threading.Thread(target=run_script, args=(sname,), daemon=True).start()
    applog("[START] ربات‌ها اجرا شدند.")
    while True:
        time.sleep(3600)
