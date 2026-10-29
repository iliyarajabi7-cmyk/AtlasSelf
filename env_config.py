"""
env_config.py — تنظیمات حساس پروژه فقط از متغیرهای محیطی (یا فایل .env کنار پروژه) خوانده می‌شوند.

- اگر فایل .env کنار همین فایل باشد، یک‌بار خوانده می‌شود (مقادیر موجود در محیط سیستم/هاست override نمی‌شوند).
- روی HuggingFace Space / Docker / سرور: همین متغیرها را در بخش Secrets/Environment تنظیم کن و فایل .env لازم نیست.
- هیچ‌وقت .env را در گیت/ZIP/ریپوی عمومی قرار نده.
"""
import os

CONFIG_EXIT_CODE = 78   # app.py با این کد می‌فهمد مشکل از پیکربندی است و ری‌استارت بی‌فایده است

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.lower().startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                if k and k not in os.environ:
                    os.environ[k] = v
    except FileNotFoundError:
        pass
    except Exception as e:  # فایل خراب نباید برنامه را بی‌صدا از کار بیندازد
        print(f"[ENV] خواندن .env ناموفق: {e!r}", flush=True)


_load_dotenv(os.path.join(_BASE_DIR, ".env"))


def get(name, default=""):
    """مقدار اختیاری؛ اگر تنظیم نشده بود default برمی‌گردد."""
    v = os.environ.get(name)
    if v is None:
        return default
    v = v.strip()
    return v if v else default


def _config_error(msg):
    print(f"⛔ [CONFIG] {msg}", flush=True)
    raise SystemExit(CONFIG_EXIT_CODE)


def require(name):
    """مقدار اجباری؛ اگر نبود برنامه با پیام واضح و کد خروج ۷۸ متوقف می‌شود (به‌جای اجرا با مقدار پیش‌فرض ناامن)."""
    v = get(name, "")
    if not v:
        _config_error(f"متغیر محیطی اجباری «{name}» تنظیم نشده است. فایل .env.example را ببین.")
    return v


def require_int(name):
    v = require(name)
    try:
        return int(v)
    except ValueError:
        _config_error(f"متغیر محیطی «{name}» باید عدد باشد (مقدار فعلی معتبر نیست).")
