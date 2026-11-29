from errlog import swallowed as _swallowed
from errlog import bug as _bug, setup as _log_setup
_log_setup()
import asyncio
import io
import re
import env_config as _env
import panel_images
from panel_bot import PANEL_LAYOUT, PANEL_NAMES
import json
import os
import threading
import random
import string
import jdatetime
import requests
import traceback
import uuid
import html as html_lib
import time
from datetime import datetime, timezone, timedelta

from aiogram import Bot, Dispatcher, types
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
    FSInputFile
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ButtonStyle

from pyrogram import Client as PyroClient, raw
from pyrogram.errors import SessionPasswordNeeded

API_ID = _env.require_int("API_ID")
API_HASH = _env.require("API_HASH")
BOT_TOKEN = _env.require("MASTER_BOT_TOKEN")
ADMIN_ID = _env.require_int("ADMIN_ID")
SUPPORT_ID = "@Im_Iliiya"
CHANNEL_ID = "https://t.me/AtlasSelf"

CARD_NUMBER = _env.get("CARD_NUMBER", "6037990000000000")   # بهتر است در .env بگذاری تا برای تغییرش نیاز به آپلود دوباره‌ی کد نباشد
CARD_NAME = _env.get("CARD_NAME", "نام شما")

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

DEFAULT_APP_VERSION = "1.0.0"

_REAL_DEVICES = [
    "Samsung Galaxy S23 Ultra", "Samsung Galaxy S22", "Samsung Galaxy A54",
    "Samsung Galaxy S21 FE", "Xiaomi 13 Pro", "Xiaomi Redmi Note 12",
    "Xiaomi 12T", "Google Pixel 7", "Google Pixel 8 Pro", "OnePlus 11",
    "OnePlus 10 Pro", "Realme GT 2", "Oppo Reno 8", "Vivo X90", "Poco F5",
]

# ══════════════════════ ایموجی‌های پریمیوم شما (همه‌ی آیدی‌ها فقط همین‌جا) ══════════════════════
# ۱) ثابت‌های آماده برای استفاده‌ی دستی داخل متن‌ها
E_CHK = '<tg-emoji emoji-id="5769266243995442483">✅</tg-emoji>'
E_LGH = '<tg-emoji emoji-id="5769268125191119580">⚡️</tg-emoji>'
E_DIA = '<tg-emoji emoji-id="5987584327913839597">💎</tg-emoji>'
E_CRS = '<tg-emoji emoji-id="5854955578899568882">❌</tg-emoji>'
E_WAL = '<tg-emoji emoji-id="5316979275461573049">👛</tg-emoji>'

# ۲) جایگزینی خودکار در تمام ربات: هر ایموجی عادی (سمت چپ) در «متن پیام‌ها» و «ابتدای متن دکمه‌ها»
#    با ایموجی پریمیومِ سمت راست عوض می‌شود. برای ایموجی جدید فقط یک خط اضافه کن:  "ایموجی": "آیدی",
PREMIUM_EMOJI_MAP = {
    "✅": "5769266243995442483",
    "❌": "5854955578899568882",
    "⚡": "5769268125191119580",
    "💎": "5987584327913839597",
    "👛": "5316979275461573049",
    "🔙": "5960671702059848143",
    "⚠": "6035149308305612444",
    "🟢": "5764642380988817099",
    "🔴": "5807782733316888259",
    "🎁": "6001538474795078519",
    "💰": "6001434068435079689",
    "👤": "5879770735999717115",
    "🚫": "5938302546014638461",
    "⏳": "5992213576809453316",
    "💳": "6035369622948027228",
    "🔋": "5791679101332886067",
    "➖": "5814516949979239195",
    "🔗": "6001078118725456537",
    "📲": "5834655325780710284",
    "💬": "5938359183748370657",
    "📱": "5834655325780710284",
    "💸": "5992391822247206143",
    "🌐": "5938398023137628324",
    "🔢": "5938015852652663406",
    "🔒": "5938115019152560803",
    "🎉": "5193209274452425995",
    "👇": "5937997208199631548",
    "🎛": "5798385735715261675",
    "➕": "6035117418173441443",
    "👨‍💻": "5834734348884075863",
    "📢": "5830203935775789535",
    "⏸": "5935893009232040048",
    "👁‍🗨": "5938388342281343001",
    "❓": "6037181145664198594",
    "🏆": "6089185885289454318",
}

# ۳) هفت ایموجی متن «❓ سلف چیست؟» به ترتیب (🤖 ✨ 📸 🎙 📢 🎵 ⚡)
PE_WHAT_IS = ("5287564109603158826", "5366256839702889317", "5775985995207937755", "5256167202884694856",
              "5271983638995545748", "5931768393223901245", "5006001455430108173")
# ══════════════════════════════════════════════════════════════════════════════

def _random_device_name():
    return random.choice(_REAL_DEVICES)

# دیوایس ثابت برای لاگین‌های جدید (فقط انگلیسی)
LOGIN_DEVICE_MODEL = "iPhone 19 Pro Max"
LOGIN_SYSTEM_VERSION = "iOS 26.0"

def build_device_params(brand=None, existing=None, login=False):
    # login=True: لاگین/ورود جدید → همیشه دیوایس ثابت بالا
    if login:
        return {
            "device_model": LOGIN_DEVICE_MODEL,
            "system_version": LOGIN_SYSTEM_VERSION,
            "app_version": brand or (existing or {}).get("app_version") or DEFAULT_APP_VERSION,
        }
    if existing and existing.get("device_model"):
        return {
            "device_model": existing.get("device_model"),
            "system_version": existing.get("system_version") or "1.0",
            "app_version": brand or existing.get("app_version") or DEFAULT_APP_VERSION,
        }
    return {
        "device_model": _random_device_name(),
        "system_version": f"Android {random.randint(11, 14)}",  
        "app_version": brand or DEFAULT_APP_VERSION,
    }

# حالت ParseMode به HTML تغییر یافت
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# ───────────── ایموجی پریمیوم خودکار: متن پیام‌ها + دکمه‌های شیشه‌ای (آیدی‌ها در بخش بالای فایل) ─────────────
_PE_KEYS = "|".join(re.escape(k) for k in PREMIUM_EMOJI_MAP)
_PE_RE = re.compile("(" + _PE_KEYS + ")\uFE0F?")
_PE_LEAD_RE = re.compile(r"^\s*(" + _PE_KEYS + r")\uFE0F?\s*")
_PE_TRAIL_RE = re.compile(r"\s*(" + _PE_KEYS + r")\uFE0F?\s*$")
_TG_EMOJI_SPLIT = re.compile(r"(<tg-emoji.*?</tg-emoji>)", re.S)
_PE_TEXT_METHODS = {"SendMessage", "EditMessageText", "SendPhoto", "EditMessageCaption", "SendDocument", "SendVideo", "SendAnimation", "SendAudio"}

def premiumize_html(text):
    """ایموجی‌های عادیِ PREMIUM_EMOJI_MAP را با تگ ایموجی پریمیوم عوض می‌کند (تگ‌های tg-emoji موجود دست‌نخورده می‌مانند)."""
    parts = _TG_EMOJI_SPLIT.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = _PE_RE.sub(lambda m: f'<tg-emoji emoji-id="{PREMIUM_EMOJI_MAP[m.group(1)]}">{m.group(0)}</tg-emoji>', parts[i])
    return "".join(parts)

def premiumize_markup(markup):
    """ایموجی ابتدا یا انتهای متن هر دکمه‌ی شیشه‌ای را به آیکن پریمیوم (icon_custom_emoji_id) تبدیل می‌کند. اگر تغییری نبود None برمی‌گرداند."""
    rows = getattr(markup, "inline_keyboard", None)
    if not rows: return None
    new_rows, changed = [], False
    for row in rows:
        nr = []
        for b in row:
            t = getattr(b, "text", None)
            if isinstance(t, str) and not getattr(b, "icon_custom_emoji_id", None):
                m = _PE_LEAD_RE.match(t)
                if m and t[m.end():].strip():
                    b = b.model_copy(update={"text": t[m.end():], "icon_custom_emoji_id": PREMIUM_EMOJI_MAP[m.group(1)]})
                    changed = True
                else:
                    m = _PE_TRAIL_RE.search(t)
                    if m and t[:m.start()].strip():
                        b = b.model_copy(update={"text": t[:m.start()].rstrip(), "icon_custom_emoji_id": PREMIUM_EMOJI_MAP[m.group(1)]})
                        changed = True
            nr.append(b)
        new_rows.append(nr)
    return markup.model_copy(update={"inline_keyboard": new_rows}) if changed else None

try:
    from aiogram.client.session.middlewares.base import BaseRequestMiddleware

    class PremiumEmojiMiddleware(BaseRequestMiddleware):
        async def __call__(self, make_request, bot, method):
            originals = {}
            try:
                if type(method).__name__ in _PE_TEXT_METHODS and not (getattr(method, "entities", None) or getattr(method, "caption_entities", None)):
                    pm = getattr(method, "parse_mode", None)
                    if not isinstance(pm, str) or pm.upper() == "HTML":   # متن‌های HTML (پیش‌فرض ربات)
                        for attr in ("text", "caption"):
                            v = getattr(method, attr, None)
                            if isinstance(v, str) and v:
                                nv = premiumize_html(v)
                                if nv != v:
                                    originals[attr] = v
                                    setattr(method, attr, nv)
                rm = getattr(method, "reply_markup", None)
                if rm is not None and hasattr(rm, "inline_keyboard"):
                    nrm = premiumize_markup(rm)
                    if nrm is not None:
                        originals["reply_markup"] = rm
                        setattr(method, "reply_markup", nrm)
            except Exception as _e:
                pass
                for a_, v_ in originals.items():
                    try: setattr(method, a_, v_)
                    except Exception as _swl: _swallowed(_swl)
                originals = {}
            try:
                return await make_request(bot, method)
            except Exception as _e:
                _msg = str(_e).lower()
                # اگه تلگرام ایموجی/آیکن پریمیوم را نپذیرفت، همان پیام با ایموجی ساده ارسال می‌شود
                if originals and "not modified" not in _msg and any(k in _msg for k in ("emoji", "entit", "parse", "button", "icon", "document_invalid")):
                    pass
                    for a_, v_ in originals.items(): setattr(method, a_, v_)
                    return await make_request(bot, method)
                raise

    bot.session.middleware(PremiumEmojiMiddleware())
except Exception as _pe_err:
    pass

REPO_ID = _env.get("HF_REPO_ID")
HF_TOKEN = _env.get("HF_TOKEN") or None

user_states = {}
temp_clients = {}

def get_iran_time(): return datetime.now(IRAN_TZ)

from db_store import load_db, save_db, pull_from_hf, encrypt_session, decrypt_session, signal_core  # دیتابیس فایل‌های مجزا (data/users/*.json) با ذخیره‌ی diff/merge

_db = load_db()
if "config" not in _db: _db["config"] = {}
_db["config"]["is_active"] = _db["config"].get("is_active", True)
_db["config"]["price_per_mah"] = 20  # 🆕 با مصرف ۳ میلی‌آمپر در ساعت، ماهانه = 43,200 تومان (رند و بین ۳۵ تا ۴۵ هزار تومان)
_db["config"]["gift_codes"] = _db["config"].get("gift_codes", {})
_db["config"]["fjoin_active"] = _db["config"].get("fjoin_active", False)
_db["config"]["fjoin"] = _db["config"].get("fjoin", [])
_db["config"]["gateway"] = _db["config"].get("gateway", {"active": False, "merchant": ""})
# پاکسازیِ دیتای قدیمیِ بازار نماینده‌ها (قابلیتش حذف شده)
_db["config"].pop("discount_reseller_codes", None)
_db.pop("reseller_market", None)

# مصرف ساعتی ثابت سلف؛ مقداری که ادمین تنظیم کرده با ری‌استارت ریست نمی‌شود (قیمت تک‌تک ماژول‌ها حذف شد)
_db["config"]["module_prices"] = {"full_package": (_db["config"].get("module_prices") or {}).get("full_package", 3)}

_db["config"].pop("panel_config", None)  # چیدمان پنل حالا داخل panel_bot.py است
save_db(_db)

def init_user(db, user_id, message=None):
    uid = str(user_id)
    if uid == "config": return
    if uid not in db:
        first_name = message.from_user.first_name if message else "کاربر"
        username = message.from_user.username if message else ""
        db[uid] = {
            "status": "inactive", "mah_balance": 0,
            "join_date": jdatetime.datetime.fromgregorian(datetime=get_iran_time()).strftime("%Y/%m/%d - %H:%M"),
            "last_test_date": None, "paused_at": None, "phone": None,
            "first_name": first_name, "username": username,
            "invited_by": None, "fjoin_passed": False
        }

def esc(t):
    """متن امن برای HTML تلگرام."""
    return html_lib.escape(str(t if t is not None else ""), quote=False)

def normalize_chat_ref(raw_ref):
    """ورودی ادمین (آیدی عددی، -100…، @username یا لینک t.me) را به چیزی که API تلگرام می‌فهمد تبدیل می‌کند."""
    s = str(raw_ref if raw_ref is not None else "").strip()
    s = re.sub(r"^(https?://)?(www\.)?t\.me/", "", s, flags=re.I).split("?")[0].strip("/ ").lstrip("@").strip()
    if not s: return None
    t = s.translate(_DIGIT_MAP)
    if re.fullmatch(r"-?\d{5,}", t):
        if t.startswith("-"): return int(t)
        return int("-100" + t)
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,}", s): return "@" + s
    return None

def fjoin_link(ch):
    """لینک معتبر برای دکمه‌ی کانال (اگر لینک ذخیره‌شده خراب بود، از یوزرنیم ساخته می‌شود تا دکمه‌ها خطا ندهند)."""
    link = str(ch.get("link") or "").strip()
    if link.lower().startswith("t.me/"): link = "https://" + link
    if re.match(r"^https?://", link, re.I): return link
    ref = normalize_chat_ref(ch.get("id"))
    if isinstance(ref, str) and ref.startswith("@"): return "https://t.me/" + ref[1:]
    return "https://t.me/" + SUPPORT_ID.lstrip("@")

async def fjoin_is_member(cid, user_id):
    """True = عضو است، False = عضو نیست، None = ربات نمی‌تواند چک کند (مثلاً ادمین کانال نیست)."""
    try:
        member = await bot.get_chat_member(cid, user_id)
    except Exception as e:
        err = str(e).lower()
        if any(x in err for x in ("user not found", "participant_id_invalid", "member not found", "user_not_participant")):
            return False
        _bug(f"[FJOIN] امکان چک عضویت در {cid} نیست (ربات باید ادمین کانال باشد): {e!r}")
        return None
    st = getattr(member.status, "value", member.status)
    if st in ("left", "kicked"): return False
    if st == "restricted": return bool(getattr(member, "is_member", True))
    return True

async def check_fjoin_status(user_id, db):
    cfg = db["config"]
    if not cfg.get("fjoin_active", False) or not cfg.get("fjoin"): return True, None
    kb = []
    all_joined = True
    for ch in cfg["fjoin"]:
        cid = normalize_chat_ref(ch.get("id"))
        if cid is None:
            _bug(f"[FJOIN] آیدی کانال نامعتبر است و نادیده گرفته شد: {ch.get('id')!r}")
            continue
        joined = await fjoin_is_member(cid, user_id)
        if joined is None:
            continue  # تنظیم اشتباه کانال نباید کاربران را برای همیشه قفل کند
        name = ch.get("name") or "کانال"
        link = fjoin_link(ch)
        if joined:
            kb.append([InlineKeyboardButton(text=f"✅ {name}", url=link, style=ButtonStyle.SUCCESS)])
        else:
            kb.append([InlineKeyboardButton(text=f"❌ {name} (عضو نیستید)", url=link, style=ButtonStyle.DANGER)])
            all_joined = False
    if not all_joined:
        kb.append([InlineKeyboardButton(text="🔄 بررسی مجدد عضویت", callback_data="check_fjoin_btn", style=ButtonStyle.PRIMARY)])
        return False, InlineKeyboardMarkup(inline_keyboard=kb)
    return True, None

def get_hourly_drain(db, user_id):
    u = db[str(user_id)]
    return db["config"]["module_prices"].get("full_package", 3)  # مصرف ساعتیِ ثابت سلف

def calculate_remaining_time(db, user_id):
    u = db[str(user_id)]
    mah = u.get("mah_balance", 0)
    drain = get_hourly_drain(db, user_id)
    if drain == 0: return "مصرف صفر (نامحدود)"
    hours = mah / drain
    days = int(hours // 24)
    rem_hours = int(hours % 24)
    if days > 0: return f"{days} روز و {rem_hours} ساعت"
    return f"{rem_hours} ساعت"

def get_numpad_keyboard(prefix):
    kb = [
        [InlineKeyboardButton(text="1", callback_data=f"{prefix}_1", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="2", callback_data=f"{prefix}_2", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="3", callback_data=f"{prefix}_3", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="4", callback_data=f"{prefix}_4", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="5", callback_data=f"{prefix}_5", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="6", callback_data=f"{prefix}_6", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="7", callback_data=f"{prefix}_7", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="8", callback_data=f"{prefix}_8", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="9", callback_data=f"{prefix}_9", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="⌫", callback_data=f"{prefix}_del", style=ButtonStyle.DANGER),
         InlineKeyboardButton(text="0", callback_data=f"{prefix}_0", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="000", callback_data=f"{prefix}_000", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="✖️ پاک کردن", callback_data=f"{prefix}_clear", style=ButtonStyle.DANGER),
         InlineKeyboardButton(text="✔️ تایید", callback_data=f"{prefix}_confirm", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔙 بازگشت", callback_data="cancel_action", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def main_menu_keyboard(db, user_id):
    u = db[str(user_id)]
    kb = [
        [InlineKeyboardButton(text="🎛 مدیریت سلف", callback_data="menu_my_sub", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="👤 پروفایل من", callback_data="menu_my_account", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="🎁 دریافت تست رایگان", callback_data="menu_free_test", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔋 فروشگاه شارژ و باتری", callback_data="menu_buy_mah", style=ButtonStyle.PRIMARY)]
    ]

    kb.append([InlineKeyboardButton(text="💸 انتقال شارژ", callback_data="menu_transfer", style=ButtonStyle.SUCCESS),
               InlineKeyboardButton(text="👁‍🗨 پیش‌نمایش پنل", callback_data="menu_glass_panel", style=ButtonStyle.SUCCESS)])

    kb.append([InlineKeyboardButton(text="🔗 شارژ رایگان", callback_data="menu_referral", style=ButtonStyle.PRIMARY)])

    kb.append([InlineKeyboardButton(text="👨‍💻 ارتباط با پشتیبانی", url="https://t.me/" + SUPPORT_ID.replace('@', ''), style=ButtonStyle.DANGER), 
               InlineKeyboardButton(text="📢 کانال رسمی", url=CHANNEL_ID, style=ButtonStyle.DANGER)])
    kb.append([InlineKeyboardButton(text="❓ سلف چیست؟", callback_data="menu_what_is", style=ButtonStyle.DANGER)])

    if user_id == ADMIN_ID:
        kb.append([InlineKeyboardButton(text="👨‍💻 پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.PRIMARY)])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def admin_inline_keyboard(db):
    status_btn = "🔴 خاموش کردن فروشگاه" if db["config"]["is_active"] else "🟢 روشن کردن فروشگاه"
    fjoin_btn = "🔴 خاموش کردن قفل کانال" if db["config"].get("fjoin_active") else "🟢 روشن کردن قفل کانال"
    gateway_btn = "🔴 خاموش کردن درگاه" if db["config"]["gateway"]["active"] else "🟢 روشن کردن درگاه"

    kb = [
        [InlineKeyboardButton(text=status_btn, callback_data="adm_toggle_store", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="💰 تغییر قیمت پایه", callback_data="adm_change_price", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="💳 شارژ کاربر", callback_data="adm_fund", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="➖ کسر شارژ", callback_data="adm_deduct", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🎁 ساخت کد تخفیف", callback_data="adm_gift", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="🛠 تعیین مصرف سلف", callback_data="adm_mod_prices", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="📢 ارسال همگانی", callback_data="adm_broadcast", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="♾ فعال‌سازی بینهایت", callback_data="adm_infinite", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text=("⚙️ مدیریت عضویت اجباری 🟢" if db["config"].get("fjoin_active") else "⚙️ مدیریت عضویت اجباری 🔴"), callback_data="adm_fj_menu", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="👥 مدیریت کاربران", callback_data="adm_users_list_page_0", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="🚫 بلاک کاربر", callback_data="adm_block_menu", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text=gateway_btn, callback_data="adm_toggle_gateway", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="⚙️ تنظیمات درگاه پرداخت", callback_data="adm_gw_menu", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🖼 عکس پنل", callback_data="adm_pimg", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🎁 ریست تست رایگان", callback_data="adm_reset_test", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="⚠️ ریست میلی‌آمپر همه", callback_data="adm_reset_mah", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text="🔄 بازخوانی دیتابیس", callback_data="adm_reload_db", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔙 بازگشت به منوی کاربری", callback_data="menu_main", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

ACTIVATION_COST = 30  # هزینه فعال‌سازی / لاگین مجدد (میلی‌آمپر)

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MAX_BUY_MAH = 1_000_000
MIN_BUY_MAH = 500

def parse_int(text, lo=1, hi=10**9):
    """عدد صحیح امن از ورودی کاربر (ارقام فارسی/عربی هم قبول می‌شود)؛ نامعتبر یا خارج از بازه ⇒ None."""
    t = str(text or "").translate(_DIGIT_MAP).replace(",", "").replace("،", "").strip()
    if not re.fullmatch(r"\d{1,12}", t): return None
    v = int(t)
    return v if lo <= v <= hi else None

def login_error_text(e, ctx="login"):
    """جزئیات خطا فقط در لاگ؛ به کاربر یک پیام عمومی و بی‌خطر نشان داده می‌شود."""
    name = type(e).__name__
    pass
    if name in ("PhoneCodeInvalid", "PhoneCodeEmpty"): return "کد واردشده اشتباه است."
    if name == "PhoneCodeExpired": return "کد منقضی شده است؛ از «تغییر شماره» دوباره کد بگیرید."
    if name == "PasswordHashInvalid": return "رمز دو مرحله‌ای اشتباه است."
    if name in ("PhoneNumberInvalid", "PhoneNumberUnoccupied"): return "شماره‌ی واردشده معتبر نیست."
    if name == "PhoneNumberBanned": return "این شماره توسط تلگرام مسدود شده است."
    if name.startswith("FloodWait") or name == "PhoneNumberFlood":
        n = getattr(e, "value", None)
        return f"تلگرام موقتاً درخواست‌ها را محدود کرده؛ {n} ثانیه بعد دوباره تلاش کنید." if isinstance(n, int) else "تلگرام موقتاً درخواست‌ها را محدود کرده؛ چند دقیقه بعد دوباره تلاش کنید."
    _bug(f"[LOGIN] {ctx}: {name}: {e!r}")
    return "مشکلی پیش آمد؛ دوباره تلاش کنید یا به پشتیبانی پیام بدهید."

def parse_uid(text):
    v = parse_int(text, 1, 10**13)
    return str(v) if v is not None and len(str(v)) >= 5 else None

TRANSFER_TAX_PERCENT = 10   # مالیات انتقال شارژ (درصد)

def calc_transfer_tax(amount):
    """مالیات انتقال؛ همیشه رو به پایین گرد می‌شود (مثلاً 9.74 ⇒ 9). مالیات از موجودی «فرستنده» اضافه بر مبلغ کسر می‌شود."""
    return (int(amount) * TRANSFER_TAX_PERCENT) // 100

def do_transfer_ex(db, from_uid, target_uid, amount):
    """انتقال امن میلی‌آمپر با مالیات از فرستنده: گیرنده کل «مبلغ» را می‌گیرد و از فرستنده «مبلغ + مالیات» کم می‌شود.
    خروجی: (خطا, مالیات, موجودی‌فرستنده, موجودی‌گیرنده)؛ خطا None یعنی موفق."""
    # چک موجودی و کسر روی دیتابیسِ تازه و بدون هیچ await انجام می‌شود؛ پس دو درخواست هم‌زمان با موجودیِ قدیمی هر دو رد نمی‌شوند.
    from_uid, target_uid = str(from_uid), str(target_uid)
    try: amount = int(amount)
    except (TypeError, ValueError): return ("مقدار نامعتبر است.", 0, 0, 0)
    if amount < 1: return ("مقدار نامعتبر است.", 0, 0, 0)
    if target_uid == from_uid: return ("نمی‌توانید به خودتان انتقال دهید.", 0, 0, 0)
    if not target_uid.isdigit(): return ("این کاربر در ربات وجود ندارد (باید یک بار ربات را استارت کرده باشد).", 0, 0, 0)
    fresh = load_db()
    if from_uid not in fresh: return ("حساب شما پیدا نشد.", 0, 0, 0)
    if target_uid not in fresh: return ("این کاربر در ربات وجود ندارد (باید یک بار ربات را استارت کرده باشد).", 0, 0, 0)
    tax = calc_transfer_tax(amount)
    bal = fresh[from_uid].get("mah_balance", 0)
    if not isinstance(bal, (int, float)) or bal < amount + tax:
        return (f"موجودی شما کافی نیست! (مبلغ + مالیات = {amount + tax:,} میلی‌آمپر نیاز است)", tax, 0, 0)
    fresh[from_uid]["mah_balance"] = bal - amount - tax
    fresh[target_uid]["mah_balance"] = fresh[target_uid].get("mah_balance", 0) + amount
    save_db(fresh)
    return (None, tax, int(fresh[from_uid]["mah_balance"]), int(fresh[target_uid]["mah_balance"]))

def do_transfer(db, from_uid, target_uid, amount):
    """انتقال امن میلی‌آمپر؛ در صورت خطا متن خطا را برمی‌گرداند و در غیر این صورت None."""
    return do_transfer_ex(db, from_uid, target_uid, amount)[0]

def get_blocked_list(db):
    return [str(x) for x in db.get("config", {}).get("blocked_users", [])]

def is_blocked(db, user_id):
    return str(user_id) in get_blocked_list(db)

def admin_block_keyboard():
    kb = [
        [InlineKeyboardButton(text="🚫 بلاک کردن", callback_data="adm_block_add", style=ButtonStyle.DANGER),
         InlineKeyboardButton(text="✅ انبلاک کردن", callback_data="adm_block_rem", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="📋 لیست بلاک ها", callback_data="adm_blk_page_0", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def admin_fjoin_keyboard(db):
    active = db["config"].get("fjoin_active", False)
    toggle_text = "🔴 خاموش کردن عضویت اجباری" if active else "🟢 روشن کردن عضویت اجباری"
    kb = [
        [InlineKeyboardButton(text=toggle_text, callback_data="adm_toggle_fjoin", style=ButtonStyle.DANGER if active else ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="➕ افزودن کانال", callback_data="adm_add_fjoin", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="➖ حذف کانال", callback_data="adm_rem_fjoin", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text="📋 لیست کانال‌ها", callback_data="adm_list_fjoin", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def fjoin_menu_text(db):
    cfg = db["config"]
    st = "🟢 روشن" if cfg.get("fjoin_active") else "🔴 خاموش"
    return (f"⚙️ <b>مدیریت عضویت اجباری</b>\n\nوضعیت: <b>{st}</b>\nتعداد کانال‌ها: <b>{len(cfg.get('fjoin', []))}</b>\n\n"
            "💡 ربات باید در هر کانال <b>ادمین</b> باشد تا بتواند عضویت کاربران را بررسی کند.")

def generate_4col_users_keyboard(db, users, page, prefix, extra_btns=None):
    items_per_page = 7
    total_pages = max(1, (len(users) + items_per_page - 1) // items_per_page)
    page = min(page, total_pages - 1) if total_pages > 0 else 0

    start_idx = page * items_per_page
    end_idx = start_idx + items_per_page
    page_users = users[start_idx:end_idx]

    kb = []
    kb.append([
        InlineKeyboardButton(text="📌 وضعیت", callback_data="ignore", style=ButtonStyle.PRIMARY),
        InlineKeyboardButton(text="🔋 میلی آمپر", callback_data="ignore", style=ButtonStyle.PRIMARY),
        InlineKeyboardButton(text="👤 اسم", callback_data="ignore", style=ButtonStyle.PRIMARY),
        InlineKeyboardButton(text="🆔 شناسه", callback_data="ignore", style=ButtonStyle.PRIMARY)
    ])
    for u in page_users:
        ud = db.get(u, {})
        status = "🚫" if is_blocked(db, u) else ("🟢" if ud.get("status") == "active" else "🔴")
        st_style = ButtonStyle.DANGER if (status != "🟢") else ButtonStyle.SUCCESS
        _bal = ud.get("mah_balance", 0)
        balance = f"{_bal:,}" if isinstance(_bal, (int, float)) else str(_bal)
        name = str(ud.get("first_name") or "")[:8]
        if not name: name = "بدون‌نام"
        uid_short = u[:5] + ".." if len(u) > 5 else u

        kb.append([
            InlineKeyboardButton(text=status, callback_data=f"{prefix}_info_{u}", style=st_style),
            InlineKeyboardButton(text=balance, callback_data=f"{prefix}_info_{u}", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton(text=name, callback_data=f"{prefix}_info_{u}", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton(text=uid_short, callback_data=f"{prefix}_info_{u}", style=ButtonStyle.PRIMARY)
        ])

    nav_btns = []
    if page > 0: nav_btns.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"{prefix}_page_{page-1}", style=ButtonStyle.SUCCESS))
    nav_btns.append(InlineKeyboardButton(text=f"صفحه {page+1}/{total_pages}", callback_data=("adm_user_goto" if prefix == "adm_user" else "ignore"), style=ButtonStyle.PRIMARY))
    if page < total_pages - 1: nav_btns.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"{prefix}_page_{page+1}", style=ButtonStyle.SUCCESS))
    if nav_btns: kb.append(nav_btns)

    if extra_btns:
        for b in extra_btns: kb.append(b)

    return InlineKeyboardMarkup(inline_keyboard=kb)

def payment_method_keyboard(db, amount, price, code="NONE"):
    kb = []
    gw = db["config"].get("gateway", {})
    if gw.get("active") and gw.get("merchant"):
        kb.append([InlineKeyboardButton(text="🌐 درگاه پرداخت", callback_data=f"pay_gw_{amount}_{price}_{code}", style=ButtonStyle.PRIMARY)])

    kb.append([InlineKeyboardButton(text="💳 پرداخت کارت به کارت", callback_data=f"pay_card_{amount}_{price}_{code}", style=ButtonStyle.SUCCESS)])
    if code == "NONE":
        kb.append([InlineKeyboardButton(text="🎁 اعمال کد تخفیف", callback_data=f"ask_discount_{amount}_{price}", style=ButtonStyle.PRIMARY)])
    kb.append([InlineKeyboardButton(text="❌ انصراف", callback_data="cancel_action", style=ButtonStyle.DANGER)])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def cancel_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ لغو و بازگشت", callback_data="cancel_action", style=ButtonStyle.DANGER)]
    ])

async def cancel_and_refund(user_id, message_obj=None):
    if user_id in temp_clients:
        try: await temp_clients[user_id]["client"].disconnect()
        except Exception as _swl: _swallowed(_swl)
        del temp_clients[user_id]
    if user_id in user_states: del user_states[user_id]
    if message_obj:
        try: await message_obj.delete()
        except Exception as _swl: _swallowed(_swl)

async def send_manage_self_menu(db, user_id, callback_query=None):
    u_data = db[str(user_id)]
    status = u_data.get("status", "inactive")
    mah = u_data.get("mah_balance", 0)
    drain = get_hourly_drain(db, user_id)
    rem_time = calculate_remaining_time(db, user_id)

    text = f"🎛 <b>پنل مدیریت سلف</b>\n\n{E_WAL} موجودی پاوربانک: <code>{mah:,}</code> میلی‌آمپر\n{E_LGH} مصرف فعلی: <code>{drain}</code> میلی‌آمپر در ساعت\n⏱ زمان تقریبی روشن ماندن: <b>{rem_time}</b>\n\n💡 <b>نکته:</b> برای ۱ ماه استفاده ۲۴ ساعته، به <b>2,160 میلی‌آمپر</b> شارژ نیاز دارید (حدود 43 هزار تومان).\n"

    text += f"\n💳 <b>هزینه فعال‌سازی (ورود اولیه یا لاگین مجدد): {ACTIVATION_COST} میلی‌آمپر</b>\n"
    kb = []
    if status == "inactive":
        text += f"\n{E_CRS} وضعیت: <b>متصل نیست (نیاز به ورود)</b>"
        if u_data.get("session_revoked"):
            text += "\n⚠️ <i>نشست ربات از اکانت شما بسته شد؛ برای استفاده دوباره وارد شوید.</i>"
        kb.append([InlineKeyboardButton(text="📲 روشن‌کردن و اتصال به اکانت تلگرام", callback_data="start_login_flow", style=ButtonStyle.SUCCESS)])
        if u_data.get("phone"):
            kb.append([InlineKeyboardButton(text="📱 تغییر شماره", callback_data="change_phone_number", style=ButtonStyle.PRIMARY)])
    else:
        if status == "paused":
            text += "\n⏸ وضعیت: <b>خاموش</b>"
            kb.append([InlineKeyboardButton(text="🟢 روشن کردن", callback_data="bot_turn_on", style=ButtonStyle.SUCCESS)])
        else:
            text += f"\n{E_CHK} وضعیت: <b>فعال و در حال کار</b>"
            kb.append([InlineKeyboardButton(text="🔴 خاموش کردن", callback_data="bot_turn_off", style=ButtonStyle.DANGER)])

        kb.append([InlineKeyboardButton(text="🗑 حذف سلف", callback_data="self_delete", style=ButtonStyle.DANGER)])
        kb.append([InlineKeyboardButton(text="🔄 لاگین مجدد اکانت", callback_data="start_login_flow", style=ButtonStyle.PRIMARY),
                   InlineKeyboardButton(text="📱 تغییر شماره", callback_data="change_phone_number", style=ButtonStyle.PRIMARY)])

    kb.append([InlineKeyboardButton(text="🔙 بازگشت به منوی اصلی", callback_data="menu_main", style=ButtonStyle.DANGER)])
    markup = InlineKeyboardMarkup(inline_keyboard=kb)
    try:
        if callback_query:
            await callback_query.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
        else:
            await bot.send_message(user_id, text, reply_markup=markup, parse_mode=ParseMode.HTML)
    except Exception as _e:
        if "not modified" in str(_e).lower(): return
        raise

async def self_logout_account(user_id, session_enc, u_data):
    """نشست ربات را سمت تلگرام می‌بندد (ربات از اکانت کاربر خارج می‌شود). خروجی: True اگر خروج انجام شد یا نشست از قبل بسته بود."""
    sess = decrypt_session(session_enc) if session_enc else None
    if not sess: return False
    dev = build_device_params(existing=u_data)
    c = PyroClient(f"del_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, session_string=sess, in_memory=True, no_updates=True,
                   device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])
    try:
        await asyncio.wait_for(c.connect(), timeout=40)
        await asyncio.wait_for(c.invoke(raw.functions.auth.LogOut()), timeout=40)
        return True
    except Exception as e:
        name = (type(e).__name__ + " " + str(e)).upper()
        if any(k in name for k in ("AUTHKEYUNREGISTERED", "AUTH_KEY_UNREGISTERED", "SESSIONREVOKED", "SESSION_REVOKED", "USERDEACTIVATED", "USER_DEACTIVATED", "AUTHKEYINVALID")):
            return True   # نشست از قبل بسته شده بود
        _bug(f"[SELF-DELETE] خروج از اکانت {user_id} ناموفق: {e!r}")
        return False
    finally:
        try: await c.disconnect()
        except Exception as _swl: _swallowed(_swl)

# ───────────── مدیریت «عکس پنل» (سراسری؛ برای همه‌ی کاربران) ─────────────
def pimg_menu_view(db, note=""):
    imgs = panel_images.list_imgs(db)
    text = ("🖼 <b>عکس پنل</b>\n\nعکس‌هایی که اینجا آپلود کنی بالای پیام پنل <b>همه‌ی کاربران</b> نمایش داده می‌شود؛ "
            "اگر چند عکس داشته باشی، هر بار که کسی پنل را باز می‌کند یکی از آن‌ها تصادفی می‌آید.\n\n"
            f"📂 تعداد عکس‌ها: <b>{len(imgs)}</b> از {panel_images.MAX_IMGS}")
    if imgs: text += "\n\nروی شماره‌ی هر عکس بزن تا عکس و تنظیماتش باز شود."
    if note: text += f"\n\n{note}"
    kb = [[InlineKeyboardButton(text="📤 آپلود عکس", callback_data="adm_pimg_up", style=ButtonStyle.SUCCESS)]]
    row = []
    for n, (iid, _e) in enumerate(imgs, 1):
        row.append(InlineKeyboardButton(text=str(n), callback_data=f"adm_pimg_open_{iid}", style=ButtonStyle.PRIMARY))
        if len(row) == 5: kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)])
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

def pimg_detail_view(db, iid, note=""):
    imgs = panel_images.list_imgs(db)
    pos = next((n for n, (i, _e) in enumerate(imgs, 1) if i == iid), None)
    if pos is None: return None
    e = imgs[pos - 1][1]
    no_prof = bool(e.get("no_profile"))
    has_xy = e.get("x") is not None and e.get("y") is not None
    text = f"🖼 <b>تنظیمات عکس شماره {pos}</b>\n\n📐 ابعاد عکس: <code>{e.get('w','?')}×{e.get('h','?')}</code>\n"
    if no_prof:
        text += "👤 جایگذاری پروفایل: <b>خاموش</b> (این عکس بدون پروفایل نمایش داده می‌شود)"
    elif has_xy:
        text += f"👤 مکان پروفایل: x=<code>{e['x']}</code> ، y=<code>{e['y']}</code> ، اندازه=<code>{e.get('size', panel_images.DEFAULT_SIZE)}</code>\n(در پیش‌نمایش بالا، پروفایل خودت جایگذاری شده)"
    else:
        text += "👤 مکان پروفایل هنوز تنظیم نشده؛ تا تنظیم نکنی پروفایلی جایگذاری نمی‌شود."
    if note: text += f"\n\n{note}"
    kb = [
        [InlineKeyboardButton(text="🗑 حذف عکس", callback_data=f"adm_pimg_del_{iid}", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text="📍 تنظیم مکان پروفایل", callback_data=f"adm_pimg_pos_{iid}", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text=f"بدون نیاز به پروفایل: {'روشن ✅' if no_prof else 'خاموش'}", callback_data=f"adm_pimg_tog_{iid}", style=ButtonStyle.SUCCESS if no_prof else ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔙 بازگشت به لیست عکس‌ها", callback_data="adm_pimg", style=ButtonStyle.DANGER)],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

async def _admin_profile_bytes():
    try:
        ph = await bot.get_user_profile_photos(ADMIN_ID, limit=1)
        if not ph.total_count: return None
        f = await bot.get_file(ph.photos[0][-1].file_id)
        buf = io.BytesIO(); await bot.download_file(f.file_path, buf)
        return buf.getvalue()
    except Exception as e:
        _bug(f"[PANEL-IMG] profile: {e!r}")
        return None

async def pimg_send_menu(chat_id, old_msg=None, note=""):
    if old_msg is not None:
        try: await old_msg.delete()
        except Exception as _swl: _swallowed(_swl)
    text, kb = pimg_menu_view(load_db(), note)
    await bot.send_message(chat_id, text, reply_markup=kb, parse_mode=ParseMode.HTML)

async def pimg_send_detail(chat_id, iid, old_msg=None, note=""):
    """پیام تنظیمات یک عکس: خودِ عکس (با پروفایل مدیر، برای پیش‌نمایش) بالای پیام."""
    if old_msg is not None:
        try: await old_msg.delete()
        except Exception as _swl: _swallowed(_swl)
    db = load_db()
    view = pimg_detail_view(db, iid, note)
    if view is None:
        return await pimg_send_menu(chat_id, None, "⚠️ این عکس پیدا نشد.")
    text, kb = view
    entry = dict(panel_images.list_imgs(db)).get(iid) or {}
    profile = None
    if (not entry.get("no_profile")) and entry.get("x") is not None and entry.get("y") is not None:
        profile = await _admin_profile_bytes()
    name = await asyncio.to_thread(panel_images.compose, iid, entry, profile)
    path = os.path.join(panel_images.TMP_DIR, name) if name else None
    try:
        if path: return await bot.send_photo(chat_id, FSInputFile(path), caption=text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        _bug(f"[PANEL-IMG] send_photo: {e!r}")
    finally:
        await asyncio.to_thread(panel_images.cleanup_tmp)
    await bot.send_message(chat_id, text, reply_markup=kb, parse_mode=ParseMode.HTML)

def pimg_cancel_kb(back="adm_pimg"):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو", callback_data=back, style=ButtonStyle.DANGER)]])

async def edit_cb(callback_query, text, kb=None):
    """ادیت پیام کال‌بک؛ خطای «message is not modified» نادیده گرفته می‌شود."""
    try:
        await callback_query.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "not modified" not in str(e).lower(): raise

# ───────────── کد تخفیف ─────────────
GIFT_CODE_RE = re.compile(r"^[A-Z0-9]{3,20}$")

def _consume_gift(db, code, uid):
    """بعد از پرداخت موفق: ظرفیت کد یکی کم می‌شود و کاربر در لیست استفاده‌کنندگان ثبت می‌شود (برای هر کاربر فقط یک‌بار)."""
    code = str(code or "NONE").upper()
    if code == "NONE": return
    g = db["config"].get("gift_codes", {}).get(code)
    if not g: return
    uid = int(uid)
    used = g.setdefault("used_by", [])
    if uid not in used:
        used.append(uid)
        g["uses"] = max(0, int(g.get("uses", 0)) - 1)

def gift_expire_text(g):
    exp = g.get("expire", "NONE")
    if exp == "NONE": return "بدون انقضا"
    try:
        left = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S") - get_iran_time().replace(tzinfo=None)
        if left.total_seconds() <= 0: return "⛔ منقضی شده"
        return f"{left.days} روز و {left.seconds // 3600} ساعت دیگر"
    except Exception:
        return "نامشخص"

def gift_value_text(g):
    return f"{int(g.get('value', 0))}٪" if g.get("type") == "percent" else f"{int(g.get('value', 0)):,} تومان"

def gift_menu_view(db):
    codes = db["config"].get("gift_codes", {})
    text = f"🎁 <b>مدیریت کد تخفیف</b>\n\nتعداد کدها: <b>{len(codes)}</b>\n\nکد تخفیف را کاربر در مرحله‌ی «روش پرداخت» (دکمه «اعمال کد تخفیف») وارد می‌کند و ظرفیت کد بعد از <b>پرداخت موفق</b> کم می‌شود."
    kb = [[InlineKeyboardButton(text="➕ ساخت کد جدید", callback_data="adm_gift_new", style=ButtonStyle.SUCCESS)],
          [InlineKeyboardButton(text="📋 لیست / حذف کدها", callback_data="adm_gift_list", style=ButtonStyle.PRIMARY)],
          [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

def gift_list_view(db):
    codes = db["config"].get("gift_codes", {})
    if not codes:
        return "📭 هنوز کد تخفیفی ساخته نشده.", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_gift", style=ButtonStyle.DANGER)]])
    lines = ["📋 <b>کدهای تخفیف:</b>\n"]
    kb = []
    for code, g in list(codes.items())[:30]:
        lines.append(f"🎟 <code>{esc(code)}</code> — {gift_value_text(g)} | ظرفیت باقی‌مانده: <b>{int(g.get('uses', 0))}</b> | استفاده‌شده: {len(g.get('used_by', []))} | {gift_expire_text(g)}")
        kb.append([InlineKeyboardButton(text=f"🗑 حذف {code}", callback_data=f"adm_gdel_{code}", style=ButtonStyle.DANGER)])
    kb.append([InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_gift", style=ButtonStyle.PRIMARY)])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=kb)

# ───────────── رسیدهای خرید (تایید/رد با شناسه‌ی یکتا؛ ضد تایید دوباره) ─────────────
def _new_receipt(db, user_id, amount, price, code):
    rcs = db["config"].setdefault("receipts", {})
    rid = "r" + uuid.uuid4().hex[:7]
    rcs[rid] = {"user": int(user_id), "amount": int(amount), "price": int(price), "code": str(code), "status": "pending", "ts": int(time.time())}
    if len(rcs) > 300:
        for k in sorted(rcs, key=lambda x: rcs[x].get("ts", 0))[: len(rcs) - 300]:
            rcs.pop(k, None)
    return rid

def _resolve_receipt(db, rest):
    """شناسه‌ی رسید را پیدا می‌کند؛ دکمه‌های قدیمیِ قبل از این سیستم (آیدی_مقدار_کد) هم پشتیبانی می‌شوند."""
    rcs = db["config"].setdefault("receipts", {})
    rest = (rest or "").strip()
    if rest in rcs: return rest, rcs[rest]
    parts = rest.split("_")
    if parts and parts[0].isdigit():
        amount = next((int(p) for p in parts[1:] if p.isdigit()), 0)
        rid = "rL" + uuid.uuid4().hex[:6]
        rcs[rid] = {"user": int(parts[0]), "amount": amount, "price": 0, "code": "NONE", "status": "pending", "ts": int(time.time()), "legacy": True}
        return rid, rcs[rid]
    return None, None

def _receipt_caption(db, rc, status_line=""):
    ud = db.get(str(rc.get("user")), {})
    uname = ud.get("username") or ""
    who = esc(ud.get("first_name") or "")
    if uname: who += f" @{esc(uname)}"
    txt = (f"🧾 <b>خرید پاوربانک!</b>\n👤 مشتری: <code>{rc.get('user')}</code> {who}\n"
           f"🔋 مقدار: {int(rc.get('amount', 0)):,} میلی‌آمپر\n💰 پرداخت: <code>{int(rc.get('price', 0)):,}</code> تومان\n🎟 تخفیف: {esc(rc.get('code', 'NONE'))}")
    if status_line: txt += f"\n\n{status_line}"
    return txt

async def _receipt_set_status(callback_query, db, rc, status_line, kb=None):
    cap = _receipt_caption(db, rc, status_line)
    try:
        await callback_query.message.edit_caption(caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        try: await callback_query.message.edit_text(cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as _swl: _swallowed(_swl)

async def _credit_receipt(db, rc):
    """موجودی را اضافه می‌کند، رسید را «تاییدشده» می‌کند و به خریدار اطلاع می‌دهد. خروجی: (اطلاع_رسید؟, خطا)"""
    uid = str(rc["user"])
    if uid not in db: init_user(db, uid)
    amount = int(rc.get("amount", 0))
    db[uid]["mah_balance"] = db[uid].get("mah_balance", 0) + amount
    rc["status"] = "approved"
    _consume_gift(db, rc.get("code"), uid)
    save_db(db)
    bal = db[uid]["mah_balance"]
    try:
        await bot.send_message(int(uid), f"{E_CHK} <b>رسید شما تایید شد!</b>\n\n🔋 <code>{amount:,}</code> میلی‌آمپر به پاوربانک شما اضافه شد.\n💰 موجودی فعلی: <code>{bal:,}</code> میلی‌آمپر", parse_mode=ParseMode.HTML)
        return True, None
    except Exception as e:
        _bug(f"[RECEIPT] اطلاع به کاربر {uid} ناموفق بود: {e!r}")
        return False, str(e)

# ───────────── مدیریت کاربران ─────────────
USERS_PER_PAGE = 7
_admin_user_filter = {"q": "", "page": 0}
_admin_goto_msg = {}

def _filtered_users(db, q=""):
    users = [u for u in db if u != "config" and u.isdigit()]
    users.sort(key=lambda u: str(db[u].get("join_date") or ""), reverse=True)
    q = str(q or "").strip().lower().lstrip("@").translate(_DIGIT_MAP)
    if q:
        def _hit(u):
            d = db[u]
            return (q in str(d.get("first_name") or "").lower() or q in str(d.get("username") or "").lower()
                    or q in str(d.get("phone") or "") or q in u)
        users = [u for u in users if _hit(u)]
    return users

def users_list_view(db, page):
    q = _admin_user_filter["q"]
    users = _filtered_users(db, q)
    page = max(0, min(int(page), max(0, (len(users) - 1) // USERS_PER_PAGE)))
    _admin_user_filter["page"] = page
    text = f"👥 <b>لیست کاربران ربات</b> — {len(users):,} نفر"
    if q: text += f"\n🔍 نتیجه‌ی جستجوی: <code>{esc(q)}</code>"
    if not users: text += "\n\n📭 کاربری پیدا نشد."
    extra = [[InlineKeyboardButton(text="🔍 جستجوی کاربر", callback_data="adm_search_user", style=ButtonStyle.SUCCESS)]]
    if q: extra.append([InlineKeyboardButton(text="❌ حذف فیلتر جستجو", callback_data="adm_clear_ufilter", style=ButtonStyle.PRIMARY)])
    extra.append([InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)])
    return text, generate_4col_users_keyboard(db, users, page, "adm_user", extra)

def user_info_view(db, target):
    ud = db.get(target)
    if not ud:
        return "❌ این کاربر پیدا نشد.", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت به لیست", callback_data=f"adm_user_page_{_admin_user_filter['page']}", style=ButtonStyle.DANGER)]])
    blocked = is_blocked(db, target)
    uname = ud.get("username") or ""
    status_map = {"active": "🟢 فعال", "paused": "⏸ خاموش", "inactive": "🔴 متصل نیست"}
    bal = ud.get("mah_balance", 0)
    bal_s = f"{bal:,}" if isinstance(bal, (int, float)) else esc(bal)
    text = (f"👤 <b>اطلاعات دقیق کاربر</b>\n\n🆔 آیدی: <code>{esc(target)}</code>\n"
            f"نام: <code>{esc(ud.get('first_name') or 'نامشخص')}</code>\n"
            f"یوزرنیم: {('@' + esc(uname)) if uname else 'ندارد'}\n"
            f"شماره: <code>{esc(ud.get('phone') or 'ندارد')}</code>\n"
            f"💰 موجودی: <code>{bal_s}</code> میلی‌آمپر\n"
            f"وضعیت سلف: {status_map.get(ud.get('status'), esc(ud.get('status') or 'نامشخص'))}\n"
            f"📆 تاریخ عضویت: <code>{esc(ud.get('join_date') or 'نامشخص')}</code>\n"
            f"🚫 بلاک: {'بله' if blocked else 'خیر'}")
    if ud.get("invited_by"): text += f"\n🎁 دعوت‌شده توسط: <code>{esc(ud.get('invited_by'))}</code>"
    kb = [
        [InlineKeyboardButton(text="💳 شارژ", callback_data=f"adm_ufund_{target}", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="➖ کسر شارژ", callback_data=f"adm_udeduct_{target}", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text=("✅ انبلاک کاربر" if blocked else "🚫 بلاک کاربر"), callback_data=f"adm_ublk_{target}", style=ButtonStyle.SUCCESS if blocked else ButtonStyle.DANGER)],
        [InlineKeyboardButton(text="🔙 بازگشت به لیست کاربران", callback_data=f"adm_user_page_{_admin_user_filter['page']}", style=ButtonStyle.DANGER)],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

# ───────────── رصد گروه: هر پیامی که «موجودی» داشته باشه → ریپلای با موجودی خودِ فرستنده ─────────────
# باید قبل از message_handler عمومی ثبت بشه (aiogram به ترتیب ثبت چک می‌کنه)، وگرنه پیام‌های گروه با شناسه‌ی گروه به‌عنوان «کاربر» ثبت می‌شن.
BALANCE_GROUP_USERNAME = "atlasselfgap"
BALANCE_KEYWORD = "موجودی"
E_BAL_BTN_ID = PREMIUM_EMOJI_MAP["⚡"]   # آیکن دکمه‌ی موجودی

# ───────────── بازی شرط‌بندی توی گروه: «بازی [مقدار]» ─────────────
GAME_HEADER = "• ━━━ 𝐀𝐭𝐥𝐚𝐬𝐒𝐞𝐥𝐟 ━━━ •"
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
GROUP_CMDS_KEYWORD = "دستورات"
GROUP_CMDS_TEXT = (
    "⚡ <b>دستورات گروه :</b>\n\n"
    "🔋 موجودی\n"
    "🎁 بازی عدد\n💸 انتقال عدد (ریپلای روی پیام فرد)\n\n"
    "👇 همچنین میتوانید از دکمه های زیر برای دستورات استفاده کنید"
)
def _group_cmds_kb():
    """کیبورد دکمه‌ایِ گروه (Reply Keyboard): با زدن هر دکمه همان متنِ دکمه (بدون ایموجی) توی گروه فرستاده می‌شود."""
    bolt, batt = PREMIUM_EMOJI_MAP["⚡"], PREMIUM_EMOJI_MAP["🔋"]
    def _b(text, style, icon):
        return KeyboardButton(text=text, style=style, icon_custom_emoji_id=icon)
    return ReplyKeyboardMarkup(
        keyboard=[
            [_b("موجودی", ButtonStyle.PRIMARY, batt)],
            [_b("بازی 20", ButtonStyle.SUCCESS, bolt), _b("بازی 100", ButtonStyle.SUCCESS, bolt)],
            [_b("بازی 500", ButtonStyle.SUCCESS, bolt), _b("بازی 1000", ButtonStyle.SUCCESS, bolt)],
        ],
        resize_keyboard=True,   # بدون selective: کیبورد برای همه‌ی اعضای گروه نمایش داده می‌شود
    )

GROUP_KB_HIDE_AFTER = 20   # بعد از این تعداد پیام در گروه، کیبورد دکمه‌ای جمع می‌شود
GROUP_KB_COUNTER = {}      # chat_id -> تعداد پیام‌های بعد از آخرین «دستورات» (فقط توی حافظه)

async def _group_kb_hide(chat_id):
    """کیبورد را برای همه برمی‌گیرد. تلگرام راهی بدون پیام ندارد، پس یک پیامِ بی‌صدا با ReplyKeyboardRemove
    فرستاده و «بلافاصله» (بدون هیچ تأخیری) پاک می‌شود تا چیزی توی گروه نماند."""
    try:
        m = await bot.send_message(chat_id, "\u2060", reply_markup=ReplyKeyboardRemove(), disable_notification=True)
    except Exception:
        try: m = await bot.send_message(chat_id, "⌨️", reply_markup=ReplyKeyboardRemove(), disable_notification=True)
        except Exception as e:
            return _bug(f"[GROUP_KB] جمع کردن کیبورد ناموفق: {e!r}")
    try: await m.delete()
    except Exception as _e: _swallowed(_e)

GAME_MIN_BET = 20      # حداقل مقدار بازی (میلی‌آمپر)
GAME_TAX_PERCENT = 10  # مالیات از جمع مبلغ‌های وسط‌گذاشته‌شده (رو به پایین گرد می‌شه)
GAMES = {}   # game_id -> {"creator": int, "amount": int, "chat": int}   (فعلاً فقط توی حافظه)

def _game_user_tag(u):
    if u.username: return f"@{html_lib.escape(u.username)}"
    return f'<a href="tg://user?id={u.id}">{html_lib.escape(u.first_name or "کاربر")}</a>'

def _game_text(amount, creator_tag, footer):
    return f"{GAME_HEADER}\n⚡ بازی {amount:,} میلی‌آمپر\n👤 سازنده : {creator_tag}\n{GAME_HEADER}\n{footer}"

def _game_settle(g, joiner_id):
    """کسر مبلغ از هر دو نفر + انتخاب برنده (۵۰/۵۰) + واریز جایزه؛ روی دیتابیسِ تازه و بدون هیچ await (مثل do_transfer).
    خروجی: (خطا, برنده, بازنده, جایزه, موجودی‌برنده, موجودی‌بازنده) — خطا یکی از None / 'creator' / 'joiner' / 'missing'."""
    c, j, amount = str(g["creator"]), str(joiner_id), g["amount"]
    fresh = load_db()
    if c not in fresh or j not in fresh: return ("missing", None, None, 0, 0, 0)
    cb, jb = fresh[c].get("mah_balance", 0), fresh[j].get("mah_balance", 0)
    if not isinstance(cb, (int, float)) or cb < amount: return ("creator", None, None, 0, 0, 0)
    if not isinstance(jb, (int, float)) or jb < amount: return ("joiner", None, None, 0, 0, 0)
    total = amount * 2
    prize = total - (total * GAME_TAX_PERCENT // 100)
    winner = random.SystemRandom().choice([c, j])
    loser = j if winner == c else c
    fresh[c]["mah_balance"] = cb - amount
    fresh[j]["mah_balance"] = jb - amount
    fresh[winner]["mah_balance"] = fresh[winner].get("mah_balance", 0) + prize
    save_db(fresh)
    return (None, int(winner), int(loser), prize, int(fresh[winner]["mah_balance"]), int(fresh[loser]["mah_balance"]))

def _game_result_kb(prize, win_bal, lose_bal):
    """دکمه‌های زیر پیام نتیجه: ۳ ردیف × ۲ ستون (سبز: جایزه | آبی: موجودی برنده | قرمز: موجودی بازنده).
    ستون چپ = مقدار (⚡)، ستون راست = عنوان."""
    noop = "grp_bal_btn"   # دکمه‌ی بدون عمل (فقط answer می‌دهد)
    bolt, batt = PREMIUM_EMOJI_MAP["⚡"], PREMIUM_EMOJI_MAP["🔋"]
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{prize:,}", callback_data=noop, style=ButtonStyle.SUCCESS, icon_custom_emoji_id=bolt),
         InlineKeyboardButton(text="🏆 جایزه", callback_data=noop, style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text=f"{win_bal:,}", callback_data=noop, style=ButtonStyle.PRIMARY, icon_custom_emoji_id=bolt),
         InlineKeyboardButton(text="موجودی برنده", callback_data=noop, style=ButtonStyle.PRIMARY, icon_custom_emoji_id=batt)],
        [InlineKeyboardButton(text=f"{lose_bal:,}", callback_data=noop, style=ButtonStyle.DANGER, icon_custom_emoji_id=bolt),
         InlineKeyboardButton(text="موجودی بازنده", callback_data=noop, style=ButtonStyle.DANGER, icon_custom_emoji_id=batt)],
    ])

def _transfer_result_kb(amount, tax, from_bal, to_bal):
    """دکمه‌های پیام انتقال: ۴ ردیف × ۲ ستون (سبز: مبلغ | قرمز: مالیات | آبی: موجودی فرستنده | آبی: موجودی گیرنده)."""
    noop = "grp_bal_btn"
    bolt, batt = PREMIUM_EMOJI_MAP["⚡"], PREMIUM_EMOJI_MAP["🔋"]
    def _v(val, st): return InlineKeyboardButton(text=f"{val:,}", callback_data=noop, style=st, icon_custom_emoji_id=bolt)
    def _t(text, st, icon=None):
        if icon: return InlineKeyboardButton(text=text, callback_data=noop, style=st, icon_custom_emoji_id=icon)
        return InlineKeyboardButton(text=text, callback_data=noop, style=st)
    return InlineKeyboardMarkup(inline_keyboard=[
        [_v(amount, ButtonStyle.SUCCESS), _t("مبلغ انتقال", ButtonStyle.SUCCESS)],
        [_v(tax, ButtonStyle.DANGER), _t("مالیات", ButtonStyle.DANGER)],
        [_v(from_bal, ButtonStyle.PRIMARY), _t("موجودی فرستنده", ButtonStyle.PRIMARY, batt)],
        [_v(to_bal, ButtonStyle.PRIMARY), _t("موجودی گیرنده", ButtonStyle.PRIMARY, batt)],
    ])

async def _group_transfer(message, u, amount):
    """«انتقال [مقدار]» با ریپلای روی پیام گیرنده؛ مالیات ۱۰٪ علاوه بر مبلغ از فرستنده کم می‌شود."""
    r = message.reply_to_message
    ru = r.from_user if r else None
    if not ru or ru.is_bot:
        return await message.reply("❌ برای انتقال، روی پیام کاربر مورد نظر ریپلای کنید.", parse_mode=ParseMode.HTML)
    if ru.id == u.id:
        return await message.reply("❌ نمی‌توانید به خودتان انتقال دهید.", parse_mode=ParseMode.HTML)
    if amount < 1:
        return await message.reply("❌ مقدار نامعتبر است.", parse_mode=ParseMode.HTML)
    _db0 = load_db()
    if is_blocked(_db0, u.id):
        return await message.reply("🚫 شما توسط مدیریت از ربات بلاک شده‌اید.", parse_mode=ParseMode.HTML)
    err, tax, from_bal, to_bal = do_transfer_ex(_db0, u.id, ru.id, amount)
    if err:
        return await message.reply(f"❌ {html_lib.escape(err)}", parse_mode=ParseMode.HTML)
    await message.reply(
        f"{E_CHK} <b>انتقال انجام شد</b>\n\nفرستنده: {_game_user_tag(u)}\nگیرنده: {_game_user_tag(ru)}",
        reply_markup=_transfer_result_kb(amount, tax, from_bal, to_bal), parse_mode=ParseMode.HTML)

async def _game_create(message, u, amount):
    if amount < GAME_MIN_BET:
        return await message.reply(f"❌ حداقل مقدار بازی <code>{GAME_MIN_BET}</code> میلی‌آمپر است.", parse_mode=ParseMode.HTML)
    bal = int((load_db().get(str(u.id)) or {}).get("mah_balance", 0) or 0)
    if bal < amount:
        return await message.reply(f"❌ موجودی شما برای این بازی کافی نیست.\n💎 موجودی: <code>{bal:,}</code>", parse_mode=ParseMode.HTML)
    gid = uuid.uuid4().hex[:8]
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="❌ لغو", callback_data=f"g_cancel|{gid}", style=ButtonStyle.DANGER),
        InlineKeyboardButton(text="✅ پیوستن", callback_data=f"g_join|{gid}", style=ButtonStyle.SUCCESS),
    ]])
    sent = await message.reply(_game_text(amount, _game_user_tag(u), "⏳ منتظر حریف ..."), reply_markup=kb, parse_mode=ParseMode.HTML)
    GAMES[gid] = {"creator": u.id, "amount": amount, "chat": sent.chat.id, "tag": _game_user_tag(u)}
    if len(GAMES) > 500:   # جلوگیری از رشد بی‌پایان حافظه
        for k in list(GAMES)[:100]: GAMES.pop(k, None)

# دستور /apost از طرف ادمین (سلف: .چنل / .گروه) → ارسال با ایموجی پریمیوم توی چنل/گروه از طرف مستر بات
import admin_cmds
admin_cmds.register_master(dp, bot, ADMIN_ID, _bug)

@dp.message(lambda m: m.chat.type in ("group", "supergroup"))
async def group_balance_handler(message: types.Message):
    try:
        if (message.chat.username or "").lower() != BALANCE_GROUP_USERNAME:
            return   # بقیه‌ی گروه‌ها: نادیده بگیر
        _cid = message.chat.id
        if _cid in GROUP_KB_COUNTER:   # شمارش همه‌ی پیام‌های گروه بعد از ارسال کیبورد
            GROUP_KB_COUNTER[_cid] += 1
            if GROUP_KB_COUNTER[_cid] >= GROUP_KB_HIDE_AFTER:
                GROUP_KB_COUNTER.pop(_cid, None)
                asyncio.create_task(_group_kb_hide(_cid))
        u = message.from_user
        if not u or u.is_bot:
            return
        txt = (message.text or message.caption or "").replace("ي", "ی").replace("ك", "ک")
        gm = re.match(r"^\s*بازی\s+([0-9۰-۹٠-٩]{1,9})\s*$", txt)
        if gm:
            return await _game_create(message, u, int(gm.group(1).translate(_DIGITS)))
        tm = re.match(r"^\s*انتقال\s+([0-9۰-۹٠-٩]{1,9})\s*$", txt)
        if tm:
            return await _group_transfer(message, u, int(tm.group(1).translate(_DIGITS)))
        if txt.strip() == GROUP_CMDS_KEYWORD:
            await message.reply(GROUP_CMDS_TEXT, reply_markup=_group_cmds_kb(), parse_mode=ParseMode.HTML)
            GROUP_KB_COUNTER[message.chat.id] = 0   # از همین‌جا ۲۰ پیام بعدی شمرده می‌شود
            return
        if BALANCE_KEYWORD not in txt:
            return
        # فقط خوندن؛ برای کسی که توی ربات ثبت‌نام نکرده حساب ساخته نمی‌شه و موجودی ۰ نشون داده می‌شه
        bal = int((load_db().get(str(u.id)) or {}).get("mah_balance", 0) or 0)
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"{bal:,} میلی‌آمپر", callback_data="grp_bal_btn",
                                 style=ButtonStyle.PRIMARY, icon_custom_emoji_id=E_BAL_BTN_ID)
        ]])
        await message.reply("🔋 موجودی شما", reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        _bug(f"[GROUP_BAL] {e!r}")

@dp.message()
async def message_handler(message: types.Message):
    try:
        user_id = message.chat.id
        db = load_db()
        init_user(db, user_id, message)
        save_db(db)

        txt = message.text or ""

        if user_id != ADMIN_ID and is_blocked(db, user_id):
            return await message.answer("🚫 شما توسط مدیریت از ربات بلاک شده‌اید.")

        if txt == "/start" or txt.startswith("/start "):
            # ایموجی پریمیوم تکی، قبل از هر پیام دیگه‌ی استارت (ریکشن پریمیوم توی چت خصوصی معمولاً از طرف تلگرام رد می‌شه؛ این راه مطمئن‌تره)
            try:
                await message.answer('<tg-emoji emoji-id="6298535785436022911">⭐</tg-emoji>')
            except Exception as _e0:
                _bug(f"[START_EMOJI] ارسال ایموجی پریمیوم تکی ناموفق بود: {_e0!r}")
            # ریکشن آتش پریمیوم؛ اگه تلگرام رد کرد (خطا با برچسب [REACT] در لاگ می‌آید) ریکشن 🔥 معمولی می‌زند
            try:
                await bot.set_message_reaction(chat_id=message.chat.id, message_id=message.message_id,
                                               reaction=[types.ReactionTypeCustomEmoji(type="custom_emoji", custom_emoji_id="5938264290740933445")])
            except Exception as _e1:
                _bug(f"[REACT] ریکشن پریمیوم رد شد: {_e1!r}")
                try:
                    await bot.set_message_reaction(chat_id=message.chat.id, message_id=message.message_id,
                                                   reaction=[types.ReactionTypeEmoji(type="emoji", emoji="🔥")])
                except Exception as _e3:
                    _bug(f"[REACT] ریکشن 🔥 هم رد شد: {_e3!r}")

        if txt in ["/start", "❌ لغو", "❌ لغو عملیات"] or txt.startswith("/start "):
            await cancel_and_refund(user_id)

        if txt.startswith("/start"):
            _sp = txt.split()
            if len(_sp) > 1 and _sp[1].isdigit() and _sp[1] != str(user_id) and not db[str(user_id)].get("invited_by"):
                db[str(user_id)]["invited_by"] = int(_sp[1])
                save_db(db)

            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if not fjoin_passed and user_id != ADMIN_ID:
                return await message.answer(f"⚠️ <b>دوست عزیز!</b>\nبرای استفاده از ربات و حمایت از ما، لطفاً ابتدا در کانال‌های زیر عضو شوید، سپس روی دکمه «بررسی مجدد» کلیک کنید:", reply_markup=fjoin_kb)

            inviter = db[str(user_id)].get("invited_by")
            if inviter and not db[str(user_id)].get("fjoin_passed"):
                db[str(user_id)]["fjoin_passed"] = True
                if str(inviter) in db:
                    db[str(inviter)]["mah_balance"] = db[str(inviter)].get("mah_balance", 0) + 100
                    try: await bot.send_message(inviter, f"🎁 شما <code>100</code> میلی‌آمپر هدیه بابت ورود زیرمجموعه جدید دریافت کردید!")
                    except Exception as _swl: _swallowed(_swl)
                save_db(db)

        if txt.startswith("/start") or txt == "❌ لغو" or txt == "❌ لغو عملیات":
            _nm = esc((db[str(user_id)].get("first_name") or (message.from_user.first_name if message.from_user else "") or "دوست عزیز").strip()[:25])
            _welcome = (
                f"{E_DIA} <b>𝐀𝐭𝐥𝐚𝐬𝐒𝐞𝐥𝐟</b>\n"
                f"━━━━━━━━━━━━━━\n\n"
                f"سلام <a href=\"tg://user?id={user_id}\"><b>{_nm}</b></a> جان {E_LGH}\n"
                f"به اطلس سلف خوش اومدی؛ اینجا اکانتت یه سطح بالاتر می‌ره!\n\n"
                f"{E_CHK} فعال‌سازی سریع و کاملاً خودکار\n"
                f"{E_WAL} شارژ آسان با پرداخت امن\n"
                f"{E_LGH} پشتیبانی همیشه کنارته\n\n"
                f"👇 از منوی زیر شروع کن:"
            )
            return await message.answer(_welcome, reply_markup=main_menu_keyboard(db, user_id))

        _cmd = txt.split()[0].split("@")[0].lower().lstrip("/") if txt.startswith("/") and txt.split() else ""
        if _cmd in CMD_TO_CALLBACK:
            await cancel_and_refund(user_id)
            return await run_command_as_callback(message, CMD_TO_CALLBACK[_cmd])

        if txt in (".پنل", "پنل", ".panel", ".pnl"):
            return  # در ربات فروش هیچ پیامی برای دستور پنل ارسال نمی‌شود

        fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
        if not fjoin_passed and user_id != ADMIN_ID:
            return await message.answer(f"{E_CRS} برای ادامه کار با ربات، عضویت در کانال‌های اسپانسر الزامی است:", reply_markup=fjoin_kb)

        state = user_states.get(user_id, "")

        if user_id == ADMIN_ID:
            if txt == "/admin":
                if user_id in user_states: del user_states[user_id]
                return await message.answer(f"👨‍💻 <b>ورود به پنل مدیریت</b>", reply_markup=admin_inline_keyboard(db))

            if state == "adm_wait_pimg_photo":
                _is_img = bool(message.photo) or bool(message.document and (message.document.mime_type or "").startswith("image/"))
                if not _is_img:
                    return await message.answer("⚠️ لطفاً یک <b>عکس</b> بفرست (یا ❌ لغو بزن).", reply_markup=pimg_cancel_kb(), parse_mode=ParseMode.HTML)
                buf = io.BytesIO()
                await bot.download(message.photo[-1] if message.photo else message.document, destination=buf)
                iid, err = await asyncio.to_thread(panel_images.add_image, buf.getvalue())
                user_states.pop(user_id, None)
                if err: return await pimg_send_menu(user_id, None, f"⚠️ {err}")
                return await pimg_send_detail(user_id, iid, None, "✅ عکس ذخیره شد. حالا می‌توانی مکان پروفایل را تنظیم کنی.")

            if state.startswith("adm_wait_pimg_pos_"):
                _iid = state[len("adm_wait_pimg_pos_"):]
                _t = txt.translate(_DIGIT_MAP).strip()
                _nums = re.findall(r"-?\d+", _t) if re.fullmatch(r"[\s\d,،xX×:.\-]+", _t or "x") else []
                if len(_nums) not in (2, 3):
                    return await message.answer("⚠️ فرمت اشتباه است. به این شکل بفرست: <code>x y اندازه</code>\nمثال: <code>120 340 200</code>", reply_markup=pimg_cancel_kb(f"adm_pimg_open_{_iid}"), parse_mode=ParseMode.HTML)
                _f = {"x": int(_nums[0]), "y": int(_nums[1])}
                if len(_nums) == 3: _f["size"] = max(16, min(int(_nums[2]), 4000))
                _ok = await asyncio.to_thread(lambda: panel_images.update_image(_iid, **_f))
                user_states.pop(user_id, None)
                if not _ok: return await pimg_send_menu(user_id, None, "⚠️ این عکس پیدا نشد.")
                return await pimg_send_detail(user_id, _iid, None, "✅ مکان پروفایل ذخیره شد.")

            if state == "admin_wait_mah_price":
                _v = parse_int(message.text, 1, 10**7)
                if _v is None: return await message.answer(f"{E_CRS} فقط عدد معتبر (۱ تا ۱۰,۰۰۰,۰۰۰).")
                db["config"]["price_per_mah"] = _v; save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} انجام شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_gateway_merchant":
                _m = (message.text or "").strip()
                if not _MERCHANT_RE.match(_m):
                    return await message.answer("❌ مرچنت‌کد معتبر نیست. باید ۳۶ کاراکتر و به این شکل باشد:\n<code>xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx</code>\nدوباره بفرستید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو", callback_data="adm_gw_menu", style=ButtonStyle.DANGER)]]))
                gw_config(db)["merchant"] = _m; save_db(db); del user_states[user_id]
                try: await message.delete()   # مرچنت‌کد توی چت نمی‌ماند
                except Exception as _swl: _swallowed(_swl)
                _t, _kb = gateway_menu_view(db)
                return await message.answer(f"{E_CHK} مرچنت‌کد ذخیره شد.\n\n" + _t, reply_markup=_kb)

            elif state == "adm_wait_mod_price_full_package":
                _v = parse_int(message.text, 0, 1000)
                if _v is None: return await message.answer(f"{E_CRS} فقط عدد معتبر (۰ تا ۱۰۰۰).")
                db["config"]["module_prices"]["full_package"] = _v
                save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} مصرف سلف آپدیت شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "admin_wait_fund_uid":
                _uid = parse_uid(message.text)
                if _uid is None: return await message.answer(f"{E_CRS} آیدی عددی معتبر بفرستید.")
                temp_clients[ADMIN_ID] = {"target_uid": _uid}; user_states[user_id] = "admin_wait_fund_amount"
                return await message.answer(f"{E_CHK} آیدی <code>{_uid}</code> دریافت شد.\n{E_WAL} مقداری شارژ (مثبت جهت افزایش):", reply_markup=cancel_keyboard())

            elif state == "admin_wait_fund_amount":
                amount = parse_int(message.text, 1, 10**9)
                if amount is None: return await message.answer(f"{E_CRS} فقط مقدار عددی معتبر (۱ تا ۱,۰۰۰,۰۰۰,۰۰۰).")
                target_id = temp_clients[ADMIN_ID]["target_uid"]
                init_user(db, target_id); db[target_id]["mah_balance"] = db[target_id].get("mah_balance", 0) + amount; save_db(db)
                del user_states[user_id]; del temp_clients[ADMIN_ID]
                await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> اضافه شد.", reply_markup=admin_inline_keyboard(db))
                try: await bot.send_message(int(target_id), f"🎁 <b>حساب شما توسط مدیریت شارژ شد!</b>\nمقدار <code>{amount:,}</code> میلی‌آمپر اضافه گردید.")
                except Exception as _swl: _swallowed(_swl)
                return

            elif state == "admin_wait_deduct_uid":
                _uid = parse_uid(message.text)
                if _uid is None: return await message.answer(f"{E_CRS} آیدی عددی معتبر بفرستید.")
                temp_clients[ADMIN_ID] = {"target_uid": _uid}; user_states[user_id] = "admin_wait_deduct_amount"
                return await message.answer(f"{E_CHK} آیدی <code>{_uid}</code> دریافت شد.\n➖ چه مقدار کسر شود؟", reply_markup=cancel_keyboard())

            elif state == "admin_wait_deduct_amount":
                amount = parse_int(message.text, 1, 10**9)
                if amount is None: return await message.answer(f"{E_CRS} فقط مقدار عددی معتبر (۱ تا ۱,۰۰۰,۰۰۰,۰۰۰).")
                target_id = temp_clients[ADMIN_ID]["target_uid"]
                init_user(db, target_id); db[target_id]["mah_balance"] = max(0, db[target_id]["mah_balance"] - amount)
                save_db(db); del user_states[user_id]; del temp_clients[ADMIN_ID]
                await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> کسر گردید.", reply_markup=admin_inline_keyboard(db))
                return

            elif state == "admin_wait_broadcast":
                temp_clients[ADMIN_ID] = {"bc": {"chat_id": message.chat.id, "message_id": message.message_id}}
                user_states[user_id] = "admin_bc_confirm"
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📌 بله، پین شود", callback_data="adm_bc_pin_yes", style=ButtonStyle.SUCCESS),
                     InlineKeyboardButton(text="ارسال بدون پین", callback_data="adm_bc_pin_no", style=ButtonStyle.PRIMARY)],
                    [InlineKeyboardButton(text="❌ لغو", callback_data="cancel_action", style=ButtonStyle.DANGER)]])
                return await message.answer("📌 <b>پیام همگانی پین شود؟</b>\n\nاگر «بله» را بزنید، پیام برای همه‌ی کاربران ارسال و در چت ربات پین می‌شود.", reply_markup=kb)

            elif state == "admin_wait_gift_code":
                code = (message.text or "").strip().upper()
                if not GIFT_CODE_RE.match(code):
                    return await message.answer("❌ نام کد فقط می‌تواند حروف انگلیسی و عدد باشد (۳ تا ۲۰ کاراکتر؛ بدون فاصله). دوباره بفرستید:", reply_markup=cancel_keyboard())
                if code in db["config"].get("gift_codes", {}):
                    return await message.answer("⚠️ این کد قبلاً ساخته شده. نام دیگری بفرستید:", reply_markup=cancel_keyboard())
                temp_clients[ADMIN_ID] = {"gift": {"code": code}}
                user_states[user_id] = "admin_wait_gift_type"
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="٪ درصدی", callback_data="adm_gift_type_percent", style=ButtonStyle.PRIMARY),
                     InlineKeyboardButton(text="💵 مبلغ ثابت (تومان)", callback_data="adm_gift_type_fixed", style=ButtonStyle.PRIMARY)],
                    [InlineKeyboardButton(text="❌ لغو", callback_data="cancel_action", style=ButtonStyle.DANGER)]])
                return await message.answer(f"🎟 کد: <code>{esc(code)}</code>\n\nنوع تخفیف را انتخاب کنید:", reply_markup=kb)
            elif state in ("admin_wait_gift_value", "admin_wait_gift_uses", "admin_wait_gift_days"):
                gd = (temp_clients.get(ADMIN_ID) or {}).get("gift")
                if not gd:
                    del user_states[user_id]
                    return await message.answer("⚠️ اطلاعات کد از بین رفته؛ دوباره «ساخت کد تخفیف» را بزنید.", reply_markup=admin_inline_keyboard(db))
                if state == "admin_wait_gift_value":
                    is_pct = gd.get("type") == "percent"
                    v = parse_int(message.text, 1, 99 if is_pct else 10**8)
                    if v is None:
                        return await message.answer(f"{E_CRS} " + ("عددی بین ۱ تا ۹۹ بفرستید." if is_pct else "مبلغ معتبر (تومان) بفرستید."), reply_markup=cancel_keyboard())
                    gd["value"] = v; user_states[user_id] = "admin_wait_gift_uses"
                    return await message.answer("👥 <b>ظرفیت</b>: چند نفر می‌توانند از این کد استفاده کنند؟ (عدد)", reply_markup=cancel_keyboard())
                if state == "admin_wait_gift_uses":
                    v = parse_int(message.text, 1, 10**6)
                    if v is None: return await message.answer(f"{E_CRS} عددی بین ۱ تا ۱,۰۰۰,۰۰۰ بفرستید.", reply_markup=cancel_keyboard())
                    gd["uses"] = v; user_states[user_id] = "admin_wait_gift_days"
                    return await message.answer("⏳ <b>اعتبار</b> کد چند روز باشد؟ (برای بدون انقضا <code>0</code> بفرستید)", reply_markup=cancel_keyboard())
                v = parse_int(message.text, 0, 3650)
                if v is None: return await message.answer(f"{E_CRS} عددی بین ۰ تا ۳۶۵۰ بفرستید (۰ = بدون انقضا).", reply_markup=cancel_keyboard())
                expire = "NONE" if v == 0 else (get_iran_time().replace(tzinfo=None) + timedelta(days=v)).strftime("%Y-%m-%d %H:%M:%S")
                db["config"].setdefault("gift_codes", {})[gd["code"]] = {"type": gd["type"], "value": gd["value"], "uses": gd["uses"], "used_by": [], "expire": expire, "created": int(time.time())}
                save_db(db); del user_states[user_id]; temp_clients.pop(ADMIN_ID, None)
                g = db["config"]["gift_codes"][gd["code"]]
                return await message.answer(f"{E_CHK} <b>کد تخفیف ساخته شد</b>\n\n🎟 کد: <code>{esc(gd['code'])}</code>\n🏷 تخفیف: <b>{gift_value_text(g)}</b>\n👥 ظرفیت: <b>{g['uses']}</b> نفر\n⏳ اعتبار: <b>{gift_expire_text(g)}</b>", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_fjoin_id":
                cid = normalize_chat_ref(message.text)
                if cid is None:
                    return await message.answer("❌ آیدی نامعتبر است. آیدی عددی (مثل <code>-1001234567890</code>)، یوزرنیم (<code>@name</code>) یا لینک <code>t.me/name</code> بفرستید:", reply_markup=cancel_keyboard())
                try:
                    chat = await bot.get_chat(cid)
                    me_b = await bot.get_me()
                    bm = await bot.get_chat_member(cid, me_b.id)
                    bst = getattr(bm.status, "value", bm.status)
                except Exception as e:
                    return await message.answer(f"❌ ربات به این کانال دسترسی ندارد.\nاول ربات را <b>ادمین کانال</b> کنید و دوباره آیدی را بفرستید.\n\n<code>{esc(e)}</code>", reply_markup=cancel_keyboard())
                if bst not in ("administrator", "creator"):
                    return await message.answer("❌ ربات در این کانال ادمین نیست. برای چک‌کردن عضویت، ربات باید ادمین کانال باشد؛ ادمینش کنید و دوباره آیدی را بفرستید:", reply_markup=cancel_keyboard())
                if any(str(normalize_chat_ref(c.get("id"))) == str(cid) for c in db["config"].get("fjoin", [])):
                    del user_states[user_id]
                    return await message.answer("⚠️ این کانال قبلاً اضافه شده است.", reply_markup=admin_fjoin_keyboard(db))
                title = chat.title or chat.full_name or "کانال"
                if chat.username:
                    db["config"].setdefault("fjoin", []).append({"id": str(cid), "name": title, "link": f"https://t.me/{chat.username}"})
                    save_db(db); del user_states[user_id]
                    return await message.answer(f"{E_CHK} کانال «{esc(title)}» افزوده شد.\n\n" + fjoin_menu_text(db), reply_markup=admin_fjoin_keyboard(db))
                temp_clients[ADMIN_ID] = {"fjoin_id": str(cid), "fjoin_name": title}; user_states[user_id] = "adm_wait_fjoin_link"
                return await message.answer(f"✅ کانال «{esc(title)}» پیدا شد، ولی یوزرنیم عمومی ندارد.\n🔗 لینک دعوت (با https) را بفرستید:", reply_markup=cancel_keyboard())
            elif state == "adm_wait_fjoin_link":
                link = (message.text or "").strip()
                if link.lower().startswith("t.me/"): link = "https://" + link
                if not re.match(r"^https?://", link, re.I):
                    return await message.answer("❌ لینک باید با https:// شروع شود. دوباره بفرستید:", reply_markup=cancel_keyboard())
                _tc = temp_clients.get(ADMIN_ID) or {}
                if not _tc.get("fjoin_id"):
                    del user_states[user_id]
                    return await message.answer("⚠️ اطلاعات کانال از بین رفته؛ دوباره افزودن را بزنید.", reply_markup=admin_fjoin_keyboard(db))
                db["config"].setdefault("fjoin", []).append({"id": _tc["fjoin_id"], "name": _tc.get("fjoin_name") or "کانال", "link": link})
                save_db(db); del user_states[user_id]; temp_clients.pop(ADMIN_ID, None)
                return await message.answer(f"{E_CHK} کانال اجباری افزوده شد.\n\n" + fjoin_menu_text(db), reply_markup=admin_fjoin_keyboard(db))

            elif state in ("adm_wait_block_id", "adm_wait_unblock_id"):
                target = (message.text or "").strip()
                if not target.isdigit():
                    return await message.answer("❌ آیدی باید عددی باشد. دوباره بفرستید:", reply_markup=cancel_keyboard())
                del user_states[user_id]
                blocked = get_blocked_list(db)
                if state == "adm_wait_block_id":
                    if target == str(ADMIN_ID):
                        return await message.answer("❌ نمی‌توانید خودتان را بلاک کنید.", reply_markup=admin_block_keyboard())
                    if target in blocked:
                        return await message.answer("⚠️ این کاربر قبلاً بلاک شده است.", reply_markup=admin_block_keyboard())
                    blocked.append(target)
                    msg = f"🚫 کاربر <code>{target}</code> بلاک شد."
                else:
                    if target not in blocked:
                        return await message.answer("⚠️ این کاربر در لیست بلاک نیست.", reply_markup=admin_block_keyboard())
                    blocked.remove(target)
                    msg = f"✅ کاربر <code>{target}</code> از بلاک خارج شد."
                db["config"]["blocked_users"] = blocked
                save_db(db); signal_core()
                return await message.answer(msg, reply_markup=admin_block_keyboard())

            elif state == "adm_wait_user_page":
                _tp = max(1, (len(_filtered_users(db, _admin_user_filter["q"])) + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
                _raw = (message.text or "").strip().translate(_DIGIT_MAP)
                _back = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو و بازگشت", callback_data=f"adm_user_page_{_admin_user_filter['page']}", style=ButtonStyle.DANGER)]])
                _ref = _admin_goto_msg.get(user_id)
                if not _raw.isdigit() or not (1 <= int(_raw) <= _tp):
                    try: await message.delete()
                    except Exception: pass
                    if _ref:
                        try: return await bot.edit_message_text(f"⚠️ عدد نامعتبر است. یک عدد از <b>۱</b> تا <b>{_tp}</b> بفرستید:", chat_id=_ref[0], message_id=_ref[1], reply_markup=_back, parse_mode=ParseMode.HTML)
                        except Exception: return
                    return await message.answer(f"⚠️ عدد نامعتبر است. یک عدد از ۱ تا {_tp} بفرستید:", reply_markup=_back)
                del user_states[user_id]
                _admin_goto_msg.pop(user_id, None)
                _t, _kb = users_list_view(db, int(_raw) - 1)
                try: await message.delete()
                except Exception: pass
                if _ref:
                    try: return await bot.edit_message_text(_t, chat_id=_ref[0], message_id=_ref[1], reply_markup=_kb, parse_mode=ParseMode.HTML)
                    except Exception: pass
                return await message.answer(_t, reply_markup=_kb)

            elif state == "adm_wait_search_user":
                if not message.text:
                    return await message.answer("⚠️ لطفاً متن (نام، یوزرنیم، شماره یا آیدی) بفرستید:", reply_markup=cancel_keyboard())
                del user_states[user_id]
                _admin_user_filter["q"] = message.text.strip()
                _t, _kb = users_list_view(db, 0)
                return await message.answer(_t, reply_markup=_kb)

            elif state.startswith("wait_admin_msg_"):
                rid = state[len("wait_admin_msg_"):]
                rc = db["config"].get("receipts", {}).get(rid)
                if not rc:
                    del user_states[user_id]
                    return await message.answer(f"{E_CRS} رسید مربوطه پیدا نشد.", reply_markup=admin_inline_keyboard(db))
                target = int(rc["user"])
                header = "💬 <b>پیام مدیریت بابت تایید خرید شما:</b>"
                try:
                    if message.text:
                        await bot.send_message(target, f"{header}\n\n{message.html_text}", parse_mode=ParseMode.HTML)
                    else:
                        await bot.send_message(target, header, parse_mode=ParseMode.HTML)
                        await message.copy_to(target)
                except Exception as e:
                    _bug(f"[RECEIPT] ارسال پیام ادمین به {target} ناموفق بود: {e!r}")
                    return await message.answer(f"{E_CRS} ارسال پیام به کاربر ناموفق بود (شاید ربات را بلاک کرده):\n<code>{esc(e)}</code>\n\nدوباره بفرستید یا /admin بزنید.")
                del user_states[user_id]
                return await message.answer(f"{E_CHK} پیام به کاربر ارسال شد.", reply_markup=admin_inline_keyboard(db))

        if not db["config"]["is_active"] and user_id != ADMIN_ID:
            return await message.answer("⚠️ <b>فروشگاه در حال بروزرسانی است.</b>")

        if state == "wait_mah_amount":
            amount = parse_int(message.text, MIN_BUY_MAH, MAX_BUY_MAH)
            if amount is None: return await message.answer(f"{E_CRS} لطفاً یک عدد معتبر ({MIN_BUY_MAH:,} تا {MAX_BUY_MAH:,}) بفرستید.", reply_markup=cancel_keyboard())

            price = amount * db["config"]["price_per_mah"]

            user_states[user_id] = f"wait_method_{amount}_{price}_NONE"
            text = f"{E_WAL} سبد خرید: <b>{amount:,}</b> میلی‌آمپر\n💰 قابل پرداخت: <code>{price:,}</code> تومان\n\nلطفا روش پرداخت را انتخاب کنید:"
            return await message.answer(text, reply_markup=payment_method_keyboard(db, amount, price))

        elif state == "wait_transfer_uid":
            _tuid = parse_uid(message.text)
            if _tuid is None: return await message.answer(f"{E_CRS} فقط آیدی عددی معتبر بفرستید.")
            if _tuid == str(user_id): return await message.answer(f"{E_CRS} نمی‌توانید به خودتان انتقال دهید.")
            if _tuid not in db: return await message.answer(f"{E_CRS} این کاربر در ربات وجود ندارد (باید یک بار ربات را استارت کرده باشد).")
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["target_uid"] = _tuid; temp_clients[user_id]["val"] = ""; user_states[user_id] = "wait_transfer_amount"
            msg = f"💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nآیدی مقصد: <code>{_tuid}</code>\n\n🔢 <b>مبلغ انتقال:</b> <code>0</code>"
            return await message.answer(msg, reply_markup=get_numpad_keyboard("kp_trans"))

        elif state == "wait_transfer_amount":
            amount = parse_int(message.text, 1, 10**9)
            if amount is None: return await message.answer(f"{E_CRS} فقط عدد معتبر.")
            target_uid = temp_clients[user_id]["target_uid"]
            _err = do_transfer(db, user_id, target_uid, amount)
            if _err: return await message.answer(f"{E_CRS} {_err}", reply_markup=cancel_keyboard())
            del user_states[user_id]; del temp_clients[user_id]
            _tax = calc_transfer_tax(amount)
            await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.\n💸 <code>{_tax:,}</code> میلی‌آمپر برای مالیات از موجودی شما کسر شد (جمعاً <code>{amount + _tax:,}</code> از حساب شما کم شد).", reply_markup=main_menu_keyboard(db, user_id))
            try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.")
            except Exception as _swl: _swallowed(_swl)
            return

        elif state == "wait_change_phone":
            if message.contact:
                if message.contact.user_id != message.from_user.id:
                    return await message.answer(f"{E_CRS} لطفاً فقط شماره اصلی خودتان را با استفاده از دکمه «ارسال شماره» بفرستید!")
                phone = message.contact.phone_number
            else: return await message.answer(f"{E_CRS} لطفاً فقط از دکمه پایین استفاده کنید.")
            if phone.startswith("00"): phone = phone[2:]
            elif phone.startswith("09") and len(phone) == 11: phone = "98" + phone[1:]
            if not phone.startswith("+"): phone = "+" + phone
            db[str(user_id)]["phone"] = phone; save_db(db)
            del user_states[user_id]
            msg = await message.answer(f"{E_CHK} دریافت شد.", reply_markup=ReplyKeyboardRemove()); await msg.delete()
            return await message.answer(f"{E_CHK} شماره <code>{phone}</code> برای حساب شما ذخیره شد.", reply_markup=main_menu_keyboard(db, user_id))

        elif state == "wait_phone":
            if message.contact:
                if message.contact.user_id != message.from_user.id:
                    return await message.answer(f"{E_CRS} لطفاً فقط شماره اصلی خودتان را با استفاده از دکمه پایین بفرستید!")
                phone = message.contact.phone_number
            else: return await message.answer(f"{E_CRS} لطفاً فقط از دکمه پایین استفاده کنید.")

            if phone.startswith("00"): phone = phone[2:]
            elif phone.startswith("09") and len(phone) == 11: phone = "98" + phone[1:]
            if not phone.startswith("+"): phone = "+" + phone

            try:
                msg = await message.answer(f"{E_CHK} دریافت شد.", reply_markup=ReplyKeyboardRemove())
                await msg.delete()
            except Exception as _swl: _swallowed(_swl)  
            await message.answer("⏳ ارتباط با سرورهای تلگرام...")

            dev = build_device_params(existing=db[str(user_id)], login=True)
            temp_client = PyroClient(f"temp_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, in_memory=True, device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])

            try:
                await asyncio.wait_for(temp_client.connect(), timeout=45)
                sent_code = await asyncio.wait_for(temp_client.send_code(phone), timeout=45)
                temp_clients[user_id] = {"client": temp_client, "phone": phone, "phone_code_hash": sent_code.phone_code_hash, "val": "", "dev_params": dev, "ts": time.time()}
                user_states[user_id] = "wait_code"
                msg = f"📲 <b>کد تایید به تلگرام ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید (یا پیام کنید):\n\n💬 <b>کد وارد شده:</b> <code>...</code>"
                await message.answer(msg, reply_markup=get_numpad_keyboard("kp_logcode"))
            except asyncio.TimeoutError:
                _bug("[LOGIN-ERR] send_code timeout")
                await message.answer(f"{E_CRS} اتصال به سرور تلگرام بیش از حد طول کشید؛ چند لحظه بعد دوباره تلاش کنید.", reply_markup=cancel_keyboard())
                try: await temp_client.disconnect()
                except Exception as _swl: _swallowed(_swl)
            except Exception as e:
                await message.answer(f"{E_CRS} {login_error_text(e, 'send_code')}", reply_markup=cancel_keyboard())  
                try: await temp_client.disconnect()
                except Exception as _swl: _swallowed(_swl)
            return

        elif state == "wait_code":
            code = message.text.replace("-", "").replace(" ", "")
            if not code.isdigit(): return await message.answer(f"{E_CRS} فقط عدد.")
            tc = temp_clients[user_id]["client"]; temp_clients[user_id]["ts"] = time.time()
            try:
                await tc.sign_in(temp_clients[user_id]["phone"], temp_clients[user_id]["phone_code_hash"], code)
                await finalize_login(user_id, tc, message)
            except SessionPasswordNeeded:
                user_states[user_id] = "wait_password"
                await message.answer("🔐 پسورد دو مرحله‌ای را وارد کنید:", reply_markup=cancel_keyboard())
            except Exception as e:
                await message.answer(f"{E_CRS} {login_error_text(e, 'sign_in')}", reply_markup=cancel_keyboard())
            return

        elif state.startswith("wait_discount_"):
            parts = state.split("_"); amount, price = int(parts[2]), int(parts[3])
            code = (message.text or "").strip().upper(); conf = db["config"]
            _cancel = cancel_keyboard()
            gift = conf.get("gift_codes", {}).get(code) if code else None
            if gift is None: return await message.answer(f"{E_CRS} کد نامعتبر است. دوباره بفرستید یا لغو کنید.", reply_markup=_cancel)
            if int(gift.get("uses", 0)) <= 0: return await message.answer(f"{E_CRS} ظرفیت این کد تکمیل شده است.", reply_markup=_cancel)
            if user_id in gift.get("used_by", []): return await message.answer(f"{E_CRS} شما قبلاً از این کد استفاده کرده‌اید!", reply_markup=_cancel)
            _exp = gift.get("expire", "NONE")
            if _exp != "NONE":
                try: _expired = get_iran_time().replace(tzinfo=None) > datetime.strptime(_exp, "%Y-%m-%d %H:%M:%S")
                except Exception: _expired = False
                if _expired: return await message.answer(f"{E_CRS} این کد منقضی شده است.", reply_markup=_cancel)
            discount = int(price * int(gift.get("value", 0)) / 100) if gift.get("type") == "percent" else int(gift.get("value", 0))
            new_price = max(0, price - discount); user_states[user_id] = f"wait_method_{amount}_{new_price}_{code}"
            text = f"🎉 <b>تخفیف اعمال شد!</b>\n🎟 کد: <code>{esc(code)}</code> (<b>{discount:,}</b> تومان تخفیف)\n💰 مبلغ قابل پرداخت: <code>{new_price:,}</code> تومان\nروش پرداخت را انتخاب کنید:"
            return await message.answer(text, reply_markup=payment_method_keyboard(db, amount, new_price, code))

        elif state.startswith("wait_receipt_"):
            if not message.photo: return await message.answer(f"{E_CRS} لطفاً عکس رسید را بفرستید.", reply_markup=cancel_keyboard())
            parts = state.split("_"); amount, price, code = int(parts[2]), int(parts[3]), "_".join(parts[4:]) or "NONE"
            rid = _new_receipt(db, user_id, amount, price, code); save_db(db)
            kb_admin = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ تایید خرید", callback_data=f"appr_mah_{rid}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ رد", callback_data=f"reject_mah_{rid}", style=ButtonStyle.DANGER)]
            ])
            try:
                await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=_receipt_caption(db, db["config"]["receipts"][rid]), reply_markup=kb_admin)
            except Exception as e:
                _bug(f"[RECEIPT] ارسال رسید به ادمین ناموفق: {e!r}")
                return await message.answer(f"{E_CRS} ارسال رسید به مدیریت ناموفق بود؛ لطفاً دوباره تلاش کنید یا به پشتیبانی پیام دهید.", reply_markup=cancel_keyboard())
            await message.answer("⏳ رسید با موفقیت ارسال شد. منتظر تایید مدیریت باشید...", reply_markup=main_menu_keyboard(db, user_id)); del user_states[user_id]
            return

        elif state == "wait_password":
            tc = temp_clients[user_id]["client"]; temp_clients[user_id]["ts"] = time.time()
            try:
                await tc.check_password(message.text)
                await finalize_login(user_id, tc, message)
            except Exception as e: await message.answer(f"{E_CRS} {login_error_text(e, 'password')}", reply_markup=cancel_keyboard())
            return

    except Exception as e:
        _bug(f"Message Handler Error: {e}")

async def admin_reply(callback_query, text, reply_markup=None):
    try: await callback_query.message.delete()
    except Exception as _swl: _swallowed(_swl)
    try:
        await callback_query.message.answer(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
    except Exception:
        try: await bot.send_message(callback_query.from_user.id, text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        except Exception as _swl: _swallowed(_swl)

# ───────────── عنوان پیش‌نمایش پنل: ATLAS SELF با ایموجی پریمیوم ─────────────
_ATLAS_EMOJI_ENTRY = {"A": "5460756900582797398", "T": "5461048550337034124", "L": "5461033792829407792",
                      "S": "5461173770108549567", "E": "5460628197592806055", "F": "5460764618639032630"}
_ATLAS_EMOJI_LIST = {"A": "5388653835726116435", "T": "5389044918268221677", "L": "5388936182581185576",
                     "S": "5388615172430518539", "E": "5388863314166045046", "F": "5388576522019820460"}

def _atlas_html(emoji_map, prefix="", reverse=False):
    # reverse=True: «FLES SALTA» (برعکس) برای رفع مشکل راست‌به‌چپ تلگرام
    word = "ATLAS SELF"[::-1] if reverse else "ATLAS SELF"
    return prefix + "".join(f'<tg-emoji emoji-id="{emoji_map[ch]}">⭐</tg-emoji>' if ch in emoji_map else ch for ch in word)

async def _edit_atlas(message, premium_html, plain_text, kb):
    try:
        await message.edit_text(premium_html, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "not modified" in str(e).lower(): return
        await message.edit_text(plain_text, reply_markup=kb, parse_mode=ParseMode.HTML)

# ───────────── دستورات ربات (/buy و ...): هر دستور معادل یکی از دکمه‌های منوی اصلی است ─────────────
# توضیح دستورها در تلگرام فقط متن/ایموجی معمولی می‌پذیرد (ایموجی پریمیوم پشتیبانی نمی‌شود)
BOT_COMMANDS = [
    ("start", "🏠 شروع و منوی اصلی", None),
    ("panel", "🎛 مدیریت سلف", "menu_my_sub"),
    ("buy", "🔋 فروشگاه شارژ و باتری", "menu_buy_mah"),
    ("profile", "👤 پروفایل من", "menu_my_account"),
    ("transfer", "💸 انتقال شارژ", "menu_transfer"),
    ("referral", "🔗 شارژ رایگان", "menu_referral"),
]
CMD_TO_CALLBACK = {c: cb for c, _d, cb in BOT_COMMANDS if cb}

class _ShimCallback(types.CallbackQuery):
    """CallbackQuery ساختگی تا دستورها از همان منطق دکمه‌ها استفاده کنند."""
    async def answer(self, text=None, show_alert=None, **kw):
        if text and show_alert:
            try: await bot.send_message(self.from_user.id, text, parse_mode=ParseMode.HTML)
            except Exception as _swl: _swallowed(_swl)
        return True

async def run_command_as_callback(message, cb_data):
    placeholder = await message.answer("⏳")
    shim = _ShimCallback(id="0", from_user=message.from_user, chat_instance="0", message=placeholder, data=cb_data)
    await query_handler(shim)

async def setup_bot_commands():
    try:
        from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
        cmds = [BotCommand(command=c, description=d) for c, d, _cb in BOT_COMMANDS]
        await bot.set_my_commands(cmds, scope=BotCommandScopeDefault())
        await bot.set_my_commands(cmds + [BotCommand(command="admin", description="👨‍💻 پنل مدیریت")], scope=BotCommandScopeChat(chat_id=ADMIN_ID))
    except Exception as e:
        _bug(f"[COMMANDS] ثبت دستورات ناموفق: {e!r}")

@dp.callback_query(lambda c: (c.data or "").startswith(("g_cancel|", "g_join|")))
async def group_game_btn(callback_query: types.CallbackQuery):
    try:
        action, gid = callback_query.data.split("|", 1)
        g = GAMES.get(gid)
        if not g:
            return await callback_query.answer("⌛ این بازی منقضی شده.", show_alert=True)
        uid_ = callback_query.from_user.id
        if action == "g_cancel":
            if uid_ != g["creator"]:
                return await callback_query.answer("❌ فقط سازنده بازی میتواند لغو کند", show_alert=True)
            GAMES.pop(gid, None)
            await callback_query.message.edit_text("🚫 بازی توسط سازنده لغو شد", parse_mode=ParseMode.HTML)
            return await callback_query.answer()
        if uid_ == g["creator"]:
            return await callback_query.answer("شما سازنده بازی هستید و نمیتوانید با خودتان بازی کنید", show_alert=True)
        if g.get("busy"):
            return await callback_query.answer("⏳ بازی در حال انجامه.", show_alert=True)
        if is_blocked(load_db(), uid_):
            return await callback_query.answer("🚫 شما توسط مدیریت از ربات بلاک شده‌اید.", show_alert=True)
        err, winner, loser, prize, win_bal, lose_bal = _game_settle(g, uid_)
        if err == "joiner" or err == "missing":
            return await callback_query.answer("❌ موجودی شما برای پیوستن کافی نیست (یا هنوز ربات رو استارت نکردی).", show_alert=True)
        if err == "creator":
            GAMES.pop(gid, None)
            await callback_query.answer("❌ موجودی سازنده کافی نیست.", show_alert=True)
            return await callback_query.message.edit_text("🚫 بازی لغو شد؛ موجودی سازنده کافی نبود.", parse_mode=ParseMode.HTML)
        g["busy"] = True
        GAMES.pop(gid, None)
        await callback_query.answer()
        tags = {g["creator"]: g["tag"], uid_: _game_user_tag(callback_query.from_user)}
        try:
            await callback_query.message.edit_text("⏳ در حال انتخاب برنده ...", parse_mode=ParseMode.HTML)
        except Exception as _e: _swallowed(_e)
        await asyncio.sleep(1)
        await callback_query.message.edit_text(
            f"{GAME_HEADER}\n🏆 نتیجه بازی مشخص شد\n\n🏆 برنده: {tags[winner]}\n❌ بازنده: {tags[loser]}\n⚡ جایزه: {prize:,} میلی‌آمپر\n{GAME_HEADER}",
            reply_markup=_game_result_kb(prize, win_bal, lose_bal), parse_mode=ParseMode.HTML)
    except Exception as e:
        _bug(f"[GAME_BTN] {e!r}")
        try: await callback_query.answer()
        except Exception as _swl: _swallowed(_swl)

@dp.callback_query(lambda c: c.data == "grp_bal_btn")
async def group_balance_btn(callback_query: types.CallbackQuery):
    try: await callback_query.answer()
    except Exception as _swl: _swallowed(_swl)

@dp.callback_query()
async def query_handler(callback_query: types.CallbackQuery):
    try:
        data = callback_query.data
        user_id = callback_query.from_user.id
        db = load_db()
        if str(user_id) not in db:   # دیتابیس ریست/جابه‌جا شده یا کاربر هیچ‌وقت /start نزده: به‌جای خطا، حساب ساخته می‌شود
            init_user(db, user_id)
            save_db(db)

        if user_id != ADMIN_ID and is_blocked(db, user_id):
            return await callback_query.answer("🚫 شما توسط مدیریت بلاک شده‌اید.", show_alert=True)

        if data != "check_fjoin_btn" and not data.startswith("adm_") and user_id != ADMIN_ID:
            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if not fjoin_passed:
                try: await callback_query.message.edit_text("⚠️ برای ادامه کار، عضویت در کانال‌های زیر الزامی است:", reply_markup=fjoin_kb)
                except Exception as _swl: _swallowed(_swl)
                return await callback_query.answer("⚠️ ابتدا در کانال‌ها عضو شوید!", show_alert=True)

        if data.startswith("kp_"):
            parts = data.split("_"); kp_type, action = parts[1], parts[2]
            if user_id not in temp_clients: temp_clients[user_id] = {}
            if "client" in temp_clients[user_id]: temp_clients[user_id]["ts"] = time.time()
            current_val = temp_clients[user_id].get("val", "")

            if action in ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "000"]:
                if len(current_val) < 15: current_val += action
            elif action == "del": current_val = current_val[:-1]
            elif action == "clear": current_val = ""
            elif action == "confirm":
                if not current_val: return await callback_query.answer("❌ مقداری وارد نشده!", show_alert=True)

                if kp_type == "buy":
                    amount = parse_int(current_val, MIN_BUY_MAH, MAX_BUY_MAH)
                    if amount is None: return await callback_query.answer(f"❌ مقدار باید بین {MIN_BUY_MAH:,} تا {MAX_BUY_MAH:,} باشد!", show_alert=True)
                    price = amount * db["config"]["price_per_mah"]

                    user_states[user_id] = f"wait_method_{amount}_{price}_NONE"
                    text = f"{E_WAL} سبد خرید: <b>{amount:,}</b> میلی‌آمپر\n💰 قابل پرداخت: <code>{price:,}</code> تومان\n\nلطفا روش پرداخت را انتخاب کنید:"
                    return await callback_query.message.edit_text(text, reply_markup=payment_method_keyboard(db, amount, price), parse_mode=ParseMode.HTML)

                elif kp_type == "trans":
                    amount = parse_int(current_val, 1, 10**9)
                    if amount is None: return await callback_query.answer("❌ مقدار نامعتبر!", show_alert=True)
                    target_uid = temp_clients[user_id]["target_uid"]
                    _err = do_transfer(db, user_id, target_uid, amount)
                    if _err: return await callback_query.answer(f"❌ {_err}", show_alert=True)
                    del user_states[user_id]; del temp_clients[user_id]
                    await callback_query.message.edit_text(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.\n💸 <code>{calc_transfer_tax(amount):,}</code> میلی‌آمپر برای مالیات از موجودی شما کسر شد (جمعاً <code>{amount + calc_transfer_tax(amount):,}</code> از حساب شما کم شد).", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
                    try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.", parse_mode=ParseMode.HTML)
                    except Exception as _swl: _swallowed(_swl)
                    return

                elif kp_type == "logcode":
                    code = current_val.replace("-", "").replace(" ", "")
                    tc = temp_clients[user_id]["client"]
                    await callback_query.message.edit_text("⏳ در حال بررسی کد...")
                    try:
                        await tc.sign_in(temp_clients[user_id]["phone"], temp_clients[user_id]["phone_code_hash"], code)
                        await finalize_login(user_id, tc, callback_query.message)
                    except SessionPasswordNeeded:
                        user_states[user_id] = "wait_password"
                        await callback_query.message.edit_text("🔐 پسورد دو مرحله‌ای را وارد کنید:", reply_markup=cancel_keyboard())
                    except Exception as e:
                        await callback_query.message.edit_text(f"❌ {login_error_text(e, 'sign_in_kp')}\n\nاگر کد منقضی شده از «تغییر شماره» اقدام کنید.", reply_markup=cancel_keyboard())
                    return

            temp_clients[user_id]["val"] = current_val
            if kp_type == "buy":
                ppc = db["config"]["price_per_mah"]
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"🔋 <b>خرید شارژ پاوربانک (عادی)</b>\n\nقیمت هر میلی‌آمپر: <code>{ppc}</code> تومان\n📌 حداقل خرید: <code>{MIN_BUY_MAH}</code> میلی‌آمپر\n\n🔢 <b>مقدار مورد نیاز:</b> <code>{disp}</code> میلی‌آمپر"
            elif kp_type == "trans":
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nآیدی مقصد: <code>{temp_clients[user_id].get('target_uid')}</code>\n\n🔢 <b>مبلغ انتقال:</b> <code>{disp}</code>"
            elif kp_type == "logcode":
                msg = f"📲 <b>کد تایید به تلگرام ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید:\n\n💬 <b>کد وارد شده:</b> <code>{current_val or '...'}</code>"

            try: await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard(f"kp_{kp_type}"), parse_mode=ParseMode.HTML)
            except Exception as _swl: _swallowed(_swl)
            return

        if data == "cancel_action":
            await callback_query.message.delete()
            await cancel_and_refund(user_id, callback_query.message)
            await bot.send_message(user_id, f"{E_CHK} عملیات لغو شد.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)

        elif data == "check_fjoin_btn":
            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if fjoin_passed:
                inviter = db[str(user_id)].get("invited_by")
                if inviter and not db[str(user_id)].get("fjoin_passed"):
                    db[str(user_id)]["fjoin_passed"] = True
                    if str(inviter) in db:
                        db[str(inviter)]["mah_balance"] += 100
                        try: await bot.send_message(inviter, f"🎁 شما <code>100</code> میلی‌آمپر هدیه بابت ورود زیرمجموعه دریافت کردید!", parse_mode=ParseMode.HTML)
                        except Exception as _swl: _swallowed(_swl)
                save_db(db)
                await callback_query.message.edit_text(f"{E_CHK} عضویت شما تایید شد. خوش آمدید!", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            else:
                try: await callback_query.message.edit_text(f"{E_CRS} هنوز در برخی کانال‌ها عضو نیستید! موارد قرمز را چک کنید:", reply_markup=fjoin_kb, parse_mode=ParseMode.HTML)
                except Exception as _swl: _swallowed(_swl)
                await callback_query.answer("❌ تایید نشد!", show_alert=True)

        elif data == "menu_main": await callback_query.message.edit_text("👋 <b>منوی اصلی</b>", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
        elif data == "menu_my_sub": await send_manage_self_menu(db, user_id, callback_query)

        elif data == "menu_buy_mah":
            user_states[user_id] = "wait_mah_amount"
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["val"] = ""
            ppc = db["config"]["price_per_mah"]
            msg = f"🔋 <b>خرید شارژ پاوربانک (عادی)</b>\n\nقیمت هر میلی‌آمپر: <code>{ppc}</code> تومان\n📌 حداقل خرید: <code>{MIN_BUY_MAH}</code> میلی‌آمپر\n\n🔢 <b>مقدار مورد نیاز:</b> <code>0</code> میلی‌آمپر"
            await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard("kp_buy"), parse_mode=ParseMode.HTML)

        elif data == "menu_my_account":
            u_data = db[str(user_id)]
            text = f"👤 <b>اطلاعات حساب کاربری شما</b>\n\n🆔 شناسه: <code>{user_id}</code>\n💰 موجودی: <code>{u_data.get('mah_balance', 0):,}</code> میلی‌آمپر\n📆 تاریخ عضویت: <code>{u_data['join_date']}</code>"
            kb = [
                [InlineKeyboardButton(text="➕ افزایش میلی آمپر", callback_data="menu_buy_mah", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🔙 بازگشت به منوی اصلی", callback_data="menu_main", style=ButtonStyle.DANGER)]
            ]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "menu_free_test":
            u_data = db[str(user_id)]; now = get_iran_time(); last_test = u_data.get("last_test_date")
            if last_test and (now - datetime.strptime(last_test, "%Y-%m-%d %H:%M:%S").replace(tzinfo=IRAN_TZ)).days < 30:
                return await callback_query.answer("❌ شما قبلاً از تست رایگان این ماه استفاده کرده‌اید.", show_alert=True)
            db[str(user_id)]["last_test_date"] = now.strftime("%Y-%m-%d %H:%M:%S"); db[str(user_id)]["mah_balance"] += 100; save_db(db)
            await callback_query.answer("🎁 ۱۰۰ میلی‌آمپر شارژ رایگان به پاوربانک شما اضافه شد!", show_alert=True)

        elif data == "menu_transfer":
            user_states[user_id] = "wait_transfer_uid"
            await callback_query.message.edit_text("💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nلطفاً آیدی عددی فرد مورد نظر را وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "menu_referral":
            me = await bot.get_me()
            link = "https://t.me/" + str(me.username) + "?start=" + str(user_id)  
            invites = len([x for x in db if x != "config" and x.isdigit() and db[x].get('invited_by') == user_id and db[x].get('fjoin_passed')])
            msg = f"🎁 <b>کسب درآمد از طریق معرفی دوستان!</b>\n\nتعداد زیرمجموعه موفق شما: <code>{invites}</code> نفر\n\nبا ارسال لینک اختصاصی زیر برای دوستانتان، به صورت خودکار <code>100</code> میلی‌آمپر هدیه می‌گیرید.\n\n🔗 لینک دعوت شما:\n<code>{link}</code>"
            await callback_query.message.edit_text(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data == "menu_what_is":
            # ۷ ایموجی پریمیوم به ترتیب (جایگزین 🤖 ✨ 📸 🎙 📢 🎵 ⚡)
            _we = [f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' for eid, fb in zip(
                PE_WHAT_IS,
                ("🤖", "✨", "📸", "🎙", "📢", "🎵", "⚡"))]
            info = (f"{_we[0]} سلف چیست؟\n\n{_we[1]} سلف یک ربات است که قابلیت‌های زیادی به اکانت شما اضافه می‌کند.\n\n"
                    f"{_we[2]} سیو عکس و ویدیوهای زمان‌دار\n\n{_we[3]} تبدیل متن به ویس\n\n{_we[4]} تبچی و تبلیغات\n\n"
                    f"{_we[5]} جستجوی آهنگ\n\n{_we[6]} و ده‌ها قابلیت جذاب دیگر...")
            _back_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]])
            try:
                await callback_query.message.edit_text(info, reply_markup=_back_kb, parse_mode=ParseMode.HTML)
            except Exception as _e:
                if "not modified" in str(_e).lower(): return
                # اگر تلگرام ایموجی پریمیوم را نپذیرفت، همان متن با ایموجی‌های ساده نمایش داده می‌شود
                await callback_query.message.edit_text(re.sub(r"</?tg-emoji[^>]*>", "", info), reply_markup=_back_kb, parse_mode=ParseMode.HTML)

        elif data in ("menu_glass_panel", "menu_glass_enter"):
            # پیش‌نمایش: مستقیم همون صفحه‌ی قابلیت‌های پنل (بدون داشبورد ورود)
            layout = PANEL_LAYOUT; names = PANEL_NAMES
            kb = []
            for row in layout:
                kb_row = []
                for btn_key in sorted(row, key=lambda k: k == "p_comment"):
                    base_name = "حذف" if btn_key == "p_purge" else names.get(btn_key, btn_key)
                    kb_row.append(InlineKeyboardButton(text=f"『 {base_name} 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY))
                if kb_row: kb.append(kb_row)
            kb.append([InlineKeyboardButton(text="『 محتوا 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY),
                       InlineKeyboardButton(text="『 ساخت ویدیو گرد 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY),
                       InlineKeyboardButton(text="『 کپی پروفایل 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY)])
            kb.append([InlineKeyboardButton(text="『 ایموجی پریمیوم 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY),
                       InlineKeyboardButton(text="『 ماشین حساب 』", callback_data="demo_alert", style=ButtonStyle.PRIMARY)])
            kb.append([InlineKeyboardButton(text="بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)])
            await _edit_atlas(callback_query.message, _atlas_html(_ATLAS_EMOJI_LIST, "› "), "› ATLAS SELF", InlineKeyboardMarkup(inline_keyboard=kb))

        elif data == "demo_alert": await callback_query.answer("⚠️ این یک پیش‌نمایش است! برای استفاده باید سلف را روی اکانت خود فعال کنید.", show_alert=True)

        elif data == "menu_admin":
            if user_id != ADMIN_ID: return
            await callback_query.message.edit_text("👨‍💻 <b>پنل مدیریت</b>", reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)

        elif data == "adm_pimg" or data.startswith("adm_pimg_"):
            if user_id != ADMIN_ID: return
            user_states.pop(user_id, None)
            _cid = callback_query.message.chat.id; _old = callback_query.message
            if data == "adm_pimg":
                await callback_query.answer()
                return await pimg_send_menu(_cid, _old)
            if data == "adm_pimg_up":
                if len(panel_images.list_imgs(db)) >= panel_images.MAX_IMGS:
                    return await callback_query.answer(f"حداکثر {panel_images.MAX_IMGS} عکس مجاز است؛ اول یکی را حذف کن.", show_alert=True)
                user_states[user_id] = "adm_wait_pimg_photo"
                await callback_query.answer()
                try: await _old.delete()
                except Exception as _swl: _swallowed(_swl)
                return await bot.send_message(_cid, "📤 <b>آپلود عکس پنل</b>\n\nعکس مورد نظرت را همین‌جا بفرست.", reply_markup=pimg_cancel_kb(), parse_mode=ParseMode.HTML)
            _rest = data[len("adm_pimg_"):]
            _act, _, _iid = _rest.partition("_")
            await callback_query.answer()
            if _act == "open":
                return await pimg_send_detail(_cid, _iid, _old)
            if _act == "del":
                _ok = await asyncio.to_thread(panel_images.delete_image, _iid)
                return await pimg_send_menu(_cid, _old, "🗑 عکس حذف شد." if _ok else "⚠️ این عکس پیدا نشد.")
            if _act == "tog":
                _cur = dict(panel_images.list_imgs(db)).get(_iid)
                if _cur is None: return await pimg_send_menu(_cid, _old, "⚠️ این عکس پیدا نشد.")
                await asyncio.to_thread(lambda: panel_images.update_image(_iid, no_profile=not bool(_cur.get("no_profile"))))
                return await pimg_send_detail(_cid, _iid, _old)
            if _act == "pos":
                _cur = dict(panel_images.list_imgs(db)).get(_iid)
                if _cur is None: return await pimg_send_menu(_cid, _old, "⚠️ این عکس پیدا نشد.")
                user_states[user_id] = f"adm_wait_pimg_pos_{_iid}"
                try: await _old.delete()
                except Exception as _swl: _swallowed(_swl)
                return await bot.send_message(_cid, (
                    f"📍 <b>تنظیم مکان پروفایل</b>\n\nابعاد عکس: <code>{_cur.get('w','?')}×{_cur.get('h','?')}</code> پیکسل\n\n"
                    "مختصات را به این شکل بفرست:\n<code>x y اندازه</code>\n\n"
                    "• <b>x و y</b>: فاصله‌ی گوشه‌ی بالا-چپِ پروفایل از گوشه‌ی بالا-چپِ عکس (پیکسل)\n"
                    f"• <b>اندازه</b>: قطر دایره‌ی پروفایل (اختیاری، پیش‌فرض {panel_images.DEFAULT_SIZE})\n\n"
                    "مثال: <code>120 340 200</code>"), reply_markup=pimg_cancel_kb(f"adm_pimg_open_{_iid}"), parse_mode=ParseMode.HTML)
        elif data == "adm_reload_db":
            if user_id != ADMIN_ID: return
            await callback_query.answer("⏳ در حال دریافت فایل...", show_alert=False)
            try: await asyncio.to_thread(pull_from_hf, True)
            except Exception as _swl: _swallowed(_swl)
            global _db; _db = load_db()
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(_db))
            await bot.send_message(user_id, f"{E_CHK} دیتابیس با موفقیت بازخوانی شد!", parse_mode=ParseMode.HTML)
        elif data.startswith("adm_users_list_page_"):
            if user_id != ADMIN_ID: return
            _admin_user_filter["q"] = ""   # ورود از پنل مدیریت = لیست کامل بدون فیلتر
            _t, _kb = users_list_view(db, int(data.split("_")[4]))
            await edit_cb(callback_query, _t, _kb)
        elif data == "ignore":
            await callback_query.answer()
        elif data == "adm_clear_ufilter":
            if user_id != ADMIN_ID: return
            _admin_user_filter["q"] = ""
            _t, _kb = users_list_view(db, 0)
            await edit_cb(callback_query, _t, _kb)
        elif data == "adm_block_menu":
            if user_id != ADMIN_ID: return
            await callback_query.message.edit_text(f"🚫 <b>مدیریت بلاک کاربران</b>\n\nتعداد بلاک‌شده‌ها: <b>{len(get_blocked_list(db))}</b>", reply_markup=admin_block_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_block_add":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_block_id"
            await callback_query.message.edit_text("🚫 لطفاً <b>آیدی عددی</b> کاربری که می‌خواهید بلاک شود را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_block_rem":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_unblock_id"
            await callback_query.message.edit_text("✅ لطفاً <b>آیدی عددی</b> کاربری که می‌خواهید از بلاک خارج شود را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_blk_page_"):
            if user_id != ADMIN_ID: return
            page = int(data.split("_")[3])
            blocked = get_blocked_list(db)
            text = "📋 <b>لیست بلاک‌شده‌ها:</b>" if blocked else "📭 لیست بلاک خالی است."
            await callback_query.message.edit_text(text, reply_markup=generate_4col_users_keyboard(db, blocked, page, "adm_blk", [[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_block_menu", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_blk_info_"):
            if user_id != ADMIN_ID: return
            target = data.split("_info_")[1]
            ud = db.get(target, {})
            text = f"🚫 <b>کاربر بلاک‌شده</b>\n\n🆔 آیدی: <code>{esc(target)}</code>\nنام: <code>{esc(ud.get('first_name') or 'نامشخص')}</code>\nیوزرنیم: {('@' + esc(ud.get('username'))) if ud.get('username') else 'ندارد'}"
            kb = [[InlineKeyboardButton(text="✅ انبلاک این کاربر", callback_data=f"adm_blk_unb_{target}", style=ButtonStyle.SUCCESS)],
                  [InlineKeyboardButton(text="🔙 بازگشت به لیست", callback_data="adm_blk_page_0", style=ButtonStyle.DANGER)]]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_blk_unb_"):
            if user_id != ADMIN_ID: return
            target = data.split("adm_blk_unb_")[1]
            blocked = get_blocked_list(db)
            if target in blocked: blocked.remove(target)
            db["config"]["blocked_users"] = blocked; save_db(db); signal_core()
            await callback_query.answer("✅ از بلاک خارج شد.")
            text = "📋 <b>لیست بلاک‌شده‌ها:</b>" if blocked else "📭 لیست بلاک خالی است."
            await callback_query.message.edit_text(text, reply_markup=generate_4col_users_keyboard(db, blocked, 0, "adm_blk", [[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_block_menu", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_user_page_"):
            if user_id != ADMIN_ID: return
            if user_states.get(user_id) == "adm_wait_user_page": user_states.pop(user_id, None)
            _t, _kb = users_list_view(db, int(data.split("_")[3]))
            await edit_cb(callback_query, _t, _kb)
        elif data == "adm_user_goto":
            if user_id != ADMIN_ID: return
            _tp = max(1, (len(_filtered_users(db, _admin_user_filter["q"])) + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
            user_states[user_id] = "adm_wait_user_page"
            _admin_goto_msg[user_id] = (callback_query.message.chat.id, callback_query.message.message_id)
            _back = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو و بازگشت", callback_data=f"adm_user_page_{_admin_user_filter['page']}", style=ButtonStyle.DANGER)]])
            await callback_query.message.edit_text(f"📄 به کدام صفحه می‌خواهید بروید؟\n\nعدد صفحه را بفرستید (از <b>۱</b> تا <b>{_tp}</b>):", reply_markup=_back, parse_mode=ParseMode.HTML)
        elif data == "adm_search_user":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_search_user"
            await callback_query.message.edit_text("🔍 لطفاً بخشی از نام، یوزرنیم، شماره یا آیدی عددی کاربر را ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_user_info_"):
            if user_id != ADMIN_ID: return
            _t, _kb = user_info_view(db, data.split("_info_", 1)[1])
            await edit_cb(callback_query, _t, _kb)
        elif data.startswith("adm_ufund_") or data.startswith("adm_udeduct_"):
            if user_id != ADMIN_ID: return
            _is_fund = data.startswith("adm_ufund_")
            target = data.split("_", 2)[2]
            if target not in db: return await callback_query.answer("❌ این کاربر پیدا نشد.", show_alert=True)
            temp_clients[ADMIN_ID] = {"target_uid": target}
            user_states[user_id] = "admin_wait_fund_amount" if _is_fund else "admin_wait_deduct_amount"
            _what = "افزایش شارژ (مقدار میلی‌آمپر)" if _is_fund else "کسر شارژ (مقدار میلی‌آمپر)"
            await edit_cb(callback_query, f"{'💳' if _is_fund else '➖'} <b>{_what}</b>\nکاربر: <code>{esc(target)}</code>\n\nمقدار را به صورت عدد بفرستید:", cancel_keyboard())
        elif data.startswith("adm_ublk_"):
            if user_id != ADMIN_ID: return
            target = data.split("_", 2)[2]
            if target == str(ADMIN_ID): return await callback_query.answer("❌ نمی‌توانید خودتان را بلاک کنید.", show_alert=True)
            blocked = get_blocked_list(db)
            if target in blocked: blocked.remove(target); _msg = "✅ کاربر از بلاک خارج شد."
            else: blocked.append(target); _msg = "🚫 کاربر بلاک شد."
            db["config"]["blocked_users"] = blocked; save_db(db); signal_core()
            await callback_query.answer(_msg)
            _t, _kb = user_info_view(db, target)
            await edit_cb(callback_query, _t, _kb)

        elif data == "adm_fj_menu":
            if user_id != ADMIN_ID: return
            user_states.pop(user_id, None)
            await edit_cb(callback_query, fjoin_menu_text(db), admin_fjoin_keyboard(db))

        elif data == "adm_add_fjoin":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_fjoin_id"
            await edit_cb(callback_query, "➕ آیدی کانال را بفرستید:\n\n• آیدی عددی مثل <code>-1001234567890</code>\n• یا یوزرنیم مثل <code>@mychannel</code>\n• یا لینک <code>t.me/mychannel</code>\n\n⚠️ اول ربات را <b>ادمین</b> همان کانال کنید.", cancel_keyboard())
        elif data == "adm_rem_fjoin":
            if user_id != ADMIN_ID: return
            chans = db["config"].get("fjoin", [])
            if not chans: return await callback_query.answer("📭 هیچ کانالی ثبت نشده.", show_alert=True)
            kb = [[InlineKeyboardButton(text=f"🗑 {ch.get('name') or ch.get('id')}", callback_data=f"adm_rmfj_{i}", style=ButtonStyle.DANGER)] for i, ch in enumerate(chans)]
            kb.append([InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_fj_menu", style=ButtonStyle.PRIMARY)])
            await edit_cb(callback_query, "➖ روی کانالی که می‌خواهید حذف شود بزنید:", InlineKeyboardMarkup(inline_keyboard=kb))
        elif data.startswith("adm_rmfj_"):
            if user_id != ADMIN_ID: return
            chans = db["config"].get("fjoin", [])
            idx = int(data.split("_")[2])
            if 0 <= idx < len(chans):
                removed = chans.pop(idx)
                db["config"]["fjoin"] = chans
                if not chans: db["config"]["fjoin_active"] = False
                save_db(db)
                await callback_query.answer(f"✅ «{removed.get('name') or removed.get('id')}» حذف شد.")
            await edit_cb(callback_query, fjoin_menu_text(db), admin_fjoin_keyboard(db))
        elif data == "adm_list_fjoin":
            if user_id != ADMIN_ID: return
            chans = db["config"].get("fjoin", [])
            lines = ["📋 <b>لیست کانال‌های اجباری:</b>\n"]
            if not chans: lines.append("📭 هنوز کانالی اضافه نشده.")
            me_id = (await bot.get_me()).id
            for ch in chans[:25]:
                cid = normalize_chat_ref(ch.get("id"))
                stt = "⚠️ آیدی نامعتبر"
                if cid is not None:
                    try:
                        bm = await bot.get_chat_member(cid, me_id)
                        stt = "✅ ربات ادمین است" if getattr(bm.status, "value", bm.status) in ("administrator", "creator") else "⚠️ ربات ادمین کانال نیست"
                    except Exception:
                        stt = "❌ ربات به کانال دسترسی ندارد"
                lines.append(f"🔸 {esc(ch.get('name'))} (<code>{esc(ch.get('id'))}</code>)\n      {stt}")
            await edit_cb(callback_query, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_fj_menu", style=ButtonStyle.DANGER)]]))

        elif data == "adm_toggle_store":
            if user_id != ADMIN_ID: return
            db["config"]["is_active"] = not db["config"]["is_active"]; save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(db))
        elif data == "adm_toggle_fjoin":
            if user_id != ADMIN_ID: return
            new_state = not db["config"].get("fjoin_active", False)
            if new_state and not db["config"].get("fjoin"):
                return await callback_query.answer("⚠️ اول حداقل یک کانال اضافه کنید.", show_alert=True)
            db["config"]["fjoin_active"] = new_state; save_db(db)
            await callback_query.answer("🟢 عضویت اجباری روشن شد." if new_state else "🔴 عضویت اجباری خاموش شد.")
            await edit_cb(callback_query, fjoin_menu_text(db), admin_fjoin_keyboard(db))
        elif data == "adm_toggle_gateway":
            if user_id != ADMIN_ID: return
            _g = gw_config(db)
            if not _g["active"] and not _MERCHANT_RE.match(str(_g.get("merchant") or "")):
                return await callback_query.answer("⚠️ اول مرچنت‌کد را از «تنظیمات درگاه پرداخت» ثبت کنید.", show_alert=True)
            _g["active"] = not _g["active"]; save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(db))
        elif data == "adm_gw_menu":
            if user_id != ADMIN_ID: return
            user_states.pop(user_id, None)
            _t, _kb = gateway_menu_view(db)
            await edit_cb(callback_query, _t, _kb)
        elif data == "adm_gw_toggle":
            if user_id != ADMIN_ID: return
            _g = gw_config(db)
            if not _g["active"] and not _MERCHANT_RE.match(str(_g.get("merchant") or "")):
                return await callback_query.answer("⚠️ اول مرچنت‌کد را ثبت کنید.", show_alert=True)
            _g["active"] = not _g["active"]; save_db(db)
            await callback_query.answer("🟢 درگاه روشن شد." if _g["active"] else "🔴 درگاه خاموش شد.")
            _t, _kb = gateway_menu_view(db); await edit_cb(callback_query, _t, _kb)
        elif data == "adm_gw_sandbox":
            if user_id != ADMIN_ID: return
            _g = gw_config(db); _g["sandbox"] = not _g.get("sandbox", False); save_db(db)
            await callback_query.answer("🧪 حالت آزمایشی روشن شد (پرداخت واقعی انجام نمی‌شود)." if _g["sandbox"] else "✅ حالت واقعی فعال شد.", show_alert=True)
            _t, _kb = gateway_menu_view(db); await edit_cb(callback_query, _t, _kb)
        elif data == "adm_gw_test":
            if user_id != ADMIN_ID: return
            _g = gw_config(db)
            if not _MERCHANT_RE.match(str(_g.get("merchant") or "")):
                return await callback_query.answer("⚠️ اول مرچنت‌کد را ثبت کنید.", show_alert=True)
            await callback_query.answer("⏳ در حال تست اتصال...")
            _me = await bot.get_me()
            _auth, _err = await zp_request(_g, GW_MIN_TOMAN, "تست اتصال درگاه", f"https://t.me/{_me.username}")
            await bot.send_message(ADMIN_ID, (f"{E_CHK} اتصال به زرین‌پال برقرار است و مرچنت‌کد معتبر است." if _auth else f"{E_CRS} تست درگاه ناموفق بود:\n<code>{esc(_err)}</code>\n\nمرچنت‌کد یا حالت (آزمایشی/واقعی) را بررسی کنید. اگر سرور خارج از ایران است، ممکن است زرین‌پال آی‌پی را مسدود کرده باشد."), parse_mode=ParseMode.HTML)
        elif data == "adm_set_gateway":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_gateway_merchant"
            await edit_cb(callback_query, "🔗 <b>مرچنت‌کد زرین‌پال</b> را بفرستید (۳۶ کاراکتر، از پنل زرین‌پال ← درگاه پرداخت):\n<code>xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx</code>", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو", callback_data="adm_gw_menu", style=ButtonStyle.DANGER)]]))

        elif data == "adm_change_price":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_mah_price"
            await callback_query.message.edit_text(f"💰 قیمت فعلی: <code>{db['config']['price_per_mah']}</code>\nقیمت جدید را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_fund":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_fund_uid"
            await callback_query.message.edit_text("💳 لطفاً <b>آیدی عددی</b> کاربر جهت افزایش شارژ را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_deduct":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_deduct_uid"
            await callback_query.message.edit_text("➖ لطفاً <b>آیدی عددی</b> کاربر جهت کسر شارژ را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_gift":
            if user_id != ADMIN_ID: return
            user_states.pop(user_id, None)
            _t, _kb = gift_menu_view(db)
            await edit_cb(callback_query, _t, _kb)
        elif data == "adm_gift_new":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_gift_code"
            await edit_cb(callback_query, "🎁 <b>ساخت کد تخفیف</b>\n\nنام کد را بفرستید (حروف انگلیسی و عدد، ۳ تا ۲۰ کاراکتر؛ مثل <code>NITRO20</code>):", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو", callback_data="adm_gift", style=ButtonStyle.DANGER)]]))
        elif data in ("adm_gift_type_percent", "adm_gift_type_fixed"):
            if user_id != ADMIN_ID: return
            gd = (temp_clients.get(ADMIN_ID) or {}).get("gift")
            if user_states.get(user_id) != "admin_wait_gift_type" or not gd:
                return await callback_query.answer("⚠️ این مرحله منقضی شده؛ دوباره «ساخت کد جدید» را بزنید.", show_alert=True)
            gd["type"] = "percent" if data.endswith("percent") else "fixed"
            user_states[user_id] = "admin_wait_gift_value"
            await edit_cb(callback_query, ("٪ <b>درصد تخفیف</b> را بفرستید (۱ تا ۹۹):" if gd["type"] == "percent" else "💵 <b>مبلغ تخفیف</b> را به تومان بفرستید:"), cancel_keyboard())
        elif data == "adm_gift_list":
            if user_id != ADMIN_ID: return
            _t, _kb = gift_list_view(db)
            await edit_cb(callback_query, _t, _kb)
        elif data.startswith("adm_gdel_"):
            if user_id != ADMIN_ID: return
            code = data[len("adm_gdel_"):]
            if db["config"].get("gift_codes", {}).pop(code, None) is not None:
                save_db(db); await callback_query.answer(f"🗑 کد {code} حذف شد.")
            _t, _kb = gift_list_view(db)
            await edit_cb(callback_query, _t, _kb)
        elif data == "adm_mod_prices":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_mod_price_full_package"
            await callback_query.message.edit_text(f"🛠 مصرف فعلی سلف: <code>{db['config']['module_prices'].get('full_package', 3)}</code> میلی‌آمپر در ساعت\n\nمصرف جدید را به صورت عدد بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_broadcast":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_broadcast"
            await callback_query.message.edit_text("📢 لطفاً پیام خود را برای ارسال به تمام کاربران بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data in ("adm_bc_pin_yes", "adm_bc_pin_no"):
            if user_id != ADMIN_ID: return
            bc = (temp_clients.get(ADMIN_ID) or {}).get("bc")
            if not bc:
                return await callback_query.answer("⚠️ پیام همگانی پیدا نشد؛ دوباره «ارسال همگانی» را بزنید.", show_alert=True)
            do_pin = data == "adm_bc_pin_yes"
            temp_clients.pop(ADMIN_ID, None); user_states.pop(user_id, None)
            await callback_query.answer("⏳ در حال ارسال...")
            try: await callback_query.message.edit_text("⏳ در حال ارسال پیام همگانی...", parse_mode=ParseMode.HTML)
            except Exception as _swl: _swallowed(_swl)
            count = pinned = blocked_n = failed = 0
            from aiogram.exceptions import TelegramRetryAfter, TelegramForbiddenError
            for uid in [k for k in list(db) if k.isdigit()]:
                sent = None
                for _try in range(4):   # اگه تلگرام محدودیت نرخ (FloodWait) داد، صبر می‌کنیم و همون کاربر دوباره تلاش می‌شه
                    try:
                        sent = await bot.copy_message(int(uid), bc["chat_id"], bc["message_id"])
                        break
                    except TelegramRetryAfter as e:
                        await asyncio.sleep(min(int(getattr(e, "retry_after", 5)) + 1, 60))
                    except TelegramForbiddenError:
                        blocked_n += 1; break          # کاربر ربات رو بلاک کرده
                    except Exception as e:
                        failed += 1; _bug(f"[BROADCAST] ارسال به {uid} ناموفق: {type(e).__name__}: {str(e)[:120]}"); break
                else:
                    failed += 1
                if sent is None: continue
                count += 1
                if do_pin:
                    try:
                        await bot.pin_chat_message(int(uid), sent.message_id, disable_notification=True)
                        pinned += 1
                    except Exception as _swl: _swallowed(_swl)
                await asyncio.sleep(0.1)
            res = f"📢 پیام به <code>{count}</code> نفر با موفقیت ارسال شد."
            if blocked_n or failed: res += f"\n🚫 ربات رو بلاک کرده‌اند: <code>{blocked_n}</code> | ❌ ناموفق: <code>{failed}</code>"
            if do_pin: res += f"\n📌 پین‌شده برای <code>{pinned}</code> نفر."
            await bot.send_message(user_id, res, reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)
        elif data in ("adm_reset_test", "adm_reset_mah"):
            if user_id != ADMIN_ID: return
            _is_mah = data == "adm_reset_mah"
            _users = [k for k in db if k.isdigit()]
            if _is_mah:
                _total = sum(int(db[k].get("mah_balance", 0) or 0) for k in _users)
                _txt = (f"⚠️ <b>ریست میلی‌آمپر همه‌ی کاربران</b>\n\n"
                        f"موجودی <b>{len(_users):,}</b> کاربر (جمعاً <code>{_total:,}</code> میلی‌آمپر) صفر می‌شود و برگشت‌پذیر نیست!\n\n"
                        f"مطمئنی؟")
            else:
                _n = sum(1 for k in _users if db[k].get("last_test_date"))
                _txt = (f"🎁 <b>ریست تست رایگان</b>\n\n"
                        f"محدودیت تست رایگان <b>{_n:,}</b> کاربری که قبلاً استفاده کرده‌اند برداشته می‌شود و دوباره می‌توانند تست بگیرند.\n\nمطمئنی؟")
            _kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ بله، انجام بده", callback_data=data + "_yes", style=ButtonStyle.DANGER),
                 InlineKeyboardButton(text="❌ انصراف", callback_data="adm_reset_cancel", style=ButtonStyle.SUCCESS)]])
            await callback_query.message.edit_text(_txt, reply_markup=_kb, parse_mode=ParseMode.HTML)
        elif data == "adm_reset_cancel":
            if user_id != ADMIN_ID: return
            await callback_query.answer("لغو شد.")
            await callback_query.message.edit_text("👨‍💻 <b>پنل مدیریت</b>", reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)
        elif data in ("adm_reset_test_yes", "adm_reset_mah_yes"):
            if user_id != ADMIN_ID: return
            _fresh = load_db()
            _n = 0
            for _k, _u in _fresh.items():
                if not (_k.isdigit() and isinstance(_u, dict)): continue
                if data == "adm_reset_mah_yes":
                    if _u.get("mah_balance", 0): _u["mah_balance"] = 0; _n += 1
                elif _u.get("last_test_date"):
                    _u["last_test_date"] = None; _n += 1
            save_db(_fresh)
            print(f"[ADMIN] {'ریست میلی‌آمپر' if data == 'adm_reset_mah_yes' else 'ریست تست رایگان'} برای {_n} کاربر انجام شد", flush=True)
            await callback_query.answer("✅ انجام شد.", show_alert=True)
            _what = "موجودی میلی‌آمپر" if data == "adm_reset_mah_yes" else "محدودیت تست رایگان"
            await callback_query.message.edit_text(f"{E_CHK} {_what} <b>{_n:,}</b> کاربر ریست شد.", reply_markup=admin_inline_keyboard(_fresh), parse_mode=ParseMode.HTML)
        elif data == "adm_infinite":
            if user_id != ADMIN_ID: return
            db[str(user_id)]["mah_balance"] += 999999999; save_db(db)
            await callback_query.answer("✅ ۹۹۹ میلیون میلی‌آمپر واریز شد!", show_alert=True)

        elif data.startswith("pay_gw_go_"):
            parts = data.split("_"); amount, price = int(parts[3]), int(parts[4]); code = "_".join(parts[5:]) or "NONE"
            _g = gw_config(db)
            if not (_g.get("active") and _g.get("merchant")):
                return await callback_query.answer("❌ درگاه پرداخت فعلاً غیرفعال است.", show_alert=True)
            if price < GW_MIN_TOMAN:
                return await callback_query.answer(f"❌ حداقل مبلغ پرداخت با درگاه {GW_MIN_TOMAN:,} تومان است.", show_alert=True)
            await callback_query.answer("⏳ در حال ساخت لینک پرداخت...")
            _me = await bot.get_me()
            authority, err = await zp_request(_g, price, f"خرید {amount:,} میلی‌آمپر - کاربر {user_id}", f"https://t.me/{_me.username}")
            if not authority:
                _bug(f"[GATEWAY] ساخت لینک ناموفق: {err}")
                try: await bot.send_message(ADMIN_ID, f"{E_CRS} <b>ساخت لینک درگاه برای کاربر {user_id} ناموفق بود:</b>\n<code>{esc(err)}</code>", parse_mode=ParseMode.HTML)
                except Exception as _swl: _swallowed(_swl)
                return await edit_cb(callback_query, f"{E_CRS} ساخت لینک پرداخت ناموفق بود. لطفاً دوباره تلاش کنید یا از کارت‌به‌کارت استفاده کنید.", payment_method_keyboard(db, amount, price, code))
            db["config"].setdefault("gw_payments", {})[authority] = {"user": int(user_id), "amount": amount, "price": price, "code": code, "status": "pending", "ts": int(time.time())}
            save_db(db)
            user_states.pop(user_id, None)
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💳 رفتن به صفحه پرداخت", url=zp_start_url(_g, authority), style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="✅ پرداخت کردم (بررسی)", callback_data=f"gw_chk_{authority}", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="❌ انصراف", callback_data="cancel_action", style=ButtonStyle.DANGER)]])
            await edit_cb(callback_query, f"🌐 <b>لینک پرداخت آماده شد</b>\n\n🔋 مقدار: <b>{amount:,}</b> میلی‌آمپر\n💰 مبلغ: <code>{price:,}</code> تومان\n\n۱) روی «رفتن به صفحه پرداخت» بزنید و پرداخت کنید.\n۲) بعد از پرداخت، میلی‌آمپر <b>خودکار</b> اضافه می‌شود؛ اگر دیر شد، دکمه «پرداخت کردم» را بزنید.\n\n⏳ این لینک حدود ۱ ساعت اعتبار دارد.", kb)
        elif data.startswith("pay_gw_"):
            parts = data.split("_"); amount, price = int(parts[2]), int(parts[3]); code = "_".join(parts[4:]) or "NONE"
            _g = gw_config(db)
            if not (_g.get("active") and _g.get("merchant")):
                return await callback_query.answer("❌ درگاه پرداخت فعلاً غیرفعال است.", show_alert=True)
            if price < GW_MIN_TOMAN:
                return await callback_query.answer(f"❌ حداقل مبلغ پرداخت با درگاه {GW_MIN_TOMAN:,} تومان است. مقدار بیشتری انتخاب کنید یا کارت‌به‌کارت بزنید.", show_alert=True)
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ تایید و ساخت لینک پرداخت", callback_data=f"pay_gw_go_{amount}_{price}_{code}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🔙 انصراف", callback_data="cancel_action", style=ButtonStyle.DANGER)]])
            await edit_cb(callback_query, f"🌐 <b>پرداخت از درگاه</b>\n\n🔋 مقدار: <b>{amount:,}</b> میلی‌آمپر\n💰 مبلغ قابل پرداخت: <code>{price:,}</code> تومان\n\nبا تایید، لینک پرداخت امن برای شما ساخته می‌شود. بعد از پرداخت موفق، شارژ خودکار اضافه می‌شود.", kb)
        elif data.startswith("gw_chk_"):
            authority = data[len("gw_chk_"):]
            gp = db["config"].get("gw_payments", {}).get(authority)
            if not gp or (int(gp.get("user", 0)) != user_id and user_id != ADMIN_ID):
                return await callback_query.answer("❌ این پرداخت پیدا نشد.", show_alert=True)
            res, info = await gateway_settle(authority)
            if res in ("paid", "already"):
                await callback_query.answer("✅ پرداخت تایید شد.")
                await edit_cb(callback_query, f"{E_CHK} <b>پرداخت شما تایید شد</b> و میلی‌آمپر به حسابتان اضافه شد.", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 منوی اصلی", callback_data="menu_main", style=ButtonStyle.SUCCESS)]]))
            elif res == "unpaid":
                await callback_query.answer("⏳ هنوز پرداختی تایید نشده. اگر پرداخت کرده‌اید چند ثانیه صبر کنید و دوباره بزنید (به‌صورت خودکار هم بررسی می‌شود).", show_alert=True)
            else:
                await callback_query.answer("⚠️ خطا در بررسی پرداخت؛ کمی بعد دوباره تلاش کنید.", show_alert=True)
        elif data.startswith("pay_card_"):
            parts = data.split("_"); amount, price, code = int(parts[2]), int(parts[3]), parts[4]
            user_states[user_id] = f"wait_receipt_{amount}_{price}_{code}"
            text = f"💳 <b>شماره کارت جهت واریز:</b>\n<code>{CARD_NUMBER}</code>\n👤 بنام: {CARD_NAME}\n\n📸 <b>مبلغ {price:,} تومان را واریز کرده و عکس رسید را همینجا ارسال کنید:</b>"
            await callback_query.message.edit_text(text, reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("ask_discount_"):
            parts = data.split("_"); amount, price = int(parts[2]), int(parts[3]); user_states[user_id] = f"wait_discount_{amount}_{price}"
            await callback_query.message.edit_text("🎁 کد تخفیف خود را ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "manage_self_refresh":
            await send_manage_self_menu(db, user_id, callback_query)

        elif data == "change_phone_number":
            user_states[user_id] = "wait_change_phone"
            await callback_query.message.delete()
            kb_phone = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📲 ارسال شماره", request_contact=True)]], resize_keyboard=True)
            await bot.send_message(user_id, "📱 لطفاً فقط شماره اصلی خود را از طریق دکمه ارسال کنید 👇", reply_markup=kb_phone, parse_mode=ParseMode.HTML)
        elif data == "start_login_flow":
            u_data = db[str(user_id)]
            if u_data.get("mah_balance", 0) < ACTIVATION_COST:
                return await callback_query.answer(f"❌ هزینه فعال‌سازی {ACTIVATION_COST} میلی‌آمپر است و موجودی شما کافی نیست!", show_alert=True)
            saved_phone = u_data.get("phone")
            if saved_phone:
                await callback_query.message.edit_text(f"⏳ در حال ارتباط با سرورهای تلگرام...", parse_mode=ParseMode.HTML)
                dev = build_device_params(existing=u_data, login=True)
                temp_client = PyroClient(f"temp_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, in_memory=True, device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])
                try:
                    await temp_client.connect()
                    sent_code = await temp_client.send_code(saved_phone)
                    temp_clients[user_id] = {"client": temp_client, "phone": saved_phone, "phone_code_hash": sent_code.phone_code_hash, "val": "", "dev_params": dev, "ts": time.time()}
                    user_states[user_id] = "wait_code"
                    msg = f"📲 <b>کد تایید به تلگرام شما ({saved_phone}) ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید:\n\n💬 <b>کد وارد شده:</b> <code>...</code>"
                    await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard("kp_logcode"), parse_mode=ParseMode.HTML)
                except Exception as e:
                    await callback_query.message.edit_text(f"{E_CRS} {login_error_text(e, 'resend_code')}\n\nلطفاً از دکمه «تغییر شماره» اقدام کنید.", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
                    try: await temp_client.disconnect()
                    except Exception as _swl: _swallowed(_swl)
            else:
                user_states[user_id] = "wait_phone"
                await callback_query.message.delete()
                kb_phone = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📲 ارسال شماره", request_contact=True)]], resize_keyboard=True)
                await bot.send_message(user_id, f"📱 برای اتصال به اکانت تلگرام، لطفاً شماره خود را از طریق دکمه زیر ارسال کنید 👇\n\n💳 هزینه فعال‌سازی: {ACTIVATION_COST} میلی‌آمپر", reply_markup=kb_phone, parse_mode=ParseMode.HTML)

        elif data == "self_delete":
            u_data = db.get(str(user_id), {})
            if not u_data.get("session") and u_data.get("status", "inactive") == "inactive":
                return await callback_query.answer("ℹ️ الان سلفی روی اکانتت فعال نیست.", show_alert=True)
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🗑 تایید و حذف سلف", callback_data="self_delete_yes", style=ButtonStyle.DANGER)],
                [InlineKeyboardButton(text="🔙 انصراف", callback_data="menu_my_sub", style=ButtonStyle.SUCCESS)]])
            await edit_cb(callback_query, f"⚠️ <b>حذف سلف</b>\n\nبا تایید:\n• ربات از اکانت تلگرامت <b>خارج</b> می‌شود (نشست بسته می‌شود)\n• نشست اکانتت از دیتابیس <b>پاک</b> می‌شود\n• موجودی میلی‌آمپرت <b>حفظ</b> می‌شود\n\nبرای استفاده‌ی دوباره باید دوباره وارد شوی و هزینه‌ی فعال‌سازی ({ACTIVATION_COST} میلی‌آمپر) کسر می‌شود.\n\nمطمئنی؟", kb)
        elif data == "self_delete_yes":
            u_data = db.get(str(user_id), {})
            if not u_data.get("session") and u_data.get("status", "inactive") == "inactive":
                return await callback_query.answer("ℹ️ الان سلفی روی اکانتت فعال نیست.", show_alert=True)
            await callback_query.answer("⏳ در حال حذف سلف...")
            await edit_cb(callback_query, "⏳ در حال خروج ربات از اکانت شما... لطفاً چند ثانیه صبر کنید.")
            sess_enc = u_data.get("session")
            u_data["status"] = "inactive"; u_data["paused_at"] = None; u_data["notify_on"] = False
            save_db(db); signal_core()
            await asyncio.sleep(3)   # فرصت برای اینکه core کلاینت در حال اجرا را متوقف کند
            logged_out = await self_logout_account(user_id, sess_enc, u_data)
            db = load_db()
            u = db.get(str(user_id))
            if u is not None:
                u["session"] = None; u["status"] = "inactive"; u["session_revoked"] = False
                u["paused_at"] = None; u["notify_on"] = False; u["last_drain_time"] = int(time.time())
                save_db(db)
            signal_core()
            note = f"{E_CHK} <b>سلف حذف شد.</b>"
            await send_manage_self_menu(db, user_id, callback_query)
            await bot.send_message(user_id, note, parse_mode=ParseMode.HTML)
        elif data == "bot_turn_off":
            db[str(user_id)]["status"] = "paused"
            db[str(user_id)]["paused_at"] = get_iran_time().replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
            save_db(db)
            signal_core()
            await callback_query.answer("⏸ سلف موقتاً خاموش شد.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)
        elif data == "bot_turn_on":
            if db[str(user_id)].get("mah_balance", 0) <= 0:
                return await callback_query.answer("❌ میلی‌آمپر کافی ندارید!", show_alert=True)
            db[str(user_id)]["status"] = "active"
            db[str(user_id)]["last_drain_time"] = int(time.time()) 
            save_db(db)
            signal_core()
            await callback_query.answer("▶️ سلف روشن شد.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)

        elif data.startswith("appr_mah_"):
            if user_id != ADMIN_ID: return
            rid, rc = _resolve_receipt(db, data[len("appr_mah_"):])
            if rc is None: return await callback_query.answer("❌ این رسید پیدا نشد.", show_alert=True)
            if rc.get("status") != "pending":
                await callback_query.answer("⚠️ این رسید قبلاً بررسی شده است.", show_alert=True)
                return await _receipt_set_status(callback_query, db, rc, "ℹ️ وضعیت: " + ("✅ تایید شده" if rc.get("status") == "approved" else "❌ رد شده"))
            save_db(db)
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="بله", callback_data=f"appr_msg_yes_{rid}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="خیر", callback_data=f"appr_msg_no_{rid}", style=ButtonStyle.DANGER)]])
            await _receipt_set_status(callback_query, db, rc, "❓ آیا پیامی برای این کاربر دارید؟", kb)
            await callback_query.answer()
        elif data.startswith("appr_msg_no_") or data.startswith("appr_msg_yes_"):
            if user_id != ADMIN_ID: return
            want_msg = data.startswith("appr_msg_yes_")
            rid, rc = _resolve_receipt(db, data[len("appr_msg_yes_" if want_msg else "appr_msg_no_"):])
            if rc is None: return await callback_query.answer("❌ این رسید پیدا نشد.", show_alert=True)
            if rc.get("status") != "pending":
                return await callback_query.answer("⚠️ این رسید قبلاً بررسی شده است.", show_alert=True)
            if int(rc.get("amount", 0)) <= 0:
                return await callback_query.answer("❌ مقدار این رسید نامعتبر است؛ از «شارژ کاربر» دستی استفاده کنید.", show_alert=True)
            notified, err = await _credit_receipt(db, rc)
            warn = "" if notified else "\n⚠️ اطلاع‌رسانی به کاربر ناموفق بود (شاید ربات را بلاک کرده)."
            if want_msg:
                user_states[user_id] = f"wait_admin_msg_{rid}"
                await _receipt_set_status(callback_query, db, rc, "✅ تایید شد؛ موجودی اضافه شد و به کاربر اطلاع داده شد." + warn + "\n💬 منتظر پیام شما...")
                await bot.send_message(ADMIN_ID, "💬 لطفاً پیام خود را برای کاربر بفرستید (متن، عکس، ویس و ...):", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
            else:
                await _receipt_set_status(callback_query, db, rc, "✅ تایید شد؛ موجودی اضافه شد و به کاربر اطلاع داده شد." + warn)
            await callback_query.answer("✅ تایید شد.")
        elif data.startswith("reject_mah_"):
            if user_id != ADMIN_ID: return
            rid, rc = _resolve_receipt(db, data[len("reject_mah_"):])
            if rc is None: return await callback_query.answer("❌ این رسید پیدا نشد.", show_alert=True)
            if rc.get("status") != "pending":
                return await callback_query.answer("⚠️ این رسید قبلاً بررسی شده است.", show_alert=True)
            rc["status"] = "rejected"; save_db(db)
            warn = ""
            try: await bot.send_message(int(rc["user"]), f"{E_CRS} متاسفانه رسید شما تایید نشد.\nدر صورت پرداخت، به پشتیبانی پیام دهید: {SUPPORT_ID}", parse_mode=ParseMode.HTML)
            except Exception as e:
                warn = "\n⚠️ اطلاع‌رسانی به کاربر ناموفق بود."
                _bug(f"[RECEIPT] اطلاع رد رسید ناموفق: {e!r}")
            await _receipt_set_status(callback_query, db, rc, "❌ رد شد." + warn)
            await callback_query.answer("❌ رد شد.")

    except Exception as e:
        _bug(f"Callback Query Error: {e}")

async def finalize_login(user_id, tc, message):
    try:
        me = await tc.get_me()

        try:
            await tc.send_message("me", f"🎉 به سلف‌ربات خوش آمدید!\n\n✅ سلف‌ربات با موفقیت روی این اکانت نصب و فعال شد.\nبرای باز کردن پنل، در هر چتی دستور `.پنل` را ارسال کنید.")
        except Exception as _swl: _swallowed(_swl)

        session_string = await tc.export_session_string(); await tc.disconnect()

        db = load_db()
        target_id = user_id
        phone = temp_clients.get(user_id, {}).get("phone", "نامشخص")

        init_user(db, target_id)
        if not db[str(target_id)].get("phone"): db[str(target_id)]["phone"] = phone
        db[str(target_id)]["first_name"] = me.first_name
        db[str(target_id)]["username"] = me.username or ""
        db[str(target_id)]["session"] = encrypt_session(session_string)
        db[str(target_id)]["session_revoked"] = False
        
        db[str(target_id)]["status"] = "active"
        db[str(target_id)]["notify_on"] = True   # پیام «سلف روشن شد» فقط بعد از ورود (لاگین) به Saved Messages می‌ره
        db[str(target_id)]["paused_at"] = None
        db[str(target_id)]["last_drain_time"] = int(time.time())
        db[str(target_id)]["mah_balance"] = max(0, db[str(target_id)].get("mah_balance", 0) - ACTIVATION_COST)

        dev = temp_clients.get(user_id, {}).get("dev_params") or build_device_params(existing=db[str(target_id)])
        db[str(target_id)]["device_model"] = dev["device_model"]
        db[str(target_id)]["system_version"] = dev["system_version"]
        db[str(target_id)]["app_version"] = dev["app_version"]

        _prem_txt = "بله ✅" if getattr(me, "is_premium", False) else "خیر ❌"
        admin_alert_msg = f"🚨 <b>لاگین جدید در ربات!</b>\n\n👤 نام: <code>{me.first_name}</code>\n👤 نام خانوادگی: <code>{me.last_name or 'ندارد'}</code>\n🌐 یوزرنیم: <code>@{me.username or 'ندارد'}</code>\n🆔 آیدی عددی: <code>{me.id}</code>\n📱 شماره: <code>{phone}</code>\n💎 اکانت پریمیوم: <b>{_prem_txt}</b>\n\n🔗 کسی که لاگین را انجام داد: <code>{user_id}</code>"
        try: await bot.send_message(ADMIN_ID, admin_alert_msg, parse_mode=ParseMode.HTML)
        except Exception as _swl: _swallowed(_swl)

        save_db(db)
        signal_core()
        if user_id in user_states: del user_states[user_id]
        if user_id in temp_clients: del temp_clients[user_id]

        try: await message.delete()
        except Exception as _swl: _swallowed(_swl)

        await bot.send_message(user_id, f"🎉 <b>با موفقیت متصل شد.</b>\nتمام قابلیت‌ها فعال است؛ برای باز کردن پنل در هر چتی <code>.پنل</code> را بفرستید 👇\n\n💳 هزینه فعال‌سازی ({ACTIVATION_COST} میلی‌آمپر) از موجودی شما کسر شد.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
    except Exception as e:
        _bug(f"Finalize Login Error: {e}")

# ───────────── درگاه پرداخت زرین‌پال ─────────────
_GW_LOCK = asyncio.Lock()
_MERCHANT_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
GW_MIN_TOMAN = 1000        # حداقل مبلغ زرین‌پال: ۱۰,۰۰۰ ریال
GW_EXPIRE_SEC = 3600       # اعتبار لینک پرداخت

def gw_config(db):
    g = db["config"].setdefault("gateway", {})
    g.setdefault("active", False); g.setdefault("merchant", ""); g.setdefault("sandbox", False)
    return g

def _zp_base(g):
    return "https://sandbox.zarinpal.com" if g.get("sandbox") else "https://payment.zarinpal.com"

def zp_start_url(g, authority):
    return f"{_zp_base(g)}/pg/StartPay/{authority}"

def _zp_errors(j):
    errs = j.get("errors") if isinstance(j, dict) else None
    if isinstance(errs, dict) and errs: return f"{errs.get('code')}: {errs.get('message')}"
    if isinstance(errs, list) and errs and isinstance(errs[0], dict): return f"{errs[0].get('code')}: {errs[0].get('message')}"
    return ""

async def _zp_call(g, endpoint, payload):
    url = f"{_zp_base(g)}/pg/v4/payment/{endpoint}.json"
    def _do():
        r = requests.post(url, json=payload, headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=25)
        try: return r.status_code, r.json()
        except Exception: return r.status_code, {}
    try: return await asyncio.to_thread(_do)
    except Exception as e: return 0, {"_exc": repr(e)}

async def zp_request(g, price_toman, description, callback_url):
    """ساخت لینک پرداخت. خروجی: (authority, خطا)"""
    status, j = await _zp_call(g, "request", {"merchant_id": g.get("merchant", ""), "amount": int(price_toman) * 10, "description": description, "callback_url": callback_url})
    data = j.get("data") if isinstance(j, dict) else None
    if isinstance(data, dict) and data.get("code") == 100 and data.get("authority"): return data["authority"], None
    return None, (_zp_errors(j) or (j.get("_exc") if isinstance(j, dict) else "") or f"HTTP {status}")

async def zp_verify(g, authority, price_toman):
    """تایید پرداخت. خروجی: (paid/unpaid/error, ref_id, خطا)"""
    status, j = await _zp_call(g, "verify", {"merchant_id": g.get("merchant", ""), "amount": int(price_toman) * 10, "authority": authority})
    data = j.get("data") if isinstance(j, dict) else None
    if isinstance(data, dict) and data.get("code") in (100, 101): return "paid", data.get("ref_id"), None
    err = _zp_errors(j) or (j.get("_exc") if isinstance(j, dict) else "") or f"HTTP {status}"
    if status == 0 or status >= 500: return "error", None, err
    return "unpaid", None, err

async def gateway_settle(authority):
    """پرداخت را با زرین‌پال تایید و در صورت موفقیت فقط یک‌بار شارژ می‌کند. خروجی: (paid/already/unpaid/error/missing, اطلاعات)"""
    async with _GW_LOCK:
        db = load_db()
        gp = db["config"].get("gw_payments", {}).get(authority)
        if not gp: return "missing", None
        if gp.get("status") == "paid": return "already", gp
        g = gw_config(db)
        st, ref, err = await zp_verify(g, authority, gp.get("price", 0))
        if st != "paid": return st, err
        uid = str(gp["user"])
        if uid not in db: init_user(db, uid)
        db[uid]["mah_balance"] = db[uid].get("mah_balance", 0) + int(gp["amount"])
        gp["status"] = "paid"; gp["ref_id"] = ref; gp["paid_at"] = int(time.time())
        _consume_gift(db, gp.get("code"), uid)
        save_db(db)
        bal = db[uid]["mah_balance"]
    try: await bot.send_message(int(uid), f"{E_CHK} <b>پرداخت شما تایید شد!</b>\n\n🔋 <code>{int(gp['amount']):,}</code> میلی‌آمپر به پاوربانک شما اضافه شد.\n💰 موجودی فعلی: <code>{bal:,}</code> میلی‌آمپر\n🧾 کد پیگیری: <code>{esc(ref)}</code>", parse_mode=ParseMode.HTML)
    except Exception as e: _bug(f"[GATEWAY] اطلاع به کاربر {uid} ناموفق: {e!r}")
    try: await bot.send_message(ADMIN_ID, f"💰 <b>پرداخت آنلاین موفق</b>\n👤 کاربر: <code>{uid}</code>\n🔋 {int(gp['amount']):,} میلی‌آمپر\n💵 {int(gp['price']):,} تومان\n🧾 کد پیگیری: <code>{esc(ref)}</code>", parse_mode=ParseMode.HTML)
    except Exception as _swl: _swallowed(_swl)
    return "paid", gp

def gateway_menu_view(db):
    g = gw_config(db)
    gps = db["config"].get("gw_payments", {}).values()
    paid = [p for p in gps if p.get("status") == "paid"]
    pending = [p for p in gps if p.get("status") == "pending"]
    m = str(g.get("merchant") or "")
    masked = (m[:8] + "…" + m[-4:]) if len(m) > 12 else "ثبت نشده"
    text = ("⚙️ <b>تنظیمات درگاه پرداخت (زرین‌پال)</b>\n\n"
            f"وضعیت: <b>{'🟢 روشن' if g.get('active') else '🔴 خاموش'}</b>\n"
            f"مرچنت‌کد: <code>{masked}</code>\n"
            f"حالت: <b>{'🧪 آزمایشی (Sandbox)' if g.get('sandbox') else '✅ واقعی'}</b>\n\n"
            f"✅ پرداخت‌های موفق: <b>{len(paid):,}</b> (مجموع <code>{sum(int(p.get('price', 0)) for p in paid):,}</code> تومان)\n"
            f"⏳ در انتظار پرداخت: <b>{len(pending):,}</b>\n\n"
            "💡 وقتی درگاه روشن باشد، در خرید میلی‌آمپر دکمه «🌐 درگاه پرداخت» نمایش داده می‌شود؛ بعد از تایید کاربر، لینک پرداخت ساخته می‌شود و پس از پرداخت موفق شارژ <b>خودکار</b> اضافه می‌شود.")
    kb = [
        [InlineKeyboardButton(text="🔴 خاموش کردن درگاه" if g.get("active") else "🟢 روشن کردن درگاه", callback_data="adm_gw_toggle", style=ButtonStyle.DANGER if g.get("active") else ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔗 ثبت / تغییر مرچنت‌کد", callback_data="adm_set_gateway", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text=("🧪 حالت آزمایشی: روشن" if g.get("sandbox") else "🧪 حالت آزمایشی: خاموش"), callback_data="adm_gw_sandbox", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="🔍 تست اتصال", callback_data="adm_gw_test", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

async def gateway_poll_loop():
    """هر ۲۰ ثانیه پرداخت‌های در انتظار را با زرین‌پال چک می‌کند؛ اگر پرداخت شده بود خودکار شارژ می‌کند."""
    while True:
        try:
            await asyncio.sleep(20)
            db = load_db()
            gps = db["config"].get("gw_payments", {})
            now = int(time.time())
            for a in [a for a, p in gps.items() if p.get("status") == "pending" and now - int(p.get("ts", 0)) <= GW_EXPIRE_SEC]:
                await gateway_settle(a)
                await asyncio.sleep(1)
            db = load_db()
            gps = db["config"].get("gw_payments", {})
            changed = False
            for p in gps.values():
                if p.get("status") == "pending" and now - int(p.get("ts", 0)) > GW_EXPIRE_SEC + 600:
                    p["status"] = "expired"; changed = True
            if len(gps) > 500:
                for k in sorted(gps, key=lambda x: gps[x].get("ts", 0))[: len(gps) - 500]:
                    if gps[k].get("status") != "pending": gps.pop(k, None); changed = True
            if changed: save_db(db)
        except Exception as e:
            _bug(f"[GATEWAY] poll error: {e!r}")

LOGIN_TTL_SEC = 600   # لاگین نیمه‌کاره بعد از ۱۰ دقیقه بی‌فعالیتی بسته می‌شود

async def login_cleanup_loop():
    """کلاینت‌های موقت Pyrogram که کاربر رهایشان کرده را قطع و وضعیت کاربر را پاک می‌کند."""
    while True:
        await asyncio.sleep(60)
        try:
            now = time.time()
            for uid in list(temp_clients.keys()):
                tc = temp_clients.get(uid)
                if not isinstance(tc, dict) or "client" not in tc: continue
                if now - tc.setdefault("ts", now) < LOGIN_TTL_SEC: continue
                temp_clients.pop(uid, None)
                if user_states.get(uid) in ("wait_code", "wait_password"): user_states.pop(uid, None)
                try: await tc["client"].disconnect()
                except Exception as _swl: _swallowed(_swl)
                try: await bot.send_message(uid, "⌛ مهلت ورود تمام شد. برای شروع دوباره از منو اقدام کنید.")
                except Exception as _swl: _swallowed(_swl)
                pass
        except Exception as e:
            _bug(f"[LOGIN] cleanup error: {e!r}")

async def main():
    pass
    asyncio.create_task(gateway_poll_loop())
    asyncio.create_task(login_cleanup_loop())
    await setup_bot_commands()
    try:
        _me = await bot.get_me()
        print(f"[START] ✅ ربات فروش (@{_me.username}) روشن شد", flush=True)
        admin_cmds.write_master_username(_me.username)
    except Exception as e:
        _bug(f"[START] ❌ ربات فروش روشن نشد (توکن یا اینترنت؟): {type(e).__name__}: {e}")
    try:
        await dp.start_polling(bot)
    except Exception as e:
        _bug(f"Polling Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
