"""
errlog.py — لاگ کم‌حجم برای خطاهایی که قبلاً با `except Exception: pass` بی‌صدا نادیده گرفته می‌شدند.

رفتار برنامه عوض نمی‌شود (خطا همچنان نادیده گرفته می‌شود)، فقط ردپایش در لاگ می‌ماند:
- هر (فایل، خط، نوع خطا) حداکثر هر ۱۰ دقیقه یک بار چاپ می‌شود تا لاگ پر نشود.
- خطاهای عادیِ تلگرام (پیام پاک‌شده، تغییر نکردنِ متن، بلاک‌کردنِ ربات توسط کاربر و ...) چاپ نمی‌شوند.
"""
import os
import sys
import time

_WINDOW_SEC = 600
_seen = {}

# خطاهای عادی و بی‌ضرر که با چاپ‌شدنشان فقط لاگ شلوغ می‌شود
_BENIGN_TEXT = (
    "message is not modified", "message to delete not found", "message can't be deleted",
    "message to edit not found", "message_not_modified", "message_id_invalid",
    "message_delete_forbidden", "message to forward not found", "query is too old",
    "query id is invalid", "bot was blocked", "user is blocked", "user_is_blocked",
    "chat not found", "user is deactivated", "input_user_deactivated", "peer_id_invalid",
    "chat_write_forbidden", "have no rights to send", "not enough rights", "chat_admin_required",
    "forbidden: ",
)
_BENIGN_TYPES = {
    "MessageNotModified", "MessageIdInvalid", "MessageDeleteForbidden", "UserIsBlocked",
    "ChatWriteForbidden", "PeerIdInvalid", "ChatAdminRequired", "TelegramForbiddenError",
    "InputUserDeactivated", "UserDeactivated", "UserDeactivatedBan",
}


def swallowed(e=None):
    """خطای نادیده‌گرفته‌شده را (کم‌حجم) لاگ می‌کند. هیچ‌وقت خودش خطا نمی‌دهد."""
    try:
        name = type(e).__name__
        text = str(e).lower()
        if name in _BENIGN_TYPES or any(p in text for p in _BENIGN_TEXT):
            return
        f = sys._getframe(1)
        key = (f.f_code.co_filename, f.f_lineno, name)
        now = time.time()
        if now - _seen.get(key, 0) < _WINDOW_SEC:
            return
        _seen[key] = now
        # محل واقعیِ بروز خطا (عمیق‌ترین فریم traceback)
        origin = ""
        tb = getattr(e, "__traceback__", None)
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        if tb is not None:
            origin = f" (origin {os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno})"
        where = f"{os.path.basename(f.f_code.co_filename)}:{f.f_lineno} in {f.f_code.co_name}"
        print(f"[SWALLOWED] {where}: {name}: {repr(e)[:200]}{origin}", flush=True)
    except Exception:
        pass


# ───────────────── لاگ فقط-باگ ─────────────────
def bug(msg=""):
    """یک خط تمیز برای باگ واقعی (بدون traceback طولانی). محل خطا از exception جاری خوانده می‌شود.
    پیام تکراری تا ۱۰ دقیقه دوباره چاپ نمی‌شود."""
    try:
        text = " ".join(str(msg).split())[:300]
        et, ev, tb = sys.exc_info()
        origin = ""
        if tb is not None:
            while tb.tb_next is not None:
                tb = tb.tb_next
            origin = f" @ {os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}"
        line = f"[BUG] {text}{origin}"
        key = ("bug", line)
        now = time.time()
        if now - _seen.get(key, 0) < _WINDOW_SEC:
            return
        _seen[key] = now
        print(line, flush=True)
    except Exception:
        pass


def setup():
    """لاگ‌های ماژول‌ها (pyrogram/aiogram/asyncio) بدون traceback و فقط ERROR به بالا؛ خطاهای کشف‌نشده هم تک‌خطی."""
    import logging
    import warnings

    warnings.filterwarnings("ignore")
    for _n in ("huggingface_hub", "httpx", "httpcore", "urllib3", "asyncio"):   # لاگ‌های خودِ کتابخانه؛ پیام کوتاه خودمان کافی است
        logging.getLogger(_n).setLevel(logging.CRITICAL)

    class _OneLine(logging.Formatter):
        def format(self, record):
            return f"[BUG] {record.name}: {' '.join(record.getMessage().split())[:300]}"

    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(_OneLine())

    class _Quiet(logging.Filter):   # پیام‌های بی‌خطر huggingface_hub که BUG نیستند
        def filter(self, record):
            return "No files have been modified since last commit" not in record.getMessage()
    h.addFilter(_Quiet())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.ERROR)

    def _hook(et, ev, tb):
        try:
            while tb is not None and tb.tb_next is not None:
                tb = tb.tb_next
            loc = f" @ {os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}" if tb else ""
            print(f"[BUG] crash: {et.__name__}: {' '.join(str(ev).split())[:300]}{loc}", flush=True)
        except Exception:
            pass
    sys.excepthook = _hook
