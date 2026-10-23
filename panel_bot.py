import asyncio
import html as html_lib
import json
import os
import time
import traceback
import re

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import (
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    InlineQueryResultArticle, 
    InputTextMessageContent,
    InlineQuery,
    CallbackQuery,
    Message,
    MessageEntity
)

BOT_TOKEN = "8680885746:AAH1r1parJLI_tsJXAvTFyxkcGF1LYVfTW4"

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
DB_FILE = "database.json"
calc_sessions = {}  # محاسبه‌های هر کاربر در ماشین‌حساب پنل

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
    except: pass

def utf16_len(s):
    """محاسبه طول رشته بر اساس استاندارد UTF-16 تلگرام برای آفست‌گیری دقیق"""
    return len(s.encode('utf-16-le')) // 2

def get_expire_text(owner_id, db):
    u = db.get(str(owner_id), {})
    mah = u.get("mah_balance", 0)
    prices = db.get("config", {}).get("module_prices", {})
    if u.get("has_full_package", False): drain = prices.get("full_package", 3)
    else: drain = sum(prices.get(m, 0) for m in u.get("active_modules", []))
    if drain == 0: rem = "نامحدود"
    else:
        hours = mah / drain
        rem = f"{int(hours // 24)} روز و {int(hours % 24)} ساعت"
    return u, mah, drain, rem


def get_expire_keyboard(owner_id, db):
    u, mah, drain, rem = get_expire_text(owner_id, db)
    name = u.get("first_name") or "—"
    username = f"@{u.get('username')}" if u.get("username") else "—"
    kb = [
        [InlineKeyboardButton(text=name, callback_data="noop", style="primary"), InlineKeyboardButton(text="نام", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=username, callback_data="noop", style="primary"), InlineKeyboardButton(text="یوزرنیم", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=str(owner_id), callback_data="noop", style="primary"), InlineKeyboardButton(text="آیدی عددی", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=f"{mah:,} میلی‌آمپر", callback_data="noop", style="primary"), InlineKeyboardButton(text="موجودی", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=f"{drain} میلی‌آمپر/ساعت", callback_data="noop", style="primary"), InlineKeyboardButton(text="نرخ فعلی", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=rem, callback_data="noop", style="primary"), InlineKeyboardButton(text="انقضا", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"back_entry|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_entry_keyboard(owner_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ورود به داشبورد", callback_data=f"enter|{owner_id}", style="success"), 
         InlineKeyboardButton(text="بستن پنل", callback_data=f"close|{owner_id}", style="danger")],
        [InlineKeyboardButton(text="🔋 شارژ من", callback_data=f"p_expire|{owner_id}", style="primary")]
    ])

def get_categories_keyboard(user_id):
    db = load_db()
    try:
        layout = db.get("config", {}).get("panel_config", {}).get("layout", [])
        names = db.get("config", {}).get("panel_config", {}).get("names", {})
        user_data = db.get(str(user_id), {})
        active_modules = user_data.get("active_modules", [])
        has_full_package = user_data.get("has_full_package", False)
        free_modules = ["p_ping", "p_info"] 
        
        kb = []
        for idx, row in enumerate(layout):
            row_style = "primary"
            kb_row = []
            right_btns = []
            for btn_key in row:
                if btn_key == "p_mute":
                    continue
                base_name = "حذف" if btn_key == "p_purge" else names.get(btn_key, btn_key)
                is_locked = False
                if btn_key not in free_modules and not has_full_package and btn_key not in active_modules: 
                    is_locked = True
                
                btn_name = f"🔒 {base_name}" if is_locked else f"『 {base_name} 』"
                btn = InlineKeyboardButton(text=btn_name, callback_data=f"{btn_key}|{user_id}", style=row_style)
                if btn_key == "p_comment":
                    right_btns.append(btn)
                else:
                    kb_row.append(btn)
            kb_row.extend(right_btns)
            if kb_row:
                kb.append(kb_row)
            
        kb.append([
            InlineKeyboardButton(text="✨ ایموجی پریمیوم", callback_data=f"p_premium_emoji|{user_id}", style="primary"),
            InlineKeyboardButton(text="🧮 ماشین حساب", callback_data=f"calc_main|{user_id}", style="primary")
        ])
        kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"back|{user_id}", style="danger")])
        return InlineKeyboardMarkup(inline_keyboard=kb)
    except Exception as e: 
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="خطا در خواندن اطلاعات", callback_data=f"close|{user_id}", style="danger")]])

def get_back_button(owner_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ])

def get_clock_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    name_active = bool(u.get("clock_status"))
    bio_active = bool(u.get("bio_clock_status"))
    
    kb = [
        [InlineKeyboardButton(text=f"ساعت اسم: {'روشن' if name_active else 'خاموش'}", callback_data=f"clock_name_menu|{owner_id}", style="success" if name_active else "danger"),
         InlineKeyboardButton(text=f"ساعت بیو: {'روشن' if bio_active else 'خاموش'}", callback_data=f"clock_bio_menu|{owner_id}", style="success" if bio_active else "danger")],
        [InlineKeyboardButton(text="خاموش کردن هردو", callback_data=f"clock_turn_off|{owner_id}", style="danger")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_font_menu(owner_id, target_type, current_font):
    fonts = {1: "12345", 2: "𝟏𝟐𝟑𝟒𝟓", 3: "¹²³⁴⁵", 4: "₁₂₃₄₅", 5: "۱۲۳۴۵", 6: "❶❷❸❹❺", 7: "①②③④⑤", 8: "𝟙𝟚𝟛𝟜𝟝", 9: "𝟭𝟮𝟯𝟰𝟱", 10: "𝟷𝟸𝟹𝟺𝟻", 11: "１２３４５"}
    kb = []; row = []
    for f_id, f_samp in fonts.items():
        btn_text = f"『 {f_samp} 』" if current_font == f_id else f_samp
        row.append(InlineKeyboardButton(text=btn_text, callback_data=f"setfont|{owner_id}|{target_type}|{f_id}", style="success" if current_font == f_id else "primary"))
        if len(row) == 2:
            kb.append(row); row = []
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"p_clock|{owner_id}", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_calculator_keyboard(owner_id):
    keys = [
        [("7", "primary"), ("8", "primary"), ("9", "primary"), ("÷", "success")],
        [("4", "primary"), ("5", "primary"), ("6", "primary"), ("×", "success")],
        [("1", "primary"), ("2", "primary"), ("3", "primary"), ("-", "success")],
        [("C", "danger"), ("0", "primary"), ("=", "success"), ("+", "success")]
    ]
    kb = []
    for row in keys:
        r_btns = []
        for k, style in row:
            r_btns.append(InlineKeyboardButton(text=k, callback_data=f"calc_act|{owner_id}|{k}", style=style))
        kb.append(r_btns)
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_downloader_menu(owner_id):
    kb = [
        [InlineKeyboardButton(text="📥 دانلودر اینستا، یوتیوب و تیک‌تاک", callback_data=f"dl_type_social|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="📥 دانلودر تلگرام", callback_data=f"dl_type_tg|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_textmode_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    current = u.get("text_mode")
    modes = [("بولد", "بولد"), ("کج", "کج"), ("مونو", "مونو"), ("خط‌خورده", "خط‌خورده"), ("زیرخط", "زیرخط"), ("اسپویلر", "اسپویلر"), ("نقل‌قول", "نقل‌قول"), ("تدریجی", "تدریجی")]
    kb = []; row = []
    for m_id, m_name in modes:
        style = "success" if current == m_id else "primary"
        row.append(InlineKeyboardButton(text=m_name, callback_data=f"set_tmode|{owner_id}|{m_id}", style=style))
        if len(row) == 2:
            kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton(text="❌ خاموش کردن استایل", callback_data=f"set_tmode|{owner_id}|خاموش", style="danger")])
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_guardian_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    g = u.get("guardian_config", {"pv": {"delete": False, "edit": False, "ttl": False}, "group": {"delete": False, "edit": False, "ttl": False}})
    
    def btn_s(val): return "success" if val else "danger"
    def btn_t(val, name): return f"✔ {name}" if val else f"✘ {name}"

    kb = [
        [InlineKeyboardButton(text=btn_t(g["pv"]["delete"], "حذف پیوی"), callback_data=f"guard_tog|{owner_id}|pv|delete", style=btn_s(g["pv"]["delete"])),
         InlineKeyboardButton(text=btn_t(g["pv"]["edit"], "ویرایش پیوی"), callback_data=f"guard_tog|{owner_id}|pv|edit", style=btn_s(g["pv"]["edit"]))],
        [InlineKeyboardButton(text=btn_t(g["group"]["delete"], "حذف گروه"), callback_data=f"guard_tog|{owner_id}|group|delete", style=btn_s(g["group"]["delete"])),
         InlineKeyboardButton(text=btn_t(g["group"]["edit"], "ویرایش گروه"), callback_data=f"guard_tog|{owner_id}|group|edit", style=btn_s(g["group"]["edit"]))],
        [InlineKeyboardButton(text=btn_t(g["pv"]["ttl"], "زماندار پیوی"), callback_data=f"guard_tog|{owner_id}|pv|ttl", style=btn_s(g["pv"]["ttl"]))],
        [InlineKeyboardButton(text="📋 لیست گروه‌های افزوده‌شده", callback_data=f"guard_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_guardian_list_view(owner_id, db):
    targets = db.get(str(owner_id), {}).get("guardian_targets", [])
    if targets:
        lines = "\n".join(f"🔸 <code>{t}</code>" for t in targets)
        body = f"📋 <b>گروه‌های تحت نظارت ({len(targets)}):</b>\n{lines}"
    else:
        body = "📋 لیست خالیه — یعنی نگهبان الان روی <b>همه‌ی گروه‌ها</b> فعاله."
    text = (
        "🛡 <b>لیست گروه‌های نگهبان</b>\n\n"
        f"{body}\n\n"
        "برای اضافه یا حذف کردن گروه فعلی از این لیست:\n"
        "<code>.نگهبان گروه افزودن</code>\n"
        "<code>.نگهبان گروه حذف</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🗑 حذف لیست", callback_data=f"guard_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_guard|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

def get_action_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    current = u.get("action_pv")
    types = [("تایپ", "✍️"), ("ویس", "🎙"), ("عکس", "🖼"), ("ویدیو", "🎥"), ("گرد", "⭕️"), ("سند", "📄"), ("بازی", "🎮"), ("استیکر", "🧩")]
    rows = []
    row = []
    for name, icon in types:
        is_active = current == name
        row.append(InlineKeyboardButton(text=f"{icon} {name}" + (" ✔" if is_active else ""), callback_data=f"action_set|{owner_id}|{name}", style="success" if is_active else "primary"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row: rows.append(row)

    is_online = u.get("always_online_status", False)
    rows.append([InlineKeyboardButton(text="✔ همیشه آنلاین" if is_online else "✘ همیشه آنلاین", callback_data=f"always_online_tog|{owner_id}", style="success" if is_online else "primary")])
    rows.append([InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_action_text(owner_id, db):
    current = db.get(str(owner_id), {}).get("action_pv")
    status_line = f"وضعیت فعلی: <b>{current}</b> ✅" if current else "وضعیت فعلی: <b>خاموش</b>"
    return (
        "🎭 <b>اکشن‌ساز فیک</b>\n\n"
        "هر وقت کسی توی پیوی برات پیام بفرسته، بجاش وانمود می‌شه که داری یه کاری می‌کنی (مثلاً تایپ یا ارسال عکس) — فقط برای پیوی‌هاست.\n\n"
        f"{status_line}\n\n"
        "یکی از حالت‌های زیر رو انتخاب کن:"
    )


def get_locks_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    is_on = u.get("locks_pv", False)
    pv_types = u.get("locks_pv_types", {})

    def t(name): return ("✔ " if pv_types.get(name) else "✘ ") + name
    def s(name): return "success" if pv_types.get(name) else "danger"

    type_names = ["یوزرنیم", "لینک", "هایدلینک", "عکس", "ریپلای", "گیف", "استیکر", "فوروارد"]
    type_rows = []
    row = []
    for name in type_names:
        row.append(InlineKeyboardButton(text=t(name), callback_data=f"lock_type_tog|{owner_id}|{name}", style=s(name)))
        if len(row) == 2:
            type_rows.append(row)
            row = []
    if row: type_rows.append(row)

    kb = [
        [InlineKeyboardButton(text="✔ قفل پیوی روشن" if is_on else "✘ قفل پیوی خاموش", callback_data=f"lock_pv_tog|{owner_id}", style="success" if is_on else "danger")],
        *type_rows,
        [InlineKeyboardButton(text="🔓 لیست استثناها", callback_data=f"lock_exceptions|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_locks_text(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("locks_pv", False)
    status_line = "وضعیت کلی: <b>روشن</b> ✅" if is_on else "وضعیت کلی: <b>خاموش</b>"
    return (
        "🔐 <b>قفل پیوی</b>\n\n"
        "دکمه‌ی اول، همه‌ی پیوی رو کاملاً می‌بنده. دکمه‌های پایین‌تر، فقط پیام‌هایی با اون نوع خاص محتوا رو پاک می‌کنن (مثلاً فقط پیام‌های حاوی لینک).\n"
        "افرادی که توی لیست استثنا باشن، از همه‌ی این قفل‌ها معافن.\n\n"
        f"{status_line}"
    )


def get_lock_exceptions_view(owner_id, db):
    u = db.get(str(owner_id), {})
    exceptions = u.get("locks_pv_exceptions", [])
    names = u.get("locks_pv_exception_names", {}) or {}
    if exceptions:
        lines = []
        for e in exceptions:
            name = names.get(str(e)) or names.get(e)
            if name:
                lines.append(f"🔸 {html_lib.escape(str(name))}")
            else:
                lines.append("🔸 کاربر")
        body = f"🔓 <b>افراد استثنا ({len(exceptions)}):</b>\n" + "\n".join(lines)
    else:
        body = "هنوز کسی به لیست استثنا اضافه نشده."
    text = (
        f"{body}\n\nبرای اضافه کردن:\n<code>.افزودن استثنا (یوزرنیم یا آیدی عددی)</code>\n"
        "برای حذف:\n<code>.حذف استثنا (نام یا یوزرنیم یا آیدی)</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🗑 پاکسازی لیست", callback_data=f"lock_exc_clear|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_locks|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_react_text(owner_id, db):
    u = db.get(str(owner_id), {})
    react_map = u.get("auto_react", {})
    is_on = u.get("auto_react_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    return (
        "😍 <b>ریکت‌زن خودکار</b>\n\n"
        "روی پیام یه نفر ریپلای کن و ریکتش رو تنظیم کن. از اون به بعد، هرجا (پیوی یا گروه) پیامی ازون فرد ببینی، خودکار همون ریکت رو می‌زنی.\n\n"
        "🔸 <code>.ریکت 🤣</code> (یا با ایموجی پریمیوم)\n"
        "🗑 <code>.حذف ریکت</code>\n"
        f"📌 تعداد ثبت‌شده: <b>{len(react_map)}</b>\n{status_line}"
    )


def get_react_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("auto_react_status", False)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"react_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 لیست ریکت‌ها", callback_data=f"react_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_react_list_view(owner_id, db):
    react_map = db.get(str(owner_id), {}).get("auto_react", {})
    if react_map:
        lines_list = []
        for _, info in react_map.items():
            uname = f"@{info.get('username')}" if info.get("username") else info.get("name", "؟")
            lines_list.append(f"🔸 {html_lib.escape(str(info.get('value')))} — {html_lib.escape(uname)}")
        body = "📋 <b>لیست ریکت‌ها:</b>\n" + "\n".join(lines_list)
    else:
        body = "هنوز کسی به لیست ریکت‌ها اضافه نشده."
    text = f"{body}\n\nبرای اضافه کردن، روی پیام همون فرد ریپلای کن:\n<code>.ریکت 🤣</code>"
    kb = [
        [InlineKeyboardButton(text="🗑 حذف لیست", callback_data=f"react_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_react|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_v2ray_menu(owner_id):
    kb = [
        [InlineKeyboardButton(text="🛡 پروکسی", callback_data=f"v2ray_show|{owner_id}|proxy", style="primary"),
         InlineKeyboardButton(text="🌐 کانفیگ", callback_data=f"v2ray_show|{owner_id}|config", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_v2ray_result_view(owner_id, db, kind):
    u = db.get(str(owner_id), {})
    if kind == "proxy":
        items = u.get("last_proxies", [])
        title = "🛡 <b>آخرین پروکسی‌های استخراج‌شده</b>"
        refresh_cmd = "<code>.پروکسی</code>"
    else:
        items = u.get("last_configs", [])
        title = "🌐 <b>آخرین کانفیگ‌های استخراج‌شده</b>"
        refresh_cmd = "<code>.کانفیگ</code>"
    body = "\n\n".join(html_lib.escape(i) for i in items) if items else "هنوز چیزی استخراج نشده."
    text = f"{title}\n\n{body}\n\nبرای دریافت لیست تازه:\n{refresh_cmd}"
    kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"p_v2ray|{owner_id}", style="danger")]]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_filter_text(owner_id, db):
    u = db.get(str(owner_id), {})
    words = u.get("global_filter_words", [])
    is_on = u.get("filter_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    return (
        "🚫 <b>فیلتر کلمات</b>\n\n"
        "هر کلمه‌ای که فیلتر کنی، توی هر گروه و پیویی که دسترسی داری، وقتی کسی بفرستدش خودکار پاک می‌شه.\n\n"
        "🔸 <code>.فیلتر کلمه [کلمه]</code>\n"
        "🗑 <code>.حذف فیلتر [کلمه]</code>\n"
        f"📌 تعداد ثبت‌شده: <b>{len(words)}</b>\n{status_line}"
    )


def get_filter_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("filter_status", False)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"filter_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 لیست کلمات فیلترشده", callback_data=f"filter_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_filter_list_view(owner_id, db):
    words = db.get(str(owner_id), {}).get("global_filter_words", [])
    if words:
        body = "📋 <b>کلمات فیلترشده:</b>\n" + "\n".join(f"🔸 {html_lib.escape(w)}" for w in words)
    else:
        body = "هنوز کلمه‌ای فیلتر نشده."
    text = f"{body}\n\nبرای اضافه کردن:\n<code>.فیلتر کلمه [کلمه]</code>\nبرای حذف یه کلمه خاص:\n<code>.حذف فیلتر [کلمه]</code>"
    kb = [
        [InlineKeyboardButton(text="🗑 حذف لیست", callback_data=f"filter_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_filter|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def html_from_text_entities(raw_text, ents):
    raw_text = raw_text or ""
    if not ents:
        return html_lib.escape(raw_text)
    raw_utf16 = raw_text.encode("utf-16-le")
    parts_html, cursor = [], 0
    for e in sorted(ents, key=lambda x: int((x or {}).get("offset", 0) if isinstance(x, dict) else getattr(x, "offset", 0))):
        if isinstance(e, dict):
            start = int(e.get("offset", 0))
            length = int(e.get("length", 0))
            cid = e.get("custom_emoji_id")
            etype = str(e.get("type") or "")
        else:
            start = int(getattr(e, "offset", 0))
            length = int(getattr(e, "length", 0))
            cid = getattr(e, "custom_emoji_id", None)
            etype = str(getattr(e, "type", "") or "")
        if not cid and "CUSTOM_EMOJI" not in etype:
            continue
        if start < cursor:
            continue
        before = raw_utf16[cursor * 2:start * 2].decode("utf-16-le", errors="ignore")
        parts_html.append(html_lib.escape(before))
        fb = raw_utf16[start * 2:(start + length) * 2].decode("utf-16-le", errors="ignore")
        if cid:
            parts_html.append(f'<tg-emoji emoji-id="{cid}">{html_lib.escape(fb)}</tg-emoji>')
        else:
            parts_html.append(html_lib.escape(fb))
        cursor = start + length
    rest = raw_utf16[cursor * 2:].decode("utf-16-le", errors="ignore")
    parts_html.append(html_lib.escape(rest))
    return "".join(parts_html)


def html_with_premium(raw_text, entities, emap):
    """متن رو به HTML تبدیل می‌کنه: ایموجی پریمیوم واقعیِ ذخیره‌شده (entities) + تریگرهای ثبت‌شده‌ی کاربر (emap) هر دو به tg-emoji تبدیل می‌شن."""
    raw_text = raw_text or ""
    u16_to_i, pos = {}, 0
    for i, ch in enumerate(raw_text):
        u16_to_i[pos] = i
        pos += utf16_len(ch)
    u16_to_i[pos] = len(raw_text)

    ce_at = {}
    for e in entities or []:
        if isinstance(e, dict):
            cid, off, ln = e.get("custom_emoji_id"), int(e.get("offset", 0)), int(e.get("length", 0))
        else:
            cid, off, ln = getattr(e, "custom_emoji_id", None), int(getattr(e, "offset", 0)), int(getattr(e, "length", 0))
        if not cid:
            continue
        if off in u16_to_i and (off + ln) in u16_to_i:
            ce_at[u16_to_i[off]] = (u16_to_i[off + ln], cid)

    parts = []
    i, n = 0, len(raw_text)
    while i < n:
        if i in ce_at:
            end, cid = ce_at[i]
            parts.append(f'<tg-emoji emoji-id="{cid}">{html_lib.escape(raw_text[i:end])}</tg-emoji>')
            i = end
            continue
        matched = False
        for trigger, info in (emap or {}).items():
            if not trigger or not raw_text.startswith(trigger, i):
                continue
            if any(ch.isalpha() for ch in trigger):
                before_ok = (i == 0) or raw_text[i - 1].isspace()
                after_idx = i + len(trigger)
                after_ok = (after_idx >= n) or raw_text[after_idx].isspace()
                if not (before_ok and after_ok):
                    continue
            eid = info.get("id")
            fb = html_lib.escape(info.get("fallback") or trigger)
            parts.append(f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb)
            i += len(trigger)
            matched = True
            break
        if matched:
            continue
        parts.append(html_lib.escape(raw_text[i]))
        i += 1
    return "".join(parts)


def get_monshi_text(owner_id, db):
    u = db.get(str(owner_id), {})
    text = u.get("monshi_text", "سلام! در اسرع وقت پاسخ می‌دهم. 🌹")
    delay = u.get("monshi_delay", 60)
    is_on = u.get("monshi_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    emap = (u.get("premium_emoji_map") or {}) if u.get("premium_emoji_status") else {}
    current_html = html_with_premium(text, u.get("monshi_entities") or [], emap)
    return (
        "🤖 <b>منشی هوشمند</b>\n\n"
        "وقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ تایمی که تنظیم می‌کنی، از ارسال دوباره برای همون فرد جلوگیری می‌کنه.\n\n"
        "🔸 <code>.منشی متن [متن]</code>\n🔸 <code>.منشی تایم [ثانیه]</code>\n\n"
        f"📝 متن فعلی: {current_html}\n⏱ تایم فعلی: {delay} ثانیه\n{status_line}"
    )


def get_monshi_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("monshi_status", False)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"monshi_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_readall_text(owner_id, db):
    aseen = db.get(str(owner_id), {}).get("auto_seen", {})
    lines = []
    labels = [("contacts", "مخاطبین"), ("strangers", "غریبه‌ها"), ("groups", "گروه‌ها"), ("channels", "کانال‌ها"), ("bots", "ربات‌ها")]
    for key, name in labels:
        lines.append(f"{'✅' if aseen.get(key) else '❌'} {name}")
    return (
        "👁‍🗨 <b>سین‌زن خودکار</b>\n\n"
        "هر دسته‌ای که فعال کنی، اول همه‌ی پیام‌های نخونده‌ی همون دسته سین می‌خورن، بعد هم هر پیام جدیدی که از همون دسته بیاد، خودکار سین می‌خوره.\n\n"
        + "\n".join(lines)
    )


def get_readall_menu(owner_id, db):
    aseen = db.get(str(owner_id), {}).get("auto_seen", {})
    def btn(key, name): return InlineKeyboardButton(text=("✔ " if aseen.get(key) else "✘ ") + name, callback_data=f"seen_tog|{owner_id}|{key}", style="success" if aseen.get(key) else "danger")
    kb = [
        [btn("contacts", "مخاطبین"), btn("strangers", "غریبه‌ها")],
        [btn("groups", "گروه‌ها"), btn("channels", "کانال‌ها")],
        [btn("bots", "ربات‌ها")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_comment_text(owner_id, db):
    u = db.get(str(owner_id), {})
    emap = (u.get("premium_emoji_map") or {}) if u.get("premium_emoji_status") else {}
    current_html = html_with_premium(str(u.get("first_comment_text", "اول! 🚀")), u.get("first_comment_entities") or [], emap)
    count = len(u.get("first_comment_channels", []) or [])
    status = "روشن" if u.get("first_comment_status", True) else "خاموش"
    return (
        "📝 <b>کامنت اول</b>\n\n"
        "متن دلخواهت را برای ارسال به‌عنوان اولین کامنت تنظیم کن و کانال‌ها را ثبت کن.\n\n"
        "🔸 دستور متن کامنت: <code>.متن کامنت (متن)</code>\n"
        "🔸 افزودن کانال: <code>.کامنت افزودن @channel</code>\n\n"
        f"📝 <b>متن فعلی:</b> {current_html}\n"
        f"📚 <b>کانال‌های ثبت‌شده:</b> {count}\n"
        f"⚙️ <b>وضعیت:</b> {status}"
    )


def get_comment_menu(owner_id, db):
    is_on = bool(db.get(str(owner_id), {}).get("first_comment_status", True))
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"comment_status_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 لیست کانال‌ها", callback_data=f"comment_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_comment_list_view(owner_id, db):
    channels = db.get(str(owner_id), {}).get("first_comment_channels", []) or []
    if channels:
        def _fmt(c):
            c = str(c)
            return c if c.startswith("@") or c.lstrip("-").isdigit() else f"@{c}"
        body = "📋 <b>کانال‌های ثبت‌شده:</b>\n" + "\n".join(f"🔸 {html_lib.escape(_fmt(c))}" for c in channels)
    else:
        body = "📋 <b>کانال‌های ثبت‌شده:</b>\nهنوز کانالی ثبت نشده."
    text = (
        f"{body}\n\n"
        "🔸 افزودن کانال: <code>.کامنت افزودن @channel</code>\n"
        "🔸 حذف کانال: <code>.کامنت حذف @channel</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🧹 پاکسازی لیست", callback_data=f"comment_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_comment|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_forcejoin_text(owner_id, db):
    u = db.get(str(owner_id), {})
    count = len(u.get("force_join_channels", []))
    is_on = u.get("force_join_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    return (
        "🛑 <b>عضویت اجباری پیوی</b>\n\n"
        "خودِ سلف‌ربات هر پیام جدید رو زنده چک می‌کنه؛ اگه فرد عضو باشه پیامش رد می‌شه، اگه نباشه (یا بعداً لفت بده) پیامش پاک می‌شه و یه پیام با دکمه‌ی عضویت و دکمه‌ی «بررسی عضویت» براش می‌ره.\n\n"
        "⚠️ این اکانت باید توی کانال/گروه‌های موردنظر ادمین باشه تا بتونه تشخیص بده فرد عضوه یا نه.\n\n"
        "🔸 <code>.افزودن اجباری [لینک] [اسم دکمه]</code>\n"
        "🗑 <code>.حذف اجباری [اسم یا لینک]</code>\n\n"
        f"📌 تعداد ثبت‌شده: <b>{count}</b>\n{status_line}"
    )


def get_forcejoin_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("force_join_status", False)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"fj_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 لیست", callback_data=f"fj_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_forcejoin_list_view(owner_id, db):
    channels = db.get(str(owner_id), {}).get("force_join_channels", [])
    if channels:
        body = "📋 <b>لیست عضویت اجباری:</b>\n" + "\n".join(f"🔸 {html_lib.escape(c.get('label',''))} — {html_lib.escape(c.get('link',''))}" for c in channels)
    else:
        body = "هنوز چیزی اضافه نشده."
    text = f"{body}\n\nبرای اضافه کردن:\n<code>.افزودن اجباری [لینک] [اسم دکمه]</code>"
    kb = [
        [InlineKeyboardButton(text="🗑 حذف لیست", callback_data=f"fj_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_forcejoin|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


MEDIA_LABELS = {"photo": "عکس", "video": "ویدیو", "document": "فایل", "animation": "گیف", "audio": "آهنگ", "voice": "ویس", "video_note": "ویدیو گرد", "sticker": "استیکر"}


def build_banner_html(banner):
    raw_text = banner.get("text", "")
    ents = banner.get("entities") or []
    if not ents:
        html_text = html_lib.escape(raw_text)
    else:
        # مرتب‌سازی بر اساس offset و ساخت HTML با تگ tg-emoji برای بخش‌های ایموجی پریمیوم
        ents_sorted = sorted(ents, key=lambda e: e["offset"])
        raw_utf16 = raw_text.encode("utf-16-le")
        parts_html, cursor = [], 0
        for e in ents_sorted:
            start, length, cid = e["offset"], e["length"], e["custom_emoji_id"]
            if start < cursor: continue
            before = raw_utf16[cursor * 2:start * 2].decode("utf-16-le", errors="ignore")
            parts_html.append(html_lib.escape(before))
            fb = raw_utf16[start * 2:(start + length) * 2].decode("utf-16-le", errors="ignore")
            parts_html.append(f'<tg-emoji emoji-id="{cid}">{html_lib.escape(fb)}</tg-emoji>')
            cursor = start + length
        rest = raw_utf16[cursor * 2:].decode("utf-16-le", errors="ignore")
        parts_html.append(html_lib.escape(rest))
        html_text = "".join(parts_html)

    media_type = banner.get("media_type")
    if media_type:
        label = MEDIA_LABELS.get(media_type, "رسانه")
        html_text = f"[{label}]\n{html_text}" if html_text.strip() else f"[{label}]"
    return html_text


def get_tabchi_text(owner_id, db):
    u = db.get(str(owner_id), {})
    banners = u.get("tabchi_banners", {})
    is_on = u.get("tabchi_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    return (
        "📢 <b>تبچی خودکار</b>\n\n"
        "بنرهای تبلیغاتی رو ثبت کن، بعد توی هر چتی که بخوای هر چند وقت یه‌بار خودکار ارسال بشه.\n\n"
        "🔸 <code>.ثبت بنر</code> (با ریپلای روی پیام موردنظر)\n"
        "🔸 <code>.تایم بنر [شماره بنر] [ثانیه]</code> (توی همون چتی که می‌خوای ارسال بشه بزن؛ حداقل ۳۰ ثانیه)\n\n"
        "🛡 <b>ضد ریپ</b>\n"
        "روشن: اگر بنر ۱ و ۲ هر دو روی ۳۰ ثبت شوند، تایم بعدی پله‌ای می‌شود و بنر ۲ بعد از بنر ۱ می‌افتد.\n"
        "خاموش: هر تایمی خودت ثبت کنی همان می‌ماند؛ دو بنر روی ۳۰ پشت هم ارسال می‌شوند.\n"
        "پیشنهاد: همه بنرها را همزمان ثبت نکن تا محدودیت تلگرام کمتر شود.\n\n"
        f"📌 تعداد بنرهای ثبت‌شده: <b>{len(banners)}</b>\n{status_line}"
    )


def get_tabchi_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("tabchi_status", False)
    is_antirip = db.get(str(owner_id), {}).get("tabchi_antirip", True)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"tabchi_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 بنرها", callback_data=f"tabchi_banners|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="✔ ضد ریپ" if is_antirip else "✘ ضد ریپ", callback_data=f"tabchi_antirip_tog|{owner_id}", style="success" if is_antirip else "danger")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_tabchi_banners_view(owner_id, db):
    banners = db.get(str(owner_id), {}).get("tabchi_banners", {})
    kb = []
    row = []
    for bnum in sorted(banners.keys(), key=lambda x: int(x)):
        row.append(InlineKeyboardButton(text=f"بنر شماره {bnum}", callback_data=f"tabchi_view|{owner_id}|{bnum}", style="primary"))
        if len(row) == 2:
            kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton(text="🗑 حذف همه بنرها", callback_data=f"tabchi_clear_all|{owner_id}", style="danger")])
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"p_tabchi|{owner_id}", style="danger")])
    text = "📋 <b>لیست بنرها</b>\n\nروی هر بنر بزن تا محتوا، حالت ارسال و چت‌های ثبت‌شده‌ش رو ببینی." if banners else "📭 هنوز هیچ بنری ثبت نشده.\n\nبا <code>.ثبت بنر</code> (ریپلای روی یه پیام) شروع کن."
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_banner_detail_menu(owner_id, db, bnum):
    banner = db.get(str(owner_id), {}).get("tabchi_banners", {}).get(bnum, {})
    mode = banner.get("mode", "کپی")
    target_count = len(banner.get("targets", {}))
    kb = [
        [InlineKeyboardButton(text=f"حالت بنر: {mode}", callback_data=f"tabchi_mode_tog|{owner_id}|{bnum}", style="primary")],
        [InlineKeyboardButton(text=f"چت‌های ثبت‌شده: {target_count}", callback_data=f"tabchi_targets|{owner_id}|{bnum}", style="primary")],
        [InlineKeyboardButton(text="🗑 حذف بنر", callback_data=f"tabchi_del|{owner_id}|{bnum}", style="danger")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"tabchi_banners|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_banner_targets_view(owner_id, db, bnum):
    banner = db.get(str(owner_id), {}).get("tabchi_banners", {}).get(bnum, {})
    targets = banner.get("targets", {})
    all_banners = db.get(str(owner_id), {}).get("tabchi_banners", {})
    kb = []
    for cid, tinfo in targets.items():
        title = tinfo.get("title", cid) if isinstance(tinfo, dict) else cid
        kb.append([InlineKeyboardButton(text=title, callback_data=f"tabchi_chat|{owner_id}|{bnum}|{cid}", style="primary")])
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"tabchi_view|{owner_id}|{bnum}", style="danger")])
    text = f"📋 <b>چت‌های ثبت‌شده برای بنر {bnum}</b>\n\nروی هر چت بزن تا جزئیاتش رو ببینی." if targets else f"هنوز هیچ چتی برای بنر {bnum} ثبت نشده.\n\nتوی چت موردنظر بزن:\n<code>.تایم بنر {bnum} [ثانیه]</code>"
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_banner_chat_detail(owner_id, db, bnum, cid):
    banners = db.get(str(owner_id), {}).get("tabchi_banners", {})
    banner = banners.get(bnum, {})
    tinfo = banner.get("targets", {}).get(cid, {})
    title = tinfo.get("title", cid) if isinstance(tinfo, dict) else cid
    interval = tinfo.get("interval", tinfo) if isinstance(tinfo, dict) else tinfo
    banner_count = sum(1 for b in banners.values() if cid in b.get("targets", {}))
    kb = [
        [InlineKeyboardButton(text="نام گروه/پیوی/کانال", callback_data="noop", style="primary"), InlineKeyboardButton(text=title, callback_data="noop", style="primary")],
        [InlineKeyboardButton(text="بنر", callback_data="noop", style="primary"), InlineKeyboardButton(text=f"{banner_count} بنر ثبت‌شده", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text="زمان", callback_data="noop", style="primary"), InlineKeyboardButton(text=f"{interval} ثانیه", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text="🗑 حذف این چت", callback_data=f"tabchi_chat_del|{owner_id}|{bnum}|{cid}", style="danger")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"tabchi_targets|{owner_id}|{bnum}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_spam_menu(owner_id, db):
    kb = [
        [InlineKeyboardButton(text="📋 لیست اسپم‌ها", callback_data=f"spam_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_spam_list_view(owner_id, db):
    spams = db.get(str(owner_id), {}).get("active_spams", {})
    kb = []
    row = []
    for num in sorted(spams.keys(), key=lambda x: int(x)):
        row.append(InlineKeyboardButton(text=num, callback_data=f"spam_view|{owner_id}|{num}", style="primary"))
        if len(row) == 4:
            kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"p_spam|{owner_id}", style="danger")])
    text = "📋 <b>اسپم‌های در حال اجرا</b>\n\nروی هر شماره بزن تا جزئیاتش رو ببینی." if spams else "📭 الان هیچ اسپمی در حال اجرا نیست."
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_spam_detail_view(owner_id, db, num):
    spams = db.get(str(owner_id), {}).get("active_spams", {})
    info = spams.get(num)
    if not info:
        text = "❌ این اسپم دیگه در حال اجرا نیست."
    else:
        text = (
            f"نام گپ/پیوی: {html_lib.escape(info.get('chat_title', '؟'))}\n\n"
            f"متن اسپم: {html_lib.escape(info.get('text', ''))}\n\n"
            f"تعداد اسپم: {info.get('sent', 0)}/{info.get('total', 0)}\n\n"
            f"برای توقف: <code>.حذف اسپم {num}</code>"
        )
    kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"spam_list|{owner_id}", style="danger")]]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


PANEL_TEXTS = {
    "p_guard": "🛡 <b>نگهبان چت هوشمند</b>\n\nهر وقت کسی توی پیوی یا گروه‌هایی که توشونی، پیامشو ویرایش یا پاک کنه، همون لحظه یه کپی از نسخه‌ی اصلیش رو توی «پیام‌های ذخیره‌شده» برات می‌فرسته.\n\nبا دکمه‌های پایین، هر کدوم رو جدا برای پیوی و گروه روشن/خاموش کن.",
    "p_clock": "⏰ <b>ساعت زنده (اسم و بیو)</b>\n\nاز این بخش ساعت را روی اسم یا بیو فعال کن، فونت را انتخاب کن یا هر دو را خاموش کن.",
    "p_textmode": "✨ <b>حالت‌دهنده متن چت</b>\n\nاستایل پیام‌ها را با دکمه‌های زیر انتخاب کن؛ برای برگشت به حالت عادی، خاموش کردن استایل را بزن.",
    "p_action": "🎭 <b>اکشن‌ساز فیک</b>",
    "p_locks": "🔐 <b>قفل‌های امنیتی</b>",
    "p_logo": "🎨 <b>لوگوی اختصاصی</b>\n\nمتنی که بخوای رو روی یکی از ۱۰ مدل پس‌زمینه‌ی آماده می‌ذاره و برات عکس می‌فرسته.\n\n🔸 <code>.لوگو [متن] [شماره مدل]</code>\n\nمثال: <code>.لوگو AtlasSelf 4</code>",
    "p_ping": "🏓 <b>تست سرعت</b>\n\nسرعت پاسخ‌دهی سلف‌ربات رو نشون می‌ده.\n\n🔸 <code>.ping</code>\n🔸 <code>.پینگ</code>",
    "p_filter": "🚫 <b>فیلتر کلمات</b>",
    "p_monshi": "🤖 <b>منشی هوشمند</b>\n\nوقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ تایمی که تنظیم می‌کنی، از ارسال دوباره برای همون فرد جلوگیری می‌کنه.\n\n🔸 <code>.منشی متن [متن]</code>\n🔸 <code>.منشی تایم [ثانیه]</code>\n✅ <code>.منشی روشن</code>\n❌ <code>.منشی خاموش</code>",
    "p_forcejoin": "🛑 <b>عضویت اجباری</b>",
    "p_autoreply": "💬 <b>پاسخ‌دهنده خودکار</b>\n\nبرای تنظیم پاسخ خودکار به پیام‌های دریافتی، متن و وضعیت پاسخ‌دهنده را از دستورهای مربوط به این قابلیت مدیریت کن.",
    "p_dl": "📥 <b>دانلودر مدیا</b>\n\nدو تا ابزار مجزا: یکی برای اینستا/یوتیوب/تیک‌تاک، یکی برای دانلود مدیای تلگرامی (حتی اگه فوروارد بسته باشه).",
    "p_react": "❤️ <b>ریکت‌زن خودکار</b>",
    "p_spam": "💣 <b>موتور اسپم</b>\n\nهر متنی رو با هر سرعتی که بخوای، پشت‌سرهم توی همین چت می‌فرسته.\n\n🔸 <code>.اسپم [تعداد] [سرعت] [متن]</code>\n\nسرعت یا یه عدد (ثانیه) هست، یا یکی از: سریع، متوسط، آهسته.\n\nمثال: <code>.اسپم 10 سریع سلام</code>",
    "p_info": "🆔 <b>اطلاعات حساب</b>\n\nاطلاعات کامل هر کسی رو (نام، یوزرنیم، آیدی عددی) بهت می‌ده.\n\n🔸 <code>.ایدی</code> (با ریپلای روی پیام همون فرد)",
    "p_tag": "🎯 <b>تگ همگانی</b>\n\nهمه‌ی اعضای گروه (یا فقط ادمین‌ها) رو خبر می‌کنه.\n\n🔸 <code>.تگ</code>\n🔸 <code>.تگ [متن]</code>\n🔸 <code>.تگ</code> (با ریپلای روی یه پیام)\n🔸 <code>.تگ ادمین [متن]</code>",
    "p_purge": "🧹 <b>حذف پیام‌ها</b>\n\nآخرین پیام‌های خودت توی این چت رو پاک می‌کنه.\n\n🔸 <code>.حذف [تعداد]</code>",
    "p_ai": "🧠 <b>هوش مصنوعی</b>\n\nهر سوالی داری بپرس، جواب می‌ده. اگه در مورد هویتش بپرسی، خودش رو Atlas Self معرفی می‌کنه.\n\n🔸 <code>.هوش [سوال]</code>",
    "p_translate": "🌍 <b>مترجم آنلاین</b>\n\nروی هر پیامی ریپلای کنی، متنش رو به هر زبونی که بخوای ترجمه می‌کنه و پیام رو خودش ادیت می‌زنه. بیش از ۵۰ زبان (فارسی، انگلیسی، عربی، ترکی، چینی، روسی و...) پشتیبانی می‌شه.\n\n🔸 <code>.ترجمه [زبان]</code> (با ریپلای)\n\nمثال: <code>.ترجمه انگلیسی</code>",
    "p_anim": "💖 <b>انیمیشن‌های چت</b>\n\n🔸 <code>.قلب</code>",
    "p_cheat": "🎲 <b>تقلب در بازی‌ها</b>\n\nهمون دفعه‌ی اول نتیجه‌ی دلخواهت رو میاره (تاس با هر عدد، بقیه همیشه برنده).\n\n🔸 <code>.تاس [1 تا 6]</code>\n🔸 <code>.فوتبال</code> — گل می‌شه\n🔸 <code>.بسکتبال</code> — توپ تو سبده\n🔸 <code>.بولینگ</code> — استرایک\n🔸 <code>.دارت</code> — وسط هدف\n🔸 <code>.کازینو</code> — ۷۷۷ جکپات",
    "p_tts": "🎤 <b>متن به ویس</b>\n\nهر متنی بنویسی رو به یه ویس با صدای طبیعی تبدیل می‌کنه و توی همین چت می‌فرسته.\n\n🔸 <code>.ویس [متن]</code>",
    "p_music": "🎵 <b>جستجوی موسیقی</b>\n\nاسم آهنگ یا خواننده رو بنویس؛ پیدا می‌کنه و خودِ آهنگ رو توی همین چت می‌فرسته.\n\n🔸 <code>.اهنگ [اسم]</code>",
    "p_tabchi": "📢 <b>تبچی</b>",
    "p_crypto": "💰 <b>قیمت ارزها</b>\n\nقیمت لحظه‌ای طلا، دلار و بیش از ۵۰ ارز و رمزارز رو برات میاره.\n\n🔸 <code>.ارز</code> (لیست کامل)\n🔸 <code>.طلا</code>\n🔸 <code>.دلار</code>\n🔸 <code>.[نام ارز]</code> (مثال: <code>.تتر</code>, <code>.بیتکوین</code>)",
    "p_readall": "👁‍🗨 <b>سین‌زن چت‌ها</b>",
    "p_v2ray": "🌐 <b>استخراج پروکسی و کانفیگ</b>\n\nجدیدترین پروکسی و کانفیگ‌های V2ray رو از چند کانال معتبر برات جمع می‌کنه.\n\n🔸 <code>.پروکسی</code>\n🔸 <code>.کانفیگ</code>",
    "p_qr": "⬛️ <b>کیوآر کد</b>\n\nمتن، لینک یا عکسی که بدی رو تبدیل به کیوآرکد می‌کنه؛ برعکسش هم می‌تونه از روی عکس یه کیوآرکد، محتواش رو بخونه.\n\n🔸 <code>.کیوار ساخت [متن یا لینک]</code>\n🔸 <code>.کیوار خواندن</code> (با ریپلای روی عکس کیوآرکد)",
    "p_profile": "👤 <b>مدیریت پروفایل</b>\n\nبدون نیاز به رفتن به پروفایل، اطلاعات حسابت رو مستقیم از همین چت تغییر بده.\n\n🔸 <code>.پروفایل عکس</code> (ریپلای روی یک عکس)\n🔸 <code>.پروفایل اسم رضا | محمدی</code>\n🔸 <code>.پروفایل بیو [متن]</code>\n🔸 <code>.پروفایل یوزرنیم [ID]</code>",
    "p_schedule": "⏱ <b>زمان‌دار</b>\n\nپیامت رو بعد از چند ثانیه خودکار توی همین چت می‌فرسته.\n\n🔸 <code>.زماندار [ثانیه] [متن پیام]</code>\n\nمثال: <code>.زماندار 60 سلام</code>",
    "p_screen": "📸 <b>اسکرین</b>\n\nیه پیام رو به‌شکل اسکرین‌شات برات می‌سازه و می‌فرسته.\n\n🔸 <code>.اسکرین</code> (ریپلای روی پیام موردنظر)"
}

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("سلام! ربات پنل AtlasSelf فعاله.")


@dp.inline_query()
async def inline_helper_query(inline_query: InlineQuery):
    print(f"[DEBUG] inline_query از {inline_query.from_user.id}: {inline_query.query!r}", flush=True)
    query_text = inline_query.query
    
    if query_text.lower() == "panel":
        owner_id = inline_query.from_user.id
        result = InlineQueryResultArticle(
            id="panel_main",
            title="پنل مدیریت سلف‌ربات", 
            input_message_content=InputTextMessageContent(
                message_text="🤖 داشبورد مدیریت سوپر سلف‌ربات VIP 🤖\n\nبرای دسترسی به امکانات، روی دکمه زیر کلیک کنید 👇",
                parse_mode=ParseMode.HTML
            ), 
            reply_markup=get_entry_keyboard(owner_id)
        )
        await inline_query.answer([result], cache_time=1)

    elif query_text.startswith("feature|"):
        # میانبر مستقیم از دستورهای سلف به قابلیت متناظر پنل
        try:
            feature_key = query_text.split("|", 1)[1].strip()
            owner_id = inline_query.from_user.id
            _feature_user = load_db().get(str(owner_id), {})
            _comment_current = html_lib.escape(str(_feature_user.get("first_comment_text", "اول! 🚀")))
            _comment_channels = _feature_user.get("first_comment_channels", [])
            _comment_enabled = bool(_feature_user.get("first_comment_status", True))
            special_texts = {
                "p_premium_emoji": "✨ <b>ایموجی پریمیوم</b>\n\nهر ایموجی ساده‌ای که ثبت کنی، از این به بعد وقتی توی چت بفرستیش خودکار به ایموجی پریمیوم واقعی تبدیل می‌شه.\n\nبرای ثبت:\n<code>.ثبت ایموجی (پریمیوم) (ساده)</code>\nبرای حذف یکی:\n<code>.حذف ایموجی (ایموجی عادی یا پریمیوم)</code>",
                "calc_main": "🧮 <b>ماشین حساب هوشمند</b>\n\nبا دکمه‌های شیشه‌ای محاسبه کن.",
            }
            if feature_key not in PANEL_TEXTS and feature_key not in special_texts:
                await inline_query.answer([], cache_time=0)
                return
            _feature_db = load_db()
            _live_texts = {
                "p_tabchi": get_tabchi_text(owner_id, _feature_db),
                "p_react": get_react_text(owner_id, _feature_db),
                "p_locks": get_locks_text(owner_id, _feature_db),
                "p_action": get_action_text(owner_id, _feature_db),
                "p_monshi": get_monshi_text(owner_id, _feature_db),
                "p_readall": get_readall_text(owner_id, _feature_db),
                "p_forcejoin": get_forcejoin_text(owner_id, _feature_db),
                "p_filter": get_filter_text(owner_id, _feature_db),
                "p_comment": get_comment_text(owner_id, _feature_db),
            }
            feature_text = _live_texts.get(feature_key, special_texts.get(feature_key, PANEL_TEXTS.get(feature_key, "")))
            feature_name = re.sub(r"<[^>]+>", "", feature_text).strip().split("\n", 1)[0]
            result = InlineQueryResultArticle(
                id=f"feature_{feature_key}",
                title=f"باز کردن {feature_name[:50]}",
                description="ورود مستقیم به بخش مربوط در پنل AtlasSelf",
                input_message_content=InputTextMessageContent(
                    message_text=feature_text,
                    parse_mode=ParseMode.HTML
                ),
                reply_markup=(
                    get_clock_menu(owner_id, load_db()) if feature_key == "p_clock" else
                    get_textmode_menu(owner_id, load_db()) if feature_key == "p_textmode" else
                    get_guardian_menu(owner_id, load_db()) if feature_key == "p_guard" else
                    get_spam_menu(owner_id, load_db()) if feature_key == "p_spam" else
                    get_downloader_menu(owner_id) if feature_key == "p_dl" else
                    get_action_menu(owner_id, load_db()) if feature_key == "p_action" else
                    get_locks_menu(owner_id, load_db()) if feature_key == "p_locks" else
                    get_react_menu(owner_id, load_db()) if feature_key == "p_react" else
                    get_v2ray_menu(owner_id) if feature_key == "p_v2ray" else
                    get_filter_menu(owner_id, load_db()) if feature_key == "p_filter" else
                    get_forcejoin_menu(owner_id, load_db()) if feature_key == "p_forcejoin" else
                    get_readall_menu(owner_id, load_db()) if feature_key == "p_readall" else
                    get_tabchi_menu(owner_id, load_db()) if feature_key == "p_tabchi" else
                    get_monshi_menu(owner_id, load_db()) if feature_key == "p_monshi" else get_comment_menu(owner_id, load_db()) if feature_key == "p_comment" else
                    get_calculator_keyboard(owner_id) if feature_key == "calc_main" else
                    build_premium_emoji_view(owner_id, load_db())[1] if feature_key == "p_premium_emoji" else
                    get_back_button(owner_id)
                )
            )
            await inline_query.answer([result], cache_time=0, is_personal=True)
        except Exception as e:
            print(f"[FEATURE-SHORTCUT] {e!r}", flush=True)
            await inline_query.answer([], cache_time=0)

    # --- 🟢 پیام تاییدیه‌ی ثبت (ایزوله، بدون اسکن عمومی emap تا با تریگرهای دیگه تداخل نکنه) ---
    elif query_text.startswith("raw_ent|"):
        # برای اکانت‌های بدون پرمیوم واقعی: بنر تبچی حاوی ایموجی پریمیوم که باید از طریق بات بره
        try:
            _, ent_str, raw_text = query_text.split("|", 2)
        except ValueError:
            return
        result = InlineQueryResultArticle(
            id="raw_ent_msg",
            title="ارسال بنر",
            input_message_content=InputTextMessageContent(message_text=html_lib.escape(raw_text)),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⠀", callback_data="noop")]])
        )
        await inline_query.answer([result], cache_time=0, is_personal=True)

    elif query_text.startswith("fj_gate|"):
        try:
            _, target_uid, rest = query_text.split("|", 2)
        except ValueError:
            return
        gate_owner, labels_str = "", rest
        _maybe_owner, _sep, _after = rest.partition("|")
        if _sep and _maybe_owner.isdigit():
            gate_owner, labels_str = _maybe_owner, _after
        kb_rows = []
        for pair in labels_str.split("|"):
            if "::" not in pair: continue
            label, link = pair.split("::", 1)
            kb_rows.append([InlineKeyboardButton(text=label, url=link, style="primary")])
        kb_rows.append([InlineKeyboardButton(text="✅ بررسی عضویت", callback_data=f"fj_check|{target_uid}|{gate_owner}", style="success")])
        result = InlineQueryResultArticle(
            id="fj_gate_msg",
            title="عضویت اجباری",
            input_message_content=InputTextMessageContent(
                message_text="🛑 <b>عضویت اجباری</b>\n\nبرای ادامه‌ی گفتگو، اول توی موارد زیر عضو شو، بعد روی «بررسی عضویت» بزن.",
                parse_mode=ParseMode.HTML
            ),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows)
        )
        await inline_query.answer([result], cache_time=0, is_personal=True)

    elif query_text.startswith("confirm_reg|"):
        try:
            _, custom_id, normal_word, fallback_char, count = query_text.split("|", 4)
        except ValueError:
            return
        placeholder = f"✅ ثبت شد: {html_lib.escape(fallback_char)} ➜ {html_lib.escape(normal_word)}  |  تعداد فعال: {count}"
        result = InlineQueryResultArticle(
            id="confirm_reg_msg",
            title="تایید ثبت",
            input_message_content=InputTextMessageContent(message_text=placeholder, parse_mode=ParseMode.HTML),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⠀", callback_data="noop")]])
        )
        await inline_query.answer([result], cache_time=0, is_personal=True)

    # --- 🟢 هندلر اصلی چت (ساخت HTML با تگ tg-emoji، دقیقاً مثل master_bot.py که تایید شده کار می‌کنه) ---
    elif query_text.startswith("p_send|"):
        # 🆕 مرحله ۱: پیام رو با همون شکل نهایی (بدون تگ ایموجی پریمیوم) فوراً نشون میدیم تا حس تاخیر نده.
        # مرحله ۲ (تبدیل واقعی ایموجی‌ها به پریمیوم) توی chosen_inline_result انجام میشه،
        # چون اونجا با bot.edit_message_text یه اکشن *مستقیم* بات محسوب میشه (که ثابت شده کار می‌کنه)
        # برخلاف محتوای اولیه‌ی answerInlineQuery که انگار از طرف کاربره، نه خودِ بات.
        try:
            _, mode_code, link, raw_text = query_text.split("|", 3)
        except ValueError:
            mode_code, link, raw_text = "none", "", query_text[len("p_send|"):]
        raw_text = resolve_relay_text(raw_text)

        placeholder_inner = html_lib.escape(raw_text[:1] if mode_code == "g" else raw_text)
        if mode_code == "b": placeholder_text = f"<b>{placeholder_inner}</b>"
        elif mode_code == "i": placeholder_text = f"<i>{placeholder_inner}</i>"
        elif mode_code == "c": placeholder_text = f"<code>{placeholder_inner}</code>"
        elif mode_code == "s": placeholder_text = f"<s>{placeholder_inner}</s>"
        elif mode_code == "u": placeholder_text = f"<u>{placeholder_inner}</u>"
        elif mode_code == "sp": placeholder_text = f"<tg-spoiler>{placeholder_inner}</tg-spoiler>"
        elif mode_code == "q": placeholder_text = f"<blockquote>{placeholder_inner}</blockquote>"
        elif mode_code == "link" and link: placeholder_text = f'<a href="{html_lib.escape(link, quote=True)}">{placeholder_inner}</a>'
        else: placeholder_text = placeholder_inner

        result = InlineQueryResultArticle(
            id="p_send_msg",
            title="✨ ارسال پیام",
            input_message_content=InputTextMessageContent(message_text=placeholder_text, parse_mode=ParseMode.HTML),
            # ⚠️ حیاتی: بدون reply_markup، فیلد inline_message_id توی chosen_inline_result خالی می‌مونه
            # و مرحله‌ی دوم (تبدیل واقعی ایموجی‌ها) اصلاً امکان‌پذیر نمیشه. دکمه رو خیلی کوچیک/بی‌مزاحمت می‌ذاریم.
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⠀", callback_data="noop")]])
        )
        await inline_query.answer([result], cache_time=0, is_personal=True)

def resolve_relay_text(raw_text):
    """متن‌های بلندتر از محدودیت inline query توی دیتابیس ذخیره می‌شن و فقط یه توکن (@@ref:...) توی query می‌ره."""
    if raw_text.startswith("@@ref:"):
        token = raw_text[len("@@ref:"):].strip()
        item = (load_db().get("relay_payloads") or {}).get(token) or {}
        return item.get("t", "")
    return raw_text


def is_word_trigger(s):
    # اگه تریگر حتی یه حرف الفبایی (فارسی/عربی/لاتین) داشته باشه، «کلمه» حساب میشه و باید با فاصله جدا شده باشه.
    # ایموجی/نماد خالص نیازی به مرزبندی نداره (چسبیده هم باید تبدیل بشه).
    return any(ch.isalpha() for ch in s)


def tokenize_premium_emoji(raw_text, emap):
    """متن رو به توکن‌های (html, is_emoji) می‌شکنه: هر کاراکتر یک توکن، هر ایموجی پریمیوم هم یک توکن."""
    tokens = []
    i = 0
    n = len(raw_text)
    while i < n:
        matched = False
        for trigger, info in emap.items():
            if not trigger:
                continue
            if raw_text.startswith(trigger, i):
                if is_word_trigger(trigger):
                    before_ok = (i == 0) or raw_text[i - 1].isspace()
                    after_idx = i + len(trigger)
                    after_ok = (after_idx >= n) or raw_text[after_idx].isspace()
                    if not (before_ok and after_ok):
                        continue
                eid = info.get("id")
                fb = html_lib.escape(info.get("fallback") or trigger)
                if eid:
                    tokens.append((f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>', True))
                else:
                    tokens.append((fb, False))
                i += len(trigger)
                matched = True
                break
        if not matched:
            tokens.append((html_lib.escape(raw_text[i]), False))
            i += 1
    return tokens


def substitute_premium_emoji(raw_text, emap, plain_wrap=None):
    """plain_wrap (اختیاری): تابعی که فقط روی تکه‌های متنِ غیرایموجی اعمال می‌شه — برای مونو که code نمی‌تونه ایموجی پریمیوم داخلش باشه."""
    tokens = tokenize_premium_emoji(raw_text, emap)
    if plain_wrap is None:
        return "".join(piece for piece, _ in tokens)
    out, buf = [], []
    for piece, is_emoji in tokens:
        if is_emoji:
            if buf:
                out.append(plain_wrap("".join(buf)))
                buf = []
            out.append(piece)
        else:
            buf.append(piece)
    if buf:
        out.append(plain_wrap("".join(buf)))
    return "".join(out)


async def run_gradual_edit(inline_message_id, tokens):
    """حالت تدریجی برای اکانت بدون پرمیوم: ربات پیام رو مرحله‌به‌مرحله ادیت می‌کنه (ایموجی پریمیوم موقع کامل شدنش ظاهر می‌شه)."""
    n = len(tokens)
    if n == 0:
        return
    step = max(1, -(-n // 80))  # حداکثر ~۸۰ ادیت، تا فلود نخوریم
    k = min(step, n)
    last_html = None
    while True:
        piece_html = "".join(piece for piece, _ in tokens[:k])
        if piece_html.strip() and piece_html != last_html:
            try:
                await bot.edit_message_text(inline_message_id=inline_message_id, text=piece_html, parse_mode=ParseMode.HTML, reply_markup=None)
                last_html = piece_html
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 0.5)
                continue
            except Exception as e:
                print(f"[DEBUG] خطا در ادیت تدریجی ربات: {e}", flush=True)
        if k >= n:
            break
        k = min(k + step, n)
        await asyncio.sleep(0.6)


@dp.chosen_inline_result()
async def handle_chosen_inline(chosen):
    query_text = chosen.query

    if query_text.startswith("raw_ent|"):
        try:
            _, ent_str, raw_text = query_text.split("|", 2)
        except ValueError:
            return
        raw_utf16 = raw_text.encode("utf-16-le")
        parts_html, cursor = [], 0
        try:
            triples = sorted((tuple(map(int, p.split(",")[:2])) + (p.split(",")[2],)) for p in ent_str.split("~") if p)
        except Exception:
            triples = []
        for offset, length, cid in triples:
            if offset < cursor: continue
            before = raw_utf16[cursor * 2:offset * 2].decode("utf-16-le", errors="ignore")
            parts_html.append(html_lib.escape(before))
            fb = raw_utf16[offset * 2:(offset + length) * 2].decode("utf-16-le", errors="ignore")
            parts_html.append(f'<tg-emoji emoji-id="{cid}">{html_lib.escape(fb)}</tg-emoji>')
            cursor = offset + length
        parts_html.append(html_lib.escape(raw_utf16[cursor * 2:].decode("utf-16-le", errors="ignore")))
        final_html = "".join(parts_html)
        try:
            await bot.edit_message_text(inline_message_id=chosen.inline_message_id, text=final_html, parse_mode=ParseMode.HTML, reply_markup=None)
        except Exception as e:
            print(f"[DEBUG] خطا در ادیت raw_ent: {e}", flush=True)
        return

    if query_text.startswith("confirm_reg|"):
        try:
            _, custom_id, normal_word, fallback_char, count = query_text.split("|", 4)
        except ValueError:
            return
        final_html = f"✅ ثبت شد: <tg-emoji emoji-id=\"{custom_id}\">{html_lib.escape(fallback_char)}</tg-emoji> ➜ {html_lib.escape(normal_word)}  |  تعداد فعال: {count}"
        try:
            await bot.edit_message_text(
                inline_message_id=chosen.inline_message_id,
                text=final_html,
                parse_mode=ParseMode.HTML,
                reply_markup=None
            )
        except Exception as e:
            print(f"[DEBUG] خطا در ادیت confirm_reg: {e}", flush=True)
        return

    if not query_text.startswith("p_send|"):
        return
    try:
        _, mode_code, link, raw_text = query_text.split("|", 3)
    except ValueError:
        return
    raw_text = resolve_relay_text(raw_text)

    owner_id = chosen.from_user.id
    db = load_db()
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})

    if mode_code == "g":
        asyncio.create_task(run_gradual_edit(chosen.inline_message_id, tokenize_premium_emoji(raw_text, emap)))
        return

    inner_html = substitute_premium_emoji(raw_text, emap)

    if mode_code == "b": final_html = f"<b>{inner_html}</b>"
    elif mode_code == "i": final_html = f"<i>{inner_html}</i>"
    elif mode_code == "c": final_html = substitute_premium_emoji(raw_text, emap, plain_wrap=lambda s: f"<code>{s}</code>")
    elif mode_code == "s": final_html = f"<s>{inner_html}</s>"
    elif mode_code == "u": final_html = f"<u>{inner_html}</u>"
    elif mode_code == "sp": final_html = f"<tg-spoiler>{inner_html}</tg-spoiler>"
    elif mode_code == "q": final_html = f"<blockquote>{inner_html}</blockquote>"
    elif mode_code == "link" and link: final_html = f'<a href="{html_lib.escape(link, quote=True)}">{inner_html}</a>'
    else: final_html = inner_html

    try:
        # این اکشن مستقیمِ خودِ بات محسوب میشه (نه محتوای پیشنهادی) — همون چیزی که با /testemoji ثابت شد کار می‌کنه
        await bot.edit_message_text(
            inline_message_id=chosen.inline_message_id,
            text=final_html,
            parse_mode=ParseMode.HTML,
            reply_markup=None  # دکمه‌ی موقت رو پاک می‌کنیم
        )
    except Exception as e:
        print(f"[DEBUG] خطا در ادیت مستقیم p_send: {e}", flush=True)

def build_premium_emoji_view(owner_id, db):
    status = db.get(str(owner_id), {}).get("premium_emoji_status", False)

    btn_text = "✔ روشن" if status else "✘ خاموش"
    btn_style = "success" if status else "danger"
    kb = [
        [InlineKeyboardButton(text=btn_text, callback_data=f"premium_emoji_tog|{owner_id}", style=btn_style)],
        [InlineKeyboardButton(text="📋 لیست ایموجی پریمیوم", callback_data=f"premium_emoji_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]

    text = (
        "✨ <b>ایموجی پریمیوم</b>\n\n"
        "هر ایموجی ساده‌ای که ثبت کنی، از این به بعد وقتی توی چت بفرستیش خودکار به ایموجی پریمیوم واقعی تبدیل می‌شه — حتی اگه اکانتت پرمیوم نباشه.\n\n"
        "برای ثبت:\n<code>.ثبت ایموجی (پریمیوم) (ساده)</code>\n"
        "(ایموجی پریمیوم رو پیست کن، نه تایپ)\n\n"
        "برای حذف یکی:\n<code>.حذف ایموجی (ایموجی عادی یا پریمیوم)</code>"
    )
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def build_premium_emoji_list_view(owner_id, db):
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})
    if emap:
        lines_list = []
        for trg, info in list(emap.items())[:40]:
            eid = info.get("id")
            fb = html_lib.escape(info.get("fallback") or trg)
            rendered = f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb
            lines_list.append(f"🔸 {rendered}  ➜  {html_lib.escape(trg)}")
        extra = f"\n… و {len(emap) - 40} مورد دیگر" if len(emap) > 40 else ""
        lines = "\n".join(lines_list) + extra
        body = f"📋 <b>لیست ایموجی پریمیوم ({len(emap)}):</b>\n{lines}"
    else:
        body = "هنوز چیزی ثبت نشده."
    text = (
        f"{body}\n\nبرای ثبت:\n<code>.ثبت ایموجی (پریمیوم) (ساده)</code>\n"
        "برای حذف یکی:\n<code>.حذف ایموجی (ایموجی عادی یا پریمیوم)</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🗑 پاکسازی لیست", callback_data=f"premium_emoji_clear|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_premium_emoji|{owner_id}", style="danger")]
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


@dp.callback_query()
async def helper_callback_handler(callback_query: CallbackQuery):
    try:
        data = callback_query.data
        clicker_id = callback_query.from_user.id
        parts = data.split("|")
        action = parts[0]

        # میانبرهای قابلیت، همان مسیر و منوهای دکمه‌های اصلی پنل را باز می‌کنند.
        if action == "openfeat" and len(parts) >= 3:
            feature_key = parts[2]
            parts = [feature_key, parts[1]]
            action = feature_key

        if action == "fj_check":
            # چک واقعی: درخواست رو توی دیتابیس می‌ذاریم، سلف‌ربات صاحب پنل عضویت رو زنده چک می‌کنه و نتیجه رو برمی‌گردونه
            gate_owner = parts[2] if len(parts) > 2 and parts[2].isdigit() else ""
            if not gate_owner:
                return await callback_query.answer("⚠️ این پیام قدیمیه؛ یه پیام جدید بفرست.", show_alert=True)
            key = f"{gate_owner}:{clicker_id}"
            _db = load_db()
            checks = _db.setdefault("fj_live_checks", {})
            checks[key] = {"ts": time.time(), "status": "pending"}
            save_db(_db)
            status = "pending"
            for _ in range(24):  # حداکثر ~۱۲ ثانیه صبر
                await asyncio.sleep(0.5)
                item = (load_db().get("fj_live_checks") or {}).get(key) or {}
                status = item.get("status", "pending")
                if status != "pending":
                    break
            if status == "joined":
                try:
                    await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="✅ <b>عضویتت تایید شد!</b>\n\nحالا می‌تونی پیامت رو بفرستی.", parse_mode=ParseMode.HTML)
                except Exception:
                    pass
                return await callback_query.answer("✅ عضو شدی!")
            if status == "not_joined":
                return await callback_query.answer("❌ هنوز عضو نشدی! اول توی همه‌ی موارد عضو شو، بعد دوباره بزن.", show_alert=True)
            return await callback_query.answer("⏳ بررسی طول کشید، دوباره امتحان کن.", show_alert=True)

        owner_id = int(parts[1]) if len(parts) > 1 else clicker_id
        
        if clicker_id != owner_id:
            return await callback_query.answer("⚠️ این پنل برای شما نیست!", show_alert=True)
        
        if callback_query.inline_message_id:
            db = load_db()
            if action == "close": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="✅ <b>پنل بسته شد.</b>", parse_mode=ParseMode.HTML)
                # ربات نمی‌تونه پیام اینلاین رو حذف کنه؛ درخواست حذف رو برای سلف‌ربات می‌ذاریم تا ۲ ثانیه بعد پاکش کنه
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["panel_close_at"] = time.time() + 2
                save_db(db)
            elif action == "enter": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🗂 <b>لیست امکانات سلف‌ربات</b>", reply_markup=get_categories_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "back": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🤖 <b>داشبورد مدیریت سوپر سلف‌ربات VIP</b> 🤖\n\nبرای دسترسی به امکانات، روی دکمه زیر کلیک کنید 👇", reply_markup=get_entry_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "calc_main":
                calc_sessions[owner_id] = ""
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🧮 <b>ماشین حساب هوشمند:</b>\n\n<code>0</code>", reply_markup=get_calculator_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "calc_act":
                key = parts[2]
                current_expr = calc_sessions.get(owner_id, "")
                if key == "C": current_expr = ""
                elif key == "=":
                    try:
                        expr = current_expr.replace("×", "*").replace("÷", "/")
                        if not re.fullmatch(r"[0-9+\-*/().\s]+", expr):
                            raise ValueError("invalid expression")
                        current_expr = str(eval(expr, {"__builtins__": {}}, {}))
                    except: current_expr = "Error"
                else: current_expr += key
                calc_sessions[owner_id] = current_expr
                disp = current_expr if current_expr else "0"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=f"🧮 <b>ماشین حساب هوشمند:</b>\n\n<code>{disp}</code>", reply_markup=get_calculator_keyboard(owner_id), parse_mode=ParseMode.HTML)
                
            elif action == "p_clock":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_clock"], reply_markup=get_clock_menu(owner_id, db), parse_mode=ParseMode.HTML)
                
            elif action == "clock_name_menu":
                curr_font = db.get(str(owner_id), {}).get("font", 1)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="انتخاب فونت برای <b>ساعت اسم</b>:", reply_markup=get_font_menu(owner_id, "name", curr_font), parse_mode=ParseMode.HTML)
                
            elif action == "clock_bio_menu":
                curr_font = db.get(str(owner_id), {}).get("bio_font", 1)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="انتخاب فونت برای <b>ساعت بیو</b>:", reply_markup=get_font_menu(owner_id, "bio", curr_font), parse_mode=ParseMode.HTML)
                
            elif action == "setfont":
                target = parts[2]
                f_id = int(parts[3])
                if str(owner_id) not in db: db[str(owner_id)] = {}
                if target == "name":
                    db[str(owner_id)]["font"] = f_id
                    db[str(owner_id)]["clock_status"] = True
                else:
                    db[str(owner_id)]["bio_font"] = f_id
                    db[str(owner_id)]["bio_clock_status"] = True
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_clock"], reply_markup=get_clock_menu(owner_id, db), parse_mode=ParseMode.HTML)
                
            elif action == "clock_turn_off":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["clock_status"] = False
                db[str(owner_id)]["bio_clock_status"] = False
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_clock"], reply_markup=get_clock_menu(owner_id, db), parse_mode=ParseMode.HTML)
                
            elif action == "p_spam":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_spam"], reply_markup=get_spam_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "spam_list":
                text, kb = get_spam_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "spam_view":
                num = parts[2]
                text, kb = get_spam_detail_view(owner_id, db, num)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "p_dl":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_dl"], reply_markup=get_downloader_menu(owner_id), parse_mode=ParseMode.HTML)

            elif action == "p_textmode":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_textmode"], reply_markup=get_textmode_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_guard":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_guard"], reply_markup=get_guardian_menu(owner_id, db), parse_mode=ParseMode.HTML)
            
            elif action == "guard_tog":
                cat = parts[2]
                typ = parts[3]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                g = db[str(owner_id)].get("guardian_config", {"pv": {"delete": False, "edit": False, "ttl": False}, "group": {"delete": False, "edit": False, "ttl": False}})
                g[cat][typ] = not g[cat][typ]
                db[str(owner_id)]["guardian_config"] = g
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_guard"], reply_markup=get_guardian_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "guard_list":
                text, kb = get_guardian_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "guard_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["guardian_targets"] = []
                save_db(db)
                text, kb = get_guardian_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "p_action":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_action_text(owner_id, db), reply_markup=get_action_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "action_set":
                new_type = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                current = db[str(owner_id)].get("action_pv")
                db[str(owner_id)]["action_pv"] = None if current == new_type else new_type
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_action_text(owner_id, db), reply_markup=get_action_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "always_online_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["always_online_status"] = not db[str(owner_id)].get("always_online_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_action_text(owner_id, db), reply_markup=get_action_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_locks":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_locks_text(owner_id, db), reply_markup=get_locks_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "lock_pv_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["locks_pv"] = not db[str(owner_id)].get("locks_pv", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_locks_text(owner_id, db), reply_markup=get_locks_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "lock_type_tog":
                lock_name = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                pv_types = db[str(owner_id)].get("locks_pv_types", {})
                pv_types[lock_name] = not pv_types.get(lock_name, False)
                db[str(owner_id)]["locks_pv_types"] = pv_types
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_locks_text(owner_id, db), reply_markup=get_locks_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_react":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_react_text(owner_id, db), reply_markup=get_react_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "react_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["auto_react_status"] = not db[str(owner_id)].get("auto_react_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_react_text(owner_id, db), reply_markup=get_react_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "react_list":
                text, kb = get_react_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "react_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["auto_react"] = {}
                save_db(db)
                text, kb = get_react_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "p_v2ray":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_v2ray"], reply_markup=get_v2ray_menu(owner_id), parse_mode=ParseMode.HTML)

            elif action == "v2ray_show":
                kind = parts[2]
                text, kb = get_v2ray_result_view(owner_id, db, kind)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "p_filter":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_filter_text(owner_id, db), reply_markup=get_filter_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "filter_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["filter_status"] = not db[str(owner_id)].get("filter_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_filter_text(owner_id, db), reply_markup=get_filter_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "filter_list":
                text, kb = get_filter_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "filter_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["global_filter_words"] = []
                save_db(db)
                text, kb = get_filter_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "lock_exceptions":
                text, kb = get_lock_exceptions_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "lock_exc_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["locks_pv_exceptions"] = []
                db[str(owner_id)]["locks_pv_exception_names"] = {}
                save_db(db)
                text, kb = get_lock_exceptions_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "dl_type_social":
                text = (
                    "📥 <b>دانلودر اینستا، یوتیوب و تیک‌تاک</b>\n\n"
                    "لینک هر ویدیویی از این سه پلتفرم رو بدی، خودش دانلود می‌کنه و تحویلت می‌ده.\n\n"
                    "🔸 <code>.دانلود [لینک]</code>\n\n"
                    "روی پیام حاوی لینک ریپلای کن و فقط <code>.دانلود</code> رو بزن هم کار می‌کنه."
                )
                kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"p_dl|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

            elif action == "dl_type_tg":
                text = (
                    "📥 <b>دانلودر تلگرام</b>\n\n"
                    "لینک هر پیام (عکس/ویدیو/فایل) از گروه یا کانالی که خودت توشی رو بده؛ حتی اگه فوروارد/دانلود بسته باشه، برات دانلود و تحویل می‌ده.\n\n"
                    "🔸 <code>.تلگرام [لینک]</code>\n\n"
                    "روی پیام حاوی لینک ریپلای کن و فقط <code>.تلگرام</code> رو بزن هم کار می‌کنه."
                )
                kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"p_dl|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
                
            elif action == "set_tmode":
                m_id = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["text_mode"] = m_id if m_id != "خاموش" else None
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_textmode"], reply_markup=get_textmode_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_premium_emoji":
                text, kb = build_premium_emoji_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                current = db[str(owner_id)].get("premium_emoji_status", False)
                db[str(owner_id)]["premium_emoji_status"] = not current
                save_db(db)
                text, kb = build_premium_emoji_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_list":
                text, kb = build_premium_emoji_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["premium_emoji_map"] = {}
                db[str(owner_id)]["premium_emoji_status"] = False
                save_db(db)
                text, kb = build_premium_emoji_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 همه ایموجی‌ها پاکسازی شدند!", show_alert=True)
            # ---------------------------

            elif action == "p_comment":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_comment_text(owner_id, db), reply_markup=get_comment_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "comment_status_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["first_comment_status"] = not bool(db[str(owner_id)].get("first_comment_status", True))
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_comment_text(owner_id, db), reply_markup=get_comment_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "comment_list":
                text, kb = get_comment_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "comment_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["first_comment_channels"] = []
                save_db(db)
                text, kb = get_comment_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاکسازی شد!")
            elif action == "p_expire":
                text = "🔋 <b>شارژ من</b>\n\nاطلاعات حساب و وضعیت شارژ سلف‌ربات شما:"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=get_expire_keyboard(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "back_entry":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🤖 داشبورد مدیریت سوپر سلف‌ربات VIP 🤖\n\nبرای دسترسی به امکانات، روی دکمه زیر کلیک کنید 👇", reply_markup=get_entry_keyboard(owner_id), parse_mode=ParseMode.HTML)

            elif action == "noop":
                await callback_query.answer()

            elif action == "p_forcejoin":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_forcejoin_text(owner_id, db), reply_markup=get_forcejoin_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "fj_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["force_join_status"] = not db[str(owner_id)].get("force_join_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_forcejoin_text(owner_id, db), reply_markup=get_forcejoin_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "fj_list":
                text, kb = get_forcejoin_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "fj_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["force_join_channels"] = []
                save_db(db)
                text, kb = get_forcejoin_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "p_readall":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_readall_text(owner_id, db), reply_markup=get_readall_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "seen_tog":
                key = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                aseen = db[str(owner_id)].get("auto_seen", {})
                aseen[key] = not aseen.get(key, False)
                db[str(owner_id)]["auto_seen"] = aseen
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_readall_text(owner_id, db), reply_markup=get_readall_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_tabchi":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_tabchi_text(owner_id, db), reply_markup=get_tabchi_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "tabchi_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["tabchi_status"] = not db[str(owner_id)].get("tabchi_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_tabchi_text(owner_id, db), reply_markup=get_tabchi_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "tabchi_antirip_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["tabchi_antirip"] = not db[str(owner_id)].get("tabchi_antirip", True)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_tabchi_text(owner_id, db), reply_markup=get_tabchi_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "tabchi_banners":
                text, kb = get_tabchi_banners_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "tabchi_clear_all":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["tabchi_banners"] = {}
                save_db(db)
                text, kb = get_tabchi_banners_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "tabchi_view":
                bnum = parts[2]
                banner = db.get(str(owner_id), {}).get("tabchi_banners", {}).get(bnum, {})
                text = f"📢 <b>بنر شماره {bnum}</b>\n\n{build_banner_html(banner)}"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=get_banner_detail_menu(owner_id, db, bnum), parse_mode=ParseMode.HTML)

            elif action == "tabchi_mode_tog":
                bnum = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                banners = db[str(owner_id)].get("tabchi_banners", {})
                if bnum in banners:
                    banners[bnum]["mode"] = "فور" if banners[bnum].get("mode", "کپی") == "کپی" else "کپی"
                    db[str(owner_id)]["tabchi_banners"] = banners
                    save_db(db)
                banner = banners.get(bnum, {})
                text = f"📢 <b>بنر شماره {bnum}</b>\n\n{build_banner_html(banner)}"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=get_banner_detail_menu(owner_id, db, bnum), parse_mode=ParseMode.HTML)

            elif action == "tabchi_targets":
                bnum = parts[2]
                text, kb = get_banner_targets_view(owner_id, db, bnum)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "tabchi_chat":
                bnum, cid = parts[2], parts[3]
                text = "📍 <b>جزئیات چت</b>"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=get_banner_chat_detail(owner_id, db, bnum, cid), parse_mode=ParseMode.HTML)

            elif action == "tabchi_chat_del":
                bnum, cid = parts[2], parts[3]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                banners = db[str(owner_id)].get("tabchi_banners", {})
                if bnum in banners and cid in banners[bnum].get("targets", {}):
                    banners[bnum]["targets"].pop(cid, None)
                    db[str(owner_id)]["tabchi_banners"] = banners
                    save_db(db)
                text, kb = get_banner_targets_view(owner_id, db, bnum)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🗑 حذف شد!")

            elif action == "tabchi_del":
                bnum = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                banners = db[str(owner_id)].get("tabchi_banners", {})
                banners.pop(bnum, None)
                db[str(owner_id)]["tabchi_banners"] = banners
                save_db(db)
                text, kb = get_tabchi_banners_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🗑 بنر حذف شد!")

            elif action == "p_monshi":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_monshi_text(owner_id, db), reply_markup=get_monshi_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "monshi_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["monshi_status"] = not db[str(owner_id)].get("monshi_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_monshi_text(owner_id, db), reply_markup=get_monshi_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action in PANEL_TEXTS: 
                if action not in ["p_ping", "p_info"] and not db.get(str(owner_id), {}).get("has_full_package", False) and action not in db.get(str(owner_id), {}).get("active_modules", []):
                    return await callback_query.answer("🔒 این قابلیت قفل است!", show_alert=True)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS[action], reply_markup=get_back_button(owner_id), parse_mode=ParseMode.HTML)
                
        await callback_query.answer()
    except Exception as e:
        print(f"Panel Callback Error: {e}\n{traceback.format_exc()}")

async def main():
    print("🚀 Panel Bot is starting (Safe Styling Mode)...")
    try:
        # همیشه قبل از polling، هر webhook قدیمی رو پاک می‌کنیم؛
        # اگه webhook فعال بمونه، polling هیچ آپدیتی دریافت نمی‌کنه (و هیچ خطایی هم نمی‌ده!)
        info = await bot.get_webhook_info()
        if info.url:
            print(f"⚠️ Webhook فعال پیدا شد و حذف شد: {info.url}")
            await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot)
    except Exception as e:
        print(f"Panel Bot Polling Error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    asyncio.run(main())
