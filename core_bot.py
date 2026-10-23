import asyncio
import json
import os
import time
import threading
import traceback
import urllib.parse
import re
import requests
import html
from datetime import datetime, timezone, timedelta
from pyrogram import Client, filters, raw, enums, StopPropagation
from pyrogram.types import MessageEntity
from pyrogram.errors import FloodWait, UserNotParticipant, AuthKeyUnregistered, SessionExpired
import edge_tts
from gpytranslate import Translator
from huggingface_hub import HfApi


class _RawEntityAdapter:
    """پل سازگاری برای نسخه‌های Pyrogram که MessageEntity نوع BLOCKQUOTE ندارند."""
    def __init__(self, entity):
        self.entity = entity
    def write(self):
        return self.entity


def blockquote_entity(text):
    """ساخت entity نقل‌قول با پشتیبانی از schemaهای مختلف Pyrogram."""
    length = len(str(text).encode("utf-16-le")) // 2
    raw_types = getattr(raw, "types", None)
    raw_blockquote = getattr(raw_types, "MessageEntityBlockquote", None)
    if raw_blockquote is not None:
        return _RawEntityAdapter(raw_blockquote(offset=0, length=length))
    entity_type = getattr(enums.MessageEntityType, "BLOCKQUOTE", None)
    if entity_type is not None:
        return MessageEntity(type=entity_type, offset=0, length=length)
    raise RuntimeError("نسخه‌ی Pyrogram نصب‌شده از entity نقل‌قول پشتیبانی نمی‌کند")

API_ID = 34706012
API_HASH = "3e389891943c1306d5fc9d5204d4f91d"
DB_FILE = "database.json"

# ⚠️ بسیار مهم: یوزرنیم ربات پنل خودتان را (بدون @) دقیقاً داخل کوتیشن‌های پایین قرار دهید تا دستور .پنل کار کند!
HELPER_BOT_USERNAME = "AtlasInlineBot" 

REPO_ID = "SnowBig/SellerDB" 
HF_TOKEN = os.environ.get("HF_TOKEN")

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))
USER_SETTINGS = {}
translator = Translator()

FONTS = {1: "0123456789"}
FONTS[2] = "0123456789".translate(str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"))
FONTS[3] = "0123456789".translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"))
FONTS[4] = "0123456789".translate(str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉"))
FONTS[5] = "۰۱۲۳۴۵۶۷۸۹"
FONTS[6] = "0123456789".translate(str.maketrans("0123456789", "⓿❶❷❸❹❺❻❼❽❾"))
FONTS[7] = "0123456789".translate(str.maketrans("0123456789", "⓪①②③④⑤⑥⑦⑧⑨"))
FONTS[8] = "0123456789".translate(str.maketrans("0123456789", "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡"))
FONTS[9] = "0123456789".translate(str.maketrans("0123456789", "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵"))
FONTS[10] = "0123456789".translate(str.maketrans("0123456789", "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿"))
FONTS[11] = "0123456789".translate(str.maketrans("0123456789", "０１２３４５６７８９"))

MODE_CODE_MAP = {
    "بولد": "b", "کج": "i", "مونو": "c", "خط‌خورده": "s",
    "زیرخط": "u", "اسپویلر": "sp", "نقل‌قول": "q", "link": "link"
}

ACTION_MAP = {"تایپ": enums.ChatAction.TYPING, "ویس": enums.ChatAction.RECORD_AUDIO, "عکس": enums.ChatAction.UPLOAD_PHOTO, "ویدیو": enums.ChatAction.UPLOAD_VIDEO, "گرد": enums.ChatAction.RECORD_VIDEO_NOTE, "سند": enums.ChatAction.UPLOAD_DOCUMENT, "بازی": enums.ChatAction.PLAYING, "استیکر": enums.ChatAction.CHOOSE_STICKER}

# نگاشت نام فارسیِ زبان‌ها به کد ISO برای دستور .ترجمه (بیش از ۵۰ زبان)
LANG_MAP = {
    "فارسی": "fa", "انگلیسی": "en", "عربی": "ar", "فرانسوی": "fr", "روسی": "ru",
    "المانی": "de", "آلمانی": "de", "ترکی": "tr", "اسپانیایی": "es", "ایتالیایی": "it",
    "کره ای": "ko", "کره‌ای": "ko", "ژاپنی": "ja", "چینی": "zh-cn", "هندی": "hi",
    "اردو": "ur", "پرتغالی": "pt", "هلندی": "nl", "سوئدی": "sv", "نروژی": "no",
    "دانمارکی": "da", "فنلاندی": "fi", "لهستانی": "pl", "یونانی": "el", "چکی": "cs",
    "رومانیایی": "ro", "مجارستانی": "hu", "اوکراینی": "uk", "بلغاری": "bg", "صربی": "sr",
    "کرواتی": "hr", "اسلواکی": "sk", "اسلوونیایی": "sl", "لیتوانیایی": "lt", "لتونیایی": "lv",
    "استونیایی": "et", "ویتنامی": "vi", "تایلندی": "th", "اندونزیایی": "id", "مالایی": "ms",
    "فیلیپینی": "tl", "بنگالی": "bn", "تامیل": "ta", "تلوگو": "te", "مراتی": "mr",
    "گجراتی": "gu", "پنجابی": "pa", "کردی": "ku", "پشتو": "ps", "عبری": "he",
    "سواحیلی": "sw", "آذربایجانی": "az", "ارمنی": "hy", "گرجی": "ka", "قزاقی": "kk",
    "ازبکی": "uz", "مغولی": "mn", "آفریکانس": "af", "آلبانیایی": "sq", "ایسلندی": "is",
    "ایرلندی": "ga", "ولزی": "cy", "مالتی": "mt", "باسکی": "eu", "کاتالان": "ca",
    "گالیسی": "gl", "زولو": "zu", "یوروبا": "yo", "هاوسا": "ha", "سومالیایی": "so",
    "نپالی": "ne", "سینهالی": "si", "خمری": "km", "لائوسی": "lo", "برمه ای": "my",
}

# ۱۰ مدل لوگوی آماده — هر مدل یه ترکیب رنگ پس‌زمینه/متن و فونت مجزا
LOGO_TEMPLATES = {
    1: {"bg": "1e1e1e", "fg": "00ffaa", "font": "montserrat", "name": "نئون تیره"},
    2: {"bg": "ff6b6b", "fg": "ffffff", "font": "playfair-display", "name": "غروب گرم"},
    3: {"bg": "0f3460", "fg": "e94560", "font": "oswald", "name": "اقیانوسی"},
    4: {"bg": "0d0d0d", "fg": "ffd700", "font": "playfair-display", "name": "طلایی لوکس"},
    5: {"bg": "ffd1dc", "fg": "4a4a4a", "font": "lora", "name": "صورتی ملایم"},
    6: {"bg": "2d1b4e", "fg": "ff2fd6", "font": "oswald", "name": "سایبرپانک"},
    7: {"bg": "1b4332", "fg": "ffffff", "font": "montserrat", "name": "جنگلی"},
    8: {"bg": "3d0000", "fg": "f4c2c2", "font": "playfair-display", "name": "رزگلد"},
    9: {"bg": "e0f7fa", "fg": "006064", "font": "roboto", "name": "یخی"},
    10: {"bg": "ffffff", "fg": "111111", "font": "lato", "name": "کلاسیک مینیمال"},
}

def get_iran_time(): return datetime.now(IRAN_TZ)

def load_db():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f: return json.load(f)
        except: return {}
    return {}

def upload_to_hf():
    try:
        if HF_TOKEN:
            api = HfApi()
            api.upload_file(path_or_fileobj=DB_FILE, path_in_repo=DB_FILE, repo_id=REPO_ID, repo_type="dataset", token=HF_TOKEN, commit_message="Core DB Update")
    except: pass

def save_db(data):
    try:
        tmp_file = DB_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f: json.dump(data, f, indent=4)
        os.replace(tmp_file, DB_FILE)
        threading.Thread(target=upload_to_hf, daemon=True).start()
    except: pass

def get_hourly_drain(db, uid_str):
    u = db.get(uid_str, {})
    config = db.get("config", {})
    prices = config.get("module_prices", {})
    if u.get("has_full_package", False): return prices.get("full_package", 50)
    total = 0
    for m in u.get("active_modules", []): total += prices.get(m, 0)
    return total

def has_perm(uid, mod_key):
    if mod_key in ["p_ping", "p_info"]: return True 
    db = load_db()
    u = db.get(str(uid), {})
    if u.get("has_full_package", False): return True
    if mod_key in u.get("active_modules", []): return True
    return False

def format_time(time_str, font_id):
    return time_str.translate(str.maketrans("0123456789", FONTS.get(font_id, FONTS[1])))

def compose_with_entities(segments):
    """segments: لیستی از (متن, استایل, entityهای_منبع). استایل می‌تونه None / "bold" / "code" / ("link", url) باشه.
    ایموجی پریمیوم واقعیِ توی entityهای منبع، با آفست درستِ پیام نهایی حفظ می‌شه."""
    from pyrogram.types import MessageEntity as PyroMessageEntity
    out, ents, pos = [], [], 0
    for seg in segments:
        text = seg[0]
        style = seg[1] if len(seg) > 1 else None
        src_ents = seg[2] if len(seg) > 2 else None
        ulen = len(text.encode("utf-16-le")) // 2
        if ulen == 0: continue
        if style == "bold": ents.append(PyroMessageEntity(type=enums.MessageEntityType.BOLD, offset=pos, length=ulen))
        elif style == "code": ents.append(PyroMessageEntity(type=enums.MessageEntityType.CODE, offset=pos, length=ulen))
        elif isinstance(style, tuple) and style[0] == "link": ents.append(PyroMessageEntity(type=enums.MessageEntityType.TEXT_LINK, offset=pos, length=ulen, url=style[1]))
        for e in (src_ents or []):
            if e.type == enums.MessageEntityType.CUSTOM_EMOJI and e.offset + e.length <= ulen:
                ents.append(PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=pos + e.offset, length=e.length, custom_emoji_id=e.custom_emoji_id))
        out.append(text); pos += ulen
    ents.sort(key=lambda e: e.offset)
    return "".join(out), ents


def is_custom_emoji_entity(e):
    t = getattr(e, "type", None)
    return t == enums.MessageEntityType.CUSTOM_EMOJI or str(t).endswith("CUSTOM_EMOJI")


def serialize_message_entities(entities):
    out = []
    for e in entities or []:
        item = {
            "offset": getattr(e, "offset", 0),
            "length": getattr(e, "length", 0),
            "type": str(getattr(e, "type", "")).split(".")[-1],
        }
        if getattr(e, "custom_emoji_id", None):
            item["custom_emoji_id"] = e.custom_emoji_id
        if getattr(e, "url", None):
            item["url"] = e.url
        out.append(item)
    return out


def deserialize_message_entities(raw_list):
    from pyrogram.types import MessageEntity as PyroMessageEntity
    ents = []
    for item in raw_list or []:
        if not isinstance(item, dict):
            continue
        type_name = str(item.get("type") or "CUSTOM_EMOJI")
        ent_type = getattr(enums.MessageEntityType, type_name, enums.MessageEntityType.CUSTOM_EMOJI)
        kwargs = {"type": ent_type, "offset": int(item.get("offset", 0)), "length": int(item.get("length", 0))}
        if item.get("custom_emoji_id"):
            kwargs["custom_emoji_id"] = int(item["custom_emoji_id"])
        if item.get("url"):
            kwargs["url"] = item["url"]
        try:
            ents.append(PyroMessageEntity(**kwargs))
        except Exception:
            continue
    return ents


def person_display_name(chat_or_user):
    if not chat_or_user:
        return ""
    first = getattr(chat_or_user, "first_name", None) or ""
    last = getattr(chat_or_user, "last_name", None) or ""
    title = getattr(chat_or_user, "title", None) or ""
    return " ".join(x for x in (first, last) if x).strip() or title or ""


def apply_premium_map_and_keep(raw, emap, original_entities=None):
    """ایموجی‌های پریمیوم موجود رو نگه می‌داره و تریگرهای ثبت‌شده رو با ایموجی پریمیوم جایگزین می‌کنه."""
    from pyrogram.types import MessageEntity as PyroMessageEntity
    raw = raw or ""
    u16_to_i = {}
    pos = 0
    for i, ch in enumerate(raw):
        u16_to_i[pos] = i
        pos += len(ch.encode("utf-16-le")) // 2
    u16_to_i[pos] = len(raw)

    ce_at = {}
    for e in original_entities or []:
        if not is_custom_emoji_entity(e):
            continue
        start_u, end_u = e.offset, e.offset + e.length
        if start_u in u16_to_i and end_u in u16_to_i:
            ce_at[u16_to_i[start_u]] = (u16_to_i[end_u], e.custom_emoji_id)

    out, ents = [], []
    i, n, utf16_pos = 0, len(raw), 0
    while i < n:
        if i in ce_at:
            end, eid = ce_at[i]
            chunk = raw[i:end]
            clen = len(chunk.encode("utf-16-le")) // 2
            ents.append(PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=utf16_pos, length=clen, custom_emoji_id=int(eid)))
            out.append(chunk)
            utf16_pos += clen
            i = end
            continue
        matched = False
        for trigger, info in (emap or {}).items():
            if not trigger or not raw.startswith(trigger, i):
                continue
            if any(ch.isalpha() for ch in trigger):
                before_ok = (i == 0) or raw[i - 1].isspace()
                after_idx = i + len(trigger)
                after_ok = (after_idx >= n) or raw[after_idx].isspace()
                if not (before_ok and after_ok):
                    continue
            eid = info.get("id")
            fb = info.get("fallback") or trigger
            if eid:
                fb_len = len(str(fb).encode("utf-16-le")) // 2
                ents.append(PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=utf16_pos, length=fb_len, custom_emoji_id=int(eid)))
                out.append(fb)
                utf16_pos += fb_len
            else:
                out.append(trigger)
                utf16_pos += len(trigger.encode("utf-16-le")) // 2
            i += len(trigger)
            matched = True
            break
        if matched:
            continue
        ch = raw[i]
        out.append(ch)
        utf16_pos += len(ch.encode("utf-16-le")) // 2
        i += 1
    return "".join(out), ents


def utf16_len(s):
    return len(str(s).encode("utf-16-le")) // 2


def entities_fully_in_prefix(entities, prefix_utf16_len):
    out = []
    for e in entities or []:
        off = getattr(e, "offset", 0)
        ln = getattr(e, "length", 0)
        if off >= 0 and off + ln <= prefix_utf16_len:
            out.append(e)
    return out


def force_join_ident(ch):
    ident = str((ch or {}).get("link") or (ch or {}).get("username") or "").rstrip("/")
    if not ident:
        return None
    ident = ident.split("/")[-1]
    if ident.startswith("+") or ident.lower().startswith("joinchat"):
        return (ch or {}).get("chat_id") or ident
    if ident.startswith("@"):
        return ident
    return f"@{ident}"


async def user_missing_force_join(app, sender, channels):
    for ch in channels or []:
        ident = force_join_ident(ch)
        if not ident:
            return True
        try:
            member = await app.get_chat_member(ident, sender)
            if member.status in (enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED):
                return True
        except Exception:
            return True
    return False


def combine_style_and_premium(text, premium_ents, style_type, overlap=True):
    from pyrogram.types import MessageEntity as PyroMessageEntity
    ents = list(premium_ents or [])
    q_len = utf16_len(text)
    if not style_type or q_len <= 0:
        return sorted(ents, key=lambda e: e.offset)
    if overlap:
        ents.append(PyroMessageEntity(type=style_type, offset=0, length=q_len))
        return sorted(ents, key=lambda e: e.offset)
    occupied = sorted((e.offset, e.offset + e.length) for e in ents if is_custom_emoji_entity(e))
    cursor = 0
    for start, end in occupied:
        if start > cursor:
            ents.append(PyroMessageEntity(type=style_type, offset=cursor, length=start - cursor))
        cursor = max(cursor, end)
    if cursor < q_len:
        ents.append(PyroMessageEntity(type=style_type, offset=cursor, length=q_len - cursor))
    return sorted(ents, key=lambda e: e.offset)


def to_raw_entity(e):
    t = getattr(e, "type", None)
    off = getattr(e, "offset", 0)
    ln = getattr(e, "length", 0)
    if is_custom_emoji_entity(e) and getattr(e, "custom_emoji_id", None):
        return raw.types.MessageEntityCustomEmoji(offset=off, length=ln, document_id=int(e.custom_emoji_id))
    mapping = {
        enums.MessageEntityType.BOLD: raw.types.MessageEntityBold,
        enums.MessageEntityType.ITALIC: raw.types.MessageEntityItalic,
        enums.MessageEntityType.CODE: raw.types.MessageEntityCode,
        enums.MessageEntityType.STRIKETHROUGH: raw.types.MessageEntityStrike,
        enums.MessageEntityType.UNDERLINE: raw.types.MessageEntityUnderline,
        enums.MessageEntityType.TEXT_LINK: raw.types.MessageEntityTextUrl,
    }
    spoiler_t = getattr(enums.MessageEntityType, "SPOILER", None)
    if spoiler_t is not None:
        mapping[spoiler_t] = getattr(raw.types, "MessageEntitySpoiler", None)
    bq_t = getattr(enums.MessageEntityType, "BLOCKQUOTE", None)
    if t == bq_t or str(t).endswith("BLOCKQUOTE"):
        bq_cls = getattr(raw.types, "MessageEntityBlockquote", None)
        if bq_cls is None:
            return None
        try:
            return bq_cls(offset=off, length=ln, collapsed=False)
        except TypeError:
            return bq_cls(offset=off, length=ln)
    cls = mapping.get(t)
    if cls is None:
        return None
    if t == enums.MessageEntityType.TEXT_LINK:
        return cls(offset=off, length=ln, url=getattr(e, "url", "") or "")
    return cls(offset=off, length=ln)


def _raw_blockquote_entity(length):
    bq_cls = getattr(raw.types, "MessageEntityBlockquote", None)
    if bq_cls is None or length <= 0:
        return None
    try:
        return bq_cls(offset=0, length=length, collapsed=False)
    except TypeError:
        return bq_cls(offset=0, length=length)


async def edit_as_blockquote(message, text, premium_ents):
    """پیام خودِ کاربر رو ادیت می‌کنه و کل متن رو نقل‌قول می‌کنه؛ ایموجی‌های پریمیوم (entity) سر جاشون می‌مونن."""
    q_len = utf16_len(text)
    bq = _raw_blockquote_entity(q_len)
    if bq is None:
        print("[DEBUG] نسخه‌ی Pyrogram نصب‌شده MessageEntityBlockquote ندارد؛ مسیر جایگزین استفاده می‌شود", flush=True)
        return False
    raw_ents = []
    for e in sorted(premium_ents or [], key=lambda x: x.offset):
        re_ = to_raw_entity(e)
        if re_ is not None:
            raw_ents.append(re_)
    raw_ents.append(bq)
    try:
        await message._client.invoke(
            raw.functions.messages.EditMessage(
                peer=await message._client.resolve_peer(message.chat.id),
                id=message.id,
                message=text,
                entities=raw_ents,
                no_webpage=True,
            )
        )
        return True
    except FloodWait as fw:
        await asyncio.sleep(fw.value)
        return False
    except Exception as e:
        print(f"[DEBUG] ادیت نقل‌قول شکست خورد: {repr(e)}", flush=True)
        return False


async def edit_text_keep_entities(message, text, entities):
    try:
        await message.edit_text(
            text,
            entities=entities or None,
            parse_mode=enums.ParseMode.DISABLED,
            disable_web_page_preview=True,
        )
        return True
    except Exception:
        pass
    raw_ents = []
    for e in entities or []:
        re = to_raw_entity(e)
        if re is not None:
            raw_ents.append(re)
    try:
        await message._client.invoke(
            raw.functions.messages.EditMessage(
                peer=await message._client.resolve_peer(message.chat.id),
                id=message.id,
                message=text,
                entities=raw_ents,
                no_webpage=True,
            )
        )
        return True
    except Exception as e:
        print(f"[DEBUG] ادیت با entity شکست خورد: {repr(e)}", flush=True)
        return False


async def relay_via_helper(client, message, mode_code, link, txt):
    """برای اکانت بدون پرمیوم: پیام (با حالت متن انتخابی) از طریق ربات پنل ارسال می‌شه تا ایموجی پریمیوم واقعی نشون داده بشه.
    اگه موفق باشه پیام اصلی پاک می‌شه و True برمی‌گرده."""
    query = f"p_send|{mode_code}|{link}|{txt}"
    if len(query) > 250:
        # محدودیت تلگرام برای inline query حدود ۲۵۶ کاراکتره؛ متن بلند رو توی دیتابیس می‌ذاریم و فقط توکنش رو می‌فرستیم
        try:
            import uuid as _uuid
            token = _uuid.uuid4().hex[:12]
            _db = load_db()
            _now = time.time()
            payloads = _db.setdefault("relay_payloads", {})
            for k in [k for k, v in payloads.items() if _now - float((v or {}).get("ts", 0)) > 600]:
                payloads.pop(k, None)
            payloads[token] = {"t": txt, "ts": _now}
            save_db(_db)
            query = f"p_send|{mode_code}|{link}|@@ref:{token}"
        except Exception as e:
            print(f"[DEBUG] ذخیره‌ی متن بلند برای رله ناموفق بود: {repr(e)}", flush=True)
            return False
    try:
        results = await client.get_inline_bot_results(HELPER_BOT_USERNAME, query)
        if not results or not results.results:
            return False
        reply_id = message.reply_to_message_id if message.reply_to_message else None
        await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=reply_id)
        await message.delete()
        return True
    except Exception as e:
        print(f"[DEBUG] ارسال از طریق ربات پنل ({mode_code}) ناموفق بود: {repr(e)}", flush=True)
        return False


async def remember_last_inline_panel(app, uid, chat_id):
    try:
        await asyncio.sleep(0.35)
        async for m in app.get_chat_history(chat_id, limit=8):
            vb = getattr(m, "via_bot", None)
            uname = (getattr(vb, "username", None) or "").lstrip("@").lower() if vb else ""
            if uname == HELPER_BOT_USERNAME.lower():
                data = {"chat_id": chat_id, "message_id": m.id}
                if uid in USER_SETTINGS:
                    USER_SETTINGS[uid]["last_panel_msg"] = data
                db = load_db()
                db.setdefault(str(uid), {})["last_panel_msg"] = data
                save_db(db)
                return
    except Exception:
        pass


def fetch_gold_dollar_toman():
    gold = dollar = None
    try:
        r = requests.get("https://call.tgju.org/ajax.json", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        cur = (r.json() or {}).get("current") or {}

        def parse_rial_to_toman(key):
            p = (cur.get(key) or {}).get("p")
            if not p:
                return None
            n = int(str(p).replace(",", "").replace("٬", "").replace(" ", ""))
            return n // 10

        dollar = parse_rial_to_toman("price_dollar_rl")
        gold = parse_rial_to_toman("geram18")
    except Exception:
        pass
    return gold, dollar

async def sweep_read_category(app, cat):
    count = 0
    try:
        async for dialog in app.get_dialogs():
            if dialog.unread_messages_count > 0:
                ct = dialog.chat.type; should_read = False
                if cat == "contacts" and ct == enums.ChatType.PRIVATE and not dialog.chat.is_bot and dialog.chat.is_contact: should_read = True
                elif cat == "strangers" and ct == enums.ChatType.PRIVATE and not dialog.chat.is_bot and not dialog.chat.is_contact: should_read = True
                elif cat == "groups" and ct in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]: should_read = True
                elif cat == "channels" and ct == enums.ChatType.CHANNEL: should_read = True
                elif cat == "bots" and ct == enums.ChatType.PRIVATE and dialog.chat.is_bot: should_read = True
                if should_read:
                    for attempt in range(2):
                        try: await app.read_chat_history(dialog.chat.id); count += 1; break
                        except FloodWait as e: await asyncio.sleep(e.value)
                        except: break
                    await asyncio.sleep(0.5)
    except Exception as e:
        print(f"[DEBUG] خطا در sweep_read_category({cat}): {e}", flush=True)
    return count

async def background_tasks(app, uid):
    last_clock_time = ""
    last_bio_time = ""
    while True:
        if uid not in running_clients or running_clients[uid] is not app: break
        if not getattr(app, "is_connected", True):
            await asyncio.sleep(1); continue
            
        try:
            db = load_db()
            db_u = db.get(str(uid), {})
            settings = USER_SETTINGS.get(uid, {})
            now = get_iran_time()
            time_str = now.strftime("%H:%M")
            
            clock_status = db_u.get("clock_status", False)
            bio_clock_status = db_u.get("bio_clock_status", False)
            c_font = db_u.get("font", 1)
            b_font = db_u.get("bio_font", 1)
            
            if clock_status and has_perm(uid, "p_clock"):
                if not settings.get("clock_base_captured"):
                    try:
                        me = await app.get_me()
                        settings["base_first_name"] = (me.first_name or "User").split(" | ")[0].strip()
                        settings["base_last_name"] = (me.last_name or "").split(" | ")[0].strip()
                        settings["clock_base_captured"] = True
                    except: pass
                if time_str != last_clock_time:
                    ft = format_time(time_str, c_font)
                    base_first = settings.get("base_first_name", "User")
                    base_last = settings.get("base_last_name", "")
                    try:
                        if base_last:
                            await app.update_profile(first_name=base_first, last_name=f"{base_last} | {ft}")
                        else:
                            await app.update_profile(first_name=f"{base_first} | {ft}", last_name="")
                        last_clock_time = time_str
                    except FloodWait as e: await asyncio.sleep(e.value + 2)
                    except: pass
            else:
                settings["clock_base_captured"] = False

            if bio_clock_status and has_perm(uid, "p_clock"):
                if not settings.get("bio_base_captured"):
                    try:
                        full = await app.invoke(raw.functions.users.GetFullUser(id=await app.resolve_peer("me")))
                        settings["base_bio"] = (full.full_user.about or "").rsplit(" | ", 1)[0]
                    except: pass
                    settings["bio_base_captured"] = True
                if time_str != last_bio_time:
                    ft = format_time(time_str, b_font)
                    bio = settings.get("base_bio", "")
                    try: await app.update_profile(bio=(f"{bio} | {ft}" if bio else ft)[:70]); last_bio_time = time_str
                    except FloodWait as e: await asyncio.sleep(e.value + 2)
                    except: pass
            else:
                settings["bio_base_captured"] = False

            if "guardian_config" in db_u:
                settings["guardian"] = db_u["guardian_config"]
            if "guardian_targets" in db_u:
                settings["guardian_targets"] = set(db_u["guardian_targets"])
            if "action_pv" in db_u:
                settings["action_pv"] = db_u["action_pv"]
            if "text_mode" in db_u:
                settings["text_mode"] = db_u["text_mode"]
            if "monshi_status" in db_u:
                settings["monshi_status"] = db_u["monshi_status"]
            if "monshi_text" in db_u:
                settings["monshi_text"] = db_u["monshi_text"]
            if "monshi_delay" in db_u:
                settings["monshi_delay"] = db_u["monshi_delay"]
            if "monshi_entities" in db_u:
                settings["monshi_entities"] = deserialize_message_entities(db_u["monshi_entities"])
            if "tabchi_status" in db_u:
                settings["tabchi_status"] = db_u["tabchi_status"]
            if "tabchi_banners" in db_u:
                settings["tabchi_banners"] = db_u["tabchi_banners"]
            if "tabchi_antirip" in db_u:
                settings["tabchi_antirip"] = db_u["tabchi_antirip"]
            if "locks_pv" in db_u:
                settings["locks"]["pv"] = db_u["locks_pv"]
            if "locks_pv_exceptions" in db_u:
                settings["locks"]["pv_exceptions"] = set(db_u["locks_pv_exceptions"])
            if "locks_pv_exception_names" in db_u:
                settings["locks"]["exception_names"] = db_u["locks_pv_exception_names"]
            if "locks_pv_types" in db_u:
                settings["locks"]["pv_types"] = db_u["locks_pv_types"]
            if "auto_react" in db_u:
                settings["auto_react"] = db_u["auto_react"]
            if "auto_react_status" in db_u:
                settings["auto_react_status"] = db_u["auto_react_status"]
            if "global_filter_words" in db_u:
                settings["global_filter_words"] = set(db_u["global_filter_words"])
            if "filter_status" in db_u:
                settings["filter_status"] = db_u["filter_status"]
            if "auto_seen" in db_u:
                old_seen = settings.get("auto_seen", {})
                new_seen = db_u["auto_seen"]
                for cat_key, val in new_seen.items():
                    if val and not old_seen.get(cat_key):
                        asyncio.create_task(sweep_read_category(app, cat_key))
                settings["auto_seen"] = new_seen
            if "force_join_channels" in db_u:
                settings["force_join_channels"] = db_u["force_join_channels"]
            if "force_join_status" in db_u:
                settings["force_join_status"] = db_u["force_join_status"]
            if "force_join_verified_users" in db_u:
                settings.setdefault("force_join_verified", set()).update(db_u["force_join_verified_users"])
                
            if "premium_emoji_status" in db_u:
                settings["premium_emoji_status"] = db_u["premium_emoji_status"]
            if "premium_emoji_map" in db_u:
                settings["premium_emoji_map"] = db_u["premium_emoji_map"]
            if "always_online_status" in db_u:
                settings["always_online_status"] = db_u["always_online_status"]
            if "muted_users" in db_u:
                settings["muted_users"] = {int(cid): {int(uid2): info for uid2, info in users.items()} for cid, users in db_u["muted_users"].items()}
            if "last_panel_msg" in db_u:
                settings["last_panel_msg"] = db_u["last_panel_msg"]
            if "first_comment_channels" in db_u:
                settings["first_comment_channels"] = set(db_u["first_comment_channels"] or [])
            if "first_comment_text" in db_u:
                settings["first_comment_text"] = db_u["first_comment_text"]

            USER_SETTINGS[uid] = settings

            checks = db.get("fj_live_checks") or {}
            fj_changed = False
            for key, item in list(checks.items()):
                if not isinstance(item, dict):
                    continue
                if time.time() - float(item.get("ts") or 0) > 60:
                    checks.pop(key, None)
                    fj_changed = True
                    continue
                if item.get("status") != "pending":
                    continue
                try:
                    owner_s, visitor_s = str(key).split(":", 1)
                    if int(owner_s) != uid:
                        continue
                    visitor = int(visitor_s)
                except Exception:
                    continue
                missing = await user_missing_force_join(app, visitor, settings.get("force_join_channels") or [])
                item["status"] = "not_joined" if missing else "joined"
                fj_changed = True
            if fj_changed:
                db["fj_live_checks"] = checks
                save_db(db)

            close_at = db_u.get("panel_close_at")
            if close_at and time.time() >= float(close_at):
                loc = db_u.get("last_panel_msg") or settings.get("last_panel_msg")
                if loc:
                    try:
                        await app.delete_messages(int(loc["chat_id"]), int(loc["message_id"]))
                    except Exception:
                        pass
                db_u.pop("panel_close_at", None)
                save_db(db)

            if settings.get("always_online_status"):
                last_online = settings.get("last_online_ping", 0)
                if time.time() - last_online >= 50:
                    try:
                        await app.invoke(raw.functions.account.UpdateStatus(offline=False))
                    except: pass
                    USER_SETTINGS[uid]["last_online_ping"] = time.time()

            if settings.get("tabchi_status") and has_perm(uid, "p_tabchi"):
                banners = settings.get("tabchi_banners", {})
                antirip = settings.get("tabchi_antirip", True)
                now_ts = time.time()
                last_sent_map = settings.setdefault("tabchi_last_sent", {})
                sent_to_chat_this_tick = set()
                for bnum in sorted(banners.keys(), key=lambda x: int(x)):
                    banner = banners[bnum]
                    for chat_id_str, tinfo in banner.get("targets", {}).items():
                        interval = tinfo["interval"] if isinstance(tinfo, dict) else tinfo
                        key = f"{bnum}:{chat_id_str}"
                        last = last_sent_map.get(key, 0)
                        if now_ts - last >= interval:
                            if antirip and chat_id_str in sent_to_chat_this_tick:
                                await asyncio.sleep(3)  # ضد ریپ: پله‌ای فرستادن به‌جای هم‌زمان
                            try:
                                chat_id_int = int(chat_id_str)
                                if banner.get("mode") == "فور":
                                    if banner.get("is_group"):
                                        await app.forward_messages(chat_id_int, banner["source_chat_id"], banner["saved_msg_ids"])
                                    else:
                                        await app.forward_messages(chat_id_int, banner["source_chat_id"], banner["source_msg_id"])
                                else:
                                    is_premium = settings.get("is_real_premium", False)
                                    entities = None
                                    if banner.get("entities"):
                                        from pyrogram.types import MessageEntity as PyroMessageEntity
                                        entities = [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=e["offset"], length=e["length"], custom_emoji_id=e["custom_emoji_id"]) for e in banner["entities"]]
                                    if banner.get("is_group"):
                                        from pyrogram.types import InputMediaPhoto, InputMediaVideo, InputMediaDocument, InputMediaAudio, InputMediaAnimation
                                        media_cls = {"photo": InputMediaPhoto, "video": InputMediaVideo, "document": InputMediaDocument, "audio": InputMediaAudio, "animation": InputMediaAnimation}
                                        media_list = []
                                        for item in banner.get("group_items", []):
                                            cls = media_cls.get(item["type"])
                                            if cls: media_list.append(cls(item["file_id"], caption=item.get("caption") or ""))
                                        if media_list:
                                            await app.send_media_group(chat_id_int, media_list)
                                    elif banner.get("media_type") and banner.get("file_id"):
                                        send_func = getattr(app, f"send_{banner['media_type']}")
                                        if entities:
                                            await send_func(chat_id_int, banner["file_id"], caption=banner.get("text", ""), caption_entities=entities, parse_mode=enums.ParseMode.DISABLED)
                                        else:
                                            await send_func(chat_id_int, banner["file_id"], caption=banner.get("text", ""))
                                    elif entities and not is_premium:
                                        # اکانت پرمیوم واقعی نداره؛ برای اینکه ایموجی پریمیوم درست نمایش داده بشه، از طریق ربات پنل رله می‌کنیم
                                        try:
                                            ent_str = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in banner["entities"])
                                            results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"raw_ent|{ent_str}|{banner.get('text', '')}")
                                            if results.results:
                                                await app.send_inline_bot_result(chat_id_int, results.query_id, results.results[0].id)
                                        except Exception:
                                            await app.send_message(chat_id_int, banner.get("text", ""))
                                    else:
                                        if entities:
                                            await app.send_message(chat_id_int, banner.get("text", ""), entities=entities, parse_mode=enums.ParseMode.DISABLED)
                                        else:
                                            await app.send_message(chat_id_int, banner.get("text", ""))
                                last_sent_map[key] = now_ts
                                sent_to_chat_this_tick.add(chat_id_str)
                            except FloodWait as e:
                                await asyncio.sleep(e.value)
                            except Exception as e:
                                print(f"[DEBUG] خطا در ارسال بنر {bnum} به {chat_id_str}: {e}", flush=True)

            current_time = time.time()
        except: pass
        await asyncio.sleep(1)

def register_handlers(app, uid):
    db_initial = load_db().get(str(uid), {})
    if uid not in USER_SETTINGS:
        USER_SETTINGS[uid] = {
            "base_first_name": "", "base_last_name": "", "base_bio": "",
            "tabchi_status": db_initial.get("tabchi_status", False), "tabchi_banners": db_initial.get("tabchi_banners", {}), "tabchi_antirip": db_initial.get("tabchi_antirip", True), "tabchi_last_sent": {}, "is_real_premium": False,
            "active_spams": db_initial.get("active_spams", {}),
            "anti_spam_groups": set(), "spam_tracker": {},
            "guardian": db_initial.get("guardian_config") or {
                "pv": {"delete": False, "edit": False, "ttl": False},
                "group": {"delete": False, "edit": False, "ttl": False}
            },
            "guardian_targets": set(db_initial.get("guardian_targets", [])), "message_cache": {},
            "locks": {"pv": db_initial.get("locks_pv", False), "groups": {}, "pv_exceptions": set(db_initial.get("locks_pv_exceptions", [])), "exception_names": db_initial.get("locks_pv_exception_names", {}), "pv_types": db_initial.get("locks_pv_types", {})}, "filters": {}, "force_join": {}, "auto_reply": {}, "auto_react": db_initial.get("auto_react", {}), "auto_react_status": db_initial.get("auto_react_status", False),
            "global_filter_words": set(db_initial.get("global_filter_words", [])), "filter_status": db_initial.get("filter_status", False),
            "auto_seen": db_initial.get("auto_seen", {}),
            "force_join_channels": db_initial.get("force_join_channels", []), "force_join_status": db_initial.get("force_join_status", False), "force_join_verified": set(),
            "monshi_status": db_initial.get("monshi_status", False), "monshi_text": db_initial.get("monshi_text", "سلام! در اسرع وقت پاسخ می‌دهم. 🌹"), "monshi_delay": db_initial.get("monshi_delay", 60), "monshi_cache": {}, "monshi_entities": deserialize_message_entities(db_initial.get("monshi_entities", [])),
            "text_mode": db_initial.get("text_mode", None), "text_link": "", "action_pv": db_initial.get("action_pv", None), "muted_users": {},
            "first_comment_channels": set(db_initial.get("first_comment_channels", [])), "first_comment_text": db_initial.get("first_comment_text", "اول! 🚀"), "first_comment_entities": db_initial.get("first_comment_entities", []), "first_comment_status": db_initial.get("first_comment_status", True), "last_panel_msg": db_initial.get("last_panel_msg"),
            "premium_emoji_status": db_initial.get("premium_emoji_status", False),
            "premium_emoji_map": db_initial.get("premium_emoji_map", {})
        }

    async def safe_edit(message, text, parse_mode=enums.ParseMode.DEFAULT, brand=True, quote=True, brand_newline=False):
        text = str(text)
        if text.startswith(("⏳", "🔍", "🧠 در حال")):
            try: await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
            except: pass
            return
        command_lines = re.findall(r'(?m)^\s*(?:🔸|🎨|⌨️|🔗|❌|🗑|🧹|✅)\s*`?\.[\wآ-ی‌]+', text)
        if command_lines:
            brand = False
        if brand:
            stripped = text.rstrip()
            if brand_newline:
                if stripped.endswith("| AtlasSelf"):
                    stripped = stripped[:-len("| AtlasSelf")].rstrip()
                    text = stripped + "\nAtlasSelf"
                elif not stripped.endswith("AtlasSelf"):
                    text = stripped + "\nAtlasSelf"
            elif not stripped.endswith("| AtlasSelf"):
                text = stripped + " | AtlasSelf"
        try:
            if quote:
                plain = text.replace("**", "").replace("__", "").replace("`", "")
                entity = blockquote_entity(plain)
                await message.edit_text(plain, entities=[entity], parse_mode=None, disable_web_page_preview=True)
            else:
                await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
        except Exception:
            try: await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
            except: pass

    async def locked_msg(message):
        await safe_edit(message, "🔒 **این قابلیت قفل است!**\nلطفاً برای استفاده، آن را از بخش 'مدیریت سلف من' در ربات فروشگاه فعال کنید.")

    @app.on_message(filters.me & filters.command(["ping", "پینگ"], prefixes="."))
    async def ping_cmd(client, message):
        start = time.time(); await safe_edit(message, "⏳..."); await safe_edit(message, f"🏓 **پونگ! سلف‌ربات فعال است.**\n⚡ سرعت: `{round((time.time() - start) * 1000)}ms`")



    # میانبرهای سریع به بخش‌های پنل: دستور بدون آرگومان، بخش همان قابلیت را باز می‌کند.
    PANEL_FEATURE_SHORTCUTS = {
        ".ساعت": "p_clock", ".حالت متن": "p_textmode", ".حالت_متن": "p_textmode",
        ".نگهبان": "p_guard", ".لوگو": "p_logo", ".قفل": "p_locks", ".قفل‌ها": "p_locks",
        ".اکشن": "p_action", ".منشی": "p_monshi", ".فیلترکلمات": "p_filter",
        ".پاسخ‌خودکار": "p_autoreply", ".عضویت اجباری": "p_forcejoin", ".سین": "p_readall",
        ".سین‌زن": "p_readall", ".دانلودر": "p_dl", ".ریکت": "p_react", ".اسپم": "p_spam",
        ".هوش": "p_ai", ".کیوار": "p_qr", ".پروفایل": "p_profile",
        ".ترجمه": "p_translate", ".انیمیشن": "p_anim", ".تاس": "p_cheat", ".ویس": "p_tts",
        ".اهنگ": "p_music", ".آهنگ": "p_music", ".تبچی": "p_tabchi", ".زماندار": "p_schedule",
        ".ایموجی پریمیوم": "p_premium_emoji", ".ماشین حساب": "calc_main"
    }

    @app.on_message(filters.me & filters.text, group=-2)
    async def panel_feature_shortcuts(client, message):
        raw_text = (message.text or "").strip()
        if not raw_text.startswith("."):
            return
        # ابتدا نام‌های چندکلمه‌ای را بررسی کن، سپس نام‌های تک‌کلمه‌ای.
        matched = None
        for shortcut in sorted(PANEL_FEATURE_SHORTCUTS, key=len, reverse=True):
            if raw_text == shortcut:
                matched = shortcut
                break
        if not matched:
            return
        feature_key = PANEL_FEATURE_SHORTCUTS[matched]
        try:
            results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"feature|{feature_key}")
            if not results or not results.results:
                await safe_edit(message, "❌ دریافت اطلاعات بخش با خطا مواجه شد. لطفاً دوباره تلاش کنید.")
                return
            await app.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id)
            await message.delete()
            asyncio.create_task(remember_last_inline_panel(app, uid, message.chat.id))
            raise StopPropagation
        except StopPropagation:
            raise
        except Exception as e:
            print(f"[PANEL-SHORTCUT] {matched}: {e!r}", flush=True)
            await safe_edit(message, "⚠️ بازکردن بخش موردنظر ناموفق بود.")
            raise StopPropagation

    @app.on_message(filters.me & filters.command(["پنل", "panel"], prefixes="."), group=-1)
    async def trigger_glass_panel(client, message):
        print(f"🟣 [PANEL-CMD] .پنل از {uid} دریافت شد", flush=True)
        await safe_edit(message, "⏳ در حال ارتباط با پنل شیشه‌ای امکانات...")
        try:
            results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, "panel")
            print(f"🟣 [PANEL-CMD] نتیجه از ربات پنل: {len(results.results) if results and results.results else 0} نتیجه", flush=True)
            if not results.results: return await safe_edit(message, "❌ ارتباط با ربات پنل برقرار نشد. لطفاً مجدداً امتحان کنید.")
            await app.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id)
            await message.delete()
            asyncio.create_task(remember_last_inline_panel(app, uid, message.chat.id))
        except Exception as e:
            print(f"🔴 [PANEL-CMD] خطا برای {uid}: {repr(e)}", flush=True)
            await safe_edit(message, "⚠️ خطای ارتباطی! لطفاً لحظاتی بعد دوباره امتحان کنید.")

    @app.on_message(filters.me & filters.command("انقضا", prefixes="."))
    async def expire_cmd(client, message):
        db = load_db()
        u = db.get(str(uid), {})
        mah = u.get("mah_balance", 0)
        drain = get_hourly_drain(db, str(uid))
        if drain == 0: rem = "مصرف شما صفر است (نامحدود)"
        else:
            hours = mah / drain
            days = int(hours // 24)
            r_h = int(hours % 24)
            rem = f"{days} روز و {r_h} ساعت"
        await safe_edit(message, f"🔋 وضعیت حساب: 💰 موجودی: {mah:,} میلی‌آمپر ⚡️ مصرف: {drain} در ساعت ⏱ مانده: {rem} ساعت")

    @app.on_message(filters.me & filters.command("پروفایل", prefixes="."))
    async def profile_manager_cmd(client, message):
        if not has_perm(uid, "p_profile"): return await locked_msg(message)
        parts = message.command
        if len(parts) < 2:
            return await safe_edit(message, "👤 **مدیریت پروفایل**\n\nبدون نیاز به رفتن به پروفایل، اطلاعات حسابت رو مستقیم از همین چت تغییر بده.\n\n🔸 `.پروفایل عکس` (ریپلای روی یک عکس)\n🔸 `.پروفایل اسم رضا | محمدی`\n🔸 `.پروفایل بیو [متن]`\n🔸 `.پروفایل یوزرنیم [ID]`")
        act = parts[1]
        try:
            if act == "عکس":
                if not message.reply_to_message or not message.reply_to_message.photo: return await safe_edit(message, "❌ لطفاً روی یک عکس کیوآر ریپلای کنید.")
                await safe_edit(message, "⏳ در حال تنظیم عکس پروفایل...")
                dl = await message.reply_to_message.download()
                await app.set_profile_photo(photo=dl); os.remove(dl)
                await safe_edit(message, "✅ عکس پروفایل شما با موفقیت تغییر کرد.")
            elif act == "اسم":
                full_name = " ".join(parts[2:])
                fname, lname = (full_name.split("|", 1) + [""])[:2]
                await app.update_profile(first_name=fname.strip(), last_name=lname.strip())
                USER_SETTINGS[uid]["base_first_name"] = fname.strip()
                USER_SETTINGS[uid]["base_last_name"] = lname.strip()
                await safe_edit(message, f"✅ نام شما به {fname.strip()} {lname.strip()} تغییر یافت.")
            elif act == "بیو":
                bio_text = " ".join(parts[2:])[:70]
                await app.update_profile(bio=bio_text)
                USER_SETTINGS[uid]["base_bio"] = bio_text
                await safe_edit(message, "✅ بیوگرافی جدید ثبت شد.")
            elif act == "یوزرنیم":
                if len(parts) < 3: return await safe_edit(message, "❌ لطفاً آیدی (یوزرنیم) موردنظر را وارد کنید.")
                uname = parts[2].replace("@", "")
                await safe_edit(message, "⏳ در حال تنظیم یوزرنیم...")
                try:
                    await app.set_username(uname)
                    await safe_edit(message, "✅ یوزرنیم شما با موفقیت تغییر یافت.")
                except Exception as e:
                    err_str = str(e).upper()
                    if "OCCUPIED" in err_str or "TAKEN" in err_str:
                        await safe_edit(message, "❌ این یوزرنیم قبلاً توسط شخص دیگری ثبت شده است.")
                    elif "INVALID" in err_str: await safe_edit(message, "❌ یوزرنیم واردشده نامعتبر است.")
                    else: await safe_edit(message, "❌ تنظیم یوزرنیم با خطا مواجه شد.")
        except Exception as e: await safe_edit(message, "❌ خطای سیستمی! لطفاً دوباره تلاش کنید.")

    @app.on_message(filters.me & filters.command("زماندار", prefixes="."))
    async def scheduled_msg(client, message):
        if not has_perm(uid, "p_schedule"): return await locked_msg(message)
        parts = message.text.split(maxsplit=2)
        if len(parts) < 3 or not parts[1].isdigit(): 
            return await safe_edit(message, "⏱ پیام زمان‌دار\nارسال خودکار پیام بعد از زمان مشخص:\n🔸 .زماندار [ثانیه] [متن پیام]\nمثال: .زماندار 60 سلام", brand=False, quote=False)
        secs = int(parts[1])
        text = parts[2]

        # اگه توی متن ایموجی پریمیوم واقعی پیست شده بود، entity هاش رو با آفست تنظیم‌شده نگه می‌داریم
        entities = None
        if message.entities:
            idx = message.text.find(text)
            if idx != -1:
                from pyrogram.types import MessageEntity as PyroMessageEntity
                prefix_utf16 = len(message.text[:idx].encode("utf-16-le")) // 2
                adjusted = [PyroMessageEntity(type=e.type, offset=e.offset - prefix_utf16, length=e.length, custom_emoji_id=e.custom_emoji_id)
                            for e in message.entities if e.type == enums.MessageEntityType.CUSTOM_EMOJI and e.offset >= prefix_utf16]
                if adjusted: entities = adjusted

        msg = await message.edit_text(f"✅ پیام شما ذخیره شد و `{secs}` ثانیه دیگر ارسال می‌شود.")
        await asyncio.sleep(0.5) 
        try: await msg.delete()
        except: pass
        
        await asyncio.sleep(max(secs - 0.5, 0))
        try:
            if entities: await app.send_message(message.chat.id, text, entities=entities, parse_mode=enums.ParseMode.DISABLED)
            else: await app.send_message(message.chat.id, text)
        except: pass

    @app.on_message(filters.me & filters.command("اسکرین", prefixes="."))
    async def screen_msg(client, message):
        if not has_perm(uid, "p_screen"): return await locked_msg(message)
        if not message.reply_to_message: return await safe_edit(message, "❌ لطفاً روی پیام موردنظر ریپلای کنید.")
        await safe_edit(message, "⏳ در حال ساخت اسکرین‌شات...")
        try:
            bot_id = "QuotLyBot"
            fwd = await message.reply_to_message.forward(bot_id)
            await asyncio.sleep(2)
            async for bot_msg in app.get_chat_history(bot_id, limit=3):
                if bot_msg.id > fwd.id and (bot_msg.sticker or bot_msg.photo or bot_msg.document):
                    dl = await bot_msg.download()
                    await app.send_document(message.chat.id, dl, file_name="Screenshot.webp")
                    os.remove(dl)
                    await message.delete()
                    # فقط همون دو پیام آخر (فورواردِ ما + جواب ربات) پاک می‌شن، نه کل چت با ربات
                    try: await app.delete_messages(bot_id, [fwd.id, bot_msg.id])
                    except: pass
                    return
            await safe_edit(message, "❌ دریافت اسکرین‌شات در حال حاضر امکان‌پذیر نیست.")
        except Exception as e:
            await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command(["سین مخاطبین", "سین غریبه", "سین گروه", "سین کانال", "سین ربات"], prefixes="."))
    async def read_all_cmd(client, message):
        if not has_perm(uid, "p_readall"): return await locked_msg(message)
        cmd = message.command[0]
        cat_map = {"سین مخاطبین": "contacts", "سین غریبه": "strangers", "سین گروه": "groups", "سین کانال": "channels", "سین ربات": "bots"}
        cat = cat_map.get(cmd)
        s = USER_SETTINGS[uid]
        s.setdefault("auto_seen", {})
        s["auto_seen"][cat] = True
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        db[str(uid)]["auto_seen"] = s["auto_seen"]
        save_db(db)

        await safe_edit(message, "⏳ در حال پاکسازی تیک‌های نخوانده...")
        count = await sweep_read_category(app, cat)
        await safe_edit(message, f"✅ تعداد `{count}` گفتگو خونده شد و از این به بعد پیام‌های جدید این دسته هم خودکار سین می‌خورن.")

    @app.on_message(filters.me & filters.command("کیوار", prefixes="."))
    async def qr_manager_cmd(client, message):
        if not has_perm(uid, "p_qr"): return await locked_msg(message)
        parts = message.command
        if len(parts) < 2: return await safe_edit(message, "⬛️ **مدیریت کیوآر کد**\n\nمتن، لینک یا عکسی که ریپلای کنی رو تبدیل به کیوآرکد می‌کنه؛ برعکسش هم می‌تونه از روی یه عکس کیوآرکد، محتواش رو بخونه.\n\n🔸 `.کیوار ساخت [متن یا لینک]`\n🔸 `.کیوار ساخت` (با ریپلای روی یه عکس)\n🔸 `.کیوار خواندن` (با ریپلای روی عکس کیوآرکد)")
        act = parts[1]
        if act == "ساخت":
            text = " ".join(parts[2:])
            if message.reply_to_message and message.reply_to_message.photo:
                await safe_edit(message, "⏳ آپلود عکس..."); dl = await message.reply_to_message.download()
                def ul(): return requests.post("https://uguu.se/upload.php", files={'files[]': open(dl, 'rb')}, timeout=120)
                res = await asyncio.to_thread(ul); os.remove(dl)
                if res.status_code == 200: text = res.json()['files'][0]['url']
                else: return await safe_edit(message, "❌ آپلود تصویر با خطا مواجه شد.")
            if not text: return await safe_edit(message, "❌ متنی برای ساخت کیوآر وارد نشده است.")
            await safe_edit(message, "⏳ ساخت QR Code...")
            try:
                url = f"https://api.qrserver.com/v1/create-qr-code/?size=512x512&data={urllib.parse.quote(text)}"
                res = await asyncio.to_thread(requests.get, url, timeout=10)
                fn = f"qr_{uid}.png"
                with open(fn, "wb") as f: f.write(res.content)
                await app.send_photo(message.chat.id, fn, caption="✅ QR Code ساخته شد."); await message.delete(); os.remove(fn)
            except Exception as e: await safe_edit(message, f"❌ خطا: {e}")
        elif act == "خواندن":
            if not message.reply_to_message or not message.reply_to_message.photo: return await safe_edit(message, "❌ لطفاً روی یک عکس کیوآر ریپلای کنید.")
            await safe_edit(message, "⏳ اسکن تصویر..."); dl = await message.reply_to_message.download()
            try:
                def scan(): return requests.post('http://api.qrserver.com/v1/read-qr-code/', files={'file': open(dl, 'rb')}, timeout=10).json()
                data = await asyncio.to_thread(scan); os.remove(dl); extracted = data[0]["symbol"][0]["data"]
                if extracted: await safe_edit(message, f"✅ **متن استخراج شده:**\n\n`{extracted}`")
                else: await safe_edit(message, "❌ هیچ کیوآر کدی در این تصویر پیدا نشد.")
            except Exception as e: await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command(["کانفیگ", "پروکسی"], prefixes="."))
    async def extract_vpn_proxy(client, message):
        if not has_perm(uid, "p_v2ray"): return await locked_msg(message)
        cmd = message.command[0]; is_proxy = (cmd == "پروکسی")
        await safe_edit(message, f"⏳ استخراج {'پروکسی' if is_proxy else 'کانفیگ'}..."); results, doc_files = [], []
        for ch in ["mitivpn", "vasl_bashim", "Zel2oVPN", "iproxy_Meli"]:
            try:
                async for msg in app.get_chat_history(ch, limit=20):
                    text = msg.text or msg.caption or ""
                    if is_proxy:
                        links = re.findall(r'(tg://proxy\?[^\s]+|https://t\.me/proxy\?[^\s]+)', text)
                        if links: results.extend(links)
                        if msg.entities:
                            for ent in msg.entities:
                                if ent.type == enums.MessageEntityType.TEXT_LINK and ent.url and 'proxy?' in ent.url: results.append(ent.url)
                    else:
                        clean_text = re.sub(r'(t.me/[a-zA-Z0-9_])', '', text)
                        links = re.findall(r'(vless://\S+|vmess://\S+|trojan://\S+|ss://\S+)', clean_text)
                        if links: results.extend(links)
                        if msg.document and msg.document.file_name and msg.document.file_name.endswith(('.npvt', '.ovpn', '.conf')) and len(doc_files) < 3: doc_files.append(msg)
            except: pass
        results = list(set(results))

        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}

        if is_proxy:
            db[str(uid)]["last_proxies"] = results[:10]
            save_db(db)
            if results: await safe_edit(message, "🛡 پروکسی‌های پرسرعت:\n\n" + "\n\n".join(results[:10]), brand=False, quote=False)
            else: await safe_edit(message, "❌ پروکسی جدیدی یافت نشد.", brand=False, quote=False)
        else:
            db[str(uid)]["last_configs"] = results[:7]
            save_db(db)
            final_text = "🌐 **کانفیگ‌های استخراج شده:**\n\n" + ("\n\n".join(results[:7]) if results else "یافت نشد.")
            await safe_edit(message, final_text, brand=False, quote=False)
            for doc_msg in doc_files:
                try: await doc_msg.copy(message.chat.id, caption=f"📎 {doc_msg.document.file_name}")
                except: pass
            for d_msg in doc_files[:3]:
                try: fp = await app.download_media(d_msg); await app.send_document(message.chat.id, fp, caption="✅ فایل کانفیگ اختصاصی"); os.remove(fp)
                except: pass

    @app.on_message(filters.me & filters.command("ساعت", prefixes="."))
    async def clock_cmd(client, message):
        if not has_perm(uid, "p_clock"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) < 2: return await safe_edit(message, "⏰ **تنظیمات ساعت**\nجهت استفاده راحت‌تر، کلمه `.پنل` را بفرستید و از دکمه شیشه‌ای «ساعت» اقدام کنید.")
        target = parts[1]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        
        if target == "بیو":
            action = parts[2] if len(parts) > 2 else ""
            if action == "روشن":
                if not db[str(uid)].get("bio_clock_status"):
                    try: s["base_bio"] = (await app.invoke(raw.functions.users.GetFullUser(id=await app.resolve_peer("me")))).full_user.about.rsplit(" | ", 1)[0]
                    except: s["base_bio"] = ""
                db[str(uid)]["bio_clock_status"] = True; db[str(uid)]["bio_font"] = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 1
                save_db(db)
                await safe_edit(message, "✅ نمایش ساعت روی بیو فعال شد.")
            elif action == "خاموش": 
                db[str(uid)]["bio_clock_status"] = False
                save_db(db)
                try: await app.update_profile(bio=s.get("base_bio", ""))
                except: pass
                await safe_edit(message, "❌ نمایش ساعت روی بیو غیرفعال شد.")
        elif target == "اسم":
            action = parts[2] if len(parts) > 2 else ""
            if action == "روشن":
                if not db[str(uid)].get("clock_status"):
                    try: 
                        me = await app.get_me()
                        s["base_first_name"] = (me.first_name or "User").split(" | ")[0]
                        s["base_last_name"] = (me.last_name or "").split(" | ")[0]
                    except: 
                        s["base_first_name"] = "User"
                        s["base_last_name"] = ""
                db[str(uid)]["clock_status"] = True; db[str(uid)]["font"] = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 1
                save_db(db)
                await safe_edit(message, "✅ نمایش ساعت در اسم فعال شد.")
            elif action == "خاموش": 
                db[str(uid)]["clock_status"] = False
                save_db(db)
                try: await app.update_profile(first_name=s.get("base_first_name", "User"), last_name=s.get("base_last_name", ""))
                except: pass
                await safe_edit(message, "❌ نمایش ساعت در اسم غیرفعال شد.")

    @app.on_message(filters.me & filters.command("اسپم", prefixes="."))
    async def spam_tool(client, message):
        if not has_perm(uid, "p_spam"): return await locked_msg(message)
        parts = message.command
        if len(parts) < 4:
            return await safe_edit(message, "💣 موتور اسپم\nارسال متوالی پیام با سرعت دلخواه:\n🔸 .اسپم [تعداد] [سرعت] [متن]", brand=False, quote=False)
        count_str, speed_str, spam_text = parts[1], parts[2], " ".join(parts[3:])
        if not count_str.isdigit(): return await safe_edit(message, "❌ تعداد باید به‌صورت عدد وارد شود.")
        try: delay = float(speed_str)
        except ValueError: delay = 0.1 if speed_str == "سریع" else 1.0 if speed_str == "متوسط" else 3.0 if speed_str == "آهسته" else None
        if delay is None or delay < 0: return await safe_edit(message, "❌ مقدار سرعت واردشده نامعتبر است.")

        s = USER_SETTINGS[uid]
        s.setdefault("active_spams", {})
        spam_num = str(max([int(k) for k in s["active_spams"].keys()], default=0) + 1)
        chat_title = message.chat.title or message.chat.first_name or "پیوی"
        total = int(count_str)
        chat_id = message.chat.id

        def sync_spams_db():
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["active_spams"] = s["active_spams"]
            save_db(db)

        s["active_spams"][spam_num] = {"chat_id": chat_id, "chat_title": chat_title, "text": spam_text, "total": total, "sent": 0}
        sync_spams_db()

        try: await message.delete()
        except: pass

        async def run_spam():
            for i in range(total):
                if spam_num not in s["active_spams"]: return
                try:
                    await app.send_message(chat_id, spam_text)
                    s["active_spams"][spam_num]["sent"] = i + 1
                    if (i + 1) % 5 == 0 or i == total - 1: sync_spams_db()
                    await asyncio.sleep(delay)
                except FloodWait as e: await asyncio.sleep(e.value)
                except: break
            s["active_spams"].pop(spam_num, None)
            sync_spams_db()

        asyncio.create_task(run_spam())

    @app.on_message(filters.me & filters.command("نگهبان", prefixes="."))
    async def guardian_cmd(client, message):
        if not has_perm(uid, "p_guard"): return await locked_msg(message)
        s = USER_SETTINGS[uid]
        if "guardian" not in s:
            s["guardian"] = {
                "pv": {"delete": False, "edit": False, "ttl": False},
                "group": {"delete": False, "edit": False, "ttl": False}
            }
        parts = message.command
        if len(parts) < 2: 
            return await safe_edit(message, "🛡 **نگهبان چت پیشرفته**\n\n🔸 `.نگهبان پیوی حذف روشن`\n🔸 `.نگهبان گروه ویرایش روشن`\n🔸 `.نگهبان پیوی زماندار روشن`\n🎯 `.نگهبان گروه افزودن` (فقط این گروه رو زیر نظر بگیر)\n📋 `.نگهبان لیست`")
        
        target = parts[1]
        
        if target == "لیست":
            if not s["guardian_targets"]: return await safe_edit(message, "📭 لیست خالی است؛ نگهبان روی تمام گروه‌ها فعال می‌باشد.")
            msg_str = "📋 **لیست گروه‌های تحت نظارت نگهبان:**\n"
            for t in s["guardian_targets"]: msg_str += f"🔸 `{t}`\n"
            return await safe_edit(message, msg_str)
            
        if target == "گروه" and len(parts) >= 3 and parts[2] in ["افزودن", "حذف"]:
            if parts[2] == "افزودن": s["guardian_targets"].add(message.chat.id)
            else: s["guardian_targets"].discard(message.chat.id)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["guardian_targets"] = list(s["guardian_targets"])
            save_db(db)
            if parts[2] == "افزودن": return await safe_edit(message, "✅ گروه فعلی به لیست نگهبان افزوده شد.")
            else: return await safe_edit(message, "❌ گروه فعلی از لیست نگهبان خارج شد.")
            
        if len(parts) < 4: return await safe_edit(message, "❌ فرمت دستور نادرست است.")
        
        action_type = parts[2] 
        state_bool = parts[3] == "روشن"
        
        if target == "پیوی":
            if action_type == "حذف": s["guardian"]["pv"]["delete"] = state_bool
            elif action_type == "ویرایش": s["guardian"]["pv"]["edit"] = state_bool
            elif action_type == "زماندار": s["guardian"]["pv"]["ttl"] = state_bool
        elif target == "گروه":
            if action_type == "حذف": s["guardian"]["group"]["delete"] = state_bool
            elif action_type == "ویرایش": s["guardian"]["group"]["edit"] = state_bool

        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        db[str(uid)]["guardian_config"] = s["guardian"]
        save_db(db)
            
        await safe_edit(message, f"✅ نگهبان `{target}` برای `{action_type}` به حالت **{parts[3]}** تغییر یافت.")

    @app.on_message(filters.me & filters.command("تبچی", prefixes="."))
    async def tabchi_cmd(client, message):
        if not has_perm(uid, "p_tabchi"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) >= 2 and parts[1] in ("روشن", "خاموش"):
            s["tabchi_status"] = (parts[1] == "روشن")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["tabchi_status"] = s["tabchi_status"]
            save_db(db)
            return await safe_edit(message, f"{'✅ تبچی روشن شد.' if s['tabchi_status'] else '❌ تبچی خاموش شد.'}")
        if len(parts) >= 2 and parts[1] == "ضدریپ" and len(parts) >= 3:
            s["tabchi_antirip"] = (parts[2] == "روشن")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["tabchi_antirip"] = s["tabchi_antirip"]
            save_db(db)
            return await safe_edit(message, f"{'✅ ضد ریپ روشن شد.' if s['tabchi_antirip'] else '❌ ضد ریپ خاموش شد.'}")

        banners = s.get("tabchi_banners", {})
        is_on = s.get("tabchi_status", False)
        status_line = "وضعیت: **روشن** ✅" if is_on else "وضعیت: **خاموش**"
        await safe_edit(
            message,
            "📢 **تبچی خودکار**\n\n"
            "بنرهای تبلیغاتی رو ثبت کن، بعد توی هر چتی که بخوای هر چند وقت یه‌بار خودکار ارسال بشه.\n\n"
            "🔸 `.ثبت بنر` (با ریپلای روی پیام موردنظر)\n"
            "🔸 `.تایم بنر [شماره بنر] [ثانیه]` (توی همون چتی که می‌خوای ارسال بشه بزن)\n"
            "✅ `.تبچی روشن`\n❌ `.تبچی خاموش`\n\n"
            f"📌 تعداد بنرهای ثبت‌شده: {len(banners)}\n{status_line}"
        )

    @app.on_message(filters.me & filters.command("تایم", prefixes="."))
    async def tabchi_timer_cmd(client, message):
        if not has_perm(uid, "p_tabchi"): return await locked_msg(message)
        parts = message.command
        if len(parts) < 4 or parts[1] != "بنر" or not parts[2].isdigit() or not parts[3].isdigit():
            return await safe_edit(message, "⏱ فرمت درست:\n`.تایم بنر [شماره بنر] [ثانیه]`\n\nمثال: `.تایم بنر 1 30`")
        banner_num, interval = parts[2], int(parts[3])
        if interval < 30:
            return await safe_edit(message, "❌ حداقل زمان ارسال باید ۳۰ ثانیه باشد.")
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        banners = db[str(uid)].get("tabchi_banners", {})
        if banner_num not in banners:
            return await safe_edit(message, "❌ بنری با این شماره ثبت نشده است.")
        chat_title = message.chat.title or message.chat.first_name or "پیوی"
        banners[banner_num].setdefault("targets", {})
        banners[banner_num]["targets"][str(message.chat.id)] = {"interval": interval, "title": chat_title}
        db[str(uid)]["tabchi_banners"] = banners
        save_db(db)
        USER_SETTINGS[uid]["tabchi_banners"] = banners
        await safe_edit(message, f"✅ بنر {banner_num} توی این چت هر {interval} ثانیه ارسال می‌شه.")

    @app.on_message(filters.me & filters.command("منشی", prefixes="."))
    async def monshi_cmd(client, message):
        if not has_perm(uid, "p_monshi"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) < 2:
            return await safe_edit(
                message,
                "🤖 **منشی هوشمند**\n\nوقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ زمانی که تنظیم کردی، از ارسال دوباره‌ی پیام برای همون فرد جلوگیری می‌کنه.\n\n"
                f"🔸 `.منشی متن [متن]`\n🔸 `.منشی تایم [ثانیه]`\n✅ `.منشی روشن`\n❌ `.منشی خاموش`\n\n📝 متن فعلی: {s['monshi_text']}\n⏱ تایم فعلی: {s['monshi_delay']} ثانیه"
            )
        act = parts[1]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}

        if act == "روشن":
            s["monshi_status"] = True
            db[str(uid)]["monshi_status"] = True
            save_db(db)
            await safe_edit(message, "✅ منشی هوشمند فعال شد.")
        elif act == "خاموش":
            s["monshi_status"], s["monshi_cache"] = False, {}
            db[str(uid)]["monshi_status"] = False
            save_db(db)
            await safe_edit(message, "❌ منشی هوشمند غیرفعال شد.")
        elif act == "متن" and len(parts) >= 3:
            # متن رو مستقیم از خودِ پیام می‌گیریم (نه از message.command) تا خط‌جدید/فاصله‌ها دست نخورن
            # و آفست ایموجی‌های پریمیوم دقیق بمونه.
            raw_msg = message.text or ""
            m_pref = re.match(r"^\s*\.منشی\s+متن\s+", raw_msg)
            if m_pref:
                new_text = raw_msg[m_pref.end():].rstrip()
                prefix_utf16 = utf16_len(raw_msg[:m_pref.end()])
            else:
                new_text = " ".join(parts[2:])
                idx = raw_msg.find(new_text)
                prefix_utf16 = utf16_len(raw_msg[:idx]) if idx != -1 else None
            s["monshi_text"] = new_text
            s["monshi_entities"] = None
            if message.entities and prefix_utf16 is not None:
                from pyrogram.types import MessageEntity as PyroMessageEntity
                text_len16 = utf16_len(new_text)
                adjusted = []
                for ent in message.entities:
                    off = ent.offset - prefix_utf16
                    if off < 0 or off + ent.length > text_len16:
                        continue
                    kwargs = {"type": ent.type, "offset": off, "length": ent.length}
                    if getattr(ent, "custom_emoji_id", None):
                        kwargs["custom_emoji_id"] = ent.custom_emoji_id
                    if getattr(ent, "url", None):
                        kwargs["url"] = ent.url
                    try:
                        adjusted.append(PyroMessageEntity(**kwargs))
                    except Exception:
                        continue
                if adjusted:
                    s["monshi_entities"] = adjusted
            db[str(uid)]["monshi_text"] = s["monshi_text"]
            db[str(uid)]["monshi_entities"] = serialize_message_entities(s.get("monshi_entities"))
            save_db(db)
            await safe_edit(message, "✅ متن منشی آپدیت شد.")
        elif act == "تایم" and len(parts) >= 3 and parts[2].isdigit():
            s["monshi_delay"] = int(parts[2])
            db[str(uid)]["monshi_delay"] = s["monshi_delay"]
            save_db(db)
            await safe_edit(message, "✅ تایم منشی آپدیت شد.")

    @app.on_message(filters.me & filters.command("دانلود", prefixes="."))
    async def dl_cmd(client, message):
        if not has_perm(uid, "p_dl"): return await locked_msg(message)
        link = message.command[1] if len(message.command) >= 2 else None
        if not link and message.reply_to_message and message.reply_to_message.text:
            link = message.reply_to_message.text.strip()
        if not link:
            return await safe_edit(message, "📥 **دانلودر اینستا، یوتیوب، تیک‌تاک**\n\nلینک هر ویدیویی از این سه پلتفرم رو بدی، خودش دانلود می‌کنه و تحویلت می‌ده.\n\n🔸 `.دانلود [لینک]`\n\nروی پیام حاوی لینک ریپلای کن و فقط `.دانلود` رو بزن هم کار می‌کنه.")

        if not any(x in link for x in ["tiktok", "instagram", "youtube", "youtu.be"]):
            return await safe_edit(message, "❌ لینک واردشده معتبر یا پشتیبانی‌شده نیست.")
            
        await safe_edit(message, "⏳ در حال پردازش و دریافت فایل...")
        try:
            bot_id = "HK_tictok_BOT"
            sent_msg = await app.send_message(bot_id, link)
            downloaded = False
            for _ in range(30):
                await asyncio.sleep(2)
                async for bot_msg in app.get_chat_history(bot_id, limit=3):
                    if bot_msg.id > sent_msg.id:
                        if bot_msg.media:
                            await safe_edit(message, "⬇️ دانلود تکمیل شد؛ در حال آپلود...")
                            dl_path = await bot_msg.download()
                            
                            platform = "TikTok" if "tiktok" in link else "Instagram" if "instagram" in link else "YouTube"
                            cap = f"📥 دانلود شده از {platform}"
                            
                            if bot_msg.video: await app.send_video(message.chat.id, dl_path, caption=cap)
                            elif bot_msg.photo: await app.send_photo(message.chat.id, dl_path, caption=cap)
                            elif bot_msg.document: await app.send_document(message.chat.id, dl_path, caption=cap)
                            elif bot_msg.audio: await app.send_audio(message.chat.id, dl_path, caption=cap)
                            
                            os.remove(dl_path); await message.delete()
                            try: await app.delete_history(bot_id)
                            except: pass
                            downloaded = True; break
                        elif bot_msg.text and "error" in bot_msg.text.lower():
                            await safe_edit(message, "❌ دانلود فایل با خطا مواجه شد یا لینک نادرست است.")
                            downloaded = True; break
                if downloaded: break
            if not downloaded: await safe_edit(message, "❌ سرور دانلود در حال حاضر پاسخگو نیست.")
        except Exception as e: await safe_edit(message, f"❌ خطا در دانلودر:\n`{e}`")

    @app.on_message(filters.me & filters.command("تلگرام", prefixes="."))
    async def telegram_dl_cmd(client, message):
        if not has_perm(uid, "p_dl"): return await locked_msg(message)
        link = message.command[1] if len(message.command) >= 2 else None
        if not link and message.reply_to_message and message.reply_to_message.text:
            link = message.reply_to_message.text.strip()
        if not link:
            return await safe_edit(
                message,
                "📥 **دانلودر تلگرام**\n\n"
                "لینک هر پیام (عکس/ویدیو/فایل) از گروه یا کانالی که خودت توشی رو بده؛ حتی اگه فوروارد/دانلود بسته باشه، برات دانلود و تحویل می‌ده.\n\n"
                "🔸 `.تلگرام [لینک]`\n\nروی پیام حاوی لینک ریپلای کن و فقط `.تلگرام` رو بزن هم کار می‌کنه."
            )
        m = re.match(r'https?://t\.me/(c/)?([\w\d_]+)/(\d+)', link)
        if not m:
            return await safe_edit(message, "❌ لینک تلگرام واردشده معتبر نیست.")
        is_private, chat_part, msg_id = m.group(1), m.group(2), int(m.group(3))
        chat_ref = int(f"-100{chat_part}") if is_private else chat_part

        await safe_edit(message, "⏳ در حال دانلود...")
        try:
            src_msg = await app.get_messages(chat_ref, msg_id)
            if not src_msg or not src_msg.media:
                return await safe_edit(message, "❌ پیام موردنظر یافت نشد یا حاوی رسانه نیست.")
            dl_path = await src_msg.download()
            cap = "📥 دانلود شده از تلگرام"
            if src_msg.video: await app.send_video(message.chat.id, dl_path, caption=cap)
            elif src_msg.photo: await app.send_photo(message.chat.id, dl_path, caption=cap)
            elif src_msg.document: await app.send_document(message.chat.id, dl_path, caption=cap)
            elif src_msg.audio: await app.send_audio(message.chat.id, dl_path, caption=cap)
            else:
                os.remove(dl_path)
                return await safe_edit(message, "❌ فرمت این فایل پشتیبانی نمی‌شود.")
            os.remove(dl_path)
            await message.delete()
        except Exception as e:
            await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command("هوش", prefixes="."))
    async def ai_cmd(client, message):
        if not has_perm(uid, "p_ai"): return await locked_msg(message)
        query = " ".join(message.command[1:])
        if not query: return await safe_edit(message, "🧠 **هوش مصنوعی**\n\nهر سوالی داری بپرس، جواب می‌ده.\n\n🔸 `.هوش [سوال]`")
        await safe_edit(message, "🧠 **در حال تفکر...**")
        try:
            identity_note = "اگه در مورد نام، هویت یا اینکه چه هوش مصنوعی‌ای هستی پرسیدن، بگو اسمت «Atlas Self» هست. حالا به این پیام پاسخ بده: "
            url = f"https://text.pollinations.ai/prompt/{urllib.parse.quote(identity_note + query)}"
            res = await asyncio.to_thread(requests.get, url, headers={'User-Agent': 'Mozilla'}, timeout=20)
            if res.status_code == 200: await safe_edit(message, f"🤖 **پاسخ:**\n\n{res.text}")
            else: await safe_edit(message, "❌ سرور هوش مصنوعی در دسترس نیست.")
        except: await safe_edit(message, "❌ خطا در دریافت پاسخ از هوش مصنوعی.")

    @app.on_message(filters.me & filters.command("ایدی", prefixes="."))
    async def get_target_id_cmd(client, message):
        if not message.reply_to_message: return await safe_edit(message, "🆔 **اطلاعات حساب**\n\nاطلاعات کامل هر کسی رو (نام، یوزرنیم، آیدی عددی) بهت می‌ده.\n\n🔸 `.ایدی` (با ریپلای روی پیام همون فرد)")
        target = message.reply_to_message.from_user
        info_text = f"👤 **نام:** {target.first_name}\n🌐 **یوزرنیم:** @{target.username}\n🆔 **آیدی:** `{target.id}`\n🔗 **لینک:** [کلیک کنید](tg://user?id={target.id})"
        try:
            if target.photo:
                dl = await app.download_media(target.photo.big_file_id)
                info_caption = (
                    f"👤 نام: {target.first_name}\n"
                    f"🌐 یوزرنیم: @{target.username or 'ندارد'}\n"
                    f"🆔 آیدی: {target.id}\n"
                    f"🔗 لینک: tg://user?id={target.id} | AtlasSelf"
                )
                info_entity = blockquote_entity(info_caption)
                await app.send_photo(message.chat.id, dl, caption=info_caption,
                                     caption_entities=[info_entity], parse_mode=None)
                await message.delete(); os.remove(dl)
            else: await safe_edit(message, info_text)
        except: await safe_edit(message, info_text)

    GAME_CONFIG = {
        "تاس": {"emoji": "🎲", "needs_value": True, "max_val": 6},
        "دارت": {"emoji": "🎯", "target": 6},
        "بسکتبال": {"emoji": "🏀", "target": 5},
        "فوتبال": {"emoji": "⚽", "target": 5},
        "بولینگ": {"emoji": "🎳", "target": 6},
        "کازینو": {"emoji": "🎰", "target": 64},
    }

    @app.on_message(filters.me & filters.command(["تاس", "دارت", "بسکتبال", "فوتبال", "بولینگ", "کازینو"], prefixes="."))
    async def cheat_dice_cmd(client, message):
        if not has_perm(uid, "p_cheat"): return await locked_msg(message)
        parts = message.command
        game = parts[0]
        cfg = GAME_CONFIG[game]
        if cfg.get("needs_value"):
            if len(parts) < 2 or not parts[1].isdigit() or not (1 <= int(parts[1]) <= cfg["max_val"]):
                return await safe_edit(message, "🎲 **تقلب در بازی‌ها**\n\nهمون بار اول نتیجه‌ی دلخواهت رو میاره.\n\n🔸 `.تاس [1 تا 6]`\n🔸 `.فوتبال` `.بسکتبال` `.بولینگ` `.دارت` `.کازینو` (بدون عدد؛ خودش برنده می‌شه)")
            target_val = int(parts[1])
        else:
            target_val = cfg["target"]
        emoji = cfg["emoji"]
        try: await message.delete()
        except: pass
        attempts = 0
        while attempts < 30:
            try:
                msg = await app.send_dice(message.chat.id, emoji=emoji)
                if msg.dice.value == target_val: break
                await msg.delete(); await asyncio.sleep(0.5); attempts += 1
            except FloodWait as e: await asyncio.sleep(e.value)
            except: break

    @app.on_message(filters.me & filters.command(["ارز", "تتر", "بیتکوین", "اتریوم", "دوج", "ترون", "سولانا", "شیبا", "کاردانو", "ریپل", "تون", "نات‌کوین", "پپ", "لایت‌کوین", "بیت‌کوین‌کش", "طلا", "دلار", "بایننس‌کوین", "پولکادات", "چین‌لینک", "استلار", "مونرو", "اتریوم‌کلاسیک", "فایل‌کوین", "اپتوس", "آربیتروم", "اپتیمیزم", "آوالانچ", "نئو", "وی‌چین", "الگورند", "کازماس", "تزوس", "آیوتا", "زدکش", "دش", "ایاس", "کوانتوم", "ویوز", "زیلیکا", "انجین‌کوین", "دیسنترالند", "سندباکس", "اپیکوین", "چیلیز", "گالا", "فلوکی", "بونک", "وردکوین", "رندر", "هدرا"], prefixes="."))
    async def crypto_price(client, message):
        if not has_perm(uid, "p_crypto"): return await locked_msg(message)
        cmd = message.command[0]
        await safe_edit(message, "⏳ در حال دریافت قیمت‌ها...")
        try:
            def _fetch_prices():
                res = requests.get("https://api.wallex.ir/v1/markets", headers={'User-Agent': 'Mozilla'}, timeout=10)
                gold_p, dollar_p = fetch_gold_dollar_toman()
                return res.json()['result']['symbols'], gold_p, dollar_p
            data, gold_price, dollar_price = await asyncio.to_thread(_fetch_prices)
            
            coins = {
                "تتر": ("USDT", "💵"), "بیتکوین": ("BTC", "🪙"), "اتریوم": ("ETH", "💎"),
                "ترون": ("TRX", "🔴"), "دوج": ("DOGE", "🐕"), "سولانا": ("SOL", "🌞"),
                "شیبا": ("SHIB", "🐶"), "کاردانو": ("ADA", "💠"), "ریپل": ("XRP", "🌊"),
                "تون": ("TON", "💎"), "نات‌کوین": ("NOT", "🪙"), "پپ": ("PEPE", "🐸"),
                "لایت‌کوین": ("LTC", "🪙"), "بیت‌کوین‌کش": ("BCH", "💵"), "طلا": ("XAU", "🪙"),
                "بایننس‌کوین": ("BNB", "🟡"), "پولکادات": ("DOT", "⚫"), "چین‌لینک": ("LINK", "🔗"),
                "استلار": ("XLM", "✨"), "مونرو": ("XMR", "🔒"), "اتریوم‌کلاسیک": ("ETC", "💎"),
                "فایل‌کوین": ("FIL", "📁"), "اپتوس": ("APT", "🅰️"), "آربیتروم": ("ARB", "🔵"),
                "اپتیمیزم": ("OP", "🔴"), "آوالانچ": ("AVAX", "🔺"), "نئو": ("NEO", "🟢"),
                "وی‌چین": ("VET", "⛓"), "الگورند": ("ALGO", "⚪"), "کازماس": ("ATOM", "⚛️"),
                "تزوس": ("XTZ", "🔷"), "آیوتا": ("IOTA", "🔗"), "زدکش": ("ZEC", "🛡"),
                "دش": ("DASH", "💨"), "ایاس": ("EOS", "⬛"), "کوانتوم": ("QTUM", "🟣"),
                "ویوز": ("WAVES", "🌊"), "زیلیکا": ("ZIL", "🔶"), "انجین‌کوین": ("ENJ", "🎮"),
                "دیسنترالند": ("MANA", "🏝"), "سندباکس": ("SAND", "🏖"), "اپیکوین": ("APE", "🐵"),
                "چیلیز": ("CHZ", "⚽"), "گالا": ("GALA", "🎪"), "فلوکی": ("FLOKI", "🐕‍🦺"),
                "بونک": ("BONK", "🐕"), "وردکوین": ("WLD", "🌐"), "رندر": ("RENDER", "🖥"),
                "هدرا": ("HBAR", "♦️"),
            }
            
            if cmd == "ارز":
                out = "💰 **قیمت لحظه‌ای طلا، دلار و بیش از ۵۰ ارز:**\n(برای قیمت تکی، نام ارز رو به‌عنوان دستور بفرست، مثال: `.دلار` `.طلا` `.تون`)\n\n"
                if gold_price:
                    out += f"🪙 **طلا (گرم ۱۸ عیار):** `{gold_price:,.0f}` تومان\n"
                if dollar_price:
                    out += f"💵 **دلار:** `{dollar_price:,.0f}` تومان\n"
                if gold_price or dollar_price:
                    out += "\n"
                for c_name, (sym, emoji) in coins.items():
                    if c_name == "طلا":
                        continue
                    try:
                        p = float(data[f'{sym}TMN']['stats']['lastPrice'])
                        out += f"{emoji} **{c_name}:** `{p:,.0f}` تومان\n"
                    except: pass
                await safe_edit(message, out, brand_newline=True)
            elif cmd == "دلار":
                if dollar_price:
                    await safe_edit(message, f"💵 **قیمت لحظه‌ای دلار:**\n`{dollar_price:,.0f}` تومان", brand_newline=True)
                else:
                    await safe_edit(message, "❌ اطلاعات قیمت دلار در حال حاضر در دسترس نیست.", brand_newline=True)
            elif cmd == "طلا":
                if gold_price:
                    await safe_edit(message, f"🪙 **قیمت لحظه‌ای طلا (گرم ۱۸ عیار):**\n`{gold_price:,.0f}` تومان", brand_newline=True)
                else:
                    try:
                        p = float(data['XAUTMN']['stats']['lastPrice'])
                        await safe_edit(message, f"🪙 **قیمت لحظه‌ای طلا:**\n`{p:,.0f}` تومان", brand_newline=True)
                    except:
                        await safe_edit(message, "❌ اطلاعات قیمت طلا در حال حاضر در دسترس نیست.", brand_newline=True)
            else:
                if cmd in coins:
                    sym, emoji = coins[cmd]
                    try:
                        p = float(data[f'{sym}TMN']['stats']['lastPrice'])
                        await safe_edit(message, f"{emoji} **قیمت لحظه‌ای {cmd}:**\n`{p:,.0f}` تومان", brand_newline=True)
                    except: await safe_edit(message, "❌ اطلاعات قیمت در حال حاضر در دسترس نیست.", brand_newline=True)
        except: await safe_edit(message, "❌ خطا در دریافت قیمت‌ها. لطفاً دوباره تلاش کنید.", brand_newline=True)

    @app.on_message(filters.me & filters.command("ترجمه", prefixes="."))
    async def translate_text(client, message):
        if not has_perm(uid, "p_translate"): return await locked_msg(message)
        if not message.reply_to_message or not message.reply_to_message.text:
            return await safe_edit(message, "🌍 **مترجم آنلاین**\n\nروی هر پیامی ریپلای کنی، متنش رو به هر زبونی که بخوای ترجمه می‌کنه.\n\n🔸 `.ترجمه [زبان]` (با ریپلای)\n\nمثال: `.ترجمه انگلیسی`")

        t_lang = message.command[1] if len(message.command) > 1 else "fa"
        t_lang = LANG_MAP.get(t_lang, t_lang)

        if len(t_lang) > 5:
            return await safe_edit(message, "❌ زبان واردشده شناسایی نشد.")

        await safe_edit(message, "⏳ در حال ترجمه...")
        try:
            tr = await translator.translate(message.reply_to_message.text, targetlang=t_lang)
            await safe_edit(message, f"🌍 **ترجمه ({t_lang}):**\n\n`{tr.text}`")
        except: await safe_edit(message, "❌ ترجمه متن با خطا مواجه شد.")

    @app.on_message(filters.me & filters.command("ویس", prefixes="."))
    async def tts_voice(client, message):
        if not has_perm(uid, "p_tts"): return await locked_msg(message)
        if len(message.command) < 2: return await safe_edit(message, "🎤 **متن به ویس**\n\nهر متنی بنویسی رو به یه ویس با صدای طبیعی تبدیل می‌کنه و توی همین چت می‌فرسته.\n\n🔸 `.ویس [متن]`")
        await safe_edit(message, "⏳ در حال تبدیل...")
        vf = f"voice_{uid}.mp3"
        try:
            text = " ".join(message.command[1:])
            await edge_tts.Communicate(text, "fa-IR-FaridNeural").save(vf)
            await app.send_voice(message.chat.id, voice=vf, reply_to_message_id=message.reply_to_message_id)
            try: await message.delete()
            except: pass
        except Exception as e:
            print(f"[DEBUG] خطا در متن به ویس: {repr(e)}", flush=True)
            await safe_edit(message, "❌ تبدیل متن به ویس انجام نشد.")
        finally:
            if os.path.exists(vf):
                try: os.remove(vf)
                except: pass

    @app.on_message(filters.me & filters.command("لینک", prefixes="."))
    async def file_to_link_cmd(client, message):
        if not has_perm(uid, "p_dl"): return await locked_msg(message)
        if not message.reply_to_message or not message.reply_to_message.media: return await safe_edit(message, "🔗 ریپلای کنید و بنویسید `.لینک`")
        await safe_edit(message, "⏳ در حال ساخت لینک...")
        try:
            fp = await message.reply_to_message.download()
            def ul(): return requests.post("https://uguu.se/upload.php", files={'files[]': open(fp, 'rb')}, timeout=120)
            res = await asyncio.to_thread(ul); os.remove(fp)
            if res.status_code == 200: await safe_edit(message, f"✅ **لینک مستقیم:**\n\n📥 `{res.json()['files'][0]['url']}`")
            else: await safe_edit(message, "❌ ساخت لینک مستقیم با خطا مواجه شد.")
        except Exception as e: await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command("لوگو", prefixes="."))
    async def make_logo_cmd(client, message):
        if not has_perm(uid, "p_logo"): return await locked_msg(message)
        parts = message.command[1:]
        if len(parts) < 2 or not parts[-1].isdigit() or int(parts[-1]) not in LOGO_TEMPLATES:
            models_list = "\n".join(f"`{k}` — {v['name']}" for k, v in LOGO_TEMPLATES.items())
            return await safe_edit(message, f"🎨 **لوگو اختصاصی**\n\n🔸 `.لوگو [متن] [شماره مدل]`\n\n**مدل‌ها:**\n{models_list}")
        model_num = int(parts[-1])
        text = " ".join(parts[:-1])
        tpl = LOGO_TEMPLATES[model_num]
        await safe_edit(message, "⏳ طراحی لوگو...")
        try:
            url = f"https://placehold.co/800x400/{tpl['bg']}/{tpl['fg']}.png?text={urllib.parse.quote(text)}&font={tpl['font']}"
            res = await asyncio.to_thread(requests.get, url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
            fn = f"logo_{uid}.png"
            with open(fn, "wb") as f: f.write(res.content)
            await app.send_photo(message.chat.id, fn, reply_to_message_id=message.reply_to_message_id if message.reply_to_message else None)
            await message.delete(); os.remove(fn)
        except: await safe_edit(message, "❌ ساخت لوگو با خطا مواجه شد.")

    @app.on_message(filters.me & filters.command("اهنگ", prefixes="."))
    async def search_music(client, message):
        if not has_perm(uid, "p_music"): return await locked_msg(message)
        parts = message.command
        if len(parts) < 2:
            return await safe_edit(message, "🎵 **جستجوی موسیقی**\n\nاسم آهنگ یا خواننده رو بنویس؛ پیدا می‌کنه و خودِ آهنگ رو توی همین چت می‌فرسته.\n\n🔸 `.اهنگ [اسم]`\n\nمثال: `.اهنگ شادمهر عقیلی`")
        query = " ".join(parts[1:])
        await safe_edit(message, "🔍 در حال سرچ...")

        def _download_audio():
            import yt_dlp
            out_prefix = f"music_{uid}_{int(time.time())}"
            opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "outtmpl": f"{out_prefix}.%(ext)s",
                "noplaylist": True, "quiet": True, "no_warnings": True,
                "socket_timeout": 20, "max_filesize": 50 * 1024 * 1024,
            }
            for search_prefix in ("ytsearch1:", "scsearch1:"):
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(search_prefix + query, download=True)
                        if info and "entries" in info:
                            info = info["entries"][0] if info["entries"] else None
                        if not info: continue
                        path = ydl.prepare_filename(info)
                        if os.path.exists(path):
                            return path, info.get("title"), (info.get("artist") or info.get("uploader")), info.get("duration")
                except Exception as e:
                    print(f"[DEBUG] سرچ آهنگ با {search_prefix} شکست خورد: {repr(e)}", flush=True)
            return None, None, None, None

        path = None
        try:
            path, title, performer, duration = await asyncio.to_thread(_download_audio)
            if not path:
                return await safe_edit(message, "❌ اهنگ موردنظر یافت نشد.")
            await app.send_audio(
                message.chat.id, path, title=title, performer=performer, duration=int(duration) if duration else 0,
                caption=f"🎵 {title}" if title else None,
                reply_to_message_id=message.reply_to_message_id if message.reply_to_message else None
            )
            await message.delete()
        except Exception as e:
            print(f"[DEBUG] خطا در ارسال آهنگ: {repr(e)}", flush=True)
            await safe_edit(message, "❌ اهنگ موردنظر یافت نشد.")
        finally:
            if path and os.path.exists(path):
                try: os.remove(path)
                except: pass

    @app.on_message(filters.me & filters.command("قلب", prefixes="."))
    async def anim_cmd(client, message):
        if not has_perm(uid, "p_anim"): return await locked_msg(message)
        for h in ["❤️", "🧡", "💛", "💚", "💙", "💜", "🤎", "🖤", "🤍", "💖"]:
            try: await message.edit_text(h); await asyncio.sleep(0.3)
            except: pass

    @app.on_message(filters.me & filters.command("تگ", prefixes=".") & filters.group)
    async def tag_all_members(client, message):
        if not has_perm(uid, "p_tag"): return await locked_msg(message)
        cid, parts = message.chat.id, message.command
        admins_only = len(parts) >= 2 and parts[1] == "ادمین"
        text_parts = parts[2:] if admins_only else parts[1:]
        txt = " ".join(text_parts)
        reply_to = message.reply_to_message.id if message.reply_to_message else None

        try: await message.delete()
        except: pass
        try:
            batch = []
            kwargs = {"reply_to_message_id": reply_to} if reply_to else {}
            header = f"🔊 **{txt}**\n\n" if txt else ""
            source = app.get_chat_members(cid, filter=enums.ChatMembersFilter.ADMINISTRATORS) if admins_only else app.get_chat_members(cid)
            async for m in source:
                if m.user and not m.user.is_bot and not m.user.is_deleted:
                    batch.append(f"[{m.user.first_name}](tg://user?id={m.user.id})")
                    if len(batch) == 5:
                        await app.send_message(cid, header + " ".join(batch), **kwargs); batch = []; await asyncio.sleep(1.5)
            if batch: await app.send_message(cid, header + " ".join(batch), **kwargs)
        except: pass

    @app.on_message(filters.me & filters.command("حذف", prefixes="."))
    async def purge_msgs(client, message):
        if len(message.command) >= 2 and message.command[1] == "ریکت":
            if not has_perm(uid, "p_react"): return await locked_msg(message)
            if not message.reply_to_message or not message.reply_to_message.from_user:
                return await safe_edit(message, "❌ لطفاً روی پیام کاربر موردنظر ریپلای کنید.")
            target_id = str(message.reply_to_message.from_user.id)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            react_map = db[str(uid)].get("auto_react", {})
            if target_id in react_map:
                react_map.pop(target_id, None)
                db[str(uid)]["auto_react"] = react_map
                save_db(db)
                USER_SETTINGS[uid]["auto_react"] = react_map
                return await safe_edit(message, "🗑 ریکت خودکار این کاربر حذف شد.")
            return await safe_edit(message, "❌ این کاربر در لیست ریکت‌های فعال نبود.")

        if len(message.command) >= 3 and message.command[1] == "فیلتر":
            if not has_perm(uid, "p_filter"): return await locked_msg(message)
            word = " ".join(message.command[2:]).strip().lower()
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            words = set(db[str(uid)].get("global_filter_words", []))
            if word in words:
                words.discard(word)
                db[str(uid)]["global_filter_words"] = list(words)
                save_db(db)
                USER_SETTINGS[uid]["global_filter_words"] = words
                return await safe_edit(message, f"🗑 کلمه‌ی «{word}» از فیلتر حذف شد.")
            return await safe_edit(message, "❌ این کلمه در لیست فیلتر وجود نداشت.")

        if len(message.command) >= 3 and message.command[1] == "اجباری":
            if not has_perm(uid, "p_forcejoin"): return await locked_msg(message)
            target = " ".join(message.command[2:]).strip()
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            channels = db[str(uid)].get("force_join_channels", [])
            new_channels = [c for c in channels if c.get("label") != target and c.get("link") != target]
            if len(new_channels) == len(channels):
                return await safe_edit(message, "❌ این مورد در لیست عضویت اجباری ثبت نشده است.")
            db[str(uid)]["force_join_channels"] = new_channels
            save_db(db)
            USER_SETTINGS[uid]["force_join_channels"] = new_channels
            return await safe_edit(message, f"🗑 «{target}» از لیست عضویت اجباری حذف شد.")

        if len(message.command) >= 2 and message.command[1] == "استثنا":
            if not has_perm(uid, "p_locks"): return await locked_msg(message)
            s = USER_SETTINGS[uid]["locks"]
            names = s.setdefault("exception_names", {})
            target = " ".join(message.command[2:]).strip().replace("@", "") if len(message.command) >= 3 else ""
            reply_user = message.reply_to_message.from_user if message.reply_to_message and message.reply_to_message.from_user else None
            if not target and not reply_user:
                return await safe_edit(message, "🗑 **حذف استثنا**\n\n🔸 `.حذف استثنا [نام یا یوزرنیم یا آیدی]`\nیا روی پیام همون فرد ریپلای کن و `.حذف استثنا` بزن.")

            resolved = None
            if reply_user:
                resolved = reply_user.id
            else:
                for e in list(s["pv_exceptions"]):
                    if str(e) == target or (target.isdigit() and str(e) == str(int(target))):
                        resolved = e
                        break
                if resolved is None:
                    for eid, name in list(names.items()):
                        if str(name).strip() == target or str(name).replace(" ", "") == target.replace(" ", ""):
                            for e in list(s["pv_exceptions"]):
                                if str(e) == str(eid):
                                    resolved = e
                                    break
                            if resolved is not None:
                                break
                if resolved is None:
                    try:
                        chat = await app.get_chat(int(target) if target.isdigit() else target)
                        resolved = chat.id
                    except Exception:
                        resolved = int(target) if target.isdigit() else None

            in_list = resolved in s["pv_exceptions"] or str(resolved) in {str(x) for x in s["pv_exceptions"]}
            if resolved is None or not in_list:
                return await safe_edit(message, "❌ این فرد در لیست استثنا نیست.")
            shown = names.get(str(resolved)) or person_display_name(reply_user) or target or str(resolved)
            s["pv_exceptions"] = {e for e in s["pv_exceptions"] if str(e) != str(resolved)}
            names.pop(str(resolved), None)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["locks_pv_exceptions"] = list(s["pv_exceptions"])
            db[str(uid)]["locks_pv_exception_names"] = names
            save_db(db)
            return await safe_edit(message, f"🗑 `{shown}` از لیست استثنا حذف شد.")

        if len(message.command) >= 2 and message.command[1] == "ایموجی":
            if not has_perm(uid, "p_premium_emoji"): return await locked_msg(message)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            emap = db[str(uid)].get("premium_emoji_map", {}) or {}
            ids = set()
            for src in (message, message.reply_to_message):
                if src and src.entities:
                    for ent in src.entities:
                        if is_custom_emoji_entity(ent) and ent.custom_emoji_id:
                            ids.add(str(ent.custom_emoji_id))
            target = " ".join(message.command[2:]).strip() if len(message.command) >= 3 else ""
            if not target and not ids:
                return await safe_edit(message, "🗑 **حذف ایموجی**\n\n🔸 `.حذف ایموجی [ایموجی عادی یا پریمیوم]`")

            new_map, removed = {}, []
            for trg, info in emap.items():
                drop = False
                if target and (trg == target or str(info.get("fallback") or "") == target):
                    drop = True
                if str(info.get("id") or "") in ids:
                    drop = True
                if drop:
                    removed.append(trg)
                else:
                    new_map[trg] = info
            if not removed:
                return await safe_edit(message, "❌ این ایموجی در لیست ثبت‌شده نبود.")
            db[str(uid)]["premium_emoji_map"] = new_map
            if not new_map:
                db[str(uid)]["premium_emoji_status"] = False
            save_db(db)
            USER_SETTINGS[uid]["premium_emoji_map"] = new_map
            if not new_map:
                USER_SETTINGS[uid]["premium_emoji_status"] = False
            return await safe_edit(message, f"🗑 {len(removed)} ایموجی از لیست حذف شد.")

        if len(message.command) >= 3 and message.command[1] == "اسپم":
            if not has_perm(uid, "p_spam"): return await locked_msg(message)
            spam_num = message.command[2]
            s = USER_SETTINGS[uid]
            if spam_num in s.get("active_spams", {}):
                s["active_spams"].pop(spam_num, None)
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                db[str(uid)]["active_spams"] = s["active_spams"]
                save_db(db)
                return await safe_edit(message, f"🛑 اسپم شماره {spam_num} متوقف شد.")
            return await safe_edit(message, "❌ اسپم فعالی با این شماره در حال اجرا نیست.")

        if not has_perm(uid, "p_purge"): return await locked_msg(message)
        if len(message.command) < 2 or not message.command[1].isdigit(): return await safe_edit(message, "🧹 **حذف پیام‌ها**\n\n🔸 `.حذف 50`")
        count, deleted = int(message.command[1]), 0
        try: await message.delete()
        except: pass
        async for msg in app.get_chat_history(message.chat.id, limit=count):
            if msg.from_user and msg.from_user.id == message.from_user.id:
                try: await msg.delete(); deleted += 1
                except: pass
        result_text = f"✅ {deleted} پیام شما پاک شد. | AtlasSelf"
        result_entity = blockquote_entity(result_text)
        r = await app.send_message(message.chat.id, result_text, entities=[result_entity], parse_mode=enums.ParseMode.DISABLED)
        await asyncio.sleep(3)
        try: await r.delete()
        except: pass

    @app.on_message(filters.me & filters.command("قفل", prefixes="."))
    async def locks_cmd(client, message):
        if not has_perm(uid, "p_locks"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]["locks"]
        if len(parts) < 2: return await safe_edit(message, "🔐 **قفل‌های امنیتی**\n\n🔸 `.قفل پیوی روشن/خاموش` (پیوی رو کاملاً می‌بنده؛ پیام هرکسی جز افراد استثنا فوراً پاک میشه)\n🔸 `.قفل پیوی یوزرنیم روشن` (فقط پیام‌های حاوی یوزرنیم پاک میشه)\n🔸 `.افزودن استثنا [یوزرنیم یا آیدی عددی]`\n🔸 `.حذف استثنا [نام یا یوزرنیم یا آیدی]`\n🔸 `.قفل [لینک/عکس/فوروارد/یوزرنیم/ویدیو] روشن/خاموش` (مخصوص گروه)")
        if parts[1] == "پیوی":
            if len(parts) == 3:
                s["pv"] = (parts[2] == "روشن")
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                db[str(uid)]["locks_pv"] = s["pv"]
                save_db(db)
                return await safe_edit(message, f"{'✅ قفل پیوی فعال شد. از این به بعد فقط افراد استثنا می‌تونن بهت پیام بدن.' if s['pv'] else '❌ قفل پیوی غیرفعال شد.'}")
            elif len(parts) == 4:
                lock_type, state = parts[2], parts[3]
                s.setdefault("pv_types", {})
                s["pv_types"][lock_type] = (state == "روشن")
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                db[str(uid)]["locks_pv_types"] = s["pv_types"]
                save_db(db)
                return await safe_edit(message, f"{'✅' if state == 'روشن' else '❌'} قفل {lock_type} پیوی {'فعال' if state == 'روشن' else 'غیرفعال'} شد.")
        else:
            tid, tlock, state = message.chat.id, parts[1], parts[2] if len(parts) > 2 else ""
            if tid not in s["groups"]: s["groups"][tid] = set()
            if state == "روشن": s["groups"][tid].add(tlock); await safe_edit(message, f"✅ قفل {tlock} فعال شد.")
            elif state == "خاموش": s["groups"][tid].discard(tlock); await safe_edit(message, f"❌ قفل {tlock} خاموش شد.")

    @app.on_message(filters.me & filters.command("افزودن", prefixes="."))
    async def add_lock_exception_cmd(client, message):
        parts = message.command

        if len(parts) >= 4 and parts[1] == "اجباری":
            if not has_perm(uid, "p_forcejoin"): return await locked_msg(message)
            link = parts[2]
            label = " ".join(parts[3:])
            s = USER_SETTINGS[uid]
            s.setdefault("force_join_channels", [])
            s["force_join_channels"].append({"link": link, "label": label})
            s["force_join_status"] = True
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["force_join_channels"] = s["force_join_channels"]
            db[str(uid)]["force_join_status"] = True
            save_db(db)
            return await safe_edit(message, f"✅ «{label}» به لیست عضویت اجباری اضافه شد.")

        if not has_perm(uid, "p_locks"): return await locked_msg(message)
        if len(parts) < 3 or parts[1] != "استثنا":
            return await safe_edit(
                message,
                "🔓 **افزودن**\n\n"
                "🔸 `.افزودن استثنا [یوزرنیم یا آیدی عددی]` (استثنای قفل پیوی)\n"
                "🔸 `.افزودن اجباری [لینک] [اسم دکمه]` (عضویت اجباری پیوی)"
            )
        target = parts[2].replace("@", "")
        s = USER_SETTINGS[uid]["locks"]
        shown_name = target
        try:
            chat = await app.get_chat(target if not target.isdigit() else int(target))
            resolved = chat.id
            shown_name = person_display_name(chat) or (f"@{chat.username}" if getattr(chat, "username", None) else target)
        except Exception:
            resolved = int(target) if target.isdigit() else target
        s["pv_exceptions"].add(resolved)
        names = s.setdefault("exception_names", {})
        names[str(resolved)] = shown_name
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        db[str(uid)]["locks_pv_exceptions"] = list(s["pv_exceptions"])
        db[str(uid)]["locks_pv_exception_names"] = names
        save_db(db)
        await safe_edit(message, f"✅ `{shown_name}` به لیست استثناهای قفل پیوی اضافه شد.")

    @app.on_message(filters.me & filters.command("فیلتر", prefixes="."))
    async def filter_cmd(client, message):
        if not has_perm(uid, "p_filter"): return await locked_msg(message)
        s = USER_SETTINGS[uid]
        parts = message.text.split(maxsplit=2)

        if len(parts) >= 2 and parts[1].strip() in ("روشن", "خاموش"):
            s["filter_status"] = (parts[1].strip() == "روشن")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["filter_status"] = s["filter_status"]
            save_db(db)
            return await safe_edit(message, f"{'✅ فیلتر کلمات روشن شد.' if s['filter_status'] else '❌ فیلتر کلمات خاموش شد.'}")

        if len(parts) < 3 or parts[1] != "کلمه":
            count = len(s["global_filter_words"])
            return await safe_edit(
                message,
                f"🚫 **فیلتر کلمات**\n\nهر کلمه‌ای که فیلتر کنی، توی هر گروه و پیویی که دسترسی داری، وقتی کسی بفرستدش خودکار پاک می‌شه.\n\n"
                f"🔸 `.فیلتر کلمه [کلمه]`\n🗑 `.حذف فیلتر [کلمه]`\n🗑 پاک‌کردن همه‌ی کلمات از دکمه «حذف لیست» در پنل\n✅ `.فیلتر روشن`\n❌ `.فیلتر خاموش`\n\n📌 تعداد ثبت‌شده: {count}"
            )
        word = parts[2].strip().lower()
        if not word: return
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        words = set(db[str(uid)].get("global_filter_words", []))
        words.add(word)
        db[str(uid)]["global_filter_words"] = list(words)
        db[str(uid)]["filter_status"] = True
        save_db(db)
        s["global_filter_words"] = words
        s["filter_status"] = True
        await safe_edit(message, f"✅ کلمه‌ی «{word}» به فیلتر اضافه شد. از این به بعد هرجا کسی این کلمه رو بفرسته، پیامش پاک می‌شه.")

    @app.on_message(filters.me & filters.command("اجباری", prefixes="."))
    async def forcejoin_cmd(client, message):
        if not has_perm(uid, "p_forcejoin"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) >= 2 and parts[1] in ("روشن", "خاموش"):
            s["force_join_status"] = (parts[1] == "روشن")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["force_join_status"] = s["force_join_status"]
            save_db(db)
            return await safe_edit(message, f"{'✅ عضویت اجباری روشن شد.' if s['force_join_status'] else '❌ عضویت اجباری خاموش شد.'}")
        count = len(s.get("force_join_channels", []))
        await safe_edit(
            message,
            "🛑 **عضویت اجباری پیوی**\n\nتا وقتی کسی توی این لیست عضو نشه، پیام‌هاش توی پیویت خودکار پاک می‌شن و به‌جاش یه پیام با دکمه‌ی عضویت و بررسی براش می‌ره.\n\n"
            f"🔸 `.افزودن اجباری [لینک] [اسم دکمه]`\n🗑 `.حذف اجباری [اسم یا لینک]`\n✅ `.اجباری روشن`\n❌ `.اجباری خاموش`\n\n📌 تعداد ثبت‌شده: {count}"
        )

    @app.on_message(filters.me & filters.command("انتی", prefixes="."))
    async def anti_spam_cmd(client, message):
        if not has_perm(uid, "p_locks"): return await locked_msg(message)
        cid, parts, s = message.chat.id, message.command, USER_SETTINGS[uid]
        if len(parts) < 3 or parts[1] != "اسپم": return await safe_edit(message, "🛡 **آنتی اسپم**\n\n🔸 `.انتی اسپم روشن/خاموش`")
        if parts[2] == "روشن": s["anti_spam_groups"].add(cid); await safe_edit(message, "✅ آنتی اسپم فعال شد.")
        elif parts[2] == "خاموش": s["anti_spam_groups"].discard(cid); await safe_edit(message, "❌ آنتی اسپم خاموش شد.")

    @app.on_message(filters.me & filters.command(["سکوت", "ازادی"], prefixes="."))
    async def mute_user_cmd(client, message):
        if not has_perm(uid, "p_mute"): return await locked_msg(message)
        if not message.reply_to_message or not message.reply_to_message.from_user:
            return await safe_edit(
                message,
                "🔇 **سکوت**\n\nروی پیام یه نفر ریپلای کن؛ پیام‌های بعدیش توی همین چت خودکار پاک می‌شن.\n\n"
                "🔸 `.سکوت` (سکوت‌دادن)\n🔸 `.ازادی` (برداشتن سکوت)"
            )
        cid, tid = message.chat.id, message.reply_to_message.from_user.id
        s = USER_SETTINGS[uid]["muted_users"]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        muted_db = db[str(uid)].get("muted_users", {})

        if message.command[0] == "سکوت":
            if cid not in s: s[cid] = {}
            chat_title = message.chat.title or "پیوی"
            try: chat_link = await app.export_chat_invite_link(cid) if message.chat.type != enums.ChatType.PRIVATE else f"tg://user?id={cid}"
            except: chat_link = f"tg://user?id={cid}" if message.chat.type == enums.ChatType.PRIVATE else ""
            info = {"user_name": message.reply_to_message.from_user.first_name or "", "chat_title": chat_title, "chat_link": chat_link}
            s[cid][tid] = info
            muted_db.setdefault(str(cid), {})[str(tid)] = info
            db[str(uid)]["muted_users"] = muted_db
            save_db(db)
            await safe_edit(message, "🔇 **به حالت سکوت درآمد!**")
        else:
            if cid in s: s[cid].pop(tid, None)
            if str(cid) in muted_db: muted_db[str(cid)].pop(str(tid), None)
            db[str(uid)]["muted_users"] = muted_db
            save_db(db)
            await safe_edit(message, "✅ **آزاد شد.**")

    @app.on_message(filters.me & filters.command("پاسخ", prefixes="."))
    async def autoreply_cmd(client, message):
        if not has_perm(uid, "p_autoreply"): return await locked_msg(message)
        content, s = message.text.split(maxsplit=1)[1] if len(message.text.split(maxsplit=1)) > 1 else "", USER_SETTINGS[uid]["auto_reply"]
        parts = content.split()
        if len(parts) < 2: return await safe_edit(message, "💬 **پاسخ خودکار**\n\n🔸 `.پاسخ افزودن سلام - علیک`\n🔸 `.پاسخ حذف سلام`")
        tid, act, payload = message.chat.id, parts[0], content.split(maxsplit=1)[1] if len(content.split(maxsplit=1)) > 1 else ""
        if tid not in s: s[tid] = {}
        if act == "افزودن" and "-" in payload:
            t, r = payload.split("-", 1)
            if t.strip() and r.strip(): s[tid][t.strip().lower()] = r.strip(); await safe_edit(message, f"✅ ثبت شد.")
        elif act == "حذف": s[tid].pop(payload.strip().lower(), None); await safe_edit(message, "❌ پاسخ خودکار حذف گردید.")

    @app.on_message(filters.me & filters.command("ریکت", prefixes="."))
    async def autoreact_cmd(client, message):
        if not has_perm(uid, "p_react"): return await locked_msg(message)
        s = USER_SETTINGS[uid]
        parts = message.text.split(maxsplit=1)

        if len(parts) >= 2 and parts[1].strip() in ("روشن", "خاموش"):
            s["auto_react_status"] = (parts[1].strip() == "روشن")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["auto_react_status"] = s["auto_react_status"]
            save_db(db)
            return await safe_edit(message, f"{'✅ ریکت خودکار روشن شد.' if s['auto_react_status'] else '❌ ریکت خودکار خاموش شد.'}")

        if len(parts) < 2:
            count = len(s["auto_react"])
            return await safe_edit(
                message,
                f"😍 **ریکت خودکار**\n\nروی پیام یه نفر ریپلای کن و ریکتش رو تنظیم کن. از اون به بعد، هرجا (پیوی یا گروه) پیامی ازون آدم ببینی، خودکار همون ریکت رو می‌زنی.\n\n🔸 `.ریکت 🤣` (یا با ایموجی پریمیوم پیست‌شده)\n🗑 `.حذف ریکت`\n🗑 پاک‌کردن همه‌ی ریکت‌ها از دکمه «حذف لیست» در پنل\n✅ `.ریکت روشن`\n❌ `.ریکت خاموش`\n\n📌 تعداد ثبت‌شده: {count}"
            )

        if not message.reply_to_message or not message.reply_to_message.from_user:
            return await safe_edit(message, "❌ لطفاً روی پیام کاربر موردنظر ریپلای کنید.")

        target = message.reply_to_message.from_user
        custom_id = None
        for ent in (message.entities or []):
            if ent.type == enums.MessageEntityType.CUSTOM_EMOJI:
                custom_id = ent.custom_emoji_id
                break

        reaction_value = custom_id if custom_id else parts[1].strip()

        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        react_map = db[str(uid)].get("auto_react", {})
        react_map[str(target.id)] = {"value": reaction_value, "name": target.first_name or "", "username": target.username or ""}
        db[str(uid)]["auto_react"] = react_map
        db[str(uid)]["auto_react_status"] = True
        save_db(db)
        s["auto_react"] = react_map
        s["auto_react_status"] = True

        await safe_edit(message, f"✅ از این به بعد روی پیام‌های **{target.first_name}** (پیوی و گروه) خودکار ریکت می‌زنی.")

    @app.on_message(filters.me & filters.command("اکشن", prefixes="."))
    async def action_cmd(client, message):
        if not has_perm(uid, "p_action"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) < 2:
            types_list = "، ".join(ACTION_MAP.keys())
            return await safe_edit(message, f"🎭 **اکشن فیک پیوی**\n\nهر وقت کسی توی پیوی برات پیام بفرسته، بجاش وانمود میشه که داری {types_list} می‌کنی.\n\n🔸 `.اکشن تایپ`\n🔸 `.اکشن ویدیو`\n❌ `.اکشن خاموش`\n\nانواع: {types_list}")
        m = parts[1]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        if m == "خاموش":
            s["action_pv"] = None
            db[str(uid)]["action_pv"] = None
            save_db(db)
            return await safe_edit(message, "❌ اکشن فیک خاموش شد.")
        if m not in ACTION_MAP: return await safe_edit(message, "❌ حالت واردشده معتبر نیست.")
        s["action_pv"] = m
        db[str(uid)]["action_pv"] = m
        save_db(db)
        await safe_edit(message, f"✅ اکشن فیک روی «{m}» تنظیم شد. از این به بعد هر کی توی پیویت پیام بده، این اکشن رو می‌بینه.")

    @app.on_message(filters.me & filters.command("حالت", prefixes="."))
    async def text_mode_cmd(client, message):
        if not has_perm(uid, "p_textmode"): return await locked_msg(message)
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) < 2: return await safe_edit(message, "✨ **حالت متن**\n\n🎨 `.حالت بولد`\n🎨 `.حالت کج`\n🎨 `.حالت مونو`\n🎨 `.حالت خط‌خورده`\n🎨 `.حالت زیرخط`\n🎨 `.حالت اسپویلر`\n🎨 `.حالت نقل‌قول`\n⌨️ `.حالت تدریجی` (حرف به حرف نمایش داده میشه)\n🔗 `.حالت لینکدار [لینک]`\n❌ `.حالت خاموش`")
        m = parts[1]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        if m in ["بولد", "کج", "مونو", "خط‌خورده", "زیرخط", "اسپویلر", "نقل‌قول", "تدریجی"]:
            s["text_mode"] = m
            db[str(uid)]["text_mode"] = m
            save_db(db)
            await safe_edit(message, f"✅ حالت {m} تنظیم شد.")
        elif m == "لینکدار":
            if len(parts) < 3: return await safe_edit(message, "❌ لطفاً لینک موردنظر را وارد کنید.")
            s["text_mode"] = "link"; s["text_link"] = parts[2]
            db[str(uid)]["text_mode"] = "link"
            db[str(uid)]["text_link"] = parts[2]
            save_db(db)
            await safe_edit(message, f"✅ حالت لینکدار تنظیم شد.")
        elif m == "خاموش":
            s["text_mode"] = None
            db[str(uid)]["text_mode"] = None
            save_db(db)
            await safe_edit(message, "❌ استایل متن غیرفعال شد.")

    @app.on_message(filters.me & filters.command(["کامنت", "متن"], prefixes="."))
    async def first_comment_cmd(client, message):
        if not has_perm(uid, "p_comment"): return await locked_msg(message)
        parts, s = list(message.command), USER_SETTINGS[uid]
        if parts[0] == "متن":
            if len(parts) < 3 or parts[1] != "کامنت":
                return await safe_edit(message, "📝 **کامنت اول**\n\n🔸 `.متن کامنت (متن)`\n🔸 `.کامنت افزودن @channel`\n🔸 `.کامنت حذف @channel`")
            parts = ["کامنت", "متن"] + parts[2:]
        if len(parts) < 3: return await safe_edit(message, "📝 **کامنت اول**\n\nهر پستی که توی کانال‌های لیستت منتشر بشه، خودکار اولین کامنت رو زیرش می‌ذاره.\n\n🔸 `.متن کامنت (متن)`\n🔸 `.کامنت افزودن @channel`\n🔸 `.کامنت حذف @channel`")
        act, target = parts[1], parts[2].replace("@", "")

        def persist_comment_settings():
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["first_comment_channels"] = list(s["first_comment_channels"])
            db[str(uid)]["first_comment_text"] = s["first_comment_text"]
            db[str(uid)]["first_comment_entities"] = s.get("first_comment_entities", [])
            save_db(db)

        if act == "افزودن": s["first_comment_channels"].add(target); persist_comment_settings(); await safe_edit(message, f"✅ کانال جدید با موفقیت اضافه شد.")
        elif act == "حذف": s["first_comment_channels"].discard(target); persist_comment_settings(); await safe_edit(message, "❌ کانال موردنظر از لیست حذف گردید.")
        elif act == "متن":
            new_text = " ".join(parts[2:])
            # ایموجی پریمیوم واقعیِ پیست‌شده توی متن، با آفست تنظیم‌شده ذخیره می‌شه
            ents = []
            if message.entities:
                idx = message.text.find(new_text)
                if idx != -1:
                    prefix = len(message.text[:idx].encode("utf-16-le")) // 2
                    ents = [{"offset": e.offset - prefix, "length": e.length, "custom_emoji_id": e.custom_emoji_id}
                            for e in message.entities if e.type == enums.MessageEntityType.CUSTOM_EMOJI and e.offset >= prefix]
            s["first_comment_text"] = new_text
            s["first_comment_entities"] = ents
            persist_comment_settings()
            await safe_edit(message, "✅ متن کامنت اول به روزرسانی شد.")

    @app.on_message(~filters.me, group=0)
    async def master_incoming_processor(client, message):
        try:
            cid, mtype, sender, s = message.chat.id, message.chat.type, message.from_user.id if message.from_user else None, USER_SETTINGS[uid]

            if has_perm(uid, "p_readall") and s.get("auto_seen"):
                aseen = s["auto_seen"]
                should_seen = False
                if mtype == enums.ChatType.PRIVATE and message.from_user and not message.from_user.is_bot:
                    if message.from_user.is_contact and aseen.get("contacts"): should_seen = True
                    elif not message.from_user.is_contact and aseen.get("strangers"): should_seen = True
                elif mtype == enums.ChatType.PRIVATE and message.from_user and message.from_user.is_bot and aseen.get("bots"): should_seen = True
                elif mtype in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP] and aseen.get("groups"): should_seen = True
                elif mtype == enums.ChatType.CHANNEL and aseen.get("channels"): should_seen = True
                if should_seen:
                    try: await app.read_chat_history(cid)
                    except: pass

            if (has_perm(uid, "p_forcejoin") and mtype == enums.ChatType.PRIVATE and sender
                    and s.get("force_join_status") and s.get("force_join_channels")):
                not_joined = await user_missing_force_join(app, sender, s.get("force_join_channels"))
                if not_joined:
                    try: await message.delete()
                    except: pass
                    try:
                        labels = "|".join(f"{c['label']}::{c['link']}" for c in s["force_join_channels"])
                        results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"fj_gate|{sender}|{uid}|{labels}")
                        if results.results:
                            await app.send_inline_bot_result(cid, results.query_id, results.results[0].id)
                    except: pass
                    return

            if has_perm(uid, "p_mute") and cid in s["muted_users"] and sender in s["muted_users"][cid]:
                try: return await message.delete()
                except: pass
            if has_perm(uid, "p_locks"):
                if cid in s["anti_spam_groups"] and sender:
                    now = time.time(); u_spam = s["spam_tracker"].setdefault(cid, {}).setdefault(sender, [])
                    u_spam.append(now); u_spam = [t for t in u_spam if now - t < 5]; s["spam_tracker"][cid][sender] = u_spam
                    if len(u_spam) >= 5:
                        try: return await message.delete()
                        except: pass
                if mtype == enums.ChatType.PRIVATE and s["locks"]["pv"] and sender not in s["locks"]["pv_exceptions"]:
                    try: return await message.delete()
                    except: pass
                if mtype == enums.ChatType.PRIVATE and sender not in s["locks"]["pv_exceptions"]:
                    pv_types = s["locks"].get("pv_types", {})
                    should_delete = False
                    if pv_types.get("یوزرنیم") and message.entities and any(e.type == enums.MessageEntityType.MENTION for e in message.entities): should_delete = True
                    if pv_types.get("لینک") and message.entities and any(e.type == enums.MessageEntityType.URL for e in message.entities): should_delete = True
                    if pv_types.get("هایدلینک") and message.entities and any(e.type == enums.MessageEntityType.TEXT_LINK for e in message.entities): should_delete = True
                    if pv_types.get("عکس") and message.photo: should_delete = True
                    if pv_types.get("ریپلای") and message.reply_to_message: should_delete = True
                    if pv_types.get("گیف") and message.animation: should_delete = True
                    if pv_types.get("استیکر") and message.sticker: should_delete = True
                    if pv_types.get("فوروارد") and message.forward_date: should_delete = True
                    if should_delete:
                        try: return await message.delete()
                        except: pass
            if has_perm(uid, "p_react") and s.get("auto_react_status") and sender and str(sender) in s["auto_react"]:
                try:
                    react_info = s["auto_react"][str(sender)]
                    await app.send_reaction(cid, message.id, react_info["value"] if isinstance(react_info, dict) else react_info)
                except: pass
            targets = [cid]
            if has_perm(uid, "p_forcejoin"):
                for t in targets:
                    if t in s["force_join"] and sender:
                        try: 
                            chat_id = s["force_join"][t]
                            if not str(chat_id).startswith("-100") and not str(chat_id).startswith("@"): chat_id = f"-100{chat_id}"
                            member = await app.get_chat_member(chat_id, sender)
                            if member.status in [enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED, enums.ChatMemberStatus.RESTRICTED]: raise Exception
                        except:
                            try:
                                await message.delete()
                                results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"fjoin_warn")
                                warn = await app.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id)
                                await asyncio.sleep(5); await warn.delete(); return
                            except: pass
                            break 
            if has_perm(uid, "p_locks"):
                for t in targets:
                    if t in s["locks"]["groups"]:
                        al, sd = s["locks"]["groups"][t], False
                        if "لینک" in al and message.entities and any(e.type in [enums.MessageEntityType.URL, enums.MessageEntityType.TEXT_LINK] for e in message.entities): sd = True
                        if "یوزرنیم" in al and message.entities and any(e.type == enums.MessageEntityType.MENTION for e in message.entities): sd = True
                        if "ریپلای" in al and message.reply_to_message: sd = True
                        if "فوروارد" in al and message.forward_date: sd = True
                        if "عکس" in al and message.photo: sd = True
                        if "ویدیو" in al and message.video: sd = True
                        if sd:
                            try: return await message.delete()
                            except: pass
            if getattr(message, "text", None):
                tl = message.text.lower()
                if has_perm(uid, "p_filter") and s.get("filter_status") and s.get("global_filter_words"):
                    if any(bw in tl for bw in s["global_filter_words"]):
                        try: return await message.delete()
                        except: pass
                if has_perm(uid, "p_autoreply"):
                    for t in targets:
                        if t in s["auto_reply"] and tl in s["auto_reply"][t]:
                            try: await message.reply_text(s["auto_reply"][t][tl])
                            except: pass
        except Exception as e: print(f"Incoming Error: {e}")

    @app.on_message(filters.channel & ~filters.me, group=-1)
    async def auto_commenter(client, message):
        if not has_perm(uid, "p_comment"): return
        s = USER_SETTINGS[uid]
        try:
            _comment_db = load_db()
            _comment_enabled = bool(_comment_db.get(str(uid), {}).get("first_comment_status", True))
        except Exception:
            _comment_enabled = True
        if _comment_enabled and (message.chat.username in s["first_comment_channels"] or str(message.chat.id) in s["first_comment_channels"]):
            try:
                await asyncio.sleep(2)
                m = await app.get_discussion_message(message.chat.id, message.id)
                ents = s.get("first_comment_entities")
                if ents:
                    from pyrogram.types import MessageEntity as PyroMessageEntity
                    entities = [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=e["offset"], length=e["length"], custom_emoji_id=int(e["custom_emoji_id"])) for e in ents]
                    await m.reply_text(s["first_comment_text"], entities=entities, parse_mode=enums.ParseMode.DISABLED)
                else:
                    await m.reply_text(s["first_comment_text"])
            except Exception as e:
                print(f"[DEBUG] خطا در کامنت اول: {repr(e)}", flush=True)

    @app.on_message(~filters.me, group=2)
    async def action_trigger(client, message):
        if not has_perm(uid, "p_action"): return
        s = USER_SETTINGS[uid]
        try:
            if message.chat.type == enums.ChatType.PRIVATE and s["action_pv"]: await app.send_chat_action(message.chat.id, ACTION_MAP[s["action_pv"]])
        except: pass

    @app.on_message(filters.private & ~filters.me, group=3)
    async def monshi_responder(client, message):
        if not has_perm(uid, "p_monshi"): return
        if not getattr(message, "text", None) and not getattr(message, "photo", None) and not getattr(message, "voice", None) and not getattr(message, "video", None) and not getattr(message, "document", None) and not getattr(message, "audio", None) and not getattr(message, "animation", None) and not getattr(message, "sticker", None):
            return
        s = USER_SETTINGS[uid]
        if not s["monshi_status"] or (message.from_user and message.from_user.is_bot): return
        cid = message.chat.id
        if time.time() - s["monshi_cache"].get(cid, 0) >= s["monshi_delay"]:
            try:
                text = s.get("monshi_text") or ""
                ents = s.get("monshi_entities") or []
                emap = s.get("premium_emoji_map") or {} if s.get("premium_emoji_status") else {}
                text, mapped_ents = apply_premium_map_and_keep(text, emap, ents)
                if mapped_ents:
                    ents = mapped_ents
                has_ce = any(is_custom_emoji_entity(e) or getattr(e, "custom_emoji_id", None) for e in ents)
                sent = False
                if has_ce and not s.get("is_real_premium", False):
                    try:
                        ent_str = "~".join(f"{e.offset},{e.length},{e.custom_emoji_id}" for e in ents if getattr(e, "custom_emoji_id", None))
                        results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"raw_ent|{ent_str}|{text}")
                        if results.results:
                            await app.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=message.id)
                            sent = True
                    except Exception as e:
                        print(f"[DEBUG] منشی از طریق ربات ارسال نشد: {repr(e)}", flush=True)
                if not sent:
                    if ents:
                        await message.reply_text(text, entities=ents, parse_mode=enums.ParseMode.DISABLED)
                    else:
                        await message.reply_text(text)
                s["monshi_cache"][cid] = time.time()
            except: pass

    @app.on_message(~filters.me, group=4)
    async def guardian_cacher_and_ttl(client, message):
        if not has_perm(uid, "p_guard"): return
        if message.from_user and message.from_user.is_bot: return
        s = USER_SETTINGS[uid]
        if "guardian" not in s: return
        s["message_cache"][message.id] = message
        if len(s["message_cache"]) > 500: s["message_cache"].pop(next(iter(s["message_cache"])))
        if message.chat.type == enums.ChatType.PRIVATE and s["guardian"]["pv"]["ttl"]:
            is_ttl = False
            for m_type in ["photo", "video", "voice", "video_note"]:
                if getattr(message, m_type, None) and getattr(getattr(message, m_type), "ttl_seconds", None): is_ttl = True; break
            if is_ttl:
                try:
                    dl = await message.download()
                    await app.send_document("me", dl, caption=f"🔥 **زمان‌دار ذخیره شد!**\n👤 از: `{message.from_user.first_name}`")
                    os.remove(dl)
                except: pass

    def get_media_fingerprint(m):
        for mt in ["photo", "video", "voice", "document", "animation", "video_note", "sticker"]:
            obj = getattr(m, mt, None)
            if obj: return getattr(obj, "file_unique_id", None)
        return None

    def build_msg_link(chat, message_id):
        if getattr(chat, "username", None):
            return f"https://t.me/{chat.username}/{message_id}"
        cid = str(chat.id)
        if cid.startswith("-100"):
            return f"https://t.me/c/{cid[4:]}/{message_id}"
        return None

    @app.on_edited_message(~filters.me)
    async def anti_edit(client, message):
        if not has_perm(uid, "p_guard"): return
        s = USER_SETTINGS[uid]
        if "guardian" not in s: return
        if s["guardian_targets"] and message.chat.id not in s["guardian_targets"]: return
        
        chat_type = message.chat.type
        is_pv = chat_type == enums.ChatType.PRIVATE
        if is_pv and message.from_user and message.from_user.is_bot: return
        
        old = s["message_cache"].get(message.id)
        is_group = chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]
        
        if not is_pv and not is_group: return
        
        guard_conf = s["guardian"]
        if is_pv and not guard_conf["pv"]["edit"]: return
        if is_group and not guard_conf["group"]["edit"]: return

        # ⚠️ وقتی یکی روی پیام ریکت میزنه، تلگرام همون آپدیت "edited_message" رو میفرسته
        # (نه یه ایونت جدا برای ریکت). اگه متن و مدیا هیچ‌کدوم عوض نشده، یعنی این فقط ریکته، ویرایش واقعی نیست.
        if old:
            old_text, new_text = (old.text or old.caption), (message.text or message.caption)
            if old_text == new_text and get_media_fingerprint(old) == get_media_fingerprint(message):
                s["message_cache"][message.id] = message
                return

        link = build_msg_link(message.chat, message.id) if is_group else None
        sender_name = (message.from_user.first_name if message.from_user else None) or "ناشناس"
        segs = [
            ("✏️ ",), ("ویرایش شد!", "bold"), ("\n👤 ",), (sender_name, "code"),
            ("\n❌ ",), ("اصلی:", "bold"), ("\n",), (old.text if old and old.text else "[مدیا]", None, old.entities if old and old.text else None),
            ("\n✅ ",), ("جدید:", "bold"), ("\n",), (message.text or "[حذف]", None, message.entities if message.text else None),
        ]
        if link: segs += [("\n\n🔗 ",), ("مشاهده پیام در گروه", ("link", link))]
        try:
            text_out, ents_out = compose_with_entities(segs)
            try: await app.send_message("me", text_out, entities=ents_out, parse_mode=enums.ParseMode.DISABLED)
            except Exception as e:
                print(f"[DEBUG] نوتیف ویرایش با entity ارسال نشد، ارسال ساده: {repr(e)}", flush=True)
                await app.send_message("me", text_out, parse_mode=enums.ParseMode.DISABLED)
        except Exception as e:
            print(f"[DEBUG] خطا در نوتیف ویرایش: {repr(e)}", flush=True)
        s["message_cache"][message.id] = message

    @app.on_deleted_messages()
    async def anti_delete(client, messages):
        if not has_perm(uid, "p_guard"): return
        s = USER_SETTINGS[uid]
        if "guardian" not in s: return
        for msg in messages:
            if msg.id in s["message_cache"]:
                c = s["message_cache"][msg.id]
                if s["guardian_targets"] and c.chat.id not in s["guardian_targets"]: continue
                
                chat_type = c.chat.type
                is_pv = chat_type == enums.ChatType.PRIVATE
                if is_pv and c.from_user and c.from_user.is_bot: continue 
                
                is_group = chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]
                
                if not is_pv and not is_group: continue
                
                guard_conf = s["guardian"]
                if is_pv and not guard_conf["pv"]["delete"]: continue
                if is_group and not guard_conf["group"]["delete"]: continue

                link_part = ""
                if is_group:
                    link = build_msg_link(c.chat, msg.id)
                    if link: link_part = f"\n\n🔗 [مشاهده در گروه]({link})"

                info = f"🗑 **حذف شد!**\n👤 `{c.from_user.first_name if c.from_user else 'ناشناس'}`{link_part}"
                try:
                    if get_media_fingerprint(c):
                        await c.copy("me", caption=info)
                    else:
                        del_name = (c.from_user.first_name if c.from_user else None) or "ناشناس"
                        segs = [("🗑 ",), ("حذف شد!", "bold"), ("\n👤 ",), (del_name, "code")]
                        if is_group and link: segs += [("\n\n🔗 ",), ("مشاهده در گروه", ("link", link))]
                        segs += [("\n💬 ",), ("متن:", "bold"), ("\n",), (c.text or "[بدون متن]", None, c.entities if c.text else None)]
                        text_out, ents_out = compose_with_entities(segs)
                        try: await app.send_message("me", text_out, entities=ents_out, parse_mode=enums.ParseMode.DISABLED)
                        except Exception as e:
                            print(f"[DEBUG] نوتیف حذف با entity ارسال نشد، ارسال ساده: {repr(e)}", flush=True)
                            await app.send_message("me", text_out, parse_mode=enums.ParseMode.DISABLED)
                except Exception as e:
                    print(f"[DEBUG] خطا در نوتیف حذف: {repr(e)}", flush=True)

    # --- 🔵 ثبت ایموجی پریمیوم: آیدی خودکار از پیام ریپلای‌شده استخراج میشه ---
    @app.on_message(filters.me & filters.command(["ثبت"], prefixes="."))
    async def premium_emoji_register(client, message):
        text = message.text or ""
        parts0 = text.split()

        if len(parts0) >= 2 and parts0[1] == "بنر":
            if not has_perm(uid, "p_tabchi"): return await locked_msg(message)
            if not message.reply_to_message:
                return await safe_edit(message, "❌ باید روی پیامی که می‌خوای به‌عنوان بنر ثبت کنی ریپلای کنی.")
            src = message.reply_to_message
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            banners = db[str(uid)].get("tabchi_banners", {})
            new_num = str(len(banners) + 1)

            banner = {"text": src.text or src.caption or "", "entities": None, "mode": "کپی", "targets": {}, "is_group": False}

            if src.entities:
                custom_ents = [e for e in src.entities if e.type == enums.MessageEntityType.CUSTOM_EMOJI]
                if custom_ents:
                    banner["entities"] = [{"offset": e.offset, "length": e.length, "custom_emoji_id": e.custom_emoji_id} for e in custom_ents]

            try:
                if src.media_group_id:
                    group_msgs = await app.get_media_group(src.chat.id, src.id)
                    group_items = []
                    for m in group_msgs:
                        for mt in ["photo", "video", "document", "animation", "audio"]:
                            obj = getattr(m, mt, None)
                            if obj:
                                group_items.append({"type": mt, "file_id": obj.file_id, "caption": m.caption or ""})
                                break
                    banner["is_group"] = True
                    banner["group_items"] = group_items
                    saved_msgs = await app.forward_messages("me", src.chat.id, [m.id for m in group_msgs])
                    if not isinstance(saved_msgs, list): saved_msgs = [saved_msgs]
                    banner["source_chat_id"] = "me"
                    banner["saved_msg_ids"] = [m.id for m in saved_msgs]
                else:
                    media_type, file_id = None, None
                    for mt in ["photo", "video", "document", "animation", "audio", "voice", "video_note", "sticker"]:
                        obj = getattr(src, mt, None)
                        if obj: media_type, file_id = mt, obj.file_id; break
                    banner["media_type"] = media_type
                    banner["file_id"] = file_id
                    saved = await src.copy("me")
                    banner["source_chat_id"] = "me"
                    banner["source_msg_id"] = saved.id
            except Exception as e:
                print(f"[DEBUG] خطا در سیو بنر توی Saved Messages: {e}", flush=True)
                banner["media_type"], banner["file_id"] = None, None
                banner["source_chat_id"], banner["source_msg_id"] = src.chat.id, src.id

            banners[new_num] = banner
            db[str(uid)]["tabchi_banners"] = banners
            save_db(db)
            USER_SETTINGS[uid]["tabchi_banners"] = banners
            return await safe_edit(message, f"✅ بنر شماره {new_num} ثبت شد.")

        text = message.text or ""

        if "پاکسازی" in text or "حذف" in text:
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["premium_emoji_map"] = {}
            db[str(uid)]["premium_emoji_status"] = False
            save_db(db)
            USER_SETTINGS[uid]["premium_emoji_map"] = {}
            USER_SETTINGS[uid]["premium_emoji_status"] = False
            return await safe_edit(message, "🧹 تمام ایموجی‌های پریمیوم ثبت‌شده پاک شدند.")

        parts = text.split()
        if len(parts) >= 3 and parts[1] == "ایموجی":
            normal_word = parts[-1]

            # آیدی رو خودکار از entity های خودِ همین پیام (اگه پیست شده باشه) یا پیام ریپلای‌شده پیدا می‌کنیم
            custom_id = None
            if message.entities:
                for ent in message.entities:
                    if ent.type == enums.MessageEntityType.CUSTOM_EMOJI:
                        custom_id = ent.custom_emoji_id
                        break
            if not custom_id and message.reply_to_message and message.reply_to_message.entities:
                for ent in message.reply_to_message.entities:
                    if ent.type == enums.MessageEntityType.CUSTOM_EMOJI:
                        custom_id = ent.custom_emoji_id
                        break

            if not custom_id:
                return await safe_edit(
                    message,
                    "❌ **ایموجی پریمیوم واقعی پیدا نشد!**\n\n"
                    "ایموجی هدف باید یه ایموجی پریمیوم *واقعی* باشه (پیست‌شده، نه تایپ‌شده) — یا می‌تونی روی پیامی که توشه ریپلای کنی.\n\n"
                    "مثال:\n`.ثبت ایموجی (ایموجی پریمیوم) (ایموجی ساده)`"
                )

            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            emap = db[str(uid)].get("premium_emoji_map", {})

            if normal_word not in emap and len(emap) >= 10000:
                return await safe_edit(message, "❌ حداکثر ۱۰۰۰۰ جفت ایموجی قابل ثبته. اول با `.ثبت ایموجی پاکسازی` پاکشون کن.")

            # فالبک واقعی (شکل خودِ ایموجی پریمیوم) رو می‌گیریم تا پیش‌نمایش‌ها درست رندر بشن
            fallback_char = normal_word
            try:
                stickers = await client.get_custom_emoji_stickers(custom_emoji_ids=[custom_id])
                if stickers and getattr(stickers[0], "emoji", None):
                    fallback_char = stickers[0].emoji
            except Exception:
                pass

            emap[normal_word] = {"id": custom_id, "fallback": fallback_char}

            db[str(uid)]["premium_emoji_map"] = emap
            db[str(uid)]["premium_emoji_status"] = True
            save_db(db)

            USER_SETTINGS[uid]["premium_emoji_map"] = emap
            USER_SETTINGS[uid]["premium_emoji_status"] = True

            # تاییدیه از طریق همون مکانیزم اثبات‌شده (via + ادیت مستقیم بات) که خودِ ایموجی پریمیوم رو نشون میده
            try:
                results = await client.get_inline_bot_results(HELPER_BOT_USERNAME, f"confirm_reg|{custom_id}|{normal_word}|{fallback_char}|{len(emap)}")
                if results.results:
                    reply_id = message.reply_to_message_id if message.reply_to_message else None
                    await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=reply_id)
                    await message.delete()
                    return
            except Exception:
                pass

            await safe_edit(message, f"✨ **ثبت شد!**\nاما ارتباط با ربات اینلاین برای نمایش پریمیوم برقرار نشد.\n📌 فعال: {len(emap)}")
        else:
            await safe_edit(
                message,
                "❌ فرمت دستور اشتباهه. مثال صحیح:\n"
                "`.ثبت ایموجی (ایموجی پریمیوم) (ایموجی ساده)`\n\n"
                "(ایموجی پریمیوم باید پیست‌شده باشه، نه تایپ‌شده — یا می‌تونی به‌جاش روی یه پیام حاوی ایموجی پریمیوم ریپلای کنی)\n\n"
                "برای حذف یکی:\n`.حذف ایموجی (ایموجی عادی یا پریمیوم)`\n"
                "برای پاکسازی همه:\n`.ثبت ایموجی پاکسازی`"
            )

    # --- 🔵 ایموجی پریمیوم روی کپشن مدیا (عکس/ویدیو/...): فقط برای اکانتی که پرمیوم واقعی داره، مستقیم از خودِ اکانت ---
    # (مسیر رله‌ی ربات فقط پیام متنی می‌سازه و مدیای اصلی رو از بین می‌بره، پس برای اکانت بدون پرمیوم قابل‌انجام نیست)
    @app.on_message(filters.me & filters.caption, group=1)
    async def caption_premium_emoji(client, message):
        s = USER_SETTINGS[uid]
        emap = s.get("premium_emoji_map") or {}
        if not (s.get("premium_emoji_status") and emap and s.get("is_real_premium", False)): return
        raw = message.caption or ""
        if not raw: return

        out, ents, i, n, utf16_pos = [], [], 0, len(raw), 0
        while i < n:
            matched = False
            for trigger, info in emap.items():
                if not trigger or not raw.startswith(trigger, i): continue
                if any(ch.isalpha() for ch in trigger):
                    before_ok = (i == 0) or raw[i - 1].isspace()
                    after_idx = i + len(trigger)
                    after_ok = (after_idx >= n) or raw[after_idx].isspace()
                    if not (before_ok and after_ok): continue
                eid = info.get("id"); fb = info.get("fallback") or trigger
                if eid:
                    fb_len = len(fb.encode("utf-16-le")) // 2
                    ents.append((utf16_pos, fb_len, eid))
                    out.append(fb); utf16_pos += fb_len
                    i += len(trigger); matched = True
                    break
            if not matched:
                ch = raw[i]; out.append(ch); utf16_pos += len(ch.encode("utf-16-le")) // 2; i += 1
        if not ents: return

        from pyrogram.types import MessageEntity as PyroMessageEntity
        entities = [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=o, length=l, custom_emoji_id=int(e)) for o, l, e in ents]
        try:
            await message.edit_caption("".join(out), caption_entities=entities, parse_mode=enums.ParseMode.DISABLED)
        except Exception as e:
            print(f"[DEBUG] خطا در ایموجی پریمیوم روی کپشن مدیا: {repr(e)}", flush=True)

    # --- 🔵 آپدیت هندلر تکست مود برای ساپورت ایموجی پریمیوم ---
    @app.on_message(filters.me & filters.text & ~filters.command(["ping", "پینگ", "پنل", "panel", "پروفایل", "هوش", "لینک", "ارز", "تتر", "بیتکوین", "اتریوم", "دوج", "ترون", "سولانا", "شیبا", "کاردانو", "ریپل", "تون", "نات‌کوین", "پپ", "لایت‌کوین", "بیت‌کوین‌کش", "طلا", "دلار", "بایننس‌کوین", "پولکادات", "چین‌لینک", "استلار", "مونرو", "اتریوم‌کلاسیک", "فایل‌کوین", "اپتوس", "آربیتروم", "اپتیمیزم", "آوالانچ", "نئو", "وی‌چین", "الگورند", "کازماس", "تزوس", "آیوتا", "زدکش", "دش", "ایاس", "کوانتوم", "ویوز", "زیلیکا", "انجین‌کوین", "دیسنترالند", "سندباکس", "اپیکوین", "چیلیز", "گالا", "فلوکی", "بونک", "وردکوین", "رندر", "هدرا", "لوگو", "ترجمه", "اهنگ", "ویس", "تگ", "تاس", "دارت", "بسکتبال", "فوتبال", "بولینگ", "کازینو", "ساعت", "تبچی", "اسپم", "پاکسازی", "حذف", "دانلود", "تلگرام", "قفل", "فیلتر", "اجباری", "پاسخ", "ریکت", "نگهبان", "انتی", "سکوت", "ازادی", "منشی", "اکشن", "حالت", "ایدی", "قلب", "کامنت", "سین مخاطبین", "سین غریبه", "سین گروه", "سین کانال", "سین ربات", "کیوار", "کانفیگ", "پروکسی", "زماندار", "اسکرین", "انقضا", "ثبت", "افزودن", "تایم"], prefixes=[".", "/", ""]))
    async def auto_text_formatter(client, message):
        s = USER_SETTINGS[uid]
        m = s.get("text_mode")
        txt = message.text or ""
        emap = s.get("premium_emoji_map") or {}
        map_for_send = emap if s.get("premium_emoji_status") else {}
        txt2, premium_ents = apply_premium_map_and_keep(txt, map_for_send, message.entities)
        premium_ents = sorted(premium_ents or [], key=lambda x: x.offset)
        apply_mode = bool(has_perm(uid, "p_textmode") and m and not txt.startswith((".", "/")))
        mapping_changed = bool(map_for_send) and txt2 != txt
        is_premium_acc = s.get("is_real_premium", False)
        has_ce = any(is_custom_emoji_entity(e) for e in premium_ents)

        from pyrogram.types import MessageEntity as PyroMessageEntity

        # اکانت بدون پرمیوم: تلگرام entity ایموجی پریمیوم رو از ادیت حذف می‌کنه، پس پیام (با همون حالت متن)
        # از طریق ربات پنل فرستاده می‌شه تا ایموجی پریمیوم واقعی بمونه.
        if has_ce and not is_premium_acc:
            if apply_mode:
                relay_code = "g" if m == "تدریجی" else MODE_CODE_MAP.get(m)
                relay_link = s.get("text_link", "") if m == "link" else ""
                if relay_code and await relay_via_helper(client, message, relay_code, relay_link, txt):
                    return
            elif mapping_changed:
                if await relay_via_helper(client, message, "none", "", txt):
                    return

        # --- حالت تدریجی: حرف به حرف، با حفظ ایموجی پریمیوم ---
        if apply_mode and m == "تدریجی":
            _n = len(txt2)
            _step = max(1, -(-_n // 60))  # متن بلند هم حداکثر ~۶۰ ادیت می‌خوره تا فلود نشه
            for i in list(range(_step, _n, _step)) + [_n]:
                prefix = txt2[:i]
                prefix_ents = entities_fully_in_prefix(premium_ents, utf16_len(prefix))
                try:
                    ok = await edit_text_keep_entities(message, prefix, prefix_ents)
                    if not ok:
                        await message.edit_text(prefix, disable_web_page_preview=True)
                except FloodWait as fw:
                    await asyncio.sleep(fw.value)
                    try:
                        await edit_text_keep_entities(message, prefix, prefix_ents)
                    except Exception:
                        pass
                except Exception:
                    pass
                await asyncio.sleep(0.4)
            return

        q_len = utf16_len(txt2)

        if apply_mode:
            if m == "نقل‌قول":
                # ۱) ادیت مستقیم با entity خام نقل‌قول (ایموجی پریمیوم هم می‌مونه)
                if await edit_as_blockquote(message, txt2, premium_ents):
                    return
                # ۲) entity نقل‌قولِ خودِ Pyrogram (اگه نسخه‌ی نصب‌شده BLOCKQUOTE داشته باشه)
                bq_type = getattr(enums.MessageEntityType, "BLOCKQUOTE", None)
                if bq_type is not None and q_len > 0:
                    bq_ents = list(premium_ents)
                    bq_ents.append(PyroMessageEntity(type=bq_type, offset=0, length=q_len))
                    if await edit_text_keep_entities(message, txt2, bq_ents):
                        return
                # ۳) فال‌بک HTML
                raw_u = txt2.encode("utf-16-le")
                parts_html, cursor = [], 0
                for e in premium_ents:
                    start, length = e.offset, e.length
                    if start < cursor:
                        continue
                    before = raw_u[cursor * 2:start * 2].decode("utf-16-le", errors="ignore")
                    parts_html.append(html.escape(before))
                    fb = raw_u[start * 2:(start + length) * 2].decode("utf-16-le", errors="ignore")
                    cid = getattr(e, "custom_emoji_id", None)
                    if cid:
                        parts_html.append(f'<tg-emoji emoji-id="{cid}">{html.escape(fb)}</tg-emoji>')
                    else:
                        parts_html.append(html.escape(fb))
                    cursor = start + length
                parts_html.append(html.escape(raw_u[cursor * 2:].decode("utf-16-le", errors="ignore")))
                try:
                    await message.edit_text(f"<blockquote>{''.join(parts_html)}</blockquote>", parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
                except Exception as e2:
                    print(f"[DEBUG] فال‌بک HTML نقل‌قول شکست خورد: {repr(e2)}", flush=True)
                return

            mode_entity_type = {
                "بولد": enums.MessageEntityType.BOLD,
                "کج": enums.MessageEntityType.ITALIC,
                "مونو": enums.MessageEntityType.CODE,
                "خط‌خورده": enums.MessageEntityType.STRIKETHROUGH,
                "زیرخط": enums.MessageEntityType.UNDERLINE,
                "اسپویلر": getattr(enums.MessageEntityType, "SPOILER", None),
            }.get(m)

            if m == "link":
                entities = list(premium_ents)
                entities.append(PyroMessageEntity(type=enums.MessageEntityType.TEXT_LINK, offset=0, length=q_len, url=s.get("text_link", "")))
                await edit_text_keep_entities(message, txt2, sorted(entities, key=lambda e: e.offset))
                return

            if mode_entity_type is not None:
                # مونو (code) نمی‌تونه ایموجی پریمیوم رو داخل خودش داشته باشه؛ پس دور ایموجی‌ها تکه‌تکه می‌شه
                overlap = m != "مونو"
                entities = combine_style_and_premium(txt2, premium_ents, mode_entity_type, overlap=overlap)
                if not await edit_text_keep_entities(message, txt2, entities):
                    print(f"[DEBUG] خطا در حالت متن ({m})", flush=True)
                return

            if m == "اسپویلر":
                try:
                    await message.edit_text(f"||{txt2}||", parse_mode=enums.ParseMode.MARKDOWN, disable_web_page_preview=True)
                except Exception:
                    pass
            return

        if mapping_changed and premium_ents:
            if not await edit_text_keep_entities(message, txt2, premium_ents):
                print(f"[DEBUG] خطا در تبدیل ایموجی پریمیوم از خود اکانت", flush=True)

running_clients = {}
bg_tasks = {}  

def hide_annoying_errors(loop, context):
    if "Peer id invalid" not in str(context.get("exception")): loop.default_exception_handler(context)

async def main():
    loop = asyncio.get_event_loop()
    loop.set_exception_handler(hide_annoying_errors)
    print("=====================================")
    print("🚀 Smart Core SaaS Engine is Starting...")
    print("=====================================")
    while True:
        try:
            db = load_db()
            needs_save = False
            now_ts = int(time.time())

            for uid_str, data in list(db.items()):
                if uid_str in ["config", "reseller_market"]: continue
                uid = int(uid_str)
                status = data.get("status", "inactive")

                if "mah_balance" not in data:
                    data["mah_balance"] = data.get("coin_balance", data.get("wallet_balance", 0))
                    needs_save = True
                if "active_modules" not in data:
                    data["active_modules"] = []
                    needs_save = True
                if "has_full_package" not in data:
                    data["has_full_package"] = False
                    needs_save = True
                if "last_drain_time" not in data:
                    data["last_drain_time"] = now_ts
                    needs_save = True

                if not isinstance(data.get("last_drain_time"), (int, float)):
                    data["last_drain_time"] = now_ts
                    needs_save = True

                last_drain = data["last_drain_time"]

                if status == "active":
                    if now_ts - last_drain >= 3600:
                        drain = get_hourly_drain(db, uid_str)
                        if data["mah_balance"] >= drain:
                            data["mah_balance"] -= drain
                            data["last_drain_time"] = now_ts
                            needs_save = True
                        else:
                            data["status"] = "paused"
                            data["paused_at"] = now_ts
                            needs_save = True

            if needs_save: save_db(db)

            for uid_str, data in list(db.items()):
                if uid_str in ["config", "reseller_market"]: continue
                uid = int(uid_str)
                if data.get("status") == "active":
                    if uid not in running_clients:
                        session_string = data.get("session")
                        if session_string:
                            print(f"🔵 [START-ATTEMPT] تلاش برای روشن‌کردن کلاینت {uid} ...", flush=True)
                            try:
                                client = Client(
                                    name=f"core_{uid}",
                                    session_string=session_string,
                                    api_id=API_ID,
                                    api_hash=API_HASH,
                                    in_memory=True,
                                    device_model=data.get("device_model") or "Atlas",  
                                    system_version=data.get("system_version") or "1.0",     
                                    app_version=data.get("app_version") or "1.0.0"       
                                )
                                register_handlers(client, uid)
                                await client.start()
                                running_clients[uid] = client
                                try:
                                    me_info = await client.get_me()
                                    USER_SETTINGS[uid]["is_real_premium"] = bool(me_info.is_premium)
                                except Exception:
                                    USER_SETTINGS[uid]["is_real_premium"] = False
                                bg_tasks[uid] = loop.create_task(background_tasks(client, uid))
                                print(f"✅ [START-OK] کلاینت {uid} با موفقیت روشن و رجیستر شد.", flush=True)
                                if data.get("notify_on"):
                                    try: await client.send_message("me", "✅ سلف شما روشن شد و آمادهٔ کار است.\nبرای باز کردن پنل، دستور `.پنل` را در هر چتی بفرستید.")
                                    except Exception: pass
                                    data["notify_on"] = False
                                    save_db(db)
                            except Exception as e:
                                print(f"❌ CORE START FAIL for {uid}: {repr(e)}")
                        else:
                            print(f"⚠️ [NO-SESSION] برای {uid} فیلد session خالیه یا وجود نداره.", flush=True)
                else:
                    if uid in running_clients:
                        try:
                            await running_clients[uid].stop()
                        except: pass
                        del running_clients[uid]
                        _t = bg_tasks.pop(uid, None)
                        if _t is not None:
                            try: _t.cancel()
                            except: pass

            await asyncio.sleep(60)
        except Exception as e:
            print(f"Main Loop Error: {e}")
            await asyncio.sleep(10)

if __name__ == "__main__":
    asyncio.run(main())
