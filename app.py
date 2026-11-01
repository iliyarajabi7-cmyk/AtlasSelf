import logging
import threading
import subprocess
import sys
import time
import traceback
import os
import re
from flask import Flask, send_from_directory, abort

app = Flask(__name__)
logging.getLogger("werkzeug").setLevel(logging.ERROR)   # لاگ درخواست‌های HTTP (GET / ...) نیاید

CONFIG_EXIT_CODE = 78      # هم‌خوان با env_config.py: متغیر محیطی اجباری تنظیم نشده
STATUS = {}                # نام اسکریپت -> "config_error" (برای نمایش در صفحه‌ی اصلی)

def run_script(script_name):
    delay = 5
    while True:
        started = time.time()
        try:
            print(f"[START] ▶️ {script_name} اجرا شد", flush=True)
            subprocess.run([sys.executable, "-u", script_name], check=True)
        except subprocess.CalledProcessError as e:
            if e.returncode == CONFIG_EXIT_CODE:
                # پیکربندی ناقص: ری‌استارت چیزی را درست نمی‌کند؛ یک بار واضح اعلام و متوقف می‌شویم
                STATUS[script_name] = "config_error"
                print(f"[BUG] {script_name} به‌خاطر متغیر محیطی تنظیم‌نشده متوقف شد و ری‌استارت نمی‌شود. متغیرها را کامل کن و Restart کن.", flush=True)
                return
            print(f"[BUG] {script_name} با خطا متوقف شد (کد {e.returncode}) و دوباره راه‌اندازی می‌شود.", flush=True)
        except Exception as e:
            print(f"[BUG] کرش در اجرای {script_name}: {type(e).__name__}: {str(e)[:200]}", flush=True)

        # اگر زود و پشت‌سرهم کرش کرد، فاصله‌ی ری‌استارت دو برابر می‌شود (تا ۵ دقیقه)؛ اگر بیش از ۱ دقیقه کار کرده بود به ۵ ثانیه برمی‌گردد
        uptime = time.time() - started
        if uptime > 60:
            delay = 5
        time.sleep(delay)
        if uptime <= 60:
            delay = min(delay * 2, 300)

def run_master():
    run_script("master_bot.py")

def run_core():
    run_script("core_bot.py")

def run_panel():
    run_script("panel_bot.py")

@app.route('/')
def home():
    if any(v == "config_error" for v in STATUS.values()):
        return "<h1>⚠️ پیکربندی ناقص است؛ لاگ سرور را ببین.</h1>"
    return "<h1>🚀 Iliya SaaS Bots are Running Successfully!</h1>"

@app.route('/pimg/<name>')
def panel_image(name):
    """عکس‌های ساخته‌شده‌ی موقت پنل (تلگرام برای ارسال نتیجه‌ی اینلاین از اینجا می‌خواند)."""
    if not re.fullmatch(r"[a-f0-9]{16}\.jpg", name):
        abort(404)
    return send_from_directory(os.path.abspath(os.path.join("data", "panelimg_tmp")), name, mimetype="image/jpeg")

@app.route('/bmedia/<name>')
def banner_media(name):
    """عکس بنرِ تبچی/منشی (کپی موقتِ ۱۶ حرفیِ تصادفی)؛ تلگرام برای ارسال نتیجه‌ی اینلاین عکس‌دار از اینجا می‌خواند."""
    if not re.fullmatch(r"[a-f0-9]{16}\.jpg", name):
        abort(404)
    return send_from_directory(os.path.abspath(os.path.join("data", "bmedia_tmp")), name, mimetype="image/jpeg")

if __name__ == "__main__":
    import backup
    backup.start()   # اگر دیتابیس خالی شده بود از آخرین بکاپ برمی‌گردد (قبل از اجرای ربات‌ها)
    threading.Thread(target=run_master, daemon=True).start()
    threading.Thread(target=run_core, daemon=True).start()
    threading.Thread(target=run_panel, daemon=True).start()
    app.run(host="0.0.0.0", port=7860)
