import asyncio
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
    ReplyKeyboardRemove
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ButtonStyle

from pyrogram import Client as PyroClient
from pyrogram.errors import SessionPasswordNeeded

API_ID = 34706012          
API_HASH = "3e389891943c1306d5fc9d5204d4f91d"   
BOT_TOKEN = "8504011709:AAG4RmqPUY5WHQXEFE1OOdE8G_OZxTc9Zmw"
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

DB_FILE = "database.json"
REPO_ID = "SnowBig/SellerDB"
HF_TOKEN = os.environ.get("HF_TOKEN")

user_states = {}
temp_clients = {}

def get_iran_time(): return datetime.now(IRAN_TZ)

def download_hf():
    try:
        if HF_TOKEN and REPO_ID and not os.path.exists(DB_FILE):
            headers = {"Authorization": f"Bearer {HF_TOKEN}"}
            url = "https://huggingface.co/datasets/" + str(REPO_ID) + "/resolve/main/" + str(DB_FILE)  
            res = requests.get(url, headers=headers)
            if res.status_code == 200:
                with open(DB_FILE, "wb") as f: f.write(res.content)
    except: pass

download_hf()

def load_db():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f: return json.load(f)
        except: return {}
    return {}

def save_db(data):
    try:
        tmp_file = DB_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f: json.dump(data, f, indent=4)
        os.replace(tmp_file, DB_FILE)
        if HF_TOKEN and REPO_ID:
            def upload():
                from huggingface_hub import HfApi
                api = HfApi()
                api.upload_file(path_or_fileobj=DB_FILE, path_in_repo=DB_FILE, repo_id=REPO_ID, repo_type="dataset", token=HF_TOKEN, commit_message="Update DB via MasterBot")
            threading.Thread(target=upload, daemon=True).start()
    except Exception as e: print("Save DB Error:", e)

_db = load_db()
if "config" not in _db: _db["config"] = {}
_db["config"]["is_active"] = _db["config"].get("is_active", True)
_db["config"]["price_per_mah"] = 20  # 🆕 با مصرف ۳ میلی‌آمپر در ساعت، ماهانه = 43,200 تومان (رند و بین ۳۵ تا ۴۵ هزار تومان)
_db["config"]["gift_codes"] = _db["config"].get("gift_codes", {})
_db["config"]["fjoin_active"] = _db["config"].get("fjoin_active", False)
_db["config"]["fjoin"] = _db["config"].get("fjoin", [])
_db["config"]["gateway"] = _db["config"].get("gateway", {"active": False, "merchant": ""})
_db["config"]["discount_reseller_codes"] = _db["config"].get("discount_reseller_codes", {})
if "reseller_market" not in _db: _db["reseller_market"] = {}

_db["config"]["module_prices"] = {
    "full_package": 3, "p_clock": 5, "p_guard": 3, "p_ai": 3, "p_tabchi": 3,
    "p_dl": 2, "p_music": 2, "p_v2ray": 2, "p_translate": 2, "p_forcejoin": 2,
    "p_locks": 2, "p_tag": 2, "p_purge": 2, "p_comment": 2, "p_cheat": 1,
    "p_action": 1, "p_textmode": 1, "p_monshi": 1, "p_filter": 1, "p_autoreply": 1,
    "p_react": 1, "p_spam": 1, "p_mute": 1, "p_tts": 1, "p_crypto": 1,
    "p_readall": 1, "p_qr": 1, "p_profile": 1, "p_logo": 1, "p_anim": 1,
    "p_schedule": 2, "p_screen": 1, "p_ping": 0, "p_info": 0
}

_db["config"]["panel_config"] = {
    "layout": [
        ["p_textmode", "p_clock", "p_guard"],
        ["p_ping", "p_logo", "p_locks", "p_action"],
        ["p_monshi", "p_filter", "p_v2ray"],
        ["p_autoreply", "p_forcejoin", "p_readall"],
        ["p_dl", "p_react", "p_spam"],
        ["p_mute", "p_info", "p_tag", "p_purge"],
        ["p_ai", "p_qr", "p_profile"],
        ["p_translate", "p_anim", "p_cheat"],
        ["p_tts", "p_music", "p_tabchi"],
        ["p_comment", "p_crypto", "p_schedule", "p_screen"]
    ],
    "names": {
        "p_textmode": "حالت متن", "p_clock": "ساعت", "p_guard": "نگهبان چت",
        "p_ping": "پینگ", "p_logo": "لوگو", "p_locks": "قفل‌ها",
        "p_action": "اکشن", "p_monshi": "منشی", "p_filter": "فیلترکلمات",
        "p_autoreply": "پاسخ‌خودکار", "p_forcejoin": "عضویت اجباری",
        "p_dl": "دانلودر", "p_react": "ریکت", "p_spam": "اسپم",
        "p_mute": "سکوت", "p_info": "آیدی", "p_tag": "تگ",
        "p_purge": "پاکسازی", "p_ai": "هوش مصنوعی", "p_translate": "ترجمه",
        "p_anim": "انیمیشن", "p_cheat": "تقلب", "p_tts": "متن به ویس",
        "p_music": "سرچ آهنگ", "p_tabchi": "تبچی", "p_comment": "کامنت اول",
        "p_crypto": "قیمت ارز", "p_readall": "سین‌زن خودکار",
        "p_v2ray": "پروکسی و V2ray", "p_qr": "کیوآر کد", "p_profile": "مدیریت پروفایل",
        "p_schedule": "زمان‌دار", "p_screen": "اسکرین"
    }
}
save_db(_db)

def init_user(db, user_id, message=None):
    uid = str(user_id)
    if uid == "config" or uid == "reseller_market": return
    if uid not in db:
        first_name = message.from_user.first_name if message else "کاربر"
        username = message.from_user.username if message else ""
        db[uid] = {
            "status": "inactive", "mah_balance": 0,
            "active_modules": [], "has_full_package": False,
            "join_date": jdatetime.datetime.fromgregorian(datetime=get_iran_time()).strftime("%Y/%m/%d - %H:%M"),
            "last_test_date": None, "paused_at": None, "phone": None,
            "first_name": first_name, "username": username,
            "is_reseller": False, "brand_name": "", "reseller_owner": None,
            "invited_by": None, "fjoin_passed": False,
            "is_discount_reseller": False, "discount_percent": 0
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
        except:
            kb.append([InlineKeyboardButton(text=f"❌ {ch['name']} (عضو نیستید)", url=ch['link'], style=ButtonStyle.DANGER)])
            all_joined = False
    if not all_joined:
        kb.append([InlineKeyboardButton(text="🔄 بررسی مجدد عضویت", callback_data="check_fjoin_btn", style=ButtonStyle.PRIMARY)])
        return False, InlineKeyboardMarkup(inline_keyboard=kb)
    return True, None

def get_hourly_drain(db, user_id):
    u = db[str(user_id)]
    if u.get("has_full_package", False): return db["config"]["module_prices"].get("full_package", 50)
    total = 0
    for m in u.get("active_modules", []): total += db["config"]["module_prices"].get(m, 0)
    return total

def get_temp_hourly_drain(db, user_id):
    u = db[str(user_id)]
    if u.get("temp_has_full", False): return db["config"]["module_prices"].get("full_package", 50)
    total = 0
    for m in u.get("temp_modules", []): total += db["config"]["module_prices"].get(m, 0)
    return total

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

def get_app_store_text(db, user_id):
    u = db[str(user_id)]
    drain = get_temp_hourly_drain(db, user_id)
    ppc = db["config"]["price_per_mah"]
    discount = u.get("discount_percent", 0)
    actual_ppc = ppc * (100 - discount) / 100
    cost_toman = drain * actual_ppc
    active_modules = u.get("temp_modules", [])
    has_full = u.get("temp_has_full", False)
    prices = db["config"]["module_prices"]
    names = db["config"]["panel_config"]["names"]
    is_active = (u.get("status") == "active")

    text = f"{E_WAL} <b>فروشگاه قابلیت‌ها (تنظیم مصرف باتری)</b>\n\n"
    text += "💡 قابلیت‌های مورد نظر خود را انتخاب کنید و در پایان روی دکمه <b>✨ ثبت و تایید نهایی تغییرات</b> کلیک کنید.\n\n"
    if is_active:
        text += f"{E_CHK} <b>وضعیت فعلی سلف: روشن</b>\n⚠️ در صورت اضافه کردن قابلیت جدید، هزینه ۱ ساعت آن در لحظه کسر می‌شود.\n\n"
    else:
        text += "⏸ <b>وضعیت فعلی سلف: خاموش</b>\nآزادانه تیک‌ها را تغییر دهید. کسر شارژ پس از تایید نهایی انجام خواهد شد.\n\n"

    text += "📋 <b>لیست انتخاب‌های فعلی شما:</b>\n"
    if has_full: text += f"{E_DIA} پکیج فول VIP — مصرف: <code>{prices.get('full_package', 50)}</code> میلی‌آمپر\n"
    elif not active_modules: text += "➖ هیچ قابلیتی انتخاب نشده است.\n"
    else:
        for m in active_modules:
            cost = prices.get(m, 0)
            if cost > 0: text += f"{E_CHK} {names.get(m, m)} — مصرف: <code>{cost}</code> میلی‌آمپر\n"

    text += f"\n📊 <b>وضعیت مجموع مصرف این پکیج:</b>\n{E_LGH} <code>{drain}</code> میلی‌آمپر (معادل <code>{int(cost_toman):,}</code> تومان در ساعت)\n"
    return text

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
    is_reseller = u.get("is_reseller", False)
    brand = u.get("brand_name", "")
    is_discount_reseller = u.get("is_discount_reseller", False)

    invites_count = len([x for x in db if x != "config" and x != "reseller_market" and x.isdigit() and db[x].get('invited_by') == user_id and db[x].get('fjoin_passed')])

    kb = [
        [InlineKeyboardButton(text="🎛 پنل مدیریت سلف‌ربات", callback_data="menu_my_sub", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="👤 پروفایل من", callback_data="menu_my_account", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="🎁 دریافت تست رایگان", callback_data="menu_free_test", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔋 فروشگاه شارژ و باتری", callback_data="menu_buy_mah", style=ButtonStyle.PRIMARY)]
    ]

    if is_discount_reseller:
        disc_p = u.get("discount_percent", 0)
        kb.append([InlineKeyboardButton(text=f"📦 خرید عمده با تخفیف ({disc_p}٪)", callback_data="menu_buybulk_mah", style=ButtonStyle.SUCCESS)])

    kb.append([InlineKeyboardButton(text="💸 انتقال شارژ", callback_data="menu_transfer", style=ButtonStyle.SUCCESS),
               InlineKeyboardButton(text="👁‍🗨 پیش‌نمایش پنل", callback_data="menu_glass_panel", style=ButtonStyle.SUCCESS)])

    kb.append([InlineKeyboardButton(text="🤝 درخواست نمایندگی", callback_data="menu_req_reseller", style=ButtonStyle.PRIMARY),
               InlineKeyboardButton(text="🔗 شارژ رایگان", callback_data="menu_referral", style=ButtonStyle.PRIMARY)])

    if is_reseller:
        kb.append([InlineKeyboardButton(text=f"🏢 پنل نمایندگی {brand or 'بدون نام'}", callback_data="menu_reseller_panel", style=ButtonStyle.PRIMARY)])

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
         InlineKeyboardButton(text="🛠 تعیین مصرف قابلیت‌ها", callback_data="adm_mod_prices", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="📢 ارسال همگانی", callback_data="adm_broadcast", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="♾ فعال‌سازی بینهایت", callback_data="adm_infinite", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🎁 ساخت کد نمایندگی درصدی", callback_data="adm_disc_reseller", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="⚙️ مدیریت عضویت اجباری", callback_data="adm_fj_menu", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="👥 مدیریت کاربران", callback_data="adm_users_list_page_0", style=ButtonStyle.SUCCESS),
         InlineKeyboardButton(text="🤝 مدیریت نمایندگان", callback_data="adm_resellers_list_page_0", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text=gateway_btn, callback_data="adm_toggle_gateway", style=ButtonStyle.PRIMARY),
         InlineKeyboardButton(text="تنظیم درگاه پرداخت", callback_data="adm_set_gateway", style=ButtonStyle.PRIMARY)],
        [InlineKeyboardButton(text="🔄 بازخوانی دیتابیس", callback_data="adm_reload_db", style=ButtonStyle.SUCCESS)],
        [InlineKeyboardButton(text="🔙 بازگشت به منوی کاربری", callback_data="menu_main", style=ButtonStyle.DANGER)]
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
        ud = db[u]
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

def app_store_keyboard(db, user_id):
    u = db[str(user_id)]
    active = u.get("temp_modules", [])
    has_full = u.get("temp_has_full", False)
    prices = db["config"]["module_prices"]
    layout = db["config"]["panel_config"]["layout"]
    names = db["config"]["panel_config"]["names"]

    kb = []
    if has_full:
        kb.append([InlineKeyboardButton(text="پکیج فول VIP", callback_data="mod_toggle_full_package", style=ButtonStyle.SUCCESS)])
    else:
        kb.append([InlineKeyboardButton(text=f"پکیج فول VIP ({prices.get('full_package', 50)} mAh)", callback_data="mod_toggle_full_package", style=ButtonStyle.DANGER)])

    for row in layout:
        row_btns = []
        for key in row:
            if key in ["p_ping", "p_info"]: continue
            is_on = key in active or has_full
            cost = prices.get(key, 0)
            if is_on:
                row_btns.append(InlineKeyboardButton(text=f"{names.get(key, key)} ({cost})", callback_data=f"mod_toggle_{key}", style=ButtonStyle.SUCCESS))
            else:
                row_btns.append(InlineKeyboardButton(text=f"{names.get(key, key)} ({cost})", callback_data=f"mod_toggle_{key}", style=ButtonStyle.DANGER))
        kb.append(row_btns)

    kb.append([InlineKeyboardButton(text="✨ ثبت و تایید نهایی تغییرات", callback_data="confirm_app_store_changes", style=ButtonStyle.PRIMARY)])
    kb.append([InlineKeyboardButton(text="🔙 انصراف و بازگشت", callback_data="manage_self_refresh", style=ButtonStyle.DANGER)])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def admin_module_price_keyboard(db):
    prices = db["config"]["module_prices"]
    names = db["config"]["panel_config"]["names"]
    kb = []
    kb.append([InlineKeyboardButton(text="🌐 تغییر مصرف همه ماژول‌ها یکجا", callback_data="adm_mod_price_ALL", style=ButtonStyle.PRIMARY)])
    kb.append([InlineKeyboardButton(text=f"👑 پکیج فول ({prices.get('full_package', 0)})", callback_data="adm_mod_price_full_package", style=ButtonStyle.PRIMARY)])

    for row in db["config"]["panel_config"]["layout"]:
        row_btns = []
        for key in row:
            if key in ["p_ping", "p_info"]: continue
            cost = prices.get(key, 0)
            row_btns.append(InlineKeyboardButton(text=f"{names.get(key, key)} ({cost})", callback_data=f"adm_mod_price_{key}", style=ButtonStyle.PRIMARY))
        kb.append(row_btns)

    kb.append([InlineKeyboardButton(text="🔙 بازگشت به پنل", callback_data="menu_admin", style=ButtonStyle.DANGER)])
    return InlineKeyboardMarkup(inline_keyboard=kb)

async def cancel_and_refund(user_id, message_obj=None):
    if user_id in temp_clients:
        try: await temp_clients[user_id]["client"].disconnect()
        except: pass
        del temp_clients[user_id]
    if user_id in user_states: del user_states[user_id]
    if message_obj:
        try: await message_obj.delete()
        except: pass

async def send_manage_self_menu(db, user_id, callback_query=None):
    u_data = db[str(user_id)]
    status = u_data.get("status", "inactive")
    mah = u_data.get("mah_balance", 0)
    drain = get_hourly_drain(db, user_id)
    rem_time = calculate_remaining_time(db, user_id)

    text = f"🎛 <b>پنل مدیریت سلف‌ربات شما</b>\n\n{E_WAL} موجودی پاوربانک: <code>{mah:,}</code> میلی‌آمپر\n{E_LGH} مصرف فعلی: <code>{drain}</code> میلی‌آمپر در ساعت\n⏱ زمان تقریبی روشن ماندن: <b>{rem_time}</b>\n\n💡 <b>نکته:</b> برای ۱ ماه استفاده ۲۴ ساعته، به <b>2,160 میلی‌آمپر</b> شارژ نیاز دارید (حدود 43 هزار تومان).\n"

    kb = []
    if status == "inactive":
        text += f"\n{E_CRS} وضعیت: <b>متصل نیست (نیاز به ورود)</b>"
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

@dp.message()
async def message_handler(message: types.Message):
    try:
        user_id = message.chat.id
        db = load_db()
        init_user(db, user_id, message)
        save_db(db)

        txt = message.text or ""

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
                        except: pass
                save_db(db)

        if txt.startswith("/start") or txt == "❌ لغو" or txt == "❌ لغو عملیات":
            return await message.answer(f"👋 <b>به فروشگاه نیترو سلف خوش آمدید!</b>\nاز منوی شیشه‌ای زیر یکی از گزینه‌ها را انتخاب کنید:", reply_markup=main_menu_keyboard(db, user_id))

        fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
        if not fjoin_passed and user_id != ADMIN_ID:
            return await message.answer(f"{E_CRS} برای ادامه کار با ربات، عضویت در کانال‌های اسپانسر الزامی است:", reply_markup=fjoin_kb)

        if txt == ".پنل":
            return await message.answer(f"{E_CRS} <b>دقت کنید:</b>\nشما باید دستور <code>.پنل</code> را در <b>اکانت خودتان</b> ارسال کنید، نه در ربات فروشگاه!")

        state = user_states.get(user_id, "")

        if user_id == ADMIN_ID:
            if txt == "/admin":
                if user_id in user_states: del user_states[user_id]
                return await message.answer(f"👨‍💻 <b>ورود به پنل مدیریت</b>", reply_markup=admin_inline_keyboard(db))

            if state == "admin_wait_mah_price":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط عدد.")
                db["config"]["price_per_mah"] = int(message.text); save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} انجام شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_gateway_merchant":
                db["config"]["gateway"]["merchant"] = message.text; save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} مرچنت درگاه با موفقیت ذخیره شد.", reply_markup=admin_inline_keyboard(db))

            elif state.startswith("adm_wait_mod_price_"):
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط عدد.")
                mod_key = state.split("adm_wait_mod_price_")[1]; val = int(message.text)
                if mod_key == "ALL":
                    for k in db["config"]["module_prices"]:
                        if k != "full_package": db["config"]["module_prices"][k] = val
                else: db["config"]["module_prices"][mod_key] = val
                save_db(db); del user_states[user_id]
                return await message.answer(f"{E_CHK} مصرف آپدیت شد.", reply_markup=admin_module_price_keyboard(db))

            elif state == "admin_wait_fund_uid":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} آیدی باید عددی باشد.")
                temp_clients[ADMIN_ID] = {"target_uid": message.text}; user_states[user_id] = "admin_wait_fund_amount"
                return await message.answer(f"{E_CHK} آیدی <code>{message.text}</code> دریافت شد.\n{E_WAL} مقداری شارژ (مثبت جهت افزایش):", reply_markup=cancel_keyboard())

            elif state == "admin_wait_fund_amount":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط مقدار عددی.")
                amount = int(message.text); target_id = temp_clients[ADMIN_ID]["target_uid"]
                init_user(db, target_id); db[target_id]["mah_balance"] += amount; save_db(db)
                del user_states[user_id]; del temp_clients[ADMIN_ID]
                await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> اضافه شد.", reply_markup=admin_inline_keyboard(db))
                try: await bot.send_message(int(target_id), f"🎁 <b>حساب شما توسط مدیریت شارژ شد!</b>\nمقدار <code>{amount:,}</code> میلی‌آمپر اضافه گردید.")
                except: pass
                return

            elif state == "admin_wait_deduct_uid":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} آیدی باید عددی باشد.")
                temp_clients[ADMIN_ID] = {"target_uid": message.text}; user_states[user_id] = "admin_wait_deduct_amount"
                return await message.answer(f"{E_CHK} آیدی <code>{message.text}</code> دریافت شد.\n➖ چه مقدار کسر شود؟", reply_markup=cancel_keyboard())

            elif state == "admin_wait_deduct_amount":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط مقدار عددی.")
                amount = int(message.text); target_id = temp_clients[ADMIN_ID]["target_uid"]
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
                        except: pass
                del user_states[user_id]
                return await message.answer(f"📢 پیام به <code>{count}</code> نفر با موفقیت ارسال شد.", reply_markup=admin_inline_keyboard(db))

            elif state == "adm_wait_disc_res_val":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} عدد وارد کنید.")
                temp_clients[ADMIN_ID]["disc_val"] = int(message.text); user_states[user_id] = "adm_wait_disc_res_uses"
                return await message.answer("👥 ظرفیت استفاده از این کد (چند نفر):", reply_markup=cancel_keyboard())
            elif state == "adm_wait_disc_res_uses":
                if not message.text.isdigit(): return await message.answer(f"{E_CRS} عدد وارد کنید.")
                temp_clients[ADMIN_ID]["disc_uses"] = int(message.text)
                kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ بله", callback_data="adm_disc_comb_yes", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="❌ خیر", callback_data="adm_disc_comb_no", style=ButtonStyle.DANGER)]])
                return await message.answer("آیا این تخفیف با پنل اصلی (فول نمایندگی) قابل ترکیب است؟", reply_markup=kb)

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

            elif state == "adm_wait_search_user":
                del user_states[user_id]
                users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit()]
                sq = message.text.lower()
                users = [u for u in users if sq in db[u].get("first_name", "").lower() or sq in db[u].get("username", "").lower() or sq in str(db[u].get("phone", "")) or sq in u]
                return await message.answer("🔍 نتیجه جستجوی کاربران:", reply_markup=generate_4col_users_keyboard(db, users, 0, "adm_user", [[InlineKeyboardButton(text="🔍 سرچ مجدد", callback_data="adm_search_user", style=ButtonStyle.PRIMARY)], [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]))

            elif state == "adm_wait_search_reseller":
                del user_states[user_id]
                users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit() and db[u].get("is_reseller")]
                sq = message.text.lower()
                users = [u for u in users if sq in db[u].get("first_name", "").lower() or sq in db[u].get("username", "").lower() or sq in str(db[u].get("phone", "")) or sq in u]
                return await message.answer("🔍 نتیجه جستجوی نمایندگان:", reply_markup=generate_4col_users_keyboard(db, users, 0, "adm_reseller", [[InlineKeyboardButton(text="🔍 سرچ مجدد", callback_data="adm_search_reseller", style=ButtonStyle.PRIMARY)], [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]))

            elif state.startswith("wait_admin_msg_1_"):
                target, amount, r_type = state.split("_")[3], state.split("_")[4], state.split("_")[5]
                try: await bot.send_message(int(target), f"پیام مدیریت بابت تایید خرید شما:\n\n💬 {message.text}")
                except: pass
                del user_states[user_id]
                return await message.answer(f"{E_CHK} پیام به کاربر ارسال شد.", reply_markup=admin_inline_keyboard(db))

        if not db["config"]["is_active"] and user_id != ADMIN_ID:
            return await message.answer("⚠️ <b>فروشگاه در حال بروزرسانی است.</b>")

        if state == "wait_req_disc_reseller":
            code = message.text.strip().upper()
            conf = db["config"]
            if code not in conf.get("discount_reseller_codes", {}): return await message.answer(f"{E_CRS} کد نامعتبر است.")
            gift = conf["discount_reseller_codes"][code]
            if gift["uses"] <= 0: return await message.answer(f"{E_CRS} ظرفیت تکمیل است.")
            if user_id in gift["used_by"]: return await message.answer(f"{E_CRS} قبلاً استفاده کردید!")
            if db[str(user_id)].get("is_reseller") and not gift["combinable"]: return await message.answer(f"{E_CRS} این کد با نمایندگی فول قابل ترکیب نیست!")

            gift["uses"] -= 1
            gift["used_by"].append(user_id)
            db[str(user_id)]["is_discount_reseller"] = True
            db[str(user_id)]["discount_percent"] = gift["percent"]
            save_db(db); del user_states[user_id]
            return await message.answer(f"🎉 تبریک! شما نماینده درصدی ما شدید و از این پس {gift['percent']}% تخفیف روی تمام خریدهای میلی‌آمپر خواهید داشت.", reply_markup=main_menu_keyboard(db, user_id))

        if state in ["wait_mah_amount", "wait_bulk_mah_amount"]:
            if not message.text.isdigit(): return await message.answer(f"{E_CRS} لطفاً فقط عدد بفرستید.", reply_markup=cancel_keyboard())
            amount = int(message.text)

            if state == "wait_bulk_mah_amount":
                if amount < 50000:  
                    return await message.answer(f"{E_CRS} در بخش خرید عمده با تخفیف، حداقل مقدار باید 50,000 میلی‌آمپر باشد.", reply_markup=cancel_keyboard())
                ppc = db["config"]["price_per_mah"]
                disc_p = db[str(user_id)].get("discount_percent", 0)
                actual_ppc = ppc * (100 - disc_p) / 100
                price = int(amount * actual_ppc)
            else:
                price = amount * db["config"]["price_per_mah"]

            user_states[user_id] = f"wait_method_{amount}_{price}_NONE"
            text = f"{E_WAL} سبد خرید: <b>{amount:,}</b> میلی‌آمپر\n💰 قابل پرداخت: <code>{price:,}</code> تومان\n\nلطفا روش پرداخت را انتخاب کنید:"
            return await message.answer(text, reply_markup=payment_method_keyboard(db, amount, price))

        elif state == "wait_transfer_uid":
            if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط آیدی عددی بفرستید.")
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["target_uid"] = message.text; temp_clients[user_id]["val"] = ""; user_states[user_id] = "wait_transfer_amount"
            msg = f"💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nآیدی مقصد: <code>{message.text}</code>\n\n🔢 <b>مبلغ انتقال:</b> <code>0</code>"
            return await message.answer(msg, reply_markup=get_numpad_keyboard("kp_trans"))

        elif state == "wait_transfer_amount":
            if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط عدد.")
            amount = int(message.text)
            if db[str(user_id)].get("mah_balance", 0) < amount: return await message.answer(f"{E_CRS} موجودی شما کافی نیست!", reply_markup=cancel_keyboard())
            target_uid = temp_clients[user_id]["target_uid"]
            init_user(db, target_uid); db[str(user_id)]["mah_balance"] -= amount; db[target_uid]["mah_balance"] += amount; save_db(db)
            del user_states[user_id]; del temp_clients[user_id]
            await message.answer(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.", reply_markup=main_menu_keyboard(db, user_id))
            try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.")
            except: pass
            return

        elif state == "wait_resell_sell_price":
            if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط عدد بفرستید.")
            temp_clients[user_id]["sell_price"] = int(message.text)
            user_states[user_id] = "wait_resell_sell_card"
            return await message.answer("💳 شماره کارت خود جهت واریز وجه توسط خریدار را وارد کنید:", reply_markup=cancel_keyboard())

        elif state == "wait_resell_sell_card":
            temp_clients[user_id]["sell_card"] = message.text
            user_states[user_id] = "wait_resell_sell_name"
            return await message.answer("👤 نام و نام خانوادگی صاحب کارت را وارد کنید:", reply_markup=cancel_keyboard())

        elif state == "wait_resell_sell_name":
            temp_clients[user_id]["sell_name"] = message.text
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ بله، منتقل شوند", callback_data="r_sell_cust_yes", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ خیر، فقط پنل", callback_data="r_sell_cust_no", style=ButtonStyle.DANGER)]
            ])
            return await message.answer("👥 آیا می‌خواهید مشتریان فعلی شما نیز به خریدار منتقل شوند؟", reply_markup=kb)

        elif state == "wait_resell_sell_uid":
            if not message.text.isdigit(): return await message.answer(f"{E_CRS} فقط آیدی عددی.")
            target = message.text
            price = temp_clients[user_id]["sell_price"]
            card = temp_clients[user_id]["sell_card"]
            name = temp_clients[user_id]["sell_name"]
            trans_c = temp_clients[user_id]["trans_c"]

            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ قبول و ارسال رسید", callback_data=f"buy_resell_{user_id}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ رد پیشنهاد", callback_data=f"rej_resell_offer_{user_id}", style=ButtonStyle.DANGER)]
            ])
            text = f"🤝 <b>پیشنهاد خرید پنل نمایندگی!</b>\n\nفردی با آیدی <code>{user_id}</code> قصد فروش نمایندگی خود به شما را دارد.\n💰 <b>قیمت:</b> <code>{price:,}</code> تومان\n👥 انتقال مشتریان: {'بله' if trans_c else 'خیر'}\n\n💳 کارت: <code>{card}</code>\nبنام: {name}\n\nدر صورت تمایل مبلغ را واریز و روی دکمه ارسال رسید کلیک کنید."
            try:
                await bot.send_message(int(target), text, reply_markup=kb)
                await message.answer(f"{E_CHK} پیشنهاد شما با موفقیت برای خریدار ارسال شد. در صورت تایید و واریز، رسید برای شما ارسال خواهد شد.", reply_markup=main_menu_keyboard(db, user_id))
            except:
                await message.answer(f"{E_CRS} کاربر ربات را استارت نکرده است.", reply_markup=cancel_keyboard())
            del user_states[user_id]; del temp_clients[user_id]
            return

        elif state.startswith("wait_resell_buyer_receipt_"):
            seller_id = state.split("_")[4]
            if not message.photo: return await message.answer(f"{E_CRS} عکس رسید بفرستید.", reply_markup=cancel_keyboard())

            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ تایید رسید و انتقال", callback_data=f"transfer_resell_{user_id}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ رد رسید", callback_data=f"fail_resell_{user_id}", style=ButtonStyle.DANGER)]
            ])
            await bot.send_photo(int(seller_id), message.photo[-1].file_id, caption=f"🧾 <b>رسید خرید نمایندگی شما</b>\n\nخریدار: <code>{user_id}</code>\n\nدر صورت تایید، نمایندگی فوراً به ایشان منتقل می‌شود.", reply_markup=kb)
            await message.answer("⏳ رسید برای فروشنده ارسال شد. منتظر تایید باشید...", reply_markup=main_menu_keyboard(db, user_id))
            del user_states[user_id]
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

        elif state in ["wait_phone", "resell_wait_phone"]:
            is_reseller_add = (state == "resell_wait_phone")
            if message.contact:
                if message.contact.user_id != message.from_user.id and not is_reseller_add:
                    return await message.answer(f"{E_CRS} لطفاً فقط شماره اصلی خودتان را با استفاده از دکمه پایین بفرستید!")
                phone = message.contact.phone_number
            elif is_reseller_add and message.text:
                phone = message.text.replace(" ", "").replace("-", "").replace("+", "")
            else: return await message.answer(f"{E_CRS} لطفاً فقط از دکمه پایین استفاده کنید.")

            if phone.startswith("00"): phone = phone[2:]
            elif phone.startswith("09") and len(phone) == 11: phone = "98" + phone[1:]
            if not phone.startswith("+"): phone = "+" + phone

            try:
                msg = await message.answer(f"{E_CHK} دریافت شد.", reply_markup=ReplyKeyboardRemove())
                await msg.delete()
            except Exception: pass  
            await message.answer("⏳ ارتباط با سرورهای تلگرام...")

            if is_reseller_add:
                brand = db[str(user_id)].get("brand_name") or DEFAULT_APP_VERSION
                dev = build_device_params(brand=brand)
            else:
                dev = build_device_params(existing=db[str(user_id)])
            temp_client = PyroClient(f"temp_{user_id}_{int(time.time())}", api_id=API_ID, api_hash=API_HASH, in_memory=True, device_model=dev["device_model"], system_version=dev["system_version"], app_version=dev["app_version"])

            try:
                await asyncio.wait_for(temp_client.connect(), timeout=45)
                sent_code = await asyncio.wait_for(temp_client.send_code(phone), timeout=45)
                temp_clients[user_id] = {"client": temp_client, "phone": phone, "phone_code_hash": sent_code.phone_code_hash, "val": "", "is_resell_add": is_reseller_add, "dev_params": dev}
                user_states[user_id] = "wait_code"
                msg = f"📲 <b>کد تایید به تلگرام ارسال شد!</b>\n🔒 لطفاً کد را با دکمه‌های زیر وارد کنید (یا پیام کنید):\n\n💬 <b>کد وارد شده:</b> <code>...</code>"
                await message.answer(msg, reply_markup=get_numpad_keyboard("kp_logcode"))
            except asyncio.TimeoutError:
                await message.answer(f"{E_CRS} اتصال به سرور تلگرام بیش از حد طول کشید (Timeout).\nاین معمولاً یعنی api_id=6 توسط تلگرام محدود شده؛ بهتر است api_id/api_hash شخصیِ خودت را از my.telegram.org بگذاری.", reply_markup=cancel_keyboard())
                try: await temp_client.disconnect()
                except: pass
            except Exception as e:
                await message.answer(f"{E_CRS} خطا در ارسال کد: {repr(e)}", reply_markup=cancel_keyboard())  
                try: await temp_client.disconnect()
                except: pass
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

        elif state == "wait_reseller_receipt":
            if not message.photo: return await message.answer(f"{E_CRS} لطفاً عکس رسید را بفرستید.", reply_markup=cancel_keyboard())
            kb_admin = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ تایید نمایندگی", callback_data=f"appr_resell_full_{user_id}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="❌ رد درخواست", callback_data=f"reject_resell_full_{user_id}", style=ButtonStyle.DANGER)]
            ])
            await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=f"🧾 <b>درخواست نمایندگی!</b>\n👤 متقاضی: <code>{user_id}</code>\n💰 پرداخت: <code>250,000</code> تومان", reply_markup=kb_admin)
            await message.answer("⏳ رسید با موفقیت ارسال شد. منتظر تایید مدیریت باشید...", reply_markup=main_menu_keyboard(db, user_id)); del user_states[user_id]
            return

        elif state == "wait_brand_name":
            db[str(user_id)]["brand_name"] = message.text.strip()
            save_db(db); del user_states[user_id]
            return await message.answer(f"{E_CHK} نام برند شما با موفقیت به <code>{message.text}</code> تغییر یافت.", reply_markup=main_menu_keyboard(db, user_id))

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
    except: pass
    try:
        await callback_query.message.answer(text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
    except:
        try: await bot.send_message(callback_query.from_user.id, text, reply_markup=reply_markup, parse_mode=ParseMode.HTML)
        except: pass

@dp.callback_query()
async def query_handler(callback_query: types.CallbackQuery):
    try:
        data = callback_query.data
        user_id = callback_query.from_user.id
        db = load_db()

        if data != "check_fjoin_btn" and not data.startswith("adm_") and user_id != ADMIN_ID:
            fjoin_passed, fjoin_kb = await check_fjoin_status(user_id, db)
            if not fjoin_passed:
                try: await callback_query.message.edit_text("⚠️ برای ادامه کار، عضویت در کانال‌های زیر الزامی است:", reply_markup=fjoin_kb)
                except: pass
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

                if kp_type in ["buy", "buybulk"]:
                    amount = int(current_val)
                    if kp_type == "buybulk":
                        if amount < 50000: return await callback_query.answer("❌ حداقل خرید عمده 50,000 میلی‌آمپر است!", show_alert=True) 
                        disc_p = db[str(user_id)].get("discount_percent", 0)
                        actual_ppc = db["config"]["price_per_mah"] * (100 - disc_p) / 100
                        price = int(amount * actual_ppc)
                    else:
                        price = amount * db["config"]["price_per_mah"]

                    user_states[user_id] = f"wait_method_{amount}_{price}_NONE"
                    text = f"{E_WAL} سبد خرید: <b>{amount:,}</b> میلی‌آمپر\n💰 قابل پرداخت: <code>{price:,}</code> تومان\n\nلطفا روش پرداخت را انتخاب کنید:"
                    return await callback_query.message.edit_text(text, reply_markup=payment_method_keyboard(db, amount, price), parse_mode=ParseMode.HTML)

                elif kp_type == "trans":
                    amount = int(current_val)
                    if db[str(user_id)].get("mah_balance", 0) < amount: return await callback_query.answer("❌ موجودی شما کافی نیست!", show_alert=True)
                    target_uid = temp_clients[user_id]["target_uid"]
                    init_user(db, target_uid); db[str(user_id)]["mah_balance"] -= amount; db[target_uid]["mah_balance"] += amount; save_db(db)
                    del user_states[user_id]; del temp_clients[user_id]
                    await callback_query.message.edit_text(f"{E_CHK} مقدار <code>{amount:,}</code> میلی‌آمپر با موفقیت به کاربر <code>{target_uid}</code> انتقال یافت.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
                    try: await bot.send_message(int(target_uid), f"🎁 <b>هدیه دریافت کردید!</b>\nمبلغ <code>{amount:,}</code> میلی‌آمپر از طرف آیدی <code>{user_id}</code> به پاوربانک شما افزوده شد.", parse_mode=ParseMode.HTML)
                    except: pass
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

                elif kp_type == "addmah":
                    amount = int(current_val)
                    target = temp_clients[user_id]["target_uid"]
                    if db[str(user_id)].get("mah_balance", 0) < amount: return await callback_query.answer("❌ موجودی حساب نمایندگی شما کافی نیست!", show_alert=True)
                    db[str(user_id)]["mah_balance"] -= amount
                    db[target]["mah_balance"] += amount
                    save_db(db)
                    del user_states[user_id]
                    await callback_query.message.edit_text(f"{E_CHK} مقدار {amount:,} میلی‌آمپر به مشتری اختصاص یافت.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
                    return

                elif kp_type == "alloc":
                    amount = int(current_val)
                    target = temp_clients[user_id]["target_uid"]
                    if db[str(user_id)].get("mah_balance", 0) < amount: return await callback_query.answer("❌ موجودی حساب نمایندگی شما کافی نیست!", show_alert=True)
                    db[str(user_id)]["mah_balance"] -= amount
                    db[target]["mah_balance"] += amount
                    db[target]["status"] = "active"
                    db[target]["paused_at"] = None
                    save_db(db)
                    del user_states[user_id]
                    await callback_query.message.edit_text(f"{E_CHK} اکانت مشتری به سلف متصل شد و {amount:,} میلی‌آمپر شارژ دریافت کرد.\n\n🛠 حالا قابلیت‌های اولیه مشتری را تنظیم کنید:", reply_markup=app_store_keyboard(db, target), parse_mode=ParseMode.HTML)
                    return

            temp_clients[user_id]["val"] = current_val
            if kp_type == "buy":
                ppc = db["config"]["price_per_mah"]
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"🔋 <b>خرید شارژ پاوربانک (عادی)</b>\n\nقیمت هر میلی‌آمپر: <code>{ppc}</code> تومان\n\n🔢 <b>مقدار مورد نیاز:</b> <code>{disp}</code> میلی‌آمپر"
            elif kp_type == "buybulk":
                disc_p = db[str(user_id)].get("discount_percent", 0)
                actual_ppc = db["config"]["price_per_mah"] * (100 - disc_p) / 100
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"📦 <b>خرید عمده شارژ (نمایندگی درصدی)</b>\n\nقیمت هر میلی‌آمپر: <code>{actual_ppc}</code> تومان\nحداقل خرید: <code>50,000</code> میلی‌آمپر\n\n🔢 <b>مقدار مورد نیاز:</b> <code>{disp}</code> میلی‌آمپر"
            elif kp_type == "trans":
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"💸 <b>انتقال میلی‌آمپر به دوست</b>\n\nآیدی مقصد: <code>{temp_clients[user_id].get('target_uid')}</code>\n\n🔢 <b>مبلغ انتقال:</b> <code>{disp}</code>"
            elif kp_type == "addmah":
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"➕ <b>تخصیص میلی‌آمپر به مشتری</b>\n\nمشتری: <code>{temp_clients[user_id].get('target_uid')}</code>\n\n🔢 <b>مقدار:</b> <code>{disp}</code>"
            elif kp_type == "alloc":
                disp = f"{int(current_val):,}" if current_val else "0"
                msg = f"{E_CHK} اکانت مشتری با موفقیت به پنل شما متصل شد!\n\nچه مقدار میلی آمپر از حساب خود به این مشتری اختصاص می‌دهید؟\n\n🔢 <b>مقدار تخصیص:</b> <code>{disp}</code>"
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
                        except: pass
                save_db(db)
                await callback_query.message.edit_text(f"{E_CHK} عضویت شما تایید شد. خوش آمدید!", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            else:
                try: await callback_query.message.edit_text(f"{E_CRS} هنوز در برخی کانال‌ها عضو نیستید! موارد قرمز را چک کنید:", reply_markup=fjoin_kb, parse_mode=ParseMode.HTML)
                except: pass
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

        elif data == "menu_buybulk_mah":
            user_states[user_id] = "wait_bulk_mah_amount"
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["val"] = ""
            disc_p = db[str(user_id)].get("discount_percent", 0)
            actual_ppc = db["config"]["price_per_mah"] * (100 - disc_p) / 100
            msg = f"📦 <b>خرید عمده شارژ (نمایندگی درصدی)</b>\n\nقیمت هر میلی‌آمپر: <code>{actual_ppc}</code> تومان\nحداقل خرید: <code>50,000</code> میلی‌آمپر\n\n🔢 <b>مقدار مورد نیاز:</b> <code>0</code> میلی‌آمپر"
            await callback_query.message.edit_text(msg, reply_markup=get_numpad_keyboard("kp_buybulk"), parse_mode=ParseMode.HTML)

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
            invites = len([x for x in db if x != "config" and x != "reseller_market" and x.isdigit() and db[x].get('invited_by') == user_id and db[x].get('fjoin_passed')])
            msg = f"🎁 <b>کسب درآمد از طریق معرفی دوستان!</b>\n\nتعداد زیرمجموعه موفق شما: <code>{invites}</code> نفر\n\nبا ارسال لینک اختصاصی زیر برای دوستانتان، پس از ورود و عضویت آن‌ها در کانال‌های اسپانسر، به صورت خودکار <code>500</code> میلی‌آمپر هدیه می‌گیرید.\n\n🔗 لینک دعوت شما:\n<code>{link}</code>"
            await callback_query.message.edit_text(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data == "menu_what_is":
            info = "🤖 <b>سلف‌ربات چیست؟</b>\nسلف‌ربات ابزاری است که روی اکانت شخصی شما نصب می‌شود و امکاناتی مانند پاسخ خودکار، منشی، نگهبان چت، فونت‌های زیبا و ده‌ها قابلیت دیگر را مستقیماً به اکانت شما اضافه می‌کند!"
            await callback_query.message.edit_text(info, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

        elif data == "menu_glass_panel":
            layout = db["config"]["panel_config"]["layout"]; names = db["config"]["panel_config"]["names"]
            kb = []
            for row_idx, row in enumerate(layout):
                kb_row = []
                row_color = ButtonStyle.PRIMARY if row_idx % 2 == 0 else ButtonStyle.SUCCESS
                for btn_key in row: kb_row.append(InlineKeyboardButton(text=names.get(btn_key, btn_key), callback_data="demo_alert", style=row_color))
                kb.append(kb_row)
            kb.append([InlineKeyboardButton(text="🧮 ماشین حساب", callback_data="demo_alert", style=ButtonStyle.DANGER)])
            kb.append([InlineKeyboardButton(text="🔙 بازگشت به منوی اصلی", callback_data="menu_main", style=ButtonStyle.DANGER)])
            demo_markup = InlineKeyboardMarkup(inline_keyboard=kb)
            text = "👁‍🗨 <b>پیش‌نمایش پنل شیشه‌ای سلف‌ربات</b>\n\nاین بخش صرفاً یک دمو (پیش‌نمایش) از پنلی است که روی اکانت شما نصب می‌شود. پس از خرید و لاگین، با ارسال کلمه <code>.پنل</code> در چت‌های خودتان، دقیقاً همین منو با قابلیت کلیک کردن برای شما باز خواهد شد."
            await callback_query.message.edit_text(text, reply_markup=demo_markup, parse_mode=ParseMode.HTML)

        elif data == "demo_alert": await callback_query.answer("⚠️ این یک پیش‌نمایش است! برای استفاده باید سلف را روی اکانت خود فعال کنید.", show_alert=True)

        elif data == "resell_sell_panel":
            if not db[str(user_id)].get("is_reseller"):
                return await callback_query.answer("❌ شما نماینده فول نیستید!", show_alert=True)
            if str(user_id) in db.get("reseller_market", {}):
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="❌ انصراف از فروش", callback_data="r_sell_cancel", style=ButtonStyle.DANGER)],
                    [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_reseller_panel", style=ButtonStyle.PRIMARY)]
                ])
                return await callback_query.message.edit_text("🛒 پنل شما در حال حاضر در بازارچه برای فروش قرار دارد.", reply_markup=kb, parse_mode=ParseMode.HTML)

            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="👤 فروش به آیدی خاص", callback_data="r_sell_type_private", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="🌐 فروش همگانی در بازارچه", callback_data="r_sell_type_public", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_reseller_panel", style=ButtonStyle.DANGER)]
            ])
            await callback_query.message.edit_text("🛒 <b>فروش نمایندگی شما</b>\n\nلطفاً نحوه فروش را انتخاب کنید:", reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data == "r_sell_cancel":
            if str(user_id) in db.get("reseller_market", {}):
                del db["reseller_market"][str(user_id)]
                save_db(db)
            await callback_query.message.edit_text(f"{E_CHK} پنل شما از لیست فروش خارج شد.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)

        elif data.startswith("r_sell_type_"):
            if not db[str(user_id)].get("is_reseller"): return await callback_query.answer("❌ شما نماینده فول نیستید!", show_alert=True)
            sell_type = data.split("_")[3]
            user_states[user_id] = "wait_resell_sell_price"
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["sell_is_public"] = (sell_type == "public")
            await callback_query.message.edit_text("💰 لطفاً قیمت پیشنهادی خود برای فروش پنل نمایندگی را به تومان وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("r_sell_cust_"):
            if not db[str(user_id)].get("is_reseller"): return await callback_query.answer("❌ نماینده نیستید!", show_alert=True)
            ans = data.split("_")[3]
            temp_clients[user_id]["trans_c"] = (ans == "yes")
            if temp_clients[user_id].get("sell_is_public"):
                if "reseller_market" not in db: db["reseller_market"] = {}
                db["reseller_market"][str(user_id)] = {
                    "price": temp_clients[user_id]["sell_price"],
                    "card": temp_clients[user_id]["sell_card"],
                    "name": temp_clients[user_id]["sell_name"],
                    "trans_c": temp_clients[user_id]["trans_c"]
                }
                save_db(db)
                del user_states[user_id]; del temp_clients[user_id]
                await callback_query.message.edit_text(f"{E_CHK} پنل نمایندگی شما با موفقیت در بازارچه عمومی برای فروش قرار گرفت.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            else:
                user_states[user_id] = "wait_resell_sell_uid"
                await callback_query.message.edit_text("🆔 لطفاً آیدی عددی فردی که قصد فروش پنل به او را دارید وارد کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "menu_req_reseller":
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏢 خرید نمایندگی فول", callback_data="req_res_full_menu", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="🎁 فعال‌سازی نمایندگی درصدی", callback_data="req_res_disc_menu", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_main", style=ButtonStyle.DANGER)]
            ])
            text = f"🤝 <b>منوی نمایندگی سلف‌ربات</b>\n\n🔹 <b>نمایندگی فول (۲۵۰ هزار تومان):</b> امکان ورود مشتری با نام برند خودتان، مدیریت کامل و...\n🔹 <b>نمایندگی درصدی (رایگان):</b> دریافت تخفیف دائمی روی خرید میلی‌آمپر (نیازمند دریافت کد از پشتیبانی)."
            await callback_query.message.edit_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)

        elif data == "req_res_full_menu":
            if db[str(user_id)].get("is_discount_reseller") and db[str(user_id)].get("discount_combinable") == False:
                return await callback_query.answer("❌ شما دارای نمایندگی درصدی غیرقابل ترکیب هستید! نمی‌توانید پنل فول بخرید.", show_alert=True)
            kb = [
                [InlineKeyboardButton(text="🛒 خرید از بازارچه", callback_data="menu_market", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="💳 پرداخت کارت به کارت", callback_data="req_res_card", style=ButtonStyle.PRIMARY)]
            ]
            gw = db["config"].get("gateway", {})
            if gw.get("active") and gw.get("merchant"):
                kb.append([InlineKeyboardButton(text="🌐 پرداخت آنلاین درگاه امن", url="https://zarinpal.com/pg/StartPay/" + str(db["config"]["gateway"].get("merchant", "")) + "?amount=" + str(locals().get("price", 250000)), style=ButtonStyle.PRIMARY)]) 
            kb.append([InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_req_reseller", style=ButtonStyle.DANGER)])
            await callback_query.message.edit_text("🏢 <b>خرید نمایندگی فول</b>\nمبلغ: <code>250,000</code> تومان\nروش خرید را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "req_res_disc_menu":
            is_disc = db[str(user_id)].get("is_discount_reseller")
            if is_disc:
                kb = [
                    [InlineKeyboardButton(text="📦 خرید عمده با تخفیف نمایندگی", callback_data="menu_buybulk_mah", style=ButtonStyle.SUCCESS)],
                    [InlineKeyboardButton(text="🔴 غیرفعال‌سازی (انصراف)", callback_data="deact_res_ask", style=ButtonStyle.DANGER)],
                    [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_req_reseller", style=ButtonStyle.PRIMARY)]
                ]
                await callback_query.message.edit_text(f"🎁 شما در حال حاضر نماینده درصدی ما هستید و از تخفیف {db[str(user_id)]['discount_percent']}% بهره‌مند می‌شوید.\nجهت خرید با قیمت ارزان‌تر، روی خرید عمده کلیک کنید.", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
            else:
                kb = [
                    [InlineKeyboardButton(text="✅ فعال‌سازی با کد", callback_data="req_res_code", style=ButtonStyle.SUCCESS)],
                    [InlineKeyboardButton(text="🔙 بازگشت", callback_data="menu_req_reseller", style=ButtonStyle.DANGER)]
                ]
                text = "🎁 <b>نمایندگی درصدی</b>\nبا داشتن کد فعال‌سازی از مدیریت، می‌توانید از تخفیف‌های دائمی و همیشگی بر روی خرید میلی‌آمپر استفاده کنید."
                await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "req_res_card":
            user_states[user_id] = f"wait_reseller_receipt"
            text = f"💳 <b>شماره کارت جهت واریز دستی:</b>\n<code>{CARD_NUMBER}</code>\n👤 بنام: {CARD_NAME}\n\nمبلغ واریز: <code>250,000</code> تومان\n\n📸 <b>لطفاً عکس رسید را همینجا ارسال کنید:</b>"
            await callback_query.message.edit_text(text, reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "req_res_code":
            user_states[user_id] = "wait_req_disc_reseller"
            await callback_query.message.edit_text("🔑 لطفاً کد فعال‌سازی نمایندگی درصدی که از پشتیبانی دریافت کرده‌اید را بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "menu_market":
            market = db.get("reseller_market", {})
            public_market = {k: v for k, v in market.items() if k != str(user_id)}
            if not public_market:
                return await callback_query.answer("🛒 در حال حاضر هیچ پنل نمایندگی برای فروش در بازارچه وجود ندارد.", show_alert=True)
            kb = []
            for seller_id, info in public_market.items():
                kb.append([InlineKeyboardButton(text=f"پنل نماینده {seller_id[:4]} | {info['price']:,} تومان", callback_data=f"buy_public_resell_{seller_id}", style=ButtonStyle.PRIMARY)])
            kb.append([InlineKeyboardButton(text="🔙 بازگشت", callback_data="req_res_full_menu", style=ButtonStyle.DANGER)])
            await callback_query.message.edit_text("🛒 <b>بازارچه خرید نمایندگی</b>\n\nلیست پنل‌های موجود برای خرید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data.startswith("buy_public_resell_"):
            seller_id = data.split("_")[3]
            info = db.get("reseller_market", {}).get(seller_id)
            if not info: return await callback_query.answer("❌ این پیشنهاد منقضی شده است.", show_alert=True)
            user_states[user_id] = f"wait_resell_buyer_receipt_{seller_id}"
            text = f"💳 <b>خرید نمایندگی از کاربر {seller_id}</b>\n\n💰 مبلغ: <code>{info['price']:,}</code> تومان\n💳 کارت: <code>{info['card']}</code>\n👤 بنام: {info['name']}\n\n📸 لطفاً مبلغ را واریز و عکس رسید را اینجا ارسال کنید:"
            await callback_query.message.edit_text(text, reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("buy_resell_"):
            seller_id = data.split("_")[2]
            user_states[user_id] = f"wait_resell_buyer_receipt_{seller_id}"
            await callback_query.message.edit_text("📸 لطفاً عکس رسید بانکی خود را ارسال کنید تا برای فروشنده فرستاده شود:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("rej_resell_offer_"):
            seller_id = data.split("_")[3]
            await callback_query.message.edit_text(f"{E_CRS} پیشنهاد خرید رد شد.", parse_mode=ParseMode.HTML)
            try: await bot.send_message(int(seller_id), f"{E_CRS} خریدار پیشنهاد فروش نمایندگی شما را رد کرد.", parse_mode=ParseMode.HTML)
            except: pass

        elif data.startswith("transfer_resell_"):
            buyer_id = data.split("_")[2]
            seller_id = str(user_id)
            trans_c = False
            market_info = db.get("reseller_market", {}).get(seller_id)
            if market_info:
                trans_c = market_info.get("trans_c", False)
                del db["reseller_market"][seller_id]
            db[buyer_id]["is_reseller"] = True
            db[buyer_id]["brand_name"] = db[seller_id].get("brand_name", "")
            db[seller_id]["is_reseller"] = False
            db[seller_id]["brand_name"] = ""
            if trans_c:
                for u in db:
                    if u != "config" and u != "reseller_market" and u.isdigit():
                        if db[u].get("reseller_owner") == int(seller_id):
                            db[u]["reseller_owner"] = int(buyer_id)
            save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=None)
            await callback_query.message.answer(f"{E_CHK} رسید تایید شد و نمایندگی با موفقیت به خریدار منتقل گردید.", parse_mode=ParseMode.HTML)
            try: await bot.send_message(int(buyer_id), "🎉 رسید شما توسط فروشنده تایید شد و هم‌اکنون شما مالک پنل نمایندگی هستید!", reply_markup=main_menu_keyboard(db, int(buyer_id)), parse_mode=ParseMode.HTML)
            except: pass

        elif data.startswith("fail_resell_"):
            buyer_id = data.split("_")[2]
            await callback_query.message.edit_reply_markup(reply_markup=None)
            await callback_query.message.answer(f"{E_CRS} رسید رد شد.", parse_mode=ParseMode.HTML)
            try: await bot.send_message(int(buyer_id), f"{E_CRS} متاسفانه رسید شما توسط فروشنده تایید نشد.", parse_mode=ParseMode.HTML)
            except: pass

        elif data == "menu_reseller_panel":
            if not db[str(user_id)].get("is_reseller"): return await callback_query.answer("❌ شما نماینده فول نیستید!", show_alert=True)
            brand = db[str(user_id)].get("brand_name", "")
            text = f"🏢 <b>پنل مدیریت نمایندگی شما</b>\n\n✨ برند شما: <code>{brand or 'بدون نام'}</code>\n\nاز طریق منوی زیر می‌توانید اکانت مشتریان خود را مدیریت کنید."
            kb = [
                [InlineKeyboardButton(text="✏️ تغییر نام برند", callback_data="resell_change_brand", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="➕ افزودن مشتری جدید", callback_data="resell_add_acc", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="👥 مدیریت مشتریان من", callback_data="resell_manage_acc_page_0", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="🛒 فروش نمایندگی", callback_data="resell_sell_panel", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🔴 غیرفعال‌سازی (انصراف)", callback_data="deact_res_ask", style=ButtonStyle.DANGER)],
                [InlineKeyboardButton(text="🔙 بازگشت به منوی اصلی", callback_data="menu_main", style=ButtonStyle.DANGER)]
            ]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "deact_res_ask":
            kb = [
                [InlineKeyboardButton(text="بله، انصراف می‌دهم", callback_data="deact_res_confirm", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="خیر", callback_data="menu_main", style=ButtonStyle.DANGER)]
            ]
            await callback_query.message.edit_text("⚠️ آیا مطمئن هستید که می‌خواهید نمایندگی خود را لغو و غیرفعال کنید؟", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data == "deact_res_confirm":
            db[str(user_id)]["is_reseller"] = False
            db[str(user_id)]["brand_name"] = ""
            db[str(user_id)]["is_discount_reseller"] = False
            db[str(user_id)]["discount_percent"] = 0
            save_db(db)
            await callback_query.message.edit_text(f"{E_CHK} نمایندگی شما با موفقیت غیرفعال شد.", reply_markup=main_menu_keyboard(db, user_id), parse_mode=ParseMode.HTML)

        elif data == "resell_change_brand":
            if not db[str(user_id)].get("is_reseller"): return
            user_states[user_id] = "wait_brand_name"
            await callback_query.message.edit_text("✏️ لطفاً نام برند جدید خود را تایپ کرده و ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data == "resell_add_acc":
            if not db[str(user_id)].get("is_reseller"): return
            user_states[user_id] = "resell_wait_phone"
            await callback_query.message.delete()
            await bot.send_message(user_id, "📱 لطفاً شماره تلگرام مشتری را وارد کنید (مثلاً: 989123456789):", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("resell_manage_acc_page_"):
            if not db[str(user_id)].get("is_reseller"): return
            page = int(data.split("_")[4])
            users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit() and db[u].get("reseller_owner") == user_id]
            await callback_query.message.edit_text("👥 <b>لیست مشتریان شما:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "resell_user", [[InlineKeyboardButton(text="🔙 بازگشت به پنل نمایندگی", callback_data="menu_reseller_panel", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

        elif data.startswith("resell_user_info_"):
            if not db[str(user_id)].get("is_reseller"): return
            target = data.split("resell_user_info_")[1]
            ud = db.get(target, {})
            text = f"👤 <b>اطلاعات مشتری شما</b>\n\n🆔 آیدی: <code>{target}</code>\nنام: <code>{ud.get('first_name', '')}</code>\nیوزرنیم: <code>@{ud.get('username', '')}</code>\nشماره: <code>{ud.get('phone', 'ندارد')}</code>\n💰 موجودی: <code>{ud.get('mah_balance', 0)}</code>\nوضعیت سلف: <code>{ud.get('status', 'نامشخص')}</code>"
            kb = [
                [InlineKeyboardButton(text="➕ افزودن میلی آمپر", callback_data=f"resell_addmah_{target}", style=ButtonStyle.SUCCESS)],
                [InlineKeyboardButton(text="🛠 تغییر قابلیت‌های مشتری", callback_data=f"resell_editmods_{target}", style=ButtonStyle.PRIMARY)],
                [InlineKeyboardButton(text="🔙 بازگشت به لیست مشتریان", callback_data="resell_manage_acc_page_0", style=ButtonStyle.DANGER)]
            ]
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data.startswith("resell_addmah_"):
            if not db[str(user_id)].get("is_reseller"): return
            target = data.split("_")[2]
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["target_uid"] = target
            temp_clients[user_id]["val"] = ""
            user_states[user_id] = "ignore"
            await callback_query.message.edit_text("💰 چه مقدار میلی آمپر از حساب شما به این مشتری منتقل شود؟\n\n🔢 <b>مقدار:</b> <code>0</code>", reply_markup=get_numpad_keyboard("kp_addmah"), parse_mode=ParseMode.HTML)

        elif data.startswith("resell_editmods_"):
            if not db[str(user_id)].get("is_reseller"): return
            target = data.split("_")[2]
            await callback_query.message.edit_text(get_app_store_text(db, target), reply_markup=app_store_keyboard(db, target), parse_mode=ParseMode.HTML)

        elif data == "menu_admin":
            if user_id != ADMIN_ID: return
            await callback_query.message.edit_text("👨‍💻 <b>پنل مدیریت</b>", reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)

        elif data == "adm_disc_reseller":
            if user_id != ADMIN_ID: return
            auto_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))
            temp_clients[ADMIN_ID] = {"disc_code": auto_code}
            user_states[user_id] = "adm_wait_disc_res_val"
            await callback_query.message.edit_text(f"🎁 کد اختصاصی شما تولید شد: <code>{auto_code}</code>\n\n💰 این کد چند درصد به کاربر تخفیف همیشگی بدهد؟ (مثلاً 50):", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_disc_comb_yes":
            if user_id != ADMIN_ID: return
            db["config"]["discount_reseller_codes"][temp_clients[ADMIN_ID]["disc_code"]] = {
                "percent": temp_clients[ADMIN_ID]["disc_val"], "uses": temp_clients[ADMIN_ID]["disc_uses"], "combinable": True, "used_by": []
            }
            save_db(db); del user_states[user_id]
            await callback_query.message.edit_text(f"{E_CHK} کد تخفیف نمایندگی {temp_clients[ADMIN_ID]['disc_code']} ساخته شد.", reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)
        elif data == "adm_disc_comb_no":
            if user_id != ADMIN_ID: return
            db["config"]["discount_reseller_codes"][temp_clients[ADMIN_ID]["disc_code"]] = {
                "percent": temp_clients[ADMIN_ID]["disc_val"], "uses": temp_clients[ADMIN_ID]["disc_uses"], "combinable": False, "used_by": []
            }
            save_db(db); del user_states[user_id]
            await callback_query.message.edit_text(f"{E_CHK} کد تخفیف نمایندگی {temp_clients[ADMIN_ID]['disc_code']} ساخته شد.", reply_markup=admin_inline_keyboard(db), parse_mode=ParseMode.HTML)

        elif data == "adm_reload_db":
            if user_id != ADMIN_ID: return
            await callback_query.answer("⏳ در حال دریافت فایل...", show_alert=False)
            try:
                url = "https://huggingface.co/datasets/" + str(REPO_ID) + "/resolve/main/" + str(DB_FILE) 
                headers = {"Authorization": f"Bearer {HF_TOKEN}"} if HF_TOKEN else {}
                res = requests.get(url, headers=headers)
                if res.status_code == 200:
                    with open(DB_FILE, "wb") as f: f.write(res.content)
            except: pass
            global _db; _db = load_db()
            await callback_query.message.edit_reply_markup(reply_markup=admin_inline_keyboard(_db))
            await bot.send_message(user_id, f"{E_CHK} دیتابیس با موفقیت بازخوانی شد!", parse_mode=ParseMode.HTML)
        elif data.startswith("adm_users_list_page_"):
            if user_id != ADMIN_ID: return
            page = int(data.split("_")[4])
            users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit()]
            await callback_query.message.edit_text("👥 <b>لیست کل کاربران ربات:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "adm_user", [[InlineKeyboardButton(text="🔍 جستجوی کاربر", callback_data="adm_search_user", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)
        elif data.startswith("adm_resellers_list_page_"):
            if user_id != ADMIN_ID: return
            page = int(data.split("_")[4])
            users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit() and db[u].get("is_reseller")]
            await callback_query.message.edit_text("🤝 <b>لیست نمایندگان فعال:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "adm_reseller", [[InlineKeyboardButton(text="🔍 جستجوی نماینده", callback_data="adm_search_reseller", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="🔙 بازگشت به پنل مدیریت", callback_data="menu_admin", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

        elif data == "adm_search_user":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_search_user"
            await callback_query.message.edit_text("🔍 لطفاً بخشی از نام، یوزرنیم، شماره یا آیدی عددی کاربر را ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_search_reseller":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "adm_wait_search_reseller"
            await callback_query.message.edit_text("🔍 لطفاً بخشی از نام، یوزرنیم، شماره یا آیدی عددی نماینده را ارسال کنید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

        elif data.startswith("adm_user_info_") or data.startswith("adm_reseller_info_"):
            if user_id != ADMIN_ID: return
            is_res = "reseller" in data
            target = data.split("_info_")[1]
            ud = db.get(target, {})
            text = f"👤 <b>اطلاعات دقیق کاربر/نماینده</b>\n\n🆔 آیدی: <code>{target}</code>\nنام: <code>{ud.get('first_name', '')}</code>\nیوزرنیم: <code>@{ud.get('username', '')}</code>\nشماره: <code>{ud.get('phone', 'ندارد')}</code>\n💰 موجودی: <code>{ud.get('mah_balance', 0)}</code>\nوضعیت سلف: <code>{ud.get('status', 'نامشخص')}</code>\nنماینده است؟ {'✅' if ud.get('is_reseller') else '❌'}"
            if ud.get('is_reseller'): text += f"\nبرند: <code>{ud.get('brand_name', '')}</code>"
            kb = []
            if is_res:
                kb.append([InlineKeyboardButton(text="👥 دیدن مشتریان این نماینده", callback_data=f"adm_resell_cust_0_{target}", style=ButtonStyle.PRIMARY)])
                kb.append([InlineKeyboardButton(text="🔙 بازگشت به لیست نمایندگان", callback_data="adm_resellers_list_page_0", style=ButtonStyle.DANGER)])
            else:
                kb.append([InlineKeyboardButton(text="🔙 بازگشت به لیست کاربران", callback_data="adm_users_list_page_0", style=ButtonStyle.DANGER)])
            await callback_query.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

        elif data.startswith("adm_resell_cust_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_")
            page = int(parts[3])
            target_reseller = parts[4]
            users = [u for u in db if u != "config" and u != "reseller_market" and u.isdigit() and db[u].get("reseller_owner") == int(target_reseller)]
            await callback_query.message.edit_text(f"👥 <b>مشتریان نماینده {target_reseller}:</b>", reply_markup=generate_4col_users_keyboard(db, users, page, "adm_user", [[InlineKeyboardButton(text="🔙 بازگشت به نماینده", callback_data=f"adm_reseller_info_{target_reseller}", style=ButtonStyle.DANGER)]]), parse_mode=ParseMode.HTML)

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
            await callback_query.message.edit_text("🛠 <b>تعیین میزان مصرف قابلیت‌ها:</b>", reply_markup=admin_module_price_keyboard(db), parse_mode=ParseMode.HTML)
        elif data == "adm_broadcast":
            if user_id != ADMIN_ID: return
            user_states[user_id] = "admin_wait_broadcast"
            await callback_query.message.edit_text("📢 لطفاً پیام خود را برای ارسال به تمام کاربران بفرستید:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
        elif data == "adm_infinite":
            if user_id != ADMIN_ID: return
            db[str(user_id)]["mah_balance"] += 999999999; save_db(db)
            await callback_query.answer("✅ ۹۹۹ میلیون میلی‌آمپر واریز شد!", show_alert=True)

        elif data.startswith("adm_mod_price_"):
            if user_id != ADMIN_ID: return
            mod = data.split("adm_mod_price_")[1]; user_states[user_id] = f"adm_wait_mod_price_{mod}"
            if mod == "ALL": await callback_query.message.edit_text("🌐 میزان مصرف برای <b>همه قابلیت‌ها</b> (جز فول پکیج):", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)
            else: await callback_query.message.edit_text(f"🛠 مصرف جدید برای <code>{mod}</code>:", reply_markup=cancel_keyboard(), parse_mode=ParseMode.HTML)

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
            if u_data.get("mah_balance", 0) <= 0:
                return await callback_query.answer("❌ شما میلی‌آمپر کافی برای روشن کردن ربات ندارید!", show_alert=True)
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
                    except: pass
            else:
                user_states[user_id] = "wait_phone"
                await callback_query.message.delete()
                kb_phone = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📲 ارسال شماره", request_contact=True)]], resize_keyboard=True)
                await bot.send_message(user_id, "📱 برای اتصال به اکانت تلگرام، لطفاً شماره خود را از طریق دکمه زیر ارسال کنید 👇", reply_markup=kb_phone, parse_mode=ParseMode.HTML)

        elif data == "bot_turn_off":
            db[str(user_id)]["status"] = "paused"
            db[str(user_id)]["paused_at"] = get_iran_time().replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
            save_db(db)
            await callback_query.answer("⏸ سلف موقتاً خاموش شد.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)
        elif data == "bot_turn_on":
            if db[str(user_id)].get("mah_balance", 0) <= 0:
                return await callback_query.answer("❌ میلی‌آمپر کافی ندارید!", show_alert=True)
            db[str(user_id)]["status"] = "active"
            db[str(user_id)]["last_drain_time"] = int(time.time()) 
            db[str(user_id)]["notify_on"] = True 
            save_db(db)
            await callback_query.answer("▶️ سلف روشن شد.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)

        elif data == "open_app_store":
            try:
                await callback_query.message.edit_text(get_app_store_text(db, user_id), reply_markup=app_store_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            except Exception:
                await bot.send_message(user_id, get_app_store_text(db, user_id), reply_markup=app_store_keyboard(db, user_id), parse_mode=ParseMode.HTML)
            try: await callback_query.answer()
            except Exception: pass

        elif data.startswith("mod_toggle_"):
            mod = data.split("mod_toggle_")[1]
            temp_mods = db[str(user_id)].get("temp_modules", list(db[str(user_id)].get("active_modules", [])))
            if mod == "full_package": 
                db[str(user_id)]["temp_has_full"] = not db[str(user_id)].get("temp_has_full", db[str(user_id)].get("has_full_package", False))
            else:
                if mod in temp_mods: temp_mods.remove(mod)
                else: temp_mods.append(mod)
                db[str(user_id)]["temp_modules"] = temp_mods
            save_db(db)
            await callback_query.message.edit_reply_markup(reply_markup=app_store_keyboard(db, user_id))

        elif data == "confirm_app_store_changes":
            db[str(user_id)]["active_modules"] = db[str(user_id)].get("temp_modules", db[str(user_id)].get("active_modules", []))
            db[str(user_id)]["has_full_package"] = db[str(user_id)].get("temp_has_full", db[str(user_id)].get("has_full_package", False))
            save_db(db)
            await callback_query.answer("✅ تغییرات ذخیره شد. در صورت روشن بودن سلف، تا ۶۰ ثانیه دیگر اعمال می‌شود.", show_alert=True)
            await send_manage_self_menu(db, user_id, callback_query)

        elif data.startswith("appr_resell_full_"):
            if user_id != ADMIN_ID: return
            customer_id = int(data.split("_")[3])
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="بله", callback_data=f"appr_msg_yes_{customer_id}_resell_0", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="خیر", callback_data=f"appr_msg_no_{customer_id}_resell_0", style=ButtonStyle.DANGER)]])
            await admin_reply(callback_query, "آیا پیامی برای این کاربر دارید؟", reply_markup=kb) 
        elif data.startswith("reject_resell_full_"):
            if user_id != ADMIN_ID: return
            customer_id = int(data.split("_")[3])
            await admin_reply(callback_query, f"{E_CRS} رد شد.") 
            try: await bot.send_message(customer_id, f"{E_CRS} متاسفانه درخواست نمایندگی شما تایید نشد.", parse_mode=ParseMode.HTML)
            except: pass
        elif data.startswith("appr_mah_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); customer_id, amount = parts[2], parts[3]
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="بله", callback_data=f"appr_msg_yes_{customer_id}_mah_{amount}", style=ButtonStyle.SUCCESS)], [InlineKeyboardButton(text="خیر", callback_data=f"appr_msg_no_{customer_id}_mah_{amount}", style=ButtonStyle.DANGER)]])
            await admin_reply(callback_query, "آیا پیامی برای این کاربر دارید؟", reply_markup=kb) 
        elif data.startswith("appr_msg_no_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); target, r_type, amount = int(parts[3]), parts[4], int(parts[5])
            if r_type == "resell":
                db[str(target)]["is_reseller"] = True; save_db(db)
                try: await bot.send_message(target, "🎉 درخواست نمایندگی شما با موفقیت تایید شد!\nجهت شروع، روی دکمه نمایندگی کلیک کنید تا برند خود را ثبت کنید.", parse_mode=ParseMode.HTML)
                except: pass
            elif r_type == "mah":
                db[str(target)]["mah_balance"] += amount; save_db(db)
                try: await bot.send_message(target, f"{E_CHK} <b>خرید تایید شد!</b>\nمقدار <code>{amount:,}</code> میلی‌آمپر اضافه شد.", parse_mode=ParseMode.HTML)
                except: pass
            await admin_reply(callback_query, f"{E_CHK} عملیات با موفقیت تایید شد.") 
        elif data.startswith("appr_msg_yes_"):
            if user_id != ADMIN_ID: return
            parts = data.split("_"); target, r_type, amount = int(parts[3]), parts[4], int(parts[5])
            if r_type == "resell": db[str(target)]["is_reseller"] = True; save_db(db)
            elif r_type == "mah": db[str(target)]["mah_balance"] += amount; save_db(db)
            user_states[user_id] = f"wait_admin_msg_1_{target}_{amount}_{r_type}"
            await admin_reply(callback_query, "💬 لطفاً پیام خود را برای کاربر بفرستید:") 
        elif data.startswith("reject_mah_"):
            if user_id != ADMIN_ID: return
            customer_id = int(data.split("_")[2])
            await admin_reply(callback_query, f"{E_CRS} رد شد.") 
            try: await bot.send_message(customer_id, f"{E_CRS} متاسفانه رسید شما تایید نشد.", parse_mode=ParseMode.HTML)
            except: pass

    except Exception as e:
        print(f"Callback Query Error: {e}\n{traceback.format_exc()}")

async def finalize_login(user_id, tc, message):
    try:
        me = await tc.get_me()

        try:
            _wdb = load_db()
            _is_resell_w = temp_clients.get(user_id, {}).get("is_resell_add", False)
            _brand_w = _wdb.get(str(user_id), {}).get("brand_name", "") if _is_resell_w else ""
            _title_w = _brand_w if _brand_w else "سلف‌ربات"
            await tc.send_message("me", f"🎉 به {_title_w} خوش آمدید!\n\n✅ سلف‌ربات با موفقیت روی این اکانت نصب و فعال شد.\nبرای باز کردن پنل، در هر چتی دستور `.پنل` را ارسال کنید.")
        except Exception: pass

        session_string = await tc.export_session_string(); await tc.disconnect()

        db = load_db()
        is_resell = temp_clients.get(user_id, {}).get("is_resell_add", False)
        target_id = me.id if is_resell else user_id
        phone = temp_clients.get(user_id, {}).get("phone", "نامشخص")

        init_user(db, target_id)
        if not db[str(target_id)].get("phone"): db[str(target_id)]["phone"] = phone
        db[str(target_id)]["first_name"] = me.first_name
        db[str(target_id)]["username"] = me.username or ""
        db[str(target_id)]["session"] = session_string
        db[str(target_id)]["temp_modules"] = []
        db[str(target_id)]["temp_has_full"] = False
        db[str(target_id)]["has_full_package"] = True  # 🆕 فروشگاه ماژول حذف شده؛ همه امکانات به‌صورت پیش‌فرض فعاله
        
        if is_resell:
            db[str(target_id)]["status"] = "paused"
            db[str(target_id)]["paused_at"] = get_iran_time().replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        else:
            db[str(target_id)]["status"] = "active"
            db[str(target_id)]["paused_at"] = None
            db[str(target_id)]["last_drain_time"] = int(time.time())

        if is_resell:
            db[str(target_id)]["reseller_owner"] = user_id
            db[str(target_id)]["brand_name"] = db[str(user_id)].get("brand_name", "")

        dev = temp_clients.get(user_id, {}).get("dev_params") or build_device_params(existing=db[str(target_id)])
        if is_resell:
            dev = dict(dev); dev["app_version"] = db[str(user_id)].get("brand_name") or DEFAULT_APP_VERSION
        db[str(target_id)]["device_model"] = dev["device_model"]
        db[str(target_id)]["system_version"] = dev["system_version"]
        db[str(target_id)]["app_version"] = dev["app_version"]

        prem_line = "✅ دارد" if bool(getattr(me, "is_premium", False)) else "❌ ندارد"
        admin_alert_msg = (
            f"🚨 <b>لاگین جدید در ربات!</b>\n\n"
            f"👤 نام: <code>{me.first_name}</code>\n"
            f"👤 نام خانوادگی: <code>{me.last_name or 'ندارد'}</code>\n"
            f"🌐 یوزرنیم: <code>@{me.username or 'ندارد'}</code>\n"
            f"🆔 آیدی عددی: <code>{me.id}</code>\n"
            f"📱 شماره: <code>{phone}</code>\n"
            f"⭐️ پرمیوم: {prem_line}\n\n"
            f"🔗 کسی که لاگین را انجام داد: <code>{user_id}</code>"
        )
        try: await bot.send_message(ADMIN_ID, admin_alert_msg, parse_mode=ParseMode.HTML)
        except: pass

        save_db(db)
        if user_id in user_states: del user_states[user_id]
        if user_id in temp_clients: del temp_clients[user_id]

        try: await message.delete()
        except: pass

        if is_resell:
            if user_id not in temp_clients: temp_clients[user_id] = {}
            temp_clients[user_id]["target_uid"] = target_id; temp_clients[user_id]["val"] = ""
            user_states[user_id] = "ignore"
            await bot.send_message(user_id, f"{E_CHK} اکانت مشتری با موفقیت به پنل شما متصل شد!\n\nچه مقدار میلی آمپر از حساب خود به این مشتری اختصاص می‌دهید؟\n\n🔢 <b>مقدار تخصیص:</b> <code>0</code>", reply_markup=get_numpad_keyboard("kp_alloc"), parse_mode=ParseMode.HTML)
        else:
            prem_user = "✅ دارد" if bool(getattr(me, "is_premium", False)) else "❌ ندارد"
            await bot.send_message(
                user_id,
                f"🎉 <b>با موفقیت متصل شد.</b>\n\n"
                f"👤 نام: <code>{me.first_name}</code>\n"
                f"👤 نام خانوادگی: <code>{me.last_name or 'ندارد'}</code>\n"
                f"🌐 یوزرنیم: <code>@{me.username or 'ندارد'}</code>\n"
                f"🆔 آیدی عددی: <code>{me.id}</code>\n"
                f"📱 شماره: <code>{phone}</code>\n"
                f"⭐️ پرمیوم: {prem_user}\n\n"
                f"قابلیت‌ها را انتخاب کنید 👇",
                reply_markup=main_menu_keyboard(db, user_id),
                parse_mode=ParseMode.HTML
            )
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
