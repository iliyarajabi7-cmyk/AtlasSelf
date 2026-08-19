import asyncio
import html as html_lib
import json
import os
import traceback

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import (
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    InlineQueryResultArticle, 
    InputTextMessageContent,
    InlineQuery,
    CallbackQuery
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

def build_premium_html(raw_text, emap):
    """
    raw_text: متن خام (پلین) حاوی ایموجی‌های ساده که کاربر تایپ کرده
    emap: {ایموجی_ساده: {"id": custom_emoji_id, "fallback": ایموجی_پریمیوم_نمایشی}}
    خروجی: HTML آماده برای parse_mode=HTML با تگ‌های <tg-emoji>
    """
    out = []
    for ch in raw_text:
        entry = emap.get(ch)
        if entry and entry.get("id"):
            fb = html_lib.escape(entry.get("fallback") or ch)
            out.append(f'<tg-emoji emoji-id="{entry["id"]}">{fb}</tg-emoji>')
        else:
            out.append(html_lib.escape(ch))
    return "".join(out)


def wrap_text_mode(inner_html, mode_code, link):
    if mode_code == "b": return f"<b>{inner_html}</b>"
    if mode_code == "i": return f"<i>{inner_html}</i>"
    if mode_code == "c": return f"<code>{inner_html}</code>"
    if mode_code == "s": return f"<s>{inner_html}</s>"
    if mode_code == "u": return f"<u>{inner_html}</u>"
    if mode_code == "sp": return f"<tg-spoiler>{inner_html}</tg-spoiler>"
    if mode_code == "q": return f"<blockquote>{inner_html}</blockquote>"
    if mode_code == "link" and link:
        return f'<a href="{html_lib.escape(link, quote=True)}">{inner_html}</a>'
    return inner_html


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
    "p_guard": "🛡 <b>نگهبان چت هوشمند</b>\n\nاز طریق دکمه‌های زیر می‌توانید نگهبان پیوی و گروه را کنترل کنید (کانال پشتیبانی نمی‌شود).\n⚠️ <i>دستورات:</i>\n🔸 <code>.نگهبان پیوی حذف روشن</code>\n🔸 <code>.نگهبان گروه ویرایش روشن</code>\n🔸 <code>.نگهبان پیوی زماندار روشن</code>\n🎯 <code>.نگهبان گروه افزودن</code>\n📋 <code>.نگهبان لیست</code>",
    "p_clock": "⏰ <b>ساعت زنده (اسم و بیو)</b>\n\nاین قابلیت ساعت دقیق ایران را با فونت‌های جذاب (و رنگ سبز به معنای فعال بودن) روی پروفایل شما قرار می‌دهد:",
    "p_textmode": "✨ <b>حالت‌دهنده متن چت</b>\n\nاز طریق دکمه‌ها حالت را روشن کنید.\n⚠️ <i>دستورات:</i>\n🎨 <code>.حالت بولد</code>\n🎨 <code>.حالت کج</code>\n🎨 <code>.حالت مونو</code>\n🎨 <code>.حالت خط‌خورده</code>\n🎨 <code>.حالت زیرخط</code>\n🎨 <code>.حالت اسپویلر</code>\n🎨 <code>.حالت نقل‌قول</code>\n🔗 <code>.حالت لینکدار [لینک]</code>",
    "p_action": "🎭 <b>اکشن‌ساز فیک</b>\n\n🔸 <code>.اکشن پیوی تایپ</code>\n🔸 <code>.اکشن پیوی ویس</code>\n🔸 <code>.اکشن گروه عکس</code>\n🔸 <code>.اکشن گروه ویدیو</code>\n❌ <code>.اکشن پیوی خاموش</code>",
    "p_locks": "🔐 <b>قفل‌های امنیتی</b>\n\n🔸 <code>.قفل پیوی روشن</code>\n🔸 <code>.قفل لینک روشن</code>\n🔸 <code>.قفل عکس روشن</code>\n🔸 <code>.قفل فوروارد روشن</code>",
    "p_logo": "🎨 <b>لوگوی اختصاصی</b>\n\n🔸 <code>.لوگو [متن]</code>",
    "p_ping": "🏓 <b>تست سرعت</b>\n\n🔸 <code>.ping</code> یا <code>.پینگ</code>",
    "p_filter": "🚫 <b>فیلتر کلمات</b>\n\n🔸 <code>.فیلتر افزودن [کلمه]</code>\n🔸 <code>.فیلتر حذف [کلمه]</code>",
    "p_monshi": "🤖 <b>منشی هوشمند</b>\n\n🔸 <code>.منشی روشن/خاموش</code>\n🔸 <code>.منشی متن [پیام]</code>\n🔸 <code>.منشی زمان [ثانیه]</code>",
    "p_forcejoin": "🛑 <b>عضویت اجباری</b>\n\n🔸 <code>.اجباری تنظیم @channel</code>\n❌ <code>.اجباری خاموش</code>",
    "p_autoreply": "💬 <b>پاسخ‌دهنده خودکار</b>\n\n🔸 <code>.پاسخ افزودن سلام - علیک</code>",
    "p_dl": "📥 <b>دانلودر مدیا</b>\n\nجهت استفاده، روی دکمه‌های زیر کلیک کنید تا دستور العمل هر دانلودر را مشاهده کنید:",
    "p_react": "❤️ <b>ریکت‌زن خودکار</b>\n\n🔸 <code>.ریکت تنظیم ❤️</code>\n❌ <code>.ریکت خاموش</code>",
    "p_spam": "💣 <b>موتور اسپم</b>\n\n🔸 <code>.اسپم [متن] [تعداد] [سرعت]</code>",
    "p_mute": "🔇 <b>سکوت و آزادی</b>\n\n🔸 (ریپلای) <code>.سکوت/ازادی</code>",
    "p_info": "🆔 <b>اطلاعات حساب</b>\n\n🔸 (ریپلای) <code>.ایدی</code>",
    "p_tag": "🎯 <b>تگ همگانی</b>\n\n🔸 <code>.تگ [متن]</code>",
    "p_purge": "🧹 <b>پاکسازی هوشمند</b>\n\n🔸 <code>.حذف [تعداد]</code>\n🔸 <code>.پاکسازی 12</code>",
    "p_ai": "🧠 <b>هوش مصنوعی</b>\n\n🔸 <code>.هوش [سوال]</code>",
    "p_translate": "🌍 <b>مترجم آنلاین</b>\n\n🔸 (ریپلای) <code>.ترجمه فارسی/انگلیسی</code>",
    "p_anim": "💖 <b>انیمیشن‌های چت</b>\n\n🔸 <code>.قلب</code>",
    "p_cheat": "🎲 <b>تقلب در بازی‌ها</b>\n\n🔸 <code>.تقلب تاس 6</code>\n🔸 <code>.تقلب دارت 6</code>\n🔸 <code>.تقلب بسکتبال 5</code>",
    "p_tts": "🎤 <b>تبدیل متن به ویس</b>\n\n🔸 <code>.ویس [متن]</code>",
    "p_music": "🎵 <b>جستجوی موسیقی</b>\n\n🔸 <code>.اهنگ [نام]</code>",
    "p_tabchi": "📢 <b>تبچی</b>\n\n🔸 <code>.تبچی متن [متن]</code>\n🔸 <code>.تبچی افزودن</code>\n🔸 <code>.تبچی روشن/خاموش</code>",
    "p_comment": "📝 <b>کامنت‌گذار خودکار</b>\n\n🔸 <code>.کامنت افزودن @channel</code>\n🔸 <code>.کامنت متن [متن]</code>",
    "p_crypto": "💰 <b>قیمت ارزها</b>\n\n🔸 <code>.ارز</code>\n🔸 <code>.تتر</code>",
    "p_readall": "👁‍🗨 <b>سین‌زن چت‌ها</b>\n\n🔸 <code>.سین پیوی/گروه/کانال/ربات</code>",
    "p_v2ray": "🌐 <b>استخراج پروکسی و V2ray</b>\n\n🔸 <code>.کانفیگ/پروکسی</code>",
    "p_qr": "⬛️ <b>کیوآر کد</b>\n\n🔸 <code>.کیوار ساخت [متن]</code>\n🔸 (ریپلای) <code>.کیوار خواندن</code>",
    "p_profile": "👤 <b>پروفایل</b>\n\n🔸 (ریپلای عکس) <code>.پروفایل عکس</code>\n🔸 <code>.پروفایل اسم [نام] | [فامیل]</code>\n🔸 <code>.پروفایل بیو [متن]</code>\n🔸 <code>.پروفایل یوزرنیم [ID]</code>",
    "p_schedule": "⏱ <b>ارسال زمان‌دار</b>\n\n🔸 <code>.زماندار [دقیقه] [متن پیام]</code>\nمثال: <code>.زماندار 5 سلام فردا میبینمت</code>",
    "p_screen": "📸 <b>اسکرین‌شات</b>\n\n🔸 (ریپلای روی یک پیام) <code>.اسکرین</code>"
}

@dp.inline_query()
async def inline_helper_query(inline_query: InlineQuery):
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
        
    elif query_text.startswith("emoji|"):
        # جدا کردن متن پیام حاوی ایموجی
        text_to_send = query_text.split("emoji|", 1)[1]
        result = InlineQueryResultArticle(
            id="premium_emoji_msg",
            title="ارسال پیام پریمیوم",
            input_message_content=InputTextMessageContent(
                message_text=text_to_send,
                parse_mode=ParseMode.HTML
            )
        )
        await inline_query.answer([result], cache_time=1)

    elif query_text.startswith("pmoji|"):
        # فرمت: pmoji|<mode_code>|<link>|<raw_text>
        try:
            _, mode_code, link, raw_text = query_text.split("|", 3)
        except ValueError:
            mode_code, link, raw_text = "none", "", query_text[len("pmoji|"):]

        owner_id = inline_query.from_user.id
        db = load_db()
        emap = db.get(str(owner_id), {}).get("premium_emoji_map", {})

        inner_html = build_premium_html(raw_text, emap)
        final_html = wrap_text_mode(inner_html, mode_code, link)

        result = InlineQueryResultArticle(
            id="pmoji_msg",
            title="✨ ارسال با ایموجی پریمیوم",
            description=raw_text[:60] or "پیام شما",
            input_message_content=InputTextMessageContent(
                message_text=final_html,
                parse_mode=ParseMode.HTML
            )
        )
        await inline_query.answer([result], cache_time=1, is_personal=True)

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

            # --- بخش ایموجی پریمیوم (چندجفتی) ---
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
                    "دستور ثبت در محیط چت (روی پیام حاوی ایموجی پریمیوم واقعی ریپلای کن):\n<code>. ثبت ایموجی (ایموجی ساده)</code>\n\n"
                    "دستور پاکسازی همه:\n<code>. ثبت ایموجی پاکسازی</code>"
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
                    "دستور ثبت در محیط چت (روی پیام حاوی ایموجی پریمیوم واقعی ریپلای کن):\n<code>. ثبت ایموجی (ایموجی ساده)</code>\n\n"
                    "دستور پاکسازی همه:\n<code>. ثبت ایموجی پاکسازی</code>"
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
                    "دستور ثبت در محیط چت (روی پیام حاوی ایموجی پریمیوم واقعی ریپلای کن):\n<code>. ثبت ایموجی (ایموجی ساده)</code>\n\n"
                    "دستور پاکسازی همه:\n<code>. ثبت ایموجی پاکسازی</code>"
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
        await dp.start_polling(bot)
    except Exception as e:
        print(f"Panel Bot Polling Error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    asyncio.run(main())
