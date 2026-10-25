import asyncio
import html as html_lib
import json
import os
import traceback
import re
import time
import base64
import io
import random
import panel_images
import struct

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    InlineQueryResultArticle, 
    InlineQueryResultPhoto,
    InlineQueryResultCachedPhoto,
    FSInputFile,
    InputTextMessageContent,
    InlineQuery,
    CallbackQuery,
    Message,
    MessageEntity
)

BOT_TOKEN = "8680885746:AAHJxTxn70VEnZbaWr3FIIFFBDk0FcVxC7I"

_PHOTO_MSGS = set()   # inline_message_id هایی که پیام پنل‌شان عکس‌دار است (متن آن‌ها «کپشن» است)

def _strip_html(t):
    return html_lib.unescape(re.sub(r"<[^>]+>", "", t or ""))

class PanelBot(Bot):
    """اگر پیام پنل عکس داشته باشد، ادیت متن را خودکار به ادیت کپشن تبدیل می‌کند (بدون تغییر بقیه‌ی کد)."""
    async def edit_message_text(self, text, **kw):
        imid = kw.get("inline_message_id")
        if imid and imid in _PHOTO_MSGS:
            return await self._edit_caption(imid, text, kw)
        try:
            return await super().edit_message_text(text, **kw)
        except TelegramBadRequest as e:
            if imid and "no text in the message" in str(e).lower():
                if len(_PHOTO_MSGS) > 5000: _PHOTO_MSGS.clear()
                _PHOTO_MSGS.add(imid)
                return await self._edit_caption(imid, text, kw)
            raise

    async def _edit_caption(self, imid, text, kw):
        extra = {}
        if "parse_mode" in kw: extra["parse_mode"] = kw["parse_mode"]
        if "reply_markup" in kw: extra["reply_markup"] = kw["reply_markup"]
        if len(text) > 1024:   # محدودیت کپشن تلگرام؛ تگ‌ها حذف و متن کوتاه می‌شود
            text = _strip_html(text)[:1020] + "…"
            extra["parse_mode"] = None
        return await self.edit_message_caption(inline_message_id=imid, caption=text, **extra)

bot = PanelBot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
# ───── چیدمان و اسم دکمه‌های پنل (برای تغییر چیدمان فقط همین بخش را ویرایش کنید؛ پیش‌نمایش ربات فروش هم از همین‌جا می‌خواند) ─────
PANEL_LAYOUT = [
    ["p_textmode", "p_clock", "p_guard"],
    ["p_ping", "p_logo", "p_locks", "p_action"],
    ["p_monshi", "p_filter", "p_v2ray"],
    ["p_autoreply", "p_forcejoin", "p_readall"],
    ["p_dl", "p_react", "p_spam"],
    ["p_mute", "p_info", "p_tag", "p_purge"],
    ["p_ai", "p_qr", "p_profile"],
    ["p_translate", "p_anim", "p_cheat"],
    ["p_tts", "p_music", "p_tabchi"],
    ["p_comment", "p_crypto", "p_schedule", "p_screen"],
]

PANEL_NAMES = {
    "p_textmode": "حالت متن",
    "p_clock": "ساعت",
    "p_guard": "نگهبان چت",
    "p_ping": "پینگ",
    "p_logo": "لوگو",
    "p_locks": "قفل‌ها",
    "p_action": "اکشن",
    "p_monshi": "منشی",
    "p_filter": "فیلترکلمات",
    "p_autoreply": "پاسخ‌خودکار",
    "p_forcejoin": "عضویت اجباری",
    "p_dl": "دانلودر",
    "p_react": "ریکت",
    "p_spam": "اسپم",
    "p_mute": "سکوت",
    "p_info": "آیدی",
    "p_tag": "تگ",
    "p_purge": "پاکسازی",
    "p_ai": "هوش مصنوعی",
    "p_translate": "ترجمه",
    "p_anim": "انیمیشن",
    "p_cheat": "تقلب",
    "p_tts": "متن به ویس",
    "p_music": "سرچ آهنگ",
    "p_tabchi": "تبچی",
    "p_comment": "کامنت اول",
    "p_crypto": "قیمت ارز",
    "p_readall": "سین‌زن خودکار",
    "p_v2ray": "پروکسی",
    "p_qr": "کیوآر کد",
    "p_profile": "مدیریت پروفایل",
    "p_schedule": "زمان‌دار",
    "p_screen": "اسکرین",
}

def safe_calc(expr):
    """ماشین‌حساب امن: فقط + - × ÷ و پرانتز، بدون eval و بدون توان (جلوگیری از قفل شدن CPU/RAM)."""
    import ast, operator
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
    uops = {ast.UAdd: operator.pos, ast.USub: operator.neg}
    expr = expr.replace("×", "*").replace("÷", "/").strip()
    if not expr or len(expr) > 60 or not re.fullmatch(r"[0-9+\-*/().\s]+", expr):
        return "Error"
    def ev(node, depth=0):
        if depth > 20: raise ValueError("deep")
        if isinstance(node, ast.Expression): return ev(node.body, depth + 1)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            r = ops[type(node.op)](ev(node.left, depth + 1), ev(node.right, depth + 1))
        elif isinstance(node, ast.UnaryOp) and type(node.op) in uops:
            r = uops[type(node.op)](ev(node.operand, depth + 1))
        else:
            raise ValueError("bad node")
        if abs(r) > 1e15: raise ValueError("too big")
        return r
    try:
        r = ev(ast.parse(expr, mode="eval"))
        if isinstance(r, float):
            r = round(r, 10)
            if r == int(r): r = int(r)
        return str(r)
    except Exception:
        return "Error"


calc_sessions = {}  # محاسبه‌های هر کاربر در ماشین‌حساب پنل

from db_store import load_db, save_db  # دیتابیس فایل‌های مجزا (data/users/*.json) با ذخیره‌ی diff/merge

IPC_DIR = "ipc_queue"

# ─── احراز درخواست پنل: فقط خودِ سلف (با توکن امضاشده) می‌تواند پنل را باز کند ───
import hmac, hashlib
PANEL_SECRET = os.environ.get("PANEL_SECRET", "AtlasSelf::panel::k9X2vQ7mLp4Rz8Wd")

def verify_panel_token(uid, token):
    try:
        now = int(time.time()) // 30
        for b in (now, now - 1, now - 2):
            exp = hmac.new(PANEL_SECRET.encode(), f"{uid}:{b}".encode(), hashlib.sha256).hexdigest()[:16]
            if hmac.compare_digest(exp, token): return True
    except Exception: pass
    return False

def ipc_push(uid, job):
    try:
        os.makedirs(IPC_DIR, exist_ok=True)
        fn = f"{uid}_{int(time.time()*1000)}_{os.urandom(3).hex()}"
        with open(os.path.join(IPC_DIR, fn + ".tmp"), "w", encoding="utf-8") as f: json.dump(job, f)
        os.replace(os.path.join(IPC_DIR, fn + ".tmp"), os.path.join(IPC_DIR, fn + ".json"))
    except Exception: pass

def decode_inline_id(inline_id):
    """(owner_peer, msg_id) از inline_message_id"""
    try:
        raw_b = base64.urlsafe_b64decode(inline_id + "=" * (-len(inline_id) % 4))
        if len(raw_b) == 24:
            _dc, owner, mid, _ah = struct.unpack("<iqiq", raw_b)
            return owner, mid
        if len(raw_b) == 20:
            _dc, mid, _ah = struct.unpack("<iqq", raw_b)
            return None, mid
    except Exception: pass
    return None, None

PSEND_DIR = "pending_psend"

def resolve_psend_text(raw_text, consume=False):
    """اگه متن به‌صورت توکن (§ref§...) از core اومده باشه، متن کامل رو از فایل موقت می‌خونه."""
    if not raw_text.startswith("§ref§"):
        return raw_text
    token = "".join(ch for ch in raw_text[len("§ref§"):] if ch.isalnum())
    fp = os.path.join(PSEND_DIR, token + ".txt")
    try:
        with open(fp, "r", encoding="utf-8") as f: txt = f.read()
        if consume:
            try: os.remove(fp)
            except Exception: pass
        return txt
    except Exception:
        return ""


def utf16_len(s):
    """محاسبه طول رشته بر اساس استاندارد UTF-16 تلگرام برای آفست‌گیری دقیق"""
    return len(s.encode('utf-16-le')) // 2

def get_expire_text(owner_id, db):
    u = db.get(str(owner_id), {})
    mah = u.get("mah_balance", 0)
    prices = db.get("config", {}).get("module_prices", {})
    drain = prices.get("full_package", 3)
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

# ───────────── عنوان پنل: ATLAS SELF با ایموجی پریمیوم (از طریق خودِ ربات) ─────────────
_ATLAS_EMOJI_ENTRY = {"A": "5460756900582797398", "T": "5461048550337034124", "L": "5461033792829407792",
                      "S": "5461173770108549567", "E": "5460628197592806055", "F": "5460764618639032630"}
_ATLAS_EMOJI_LIST = {"A": "5388653835726116435", "T": "5389044918268221677", "L": "5388936182581185576",
                     "S": "5388615172430518539", "E": "5388863314166045046", "F": "5388576522019820460"}

_ATLAS_FALLBACK = "⭐"

def _atlas_html(emoji_map, prefix=""):
    out = []
    for ch in "ATLAS SELF":
        cid = emoji_map.get(ch)
        # ⚠️ داخل تگ tg-emoji باید یک ایموجی واقعی باشد (نه حرف)؛ وگرنه تلگرام entity را نادیده می‌گیرد
        out.append(f'<tg-emoji emoji-id="{cid}">{_ATLAS_FALLBACK}</tg-emoji>' if cid else ch)
    return prefix + "".join(out)

ENTRY_TEXT_PLAIN = "ATLAS SELF"
LIST_TEXT_PLAIN = "› ATLAS SELF"
def entry_text_premium(): return _atlas_html(_ATLAS_EMOJI_ENTRY)
def list_text_premium(): return _atlas_html(_ATLAS_EMOJI_LIST, "› ")

async def edit_atlas_message(inline_message_id, premium_html, plain_text, kb):
    """اول با ایموجی پریمیوم ادیت می‌کنه؛ اگه تلگرام نپذیرفت، متن ساده می‌ذاره تا پنل هیچ‌وقت خراب نشه."""
    try:
        await bot.edit_message_text(inline_message_id=inline_message_id, text=premium_html, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "not modified" in str(e).lower(): return
        print(f"[DEBUG] ادیت با ایموجی پریمیوم ناموفق، متن ساده: {e}", flush=True)
        try:
            await bot.edit_message_text(inline_message_id=inline_message_id, text=plain_text, reply_markup=kb, parse_mode=ParseMode.HTML)
        except Exception as e2:
            if "not modified" not in str(e2).lower(): raise

def get_entry_keyboard(owner_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ورود به پنل", callback_data=f"enter|{owner_id}", style="success"), 
         InlineKeyboardButton(text="بستن پنل", callback_data=f"close|{owner_id}", style="danger")],
        [InlineKeyboardButton(text="🔋 شارژ من", callback_data=f"p_expire|{owner_id}", style="primary")]
    ])

def get_categories_keyboard(user_id):
    db = load_db()
    try:
        layout = PANEL_LAYOUT
        names = PANEL_NAMES
        user_data = db.get(str(user_id), {})
        active_modules = user_data.get("active_modules", [])
        has_full_package = user_data.get("has_full_package", False)
        free_modules = ["p_ping", "p_info"] 
        
        kb = []
        for idx, row in enumerate(layout):
            row_style = "primary"
            kb_row = []
            for btn_key in sorted(row, key=lambda k: k == "p_comment"):
                base_name = "حذف" if btn_key == "p_purge" else names.get(btn_key, btn_key)
                is_locked = False
                if btn_key not in free_modules and not has_full_package and btn_key not in active_modules: 
                    is_locked = True
                
                btn_name = f"🔒 {base_name}" if is_locked else f"『 {base_name} 』"
                kb_row.append(InlineKeyboardButton(text=btn_name, callback_data=f"{btn_key}|{user_id}", style=row_style))
            if kb_row:
                kb.append(kb_row)
            
        kb.append([InlineKeyboardButton(text="『 محتوا 』", callback_data=f"p_content|{user_id}", style="primary"),
                   InlineKeyboardButton(text="『 ساخت ویدیو گرد 』", callback_data=f"p_roundvideo|{user_id}", style="primary"),
                   InlineKeyboardButton(text="『 کپی پروفایل 』", callback_data=f"p_copyprofile|{user_id}", style="primary")])
        kb.append([
            InlineKeyboardButton(text="✨ ایموجی پریمیوم", callback_data=f"p_premium_emoji|{user_id}", style="primary"),
            InlineKeyboardButton(text="🧮 ماشین حساب", callback_data=f"calc_main|{user_id}", style="primary")
        ])
        kb.append([InlineKeyboardButton(text="🖼 عکس پنل", callback_data=f"pimg_menu|{user_id}", style="primary")])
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
    
    colon_label = {0: ":", 1: "⦂", 2: "بدون دو نقطه"}.get(u.get("clock_colon", 0), ":")
    hour_label = "12 ساعته" if u.get("clock_12h", False) else "24 ساعته"
    kb = [
        [InlineKeyboardButton(text=f"ساعت اسم: {'روشن' if name_active else 'خاموش'}", callback_data=f"clock_name_menu|{owner_id}", style="success" if name_active else "danger"),
         InlineKeyboardButton(text=f"ساعت بیو: {'روشن' if bio_active else 'خاموش'}", callback_data=f"clock_bio_menu|{owner_id}", style="success" if bio_active else "danger")],
        [InlineKeyboardButton(text=colon_label, callback_data=f"clock_colon_tog|{owner_id}", style="primary"),
         InlineKeyboardButton(text=hour_label, callback_data=f"clock_12h_tog|{owner_id}", style="primary")],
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
    if row: kb.append(row)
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
        [InlineKeyboardButton(text="📥 دانلودر اینستا، یوتیوب و تیک‌تاک", callback_data=f"dl_type_social|{owner_id}", style="primary"),
         InlineKeyboardButton(text="📥 دانلودر تلگرام", callback_data=f"dl_type_tg|{owner_id}", style="primary")],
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
    exceptions = db.get(str(owner_id), {}).get("locks_pv_exceptions", [])
    names = db.get(str(owner_id), {}).get("locks_pv_exception_names", {})
    if exceptions:
        import html as _html
        lines = "\n".join(f"🔸 {_html.escape(str(names.get(str(e)) or e))}" for e in exceptions)
        body = f"🔓 <b>افراد استثنا ({len(exceptions)}):</b>\n{lines}"
    else:
        body = "هنوز کسی به لیست استثنا اضافه نشده."
    text = f"{body}\n\nبرای اضافه کردن:\n<code>.افزودن استثنا (یوزرنیم یا آیدی عددی)</code>\nبرای حذف:\n<code>.حذف استثنا (یوزرنیم یا آیدی عددی)</code>"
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
    kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_v2ray_text(owner_id, db):
    items = db.get("config", {}).get("shared_proxies", [])
    body = "\n\n".join(html_lib.escape(i) for i in items) if items else "هنوز پروکسی‌ای استخراج نشده."
    return f"🛡 <b>پروکسی</b>\n\nآخرین پروکسی‌های استخراج‌شده:\n\n{body}\n\nبرای دریافت لیست تازه:\n<code>.پروکسی</code>"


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


def _u16_len(t):
    return len(t.encode("utf-16-le")) // 2


def render_custom_emoji_html(text, ents):
    """متن + entityهای ایموجی پریمیوم → HTML امن برای نمایش در ربات."""
    raw16 = text.encode("utf-16-le")
    parts, cursor = [], 0
    try:
        customs = sorted((e for e in ents or [] if e.get("type") == "CUSTOM_EMOJI"), key=lambda e: e["offset"])
    except Exception:
        customs = []
    for e in customs:
        if e["offset"] < cursor: continue
        parts.append(html_lib.escape(raw16[cursor * 2:e["offset"] * 2].decode("utf-16-le", errors="ignore")))
        fb = raw16[e["offset"] * 2:(e["offset"] + e["length"]) * 2].decode("utf-16-le", errors="ignore")
        parts.append(f'<tg-emoji emoji-id="{e["custom_emoji_id"]}">{html_lib.escape(fb)}</tg-emoji>')
        cursor = e["offset"] + e["length"]
    parts.append(html_lib.escape(raw16[cursor * 2:].decode("utf-16-le", errors="ignore")))
    return "".join(parts)


ROUND_VIDEO_TEXT = (
    "⭕ <b>ساخت ویدیو گرد</b>\n\n"
    "روی یک ویدیو ریپلای کن و دستور رو بفرست؛ ویدیو به ویدیو گرد (ویدیو مسیج) تبدیل و توی همون چت ارسال می‌شه. ویدیو اصلی پاک نمی‌شه.\n\n"
    "🔸 <code>.ویدیو مسیج</code> (ریپلای روی ویدیو)"
)

COPY_PROFILE_TEXT = (
    "👥 <b>کپی پروفایل</b>\n\n"
    "روی پیام هر کسی ریپلای کن و دستور رو بفرست؛ عکس پروفایل، اسم (نام و نام خانوادگی) و بیوگرافی‌اش روی اکانت خودت کپی می‌شه.\n\n"
    "🔸 <code>.کپی پروفایل</code> (ریپلای) — عکس + اسم + بیو\n"
    "🔸 <code>.کپی عکس</code> (ریپلای)\n"
    "🔸 <code>.کپی اسم</code> (ریپلای)\n"
    "🔸 <code>.کپی بیو</code> (ریپلای)"
)


def get_content_text(owner_id, db):
    count = len(db.get(str(owner_id), {}).get("content_words", {}))
    return (
        "📝 <b>محتوا</b>\n\n"
        "یک دستور دلخواه برای متن‌های پرتکرارت ثبت کن؛ بعد از ارسال همون دستور، پیامت خودکار با متن جایگزین ویرایش می‌شه.\n\n"
        "🔸 <code>.محتوا متن نقطه‌دار = متن جواب</code>\n"
        "مثال: <code>.محتوا .شماره کارت = 603733.....</code>\n"
        "🗑 <code>.محتوا حذف .شماره کارت</code>\n\n"
        f"📌 تعداد محتوا های ثبت شده : <b>{count}</b>"
    )


def get_content_menu(owner_id, db):
    kb = [
        [InlineKeyboardButton(text="📋 لیست محتوا ها", callback_data=f"content_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_content_list_view(owner_id, db):
    words = db.get(str(owner_id), {}).get("content_words", {})
    kb = []
    for i, key in enumerate(list(words.keys())[:90]):
        kb.append([InlineKeyboardButton(text=str(key)[:60], callback_data=f"content_item|{owner_id}|{i}", style="primary")])
    if words:
        kb.append([InlineKeyboardButton(text="🧹 پاکسازی محتوا ها", callback_data=f"content_clear|{owner_id}", style="primary")])
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"p_content|{owner_id}", style="danger")])
    text = "📋 <b>لیست محتوا ها</b>\n\nروی هر مورد بزن تا دستور و متن جایگزینش رو ببینی." if words else "📭 هنوز محتوایی ثبت نشده."
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_content_item_view(owner_id, db, idx):
    words = db.get(str(owner_id), {}).get("content_words", {})
    items = list(words.items())
    kb = [[InlineKeyboardButton(text="بازگشت", callback_data=f"content_list|{owner_id}", style="danger")]]
    if idx < 0 or idx >= len(items):
        return "❌ این مورد پیدا نشد.", InlineKeyboardMarkup(inline_keyboard=kb)
    kb = [[InlineKeyboardButton(text="🗑 حذف این محتوا", callback_data=f"content_del|{owner_id}|{idx}", style="danger")],
          [InlineKeyboardButton(text="بازگشت", callback_data=f"content_list|{owner_id}", style="danger")]]
    key, reply = items[idx]
    ents = db.get(str(owner_id), {}).get("content_ents", {}).get(key, [])
    reply = str(reply)
    if len(reply) > 3000: reply, ents = reply[:3000] + "…", [e for e in ents if e["offset"] + e["length"] <= _u16_len(reply[:3000])]
    reply = render_custom_emoji_html(reply, ents)
    text = f"📝 <b>دستور :</b> <code>{html_lib.escape(str(key))}</code>\n\n<b>متن جایگزین :</b>\n{reply}"
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def get_autoreply_text(owner_id, db):
    u = db.get(str(owner_id), {})
    count = len(u.get("auto_reply_words", {}))
    is_on = u.get("auto_reply_status", False)
    status_line = "وضعیت : <b>روشن</b> ✅" if is_on else "وضعیت : <b>خاموش</b>"
    return (
        "💬 <b>پاسخ‌دهنده خودکار</b>\n\n"
        "هر کلمه‌ای رو که ثبت کنی، وقتی کسی دقیقاً همون کلمه رو برات بفرسته، پاسخی که تعیین کردی خودکار براش ارسال می‌شه.\n\n"
        "🔸 <code>.افزودن پاسخ کلمه = پاسخ</code>\n"
        "🗑 <code>.حذف پاسخ کلمه</code>\n\n"
        f"📌 تعداد پاسخ ها : <b>{count}</b>\n"
        f"{status_line}"
    )


def get_autoreply_menu(owner_id, db):
    is_on = db.get(str(owner_id), {}).get("auto_reply_status", False)
    kb = [
        [InlineKeyboardButton(text="✔ روشن" if is_on else "✘ خاموش", callback_data=f"autoreply_tog|{owner_id}", style="success" if is_on else "danger")],
        [InlineKeyboardButton(text="📋 لیست پاسخ‌ها", callback_data=f"autoreply_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def get_autoreply_list_view(owner_id, db):
    words = db.get(str(owner_id), {}).get("auto_reply_words", {})
    if words:
        lines, total, shown = [], 0, 0
        for w, r in words.items():
            line = f"🔸 {html_lib.escape(str(w))} ⬅️ {html_lib.escape(str(r))}"
            if total + len(line) > 3300:
                break
            lines.append(line); total += len(line) + 1; shown += 1
        body = "📋 <b>لیست پاسخ‌ها (کلمه ⬅️ پاسخ):</b>\n" + "\n".join(lines)
        if shown < len(words):
            body += f"\n\n… و {len(words) - shown} مورد دیگر"
    else:
        body = "📭 هنوز پاسخی ثبت نشده."
    kb = [
        [InlineKeyboardButton(text="🧹 پاکسازی لیست", callback_data=f"autoreply_clear_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"p_autoreply|{owner_id}", style="danger")]
    ]
    return body, InlineKeyboardMarkup(inline_keyboard=kb)


def text_with_premium_emoji_html(raw_text, ents):
    """متن + entityهای ایموجی پریمیوم ذخیره‌شده → HTML با تگ tg-emoji (بقیه‌ی متن escape میشه)."""
    customs = sorted((e for e in (ents or []) if e.get("custom_emoji_id")), key=lambda e: e["offset"])
    if not customs:
        return html_lib.escape(raw_text)
    raw_utf16 = raw_text.encode("utf-16-le")
    parts_html, cursor = [], 0
    for e in customs:
        start, length = e["offset"], e["length"]
        if start < cursor or (start + length) * 2 > len(raw_utf16): continue
        parts_html.append(html_lib.escape(raw_utf16[cursor * 2:start * 2].decode("utf-16-le", errors="ignore")))
        fb = raw_utf16[start * 2:(start + length) * 2].decode("utf-16-le", errors="ignore")
        parts_html.append(f'<tg-emoji emoji-id="{e["custom_emoji_id"]}">{html_lib.escape(fb)}</tg-emoji>')
        cursor = start + length
    parts_html.append(html_lib.escape(raw_utf16[cursor * 2:].decode("utf-16-le", errors="ignore")))
    return "".join(parts_html)


def get_monshi_text(owner_id, db):
    u = db.get(str(owner_id), {})
    text = u.get("monshi_text", "سلام! در اسرع وقت پاسخ می‌دهم. 🌹")
    delay = u.get("monshi_delay", 60)
    is_on = u.get("monshi_status", False)
    status_line = "وضعیت: <b>روشن</b> ✅" if is_on else "وضعیت: <b>خاموش</b>"
    return (
        "🤖 <b>منشی هوشمند</b>\n\n"
        "وقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ تایمی که تنظیم می‌کنی، از ارسال دوباره برای همون فرد جلوگیری می‌کنه.\n\n"
        "🔸 <code>.منشی متن [متن]</code>\n🔸 <code>.منشی تایم [ثانیه]</code>\n\n"
        f"📝 متن فعلی: {text_with_premium_emoji_html(text, u.get('monshi_entities'))}\n⏱ تایم فعلی: {delay} ثانیه\n{status_line}"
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
    labels = [("contacts", "مخاطبین"), ("strangers", "غریبه‌ها"), ("groups", "گروه‌ها"), ("channels", "کانال‌ها")]
    for key, name in labels:
        lines.append(f"{'✅' if aseen.get(key) else '❌'} {name}")
    return (
        "👁‍🗨 <b>سین‌زن خودکار</b>\n\n"
        "هر دسته‌ای که فعال کنی، از همون لحظه فقط پیام‌های جدیدِ همون دسته خودکار سین می‌خورن (پیام‌های نخونده‌ی قبلی دست نمی‌خورن).\n\n"
        + "\n".join(lines)
    )


def get_readall_menu(owner_id, db):
    aseen = db.get(str(owner_id), {}).get("auto_seen", {})
    def btn(key, name): return InlineKeyboardButton(text=("✔ " if aseen.get(key) else "✘ ") + name, callback_data=f"seen_tog|{owner_id}|{key}", style="success" if aseen.get(key) else "danger")
    kb = [
        [btn("contacts", "مخاطبین"), btn("strangers", "غریبه‌ها")],
        [btn("groups", "گروه‌ها"), btn("channels", "کانال‌ها")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def _comment_chan_name(c):
    c = str(c)
    return c if c.lstrip("-").isdigit() else f"@{c}"


def get_comment_text(owner_id, db):
    u = db.get(str(owner_id), {})
    text = html_lib.escape(str(u.get("first_comment_text", "اول! 🚀")))
    count = len(u.get("first_comment_channels", []))
    status = "روشن" if u.get("first_comment_status", True) else "خاموش"
    return (
        "📝 <b>کامنت اول</b>\n\n"
        "متن دلخواهت را برای ارسال به‌عنوان اولین کامنت تنظیم کن و کانال‌ها را ثبت کن.\n\n"
        "🔸 دستور متن کامنت: <code>.متن کامنت (متن)</code>\n"
        "🔸 افزودن کانال: <code>.کامنت افزودن @channel</code>\n\n"
        f"📝 <b>متن فعلی:</b> {text}\n"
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
    channels = db.get(str(owner_id), {}).get("first_comment_channels", [])
    if channels:
        body = "📋 <b>کانال‌های ثبت‌شده:</b>\n" + "\n".join(f"🔸 {html_lib.escape(_comment_chan_name(c))}" for c in channels)
    else:
        body = "📭 هنوز کانالی ثبت نشده."
    text = (
        f"{body}\n\n"
        "🔸 افزودن کانال: <code>.کامنت افزودن @channel</code>\n"
        "🔸 حذف کانال: <code>.کامنت حذف @channel</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🧹 پاکسازی لیست", callback_data=f"comment_clear|{owner_id}", style="primary")],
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
        [InlineKeyboardButton(text=title, callback_data="noop", style="primary"), InlineKeyboardButton(text="نام گروه/پیوی/کانال", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=f"{banner_count} بنر ثبت‌شده", callback_data="noop", style="primary"), InlineKeyboardButton(text="بنر", callback_data="noop", style="primary")],
        [InlineKeyboardButton(text=f"{interval} ثانیه", callback_data="noop", style="primary"), InlineKeyboardButton(text="زمان", callback_data="noop", style="primary")],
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



# ───────────── بخش «عکس پنل»: عکس بالای پیام پنل (هر بار یکی از عکس‌ها، تصادفی) ─────────────
PIMG_WAIT_SECONDS = 180
_pimg_wait = {}   # owner_id -> req فعال (برای لغو/جایگزینی انتظار)

def _public_base():
    base = os.environ.get("PANEL_IMG_BASE", "").strip().rstrip("/")
    if not base and os.environ.get("SPACE_HOST"):
        base = "https://" + os.environ["SPACE_HOST"].strip()
    return base

async def _owner_profile_bytes(owner_id):
    try:
        ph = await bot.get_user_profile_photos(owner_id, limit=1)
        if not ph.total_count: return None
        f = await bot.get_file(ph.photos[0][-1].file_id)
        buf = io.BytesIO()
        await bot.download_file(f.file_path, buf)
        return buf.getvalue()
    except Exception as e:
        print(f"[PANEL-IMG] دریافت عکس پروفایل ناموفق: {e!r}", flush=True)
        return None

async def build_panel_photo_result(owner_id):
    """یکی از عکس‌های کاربر را تصادفی انتخاب می‌کند (با پروفایل جایگذاری‌شده) و نتیجه‌ی اینلاین عکس‌دار می‌سازد؛ بدون عکس → None."""
    db = load_db()
    imgs = [(i, e) for i, e in panel_images.list_imgs(db, owner_id) if os.path.exists(panel_images.img_file(owner_id, i))]
    if not imgs: return None
    iid, entry = random.choice(imgs)
    profile = None
    if (not entry.get("no_profile")) and entry.get("x") is not None and entry.get("y") is not None:
        profile = await _owner_profile_bytes(owner_id)
    name = await asyncio.to_thread(panel_images.compose, owner_id, iid, entry, profile)
    if not name: return None
    await asyncio.to_thread(panel_images.cleanup_tmp)
    path = os.path.join(panel_images.TMP_DIR, name)
    kb = get_entry_keyboard(owner_id)
    storage = os.environ.get("PANEL_IMG_CHAT", "").strip()
    if storage:   # روش دوم: آپلود در یک چت ذخیره‌سازی و استفاده از file_id (نیازی به آدرس عمومی نیست)
        sent = await bot.send_photo(int(storage) if storage.lstrip("-").isdigit() else storage, FSInputFile(path))
        fid = sent.photo[-1].file_id
        try: await bot.delete_message(sent.chat.id, sent.message_id)
        except Exception: pass
        return InlineQueryResultCachedPhoto(id="panel_photo", photo_file_id=fid, caption=ENTRY_TEXT_PLAIN,
                                            parse_mode=ParseMode.HTML, reply_markup=kb)
    base = _public_base()
    if not base:
        print("[PANEL-IMG] نه PANEL_IMG_BASE/SPACE_HOST و نه PANEL_IMG_CHAT تنظیم شده؛ پنل بدون عکس باز می‌شود.", flush=True)
        return None
    url = f"{base}/pimg/{name}"
    return InlineQueryResultPhoto(id="panel_photo", photo_url=url, thumbnail_url=url,
                                  photo_width=entry.get("w"), photo_height=entry.get("h"),
                                  caption=ENTRY_TEXT_PLAIN, parse_mode=ParseMode.HTML, reply_markup=kb)

def get_pimg_menu(owner_id, db, note=""):
    imgs = panel_images.list_imgs(db, owner_id)
    text = ("🖼 <b>عکس پنل</b>\n\n"
            "عکس‌هایی که اینجا آپلود کنی، بالای پیام پنل نمایش داده می‌شوند؛ اگر چند عکس داشته باشی، هر بار که پنل باز می‌شود یکی از آن‌ها تصادفی می‌آید.\n\n"
            f"📂 تعداد عکس‌ها: <b>{len(imgs)}</b> از {panel_images.MAX_IMGS}")
    if imgs: text += "\n\nروی شماره‌ی هر عکس بزن تا تنظیماتش باز شود."
    if note: text += f"\n\n{note}"
    kb = [[InlineKeyboardButton(text="📤 آپلود عکس", callback_data=f"pimg_up|{owner_id}", style="success")]]
    row = []
    for n, (iid, _e) in enumerate(imgs, 1):
        row.append(InlineKeyboardButton(text=str(n), callback_data=f"pimg_open|{owner_id}|{iid}", style="primary"))
        if len(row) == 5: kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")])
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

def get_pimg_detail(owner_id, db, iid, note=""):
    imgs = panel_images.list_imgs(db, owner_id)
    pos = next((n for n, (i, _e) in enumerate(imgs, 1) if i == iid), None)
    if pos is None: return get_pimg_menu(owner_id, db, "⚠️ این عکس پیدا نشد.")
    e = imgs[pos - 1][1]
    no_prof = bool(e.get("no_profile"))
    has_xy = e.get("x") is not None and e.get("y") is not None
    text = f"🖼 <b>تنظیمات عکس شماره {pos}</b>\n\n📐 ابعاد عکس: <code>{e.get('w','?')}×{e.get('h','?')}</code>\n"
    if no_prof:
        text += "👤 جایگذاری پروفایل: <b>خاموش</b> (این عکس بدون پروفایل نمایش داده می‌شود)"
    elif has_xy:
        text += f"👤 مکان پروفایل: x=<code>{e['x']}</code> ، y=<code>{e['y']}</code> ، اندازه=<code>{e.get('size', panel_images.DEFAULT_SIZE)}</code>"
    else:
        text += "👤 مکان پروفایل هنوز تنظیم نشده (تا تنظیم نکنی پروفایلی جایگذاری نمی‌شود)."
    if note: text += f"\n\n{note}"
    kb = [
        [InlineKeyboardButton(text="🗑 حذف عکس", callback_data=f"pimg_del|{owner_id}|{iid}", style="danger")],
        [InlineKeyboardButton(text="📍 تنظیم مکان پروفایل", callback_data=f"pimg_pos|{owner_id}|{iid}", style="primary")],
        [InlineKeyboardButton(text=f"بدون نیاز به پروفایل: {'روشن ✅' if no_prof else 'خاموش'}", callback_data=f"pimg_tog|{owner_id}|{iid}", style="success" if no_prof else "primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"pimg_menu|{owner_id}", style="danger")],
    ]
    return text, InlineKeyboardMarkup(inline_keyboard=kb)

async def _pimg_edit(imid, text, kb):
    try:
        await bot.edit_message_text(inline_message_id=imid, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception as e:
        if "not modified" not in str(e).lower(): print(f"[PANEL-IMG] edit: {e!r}", flush=True)

async def _pimg_wait_and_refresh(owner_id, imid, req, kind, img_id):
    _pimg_wait[owner_id] = req
    res_fp = os.path.join(IPC_DIR, f"res_{req}.json")
    result = None
    for _ in range(int(PIMG_WAIT_SECONDS / 0.5)):
        await asyncio.sleep(0.5)
        if _pimg_wait.get(owner_id) != req: return      # لغو شد یا درخواست جدیدتری آمد
        if os.path.exists(res_fp):
            try:
                with open(res_fp, "r", encoding="utf-8") as f: result = json.load(f)
            except Exception: result = None
            try: os.remove(res_fp)
            except Exception: pass
            if result is not None: break
    _pimg_wait.pop(owner_id, None)
    db = load_db()
    if result is None:
        ipc_push(owner_id, {"type": "await_cancel"})
        note = "⌛ زمان انتظار تمام شد؛ دوباره دکمه را بزن."
        text, kb = get_pimg_detail(owner_id, db, img_id, note) if kind == "coords" else get_pimg_menu(owner_id, db, note)
    elif not result.get("ok"):
        note = f"⚠️ {result.get('err') or 'ناموفق بود.'}"
        text, kb = get_pimg_detail(owner_id, db, img_id, note) if kind == "coords" else get_pimg_menu(owner_id, db, note)
    elif kind == "upload":
        text, kb = get_pimg_menu(owner_id, db, "✅ عکس ذخیره شد.")
    else:
        text, kb = get_pimg_detail(owner_id, db, result.get("img") or img_id, "✅ مکان پروفایل ذخیره شد.")
    await _pimg_edit(imid, text, kb)

async def handle_pimg(callback_query, action, parts, owner_id, db):
    imid = callback_query.inline_message_id
    iid = parts[2] if len(parts) > 2 else None
    if action == "pimg_menu":
        _pimg_wait.pop(owner_id, None); ipc_push(owner_id, {"type": "await_cancel"})
        text, kb = get_pimg_menu(owner_id, db)
    elif action == "pimg_open":
        _pimg_wait.pop(owner_id, None); ipc_push(owner_id, {"type": "await_cancel"})
        text, kb = get_pimg_detail(owner_id, db, iid)
    elif action == "pimg_up":
        if len(panel_images.list_imgs(db, owner_id)) >= panel_images.MAX_IMGS:
            return await callback_query.answer(f"حداکثر {panel_images.MAX_IMGS} عکس مجاز است؛ اول یکی را حذف کن.", show_alert=True)
        req = os.urandom(4).hex()
        ipc_push(owner_id, {"type": "await_input", "kind": "upload", "req": req})
        asyncio.create_task(_pimg_wait_and_refresh(owner_id, imid, req, "upload", None))
        text = ("📤 <b>آپلود عکس</b>\n\nحالا همین‌جا یا در هر چتی، با اکانت خودت یک <b>عکس</b> بفرست تا ذخیره شود "
                "(پیام عکس بعد از ذخیره خودکار پاک می‌شود).\n\n⏳ تا ۳ دقیقه منتظرم.")
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو", callback_data=f"pimg_menu|{owner_id}", style="danger")]])
    elif action == "pimg_pos":
        e = dict((db.get(str(owner_id), {}).get("panel_imgs") or {}).get(iid) or {})
        if not e: return await callback_query.answer("این عکس پیدا نشد.", show_alert=True)
        req = os.urandom(4).hex()
        ipc_push(owner_id, {"type": "await_input", "kind": "coords", "img": iid, "req": req})
        asyncio.create_task(_pimg_wait_and_refresh(owner_id, imid, req, "coords", iid))
        text = (f"📍 <b>تنظیم مکان پروفایل</b>\n\nابعاد عکس: <code>{e.get('w','?')}×{e.get('h','?')}</code> پیکسل\n\n"
                "مختصات را با اکانت خودت در هر چتی بفرست:\n<code>x y اندازه</code>\n\n"
                "• <b>x و y</b>: فاصله‌ی گوشه‌ی بالا-چپِ پروفایل از گوشه‌ی بالا-چپِ عکس (پیکسل)\n"
                f"• <b>اندازه</b>: قطر دایره‌ی پروفایل (اختیاری، پیش‌فرض {panel_images.DEFAULT_SIZE})\n\n"
                "مثال: <code>120 340 200</code>\n\n⏳ تا ۳ دقیقه منتظرم.")
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="لغو", callback_data=f"pimg_open|{owner_id}|{iid}", style="danger")]])
    elif action == "pimg_tog":
        cur = (db.get(str(owner_id), {}).get("panel_imgs") or {}).get(iid)
        if cur is None: return await callback_query.answer("این عکس پیدا نشد.", show_alert=True)
        await asyncio.to_thread(panel_images.update_image, owner_id, iid, no_profile=not bool(cur.get("no_profile")))
        text, kb = get_pimg_detail(owner_id, load_db(), iid)
    elif action == "pimg_del":
        ok = await asyncio.to_thread(panel_images.delete_image, owner_id, iid)
        text, kb = get_pimg_menu(owner_id, load_db(), "🗑 عکس حذف شد." if ok else "⚠️ این عکس پیدا نشد.")
    else:
        return
    await _pimg_edit(imid, text, kb)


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
    "p_autoreply": "💬 <b>پاسخ‌دهنده خودکار</b>",
    "p_dl": "📥 <b>دانلودر مدیا</b>\n\nدو تا ابزار مجزا: یکی برای اینستا/یوتیوب/تیک‌تاک، یکی برای دانلود مدیای تلگرامی (حتی اگه فوروارد بسته باشه).",
    "p_react": "❤️ <b>ریکت‌زن خودکار</b>",
    "p_spam": "💣 <b>موتور اسپم</b>\n\nهر متنی رو با هر سرعتی که بخوای، پشت‌سرهم توی همین چت می‌فرسته.\n\n🔸 <code>.اسپم [تعداد] [سرعت] [متن]</code>\n\nسرعت یا یه عدد (ثانیه) هست، یا یکی از: سریع، متوسط، آهسته.\n\nمثال: <code>.اسپم 10 سریع سلام</code>",
    "p_mute": "🔇 <b>سکوت</b>\n\nروی پیام یه نفر ریپلای کن؛ پیام‌های بعدیش توی همین چت خودکار پاک می‌شن.\n\n🔸 <code>.سکوت</code>\n🔸 <code>.ازادی</code>",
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
    "p_crypto": "💰 <b>قیمت ارزها</b>\n\nقیمت لحظه‌ای دلار، طلا، سکه و بیش از ۵۰ ارز و رمزارز رو برات میاره.\n\n🔸 <code>.ارز</code> (لیست کامل)\n🔸 <code>.دلار</code>\n🔸 <code>.طلا</code> (۱۸ عیار، ۲۴ عیار، مثقال، اونس)\n🔸 <code>.سکه</code> (امامی، بهار آزادی، نیم، ربع، گرمی)\n🔸 <code>.[نام ارز]</code> (مثال: <code>.تتر</code>, <code>.بیتکوین</code>)\n🔸 تکی: <code>.طلا۱۸</code> <code>.طلا۲۴</code> <code>.مثقال</code> <code>.اونس</code> <code>.امامی</code> <code>.بهار</code> <code>.نیم</code> <code>.ربع</code> <code>.گرمی</code>",
    "p_readall": "👁‍🗨 <b>سین‌زن چت‌ها</b>",
    "p_v2ray": "🛡 <b>پروکسی</b>\n\nجدیدترین پروکسی‌های تلگرام رو از چند کانال معتبر برات جمع می‌کنه.\n\n🔸 <code>.پروکسی</code>",
    "p_qr": "⬛️ <b>کیوآر کد</b>\n\nمتن، لینک یا عکسی که بدی رو تبدیل به کیوآرکد می‌کنه؛ برعکسش هم می‌تونه از روی عکس یه کیوآرکد، محتواش رو بخونه.\n\n🔸 <code>.کیوار ساخت [متن یا لینک]</code>\n🔸 <code>.کیوار خواندن</code> (با ریپلای روی عکس کیوآرکد)",
    "p_profile": "👤 <b>مدیریت پروفایل</b>\n\nبدون نیاز به رفتن به پروفایل، اطلاعات حسابت رو مستقیم از همین چت تغییر بده.\n\n🔸 <code>.پروفایل عکس</code> (ریپلای روی یک عکس)\n🔸 <code>.پروفایل اسم رضا | محمدی</code>\n🔸 <code>.پروفایل بیو [متن]</code>\n🔸 <code>.پروفایل یوزرنیم [ID]</code>",
    "p_schedule": "⏱ <b>زمان‌دار</b>\n\nپیامت رو بعد از چند ثانیه خودکار توی همین چت می‌فرسته.\n\n🔸 <code>.زماندار [ثانیه] [متن پیام]</code>\n\nمثال: <code>.زماندار 60 سلام</code>",
    "p_screen": "📸 <b>اسکرین</b>\n\nیه پیام رو به‌شکل اسکرین‌شات برات می‌سازه و می‌فرسته.\n\n🔸 <code>.اسکرین</code> (ریپلای روی پیام موردنظر)"
}

@dp.message(Command("start"))
async def cmd_start(message: Message):
    # عمداً هیچ پیامی ارسال نمی‌شود
    return


@dp.inline_query()
async def inline_helper_query(inline_query: InlineQuery):
    print(f"[DEBUG] inline_query از {inline_query.from_user.id}: {inline_query.query!r}", flush=True)
    query_text = inline_query.query

    # فقط درخواست‌های امضاشدهٔ خودِ سلف پنل را باز می‌کنند؛ تایپ دستی @AtlasInlineBot panel جواب نمی‌دهد
    _base, _sep, _tok = query_text.rpartition("@@")
    if _sep and (_base.lower() == "panel" or _base.startswith("feature|")):
        if not verify_panel_token(inline_query.from_user.id, _tok):
            return await inline_query.answer([], cache_time=0, is_personal=True)
        query_text = _base
    elif query_text.lower() == "panel" or query_text.startswith("feature|"):
        return await inline_query.answer([], cache_time=0, is_personal=True)

    if query_text.lower() == "panel":
        owner_id = inline_query.from_user.id
        try:
            photo_result = await build_panel_photo_result(owner_id)
        except Exception as e:
            photo_result = None
            print(f"[PANEL-IMG] ساخت عکس پنل ناموفق (پنل بدون عکس باز می‌شود): {e!r}\n{traceback.format_exc()}", flush=True)
        if photo_result is not None:
            return await inline_query.answer([photo_result], cache_time=0, is_personal=True)
        result = InlineQueryResultArticle(
            id="panel_main",
            title="پنل مدیریت سلف‌ربات", 
            input_message_content=InputTextMessageContent(
                message_text=ENTRY_TEXT_PLAIN,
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
                "p_premium_emoji": "✨ <b>ایموجی پریمیوم</b>\n\nهر ایموجی ساده‌ای که ثبت کنی، می‌تواند خودکار به ایموجی پریمیوم واقعی تبدیل شود.",
                "calc_main": "🧮 <b>ماشین حساب هوشمند</b>\n\nبا دکمه‌های شیشه‌ای محاسبه کن.",
                "p_content": "📝 <b>محتوا</b>",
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
                "p_autoreply": get_autoreply_text(owner_id, _feature_db),
                "p_content": get_content_text(owner_id, _feature_db),
                "p_v2ray": get_v2ray_text(owner_id, _feature_db),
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
                    get_monshi_menu(owner_id, load_db()) if feature_key == "p_monshi" else
                    get_autoreply_menu(owner_id, load_db()) if feature_key == "p_autoreply" else
                    get_content_menu(owner_id, load_db()) if feature_key == "p_content" else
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
        if ent_str.startswith("§ref§"):
            try:
                _pl = json.loads(resolve_psend_text(ent_str))
                ent_str, raw_text = _pl["ents"], _pl["text"]
            except Exception:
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
            _, target_uid, labels_str = query_text.split("|", 2)
        except ValueError:
            return
        kb_rows = []
        for pair in labels_str.split("|"):
            if "::" not in pair: continue
            label, link = pair.split("::", 1)
            kb_rows.append([InlineKeyboardButton(text=label, url=link, style="primary")])
        kb_rows.append([InlineKeyboardButton(text="✅ بررسی عضویت", callback_data=f"fj_check|{target_uid}", style="success")])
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
        raw_text = resolve_psend_text(raw_text)
        if not raw_text: return

        placeholder_inner = html_lib.escape(raw_text)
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

def is_word_trigger(s):
    # اگه تریگر حتی یه حرف الفبایی (فارسی/عربی/لاتین) داشته باشه، «کلمه» حساب میشه و باید با فاصله جدا شده باشه.
    # ایموجی/نماد خالص نیازی به مرزبندی نداره (چسبیده هم باید تبدیل بشه).
    return any(ch.isalpha() for ch in s)


def substitute_premium_emoji(raw_text, emap):
    inner_html_parts = []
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
                    inner_html_parts.append(f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>')
                else:
                    inner_html_parts.append(fb)
                i += len(trigger)
                matched = True
                break
        if not matched:
            inner_html_parts.append(html_lib.escape(raw_text[i]))
            i += 1
    return "".join(inner_html_parts)


@dp.chosen_inline_result()
async def handle_chosen_inline(chosen):
    query_text = chosen.query

    if getattr(chosen, "result_id", "") in ("panel_main", "panel_photo") and chosen.inline_message_id:
        # تلگرام ایموجی پریمیومِ پیامی که «اکانت کاربر» می‌فرستد را حذف می‌کند (مخصوصاً اگر اکانت پریمیوم نباشد)،
        # پس پیام اول ساده فرستاده می‌شود و همین‌جا توسط خودِ ربات با ایموجی پریمیوم ادیت می‌شود.
        if chosen.result_id == "panel_photo": _PHOTO_MSGS.add(chosen.inline_message_id)
        try:
            await edit_atlas_message(chosen.inline_message_id, entry_text_premium(), ENTRY_TEXT_PLAIN, get_entry_keyboard(chosen.from_user.id))
        except Exception as e:
            print(f"[DEBUG] خطا در ادیت پیام اول پنل: {e}", flush=True)
        return

    if query_text.startswith("raw_ent|"):
        try:
            _, ent_str, raw_text = query_text.split("|", 2)
        except ValueError:
            return
        if ent_str.startswith("§ref§"):
            try:
                _pl = json.loads(resolve_psend_text(ent_str, consume=True))
                ent_str, raw_text = _pl["ents"], _pl["text"]
            except Exception:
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

    raw_text = resolve_psend_text(raw_text, consume=True)
    if not raw_text: return

    owner_id = chosen.from_user.id
    db = load_db()
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})

    inner_html = substitute_premium_emoji(raw_text, emap)

    if mode_code == "b": final_html = f"<b>{inner_html}</b>"
    elif mode_code == "i": final_html = f"<i>{inner_html}</i>"
    elif mode_code == "c": final_html = f"<code>{inner_html}</code>"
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
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})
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
        "<code>.ثبت ایموجی (پریمیوم) (ساده)</code>\n\n\n"
        f"📌 تعداد ثبت‌شده: <b>{len(emap)}</b>"
    )
    return text, InlineKeyboardMarkup(inline_keyboard=kb)


def build_premium_emoji_list_view(owner_id, db):
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})
    MAX_SHOW = 30
    if emap:
        lines_list = []
        for trg, info in list(emap.items())[:MAX_SHOW]:
            eid = info.get("id")
            fb = html_lib.escape(info.get("fallback") or trg)
            rendered = f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb
            lines_list.append(f"🔸 {rendered}  ➜  {html_lib.escape(trg)}")
        if len(emap) > MAX_SHOW:
            lines_list.append(f"… و {len(emap) - MAX_SHOW} مورد دیگر")
        lines = "\n".join(lines_list)
    else:
        lines = "هنوز چیزی ثبت نشده."

    text = (
        f"📋 <b>لیست ایموجی پریمیوم ({len(emap)}):</b>\n{lines}\n\n"
        "برای ثبت:\n<code>.ثبت ایموجی (پریمیوم) (ساده)</code>\n\n"
        "برای حذف (ایموجی عادی یا پریمیوم):\n<code>.حذف ایموجی (ایموجی)</code>"
    )
    kb = [
        [InlineKeyboardButton(text="🧹 پاکسازی لیست", callback_data=f"premium_emoji_list_clear|{owner_id}", style="primary")],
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
            # عضویت رو خودِ سلف‌ربات (حساب صاحب پنل) چک می‌کنه؛ اینجا درخواست می‌دیم و جواب رو منتظر می‌مونیم
            try:
                fj_owner = int(parts[1])
            except Exception:
                return await callback_query.answer("⚠️ خطا، دوباره تلاش کن.", show_alert=True)
            req = os.urandom(4).hex()
            ipc_push(fj_owner, {"type": "fj_check", "user": clicker_id, "req": req})
            res_fp = os.path.join(IPC_DIR, f"res_{req}.json")
            result = None
            for _ in range(30):
                await asyncio.sleep(0.4)
                if os.path.exists(res_fp):
                    try:
                        with open(res_fp, "r", encoding="utf-8") as f: result = json.load(f)
                    except Exception: result = None
                    try: os.remove(res_fp)
                    except Exception: pass
                    if result is not None: break
            if result is None:
                return await callback_query.answer("⚠️ بررسی انجام نشد، چند لحظه بعد دوباره امتحان کن.", show_alert=True)
            if not result.get("joined"):
                return await callback_query.answer("❌ هنوز عضو نشدی! اول عضو شو بعد دوباره بزن.", show_alert=True)
            if callback_query.inline_message_id:
                try:
                    await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="✅ <b>عضویتت تایید شد!</b>\n\nحالا می‌تونی پیام بدی.", parse_mode=ParseMode.HTML)
                except Exception:
                    pass
            return await callback_query.answer("✅ عضو شدی!")

        owner_id = int(parts[1]) if len(parts) > 1 else clicker_id
        
        if clicker_id != owner_id:
            return await callback_query.answer("⚠️ این پنل برای شما نیست!", show_alert=True)
        
        if callback_query.inline_message_id:
            db = load_db()
            if action == "close": 
                await callback_query.answer()
                owner_peer, mid = decode_inline_id(callback_query.inline_message_id)
                if mid:
                    ipc_push(owner_id, {"type": "delete_panel", "msg_id": mid, "owner_peer": owner_peer})
            elif action == "enter": 
                await edit_atlas_message(callback_query.inline_message_id, list_text_premium(), LIST_TEXT_PLAIN, get_categories_keyboard(owner_id))
            elif action == "back": 
                await edit_atlas_message(callback_query.inline_message_id, entry_text_premium(), ENTRY_TEXT_PLAIN, get_entry_keyboard(owner_id))
            elif action.startswith("pimg_"):
                await handle_pimg(callback_query, action, parts, owner_id, db)
            elif action == "calc_main":
                calc_sessions[owner_id] = ""
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🧮 <b>ماشین حساب هوشمند:</b>\n\n<code>0</code>", reply_markup=get_calculator_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "calc_act":
                key = parts[2]
                current_expr = calc_sessions.get(owner_id, "")
                if key == "C": current_expr = ""
                elif key == "=":
                    current_expr = safe_calc(current_expr)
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
                
            elif action == "clock_colon_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["clock_colon"] = (int(db[str(owner_id)].get("clock_colon", 0)) + 1) % 3
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_clock"], reply_markup=get_clock_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "clock_12h_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["clock_12h"] = not db[str(owner_id)].get("clock_12h", False)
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
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_v2ray_text(owner_id, db), reply_markup=get_v2ray_menu(owner_id), parse_mode=ParseMode.HTML)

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

            elif action == "premium_emoji_list":
                text, kb = build_premium_emoji_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_list_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["premium_emoji_map"] = {}
                db[str(owner_id)]["premium_emoji_status"] = False
                save_db(db)
                text, kb = build_premium_emoji_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 لیست پاکسازی شد!")

            elif action == "premium_emoji_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                current = db[str(owner_id)].get("premium_emoji_status", False)
                db[str(owner_id)]["premium_emoji_status"] = not current
                save_db(db)
                text, kb = build_premium_emoji_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["premium_emoji_map"] = {}
                db[str(owner_id)]["premium_emoji_status"] = False
                save_db(db)
                text, kb = build_premium_emoji_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 همه ایموجی‌ها پاکسازی شدند!", show_alert=True)
            # ---------------------------

            elif action in ("p_comment", "comment_status_tog", "comment_list", "comment_clear"):
                if action == "p_comment" and not db.get(str(owner_id), {}).get("has_full_package", False) and "p_comment" not in db.get(str(owner_id), {}).get("active_modules", []):
                    return await callback_query.answer("🔒 این قابلیت قفل است!", show_alert=True)
                if str(owner_id) not in db: db[str(owner_id)] = {}
                if action == "comment_status_tog":
                    db[str(owner_id)]["first_comment_status"] = not bool(db[str(owner_id)].get("first_comment_status", True))
                    save_db(db)
                elif action == "comment_clear":
                    db[str(owner_id)]["first_comment_channels"] = []
                    save_db(db)
                if action in ("comment_list", "comment_clear"):
                    text, kb = get_comment_list_view(owner_id, db)
                else:
                    text, kb = get_comment_text(owner_id, db), get_comment_menu(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                if action == "comment_clear":
                    await callback_query.answer("🧹 لیست کانال‌ها پاکسازی شد!", show_alert=True)
            elif action == "p_expire":
                text = "🔋 <b>شارژ من</b>\n\nاطلاعات حساب و وضعیت شارژ سلف‌ربات شما:"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=get_expire_keyboard(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "back_entry":
                await edit_atlas_message(callback_query.inline_message_id, entry_text_premium(), ENTRY_TEXT_PLAIN, get_entry_keyboard(owner_id))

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
                aseen = {k: v for k, v in db[str(owner_id)].get("auto_seen", {}).items() if k != "bots"}
                if key in ("contacts", "strangers", "groups", "channels"):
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

            elif action == "p_content":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_content_text(owner_id, db), reply_markup=get_content_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "content_list":
                text, kb = get_content_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "content_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["content_words"] = {}
                db[str(owner_id)]["content_ents"] = {}
                save_db(db)
                text, kb = get_content_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

            elif action == "content_del":
                try: _idx = int(parts[2])
                except Exception: _idx = -1
                _u = db.get(str(owner_id), {})
                _keys = list(_u.get("content_words", {}).keys())
                if 0 <= _idx < len(_keys):
                    _k = _keys[_idx]
                    _u["content_words"].pop(_k, None)
                    _u.get("content_ents", {}).pop(_k, None)
                    save_db(db)
                    await callback_query.answer("🗑 حذف شد!")
                text, kb = get_content_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "p_roundvideo":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=ROUND_VIDEO_TEXT, reply_markup=get_back_button(owner_id), parse_mode=ParseMode.HTML)

            elif action == "p_copyprofile":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=COPY_PROFILE_TEXT, reply_markup=get_back_button(owner_id), parse_mode=ParseMode.HTML)

            elif action == "content_item":
                try: _idx = int(parts[2])
                except Exception: _idx = -1
                text, kb = get_content_item_view(owner_id, db, _idx)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "p_autoreply":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_autoreply_text(owner_id, db), reply_markup=get_autoreply_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "autoreply_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["auto_reply_status"] = not db[str(owner_id)].get("auto_reply_status", False)
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_autoreply_text(owner_id, db), reply_markup=get_autoreply_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "autoreply_list":
                text, kb = get_autoreply_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)

            elif action == "autoreply_clear_list":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["auto_reply_words"] = {}
                save_db(db)
                text, kb = get_autoreply_list_view(owner_id, db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 پاک شد!")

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
