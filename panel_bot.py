import asyncio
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
    return f"🔋 وضعیت حساب سلف‌ربات شما:\n\n💰 موجودی: {mah:,} میلی‌آمپر\n⚡️ مصرف فعلی: {drain} در ساعت\n⏱ زمان باقیمانده: {rem}"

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
    "p_guard": "🛡 نگهبان چت هوشمند\n\nاز طریق دکمه‌های زیر می‌توانید نگهبان پیوی و گروه را کنترل کنید (کانال پشتیبانی نمی‌شود).\n⚠️ دستورات:\n🔸 .نگهبان پیوی حذف روشن\n🔸 .نگهبان گروه ویرایش روشن\n🔸 .نگهبان پیوی زماندار روشن\n🎯 .نگهبان گروه افزودن\n📋 .نگهبان لیست",
    "p_clock": "⏰ ساعت زنده (اسم و بیو)\n\nاین قابلیت ساعت دقیق ایران را با فونت‌های جذاب (و رنگ سبز به معنای فعال بودن) روی پروفایل شما قرار می‌دهد:",
    "p_textmode": "✨ حالت‌دهنده متن چت\n\nاز طریق دکمه‌ها حالت را روشن کنید.\n⚠️ دستورات:\n🎨 .حالت بولد\n🎨 .حالت کج\n🎨 .حالت مونو\n🎨 .حالت خط‌خورده\n🎨 .حالت زیرخط\n🎨 .حالت اسپویلر\n🎨 .حالت نقل‌قول\n🔗 .حالت لینکدار [لینک]",
    "p_action": "🎭 اکشن‌ساز فیک\n\n🔸 .اکشن پیوی تایپ\n🔸 .اکشن پیوی ویس\n🔸 .اکشن گروه عکس\n🔸 .اکشن گروه ویدیو\n❌ .اکشن پیوی خاموش",
    "p_locks": "🔐 قفل‌های امنیتی\n\n🔸 .قفل پیوی روشن\n🔸 .قفل لینک روشن\n🔸 .قفل عکس روشن\n🔸 .قفل فوروارد روشن",
    "p_logo": "🎨 لوگوی اختصاصی\n\n🔸 .لوگو [متن]",
    "p_ping": "🏓 تست سرعت\n\n🔸 .ping یا .پینگ",
    "p_filter": "🚫 فیلتر کلمات\n\n🔸 .فیلتر افزودن [کلمه]\n🔸 .فیلتر حذف [کلمه]",
    "p_monshi": "🤖 منشی هوشمند\n\n🔸 .منشی روشن/خاموش\n🔸 .منشی متن [پیام]\n🔸 .منشی زمان [ثانیه]",
    "p_forcejoin": "🛑 عضویت اجباری\n\n🔸 .اجباری تنظیم @channel\n❌ .اجباری خاموش",
    "p_autoreply": "💬 پاسخ‌دهنده خودکار\n\n🔸 .پاسخ افزودن سلام - علیک",
    "p_dl": "📥 دانلودر مدیا\n\nجهت استفاده، روی دکمه‌های زیر کلیک کنید تا دستور العمل هر دانلودر را مشاهده کنید:",
    "p_react": "❤️ ریکت‌زن خودکار\n\n🔸 .ریکت تنظیم ❤️\n❌ .ریکت خاموش",
    "p_spam": "💣 موتور اسپم\n\n🔸 .اسپم [متن] [تعداد] [سرعت]",
    "p_mute": "🔇 سکوت و آزادی\n\n🔸 (ریپلای) .سکوت/ازادی",
    "p_info": "🆔 اطلاعات حساب\n\n🔸 (ریپلای) .ایدی",
    "p_tag": "🎯 تگ همگانی\n\n🔸 .تگ [متن]",
    "p_purge": "🧹 پاکسازی هوشمند\n\n🔸 .حذف [تعداد]\n🔸 .پاکسازی 12",
    "p_ai": "🧠 هوش مصنوعی\n\n🔸 .هوش [سوال]",
    "p_translate": "🌍 مترجم آنلاین\n\n🔸 (ریپلای) .ترجمه فارسی/انگلیسی",
    "p_anim": "💖 انیمیشن‌های چت\n\n🔸 .قلب",
    "p_cheat": "🎲 تقلب در بازی‌ها\n\n🔸 .تقلب تاس 6\n🔸 .تقلب دارت 6\n🔸 .تقلب بسکتبال 5",
    "p_tts": "🎤 تبدیل متن به ویس\n\n🔸 .ویس [متن]",
    "p_music": "🎵 جستجوی موسیقی\n\n🔸 .اهنگ [نام]",
    "p_tabchi": "📢 تبچی\n\n🔸 .تبچی متن [متن]\n🔸 .تبچی افزودن\n🔸 .تبچی روشن/خاموش",
    "p_comment": "📝 کامنت‌گذار خودکار\n\n🔸 .کامنت افزودن @channel\n🔸 .کامنت متن [متن]",
    "p_crypto": "💰 قیمت ارزها\n\n🔸 .ارز\n🔸 .تتر",
    "p_readall": "👁‍🗨 سین‌زن چت‌ها\n\n🔸 .سین پیوی/گروه/کانال/ربات",
    "p_v2ray": "🌐 استخراج پروکسی و V2ray\n\n🔸 .کانفیگ/پروکسی",
    "p_qr": "⬛️ کیوآر کد\n\n🔸 .کیوار ساخت [متن]\n🔸 (ریپلای) .کیوار خواندن",
    "p_profile": "👤 پروفایل\n\n🔸 (ریپلای عکس) .پروفایل عکس\n🔸 .پروفایل اسم [نام] | [فامیل]\n🔸 .پروفایل بیو [متن]\n🔸 .پروفایل یوزرنیم [ID]",
    "p_schedule": "⏱ ارسال زمان‌دار\n\n🔸 .زماندار [دقیقه] [متن پیام]\nمثال: .زماندار 5 سلام فردا میبینمت",
    "p_screen": "📸 اسکرین‌شات\n\n🔸 (ریپلای روی یک پیام) .اسکرین"
}

@dp.inline_query()
async def inline_helper_query(inline_query: InlineQuery):
    query = inline_query.query.lower()
    if "panel" in query:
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
    
    # پردازش ساخت پیام حاوی ایموجی پریمیوم از سمت Core Bot
    elif query.startswith("html|"):
        html_text = inline_query.query[5:]
        result = InlineQueryResultArticle(
            id="premium_emoji_res",
            title="Premium Emoji Render",
            input_message_content=InputTextMessageContent(
                message_text=html_text,
                parse_mode=ParseMode.HTML
            )
        )
        await inline_query.answer([result], cache_time=1)

calc_sessions = {}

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
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="✅ پنل بسته شد.", parse_mode=ParseMode.HTML)
            elif action == "enter": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🗂 لیست امکانات سلف‌ربات", reply_markup=get_categories_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "back": 
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🤖 داشبورد مدیریت سوپر سلف‌ربات VIP 🤖\n\nبرای دسترسی به امکانات، روی دکمه زیر کلیک کنید 👇", reply_markup=get_entry_keyboard(owner_id), parse_mode=ParseMode.HTML)
            elif action == "calc_main":
                calc_sessions[owner_id] = ""
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="🧮 ماشین حساب هوشمند:\n\n0", reply_markup=get_calculator_keyboard(owner_id), parse_mode=ParseMode.HTML)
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
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=f"🧮 ماشین حساب هوشمند:\n\n{disp}", reply_markup=get_calculator_keyboard(owner_id), parse_mode=ParseMode.HTML)
                
            elif action == "p_clock":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=PANEL_TEXTS["p_clock"], reply_markup=get_clock_menu(owner_id, db), parse_mode=ParseMode.HTML)
                
            elif action == "clock_name_menu":
                curr_font = db.get(str(owner_id), {}).get("font", 1)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="انتخاب فونت برای ساعت اسم:", reply_markup=get_font_menu(owner_id, "name", curr_font), parse_mode=ParseMode.HTML)
                
            elif action == "clock_bio_menu":
                curr_font = db.get(str(owner_id), {}).get("bio_font", 1)
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="انتخاب فونت برای ساعت بیو:", reply_markup=get_font_menu(owner_id, "bio", curr_font), parse_mode=ParseMode.HTML)
                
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

            # --- بخش ایموجی پریمیوم ---
            elif action in ["p_premium_emoji", "premium_emoji_tog", "premium_emoji_clear"]:
                if str(owner_id) not in db: db[str(owner_id)] = {}
                
                if action == "premium_emoji_tog":
                    db[str(owner_id)]["premium_emoji_status"] = not db[str(owner_id)].get("premium_emoji_status", False)
                    save_db(db)
                elif action == "premium_emoji_clear":
                    db[str(owner_id)]["premium_emoji_status"] = False
                    db[str(owner_id)]["premium_emoji_trigger"] = ""
                    db[str(owner_id)]["premium_emoji_target_id"] = ""
                    save_db(db)

                status = db[str(owner_id)].get("premium_emoji_status", False)
                trigger = db[str(owner_id)].get("premium_emoji_trigger", "")
                emoji_id = db[str(owner_id)].get("premium_emoji_target_id", "")
                
                btn_text = "🟢 روشن" if status else "🔴 خاموش"
                btn_style = "success" if status else "danger"
                
                kb = [
                    [InlineKeyboardButton(text=btn_text, callback_data=f"premium_emoji_tog|{owner_id}", style=btn_style)],
                    [InlineKeyboardButton(text="🗑 پاکسازی ایموجی‌ها", callback_data=f"premium_emoji_clear|{owner_id}", style="primary")],
                    [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]
                ]
                
                preview = f"⭐" if emoji_id else "ثبت نشده"
                trig_disp = trigger if trigger else "ثبت نشده"
                
                text = f"✨ ایموجی پریمیوم\n\nوضعیت: {btn_text}\nایموجی عادی شما: {trig_disp}\nایموجی پریمیوم شما: {preview}\n\nراهنمای ثبت:\nروی پیامی که دارای ایموجی پریمیوم است ریپلای کنید و بنویسید:\n. ثبت ایموجی (ایموجی عادی)\nمثال: . ثبت ایموجی 🤣"
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
            # ---------------------------

            # --- بخش‌های قبلی ---
            elif action == "p_expire":
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text=get_expire_text(owner_id, db), reply_markup=get_back_button(owner_id), parse_mode=ParseMode.HTML)

            elif action == "p_welcome":
                w = db.get(str(owner_id), {}).get("welcome_status", False)
                kb = [[InlineKeyboardButton(text="🟢 روشن" if w else "🔴 خاموش", callback_data=f"welcome_tog|{owner_id}", style="success" if w else "danger")],
                      [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="👋 خوشامدگویی گروه\n\nمتن و مدیای خوشامد فقط از طریق دستور قابل تنظیمه:\n🔸 .خوشامد متن [متن]\n🔸 .خوشامد مدیا (ریپلای)", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)

            elif action == "welcome_tog":
                if str(owner_id) not in db: db[str(owner_id)] = {}
                db[str(owner_id)]["welcome_status"] = not db[str(owner_id)].get("welcome_status", False)
                save_db(db)
                w = db[str(owner_id)]["welcome_status"]
                kb = [[InlineKeyboardButton(text="🟢 روشن" if w else "🔴 خاموش", callback_data=f"welcome_tog|{owner_id}", style="success" if w else "danger")],
                      [InlineKeyboardButton(text="بازگشت", callback_data=f"enter|{owner_id}", style="danger")]]
                await bot.edit_message_text(inline_message_id=callback_query.inline_message_id, text="👋 خوشامدگویی گروه\n\nمتن و مدیای خوشامد فقط از طریق دستور قابل تنظیمه:\n🔸 .خوشامد متن [متن]\n🔸 .خوشامد مدیا (ریپلای)", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb), parse_mode=ParseMode.HTML)
            # ---------------------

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
