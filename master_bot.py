import asyncio
import io
import re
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

from pyrogram import Client as PyroClient
from pyrogram.errors import SessionPasswordNeeded

API_ID = 34706012          
API_HASH = "3e389891943c1306d5fc9d5204d4f91d"   
BOT_TOKEN = "8504011709:AAGZ6Md553istH5ykWWPH8ESZgh0hcV7V4k"
ADMIN_ID = 2025464333
SUPPORT_ID = "@Im_Iliiya"
CHANNEL_ID = "https://t.me/Im_Iliiya"

CARD_NUMBER = "6037990000000000"
CARD_NAME = "نام شما"

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

DEFAULT_APP_VERSION = "1.0.0"

_REAL_DEVICES = [
    "Samsung Galaxy S23 Ultra", "Samsung Galaxy S22", "Samsung Galaxy A54",
    "Samsung Galaxy S21 FE", "Xiaomi 13 Pro", "Xiaomi Redmi Note 12",
    "Xiaomi 12T", "Google Pixel 7", "Google Pixel 8 Pro", "OnePlus 11",
    "OnePlus 10 Pro", "Realme GT 2", "Oppo Reno 8", "Vivo X90", "Poco F5",
]

# --- ایموجی‌های پریمیوم شما ---
E_CHK = '<tg-emoji emoji-id="5769266243995442483">✅</tg-emoji>'
E_LGH = '<tg-emoji emoji-id="5769268125191119580">⚡️</tg-emoji>'
E_DIA = '<tg-emoji emoji-id="5987584327913839597">💎</tg-emoji>'
E_CRS = '<tg-emoji emoji-id="5854955578899568882">❌</tg-emoji>'
E_WAL = '<tg-emoji emoji-id="5316979275461573049">👛</tg-emoji>'
# ------------------------------

def _random_device_name():
    return random.choice(_REAL_DEVICES)

def build_device_params(brand=None, existing=None):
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

REPO_ID = "SnowBig/SellerDB"
HF_TOKEN = os.environ.get("HF_TOKEN")

user_states = {}
temp_clients = {}

def get_iran_time(): return datetime.now(IRAN_TZ)

from db_store import load_db, save_db, pull_from_hf, encrypt_session, signal_core  # دیتابیس فایل‌های مجزا (data/users/*.json) با ذخیره‌ی diff/merge

_db = load_db()
if "config" not in _db: _db["config"] = {}
_db["config"]["is_active"] = _db["config"].get("is_active", True)
_db["config"]["price_per_mah"] = 20  # 🆕 با مصرف ۳ میلی‌آمپر در ساعت، ماهانه = 43,200 تومان (رند و بین ۳۵ تا ۴۵ هزار تومان)
_db["config"]["gift_codes"] = _db["config"].get("gift_codes", {})
_db["config"]["fjoin_active"] = _db["config"].get("fjoin_active", False)
_db["config"]["fjoin"] = _db["config"].get("fjoin", [])
_db["config"]["gateway"] = _db["config"].get("gateway", {"active": False, "merchant": ""})
_db["config"].pop("discount_reseller_codes", None)
_db.pop("reseller_market", None)

_db["config"]["module_prices"] = {
    "full_package": 3, "p_clock": 5, "p_guard": 3, "p_ai": 3, "p_tabchi": 3,
    "p_dl": 2, "p_music": 2, "p_v2ray": 2, "p_translate": 2, "p_forcejoin": 2,
    "p_locks": 2, "p_tag": 2, "p_purge": 2, "p_comment": 2, "p_cheat": 1,
    "p_action": 1, "p_textmode": 1, "p_monshi": 1, "p_filter": 1, "p_autoreply": 1,
    "p_react": 1, "p_spam": 1, "p_mute": 1, "p_tts": 1, "p_stt": 1, "p_crypto": 1,
    "p_readall": 1, "p_qr": 1, "p_profile": 1, "p_logo": 1, "p_anim": 1,
    "p_schedule": 2, "p_screen": 1, "p_ping": 0, "p_info": 0
}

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
            "active_modules": [], "has_full_package": True,
            "join_date": jdatetime.datetime.fromgregorian(datetime=get_iran_time()).strftime("%Y/%m/%d - %H:%M"),
            "last_test_date": None, "paused_at": None, "phone": None,
            "first_name": first_name, "username": username,
            "invited_by": None, "fjoin_passed": False
        }

async def check_fjoin_status(user_id, db):
    if not db["config"].get("fjoin_active", False) or not db["config"].get("fjoin"): return True, None
    kb = []
    all_joined = True
    for ch in db["config"]["fjoin"]:
        try:
            cid = ch["id"]
            if not str(cid).startswith("-100") and not str(cid).startswith("@"): cid = f"-100{cid}"
            member = await bot.get_chat_member(cid, user_id)
            if member.status.value in ['left', 'kicked', 'banned']: raise Exception
            kb.append([InlineKeyboardButton(text=f"✅ {ch['name']}", url=ch['link'], style=ButtonStyle.SUCCESS)])
        except Exception:
            kb.append([InlineKeyboardButton(text=f"❌ {ch['name']} (عضو نیستید)", url=ch['link'], style=ButtonStyle.DANGER)])
            all_joined = False
    if not all_joined:
        kb.append([InlineKeyboardButton(text="🔄 بررسی مجدد عضویت", callback_data="check_fjoin_btn", style=ButtonStyle.PRIMARY)])
        return False, InlineKeyboardMarkup(inline_keyboard=kb)
    return True, None

def get_hourly_drain(db, user_id):
    u = db[str(user_id)]
    return db["config"]["module_prices"].get("full_package", 3)  # فروشگاه ماژول حذف شده؛ همه قابلیت‌ها فعال و مصرف ثابت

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
        [InlineKeyboardButton(text="🎛 پنل مدیریت سلف‌ربات", callback_data="menu_my_sub", style=ButtonStyle.PRIMARY)],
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
        [InlineKeyboardButton(text="⚙️ مدیریت عضویت اجباری", callback_data="adm_fj_menu", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="👥 مدیریت کاربران", callback_data="adm_users_list_page_0", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="🚫 بلاک کاربر", callback_data="adm_block_menu", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text=gateway_btn, callback_data="adm_toggle_gateway", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="تنظیم درگاه پرداخت", callback_data="adm_set_gateway", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🖼 عکس پنل", callback_data="adm_pimg", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔄 بازخوانی دیتابیس", callback_data="adm_reload_db", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔙 بازگشت به منوی کاربری", callback_data="menu_main", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

ACTIVATION_COST = 30  # هزینه فعال‌سازی / لاگین مجدد (میلی‌آمپر)

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MAX_BUY_MAH = 1_000_000

def parse_int(text, lo=1, hi=10**9):
    """عدد صحیح امن از ورودی کاربر (ارقام فارسی/عربی هم قبول می‌شود)؛ نامعتبر یا خارج از بازه ⇒ None."""
    t = str(text or "").translate(_DIGIT_MAP).replace(",", "").replace("،", "").strip()
    if not re.fullmatch(r"\d{1,12}", t): return None
    v = int(t)
    return v if lo <= v <= hi else None

def parse_uid(text):
    v = parse_int(text, 1, 10**13)
    return str(v) if v is not None and len(str(v)) >= 5 else None

def do_transfer(db, from_uid, target_uid, amount):
    """انتقال امن میلی‌آمپر؛ در صورت خطا متن خطا را برمی‌گرداند و در غیر این صورت None."""
    from_uid, target_uid = str(from_uid), str(target_uid)
    if amount is None or amount < 1: return "مقدار نامعتبر است."
    if target_uid == from_uid: return "نمی‌توانید به خودتان انتقال دهید."
    if target_uid not in db or not target_uid.isdigit(): return "این کاربر در ربات وجود ندارد (باید یک بار ربات را استارت کرده باشد)."
    if db[from_uid].get("mah_balance", 0) < amount: return "موجودی شما کافی نیست!"
    db[from_uid]["mah_balance"] -= amount; db[target_uid]["mah_balance"] = db[target_uid].get("mah_balance", 0) + amount
    save_db(db)
    return None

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

def admin_fjoin_keyboard():
    kb = [
        [InlineKeyboardButton(text="➕ افزودن کانال", callback_data="adm_add_fjoin", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="➖ حذف کانال", callback_data="adm_rem_fjoin", style=ButtonStyle.DANGER)],
        [InlineKeyboardButton(text="📋 لیست کانال‌ها", callback_data="adm_list_fjoin", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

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
        status = "🟢" if ud.get("status") == "active" else "🔴"
        st_style = ButtonStyle.SUCCESS if ud.get("status") == "active" else ButtonStyle.DANGER
        balance = f"{ud.get('mah_balance', 0):,}"
        name = ud.get("first_name", "")[:8]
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
    nav_btns.append(InlineKeyboardButton(text=f"صفحه {page+1}/{total_pages}", callback_data="ignore", style=ButtonStyle.PRIMARY))
    if page < total_pages - 1: nav_btns.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"{prefix}_page_{page+1}", style=ButtonStyle.SUCCESS))
    if nav_btns: kb.append(nav_btns)

    if extra_btns:
        for b in extra_btns: kb.append(b)

    return InlineKeyboardMarkup(inline_keyboard=kb)

def payment_method_keyboard(db, amount, price, code="NONE"):
    kb = []
    gw = db["config"].get("gateway", {})
    if gw.get("active") and gw.get("merchant"):
        kb.append([InlineKeyboardButton(text="🌐 پرداخت آنلاین درگاه امن", url="https://zarinpal.com/pg/StartPay/" + str(db["config"]["gateway"].get("merchant", "")) + "?amount=" + str(locals().get("price", 250000)), style=ButtonStyle.PRIMARY)]) 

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
        except Exception: pass
        del temp_clients[user_id]
    if user_id in user_states: del user_states[user_id]
    if message_obj:
        try: await message_obj.delete()
        except Exception: pass

async def send_manage_self_menu(db, user_id, callback_query=None):
    u_data = db[str(user_id)]
    status = u_data.get("status", "inactive")
    mah = u_data.get("mah_balance", 0)
    drain = get_hourly_drain(db, user_id)
    rem_time = calculate_remaining_time(db, user_id)

    text = f"🎛 <b>پنل مدیریت سلف‌ربات شما</b>\n\n{E_WAL} موجودی پاوربانک: <code>{mah:,}</code> میلی‌آمپر\n{E_LGH} مصرف فعلی: <code>{drain}</code> میلی‌آمپر در ساعت\n⏱ زمان تقریبی روشن ماندن: <b>{rem_time}</b>\n\n💡 <b>نکته:</b> برای ۱ ماه استفاده ۲۴ ساعته، به <b>2,160 میلی‌آمپر</b> شارژ نیاز دارید (حدود 43 هزار تومان).\n"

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
            text += "\n⏸ وضعیت: <b>خاموش (Sleep Mode)</b>"
            kb.append([InlineKeyboardButton(text="🟢 روشن کردن سلف (با امکانات قبلی)", callback_data="bot_turn_on", style=ButtonStyle.SUCCESS)])
        else:
            text += f"\n{E_CHK} وضعیت: <b>فعال و در حال کار</b>"
            kb.append([InlineKeyboardButton(text="🔴 خاموش کردن موقت (توقف مصرف)", callback_data="bot_turn_off", style=ButtonStyle.DANGER)])

        kb.append([InlineKeyboardButton(text="🔄 لاگین مجدد اکانت", callback_data="start_login_flow", style=ButtonStyle.PRIMARY),
                   InlineKeyboardButton(text="📱 تغییر شماره", callback_data="change_phone_number", style=ButtonStyle.PRIMARY)])

    kb.append([InlineKeyboardButton(text="🔙 بازگشت به منوی اصلی", callback_data="menu_main", style=ButtonStyle.DANGER)])
    markup = InlineKeyboardMarkup(inline_keyboard=kb)
    if callback_query:
        await callback_query.message.edit_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    else:
        await bot.send_message(user_id, text, reply_markup=markup, parse_mode=ParseMode.HTML)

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
        print(f"[PANEL-IMG] profile: {e!r}", flush=True)
        return None

async def pimg_send_menu(chat_id, old_msg=None, note=""):
    if old_msg is not None:
        try: await old_msg.delete()
        except Exception: pass
    text, kb = pimg_menu_view(load_db(), note)
    await bot.send_message(chat_id, text, reply_markup=kb, parse_mode=ParseMode.HTML)

async def pimg_send_detail(chat_id, iid, old_msg=None, note=""):
    """پیام تنظیمات یک عکس: خودِ عکس (با پروفایل مدیر، برای پیش‌نمایش) بالای پیام."""
    if old_msg is not None:
        try: await old_msg.delete()
        except Exception: pass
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
        print(f"[PANEL-IMG] send_photo: {e!r}", flush=True)
    finally:
        await asyncio.to_thread(panel_images.cleanup_tmp)
    await bot.send_message(chat_id, text, reply_markup=kb, parse_mode=ParseMode.HTML)

def pimg_cancel_kb(back="adm_pimg"):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ لغو", callback_data=back, style=ButtonStyle.DANGER)]])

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
            _reacted = False
            try:
                await bot.set_message_reaction(chat_id=message.chat.id, message_id=message.message_id, reaction=[types.ReactionTypeEmoji(type="emoji", emoji="🔥")])
                _reacted = True
            except Exception as _e1:
                print(f"react try1 fail: {repr(_e1)}")
            if not _reacted:
                try:
                    await message.react([types.ReactionTypeEmoji(type="emoji", emoji="🔥")])
                except Exception as _e2:
                    print(f"react try2 fail: {repr(_e2)}")

        if txt in ["/start", "❌ لغو", "❌ لغو عملیات"] or txt.startswith("/start "):
            await cancel_and_refund(user_id)

        if txt.startswith("/start "):
            inviter = txt.split(" ")[1]
            if inviter.isdigit() and inviter != str(user_id):
                db[str(user_id)]["invited_by"] = int(inviter)
                save_db(db)

            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if not fjoin_passed and user_id != ADMIN_ID:
                return await message.answer(f"⚠️ <b>دوست عزیز!</b>\nبرای استفاده از ربات و حمایت از ما، لطفاً ابتدا در کانال‌های زیر عضو شوید، سپس روی دکمه «بررسی مجدد» کلیک کنید:", reply_markup=fjoin_kb)
            else:
                inviter = db[str(user_id)].get("invited_by")
                if inviter and not db[str(user_id)].get("fjoin_passed"):
                    db[str(user_id)]["fjoin_passed"] = True
                    if str(inviter) in db:
                        db[str(inviter)]["mah_balance"] += 500
                        try: await bot.send_message(inviter, f"🎁 شما <code>500</code> میلی‌آمپر هدیه بابت ورود زیرمجموعه جدید دریافت کردید!")
                        except Exception: pass
                save_db(db)

        if txt.startswith("/start") or txt == "❌ لغو" or txt == "❌ لغو عملیات":
            return await message.answer(f"👋 <b>به فروشگاه نیترو سلف خوش آمدید!</b>\nاز منوی شیشه‌ای زیر یکی از گزینه‌ها را انتخاب کنید:", reply_markup=main_menu_keyboard(db, user_id))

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
                db["config"]["gateway"]["merchant"] = message.text; save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} مرچنت درگاه با موفقیت ذخیره شد.", reply_markup=admin_inline_keyboard(db))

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
                except Exception: pass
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
                count = 0
                for uid in db:
                    if uid.isdigit():
                        try:
                            await message.copy_to(int(uid))
                            count += 1
                            await asyncio.sleep(0.1)
                        except Exception: pass
                del user_states[user_id]
                return await message.answer(f"📢 پیام به <code>{count}</code> نفر با موفقیت ارسال شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_fjoin_id":
                temp_clients[ADMIN_ID] = {"fjoin_id": message.text}; user_states[user_id] = "adm_wait_fjoin_name"
                return await message.answer("📝 نام کانال (برای نمایش روی دکمه):", reply_markup=cancel_keyboard())
            elif state == "adm_wait_fjoin_name":
                temp_clients[ADMIN_ID]["fjoin_name"] = message.text; user_states[user_id] = "adm_wait_fjoin_link"
                return await message.answer("🔗 لینک جوین کانال (با https):", reply_markup=cancel_keyboard())
            elif state == "adm_wait_fjoin_link":
                db["config"]["fjoin"].append({"id": temp_clients[ADMIN_ID]["fjoin_id"], "name": temp_clients[ADMIN_ID]["fjoin_name"], "link": message.text})
                save_db(db); del user_states[user_id]; del temp_clients[ADMIN_ID]
                return await message.answer(f"{E_CHK} کانال اجباری افزوده شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_rem_fjoin":
                target_id = message.text
                new_fjoin = [ch for ch in db["config"]["fjoin"] if str(ch["id"]) != target_id]
                db["config"]["fjoin"] = new_fjoin
                save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} کانال {target_id} از لیست حذف شد.", reply_markup=admin_inline_keyboard(db))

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
                save_db(db)
                return await message.answer(msg, reply_markup=admin_block_keyboard())

            elif state == "adm_wait_search_user":
                del user_states[user_id]
                users = [u for u in db if u != "config" and u.isdigit()]
                sq = message.text.lower()
                users = [u for u in users if sq in db[u].get("first_name", "").lower() or sq in db[u].get("username", "").lower() or sq in str(db[u].get("phone", "")) or sq in u]
                return await message.answer("🔍 نتیجه جستجوی کاربران:", reply_markup=generate_4col_users_keyboard(db, users, 0, "adm_user", [[InlineKeyboardButton(text="🔍 سرچ مجدد", callback_data="adm_search_user", style=ButtonStyle.PRIMARY)], [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]))

            elif state.startswith("wait_admin_msg_1_"):
                target, amount, r_type = state.split("_")[3], state.split("_")[4], state.split("_")[5]
                try: await bot.send_message(int(target), f"پیام مدیریت بابت تایید خرید شما:\n\n💬 {message.text}")
                except Exception: pass
                del user_states[user_id]
                return await message.answer(f"{E_CHK} پیام به کاربر ارسال شد.", reply_markup=admin_inline_keyboard(db))

        if not db["config"]["is_active"] and user_id != ADMIN_ID:
            return await message.answer("⚠️ <b>فروشگاه در حال بروزرسانی است.</b>")

        if state == "wait_mah_amount":
            amount = parse_int(message.text, 1, MAX_BUY_MAH)
            if amount is None: return await message.answer(f"{E_CRS} لطفاً یک عدد معتبر (۱ تا {MAX_BUY_MAH:,}) بفرستید.", reply_markup=cancel_keyboard())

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
            await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.", reply_markup=main_menu_keyboard(db, user_id))
            try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.")
            except Exception: pass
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
            except Exception: pass  
            await message.answer("⏳ ارتباط با سرورهای تلگرام...")

            dev = build_device_params(existing=db[str(user_id)])
            temp_client = PyroClient(f"temp_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, in_memory=True, device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])

            try:
                await asyncio.wait_for(temp_client.connect(), timeout=45)
                sent_code = await asyncio.wait_for(temp_client.send_code(phone), timeout=45)
                temp_clients[user_id] = {"client": temp_client, "phone": phone, "phone_code_hash": sent_code.phone_code_hash, "val": "", "dev_params": dev}
                user_states[user_id] = "wait_code"
                msg = f"📲 <b>کد تایید به تلگرام ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید (یا پیام کنید):\n\n💬 <b>کد وارد شده:</b> <code>...</code>"
                await message.answer(msg, reply_markup=get_numpad_keyboard("kp_logcode"))
            except asyncio.TimeoutError:
                await message.answer(f"{E_CRS} اتصال به سرور تلگرام بیش از حد طول کشید (Timeout).\nاین معمولاً یعنی api_id=6 توسط تلگرام محدود شده؛ بهتر است api_id/api_hash شخصیِ خودت را از my.telegram.org بگذاری.", reply_markup=cancel_keyboard())
                try: await temp_client.disconnect()
                except Exception: pass
            except Exception as e:
                await message.answer(f"{E_CRS} خطا در ارسال کد: {repr(e)}", reply_markup=cancel_keyboard())  
                try: await temp_client.disconnect()
                except Exception: pass
            return

        elif state == "wait_code":
            code = message.text.replace("-", "").replace(" ", "")
            if not code.isdigit(): return await message.answer(f"{E_CRS} فقط عدد.")
            tc = temp_clients[user_id]["client"]
            try:
                await tc.sign_in(temp_clients[user_id]["phone"], temp_clients[user_id]["phone_code_hash"], code)
                await finalize_login(user_id, tc, message)
            except SessionPasswordNeeded:
                user_states[user_id] = "wait_password"
                await message.answer("🔐 پسورد دو مرحله‌ای را وارد کنید:", reply_markup=cancel_keyboard())
            except Exception as e:
                await message.answer(f"{E_CRS} خطا در ورود: {e}", reply_markup=cancel_keyboard())
            return

        elif state.startswith("wait_discount_"):
            parts = state.split("_"); amount, price = int(parts[2]), int(parts[3])
            code = message.text.strip().upper(); conf = db["config"]
            if code not in conf.get("gift_codes", {}): return await message.answer(f"{E_CRS} کد نامعتبر است.")
            gift = conf["gift_codes"][code]
            if gift["uses"] <= 0: return await message.answer(f"{E_CRS} ظرفیت تکمیل است.")
            if user_id in gift["used_by"]: return await message.answer(f"{E_CRS} قبلاً استفاده کردید!")
            if gift["expire"] != "NONE" and get_iran_time().replace(tzinfo=None) > datetime.strptime(gift["expire"], "%Y-%m-%d %H:%M:%S"): return await message.answer(f"{E_CRS} منقضی شده است.")
            discount = int(price * gift["value"] / 100) if gift["type"] == "percent" else gift["value"]
            new_price = max(0, price - discount); user_states[user_id] = f"wait_method_{amount}_{new_price}_{code}"
            text = f"🎉 <b>تخفیف اعمال شد!</b>\n💰 پرداخت: <code>{new_price:,}</code> تومان\nروش پرداخت را انتخاب کنید:"
            return await message.answer(text, reply_markup=payment_method_keyboard(db, amount, new_price, code))

        elif state.startswith("wait_receipt_"):
            if not message.photo: return await message.answer(f"{E_CRS} لطفاً عکس رسید را بفرستید.", reply_markup=cancel_keyboard())
            parts = state.split("_"); amount, price, code = int(parts[2]), int(parts[3]), parts[4]
            kb_admin = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ تایید خرید", callback_data=f"appr_mah_{user_id}_{amount}_{code}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ رد", callback_data=f"reject_mah_{user_id}", style=ButtonStyle.DANGER)]
            ])
            await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=f"🧾 <b>خرید پاوربانک!</b>\n👤 مشتری: <code>{user_id}</code>\n🔋 مقدار: {amount} میلی‌آمپر\n💰 پرداخت: <code>{price:,}</code> تومان\n🎟 تخفیف: {code}", reply_markup=kb_admin)
            await message.answer("⏳ رسید با موفقیت ارسال شد. منتظر تایید مدیریت باشید...", reply_markup=main_menu_keyboard(db, user_id)); del user_states[user_id]
            return

        elif state == "wait_password":
            tc = temp_clients[user_id]["client"]
            try:
                await tc.check_password(message.text)
                await finalize_login(user_id, tc, message)
            except Exception as e: await message.answer(f"{E_CRS} پسورد اشتباه است: {e}", reply_markup=cancel_keyboard())
            return

    except Exception as e:
        print(f"Message Handler Error: {e}\n{traceback.format_exc()}")

async def admin_reply(callback_query, text, reply_markup=None):
    try: await callback_query.message.delete()
    except Exception: pass
    try:
        await callback_query.message.answer(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
    except Exception:
        try: await bot.send_message(callback_query.from_user.id, text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        except Exception: pass

# ───────────── عنوان پیش‌نمایش پنل: ATLAS SELF با ایموجی پریمیوم ─────────────
_ATLAS_EMOJI_ENTRY = {"A": "5460756900582797398", "T": "5461048550337034124", "L": "5461033792829407792",
                      "S": "5461173770108549567", "E": "5460628197592806055", "F": "5460764618639032630"}
_ATLAS_EMOJI_LIST = {"A": "5388653835726116435", "T": "5389044918268221677", "L": "5388936182581185576",
                     "S": "5388615172430518539", "E": "5388863314166045046", "F": "5388576522019820460"}

def _atlas_html(emoji_map, prefix=""):
    return prefix + "".join(f'<tg-emoji emoji-id="{emoji_map[ch]}">⭐</tg-emoji>' if ch in emoji_map else ch for ch in "ATLAS SELF")

async def _edit_atlas(message, premium_html, plain_text, kb):
    try:
        await message.edit_text(premium_html, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "not modified" in str(e).lower(): return
        await message.edit_text(plain_text, reply_markup=kb, parse_mode=ParseMode.HTML)

@dp.callback_query()
async def query_handler(callback_query: types.CallbackQuery):
    try:
        data = callback_query.data
        user_id = callback_query.from_user.id
        db = load_db()

        if user_id != ADMIN_ID and is_blocked(db, user_id):
            return await callback_query.answer("🚫 شما توسط مدیریت بلاک شده‌اید.", show_alert=True)

        if data != "check_fjoin_btn" and not data.startswith("adm_") and user_id != ADMIN_ID:
            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if not fjoin_passed:
                try: await callback_query.message.edit_text("⚠️ برای ادامه کار، عضویت در کانال‌های زیر الزامی است:", reply_markup=fjoin_kb)
                except Exception: pass
                return await callback_query.answer("⚠️ ابتدا در کانال‌ها عضو شوید!", show_alert=True)

        if data.startswith("kp_"):
            parts = data.split("_"); kp_type, action = parts[1], parts[2]
            if user_id not in temp_clients: temp_clients[user_id] = {}
            current_val = temp_clients[user_id].get("val", "")

            if action in ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "000"]:
                if len(current_val) < 15: current_val += action
            elif action == "del": current_val = current_val[:-1]
            elif action == "clear": current_val = ""
            elif action == "confirm":
                if not current_val: return await callback_query.answer("❌ مقداری وارد نشده!", show_alert=True)

                if kp_type == "buy":
                    amount = parse_int(current_val, 1, MAX_BUY_MAH)
                    if amount is None: return await callback_query.answer(f"❌ مقدار باید بین ۱ تا {MAX_BUY_MAH:,} باشد!", show_alert=True)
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
                    await callback_query.message.edit_text(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
                    try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.", parse_mode=ParseMode.HTML)
                    except Exception: pass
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
                        await callback_query.message.edit_text(f"❌ خطا در ورود: {e}\n\nاگر کد منقضی شده از «تغییر شماره» اقدام کنید.", reply_markup=cancel_keyboard())
                    return

            temp_clients[user_id]["val"] = current_val
            if kp_type == "buy":
                ppc = db["config"]["price_per_mah"]
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"🔋 <b>خرید شارژ پاوربانک (عادی)</b>\n\nقیمت هر میلی‌آمپر: <code>{ppc}</code> تومان\n\n🔢 <b>مقدار مورد نیاز:</b> <code>{disp}</code> میلی‌آمپر"
            elif kp_type == "trans":
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nآیدی مقصد: <code>{temp_clients[user_id].get('target_uid')}</code>\n\n🔢 <b>مبلغ انتقال:</b> <code>{disp}</code>"
            elif kp_type == "logcode":
                msg = f"📲 <b>کد تایید به تلگرام ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید:\n\n💬 <b>کد وارد شده:</b> <code>{current_val or '...'}</code>"

            try: await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard(f"kp_{kp_type}"), parse_mode=ParseMode.HTML)
            except Exception: pass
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
                        db[str(inviter)]["mah_balance"] += 500
                        try: await bot.send_message(inviter, f"🎁 شما <code>500</code> میلی‌آمپر هدیه بابت ورود زیرمجموعه دریافت کردید!", parse_mode=ParseMode.HTML)
                        except Exception: pass
                save_db(db)
                await callback_query.message.edit_text(f"{E_CHK} عضویت شما تایید شد. خوش آمدید!", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            else:
                try: await callback_query.message.edit_text(f"{E_CRS} هنوز در برخی کانال‌ها عضو نیستید! موارد قرمز را چک کنید:", reply_markup=fjoin_kb, parse_mode=ParseMode.HTML)
                except Exception: pass
                await callback_query.answer("❌ تایید نشد!", show_alert=True)

        elif data == "menu_main": await callback_query.message.edit_text("👋 <b>منوی اصلی</b>", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
        elif data == "menu_my_sub": await send_manage_self_menu(db, user_id, callback_query)

        elif data == "menu_buy_mah":
            user_states[user_id] = "wait_mah_amount"
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["val"] = ""
            ppc = db["config"]["price_per_mah"]
            msg = f"🔋 <b>خرید شارژ پاوربانک (عادی)</b>\n\nقیمت هر میلی‌آمپر: <code>{ppc}</code> تومان\n\n🔢 <b>مقدار مورد نیاز:</b> <code>0</code> میلی‌آمپر"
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
            db[str(user_id)]["last_test_date"] = now.strftime("%Y-%m-%d %H:%M:%S"); db[str(user_id)]["mah_balance"] += 500; save_db(db)
            await callback_query.answer("🎁 ۵۰۰ میلی‌آمپر شارژ رایگان به پاوربانک شما اضافه شد!", show_alert=True)

        elif data == "menu_transfer":
            user_states[user_id] = "wait_transfer_uid"
            await callback_query.message.edit_text("💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nلطفاً آیدی عددی فرد مورد نظر را وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "menu_referral":
            me = await bot.get_me()
            link = "https://t.me/" + str(me.username) + "?start=" + str(user_id)  
            invites = len([x for x in db if x != "config" and x.isdigit() and db[x].get('invited_by') == user_id and db[x].get('fjoin_passed')])
            msg = f"🎁 <b>کسب درآمد از طریق معرفی دوستان!</b>\n\nتعداد زیرمجموعه موفق شما: <code>{invites}</code> نفر\n\nبا ارسال لینک اختصاصی زیر برای دوستانتان، پس از ورود و عضویت آن‌ها در کانال‌های اسپانسر، به صورت خودکار <code>500</code> میلی‌آمپر هدیه می‌گیرید.\n\n🔗 لینک دعوت شما:\n<code>{link}</code>"
            await callback_query.message.edit_text(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data == "menu_what_is":
            info = "🤖 سلف چیست؟\n\n✨ سلف یک ربات است که قابلیت‌های زیادی به اکانت شما اضافه می‌کند.\n\n📸 سیو عکس و ویدیوهای زمان‌دار\n\n🎙 تبدیل متن به ویس\n\n📢 تبچی و تبلیغات\n\n🎵 جستجوی آهنگ\n\n⚡ و ده‌ها قابلیت جذاب دیگر..."
            await callback_query.message.edit_text(info, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

        elif data == "menu_glass_panel":
            # پیش‌نمایش دقیقاً مثل پنل واقعی سلف: ابتدا داشبورد ورود
            entry_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="ورود به پنل", callback_data="menu_glass_enter", style=ButtonStyle.SUCCESS),
                 InlineKeyboardButton(text="بستن پنل", callback_data="menu_main", style=ButtonStyle.DANGER)],
                [InlineKeyboardButton(text="🔋 شارژ من", callback_data="demo_alert", style=ButtonStyle.PRIMARY)]
            ])
            await _edit_atlas(callback_query.message, _atlas_html(_ATLAS_EMOJI_ENTRY), "ATLAS SELF", entry_kb)

        elif data == "menu_glass_enter":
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
            kb.append([InlineKeyboardButton(text="✨ ایموجی پریمیوم", callback_data="demo_alert", style=ButtonStyle.PRIMARY),
                       InlineKeyboardButton(text="🧮 ماشین حساب", callback_data="demo_alert", style=ButtonStyle.PRIMARY)])
            kb.append([InlineKeyboardButton(text="بازگشت", callback_data="menu_glass_panel", style=ButtonStyle.DANGER)])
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
                except Exception: pass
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
                except Exception: pass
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
            except Exception: pass
            global _db; _db = load_db()
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(_db))
            await bot.send_message(user_id, f"{E_CHK} دیتابیس با موفقیت بازخوانی شد!", parse_mode=ParseMode.HTML)
        elif data.startswith("adm_users_list_page_"):
            if user_id != ADMIN_ID: return
            page = int(data.split("_")[4])
            users = [u for u in db if u != "config" and u.isdigit()]
            await callback_query.message.edit_text("👥 <b>لیست کل کاربران ربات:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "adm_user", [[InlineKeyboardButton(text="🔍 جستجوی کاربر", callback_data="adm_search_user", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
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
            text = f"🚫 <b>کاربر بلاک‌شده</b>\n\n🆔 آیدی: <code>{target}</code>\nنام: <code>{ud.get('first_name', '') or 'نامشخص'}</code>\nیوزرنیم: <code>@{ud.get('username', '')}</code>"
            kb = [[InlineKeyboardButton(text="✅ انبلاک این کاربر", callback_data=f"adm_blk_unb_{target}", style=ButtonStyle.SUCCESS)],
                  [InlineKeyboardButton(text="🔙 بازگشت به لیست", callback_data="adm_blk_page_0", style=ButtonStyle.DANGER)]]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_blk_unb_"):
            if user_id != ADMIN_ID: return
            target = data.split("adm_blk_unb_")[1]
            blocked = get_blocked_list(db)
            if target in blocked: blocked.remove(target)
            db["config"]["blocked_users"] = blocked; save_db(db)
            await callback_query.answer("✅ از بلاک خارج شد.")
            text = "📋 <b>لیست بلاک‌شده‌ها:</b>" if blocked else "📭 لیست بلاک خالی است."
            await callback_query.message.edit_text(text, reply_markup=generate_4col_users_keyboard(db, blocked, 0, "adm_blk", [[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_block_menu", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_user_page_"):
            if user_id != ADMIN_ID: return
            page = int(data.split("_")[3])
            users = [u for u in db if u != "config" and u.isdigit()]
            await callback_query.message.edit_text("👥 <b>لیست کل کاربران ربات:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "adm_user", [[InlineKeyboardButton(text="🔍 جستجوی کاربر", callback_data="adm_search_user", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data == "adm_search_user":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_search_user"
            await callback_query.message.edit_text("🔍 لطفاً بخشی از نام، یوزرنیم، شماره یا آیدی عددی کاربر را ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_user_info_"):
            if user_id != ADMIN_ID: return
            target = data.split("_info_")[1]
            ud = db.get(target, {})
            text = f"👤 <b>اطلاعات دقیق کاربر</b>\n\n🆔 آیدی: <code>{target}</code>\nنام: <code>{ud.get('first_name', '')}</code>\nیوزرنیم: <code>@{ud.get('username', '')}</code>\nشماره: <code>{ud.get('phone', 'ندارد')}</code>\n💰 موجودی: <code>{ud.get('mah_balance', 0)}</code>\nوضعیت سلف: <code>{ud.get('status', 'نامشخص')}</code>"
            kb = [[InlineKeyboardButton(text="🔙 بازگشت به لیست کاربران", callback_data="adm_users_list_page_0", style=ButtonStyle.DANGER)]]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "adm_fj_menu":
            if user_id != ADMIN_ID: return
            await callback_query.message.edit_text("⚙️ <b>مدیریت کانال‌های اجباری</b>", reply_markup=admin_fjoin_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "adm_add_fjoin":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_fjoin_id"
            await callback_query.message.edit_text("➕ لطفا آیدی کانال را بفرستید (بدون @ یا حروف اضافه، مثلاً -100123456 یا username):", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_rem_fjoin":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_rem_fjoin"
            await callback_query.message.edit_text("➖ آیدی کانالی که قصد حذفش را دارید بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_list_fjoin":
            if user_id != ADMIN_ID: return
            text = "📋 <b>لیست کانال‌های اجباری:</b>\n\n"
            for ch in db["config"].get("fjoin", []):
                text += f"🔸 {ch['name']} (<code>{ch['id']}</code>)\n"
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="adm_fj_menu", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

        elif data == "adm_toggle_store":
            if user_id != ADMIN_ID: return
            db["config"]["is_active"] = not db["config"]["is_active"]; save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(db))
        elif data == "adm_toggle_fjoin":
            if user_id != ADMIN_ID: return
            db["config"]["fjoin_active"] = not db["config"].get("fjoin_active", False); save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(db))
        elif data == "adm_toggle_gateway":
            if user_id != ADMIN_ID: return
            db["config"]["gateway"]["active"] = not db["config"]["gateway"]["active"]; save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(db))
        elif data == "adm_set_gateway":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_gateway_merchant"
            await callback_query.message.edit_text("🔗 لطفاً مرچنت آیدی زرین‌پال خود را وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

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
            user_states[user_id] = "admin_wait_gift_code"
            await callback_query.message.edit_text("🎁 نام کد تخفیف را وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_mod_prices":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_mod_price_full_package"
            await callback_query.message.edit_text(f"🛠 مصرف فعلی سلف: <code>{db['config']['module_prices'].get('full_package', 3)}</code> میلی‌آمپر در ساعت\n\nمصرف جدید را به صورت عدد بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_broadcast":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_broadcast"
            await callback_query.message.edit_text("📢 لطفاً پیام خود را برای ارسال به تمام کاربران بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_infinite":
            if user_id != ADMIN_ID: return
            db[str(user_id)]["mah_balance"] += 999999999; save_db(db)
            await callback_query.answer("✅ ۹۹۹ میلیون میلی‌آمپر واریز شد!", show_alert=True)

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
                dev = build_device_params(existing=u_data) 
                temp_client = PyroClient(f"temp_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, in_memory=True, device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])
                try:
                    await temp_client.connect()
                    sent_code = await temp_client.send_code(saved_phone)
                    temp_clients[user_id] = {"client": temp_client, "phone": saved_phone, "phone_code_hash": sent_code.phone_code_hash, "val": "", "dev_params": dev}
                    user_states[user_id] = "wait_code"
                    msg = f"📲 <b>کد تایید به تلگرام شما ({saved_phone}) ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید:\n\n💬 <b>کد وارد شده:</b> <code>...</code>"
                    await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard("kp_logcode"), parse_mode=ParseMode.HTML)
                except Exception as e:
                    await callback_query.message.edit_text(f"{E_CRS} خطا: {e}\n\nلطفاً از دکمه «تغییر شماره» اقدام کنید.", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
                    try: await temp_client.disconnect()
                    except Exception: pass
            else:
                user_states[user_id] = "wait_phone"
                await callback_query.message.delete()
                kb_phone = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📲 ارسال شماره", request_contact=True)]], resize_keyboard=True)
                await bot.send_message(user_id, f"📱 برای اتصال به اکانت تلگرام، لطفاً شماره خود را از طریق دکمه زیر ارسال کنید 👇\n\n💳 هزینه فعال‌سازی: {ACTIVATION_COST} میلی‌آمپر", reply_markup=kb_phone, parse_mode=ParseMode.HTML)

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
            db[str(user_id)]["notify_on"] = True 
            save_db(db)
            signal_core()
            await callback_query.answer("▶️ سلف روشن شد.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)

        elif data.startswith("appr_mah_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); customer_id, amount = parts[2], parts[3]
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="بله", callback_data=f"appr_msg_yes_{customer_id}_mah_{amount}", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="خیر", callback_data=f"appr_msg_no_{customer_id}_mah_{amount}", style=ButtonStyle.DANGER)]])
            await admin_reply(callback_query, "آیا پیامی برای این کاربر دارید؟", reply_markup=kb) 
        elif data.startswith("appr_msg_no_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); target, r_type, amount = int(parts[3]), parts[4], int(parts[5])
            if r_type == "mah":
                db[str(target)]["mah_balance"] += amount; save_db(db)
                try: await bot.send_message(target, f"{E_CHK} <b>خرید تایید شد!</b>\nمقدار <code>{amount:,}</code> میلی‌آمپر اضافه شد.", parse_mode=ParseMode.HTML)
                except Exception: pass
            await admin_reply(callback_query, f"{E_CHK} عملیات با موفقیت تایید شد.") 
        elif data.startswith("appr_msg_yes_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); target, r_type, amount = int(parts[3]), parts[4], int(parts[5])
            if r_type == "mah": db[str(target)]["mah_balance"] += amount; save_db(db)
            user_states[user_id] = f"wait_admin_msg_1_{target}_{amount}_{r_type}"
            await admin_reply(callback_query, "💬 لطفاً پیام خود را برای کاربر بفرستید:") 
        elif data.startswith("reject_mah_"):
            if user_id != ADMIN_ID: return
            customer_id = int(data.split("_")[2])
            await admin_reply(callback_query, f"{E_CRS} رد شد.") 
            try: await bot.send_message(customer_id, f"{E_CRS} متاسفانه رسید شما تایید نشد.", parse_mode=ParseMode.HTML)
            except Exception: pass

    except Exception as e:
        print(f"Callback Query Error: {e}\n{traceback.format_exc()}")

async def finalize_login(user_id, tc, message):
    try:
        me = await tc.get_me()

        try:
            await tc.send_message("me", f"🎉 به سلف‌ربات خوش آمدید!\n\n✅ سلف‌ربات با موفقیت روی این اکانت نصب و فعال شد.\nبرای باز کردن پنل، در هر چتی دستور `.پنل` را ارسال کنید.")
        except Exception: pass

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
        db[str(target_id)]["has_full_package"] = True  # 🆕 فروشگاه ماژول حذف شده؛ همه امکانات به‌صورت پیش‌فرض فعاله
        
        db[str(target_id)]["status"] = "active"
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
        except Exception: pass

        save_db(db)
        signal_core()
        if user_id in user_states: del user_states[user_id]
        if user_id in temp_clients: del temp_clients[user_id]

        try: await message.delete()
        except Exception: pass

        await bot.send_message(user_id, f"🎉 <b>با موفقیت متصل شد.</b>\nتمام قابلیت‌ها فعال است؛ برای باز کردن پنل در هر چتی <code>.پنل</code> را بفرستید 👇\n\n💳 هزینه فعال‌سازی ({ACTIVATION_COST} میلی‌آمپر) از موجودی شما کسر شد.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
    except Exception as e:
        print(f"Finalize Login Error: {e}\n{traceback.format_exc()}")

async def main():
    print("🚀 Master Bot is starting...")
    try:
        await dp.start_polling(bot)
    except Exception as e:
        print(f"Polling Error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    asyncio.run(main())
