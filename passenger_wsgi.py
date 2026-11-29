# -*- coding: utf-8 -*-
"""
passenger_wsgi.py — اجرای سلف روی هاست اشتراکی (cPanel > Setup Python App)

- درخواست‌های وب مستقیم به miniapp.wsgi_app (مینی اپ: صفحه + API) داده می‌شوند؛
  دیگر سرور/پروکسی داخلی در کار نیست (علت ارورهای «Connection reset» و «timed out» قبلی).
- این فایل «فقط سایت/مینی‌اپ» را بالا می‌آورد. ربات‌ها و بکاپ جدا و از ترمینال اجرا می‌شوند: python3 app.py
- اگر هر خطایی پیش بیاید، به‌جای ارور 500 مبهم متن خطا نمایش داده و کامل در wsgi_error.log ذخیره می‌شود.
"""
import os
import sys
import threading
import time
import signal
import traceback

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)
os.chdir(_DIR)

for _s in (sys.stdout, sys.stderr):      # cPanel: خروجی پیش‌فرض ascii است و متن فارسی کرش می‌دهد
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_ERR = None
_yield_until = 0
_lock = threading.Lock()
_started = False


def _log_err(title):
    tb = traceback.format_exc()
    try:
        with open(os.path.join(_DIR, "wsgi_error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n=== {title} ===\n{tb}\n")
    except Exception:
        pass
    try:
        sys.stderr.write(f"[WSGI] {title}\n{tb}\n")
        sys.stderr.flush()
    except Exception:
        pass
    return tb.strip().splitlines()[-1] if tb.strip() else title


try:
    import miniapp as _mini
except Exception:
    _ERR = "import miniapp failed: " + _log_err("import miniapp failed")
    _mini = None

def _plain(start_response, code, text):
    b = text.encode("utf-8", "replace")
    start_response(code, [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(b)))])
    return [b]


def application(environ, start_response):
    if _mini is None:
        return _plain(start_response, "500 Internal Server Error", f"سلف بالا نیامد:\n{_ERR}\n(جزئیات کامل: wsgi_error.log)")
    try:
        return _mini.wsgi_app(environ, start_response)
    except Exception:
        return _plain(start_response, "500 Internal Server Error", "internal error: " + _log_err("wsgi_app failed"))

