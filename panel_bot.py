import asyncio
import html as html_lib
import json
import os
import traceback
import re

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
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
    if u.get("has_full_package", False): drain = prices.get("full_package", 50)
    else: drain = sum(prices.get(m, 0) for m in u.get("active_modules", []))
    if drain == 0: rem = "مصرف شما صفر است (نامحدود)"
    else:
        hours = mah / drain
        rem = f"{int(hours // 24)} روز و {int(hours % 24)} ساعت"
    return f"🔋 <b>وضعیت حساب سلف‌ربات شما:</b>\n\n💰 موجودی: <code>{mah:,}</code> میلی‌آمپر\n⚡️ مصرف فعلی: <code>{drain}</code> در ساعت\n⏱ زمان باقیمانده: <b>{rem}</b>"

def get_entry_keyboard(owner_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="ورود به داشبورد", callback_data=f"enter|{owner_id}", style="success"), 
         InlineKeyboardButton(text="بستن پنل", callback_data=f"close|{owner_id}", style="danger")],
        [InlineKeyboardButton(text="پشتیبانی", url="https://t.me/Im_Iliiya", style="primary")]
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
            row_style = "primary" if idx % 2 == 0 else "success"
            kb_row = []
            for btn_key in row:
                base_name = names.get(btn_key, btn_key)
                is_locked = False
                if btn_key not in free_modules and not has_full_package and btn_key not in active_modules: 
                    is_locked = True
                
                btn_name = f"🔒 {base_name}" if is_locked else f"『 {base_name} 』"
                kb_row.append(InlineKeyboardButton(text=btn_name, callback_data=f"{btn_key}|{user_id}", style=row_style))
            kb.append(kb_row)
            
        kb.append([InlineKeyboardButton(text="✨ ایموجی پریمیوم", callback_data=f"p_premium_emoji|{user_id}", style="primary")])
        kb.append([InlineKeyboardButton(text="ماشین حساب", callback_data=f"calc_main|{user_id}", style="danger")])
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
    fonts = {1: "12345", 2: "𝟏𝟐𝟑𝟒𝟓", 3: "¹²³⁴⁵", 4: "₁₂₃₄₅", 5: "۱۲۳۴۵", 6: "❶❷❸❹❺", 7: "①②③④⑤", 8: "𝟙𝟚𝟛𝟜𝟝", 9: "𝟭𝟮𝟯𝟰𝟱", 10: "𝟷𝟸𝟹𝟺𝟻"}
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
        [("7", "primary"), ("8", "primary"), ("9", "primary"), ("/", "success")],
        [("4", "primary"), ("5", "primary"), ("6", "primary"), ("*", "success")],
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
        [InlineKeyboardButton(text="📥 دانلودر رسانه تلگرام", callback_data=f"dl_type_tg|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def get_textmode_menu(owner_id, db):
    u = db.get(str(owner_id), {})
    current = u.get("text_mode")
    modes = [("بولد", "بولد"), ("کج", "کج"), ("مونو", "مونو"), ("خط‌خورده", "خط‌خورده"), ("زیرخط", "زیرخط"), ("اسپویلر", "اسپویلر"), ("نقل‌قول", "نقل‌قول")]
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
    def btn_t(val, name): return f"🟢 {name}" if val else f"🔴 {name}"

    kb = [
        [InlineKeyboardButton(text=btn_t(g["pv"]["delete"], "حذف پیوی"), callback_data=f"guard_tog|{owner_id}|pv|delete", style=btn_s(g["pv"]["delete"])),
         InlineKeyboardButton(text=btn_t(g["pv"]["edit"], "ویرایش پیوی"), callback_data=f"guard_tog|{owner_id}|pv|edit", style=btn_s(g["pv"]["edit"]))],
        [InlineKeyboardButton(text=btn_t(g["group"]["delete"], "حذف گروه"), callback_data=f"guard_tog|{owner_id}|group|delete", style=btn_s(g["group"]["delete"])),
         InlineKeyboardButton(text=btn_t(g["group"]["edit"], "ویرایش گروه"), callback_data=f"guard_tog|{owner_id}|group|edit", style=btn_s(g["group"]["edit"]))],
        [InlineKeyboardButton(text=btn_t(g["pv"]["ttl"], "زماندار پیوی"), callback_data=f"guard_tog|{owner_id}|pv|ttl", style=btn_s(g["pv"]["ttl"])),
         InlineKeyboardButton(text=btn_t(g["group"]["ttl"], "زماندار گروه"), callback_data=f"guard_tog|{owner_id}|group|ttl", style=btn_s(g["group"]["ttl"]))],
        [InlineKeyboardButton(text="📋 لیست گروه‌های افزوده‌شده", callback_data=f"guard_list|{owner_id}", style="primary")],
        [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

PANEL_TEXTS = {
    "p_guard": "🛡 <b>نگهبان چت هوشمند</b>\n\nاز طریق دکمه‌های زیر می‌توانید نگهبان پیوی و گروه را کنترل کنید.\n⚠️ <i>دستورات:</i>\n🔸 <code>.نگهبان پیوی حذف روشن</code>\n🔸 <code>.نگهبان پیوی زماندار روشن</code>",
    "p_clock": "⏰ <b>ساعت زنده (اسم و بیو)</b>",
    "p_textmode": "✨ <b>حالت‌دهنده متن چت</b>",
    "p_action": "🎭 <b>اکشن‌ساز فیک</b>",
    "p_locks": "🔐 <b>قفل‌های امنیتی</b>",
    "p_logo": "🎨 <b>لوگوی اختصاصی</b>",
    "p_ping": "🏓 <b>تست سرعت</b>",
    "p_filter": "🚫 <b>فیلتر کلمات</b>",
    "p_monshi": "🤖 <b>منشی هوشمند</b>",
    "p_forcejoin": "🛑 <b>عضویت اجباری</b>",
    "p_autoreply": "💬 <b>پاسخ‌دهنده خودکار</b>",
    "p_dl": "📥 <b>دانلودر مدیا</b>",
    "p_react": "❤️ <b>ریکت‌زن خودکار</b>",
    "p_spam": "💣 <b>موتور اسپم</b>",
    "p_mute": "🔇 <b>سکوت و آزادی</b>",
    "p_info": "🆔 <b>اطلاعات حساب</b>",
    "p_tag": "🎯 <b>تگ همگانی</b>",
    "p_purge": "🧹 <b>پاکسازی هوشمند</b>",
    "p_ai": "🧠 <b>هوش مصنوعی</b>",
    "p_translate": "🌍 <b>مترجم آنلاین</b>",
    "p_anim": "💖 <b>انیمیشن‌های چت</b>",
    "p_cheat": "🎲 <b>تقلب در بازی‌ها</b>",
    "p_tts": "🎤 <b>تبدیل متن به ویس</b>",
    "p_music": "🎵 <b>جستجوی موسیقی</b>",
    "p_tabchi": "📢 <b>تبچی</b>",
    "p_comment": "📝 <b>کامنت‌گذار خودکار</b>",
    "p_crypto": "💰 <b>قیمت ارزها</b>",
    "p_readall": "👁‍🗨 <b>سین‌زن چت‌ها</b>",
    "p_v2ray": "🌐 <b>استخراج پروکسی و V2ray</b>",
    "p_qr": "⬛️ <b>کیوآر کد</b>",
    "p_profile": "👤 <b>پروفایل</b>",
    "p_schedule": "⏱ <b>ارسال زمان‌دار</b>",
    "p_screen": "📸 <b>اسکرین‌شات</b>"
}

@dp.message(Command("start"))
async def cmd_start(message: Message):
    print(f"[DEBUG] /start از {message.from_user.id} دریافت شد", flush=True)
    await message.answer("سلام! ربات فعاله. برای تست مجوز ایموجی پریمیوم بنویس:\n<code>/testemoji [آیدی ایموجی]</code>")


# --- 🧪 تست تشخیصی مستقل: مستقیم (بدون inline) پیام با custom_emoji میفرسته ---
@dp.message(Command("testemoji"))
async def cmd_test_emoji(message: Message):
    print(f"[DEBUG] /testemoji از {message.from_user.id} دریافت شد: {message.text!r}", flush=True)
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        return await message.answer("فرمت درست:\n<code>/testemoji 5769266243995442483</code>\n\n(یه آیدی ایموجی پریمیوم واقعی بده که قبلاً با دستور .تشخیص گرفتی)")

    custom_id = parts[1].strip()
    fallback = "🔥"
    try:
        # ⚠️ دقت: اینجا دیگه از پارامتر entities استفاده نمی‌کنیم چون با DefaultBotProperties(parse_mode=HTML)
        # تداخل ایجاد می‌کرد و entity رو بی‌صدا خنثی می‌کرد. دقیقاً مثل master_bot.py از تگ HTML توی خودِ متن استفاده می‌کنیم.
        await bot.send_message(
            chat_id=message.chat.id,
            text=f'<tg-emoji emoji-id="{custom_id}">{fallback}</tg-emoji>',
            parse_mode=ParseMode.HTML
        )
        print(f"[DEBUG] پیام تست با موفقیت ارسال شد (custom_id={custom_id})", flush=True)
        await message.answer(
            "✅ پیام بالا رو ببین:\n"
            "— اگه واقعاً ایموجی پریمیوم (متحرک/خاص) دیدی → مجوز فعاله، مشکل فقط توی مسیر inline بوده.\n"
            "— اگه همون 🔥 ساده دیدی → مجوز 'owner پریمیوم داره' هنوز روی این ربات فعال نشده."
        )
    except Exception as e:
        print(f"[DEBUG] خطا توی ارسال مستقیم: {e}", flush=True)
        await message.answer(f"❌ حتی ارسال مستقیم هم خطا داد:\n<code>{e}</code>")


# --- 🧪 هندلر تشخیصی: هر پیام دیگه‌ای که به این ربات برسه رو لاگ می‌کنه ---
# اگه حتی این هم توی لاگ چاپ نشد، یعنی پیام‌های مستقیم اصلاً به این پروسه نمی‌رسن.
@dp.message()
async def debug_catch_all(message: Message):
    print(f"[DEBUG] پیام دیگه‌ای دریافت شد: chat_id={message.chat.id} text={message.text!r}", flush=True)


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

    # --- 🧪 تست خالص و ایزوله: دقیقاً همون ساختار بالا (که ثابت شده کار می‌کنه)، فقط با محتوای ایموجی ---
    elif query_text.startswith("emoji_test|"):
        test_id = query_text.split("|", 1)[1]
        result = InlineQueryResultArticle(
            id="emoji_test_msg",
            title="تست خالص ایموجی پریمیوم",
            input_message_content=InputTextMessageContent(
                message_text=f'<tg-emoji emoji-id="{test_id}">🔥</tg-emoji>',
                parse_mode=ParseMode.HTML
            )
        )
        await inline_query.answer([result], cache_time=1)

    # --- 🟢 هندلر اختصاصی و خالص برای پیام تاییدیه ثبت ---
    elif query_text.startswith("success_msg|"):
        try:
            _, custom_id, fallback = query_text.split("|", 2)
        except ValueError: return

        fb_safe = html_lib.escape(fallback)
        text = f'✨ <b>ثبت شد!</b>\n\nهر وقت ایموجی عادی رو بفرستی، سلف‌بات جاش <tg-emoji emoji-id="{custom_id}">{fb_safe}</tg-emoji> رو میذاره.'

        result = InlineQueryResultArticle(
            id="success_msg",
            title="تایید ثبت",
            input_message_content=InputTextMessageContent(message_text=text, parse_mode=ParseMode.HTML)
        )
        await inline_query.answer([result], cache_time=1, is_personal=True)

    # --- 🟢 هندلر اصلی چت (ساخت HTML با تگ tg-emoji، دقیقاً مثل master_bot.py که تایید شده کار می‌کنه) ---
    elif query_text.startswith("p_send|"):
        # 🆕 مرحله ۱: فقط یه placeholder ساده و بدون entity می‌فرستیم (سریع، بدون تاخیر).
        # مرحله ۲ (ساخت واقعی محتوا با ایموجی پریمیوم) توی chosen_inline_result انجام میشه،
        # چون اونجا با bot.edit_message_text یه اکشن *مستقیم* بات محسوب میشه (که ثابت شده کار می‌کنه)
        # برخلاف محتوای اولیه‌ی answerInlineQuery که انگار از طرف کاربره، نه خودِ بات.
        result = InlineQueryResultArticle(
            id="p_send_msg",
            title="✨ ارسال پیام",
            input_message_content=InputTextMessageContent(message_text="⏳"),
            # ⚠️ حیاتی: بدون reply_markup، فیلد inline_message_id توی chosen_inline_result خالی می‌مونه
            # و مرحله‌ی دوم (ادیت واقعی با ایموجی پریمیوم) اصلاً امکان‌پذیر نمیشه.
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⏳", callback_data="noop")]])
        )
        await inline_query.answer([result], cache_time=0, is_personal=True)

@dp.chosen_inline_result()
async def handle_p_send_chosen(chosen):
    print(f"[DEBUG] chosen_inline_result دریافت شد از {chosen.from_user.id}: query={chosen.query!r} inline_message_id={chosen.inline_message_id!r}", flush=True)
    query_text = chosen.query
    if not query_text.startswith("p_send|"):
        return
    try:
        _, mode_code, link, raw_text = query_text.split("|", 3)
    except ValueError:
        return

    owner_id = chosen.from_user.id
    db = load_db()
    emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})

    inner_html_parts = []
    i = 0
    n = len(raw_text)
    while i < n:
        matched = False
        for trigger, info in emap.items():
            if not trigger:
                continue
            if raw_text.startswith(trigger, i):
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
    inner_html = "".join(inner_html_parts)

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
            reply_markup=None  # دکمه‌ی موقت ⏳ رو پاک می‌کنیم
        )
    except Exception as e:
        print(f"[DEBUG] خطا در ادیت مستقیم p_send: {e}", flush=True)

@dp.callback_query()
async def helper_callback_handler(callback_query: CallbackQuery):
    try:
        data = callback_query.data
        clicker_id = callback_query.from_user.id
        parts = data.split("|")
        action = parts[0]
        owner_id = int(parts[1]) if len(parts) > 1 else clicker_id
        
        if clicker_id != owner_id:
            return await callback_query.answer("⚠️ این پنل برای شما نیست!", show_alert=True)
        
        if callback_query.inline_message_id:
            db = load_db()
            if action == "close": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="✅ <b>پنل بسته شد.</b>", parse_mode=ParseMode.HTML)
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
                    try: current_expr = str(eval(current_expr))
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
                await callback_query.answer("⚠️ برای مشاهده لیست گروه‌ها باید از دستور متنی .نگهبان لیست در ربات استفاده کنید.", show_alert=True)

            elif action == "dl_type_social":
                await callback_query.answer("🔗 دستور\n.دانلود [لینک]\nرا در چت ارسال کنید.", show_alert=True)

            elif action == "dl_type_tg":
                await callback_query.answer("🔗 روی پیام مدیای مورد نظر در تلگرام ریپلای کرده و دستور\n.تلگرام\nرا ارسال کنید.", show_alert=True)
                
            elif action == "set_tmode":
                m_id = parts[2]
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["text_mode"] = m_id if m_id != "خاموش" else None
                save_db(db)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_textmode"], reply_markup=get_textmode_menu(owner_id, db), parse_mode=ParseMode.HTML)

            elif action == "p_premium_emoji":
                emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})
                status = db.get(str(owner_id), {}).get("premium_emoji_status", False)

                btn_text = "🟢 روشن" if status else "🔴 خاموش"
                btn_style = "success" if status else "danger"

                kb = [
                    [InlineKeyboardButton(text=btn_text, callback_data=f"premium_emoji_tog|{owner_id}", style=btn_style)],
                    [InlineKeyboardButton(text="🗑 پاکسازی همه ایموجی‌ها", callback_data=f"premium_emoji_clear|{owner_id}", style="primary")],
                    [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
                ]
                if emap:
                    lines = "\n".join(f"🔸 {trg}  ➜  {info.get('fallback', '؟')}" for trg, info in list(emap.items())[:15])
                else:
                    lines = "هنوز چیزی ثبت نشده."
                text = (
                    "✨ <b>ایموجی پریمیوم</b>\n\n"
                    "ایموجی‌های ساده رو با ارسال از طریق ربات پنل (با برچسب via) به ایموجی پریمیوم واقعی تبدیل کن؛ حتی روی اکانت بدون پریمیوم.\n\n"
                    f"📋 <b>جفت‌های ثبت‌شده ({len(emap)}):</b>\n{lines}\n\n"
                    "دستور استخراج آیدی:\n<code>.تشخیص</code>\n"
                    "دستور ثبت:\n<code>. ثبت ایموجی [آیدی] (ایموجی عادی)</code>\n"
                    "دستور پاکسازی:\n<code>. ثبت ایموجی پاکسازی</code>"
                )
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                current = db[str(owner_id)].get("premium_emoji_status", False)
                db[str(owner_id)]["premium_emoji_status"] = not current
                save_db(db)

                emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})
                status = not current
                btn_text = "🟢 روشن" if status else "🔴 خاموش"
                btn_style = "success" if status else "danger"

                kb = [
                    [InlineKeyboardButton(text=btn_text, callback_data=f"premium_emoji_tog|{owner_id}", style=btn_style)],
                    [InlineKeyboardButton(text="🗑 پاکسازی همه ایموجی‌ها", callback_data=f"premium_emoji_clear|{owner_id}", style="primary")],
                    [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
                ]
                if emap:
                    lines = "\n".join(f"🔸 {trg}  ➜  {info.get('fallback', '؟')}" for trg, info in list(emap.items())[:15])
                else:
                    lines = "هنوز چیزی ثبت نشده."
                text = (
                    "✨ <b>ایموجی پریمیوم</b>\n\n"
                    "ایموجی‌های ساده رو با ارسال از طریق ربات پنل (با برچسب via) به ایموجی پریمیوم واقعی تبدیل کن؛ حتی روی اکانت بدون پریمیوم.\n\n"
                    f"📋 <b>جفت‌های ثبت‌شده ({len(emap)}):</b>\n{lines}\n\n"
                    "دستور استخراج آیدی:\n<code>.تشخیص</code>\n"
                    "دستور ثبت:\n<code>. ثبت ایموجی [آیدی] (ایموجی عادی)</code>\n"
                    "دستور پاکسازی:\n<code>. ثبت ایموجی پاکسازی</code>"
                )
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

            elif action == "premium_emoji_clear":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["premium_emoji_map"] = {}
                db[str(owner_id)]["premium_emoji_status"] = False
                save_db(db)

                kb = [
                    [InlineKeyboardButton(text="🔴 خاموش", callback_data=f"premium_emoji_tog|{owner_id}", style="danger")],
                    [InlineKeyboardButton(text="🗑 پاکسازی همه ایموجی‌ها", callback_data=f"premium_emoji_clear|{owner_id}", style="primary")],
                    [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
                ]
                text = (
                    "✨ <b>ایموجی پریمیوم</b>\n\n"
                    "ایموجی‌های ساده رو با ارسال از طریق ربات پنل (با برچسب via) به ایموجی پریمیوم واقعی تبدیل کن؛ حتی روی اکانت بدون پریمیوم.\n\n"
                    "📋 <b>جفت‌های ثبت‌شده (0):</b>\nهنوز چیزی ثبت نشده.\n\n"
                    "دستور استخراج آیدی:\n<code>.تشخیص</code>\n"
                    "دستور ثبت:\n<code>. ثبت ایموجی [آیدی] (ایموجی عادی)</code>\n"
                    "دستور پاکسازی:\n<code>. ثبت ایموجی پاکسازی</code>"
                )
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
                await callback_query.answer("🧹 همه ایموجی‌ها پاکسازی شدند!", show_alert=True)
            # ---------------------------

            elif action == "p_expire":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_expire_text(owner_id, db), reply_markup=get_back_button(owner_id), parse_mode=ParseMode.HTML)

            elif action == "p_welcome":
                w = db.get(str(owner_id), {}).get("welcome_status", False)
                kb = [[InlineKeyboardButton(text="🟢 روشن" if w else "🔴 خاموش", callback_data=f"welcome_tog|{owner_id}", style="success" if w else "danger")],
                      [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="👋 <b>خوشامدگویی گروه</b>\n\nمتن و مدیای خوشامد فقط از طریق دستور قابل تنظیمه:\n🔸 <code>.خوشامد متن [متن]</code>\n🔸 <code>.خوشامد مدیا</code> (ریپلای)", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

            elif action == "welcome_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["welcome_status"] = not db[str(owner_id)].get("welcome_status", False)
                save_db(db)
                w = db[str(owner_id)]["welcome_status"]
                kb = [[InlineKeyboardButton(text="🟢 روشن" if w else "🔴 خاموش", callback_data=f"welcome_tog|{owner_id}", style="success" if w else "danger")],
                      [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="👋 <b>خوشامدگویی گروه</b>\n\nمتن و مدیای خوشامد فقط از طریق دستور قابل تنظیمه:\n🔸 <code>.خوشامد متن [متن]</code>\n🔸 <code>.خوشامد مدیا</code> (ریپلای)", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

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
