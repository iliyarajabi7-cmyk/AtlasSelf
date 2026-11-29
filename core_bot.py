from errlog import swallowed as _swallowed
from errlog import bug as _bug, setup as _log_setup
_log_setup()
import asyncio
import json
import os
import env_config as _env
import time
import threading
import traceback
import urllib.parse
import re
import requests
import html
import shutil
import mimetypes
import subprocess
import tempfile
from datetime import datetime, timezone, timedelta
from pyrogram import Client, filters, raw, enums, StopPropagation
from pyrogram.types import MessageEntity
from pyrogram.errors import FloodWait, UserNotParticipant, AuthKeyUnregistered, SessionExpired
import edge_tts
from gpytranslate import Translator
from huggingface_hub import HfApi


_QUOTE_STYLE_RAW = {
    "بولد": "MessageEntityBold", "کج": "MessageEntityItalic", "مونو": "MessageEntityCode",
    "خط‌خورده": "MessageEntityStrike", "زیرخط": "MessageEntityUnderline", "اسپویلر": "MessageEntitySpoiler",
}


async def send_with_quote(client, message, text, style=None, link="", premium_ents=None, is_first=True):
    """
    نقل‌قول (روشن/خاموش با «.حالت نقل‌قول روشن|خاموش»): کل متن داخل بلاک‌کوت می‌رود و با استایل انتخابی
    (بولد/کج/...) و ایموجی پریمیوم ترکیب می‌شود. مستقیم با MTProto خام ساخته می‌شود تا به نسخه‌ی Pyrogram وابسته نباشد.
    is_first=True ← ادیت پیام خود کاربر | False ← ارسال تکه‌ی بعدیِ متن‌های بلند.
    خروجی: True اگر انجام شد؛ False یعنی نشد و بالادست متن را بدون نقل‌قول می‌فرستد تا چیزی گم نشود.
    """
    try:
        n = len(str(text).encode("utf-16-le")) // 2
        ents = [raw.types.MessageEntityBlockquote(offset=0, length=n)]
        cls = getattr(raw.types, _QUOTE_STYLE_RAW.get(style or "", ""), None)
        if cls is not None:
            ents.append(cls(offset=0, length=n))
        elif style == "link" and link:
            ents.append(raw.types.MessageEntityTextUrl(offset=0, length=n, url=link))
        for pe in premium_ents or []:
            ents.append(raw.types.MessageEntityCustomEmoji(
                offset=pe.offset, length=pe.length, document_id=int(pe.custom_emoji_id)))
        peer = await client.resolve_peer(message.chat.id)
        if is_first:
            await client.invoke(raw.functions.messages.EditMessage(
                peer=peer, id=message.id, message=text, entities=ents, no_webpage=True))
        else:
            await client.invoke(raw.functions.messages.SendMessage(
                peer=peer, message=text, random_id=int.from_bytes(os.urandom(7), "big"),
                entities=ents, no_webpage=True))
        return True
    except FloodWait:
        raise
    except Exception as e:
        if "MESSAGE_NOT_MODIFIED" in str(e).upper() or "MessageNotModified" in type(e).__name__:
            return True
        _bug(f"[QUOTE] ❌ {type(e).__name__}: {e}")
        return False


def split_legacy_quote(text_mode, quote_mode=False):
    """نسخه‌های قدیمی «نقل‌قول» را داخل text_mode ذخیره می‌کردند؛ حالا مستقل است: (text_mode, quote_mode)."""
    if text_mode == "نقل‌قول":
        return None, True
    return text_mode, bool(quote_mode)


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

API_ID = _env.require_int("API_ID")
API_HASH = _env.require("API_HASH")

# ───── دانلودر: کوکی یوتیوب/اینستاگرام فقط از فایل‌های yt_cookies.txt و ig_cookies.txt کنار core_bot.py خوانده می‌شه (نه از env) ─────
DL_PROXY = ""            # پروکسی استفاده نمی‌شه
DL_PROXY_ALL = False
IG_COOKIES_FILE = ""     # فقط فایل کنار کد
IG_COOKIES_B64 = ""
YT_COOKIES_FILE = ""
YT_COOKIES_B64 = ""
ADMIN_ID_ENV = (_env.get("ADMIN_ID", "") or "").strip()   # فقط برای دستورهای مخصوص ادمین (مثل .کوکی)
ODESLI_API_KEY = ""      # کلید song.link استفاده نمی‌شه (صفحه‌ی عمومی)
MUSIC_PLAYLIST_MAX = int(_env.get("MUSIC_PLAYLIST_MAX", "100") or 100)  # سقف تعداد آهنگ در هر پلی‌لیست

# ⚠️ بسیار مهم: یوزرنیم ربات پنل خودتان را (بدون @) دقیقاً داخل کوتیشن‌های پایین قرار دهید تا دستور .پنل کار کند!
HELPER_BOT_USERNAME = "AtlasInlineBot" 

REPO_ID = _env.get("HF_REPO_ID")
HF_TOKEN = _env.get("HF_TOKEN") or None

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def _nosy_slot():
    """«روز فضولی» از ساعت ۰۳:۳۰ بامداد (به وقت ایران) شروع می‌شود؛ هر روز یک شناسهٔ تاریخ."""
    return (datetime.now(IRAN_TZ) - timedelta(hours=3, minutes=30)).strftime("%Y-%m-%d")


def _nosy_daily_reset(uid):
    """هر ۲۴ ساعت، ساعت ۰۳:۳۰ بامداد لیست فضول‌ها پاک می‌شود. خروجی True یعنی همین حالا پاک شد.
    (بار اول فقط روز ثبت می‌شود تا لیست فعلی ناگهان پاک نشود.)"""
    slot = _nosy_slot()
    db = load_db(); u = db.get(str(uid))
    if not isinstance(u, dict) or u.get("nosy_slot") == slot: return False
    had = u.get("nosy_slot") is not None
    u["nosy_slot"] = slot
    if had: u["nosy_list"] = {}
    save_db(db)
    return had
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
    "زیرخط": "u", "اسپویلر": "sp", "link": "link"
}

ACTION_MAP = {"تایپ": enums.ChatAction.TYPING, "ویس": enums.ChatAction.RECORD_AUDIO, "عکس": enums.ChatAction.UPLOAD_PHOTO, "ویدیو": enums.ChatAction.UPLOAD_VIDEO, "گرد": enums.ChatAction.RECORD_VIDEO_NOTE, "سند": enums.ChatAction.UPLOAD_DOCUMENT, "بازی": enums.ChatAction.PLAYING, "استیکر": enums.ChatAction.CHOOSE_STICKER}

# نگاشت نام فارسیِ زبان‌ها به کد ISO برای دستور .ترجمه (بیش از ۵۰ زبان)
# ───────────── مترجم مقاوم: چند سرویس پشت‌سرهم + تکه‌تکه‌کردن متن بلند + تلاش مجدد ─────────────
def _tr_chunks(text, size=1800):
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > size:
            cut = line.rfind(" ", 0, size); cut = cut if cut > size // 2 else size
            if cur: parts.append(cur); cur = ""
            parts.append(line[:cut]); line = line[cut:].lstrip()
        if len(cur) + len(line) + 1 > size and cur:
            parts.append(cur); cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur: parts.append(cur)
    return parts

def _tr_google_gtx(chunk, lang, host="translate.googleapis.com", client="gtx"):
    r = requests.post(f"https://{host}/translate_a/single",
                      params={"client": client, "sl": "auto", "tl": lang, "dt": "t", "ie": "UTF-8", "oe": "UTF-8"},
                      data={"q": chunk}, headers={"User-Agent": _BROWSER_UA}, timeout=15)
    r.raise_for_status()
    data = r.json()
    return "".join(seg[0] for seg in data[0] if seg and seg[0])

def _tr_lingva(chunk, lang, host):
    r = requests.get(f"https://{host}/api/v1/auto/{lang.split('-')[0]}/{urllib.parse.quote(chunk[:1500], safe='')}",
                     headers={"User-Agent": _BROWSER_UA}, timeout=15)
    r.raise_for_status()
    t = r.json().get("translation") or ""
    if not t: raise RuntimeError("lingva empty")
    return t

def _tr_mymemory(chunk, lang):
    r = requests.get("https://api.mymemory.translated.net/get",
                     params={"q": chunk[:480], "langpair": f"autodetect|{lang}"}, timeout=15)
    r.raise_for_status()
    j = r.json()
    t = (j.get("responseData") or {}).get("translatedText") or ""
    if not t or "MYMEMORY WARNING" in t.upper(): raise RuntimeError("mymemory")
    return t

async def _tr_gpy(chunk, lang):
    res = await Translator().translate(chunk, targetlang=lang)
    t = getattr(res, "text", "") or ""
    if not t.strip(): raise RuntimeError("empty")
    return t

def _tr_same(a, b):
    n = lambda x: re.sub(r"\s+", "", str(x or "")).lower()
    return n(a) == n(b)

async def translate_robust(text, lang):
    """چند سرویس به‌ترتیب؛ جواب خالی یا «همان متن اصلی» (نشانه‌ی خطای بی‌صدا) قبول نمی‌شود."""
    providers = (
        ("gtx", lambda c: asyncio.to_thread(_tr_google_gtx, c, lang)),
        ("gtx2", lambda c: asyncio.to_thread(_tr_google_gtx, c, lang, "translate.google.com", "dict-chrome-ex")),
        ("gpy", lambda c: _tr_gpy(c, lang)),
        ("lingva1", lambda c: asyncio.to_thread(_tr_lingva, c, lang, "lingva.ml")),
        ("lingva2", lambda c: asyncio.to_thread(_tr_lingva, c, lang, "lingva.garudalinux.org")),
        ("mymemory", lambda c: asyncio.to_thread(_tr_mymemory, c, lang)),
    )
    outs, same_fallback = [], False
    for chunk in _tr_chunks(text.strip()):
        if not chunk.strip():
            outs.append(chunk); continue
        last, done, echoed = None, None, None
        for attempt in range(2):
            for name, fn in providers:
                try:
                    t = await asyncio.wait_for(fn(chunk), timeout=20)
                except Exception as e:
                    last = e
                    pass
                    continue
                if not t or not t.strip(): continue
                if _tr_same(t, chunk):
                    echoed = t   # ممکنه متن واقعاً همان زبان مقصد باشد؛ سرویس‌های بعدی هم امتحان می‌شوند
                    continue
                done = t; break
            if done: break
            await asyncio.sleep(0.8)
        if not done:
            if echoed is not None: done = echoed; same_fallback = True
            else: raise last or RuntimeError("translate failed")
        outs.append(done)
    return "\n".join(outs)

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

from db_store import get_friend_replies, get_enemy_replies, DEFAULT_FRIEND_REPLIES, DEFAULT_ENEMY_REPLIES, load_db, save_db, load_user, decrypt_session, core_wake_stamp, mark_file_dirty  # دیتابیس فایل‌های مجزا (data/users/*.json) با ذخیره‌ی diff/merge

# ====== پشتیبانی از متن بلند (حداکثر سقف تلگرام: ۴۰۹۶ کاراکتر در هر پیام) ======
TG_MAX_LEN = 4096
PSEND_DIR = "pending_psend"

def _u16(t):
    return len(t.encode("utf-16-le")) // 2

def split_tg_text(text, limit=TG_MAX_LEN):
    """متن رو به تکه‌های حداکثر limit (واحد UTF-16) می‌شکنه؛ ترجیحاً روی خط جدید/فاصله.
    خروجی: لیست (تکه, ایندکس_شروع_تکه_در_متن_اصلی)"""
    out, base = [], 0
    rest = text
    while _u16(rest) > limit:
        units, cut = 0, len(rest)
        for i, ch in enumerate(rest):
            units += 2 if ord(ch) > 0xFFFF else 1
            if units > limit:
                cut = i; break
        window = rest[:cut]
        nl, sp = window.rfind("\n"), window.rfind(" ")
        brk = nl if nl > cut * 0.5 else (sp if sp > cut * 0.5 else -1)
        if brk > 0:
            out.append((rest[:brk], base))
            rest, base = rest[brk + 1:], base + brk + 1
        else:
            out.append((rest[:cut], base))
            rest, base = rest[cut:], base + cut
    out.append((rest, base))
    return out

def stash_psend_text(text):
    """متن بلند رو برای ربات پنل توی یه فایل موقت می‌ذاره و توکن کوتاه برمی‌گردونه (محدودیت ۲۵۶ کاراکتری اینلاین دور زده میشه)."""
    import uuid
    try:
        os.makedirs(PSEND_DIR, exist_ok=True)
        now = time.time()
        for fn in os.listdir(PSEND_DIR):
            fp = os.path.join(PSEND_DIR, fn)
            try:
                if now - os.path.getmtime(fp) > 1800: os.remove(fp)
            except Exception as _swl: _swallowed(_swl)
        token = uuid.uuid4().hex[:16]
        with open(os.path.join(PSEND_DIR, token + ".txt"), "w", encoding="utf-8") as f: f.write(text)
        return token
    except Exception:
        return None

# ====== منشی: ایموجی پریمیوم ======
_MONSHI_KEEP_TYPES = {"CUSTOM_EMOJI", "BOLD", "ITALIC", "UNDERLINE", "STRIKETHROUGH", "CODE", "SPOILER", "BLOCKQUOTE", "TEXT_LINK"}
_MONSHI_MEDIA_FA = {"photo": "عکس", "video": "ویدیو", "document": "فایل", "animation": "گیف", "audio": "آهنگ", "voice": "ویس", "video_note": "ویدیو گرد", "sticker": "استیکر"}

def serialize_entities(ents, base_u16, text_u16_len):
    """entityهای پیام رو (با آفست تنظیم‌شده نسبت به متن منشی) به لیست دیکشنری قابل ذخیره تبدیل می‌کنه."""
    out = []
    for e in ents or []:
        name = getattr(e.type, "name", str(e.type))
        if name not in _MONSHI_KEEP_TYPES: continue
        off = e.offset - base_u16
        if off < 0 or off + e.length > text_u16_len: continue
        d = {"type": name, "offset": off, "length": e.length}
        if name == "CUSTOM_EMOJI": d["custom_emoji_id"] = str(e.custom_emoji_id)
        if name == "TEXT_LINK" and getattr(e, "url", None): d["url"] = e.url
        out.append(d)
    return out

def emap_entities(text, emap, skip_ranges=()):
    """تریگرهای ثبت‌شده‌ی ایموجی پریمیوم (.ثبت ایموجی) رو توی متن پیدا می‌کنه و entity می‌سازه (قوانین مرزبندی مثل ربات پنل)."""
    out, i, n, u = [], 0, len(text), 0
    while i < n:
        ch = text[i]
        hit = None
        for trg, info in emap.items():
            if not trg or not text.startswith(trg, i): continue
            if any(c.isalpha() for c in trg):
                before_ok = (i == 0) or text[i - 1].isspace()
                a = i + len(trg)
                after_ok = (a >= n) or text[a].isspace()
                if not (before_ok and after_ok): continue
            hit = (trg, info); break
        if hit and hit[1].get("id"):
            tl = _u16(hit[0])
            if not any(u < e1 and u + tl > e0 for e0, e1 in skip_ranges):
                out.append({"type": "CUSTOM_EMOJI", "offset": u, "length": tl, "custom_emoji_id": str(hit[1]["id"])})
            i += len(hit[0]); u += tl
        else:
            u += 2 if ord(ch) > 0xFFFF else 1
            i += 1
    return out

def build_pyro_entities(ent_dicts):
    from pyrogram.types import MessageEntity as _PME
    res = []
    for d in ent_dicts or []:
        try:
            t = enums.MessageEntityType[d["type"]]
            kw = {}
            if d["type"] == "CUSTOM_EMOJI": kw["custom_emoji_id"] = int(d["custom_emoji_id"])
            if d["type"] == "TEXT_LINK": kw["url"] = d.get("url")
            res.append(_PME(type=t, offset=d["offset"], length=d["length"], **kw))
        except Exception:
            continue
    return res


# ====== خواندن پیام ریپلای‌شده مستقیم با API خام تلگرام (متن + ایموجی پریمیوم دقیقاً مثل سرور؛ بدون وابستگی به پارس سطح‌بالای pyrogram) ======
_RAW_ENT_NAMES = {"MessageEntityBold": "BOLD", "MessageEntityItalic": "ITALIC", "MessageEntityUnderline": "UNDERLINE",
                  "MessageEntityStrike": "STRIKETHROUGH", "MessageEntityCode": "CODE", "MessageEntitySpoiler": "SPOILER",
                  "MessageEntityBlockquote": "BLOCKQUOTE"}

def _raw_entities_to_dicts(ents):
    out = []
    for e in ents or []:
        n = e.__class__.__name__
        try:
            if n == "MessageEntityCustomEmoji":
                out.append({"type": "CUSTOM_EMOJI", "offset": int(e.offset), "length": int(e.length), "custom_emoji_id": str(e.document_id)})
            elif n == "MessageEntityTextUrl":
                out.append({"type": "TEXT_LINK", "offset": int(e.offset), "length": int(e.length), "url": e.url})
            elif n in _RAW_ENT_NAMES:
                out.append({"type": _RAW_ENT_NAMES[n], "offset": int(e.offset), "length": int(e.length)})
        except Exception as _swl: _swallowed(_swl)
    return out

def _reply_id_of(message):
    rid = getattr(message, "reply_to_message_id", None)
    if not rid and getattr(message, "reply_to_message", None) is not None:
        rid = message.reply_to_message.id
    return rid

async def _fetch_reply_raw(client, message, rid=None):
    """پیام ریپلای‌شده رو (خام) از سرور می‌گیره؛ خروجی raw.types.Message یا None."""
    rid = rid or _reply_id_of(message)
    if not rid: return None
    peer = await client.resolve_peer(message.chat.id)
    ids = [raw.types.InputMessageID(id=rid)]
    if isinstance(peer, raw.types.InputPeerChannel):
        res = await client.invoke(raw.functions.channels.GetMessages(channel=raw.types.InputChannel(channel_id=peer.channel_id, access_hash=peer.access_hash), id=ids))
    else:
        res = await client.invoke(raw.functions.messages.GetMessages(id=ids))
    for m in getattr(res, "messages", []) or []:
        if isinstance(m, raw.types.Message): return m
    return None

def _pyro_custom_entities(dicts):
    return [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=d["offset"], length=d["length"], custom_emoji_id=int(d["custom_emoji_id"]))
            for d in dicts if d.get("type") == "CUSTOM_EMOJI" and d.get("custom_emoji_id")]


# ====== تحلیل متن برای حالت متن / ایموجی پریمیوم ======
_EMOJI_RANGES = (
    (0x00A9, 0x00A9), (0x00AE, 0x00AE), (0x203C, 0x203C), (0x2049, 0x2049), (0x2122, 0x2122), (0x2139, 0x2139),
    (0x2194, 0x2199), (0x21A9, 0x21AA), (0x231A, 0x231B), (0x2328, 0x2328), (0x23CF, 0x23CF), (0x23E9, 0x23F3),
    (0x23F8, 0x23FA), (0x24C2, 0x24C2), (0x25AA, 0x25AB), (0x25B6, 0x25B6), (0x25C0, 0x25C0), (0x25FB, 0x25FE),
    (0x2600, 0x27BF), (0x2934, 0x2935), (0x2B05, 0x2B07), (0x2B1B, 0x2B1C), (0x2B50, 0x2B50), (0x2B55, 0x2B55),
    (0x3030, 0x3030), (0x303D, 0x303D), (0x3297, 0x3297), (0x3299, 0x3299), (0x1F000, 0x1FAFF), (0xE0020, 0xE007F),
)
_EMOJI_NEUTRAL = {0xFE0F, 0xFE0E, 0x200D, 0x20E3, 0x200C, 0x200B, 0x200E, 0x200F}

def _is_emoji_cp(cp):
    for a, b in _EMOJI_RANGES:
        if a <= cp <= b: return True
    return False

def analyze_premium_text(raw, pasted_ents, emap, use_triggers):
    """متن پیام رو برای ارسال آماده می‌کنه.
    - ایموجی‌های پریمیوم پیست‌شده (فقط اکانت پریمیوم) + تریگرهای ثبت‌شده‌ی .ثبت ایموجی (اگه use_triggers) پیدا میشن.
    - تریگرها با ایموجی عادی (fallback) جایگزین میشن و entity پریمیوم روی همون می‌افته.
    خروجی: (متن_جدید, entityها[{offset,length,custom_emoji_id}], فقط_ایموجی, تریگر_پیدا_شد)
    «فقط_ایموجی» یعنی پیام هیچ متن واقعی نداره و فقط ایموجی (عادی یا پریمیوم) + فاصله داره."""
    pasted = sorted(
        ((e.offset, e.length, str(e.custom_emoji_id)) for e in (pasted_ents or []) if e.type == enums.MessageEntityType.CUSTOM_EMOJI),
        key=lambda x: x[0]
    )
    triggers = [(t, info) for t, info in (emap or {}).items() if t and isinstance(info, dict) and info.get("id")] if use_triggers else []
    out, ents = [], []
    n, i, u_in, u_out, pi = len(raw), 0, 0, 0, 0
    has_text = has_emoji = trigger_hit = False
    while i < n:
        while pi < len(pasted) and pasted[pi][0] < u_in: pi += 1
        if pi < len(pasted) and pasted[pi][0] == u_in:
            _, ln, cid = pasted[pi]; pi += 1
            seg, got = [], 0
            while i < n and got < ln:
                ch = raw[i]; seg.append(ch); got += 2 if ord(ch) > 0xFFFF else 1; i += 1
            seg_s = "".join(seg); l = _u16(seg_s)
            ents.append({"offset": u_out, "length": l, "custom_emoji_id": cid})
            out.append(seg_s); u_out += l; u_in += got; has_emoji = True
            continue
        hit = None
        for trg, info in triggers:
            if not raw.startswith(trg, i): continue
            if any(c.isalpha() for c in trg):
                before_ok = (i == 0) or raw[i - 1].isspace()
                a = i + len(trg)
                after_ok = (a >= n) or raw[a].isspace()
                if not (before_ok and after_ok): continue
            hit = (trg, info); break
        if hit:
            trg, info = hit
            fb = info.get("fallback") or trg
            l = _u16(fb)
            ents.append({"offset": u_out, "length": l, "custom_emoji_id": str(info["id"])})
            out.append(fb); u_out += l; u_in += _u16(trg); i += len(trg)
            has_emoji = trigger_hit = True
            continue
        ch = raw[i]; cp = ord(ch); cu = 2 if cp > 0xFFFF else 1
        if ch.isspace() or cp in _EMOJI_NEUTRAL: pass
        elif _is_emoji_cp(cp): has_emoji = True
        elif ch in "0123456789#*" and "⃣" in raw[i + 1:i + 3]: has_emoji = True
        else: has_text = True
        out.append(ch); u_out += cu; u_in += cu; i += 1
    return "".join(out), ents, (has_emoji and not has_text), trigger_hit

def slice_ent_dicts(ents, start_u16, length_u16):
    """entityهای (دیکشنری) که کامل داخل بازه‌ی [start, start+length) هستن رو با آفست نسبی برمی‌گردونه."""
    return [{**e, "offset": e["offset"] - start_u16} for e in ents if e["offset"] >= start_u16 and e["offset"] + e["length"] <= start_u16 + length_u16]


# ====== قیمت دلار / طلا / سکه (منبع: tgju.org) ======
# کلید → (اسم نمایشی, ایموجی, واحد). قیمت‌های tgju به ریال هستند؛ اونس جهانی به دلار.
IR_ITEMS = {
    "price_dollar_rl": ("دلار آزاد", "💵", "toman"),
    "geram18": ("طلای ۱۸ عیار (هر گرم)", "🥇", "toman"),
    "geram24": ("طلای ۲۴ عیار (هر گرم)", "🥇", "toman"),
    "mesghal": ("مثقال طلا", "🥇", "toman"),
    "ons": ("اونس جهانی طلا", "🌍", "usd"),
    "sekee": ("سکه امامی", "🪙", "toman"),
    "sekeb": ("سکه بهار آزادی (طرح قدیم)", "🪙", "toman"),
    "nim": ("نیم سکه", "🪙", "toman"),
    "rob": ("ربع سکه", "🪙", "toman"),
    "gerami": ("سکه گرمی", "🪙", "toman"),
}
IR_GROUPS = {
    "دلار": ("💵 **قیمت دلار:**", ["price_dollar_rl"]),
    "طلا": ("🥇 **قیمت طلا:**", ["geram18", "geram24", "mesghal", "ons"]),
    "سکه": ("🪙 **قیمت سکه:**", ["sekee", "sekeb", "nim", "rob", "gerami"]),
}
# دستورهای تکی → کلید tgju
IR_SINGLE_CMDS = {
    "طلا۱۸": "geram18", "طلا18": "geram18", "طلا۲۴": "geram24", "طلا24": "geram24",
    "مثقال": "mesghal", "اونس": "ons",
    "امامی": "sekee", "بهار": "sekeb", "نیم": "nim", "ربع": "rob", "گرمی": "gerami",
}
IR_COMMANDS = ["دلار", "طلا", "سکه", *IR_SINGLE_CMDS.keys()]
_IR_CACHE = {"ts": 0, "data": {}}

def _to_num(txt):
    try:
        txt = str(txt).replace(",", "").replace("٬", "").strip()
        txt = txt.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٫", "0123456789."))
        return float(txt)
    except Exception:
        return None

def fetch_ir_prices(force=False):
    """قیمت‌ها رو از tgju.org می‌گیره (کش ۳۰ ثانیه‌ای). خروجی: {کلید: عدد}"""
    now = time.time()
    if not force and _IR_CACHE["data"] and now - _IR_CACHE["ts"] < 30:
        return _IR_CACHE["data"]
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept-Language": "fa,en;q=0.8"}
    out = {}
    # روش ۱: جدول‌های صفحه‌ی ارز / طلا / سکه (ردیف‌هایی با data-market-row و data-price)
    for url in ("https://www.tgju.org/currency", "https://www.tgju.org/gold-chart", "https://www.tgju.org/coin"):
        try:
            html_txt = requests.get(url, headers=hdr, timeout=12).text
            for tag in re.findall(r"<tr[^>]*data-market-row=[\"'][^\"']+[\"'][^>]*>", html_txt):
                k = re.search(r"data-market-row=[\"']([^\"']+)[\"']", tag)
                v = re.search(r"data-price=[\"']([^\"']+)[\"']", tag)
                if k and v and k.group(1) in IR_ITEMS and k.group(1) not in out:
                    n = _to_num(v.group(1))
                    if n: out[k.group(1)] = n
        except Exception:
            continue
    # روش ۲ (جایگزین): صفحه‌ی پروفایل هر مورد که پیدا نشد
    for key in IR_ITEMS:
        if key in out: continue
        try:
            html_txt = requests.get(f"https://www.tgju.org/profile/{key}", headers=hdr, timeout=12).text
            m = re.search(r"data-col=[\"']info\.last_trade\.PDrCotVal[\"'][^>]*>\s*([\d,\.]+)", html_txt)
            if m:
                n = _to_num(m.group(1))
                if n: out[key] = n
        except Exception:
            continue
    if out:
        _IR_CACHE["ts"], _IR_CACHE["data"] = now, out
    return out or _IR_CACHE["data"]

def fmt_ir_price(key, val):
    name, emoji, unit = IR_ITEMS[key]
    if unit == "usd":
        return f"{emoji} **{name}:** `{val:,.2f}` دلار"
    return f"{emoji} **{name}:** `{val / 10:,.0f}` تومان"

def build_ir_group_text(group, prices):
    title, keys = IR_GROUPS[group]
    lines = [fmt_ir_price(k, prices[k]) for k in keys if k in prices]
    if not lines: return None
    return title + "\n" + "\n".join(lines)

def get_hourly_drain(db, uid_str):
    """مصرف ساعتی ثابت سلف (میلی‌آمپر در ساعت) که ادمین از «تعیین مصرف سلف» تنظیم می‌کند."""
    return db.get("config", {}).get("module_prices", {}).get("full_package", 3)

CLOCK_COLONS = {0: ":", 1: "⦂", 2: " "}  # 2 = بدون دو نقطه (یک فاصله)

def format_time(time_str, font_id, colon_mode=0):
    out = time_str.translate(str.maketrans("0123456789", FONTS.get(font_id, FONTS[1])))
    return out.replace(":", CLOCK_COLONS.get(colon_mode, ":"))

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

# ───────────── ارتباط بین ربات پنل و سلف‌ربات (صف فایلی) ─────────────
IPC_DIR = "ipc_queue"
def sign_panel_query(uid, query):
    """دیگر توکنی لازم نیست: ربات پنل خودش چک می‌کند کاربر سلف فعال دارد (شناسه‌ی کاربر را خود تلگرام تضمین می‌کند)."""
    return query

PANEL_MSGS = {}  # uid -> [(chat_id, msg_id, nonce)] پیام‌های پنل/گیت که همین سلف فرستاده (nonce برای پنل‌ها شناسهٔ یکتاست)

def _msg_id_from_updates(upd):
    try:
        for u in getattr(upd, "updates", []) or []:
            m = getattr(u, "message", None)
            if m is not None and getattr(m, "id", None):
                return m.id
        for u in getattr(upd, "updates", []) or []:
            if u.__class__.__name__ == "UpdateMessageID":
                return u.id
    except Exception as _swl:
        _swallowed(_swl)
    return None

async def send_inline_tracked(app, uid, chat_id, query, **kw):
    """مثل send_inline_bot_result ولی شناسه‌ی پیام رو ذخیره می‌کنه تا بعداً بشه پاکش کرد.
    برای کوئری‌های پنل/قابلیت یه nonce یکتا هم به کوئری اضافه میشه؛ ربات پنل همین nonce رو
    موقع «بستن پنل» برمی‌گردونه و سلف دقیقاً همون پیام رو پاک می‌کنه (بدون حدس زدن آیدی)."""
    nonce = None
    if query.lower() == "panel" or query.startswith("feature|"):
        nonce = os.urandom(4).hex()
        query = f"{query}#{nonce}"
    results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, query)
    if not results or not results.results:
        return None
    upd = await app.send_inline_bot_result(chat_id, results.query_id, results.results[0].id, **kw)
    mid = _msg_id_from_updates(upd)
    if mid:
        lst = PANEL_MSGS.setdefault(uid, [])
        lst.append((chat_id, mid, nonce))
        del lst[:-60]
    else:
        _bug(f"[PANEL-TRACK] آیدی پیام پنل از جواب تلگرام پیدا نشد (uid={uid}, chat={chat_id})")
    return chat_id, mid

async def _is_panel_msg(app, chat, mid):
    """مطمئن میشه پیامِ کاندیدا واقعاً از طریق ربات پنل فرستاده شده (تا پیام اشتباهی پاک نشه)."""
    try:
        m = await app.get_messages(chat, mid)
        vb = getattr(m, "via_bot", None)
        return bool(vb and (vb.username or "").lower() == HELPER_BOT_USERNAME.lower())
    except Exception as e:
        _bug(f"[PANEL-CLOSE] بررسی پیام {chat}/{mid} ناموفق: {e!r}")
        return False

_FJ_OK_CACHE = {}          # (uid, user) -> زمان آخرین تایید عضویت
_FJ_CHAT_IDS = {}          # لینک/یوزرنیم کانال -> chat id (برای اینکه هر بار resolve نشه)
_FJ_OK_TTL = 600

async def check_force_join_missing(app, s, user_id):
    """لیست کانال‌های عضویت اجباری که کاربر هنوز عضوشون نیست؛ اگه عضو همه باشه لیست خالیه.
    اگه چک یه کانال ممکن نباشه (مثلاً اکانت سلف توش ادمین/عضو نیست) اون کانال رد می‌شه تا کاربر بی‌دلیل قفل نشه."""
    chans = s.get("force_join_channels") or []
    key = (id(s), user_id)
    if time.time() - _FJ_OK_CACHE.get(key, 0) < _FJ_OK_TTL:
        return []
    missing = []
    for ch in chans:
        link = str(ch.get("link", "")).strip()
        if not link: continue
        try:
            ref = _FJ_CHAT_IDS.get(link)
            if ref is None:
                tgt = link
                m = re.match(r"^(?:https?://)?(?:t|telegram)\.me/([A-Za-z0-9_]{4,})/?$", link)
                if m and not m.group(1).startswith("+") and m.group(1).lower() != "joinchat": tgt = m.group(1)
                elif link.startswith("@"): tgt = link[1:]
                ref = (await app.get_chat(tgt)).id
                _FJ_CHAT_IDS[link] = ref
            member = await app.get_chat_member(ref, user_id)
            if member.status in (enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED):
                missing.append(ch)
        except UserNotParticipant:
            missing.append(ch)
        except FloodWait:
            continue
        except Exception as e:
            _bug(f"[FORCE-JOIN] چک کانال {link} ممکن نبود: {type(e).__name__}: {str(e)[:120]}")
    if not missing:
        _FJ_OK_CACHE[key] = time.time()
        if len(_FJ_OK_CACHE) > 5000: _FJ_OK_CACHE.clear()
    return missing

async def delete_panel_message(app, uid, job):
    """پاک‌کردن پیام پنل بعد از زدن «بستن پنل». ترتیب: ۱) nonce یکتا  ۲) تطبیق آیدی پیام  ۳) آیدی استخراج‌شده از inline_message_id (با تأیید via_bot)."""
    nonce = job.get("nonce")
    try: mid = int(job.get("msg_id") or 0)
    except Exception: mid = 0
    tracked = PANEL_MSGS.get(uid, [])
    cands, verify = [], set()
    if nonce:
        cands += [(c, m) for c, m, n in tracked if n == nonce]
    if mid:
        for c, m, n in tracked:
            if m == mid and (c, m) not in cands: cands.append((c, m))
    if job.get("owner_peer") and mid:
        extra = (int(job["owner_peer"]), mid)
        if extra not in cands:
            cands.append(extra); verify.add(extra)
    if not cands:
        _bug(f"[PANEL-CLOSE] هیچ کاندیدایی برای پاک‌کردن پیدا نشد (nonce={nonce}, mid={mid})")
        return False
    for chat, m in cands:
        if (chat, m) in verify and not await _is_panel_msg(app, chat, m):
            continue
        try:
            await app.delete_messages(chat, m)
            PANEL_MSGS[uid] = [t for t in PANEL_MSGS.get(uid, []) if not (t[0] == chat and t[1] == m)]
            return True
        except FloodWait as fw:
            await asyncio.sleep(fw.value)
            try:
                await app.delete_messages(chat, m); return True
            except Exception as e2:
                _bug(f"[PANEL-CLOSE] حذف بعد از FloodWait ناموفق chat={chat} mid={m}: {e2!r}")
        except Exception as e:
            _bug(f"[PANEL-CLOSE] حذف ناموفق chat={chat} mid={m}: {e!r}")
    return False

_IPC_TASKS = set()   # نگه‌داشتن ارجاع تسک‌های پس‌زمینه‌ی ارسال رسانه (تا garbage collector نکشدشان)

def _ipc_write_res(req, obj):
    fp = os.path.join(IPC_DIR, f"res_{req}.json")
    with open(fp + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(fp + ".tmp", fp)

def _admin_audio_prepare(path, kind, dur_hint=0):
    """فایل صوتی آپلودشده از پنل را برای تلگرام آماده می‌کند. خروجی: (مسیر نهایی, مدت به ثانیه).
    ویس: اگر ffmpeg باشد به OGG/Opus تبدیل می‌شود (تا شکل موج/پخش ویس تلگرام درست باشد)؛ موزیک: webm/ogg ناسازگار → mp3."""
    ext = os.path.splitext(path)[1].lower()
    if shutil.which("ffmpeg"):
        try:
            if kind == "voice" and ext not in (".ogg", ".oga", ".opus"):
                out = os.path.splitext(path)[0] + "_v.ogg"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-c:a", "libopus", "-b:a", "48k", "-ac", "1", "-ar", "48000", out],
                               timeout=180, check=True, stdin=subprocess.DEVNULL)
                if os.path.exists(out) and os.path.getsize(out) > 0: path = out
            elif kind == "audio" and ext in (".webm", ".weba", ".opus", ".oga", ".wav", ".flac", ".aac"):
                path = _music_to_mp3(path)
        except Exception as _swl: _swallowed(_swl)
    dur = _audio_duration(path) or int(dur_hint or 0)
    return path, int(dur or 0)

async def _ipc_send_media(app, job):
    """درخواست سایت ادمین: ارسال عکس/ویدیو از طرف این اکانت به یک چت.
    فایل را سایت در data/admin_uploads/<شناسه>/ گذاشته؛ اینجا فقط ارسال می‌شود و بعدش فایل (و پوشه‌اش) پاک می‌شود.
    در پس‌زمینه اجرا می‌شود تا صف IPC (متن/چت‌ها) هنگام آپلود یک ویدیوی بزرگ منتظر نماند."""
    err, thumb = "", None
    ap = os.path.abspath(str(job.get("path") or ""))
    root = os.path.abspath(os.path.join("data", "admin_uploads"))
    try:
        if not ap.startswith(root + os.sep) or not os.path.isfile(ap): raise ValueError("bad_file")
        if time.time() > float(job.get("exp") or 0): raise ValueError("expired")   # سلف مدتی خاموش بوده؛ ارسال دیرهنگام نکن
        cid = int(job.get("chat")); kind = str(job.get("kind") or "")
        cap = str(job.get("caption", "") or "")[:1024]
        if kind not in ("photo", "video", "animation", "voice", "audio"): raise ValueError("bad_kind")
        if kind in ("voice", "audio"):
            ap, _adur = await asyncio.to_thread(_admin_audio_prepare, ap, kind, int(job.get("duration") or 0))   # ویس → ogg/opus؛ موزیک webm → mp3
            _atitle = str(job.get("title") or "")[:128] or None; _aperf = str(job.get("performer") or "")[:128] or None
        async def _go():
            nonlocal thumb
            if kind == "video":
                info = {"width": int(job.get("width") or 0), "height": int(job.get("height") or 0), "duration": int(job.get("duration") or 0)}
                mt = await asyncio.to_thread(_video_meta, ap, info)
                thumb = mt["thumb"]
                await app.send_video(cid, ap, caption=cap, duration=mt["duration"], width=mt["width"], height=mt["height"],
                                     thumb=thumb, supports_streaming=True, parse_mode=enums.ParseMode.DISABLED)
            elif kind == "animation":
                await app.send_animation(cid, ap, caption=cap, parse_mode=enums.ParseMode.DISABLED)
            elif kind == "voice":
                await app.send_voice(cid, ap, caption=cap, duration=_adur, parse_mode=enums.ParseMode.DISABLED)
            elif kind == "audio":
                await app.send_audio(cid, ap, caption=cap, duration=_adur, title=_atitle, performer=_aperf, parse_mode=enums.ParseMode.DISABLED)
            else:
                try:
                    await app.send_photo(cid, ap, caption=cap, parse_mode=enums.ParseMode.DISABLED)
                except Exception as _ep:
                    if type(_ep).__name__ not in ("PhotoInvalidDimensions", "PhotoSaveFileInvalid", "PhotoExtInvalid"): raise
                    await app.send_document(cid, ap, caption=cap, parse_mode=enums.ParseMode.DISABLED)   # ابعاد/فرمت برای «عکس» مجاز نیست → به‌صورت فایل
        try:
            await _go()
        except Exception as _e1:
            if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
            async for _d in app.get_dialogs(limit=300): pass   # کش پیر بعد از ری‌استارت ساخته می‌شود
            await _go()
    except Exception as _e:
        err = str(_e) if isinstance(_e, ValueError) and str(_e) in ("bad_file", "expired", "bad_kind") else f"{type(_e).__name__}"
    finally:
        try:
            if ap.startswith(root + os.sep): shutil.rmtree(os.path.dirname(ap), ignore_errors=True)
        except Exception as _swl: _swallowed(_swl)
    try: _ipc_write_res(job["req"], {"ok": not err, "error": err})
    except Exception as _swl: _swallowed(_swl)

# ───── ایموجی پریمیوم / استیکر / گیف برای سایت ادمین ─────
_TG_MIME = {"tgs": "application/x-tgsticker", "webm": "video/webm", "webp": "image/webp", "mp4": "video/mp4", "gif": "image/gif"}
_TG_CAP = {"tgs": 300 * 1024, "webm": 600 * 1024, "webp": 400 * 1024, "mp4": 2 * 1024 * 1024, "gif": 2 * 1024 * 1024}

def _tg_kind_of(doc):
    return {"application/x-tgsticker": "tgs", "video/webm": "webm", "image/webp": "webp", "video/mp4": "mp4", "image/gif": "gif"}.get(str(getattr(doc, "mime_type", "") or ""), "")

def _tg_alt(doc):
    for a in getattr(doc, "attributes", None) or []:
        al = getattr(a, "alt", None)      # DocumentAttributeSticker / DocumentAttributeCustomEmoji
        if al: return str(al)
    return ""

def _tg_fid(doc, gif=False):
    """Document خام تلگرام → file_id پایروگرام (برای دانلود و ارسال)."""
    from pyrogram.file_id import FileId, FileType
    return FileId(file_type=(FileType.ANIMATION if gif else FileType.STICKER), dc_id=doc.dc_id, media_id=doc.id,
                  access_hash=doc.access_hash, file_reference=doc.file_reference or b"").encode()

def _tg_item(doc, gif=False):
    k = _tg_kind_of(doc)
    return {"key": str(doc.id), "fid": _tg_fid(doc, gif), "emoji": _tg_alt(doc), "kind": k} if k else None

async def _tg_download(app, fid, kind):
    import base64 as _b64
    bio = await app.download_media(fid, in_memory=True)
    b = bio.getvalue()
    if len(b) > _TG_CAP.get(kind, 400 * 1024): return None
    return {"mime": _TG_MIME[kind], "data": _b64.b64encode(b).decode()}

async def _ipc_tg_job(app, job):
    """درخواست‌های سایت ادمین: فایل ایموجی پریمیوم، لیست/محتوای مجموعه‌ها (استیکر/ایموجی/گیف ذخیره‌شده)، ارسال استیکر و گیف.
    در پس‌زمینه اجرا می‌شود تا صف IPC منتظر دانلودها نماند؛ جواب در res_<req>.json."""
    res, t = {"error": ""}, job.get("type")
    try:
        if t == "emoji_files":
            ids = [int(x) for x in (job.get("ids") or [])][:30]
            docs = (await app.invoke(raw.functions.messages.GetCustomEmojiDocuments(document_id=ids))) if ids else []
            out = {}
            for d in docs or []:
                k = _tg_kind_of(d)
                if not k: continue
                try:
                    f = await _tg_download(app, _tg_fid(d), k)
                    if f: out[str(d.id)] = f
                except Exception as _swl: _swallowed(_swl)
            res["items"] = out
        elif t == "tg_sets":
            emoji = job.get("kind") == "emoji"
            r = await app.invoke(raw.functions.messages.GetEmojiStickers(hash=0) if emoji else raw.functions.messages.GetAllStickers(hash=0))
            res["sets"] = [{"id": str(x.id), "ah": str(x.access_hash), "title": x.title, "short": x.short_name, "count": int(x.count or 0)}
                           for x in (getattr(r, "sets", None) or [])]
            if emoji:
                try: res["premium"] = bool(getattr(await app.get_me(), "is_premium", False))
                except Exception as _swl: _swallowed(_swl)
        elif t == "tg_set":
            name, gif, info = str(job.get("name") or ""), False, None
            if name == "recent": docs = getattr(await app.invoke(raw.functions.messages.GetRecentStickers(hash=0)), "stickers", [])
            elif name == "faved": docs = getattr(await app.invoke(raw.functions.messages.GetFavedStickers(hash=0)), "stickers", [])
            elif name == "gifs": docs, gif = getattr(await app.invoke(raw.functions.messages.GetSavedGifs(hash=0)), "gifs", []), True
            else:
                ss = (raw.types.InputStickerSetID(id=int(job["id"]), access_hash=int(job.get("ah") or 0)) if job.get("id")
                      else raw.types.InputStickerSetShortName(short_name=str(job.get("short") or "")[:64]))
                r = await app.invoke(raw.functions.messages.GetStickerSet(stickerset=ss, hash=0))
                docs = r.documents
                info = {"id": str(r.set.id), "ah": str(r.set.access_hash), "title": r.set.title, "short": r.set.short_name,
                        "emoji": bool(getattr(r.set, "emojis", False)), "count": int(r.set.count or 0)}
            res["items"] = [it for it in (_tg_item(d, gif) for d in list(docs or [])[:200]) if it]
            res["set"] = info
        elif t == "tg_files":
            out = {}
            for it in (job.get("items") or [])[:16]:
                k = str(it.get("kind"))
                if k not in _TG_MIME: continue
                try:
                    f = await _tg_download(app, str(it["fid"]), k)
                    if f: out[str(it["key"])] = f
                except Exception as _swl: _swallowed(_swl)
            res["items"] = out
        elif t in ("send_sticker", "send_gif"):
            cid, fid = int(job["chat"]), str(job["fid"])
            async def _go():
                if t == "send_sticker": await app.send_sticker(cid, fid)
                else: await app.send_animation(cid, fid)
            try:
                await _go()
            except Exception as _e1:
                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                async for _d in app.get_dialogs(limit=300): pass
                await _go()
            res["ok"] = True
    except Exception as _e:
        res["error"] = f"{type(_e).__name__}"
    try: _ipc_write_res(job["req"], res)
    except Exception as _swl: _swallowed(_swl)

async def ipc_worker(app, uid, viewer=False):
    os.makedirs(IPC_DIR, exist_ok=True)
    prefix = f"{uid}_"
    _idle_since = time.time()
    while True:
        if viewer:
            # کلاینت موقتِ «مشاهده»: اگه سلف واقعی کاربر روشن شد یا ۳ دقیقه کاری نبود، بسته می‌شه
            if uid in running_clients or uid in _starting or time.time() - _idle_since > 180:
                break
        elif uid not in running_clients or running_clients[uid] is not app:
            break
        try:
            for fn in sorted(os.listdir(IPC_DIR)):
                if not fn.startswith(prefix) or not fn.endswith(".json"):
                    continue
                fp = os.path.join(IPC_DIR, fn)
                try:
                    with open(fp, "r", encoding="utf-8") as f: job = json.load(f)
                except Exception:
                    continue
                try: os.remove(fp)
                except Exception: continue
                _idle_since = time.time()
                try:
                    if job.get("type") == "delete_panel":
                        await delete_panel_message(app, uid, job)
                    elif job.get("type") == "list_chats":
                        # درخواست سایت ادمین: چت‌های این اکانت، صفحه‌ای؛ با پین‌شده‌ها و پوشه‌های خودِ اکانت (فقط خواندن)
                        out, err, folders, _more = [], "", [], False
                        _off = max(0, int(job.get("offset", 0) or 0)); _lim = min(max(1, int(job.get("limit", 10) or 10)), 50); _fid = int(job.get("folder", 0) or 0)
                        def _row(d, pin):
                            c = d.chat
                            title = c.title or " ".join(x for x in (getattr(c, "first_name", None), getattr(c, "last_name", None)) if x) or "بدون نام"
                            _tm = getattr(d, "top_message", None)
                            _lt, _ltx, _lmd, _lo = 0, "", "", False
                            if _tm:
                                try:
                                    _lt = int(_tm.date.timestamp()) if _tm.date else 0
                                    _ltx = (_tm.text or _tm.caption or "").replace("\n", " ")[:80]
                                    _lmd = str(getattr(_tm.media, "name", _tm.media) or "").lower() if getattr(_tm, "media", None) else ""
                                    _lo = bool(_tm.outgoing)
                                except Exception: pass
                            return {"id": c.id, "title": title, "type": str(getattr(c.type, "name", c.type)).lower(),
                                    "username": getattr(c, "username", None) or "", "unread": int(getattr(d, "unread_messages_count", 0) or 0),
                                    "last": _ltx, "lm": _lmd, "lt": _lt, "lo": _lo, "pin": bool(pin)}
                        def _pid(p):
                            _k = type(p).__name__
                            if _k == "InputPeerUser": return p.user_id
                            if _k == "InputPeerChat": return -p.chat_id
                            if _k == "InputPeerChannel": return -1000000000000 - p.channel_id
                            return None
                        async def _get_filters():
                            try:
                                _r = await app.invoke(raw.functions.messages.GetDialogFilters())
                                return [f for f in (getattr(_r, "filters", _r) or []) if type(f).__name__ in ("DialogFilter", "DialogFilterChatlist")]
                            except Exception:
                                return []
                        try:
                            if _fid:
                                # پوشهٔ اختصاصی اکانت: یک‌بار اسکن (با کش ۲ دقیقه‌ای) و بعد صفحه‌بندی از کش
                                _ck = (uid, _fid); _ent = _FCACHE.get(_ck)
                                if _off == 0 or not _ent or time.time() - _ent[0] > 120:
                                    _f = next((x for x in await _get_filters() if int(x.id) == _fid), None)
                                    _rows = []
                                    if _f is not None:
                                        _ex = {_pid(x) for x in (getattr(_f, "exclude_peers", None) or [])}
                                        _pl = [_pid(x) for x in (getattr(_f, "pinned_peers", None) or [])]
                                        _inc = {_pid(x) for x in (getattr(_f, "include_peers", None) or [])} | set(_pl)
                                        _cnt = 0
                                        async for d in app.get_dialogs():
                                            _cnt += 1
                                            if _cnt > 1500: break
                                            c = d.chat
                                            if not c: continue
                                            _t = str(getattr(c.type, "name", c.type)).lower(); _un = int(getattr(d, "unread_messages_count", 0) or 0); _ic = getattr(c, "is_contact", False)
                                            if c.id in _ex: continue
                                            if c.id in _inc: _ok = True
                                            elif getattr(_f, "bots", False) and _t == "bot": _ok = True
                                            elif getattr(_f, "groups", False) and _t in ("group", "supergroup"): _ok = True
                                            elif getattr(_f, "broadcasts", False) and _t == "channel": _ok = True
                                            elif _t == "private" and ((getattr(_f, "contacts", False) and getattr(_f, "non_contacts", False)) or (getattr(_f, "contacts", False) and _ic) or (getattr(_f, "non_contacts", False) and not _ic)): _ok = True
                                            else: _ok = False
                                            if _ok and c.id not in _inc and getattr(_f, "exclude_read", False) and not _un: _ok = False
                                            if _ok: _rows.append(_row(d, c.id in _pl))
                                        _rows.sort(key=lambda r: (_pl.index(r["id"]) if r["pin"] else 10**9))
                                    _FCACHE[_ck] = (time.time(), _rows)
                                    if len(_FCACHE) > 40:
                                        for _k in sorted(_FCACHE, key=lambda k: _FCACHE[k][0])[:20]: _FCACHE.pop(_k, None)
                                    _ent = _FCACHE[_ck]
                                out = _ent[1][_off:_off + _lim]; _more = len(_ent[1]) > _off + _lim
                            else:
                                _n = 0
                                async for d in app.get_dialogs(limit=_off + _lim):   # صفحه‌بندی: فقط همان تعداد لازم از تلگرام خوانده می‌شود
                                    _n += 1
                                    if _n <= _off: continue
                                    if not d.chat: continue
                                    out.append(_row(d, getattr(d, "is_pinned", False)))   # چت‌های پین‌شدهٔ خودِ اکانت (بالای لیست می‌آیند)
                                _more = _n >= _off + _lim
                                if _off == 0:
                                    for f in await _get_filters():   # پوشه‌های ثبت‌شده در خودِ اکانت (اگر نداشته باشد خالی)
                                        _t = f.title; _t = getattr(_t, "text", _t)
                                        folders.append({"id": int(f.id), "title": str(_t)[:40]})
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"chats": out, "error": err, "more": _more, "folders": folders}, f, ensure_ascii=False)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "chat_history":
                        # درخواست سایت ادمین: آخرین پیام‌های یک چت (فقط خواندن؛ پیام‌ها خوانده‌شده نمی‌شوند)
                        out, err = [], ""
                        cid = int(job.get("chat"))
                        lim = max(1, int(job.get("limit", 100)))   # بدون سقف ثابت؛ صفحه‌بندی با before (شناسهٔ پیام) انجام می‌شود
                        _before = int(job.get("before", 0) or 0)
                        async def _msgs():
                            # صفحهٔ اول: از جدیدترین. صفحه‌های بعدی: فقط پیام‌هایی با شناسهٔ «کوچک‌تر از before» (قدیمی‌تر)، مستقیم از GetHistory تلگرام
                            # تا رفتار offset_id پایروگرام باعث تکرار همان ۱۰۰ پیام نشود. فیلتر id < before تکرار را در هر حالتی غیرممکن می‌کند.
                            if not _before:
                                async for m in app.get_chat_history(cid, limit=lim):
                                    yield m
                                return
                            got = None
                            try:
                                peer = await app.resolve_peer(cid)
                                r = await app.invoke(raw.functions.messages.GetHistory(peer=peer, offset_id=_before, offset_date=0, add_offset=0, limit=lim + 1, max_id=0, min_id=0, hash=0))
                                from pyrogram import utils as _pu
                                got = await _pu.parse_messages(app, r)
                            except Exception as _ge:
                                if type(_ge).__name__ in ("PeerIdInvalid", "KeyError", "ValueError", "FloodWait"): raise
                                got = None
                            if got is None:   # جایگزین اگه نسخهٔ پایروگرام parse_messages نداشت
                                got = [m async for m in app.get_chat_history(cid, limit=lim + 1, offset_id=_before)]
                            got = sorted((m for m in got if not getattr(m, "empty", False) and m.id < _before), key=lambda m: -m.id)
                            for m in got[:lim]:
                                yield m
                        async def _hist():
                            rows = []
                            async for m in _msgs():
                                fu = m.from_user
                                who = (" ".join(x for x in (getattr(fu, "first_name", None), getattr(fu, "last_name", None)) if x) if fu else "") or (getattr(m.sender_chat, "title", "") if getattr(m, "sender_chat", None) else "")
                                media = str(getattr(m.media, "name", m.media) or "").lower() if getattr(m, "media", None) else ""
                                sub = ""
                                if media == "sticker" and m.sticker:
                                    sub = "tgs" if m.sticker.is_animated else ("webm" if m.sticker.is_video else "webp")
                                _ao = m.voice if media == "voice" else (m.audio if media == "audio" else None)
                                _adur = int(getattr(_ao, "duration", 0) or 0) if _ao else 0
                                _atl = (str(getattr(_ao, "title", "") or getattr(_ao, "file_name", "") or "")[:80] if media == "audio" and _ao else "")
                                _apf = (str(getattr(_ao, "performer", "") or "")[:80] if media == "audio" and _ao else "")
                                _en = (m.entities if m.text else m.caption_entities) or []
                                ents = [[int(e.offset), int(e.length), str(e.custom_emoji_id)] for e in _en
                                        if e.type == enums.MessageEntityType.CUSTOM_EMOJI and getattr(e, "custom_emoji_id", None)]
                                _rt, _rtx, _rx = 0, "", []
                                try:
                                    _rt = int(getattr(m, "reply_to_message_id", 0) or 0)
                                    _rr = getattr(m, "reply_to_message", None)
                                    if _rr: _rtx = ((_rr.text or _rr.caption or "") or ("📎 " + str(getattr(_rr.media, "name", _rr.media) or "")))[:80]
                                except Exception: pass
                                try:
                                    _rx = [[str(getattr(_r, "emoji", "") or "⭐"), int(getattr(_r, "count", 1) or 1), bool(getattr(_r, "chosen_order", None) is not None)]
                                           for _r in (getattr(getattr(m, "reactions", None), "reactions", None) or [])][:12]
                                except Exception: pass
                                rows.append({"rt": _rt, "rtx": _rtx, "rx": _rx, "id": m.id, "t": int(m.date.timestamp()) if m.date else 0, "out": bool(m.outgoing), "from": who,
                                             "text": (m.text or m.caption or "")[:1500], "media": media, "sub": sub,
                                             "emoji": (m.sticker.emoji if media == "sticker" and m.sticker else "") or "", "ents": ents,
                                             "dur": _adur, "title": _atl, "performer": _apf})
                            return rows
                        try:
                            try:
                                out = await _hist()
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                                async for _d in app.get_dialogs(limit=300): pass   # کش پیر بعد از ری‌استارت ساخته می‌شود
                                out = await _hist()
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"messages": out, "error": err}, f, ensure_ascii=False)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "send_text":
                        # درخواست سایت ادمین: ارسال پیام متنی از طرف این اکانت به یک چت
                        err = ""
                        try:
                            cid = int(job.get("chat")); txt = str(job.get("text", ""))[:4096]
                            _ents = [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=int(_o), length=int(_l), custom_emoji_id=int(_i))
                                     for _o, _l, _i in (job.get("ents") or [])[:100]] or None   # ایموجی پریمیوم
                            if not txt.strip(): raise ValueError("empty")
                            _rep = int(job.get("reply") or 0) or None   # ریپلای روی یک پیام
                            try:
                                await app.send_message(cid, txt, entities=_ents, parse_mode=enums.ParseMode.DISABLED, reply_to_message_id=_rep)
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                                async for _d in app.get_dialogs(limit=300): pass
                                await app.send_message(cid, txt, entities=_ents, parse_mode=enums.ParseMode.DISABLED, reply_to_message_id=_rep)
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"ok": not err, "error": err}, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "msg_action":
                        # درخواست سایت ادمین: ویرایش / فوروارد / پین / آن‌پین / ریاکشن روی یک پیام
                        err = ""
                        try:
                            _act = str(job.get("action", "")); cid = int(job.get("chat")); mid = int(job.get("msg"))
                            async def _do():
                                if _act == "edit":
                                    _txt = str(job.get("text", ""))[:4096]
                                    if not _txt.strip(): raise ValueError("empty")
                                    _en = [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=int(_o), length=int(_l), custom_emoji_id=int(_i))
                                           for _o, _l, _i in (job.get("ents") or [])[:100]] or None
                                    _m = await app.get_messages(cid, mid)
                                    if getattr(_m, "media", None) and not getattr(_m, "text", None):
                                        await app.edit_message_caption(cid, mid, _txt[:1024], parse_mode=enums.ParseMode.DISABLED)
                                    else:
                                        await app.edit_message_text(cid, mid, _txt, entities=_en, parse_mode=enums.ParseMode.DISABLED)
                                elif _act == "forward":
                                    await app.forward_messages(int(job.get("to")), cid, mid)
                                elif _act == "pin":
                                    await app.pin_chat_message(cid, mid, disable_notification=True)
                                elif _act == "unpin":
                                    await app.unpin_chat_message(cid, mid)
                                elif _act == "react":
                                    await app.send_reaction(cid, mid, str(job.get("emoji", "") or "") or None)   # خالی = برداشتن ریاکشن
                                else:
                                    raise ValueError("bad_action")
                            try:
                                await _do()
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError") or str(_e1) in ("empty", "bad_action"): raise
                                async for _d in app.get_dialogs(limit=300): pass
                                await _do()
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"ok": not err, "error": err}, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "chat_action":
                        # درخواست سایت ادمین: عملیات سطح چت (جست‌وجو، خوانده‌شدن، آرشیو، اطلاعات، بلاک، ترک/عضویت، نظرسنجی)
                        err, data = "", {}
                        try:
                            _act = str(job.get("action", ""))
                            async def _do():
                                if _act == "join":
                                    _t = str(job.get("chat", "")).strip()
                                    _ch = await app.join_chat(_t)
                                    _ttl = _ch.title or " ".join(x for x in (getattr(_ch, "first_name", None), getattr(_ch, "last_name", None)) if x) or "بدون نام"
                                    return {"id": _ch.id, "title": _ttl, "type": str(getattr(_ch.type, "name", _ch.type)).lower(), "username": getattr(_ch, "username", None) or ""}
                                cid = int(job.get("chat"))
                                if _act == "search":
                                    _q = str(job.get("q", ""))[:100]; rows = []
                                    async for m in app.search_messages(cid, query=_q, limit=min(max(1, int(job.get("limit", 40))), 100)):
                                        fu = m.from_user
                                        who = (" ".join(x for x in (getattr(fu, "first_name", None), getattr(fu, "last_name", None)) if x) if fu else "") or (getattr(m.sender_chat, "title", "") if getattr(m, "sender_chat", None) else "")
                                        rows.append({"id": m.id, "t": int(m.date.timestamp()) if m.date else 0, "out": bool(m.outgoing), "from": who, "text": (m.text or m.caption or "")[:300]})
                                    return {"results": rows}
                                if _act == "block": await app.block_user(cid)
                                elif _act == "unblock": await app.unblock_user(cid)
                                elif _act == "leave": await app.leave_chat(cid)
                                elif _act == "info":
                                    _c = await app.get_chat(cid)
                                    return {"info": {"id": _c.id, "title": _c.title or " ".join(x for x in (getattr(_c, "first_name", None), getattr(_c, "last_name", None)) if x) or "",
                                                     "type": str(getattr(_c.type, "name", _c.type)).lower(), "username": getattr(_c, "username", None) or "",
                                                     "about": (getattr(_c, "description", None) or getattr(_c, "bio", None) or "")[:500], "members": int(getattr(_c, "members_count", 0) or 0),
                                                     "verified": bool(getattr(_c, "is_verified", False)), "scam": bool(getattr(_c, "is_scam", False)), "restricted": bool(getattr(_c, "is_restricted", False))}}
                                elif _act == "poll":
                                    _opts = [str(x)[:100] for x in (job.get("options") or [])][:10]
                                    if len(_opts) < 2: raise ValueError("bad_poll")
                                    await app.send_poll(cid, str(job.get("question", ""))[:255], _opts, is_anonymous=bool(job.get("anon", True)), allows_multiple_answers=bool(job.get("multi", False)))
                                else:
                                    raise ValueError("bad_action")
                                return {}
                            try:
                                data = await _do()
                            except Exception as _e1:
                                if _act == "join" or type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError") or str(_e1) in ("bad_poll", "bad_action"): raise
                                async for _d in app.get_dialogs(limit=300): pass
                                data = await _do()
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"ok": not err, "error": err, "data": data or {}}, f, ensure_ascii=False)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "delete_msg":
                        # درخواست سایت ادمین: حذف یک پیام از چت (برای همه، تا جایی که تلگرام اجازه بدهد)
                        err = ""
                        try:
                            cid = int(job.get("chat")); mid = int(job.get("msg"))
                            try:
                                await app.delete_messages(cid, mid, revoke=True)
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                                async for _d in app.get_dialogs(): pass
                                await app.delete_messages(cid, mid, revoke=True)
                        except Exception as _e:
                            err = f"{type(_e).__name__}"
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"ok": not err, "error": err}, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "send_media":
                        # درخواست سایت ادمین: ارسال عکس/ویدیو از طرف این اکانت (در پس‌زمینه؛ جواب در res_<req>.json)
                        _tk = asyncio.create_task(_ipc_send_media(app, job))
                        _IPC_TASKS.add(_tk); _tk.add_done_callback(_IPC_TASKS.discard)
                    elif job.get("type") in ("emoji_files", "tg_sets", "tg_set", "tg_files", "send_sticker", "send_gif"):
                        # درخواست سایت ادمین: ایموجی پریمیوم / استیکر / گیف (در پس‌زمینه)
                        _tk = asyncio.create_task(_ipc_tg_job(app, job))
                        _IPC_TASKS.add(_tk); _tk.add_done_callback(_IPC_TASKS.discard)
                    elif job.get("type") == "chat_photo":
                        # درخواست سایت ادمین: عکس پروفایل کوچک یک چت (پیوی/گروه/کانال/ربات) به‌صورت base64
                        res = {"error": "", "mime": "", "data": ""}
                        try:
                            import base64 as _b64
                            cid = int(job.get("chat"))
                            try:
                                ch = await app.get_chat(cid)
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                                async for _d in app.get_dialogs(limit=300): pass
                                ch = await app.get_chat(cid)
                            ph = getattr(ch, "photo", None)
                            if not ph: raise ValueError("no_photo")
                            bio = await app.download_media(ph.small_file_id, in_memory=True)
                            if not bio: raise ValueError("no_photo")
                            res["data"] = _b64.b64encode(bio.getvalue()).decode(); res["mime"] = "image/jpeg"
                        except Exception as _e:
                            res["error"] = f"{type(_e).__name__}: {str(_e)[:60]}" if not isinstance(_e, ValueError) else str(_e)
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump(res, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "get_media":
                        # درخواست سایت ادمین: دانلود یک رسانه (عکس/ویدیو/گیف/استیکر/ویس/موزیک) به‌صورت base64 (سقف ۱۵ مگابایت)
                        res = {"error": "", "mime": "", "data": ""}
                        try:
                            import base64 as _b64
                            cid = int(job.get("chat")); mid = int(job.get("msg"))
                            try:
                                msg = await app.get_messages(cid, mid)
                            except Exception as _e1:
                                if type(_e1).__name__ not in ("PeerIdInvalid", "KeyError", "ValueError"): raise
                                async for _d in app.get_dialogs(limit=300): pass
                                msg = await app.get_messages(cid, mid)
                            obj = msg.photo or msg.video or msg.animation or msg.sticker or msg.video_note or msg.voice or msg.audio
                            if not obj: raise ValueError("no_media")
                            if getattr(obj, "file_size", 0) and obj.file_size > 15 * 1024 * 1024: raise ValueError("too_big")
                            if msg.photo: mime = "image/jpeg"
                            elif msg.voice: mime = getattr(obj, "mime_type", None) or "audio/ogg"
                            elif msg.audio: mime = getattr(obj, "mime_type", None) or "audio/mpeg"
                            elif msg.sticker: mime = "video/webm" if msg.sticker.is_video else ("application/x-tgsticker" if msg.sticker.is_animated else "image/webp")
                            else: mime = getattr(obj, "mime_type", None) or "video/mp4"
                            # استیکر متحرک (tgs) هم برگردانده می‌شود؛ مرورگر با lottie نمایش می‌دهد
                            bio = await app.download_media(msg, in_memory=True)
                            res["data"] = _b64.b64encode(bio.getvalue()).decode(); res["mime"] = mime
                        except Exception as _e:
                            res["error"] = f"{type(_e).__name__}: {str(_e)[:60]}" if not isinstance(_e, ValueError) else str(_e)
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump(res, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                    elif job.get("type") == "fj_check":
                        s = USER_SETTINGS.get(uid, {})
                        missing = await check_force_join_missing(app, s, int(job["user"]))
                        with open(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), "w", encoding="utf-8") as f:
                            json.dump({"joined": not missing}, f)
                        os.replace(os.path.join(IPC_DIR, f"res_{job['req']}.json.tmp"), os.path.join(IPC_DIR, f"res_{job['req']}.json"))
                except Exception as e:
                    _bug(f"[IPC] {e!r}")
        except Exception as _swl:
            _swallowed(_swl)
        await asyncio.sleep(0.4)

_CLOCK_DIGIT_MAP = {}
for _fid, _digits in FONTS.items():
    for _i, _ch in enumerate(_digits): _CLOCK_DIGIT_MAP[ord(_ch)] = str(_i)
_CLOCK_SHAPE_RE = re.compile(r"^\d{1,2}[^\w]{1,3}\d{2}$")
def _is_clock_text(t):
    """آیا این متن یک «ساعت» است؟ (با هر فونت/دو‌نقطه‌ای که ربات می‌سازد: ۱۲:۴۵، 𝟏𝟐⦂𝟒𝟓، ¹²:⁴⁵ ...)"""
    import unicodedata
    n = str(t or "").translate(_CLOCK_DIGIT_MAP)
    n = unicodedata.normalize("NFKC", n).translate(_CLOCK_DIGIT_MAP)
    n = re.sub(r"\s*(?:AM|PM)\s*$", "", n.strip(), flags=re.I).strip()
    return bool(_CLOCK_SHAPE_RE.match(n))

def _strip_clock_from_last(last):
    """فامیل فعلی را برمی‌گرداند بدون بخش ساعت (اگه ساعتی از قبل توش باشد)."""
    last = (last or "").strip()
    if not last: return ""
    if " | " in last:
        head, _, tail = last.rpartition(" | ")
        if _is_clock_text(tail): return head.strip()
        return last
    return "" if _is_clock_text(last) else last

# ───────────────────── فونت چرخشی اسم ─────────────────────
# فقط «نام» (first name) با فونت‌های یونیکد مختلف عوض می‌شود؛ فامیل و ساعت اسم دست‌نخورده می‌مانند.
def _mk_cp_style(up, lo, dg=None, exc=None):
    m = {}
    for i in range(26):
        m[ord("A") + i] = chr(up + i)
        m[ord("a") + i] = chr(lo + i)
    if dg is not None:
        for i in range(10): m[ord("0") + i] = chr(dg + i)
    for k, v in (exc or {}).items(): m[ord(k)] = v
    return m

_NF_SMALLCAPS = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"
_NAME_STYLES = [
    {},                                                                                              # ساده
    _mk_cp_style(0x1D400, 0x1D41A, 0x1D7CE),                                                         # بولد
    _mk_cp_style(0x1D434, 0x1D44E, None, {"h": "ℎ"}),                                                # ایتالیک
    _mk_cp_style(0x1D468, 0x1D482, 0x1D7CE),                                                         # بولد ایتالیک
    _mk_cp_style(0x1D49C, 0x1D4B6, None, {"B": "ℬ", "E": "ℰ", "F": "ℱ", "H": "ℋ", "I": "ℐ", "L": "ℒ", "M": "ℳ", "R": "ℛ", "e": "ℯ", "g": "ℊ", "o": "ℴ"}),   # اسکریپت
    _mk_cp_style(0x1D4D0, 0x1D4EA, 0x1D7CE),                                                         # بولد اسکریپت
    _mk_cp_style(0x1D504, 0x1D51E, None, {"C": "ℭ", "H": "ℌ", "I": "ℑ", "R": "ℜ", "Z": "ℨ"}),       # فراکتور
    _mk_cp_style(0x1D56C, 0x1D586, 0x1D7CE),                                                         # بولد فراکتور
    _mk_cp_style(0x1D538, 0x1D552, 0x1D7D8, {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}),   # دابل‌استراک
    _mk_cp_style(0x1D5A0, 0x1D5BA, 0x1D7E2),                                                         # سنس
    _mk_cp_style(0x1D5D4, 0x1D5EE, 0x1D7EC),                                                         # سنس بولد
    _mk_cp_style(0x1D608, 0x1D622, 0x1D7E2),                                                         # سنس ایتالیک
    _mk_cp_style(0x1D63C, 0x1D656, 0x1D7EC),                                                         # سنس بولد ایتالیک
    _mk_cp_style(0x1D670, 0x1D68A, 0x1D7F6),                                                         # مونو
    _mk_cp_style(0xFF21, 0xFF41, 0xFF10),                                                            # فول‌ویدث
    {**_mk_cp_style(0x24B6, 0x24D0), ord("0"): "⓪", **{ord(str(i)): chr(0x2460 + i - 1) for i in range(1, 10)}},   # دایره‌ای
    {ord("a") + i: _NF_SMALLCAPS[i] for i in range(26)},    # اسمال‌کپس (فقط حروف کوچک)
]
_NAME_UNSTYLE = {}
for _st in _NAME_STYLES:
    for _src, _dst in _st.items():
        _NAME_UNSTYLE.setdefault(ord(_dst), chr(_src))
_AR_NOJOIN = set("اأإآدذرزژوؤءة")

def _is_ar_letter(ch):
    o = ord(ch)
    return 0x0620 <= o <= 0x06D3 and not (0x064B <= o <= 0x065F) and o != 0x0640 and o != 0x0670

def unstyle_name(text):
    """هر نامی که با یکی از فونت‌های بالا (یا کشیده‌نویسی) نوشته شده را به شکل ساده برمی‌گرداند."""
    return str(text or "").replace("ـ", "").translate(_NAME_UNSTYLE).strip()

def style_name(text, idx):
    """نام را با فونت شماره‌ی idx می‌سازد. حروف لاتین → فونت یونیکد؛ حروف فارسی/عربی → کشیده‌نویسی (ـ) با سه حالت چرخشی."""
    st = _NAME_STYLES[idx % len(_NAME_STYLES)]
    lvl = idx % 3
    def build(level):
        out = []
        chars = list(text)
        for i, ch in enumerate(chars):
            out.append(st.get(ord(ch), ch))
            if level and _is_ar_letter(ch) and ch not in _AR_NOJOIN and i + 1 < len(chars) and _is_ar_letter(chars[i + 1]):
                out.append("ـ" * level)
        return "".join(out)
    res = build(lvl)
    while len(res) > 64 and lvl > 0:
        lvl -= 1; res = build(lvl)
    return res[:64] if res.strip() else text

async def online_keeper(app, uid):
    """همیشه آنلاین: حلقه‌ی مستقل (تا خطا یا خواب بقیه‌ی بخش‌ها جلوش را نگیرد). هر ~۴۰ ثانیه وضعیت آنلاین را تازه می‌کند."""
    await asyncio.sleep(3 + (uid % 10))
    fails = 0
    while True:
        if uid not in running_clients or running_clients[uid] is not app: break
        try:
            if getattr(app, "is_connected", True) and load_user(uid).get("always_online_status"):
                await app.invoke(raw.functions.account.UpdateStatus(offline=False))
                fails = 0
        except FloodWait as e:
            await asyncio.sleep(e.value + 2)
        except Exception as e:
            fails += 1
            if fails in (1, 5) or fails % 50 == 0:
                _bug(f"[ONLINE] {uid}: {e!r}")
        await asyncio.sleep(40)

# ───── پیام‌های زمان‌دار: ذخیره در دیتابیس (data/users/<uid>.json → scheduled_msgs)، ارسال سر ساعت، حذف بعد از ارسال ─────
SCHEDULE_MAX_PENDING = 100
SCHEDULE_MAX_DELAY = 365 * 86400
_SCHED_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_SCHED_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "ثانیه": 1, "دقیقه": 60, "ساعت": 3600, "روز": 86400}

def _parse_schedule_delay(tok):
    """'60' / '90s' / '10m' / '2h' / '1d' (ارقام فارسی و واحدهای فارسی هم قبول است) → ثانیه؛ نامعتبر = None."""
    m = re.fullmatch(r"(\d+)\s*(s|m|h|d|ثانیه|دقیقه|ساعت|روز)?", (tok or "").translate(_SCHED_DIGITS).strip().lower())
    if not m: return None
    secs = int(m.group(1)) * _SCHED_UNITS[m.group(2) or ""]
    return secs if 0 <= secs <= SCHEDULE_MAX_DELAY else None

def _schedule_remove(uid, sid):
    """بعد از ارسال (یا رها کردن بعد از خطاهای مکرر) پیام را از دیتابیس پاک می‌کند."""
    db = load_db()
    u = db.get(str(uid))
    if isinstance(u, dict) and isinstance(u.get("scheduled_msgs"), dict) and sid in u["scheduled_msgs"]:
        del u["scheduled_msgs"][sid]
        if not u["scheduled_msgs"]:
            u.pop("scheduled_msgs", None)
        save_db(db)

async def _send_scheduled_item(app, item):
    ents = [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=int(e["offset"]), length=int(e["length"]), custom_emoji_id=int(e["custom_emoji_id"]))
            for e in (item.get("entities") or [])]
    if ents: await app.send_message(item["chat_id"], item["text"], entities=ents, parse_mode=enums.ParseMode.DISABLED)
    else: await app.send_message(item["chat_id"], item["text"])

async def scheduled_sender(app, uid):
    """حلقه‌ی مستقل ارسال پیام‌های زمان‌دار: هر ۲ ثانیه دیتابیس همین کاربر را چک می‌کند و پیام‌هایی که وقتشان رسیده را می‌فرستد."""
    await asyncio.sleep(4 + (uid % 7))
    fails = {}      # sid -> (تعداد خطا، زمان تلاش بعدی)
    while True:
        if uid not in running_clients or running_clients[uid] is not app: break
        try:
            if getattr(app, "is_connected", True):
                items = load_user(uid).get("scheduled_msgs") or {}
                now = time.time()
                due = sorted((v.get("send_at", 0), k) for k, v in items.items() if isinstance(v, dict) and v.get("send_at", 0) <= now)
                for _, sid in due:
                    n_fail, retry_at = fails.get(sid, (0, 0))
                    if retry_at > now: continue
                    try:
                        await _send_scheduled_item(app, items[sid])
                    except FloodWait as e:
                        fails[sid] = (n_fail, time.time() + e.value + 1)
                        continue
                    except Exception as e:
                        n_fail += 1
                        if n_fail >= 5:
                            _bug(f"[SCHEDULE] {uid}: ارسال پیام زمان‌دار {n_fail} بار شکست خورد و حذف شد: {e!r}")
                            fails.pop(sid, None)
                            _schedule_remove(uid, sid)
                        else:
                            fails[sid] = (n_fail, time.time() + 15 * n_fail)
                        continue
                    fails.pop(sid, None)
                    _schedule_remove(uid, sid)
        except Exception as e:
            _swallowed(e)
        await asyncio.sleep(2)

# ───── تبچی: حلقه‌ی مستقل (هیچ‌کدوم از قابلیت‌های دیگه مثل ساعت/بیو/FloodWaitشون مانع ارسال بنر نمی‌شن) ─────
# ───── ذخیره‌ی فیزیکی مدیای بنر/منشی (data/media/<uid>/...) هم‌زمان با ثبت؛ با HF هم همگام می‌شه ─────
MEDIA_MAX_BYTES = 25 * 1024 * 1024
_MEDIA_EXT = {"photo": ".jpg", "video": ".mp4", "animation": ".mp4", "audio": ".mp3", "voice": ".ogg", "video_note": ".mp4", "sticker": ".webp"}

async def _persist_media(app, uid, tag, media_type, file_id, obj=None):
    """مدیا رو همون لحظه دانلود و توی data/media/<uid>/ نگه می‌داره؛ خروجی مسیر فایل یا None (فایل خیلی بزرگ/خطا)."""
    try:
        size = int(getattr(obj, "file_size", 0) or 0)
        if size and size > MEDIA_MAX_BYTES: return None
        ext = os.path.splitext(getattr(obj, "file_name", "") or "")[1] or _MEDIA_EXT.get(media_type, "")
        d = os.path.join("data", "media", str(uid))
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, f"{tag}{ext}")
        path = await app.download_media(file_id, file_name=target)
        if not path or not os.path.isfile(path): return None
        if os.path.abspath(path) != os.path.abspath(target):
            shutil.move(path, target)
            path = target
        try: mark_file_dirty(path)
        except Exception as _swl: _swallowed(_swl)
        return path.replace(os.sep, "/")
    except Exception as e:
        _bug(f"[MEDIA] ذخیره‌ی مدیا برای {uid} شکست خورد: {e!r}")
        return None

def _remove_media_file(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
            mark_file_dirty(path, deleted=True)
    except Exception as _swl: _swallowed(_swl)

async def _send_media(app, chat_id, media_type, file_id, path, **kw):
    """اول با file_id می‌فرسته؛ اگه نشد از فایل ذخیره‌شده آپلود می‌کنه."""
    send_func = getattr(app, f"send_{media_type}")
    try:
        return await send_func(chat_id, file_id, **kw)
    except FloodWait:
        raise
    except Exception as e:
        if path and os.path.isfile(path):
            _bug(f"[MEDIA] ارسال با file_id شکست خورد ({e!r})؛ از فایل ذخیره‌شده آپلود می‌شه")
            return await send_func(chat_id, path, **kw)
        raise

async def _relay_banner_via_bot(app, chat_id, text, raw_ents):
    """متن + ایموجی پریمیوم رو از طریق ربات پنل (via @bot) می‌فرسته؛ خروجی: آپدیت تلگرام یا None اگه ربات جوابی نداد."""
    ents = sorted(raw_ents, key=lambda e: int(e["offset"]))
    ent_str = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in ents)
    query = f"raw_ent|{ent_str}|{text}"
    if len(query) > 250:      # محدودیت ۲۵۶ کاراکتری کوئری اینلاین
        token = stash_psend_text(json.dumps({"ents": ent_str, "text": text}, ensure_ascii=False))
        query = f"raw_ent|§ref§{token}|-" if token else None
    if not query: return None
    results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, query)
    if results and results.results:
        return await app.send_inline_bot_result(chat_id, results.query_id, results.results[0].id)
    return None

async def _relay_banner_photo_via_bot(app, chat_id, path, text, raw_ents, **kw):
    """عکس + کپشنِ حاوی ایموجی پریمیوم رو توی «یک پیام» از طریق ربات پنل می‌فرسته (عکس از فایل ذخیره‌شده‌ی data/media)؛ ناموفق = None."""
    if not path or not os.path.isfile(path): return None
    ents = sorted(raw_ents, key=lambda e: int(e["offset"]))
    ent_str = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in ents)
    token = stash_psend_text(json.dumps({"file": os.path.abspath(path), "ents": ent_str, "text": text}, ensure_ascii=False))
    if not token: return None
    results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"raw_med|§ref§{token}|-")
    if results and results.results:
        return await app.send_inline_bot_result(chat_id, results.query_id, results.results[0].id, **kw)
    return None

# ───────────── سین‌زن خودکار (فقط پیوی: مخاطبین / غریبه‌ها) ─────────────
# با آمدن هر پیام از طرف مخاطب/غریبه «کل آن چت» سین می‌خورد. خواندن در پس‌زمینه و یکی‌یکی برای هر چت انجام می‌شود
# (هندلرها معطل نمی‌شوند ، پیام‌های پشت‌سرهم یک درخواست می‌شوند ، FloodWait هم کل کار را نمی‌خواباند).
_SEEN_ST = {}
_SEEN_CONTACTS = {}

async def _seen_worker(app, uid, cid, st):
    try:
        while st["max"] > st["done"]:
            target = st["max"]
            try:
                await app.read_chat_history(cid, max_id=target)
            except FloodWait: raise
            except Exception as _e1:
                try:   # راه دوم: درخواست خام تلگرام
                    _peer = await app.resolve_peer(cid)
                    await app.invoke(raw.functions.messages.ReadHistory(peer=_peer, max_id=target))
                except FloodWait: raise
                except Exception as _e2:
                    _bug(f"[AUTO-SEEN] {cid}: {_e1!r} / {_e2!r}")
            st["done"] = target
            await asyncio.sleep(0.3)
    except FloodWait as e:
        await asyncio.sleep(min(int(e.value) + 1, 120))
        st["done"] = 0   # بعد از صبر دوباره تلاش می‌شود (در پیام بعدی)
    except Exception as _swl:
        _swallowed(_swl)
    finally:
        st["run"] = False

def seen_enqueue(app, uid, cid, msg_id):
    key = (uid, cid)
    st = _SEEN_ST.get(key)
    if st is None:
        if len(_SEEN_ST) > 3000:
            for _k in [k for k, v in _SEEN_ST.items() if not v["run"]][:1500]: _SEEN_ST.pop(_k, None)
        st = _SEEN_ST[key] = {"max": 0, "done": 0, "run": False}
    if msg_id > st["max"]: st["max"] = msg_id
    if not st["run"]:
        st["run"] = True
        asyncio.get_event_loop().create_task(_seen_worker(app, uid, cid, st))

async def _seen_is_contact(app, uid, u):
    """مخاطب بودن: اول فلگ خود تلگرام روی پیام؛ اگر نبود/False بود با لیست مخاطبین (کش ۱۰ دقیقه‌ای) دوباره چک می‌شود."""
    if getattr(u, "is_contact", None): return True
    ent = _SEEN_CONTACTS.get(uid)
    if ent is None or time.time() - ent[0] > 600:
        try:
            ids = {x.id for x in (await app.get_contacts())}
            ent = _SEEN_CONTACTS[uid] = (time.time(), ids)
        except Exception as _swl:
            _swallowed(_swl)
            ent = _SEEN_CONTACTS[uid] = (time.time() - 540, ent[1] if ent else set())   # ۱ دقیقه بعد دوباره امتحان می‌شود
    return u.id in ent[1]

async def _save_banner_to_saved(app, chat_id, msg_id, banner, via_bot):
    """بنر رو برای حالت «فور» توی Saved Messages نگه می‌داره؛ خروجی: (chat_id, message_id). بدون ربات و بدون via @bot، فقط با خود اکانت:
    - پیام اصلی از طریق ربات نیست → فوروارد واقعی (هدر فوروارد و ایموجی‌ها دست‌نخورده می‌مونن)
    - پیام اصلی via @bot بوده (فوروارد ایموجی پریمیومش رو حفظ نمی‌کنه) → خود اکانت متن/مدیا رو با entityها توی Saved Messages می‌فرسته."""
    if not via_bot:
        try:
            fw = await app.forward_messages("me", chat_id, msg_id)
            if isinstance(fw, list): fw = fw[0]
            return "me", fw.id
        except Exception as e:
            _bug(f"[TABCHI] فوروارد بنر به Saved Messages شکست خورد (ارسال با اکانت جایگزین می‌شه): {e!r}")
    text = banner.get("text", "") or ""
    ents = [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=int(e["offset"]), length=int(e["length"]), custom_emoji_id=int(e["custom_emoji_id"]))
            for e in sorted((banner.get("entities") or []), key=lambda e: int(e["offset"]))] or None
    mt, fid = banner.get("media_type"), banner.get("file_id")
    try:
        if mt and fid:
            mp = banner.get("media_path")
            if mt in ("sticker", "video_note"): m = await _send_media(app, "me", mt, fid, mp)
            elif ents: m = await _send_media(app, "me", mt, fid, mp, caption=text, caption_entities=ents, parse_mode=enums.ParseMode.DISABLED)
            else: m = await _send_media(app, "me", mt, fid, mp, caption=text)
        elif ents:
            m = await app.send_message("me", text, entities=ents, parse_mode=enums.ParseMode.DISABLED)
        else:
            m = await app.send_message("me", text)
        return "me", m.id
    except Exception as e:
        _bug(f"[TABCHI] ارسال بنر به Saved Messages با اکانت شکست خورد (copy جایگزین می‌شه): {e!r}")
    saved = await app.copy_message("me", chat_id, msg_id)
    return "me", saved.id

async def _send_tabchi_banner(app, banner, chat_id, is_premium, emap=None):
    if banner.get("mode") == "فور":
        # ۱) فوروارد مستقیم از پیام اصلی (هدر فورواردِ واقعی)؛ ۲) فوروارد از نسخه‌ی ذخیره‌شده توی Saved Messages
        sources = []
        if banner.get("origin_chat_id") and banner.get("origin_msg_id") and not banner.get("is_group"):
            sources.append((banner["origin_chat_id"], banner["origin_msg_id"]))
        sources.append((banner.get("source_chat_id"), banner.get("saved_msg_ids") if banner.get("is_group") else banner.get("source_msg_id")))
        for src_chat, src_ids in sources:
            if src_chat is None or not src_ids: continue
            try:
                await app.forward_messages(chat_id, src_chat, src_ids)
                return
            except FloodWait:
                raise
            except Exception as e:
                _bug(f"[TABCHI] فوروارد بنر از {src_chat} به {chat_id} شکست خورد: {e!r}")
        _bug(f"[TABCHI] فوروارد بنر به {chat_id} ممکن نشد؛ به‌صورت کپی ارسال می‌شه.")
    text = banner.get("text", "") or ""
    raw_ents = sorted((banner.get("entities") or []), key=lambda e: int(e["offset"]))
    if not raw_ents and emap and not banner.get("media_type") and not banner.get("is_group"):
        # بنرهای قدیمی/بدون entity: تریگرهای ثبت‌شده‌ی ایموجی پریمیوم همین‌جا تبدیل می‌شن
        t2, e2, _only, hit = analyze_premium_text(text, None, emap, True)
        if hit: text, raw_ents = t2, e2
    entities = [MessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=int(e["offset"]), length=int(e["length"]), custom_emoji_id=int(e["custom_emoji_id"])) for e in raw_ents] or None

    if banner.get("is_group"):
        from pyrogram.types import InputMediaPhoto, InputMediaVideo, InputMediaDocument, InputMediaAudio, InputMediaAnimation
        media_cls = {"photo": InputMediaPhoto, "video": InputMediaVideo, "document": InputMediaDocument, "audio": InputMediaAudio, "animation": InputMediaAnimation}
        items = [it for it in banner.get("group_items", []) if media_cls.get(it["type"])]
        if items:
            try:
                await app.send_media_group(chat_id, [media_cls[it["type"]](it["file_id"], caption=it.get("caption") or "") for it in items])
            except FloodWait:
                raise
            except Exception as e:
                if all(it.get("path") and os.path.isfile(it["path"]) for it in items):
                    _bug(f"[MEDIA] ارسال آلبوم با file_id شکست خورد ({e!r})؛ از فایل‌های ذخیره‌شده آپلود می‌شه")
                    await app.send_media_group(chat_id, [media_cls[it["type"]](it["path"], caption=it.get("caption") or "") for it in items])
                else:
                    raise
        return

    if banner.get("media_type") and banner.get("file_id"):
        mt, fid, mp = banner["media_type"], banner["file_id"], banner.get("media_path")
        if mt in ("sticker", "video_note"):      # این دو نوع کپشن ندارن
            await _send_media(app, chat_id, mt, fid, mp)
        elif entities and not is_premium and text:
            # اکانت بدون پرمیوم نمی‌تونه ایموجی پریمیوم رو توی کپشن بفرسته
            if mt == "photo":   # عکس + کپشن توی «یک پیام» از طریق ربات
                try:
                    if await _relay_banner_photo_via_bot(app, chat_id, mp, text, raw_ents): return
                except FloodWait:
                    raise
                except Exception as e:
                    _bug(f"[TABCHI] ارسال عکس+کپشن از طریق ربات شکست خورد (جدا ارسال می‌شه): {e!r}")
            # بقیه‌ی مدیاها (یا اگه ربات نشد): مدیا بدون کپشن، بلافاصله متن با ایموجی پریمیوم از طریق ربات
            await _send_media(app, chat_id, mt, fid, mp)
            await asyncio.sleep(1)
            sent = False
            try:
                sent = bool(await _relay_banner_via_bot(app, chat_id, text, raw_ents))
            except FloodWait:
                raise
            except Exception as e:
                _bug(f"[TABCHI] رله‌ی متن بنر مدیادار از طریق ربات شکست خورد: {e!r}")
            if not sent:
                await app.send_message(chat_id, text, parse_mode=enums.ParseMode.DISABLED)
        elif entities:
            await _send_media(app, chat_id, mt, fid, mp, caption=text, caption_entities=entities, parse_mode=enums.ParseMode.DISABLED)
        else:
            await _send_media(app, chat_id, mt, fid, mp, caption=text)
        return

    if entities and not is_premium:
        # اکانت پرمیوم واقعی نداره؛ برای حفظ ایموجی پریمیوم از طریق ربات پنل رله می‌کنیم
        sent, why = False, ""
        for attempt in range(2):
            try:
                sent = bool(await _relay_banner_via_bot(app, chat_id, text, raw_ents))
                if sent: break
                why = "ربات پنل به درخواست اینلاین جوابی نداد (نتیجه‌ی خالی)"
            except FloodWait:
                raise
            except Exception as e:
                why = f"{type(e).__name__}: {str(e)[:140]}"
                _bug(f"[TABCHI] رله از طریق ربات پنل شکست خورد (تلاش {attempt + 1}): {e!r}")
            if attempt == 0: await asyncio.sleep(2)
        if not sent:
            _bug(f"[TABCHI] رله از طریق ربات برای چت {chat_id} انجام نشد ({why}); متن ساده ارسال شد.")
            await app.send_message(chat_id, text, parse_mode=enums.ParseMode.DISABLED)
        return

    if entities:
        await app.send_message(chat_id, text, entities=entities, parse_mode=enums.ParseMode.DISABLED)
    else:
        await app.send_message(chat_id, text)

async def tabchi_sender(app, uid):
    await asyncio.sleep(3 + (uid % 5))
    last_sent = {}          # "شماره بنر:چت" -> زمان آخرین ارسال
    first_pass = True       # بعد از هر ری‌استارت، بنرها فوراً پشت‌سرهم ارسال نشن؛ از همین لحظه شمارش شروع بشه
    while True:
        if uid not in running_clients or running_clients[uid] is not app: break
        try:
            if getattr(app, "is_connected", True):
                u = load_user(uid)
                banners = u.get("tabchi_banners") or {}
                if first_pass:
                    for bnum, banner in banners.items():
                        for cid in (banner.get("targets") or {}): last_sent.setdefault(f"{bnum}:{cid}", time.time())
                    first_pass = False
                if u.get("tabchi_status"):
                    antirip = u.get("tabchi_antirip", True)
                    is_premium = bool(USER_SETTINGS.get(uid, {}).get("is_real_premium", False))
                    emap = (u.get("premium_emoji_map") or {}) if u.get("premium_emoji_status") else {}
                    sent_this_tick = set()
                    for bnum in sorted(banners.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
                        banner = banners[bnum]
                        for chat_id_str, tinfo in list((banner.get("targets") or {}).items()):
                            try:
                                interval = int(tinfo["interval"] if isinstance(tinfo, dict) else tinfo)
                            except Exception:
                                continue
                            key = f"{bnum}:{chat_id_str}"
                            if time.time() - last_sent.get(key, 0) < max(interval, 30): continue
                            if antirip and chat_id_str in sent_this_tick:
                                await asyncio.sleep(3)  # ضد ریپ: پله‌ای فرستادن به‌جای هم‌زمان
                            try:
                                await _send_tabchi_banner(app, banner, int(chat_id_str), is_premium, emap)
                                last_sent[key] = time.time()
                                sent_this_tick.add(chat_id_str)
                            except FloodWait as e:
                                await asyncio.sleep(e.value + 1)
                            except Exception as e:
                                last_sent[key] = time.time() - max(interval, 30) + 30   # ۳۰ ثانیه‌ی دیگه دوباره تلاش می‌شه
                                _bug(f"[TABCHI] {uid}: خطا در ارسال بنر {bnum} به {chat_id_str}: {e!r}")
        except Exception as e:
            _swallowed(e)
        await asyncio.sleep(2)

async def background_tasks(app, uid):
    last_clock_time = None
    last_bio_time = None
    await asyncio.sleep((uid % 20) / 10)   # پخش‌کردن بار: همه‌ی کاربران در یک ثانیه‌ی مشخص کار نکنند
    while True:
        if uid not in running_clients or running_clients[uid] is not app: break
        if not getattr(app, "is_connected", True):
            await asyncio.sleep(1); continue
            
        try:
            db_u = load_user(uid)   # فقط فایل همین کاربر (سبک)
            settings = USER_SETTINGS.get(uid, {})
            now = get_iran_time()
            time_str = now.strftime("%I:%M" if db_u.get("clock_12h", False) else "%H:%M")
            
            clock_status = db_u.get("clock_status", False)
            bio_clock_status = db_u.get("bio_clock_status", False)
            c_font = db_u.get("font", 1)
            b_font = db_u.get("bio_font", 1)
            c_colon = db_u.get("clock_colon", 0)
            
            # ─── مینی‌اپ: درخواست تغییر پروفایل (نام / بیو / یوزرنیم / عکس) — کاملاً جدا از بقیه؛ هر خطا فقط همین درخواست را «ناموفق» می‌کند ───
            # ─── بعد از هر استارتِ سلف: اسم / یوزرنیم / بیو واقعیِ حساب یک‌بار چک و در دیتابیس ذخیره می‌شود ───
            if not settings.get("profile_snapshot_done"):
                try:
                    _sme = await app.get_me()
                    _sabout = ""
                    try: _sabout = ((await app.invoke(raw.functions.users.GetFullUser(id=await app.resolve_peer("me")))).full_user.about or "").strip()
                    except Exception as _swl: _swallowed(_swl)
                    _sname = unstyle_name(_sme.first_name or "") if (db_u.get("name_font_status") or db_u.get("name_font_applied")) else (_sme.first_name or "").strip()
                    _sun = ("@" + _sme.username) if getattr(_sme, "username", None) else "—"
                    from db_store import update_user as _upd_user_s
                    def _snap(cur, _n=_sname, _u=_sun, _b=_sabout):
                        cur["profile_saved_name"] = _n
                        cur["profile_saved_username"] = _u
                        cur["profile_saved_bio"] = _b or "—"
                    _upd_user_s(uid, _snap)
                    settings["profile_snapshot_done"] = True
                except FloodWait as e: await asyncio.sleep(e.value + 2)
                except Exception as _swl:
                    _swallowed(_swl)
                    settings["profile_snapshot_tries"] = settings.get("profile_snapshot_tries", 0) + 1
                    if settings["profile_snapshot_tries"] >= 3: settings["profile_snapshot_done"] = True

            # درخواستی که قبل از ری‌استارت اعمال شده (id ذخیره‌شده در دیتابیس) یا قدیمی (بیش از ۳ دقیقه) دوباره اعمال نمی‌شود
            _preq = db_u.get("profile_req")
            _preq_old = isinstance(_preq, dict) and (
                db_u.get("profile_req_done_id") == _preq.get("id")
                or (time.time() - float(_preq.get("ts", 0) or 0)) > 180)
            if isinstance(_preq, dict) and _preq.get("id") and not _preq_old and settings.get("profile_req_done") != _preq["id"]:
                settings["profile_req_done"] = _preq["id"]
                try:
                    from db_store import update_user as _upd_user_d
                    _upd_user_d(uid, lambda cur, _i=_preq["id"]: cur.__setitem__("profile_req_done_id", _i))   # قبل از اعمال ذخیره می‌شود تا ری‌استارت دوباره اعمالش نکند
                except Exception as _pe: _swallowed(_pe)
                _pok, _pmsg, _psave = False, "ناموفق؛ دوباره امتحان کن", {}
                _ptmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "profile_tmp", f"{int(uid)}.jpg")
                try:
                    _pf = str(_preq.get("field") or "")
                    if _pf == "name":
                        _fn = str(_preq.get("first") or "").strip()[:64]
                        if not _fn: raise ValueError("EMPTY")
                        await app.update_profile(first_name=_fn)   # فقط نام؛ فامیل و ساعتِ جلوی فامیل دست‌نخورده می‌ماند
                        settings["base_first_name"] = _fn
                        _psave = {"profile_saved_name": _fn, "_nf_base": _fn}; _pok, _pmsg = True, "نام تغییر کرد"
                    elif _pf == "bio":
                        _bt = str(_preq.get("value") or "").strip()[:70]
                        await app.update_profile(bio=_bt)
                        settings["base_bio"] = _bt
                        _psave = {"profile_saved_bio": _bt or "—"}; _pok, _pmsg = True, "بیو تغییر کرد"
                    elif _pf == "username":
                        _un = str(_preq.get("value") or "").replace("@", "").strip()
                        await app.set_username(_un)
                        _psave = {"profile_saved_username": "@" + _un}; _pok, _pmsg = True, "یوزرنیم تغییر کرد"
                    elif _pf == "photo":
                        if not os.path.exists(_ptmp): raise FileNotFoundError("NOFILE")
                        await app.set_profile_photo(photo=_ptmp)
                        _pok, _pmsg = True, "عکس پروفایل تغییر کرد"
                    else:
                        _pmsg = "عملیات نامعتبر"
                except FloodWait as _pe:
                    _pmsg = f"تلگرام محدودیت گذاشته؛ {int(_pe.value)} ثانیه‌ی دیگر امتحان کن"
                except FileNotFoundError:
                    _pmsg = "عکس پیدا نشد؛ دوباره انتخاب کن"
                except ValueError:
                    _pmsg = "نام نمی‌تواند خالی باشد"
                except Exception as _pe:
                    _es = str(_pe).upper()
                    if "OCCUPIED" in _es or "TAKEN" in _es: _pmsg = "این یوزرنیم قبلاً ثبت شده"
                    elif "INVALID" in _es or "NOT_MODIFIED" in _es: _pmsg = "مقدار نامعتبر است یا تغییری نکرده"
                    else: _pmsg = "خطا در تغییر پروفایل"
                    _swallowed(_pe)
                try: os.remove(_ptmp)
                except Exception: pass
                try:
                    from db_store import update_user as _upd_user
                    def _pw(cur, _id=_preq["id"], _ok=_pok, _m=_pmsg, _sv=_psave):
                        cur["profile_res"] = {"id": _id, "ok": bool(_ok), "msg": _m, "ts": int(time.time())}
                        _nfb = _sv.pop("_nf_base", None)
                        cur.update(_sv)
                        if _nfb and (cur.get("name_font_status") or cur.get("name_font_applied")):   # فونت چرخشی روشن است → اسم پایه همین اسم جدید می‌شود
                            cur["name_font_base"] = _nfb
                            cur["name_font_base_session"] = cur.get("name_font_session")
                    _upd_user(uid, _pw)
                except Exception as _pe: _swallowed(_pe)

            # ─── ساعت اسم: با هر بار روشن شدن، «آخرین» اسم/فامیل فعلی گرفته می‌شود؛ با خاموش شدن به همان برمی‌گردد و حافظه ریست می‌شود ───
            if clock_status:
                settings["clock_clean_done"] = False
                _sess = db_u.get("clock_session")
                if (not settings.get("clock_base_captured")) or settings.get("clock_session_seen") != _sess:
                    try:
                        me = await app.get_me()
                        # فقط فامیلِ فعلی گرفته می‌شود (اسم دست‌نخورده می‌ماند)؛ اگه ساعتی توش بود جدا می‌شود و همان ادامه پیدا می‌کند
                        settings["base_last_name"] = _strip_clock_from_last(me.last_name or "")
                        settings["clock_base_captured"] = True
                        settings["clock_session_seen"] = _sess
                        last_clock_time = None
                    except Exception as _swl: _swallowed(_swl)
                _clock_key = (time_str, c_font, c_colon)
                if settings.get("clock_base_captured") and _clock_key != last_clock_time:
                    ft = format_time(time_str, c_font, c_colon)
                    base_last = settings.get("base_last_name", "")
                    try:
                        # ساعت همیشه جلوی فامیل (last name) قرار می‌گیره؛ اسم اصلاً دست نمی‌خورد
                        await app.update_profile(last_name=(f"{base_last} | {ft}" if base_last else ft))
                        last_clock_time = _clock_key
                    except FloodWait as e: await asyncio.sleep(e.value + 2)
                    except Exception as _swl: _swallowed(_swl)
            elif settings.get("clock_base_captured") or not settings.get("clock_clean_done"):
                # خاموش شد (یا بعد از ری‌استارت هنوز چک نشده): آخرین ساعتِ جلوی فامیل از «خودِ پروفایل فعلی» برداشته می‌شود.
                # فقط وقتی حافظه پاک می‌شود که برداشتن واقعاً موفق شده باشد؛ اگه خطا/FloodWait بود دور بعد دوباره تلاش می‌کند.
                try:
                    _me = await app.get_me()
                    _cur = (_me.last_name or "").strip()
                    _clean = _strip_clock_from_last(_cur)
                    if _clean != _cur:
                        await app.update_profile(last_name=_clean)
                    settings["clock_base_captured"] = False
                    settings["clock_session_seen"] = None
                    settings["base_first_name"] = ""; settings["base_last_name"] = ""
                    settings["clock_clean_done"] = True
                    last_clock_time = None
                    settings["clock_clean_tries"] = 0
                except FloodWait as e: await asyncio.sleep(e.value + 2)
                except Exception as _swl:
                    _swallowed(_swl)
                    settings["clock_clean_tries"] = settings.get("clock_clean_tries", 0) + 1
                    if settings["clock_clean_tries"] >= 5:   # بعد از ۵ شکست پشت‌سرهم دست برمی‌داریم تا هر ثانیه API نزنیم
                        settings["clock_clean_done"] = True; settings["clock_base_captured"] = False
                        _bug(f"[CLOCK] {uid}: برداشتن ساعت از فامیل ۵ بار شکست خورد؛ دستی چک کن.")

            # ─── فونت چرخشی اسم: با روشن‌شدن، «نام» فعلی (مثل ساعت، همان اول) گرفته می‌شود و هر ۱ دقیقه با فونت بعدی عوض می‌شود ───
            if db_u.get("name_font_status"):
                settings["nf_clean_tries"] = 0
                try:
                    from db_store import update_user as _upd_user_nf
                    _nsess = db_u.get("name_font_session")
                    _nbase = db_u.get("name_font_base")
                    if (not _nbase) or db_u.get("name_font_base_session") != _nsess:
                        _nme = await app.get_me()
                        _nb = unstyle_name(_nme.first_name or "")[:64]
                        if _nb:
                            def _nf_cap(cur, _b=_nb, _s=_nsess):
                                cur["name_font_base"] = _b; cur["name_font_base_session"] = _s
                            _upd_user_nf(uid, _nf_cap)
                            settings["nf_last_key"] = None
                    else:
                        _nminute = int(time.time() // 60)
                        _nkey = (_nminute, _nbase)
                        if _nkey != settings.get("nf_last_key"):
                            _nstyled = style_name(_nbase, _nminute)
                            try:
                                if _nstyled != settings.get("nf_last_text"):
                                    await app.update_profile(first_name=_nstyled)
                                    settings["nf_last_text"] = _nstyled
                                settings["nf_last_key"] = _nkey
                                if not db_u.get("name_font_applied"):
                                    _upd_user_nf(uid, lambda cur: cur.__setitem__("name_font_applied", True))
                            except FloodWait as e: await asyncio.sleep(e.value + 2)
                            except Exception as _swl:
                                _swallowed(_swl)
                                settings["nf_last_key"] = _nkey   # خطا (مثلاً نام نامعتبر): تا دقیقه‌ی بعد دوباره تلاش نمی‌شود
                except FloodWait as e: await asyncio.sleep(e.value + 2)
                except Exception as _swl: _swallowed(_swl)
            elif db_u.get("name_font_applied") or db_u.get("name_font_base"):
                # خاموش شد (یا بعد از ری‌استارت هنوز برگردانده نشده): نامِ اصلی برمی‌گردد و حافظه پاک می‌شود
                try:
                    from db_store import update_user as _upd_user_nf
                    _nbase = db_u.get("name_font_base")
                    if _nbase and db_u.get("name_font_applied"):
                        _nme = await app.get_me()
                        if (_nme.first_name or "") != _nbase:
                            await app.update_profile(first_name=_nbase)
                    def _nf_clr(cur):
                        for _k in ("name_font_applied", "name_font_base", "name_font_base_session"): cur.pop(_k, None)
                    _upd_user_nf(uid, _nf_clr)
                    settings["nf_last_key"] = None; settings["nf_last_text"] = None; settings["nf_clean_tries"] = 0
                except FloodWait as e: await asyncio.sleep(e.value + 2)
                except Exception as _swl:
                    _swallowed(_swl)
                    settings["nf_clean_tries"] = settings.get("nf_clean_tries", 0) + 1
                    if settings["nf_clean_tries"] >= 5:
                        try:
                            def _nf_clr2(cur):
                                for _k in ("name_font_applied", "name_font_base", "name_font_base_session"): cur.pop(_k, None)
                            _upd_user_nf(uid, _nf_clr2)
                        except Exception as _swl2: _swallowed(_swl2)
                        _bug(f"[NAMEFONT] {uid}: برگرداندن نام اصلی ۵ بار شکست خورد؛ دستی چک کن.")

            # ─── ساعت بیو: همین منطق ───
            if bio_clock_status:
                settings["bio_clean_done"] = False
                _bsess = db_u.get("bio_clock_session")
                if (not settings.get("bio_base_captured")) or settings.get("bio_session_seen") != _bsess:
                    try:
                        full = await app.invoke(raw.functions.users.GetFullUser(id=await app.resolve_peer("me")))
                        settings["base_bio"] = _strip_clock_from_last(full.full_user.about or "")
                        settings["bio_base_captured"] = True
                        settings["bio_session_seen"] = _bsess
                        last_bio_time = None
                    except Exception as _swl: _swallowed(_swl)
                _bio_key = (time_str, b_font, c_colon)
                if settings.get("bio_base_captured") and _bio_key != last_bio_time:
                    ft = format_time(time_str, b_font, c_colon)
                    bio = settings.get("base_bio", "")
                    # محدودیت ۷۰ کاراکتر: اگه بلند بود «متن بیو» کوتاه می‌شود، نه ساعت (وگرنه ساعتِ نصفه ماندگار می‌شود)
                    _room = 70 - len(f" | {ft}")
                    _new_bio = (f"{bio[:max(_room, 0)].rstrip()} | {ft}" if bio and _room > 0 else ft)[:70]
                    try: await app.update_profile(bio=_new_bio); last_bio_time = _bio_key
                    except FloodWait as e: await asyncio.sleep(e.value + 2)
                    except Exception as _swl: _swallowed(_swl)
            elif settings.get("bio_base_captured") or not settings.get("bio_clean_done"):
                try:
                    _full = await app.invoke(raw.functions.users.GetFullUser(id=await app.resolve_peer("me")))
                    _cur = (_full.full_user.about or "").strip()
                    _clean = _strip_clock_from_last(_cur)
                    if _clean != _cur:
                        await app.update_profile(bio=_clean)
                    settings["bio_base_captured"] = False
                    settings["bio_session_seen"] = None
                    settings["base_bio"] = ""
                    settings["bio_clean_done"] = True
                    last_bio_time = None
                    settings["bio_clean_tries"] = 0
                except FloodWait as e: await asyncio.sleep(e.value + 2)
                except Exception as _swl:
                    _swallowed(_swl)
                    settings["bio_clean_tries"] = settings.get("bio_clean_tries", 0) + 1
                    if settings["bio_clean_tries"] >= 5:
                        settings["bio_clean_done"] = True; settings["bio_base_captured"] = False
                        _bug(f"[CLOCK] {uid}: برداشتن ساعت از بیو ۵ بار شکست خورد؛ دستی چک کن.")

            # ─── ریست روزانهٔ لیست فضول‌ها: هر روز ساعت ۰۳:۳۰ بامداد ───
            try:
                _ns = _nosy_slot()
                if settings.get("nosy_slot_seen") != _ns:
                    settings["nosy_slot_seen"] = _ns
                    _nosy_daily_reset(uid)
            except Exception as _swl: _swallowed(_swl)

            # ─── میو خودکار: هر ۳۰۱ ثانیه یک «میو» توی تنها چتی که روشن شده ───
            _meow_chat = db_u.get("meow_chat")
            if _meow_chat:
                if time.time() - settings.get("meow_last", 0) >= 301:
                    try:
                        await app.send_message(int(_meow_chat), "میو")
                        settings["meow_last"] = time.time()
                    except FloodWait as e: await asyncio.sleep(e.value + 2)
                    except Exception as e:
                        _bug(f"[MEOW] {uid}: {e!r}")
                        settings["meow_last"] = time.time()   # خطا (مثلاً بسته بودن چت): دور بعدی دوباره تلاش می‌کند
            else:
                settings["meow_last"] = 0

            if "guardian_config" in db_u:
                settings["guardian"] = db_u["guardian_config"]
            if "guardian_targets" in db_u:
                settings["guardian_targets"] = set(db_u["guardian_targets"])
            if "action_pv" in db_u:
                settings["action_pv"] = db_u["action_pv"]
            if "text_mode" in db_u or "quote_mode" in db_u:
                settings["text_mode"], settings["quote_mode"] = split_legacy_quote(db_u.get("text_mode"), db_u.get("quote_mode"))
            if "text_link" in db_u:   # لینک «حالت لینک‌دار» که از مینی‌اپ ثبت می‌شود
                settings["text_link"] = db_u.get("text_link") or ""
            if "monshi_status" in db_u:
                settings["monshi_status"] = db_u["monshi_status"]
            if "monshi_text" in db_u:
                settings["monshi_text"] = db_u["monshi_text"]
            if "monshi_delay" in db_u:
                settings["monshi_delay"] = db_u["monshi_delay"]
            settings["monshi_entities"] = db_u.get("monshi_entities") or None
            settings["monshi_media"] = db_u.get("monshi_media") or None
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
            if "auto_reply_words" in db_u:
                settings["auto_reply_words"] = dict(db_u["auto_reply_words"])
            if "auto_reply_status" in db_u:
                settings["auto_reply_status"] = db_u["auto_reply_status"]
            if "content_words" in db_u:
                settings["content_words"] = dict(db_u["content_words"])
                settings["content_ents"] = dict(db_u.get("content_ents", {}))
            settings["friends"] = dict(db_u.get("friends") or {})
            settings["friend_replies"] = get_friend_replies(db_u)
            settings["enemies"] = dict(db_u.get("enemies") or {})
            settings["enemy_replies"] = get_enemy_replies(db_u)
            if "auto_seen" in db_u:
                # فقط مخاطبین/غریبه‌ها (گروه و کانال حذف شد)
                settings["auto_seen"] = {k: v for k, v in db_u["auto_seen"].items() if k in ("contacts", "strangers")}
            if "first_comment_channels" in db_u:
                settings["first_comment_channels"] = set(db_u["first_comment_channels"])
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

            USER_SETTINGS[uid] = settings

            current_time = time.time()
        except Exception as _swl: _swallowed(_swl)
        await asyncio.sleep(1)

# ───────────── دانلودر اینستاگرام / یوتیوب / تیک‌تاک / پینترست (yt-dlp؛ بدون ربات تلگرامی) ─────────────
SOCIAL_URL_RE = re.compile(r'(?<![\w.@-])(?:https?://)?(?:[\w-]+\.)?(?:tiktok\.com|instagram\.com|instagr\.am|youtube\.com|youtu\.be|pinterest\.[a-z]{2,3}(?:\.[a-z]{2})?|pin\.it)/[^\s<>"\']+', re.I)
_VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
_AUDIO_EXTS = (".m4a", ".mp3", ".ogg", ".opus", ".aac")
DL_MAX_BYTES = 1900 * 1024 * 1024  # سقف آپلود تلگرام برای اکانت عادی ۲ گیگ است
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')
_BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _social_platform(url):
    u = (url or "").lower()
    if "tiktok.com" in u: return "TikTok"
    if "instagram.com" in u or "instagr.am" in u: return "Instagram"
    if "youtube.com" in u or "youtu.be" in u: return "YouTube"
    if re.search(r"(?:^|//|\.)pinterest\.[a-z]{2,3}(?:\.[a-z]{2})?/", u) or re.search(r"(?:^|//)pin\.it/", u): return "Pinterest"
    return None


def _social_extract_url(message):
    """لینک رو از آرگومان دستور یا متن/کپشن/لینک‌های پیام ریپلای‌شده پیدا می‌کنه."""
    cands = []
    if len(message.command) >= 2:
        cands.append(" ".join(message.command[1:]))
    rep = message.reply_to_message
    if rep:
        cands.append(rep.text or rep.caption or "")
        for e in (rep.entities or rep.caption_entities or []):
            if getattr(e, "url", None): cands.append(e.url)
    for c in cands:
        m = SOCIAL_URL_RE.search(c or "")
        if m:
            url = m.group(0).rstrip(".,;:!?)»”'\"")
            return url if url.lower().startswith("http") else "https://" + url
    return None


def _ig_cookie_source():
    """کوکی اینستاگرام (فرمت Netscape / cookies.txt) از اکانت دوم. اولویت:
    فایل ig_cookies.txt کنار core_bot.py"""
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ig_cookies.txt")
    if os.path.isfile(local): return ("file", local)
    return None


def _prepare_ig_cookies(workdir):
    """yt-dlp موقع بستن فایل کوکی رو دوباره می‌نویسه؛ پس هر دانلود یه کپی جدا می‌گیره تا دانلودهای هم‌زمان قاطی نشن."""
    src = _ig_cookie_source()
    if not src: return None
    dst = os.path.join(workdir, "ig_cookies.txt")
    try:
        if src[0] == "file":
            shutil.copyfile(src[1], dst)
        else:
            import base64
            with open(dst, "wb") as f: f.write(base64.b64decode(src[1]))
        _fix_cookie_header(dst)
        try: os.chmod(dst, 0o600)
        except Exception as _swl: _swallowed(_swl)
        return dst
    except Exception as e:
        _bug(f"[DL] خواندن کوکی اینستاگرام ناموفق بود: {e}")
        return None


def _prepare_yt_cookies(workdir):
    """کوکی یوتیوب (Netscape / cookies.txt) برای رد شدن از «Sign in to confirm you're not a bot» بدون پروکسی. اولویت:
    فایل yt_cookies.txt (یا youtube_cookies.txt / cookies.txt) کنار core_bot.py"""
    src = None
    local = _yt_local_cookie_file()
    if local: src = ("file", local)
    if not src: return None
    dst = os.path.join(workdir, "yt_cookies.txt")
    try:
        if src[0] == "file":
            shutil.copyfile(src[1], dst)
        else:
            import base64
            with open(dst, "wb") as f: f.write(base64.b64decode(src[1]))
        _fix_cookie_header(dst)
        try: os.chmod(dst, 0o600)
        except Exception as _swl: _swallowed(_swl)
        return dst
    except Exception as e:
        _bug(f"[DL] خواندن کوکی یوتیوب ناموفق بود: {e}")
        return None


# نام‌هایی که کاربرها معمولاً به فایل کوکی می‌دن (افزونه‌های export کوکی اسم‌های مختلفی می‌ذارن)؛ yt_cookies.txt همچنان اولویت اوله
_YT_COOKIE_NAMES = ("yt_cookies.txt", "youtube_cookies.txt", "youtube.com_cookies.txt", "www.youtube.com_cookies.txt",
                    "cookies.youtube.com.txt", "yt_cookies", "cookies.txt")

def _yt_local_cookie_file():
    """مسیر فایل کوکی یوتیوب کنار core_bot.py (با چند اسم رایج) یا None."""
    base = os.path.dirname(os.path.abspath(__file__))
    for n in _YT_COOKIE_NAMES:
        fp = os.path.join(base, n)
        if os.path.isfile(fp) and os.path.getsize(fp) > 0: return fp
    return None

def _fix_cookie_header(path):
    """yt-dlp فقط فایلی رو قبول می‌کنه که خط اولش «# Netscape HTTP Cookie File» باشه؛ بعضی افزونه‌ها این خط رو نمی‌ذارن
    (یا فایل با BOM / پایان‌خط ویندوزی ذخیره می‌شه). اینجا فقط نسخه‌ی کپی‌شده‌ی داخل workdir اصلاح می‌شه، نه فایل اصلی."""
    try:
        with open(path, "rb") as f: raw = f.read()
        txt = raw.decode("utf-8-sig", errors="ignore").replace("\r\n", "\n").replace("\r", "\n")
        first = txt.lstrip("\n").split("\n", 1)[0].strip().lower()
        if not (first.startswith("# netscape http cookie file") or first.startswith("# http cookie file")):
            txt = "# Netscape HTTP Cookie File\n" + txt
        with open(path, "w", encoding="utf-8", newline="\n") as f: f.write(txt)
    except Exception as _swl: _swallowed(_swl)


_IG_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"

def _ig_shortcode(url):
    m = re.search(r"instagram\.com/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]+)", url or "", re.I)
    return (m.group(1).lower(), m.group(2)) if m else (None, None)

def _ig_media_id(code):
    n = 0
    for ch in code[:11] if len(code) > 28 else code:
        n = n * 64 + _IG_ALPHA.index(ch)
    return n

def _ig_cookies_dict(cookiefile):
    out = {}
    try:
        with open(cookiefile, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#HttpOnly_"): line = line[len("#HttpOnly_"):]
                elif line.startswith("#") or not line: continue
                p = line.split("\t")
                if len(p) >= 7 and "instagram" in p[0]: out[p[5]] = p[6]
    except Exception as _swl: _swallowed(_swl)
    return out

def _ig_save_urls(urls, code, workdir):
    h = {"User-Agent": _BROWSER_UA, "Referer": "https://www.instagram.com/"}
    files = []
    for i, u in enumerate(urls[:10], 1):
        try:
            r = requests.get(u, headers=h, timeout=30)
            r.raise_for_status()
            if len(r.content) < 2000: continue
            low = u.lower().split("?")[0]
            ext = ".mp4" if low.endswith(".mp4") else ".jpg"
            path = os.path.join(workdir, f"{i:03d}_{code}{ext}")
            with open(path, "wb") as f: f.write(r.content)
            files.append(path)
        except Exception as e:
            _bug(f"[DL] IG media {i} دانلود نشد: {e!r}")
    return files

def _ig_photo_fallback(url, workdir, cookiefile=None):
    """پست‌های عکس‌دار (تک‌عکس/اسلاید) که yt-dlp نمی‌گیرد: ۱) API با کوکی ۲) صفحه‌ی embed ۳) og:image. خروجی: (info, files) یا None."""
    kind, code = _ig_shortcode(url)
    if not code or kind != "p": return None
    caption, urls = "", []
    # ۱) API رسمیِ وب با کوکی اکانت دوم (کامل‌ترین؛ همه‌ی اسلایدها)
    if cookiefile:
        try:
            ck = _ig_cookies_dict(cookiefile)
            if ck.get("sessionid"):
                r = requests.get(f"https://www.instagram.com/api/v1/media/{_ig_media_id(code)}/info/",
                                 headers={"User-Agent": _BROWSER_UA, "X-IG-App-ID": "936619743392459",
                                          "X-CSRFToken": ck.get("csrftoken", ""), "X-Requested-With": "XMLHttpRequest",
                                          "Referer": f"https://www.instagram.com/p/{code}/"}, cookies=ck, timeout=20)
                if r.status_code == 200:
                    it = (r.json().get("items") or [{}])[0]
                    caption = ((it.get("caption") or {}).get("text") or "")
                    for node in (it.get("carousel_media") or [it]):
                        if node.get("video_versions"): urls.append(node["video_versions"][0]["url"])
                        else:
                            c = (node.get("image_versions2") or {}).get("candidates") or []
                            if c: urls.append(c[0]["url"])
        except Exception as e:
            pass
    # ۲) صفحه‌ی embed (بدون لاگین)
    if not urls:
        try:
            r = requests.get(f"https://www.instagram.com/p/{code}/embed/captioned/", headers={"User-Agent": _BROWSER_UA}, timeout=20)
            body = r.text
            seen = set()
            for m in re.finditer(r'"display_url"\s*:\s*"(.*?)"', body):
                try: u = json.loads('"' + m.group(1) + '"')
                except Exception: continue
                k = u.split("?")[0]
                if k not in seen: seen.add(k); urls.append(u)
            if not urls:
                for m in re.finditer(r'class="EmbeddedMediaImage"[^>]*?src="(.*?)"', body):
                    urls.append(html.unescape(m.group(1)))
            cm = re.search(r'class="Caption".*?</a>(.*?)<div class="CaptionComments"', body, re.S)
            if cm: caption = html.unescape(re.sub(r"<[^>]+>", " ", cm.group(1))).strip()
        except Exception as e:
            pass
    # ۳) og:image (فقط عکس اول)
    if not urls:
        try:
            r = requests.get(f"https://www.instagram.com/p/{code}/", headers={"User-Agent": "facebookexternalhit/1.1"}, timeout=20)
            m = re.search(r'property="og:image"\s+content="(.*?)"', r.text) or re.search(r'content="(.*?)"\s+property="og:image"', r.text)
            if m: urls.append(html.unescape(m.group(1)))
        except Exception as e:
            pass
    if not urls: return None
    files = _ig_save_urls(urls, code, workdir)
    return ({"title": caption.strip()[:200]}, files) if files else None



def _ytdlp_base_opts(platform, workdir):
    has_ffmpeg = bool(shutil.which("ffmpeg"))
    if platform == "YouTube":
        fmt = ("bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/bv*[height<=720]+ba/b[height<=720]/b"
               if has_ffmpeg else "b[height<=720][ext=mp4]/b[ext=mp4]/b")
    else:
        fmt = "bv*+ba/b" if has_ffmpeg else "b[ext=mp4]/b"
    opts = {
        "format": fmt,
        "outtmpl": os.path.join(workdir, "%(autonumber)03d_%(id)s.%(ext)s"),
        "noplaylist": True, "playlistend": 10, "restrictfilenames": True,
        "quiet": True, "no_warnings": True, "noprogress": True,
        "socket_timeout": 25, "retries": 3, "fragment_retries": 3, "extractor_retries": 2,
        "concurrent_fragment_downloads": 4, "max_filesize": DL_MAX_BYTES,
    }
    if has_ffmpeg: opts["merge_output_format"] = "mp4"
    opts["sleep_interval_requests"] = 1   # فاصله بین درخواست‌های داخلی؛ فشار کمتر = بلاک‌شدن کمتر
    try:   # شبیه‌سازی مرورگر واقعی (با curl_cffi) تا پلتفرم‌ها ترافیک را «ربات» تشخیص ندهند
        from yt_dlp.networking.impersonate import ImpersonateTarget
        import curl_cffi  # noqa: F401
        opts["impersonate"] = ImpersonateTarget("chrome")
    except Exception as _swl:
        _swallowed(_swl)
    proxy = DL_PROXY.strip()  # مثلاً http://user:pass@host:port  (پروکسی با IP خانگی)
    if proxy and (platform == "YouTube" or DL_PROXY_ALL): opts["proxy"] = proxy   # اینستا/تیک‌تاک بدون پروکسی کار می‌کنن؛ ترافیک پروکسی هدر نره
    if platform == "YouTube":
        # حل چالش‌های جاوااسکریپتی یوتیوب به یک JS runtime روی سرور نیاز داره (deno / node / quickjs / bun)
        _ensure_js_runtime()   # اگه هیچ‌کدوم نصب نبود، deno رو کنار پروژه دانلود می‌کنه (بی‌خطر؛ شکست بخوره رفتار قبلی می‌مونه)
        rts = {n: {} for n in ("deno", "node", "quickjs", "bun") if shutil.which(n)}
        if rts: opts["js_runtimes"] = rts
        opts["remote_components"] = ["ejs:github"]   # اگه پکیج yt-dlp-ejs نصب نبود، اسکریپت حل چالش از گیت‌هاب گرفته می‌شه (نسخه‌های قدیمی yt-dlp نادیده‌اش می‌گیرن)
    return opts


_FFM_LOCK = threading.Lock()

def _ensure_ffmpeg():
    """اگه ffmpeg روی سرور نیست، خودش کنار پروژه (پوشه‌ی .runtime) نصبش می‌کنه و به PATH اضافه می‌کنه (بدون نیاز به ترمینال).
    روش ۱: باینری استاتیک؛ روش ۲ (اگه دانلود مستقیم نشد): پکیج pip به اسم imageio-ffmpeg. هر خطایی بی‌صدا رد می‌شه."""
    try:
        if shutil.which("ffmpeg"): return
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".runtime")
        exe = os.path.join(base, "ffmpeg")
        if os.path.isfile(exe):
            os.environ["PATH"] = base + os.pathsep + os.environ.get("PATH", "")
            return
        import platform as _pf, io, tarfile, sys as _sys
        if _pf.system() != "Linux": return
        with _FFM_LOCK:
            if shutil.which("ffmpeg"): return
            os.makedirs(base, exist_ok=True)
            def _ok():
                try: return subprocess.run([exe, "-version"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL).returncode == 0
                except Exception: return False
            arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(_pf.machine().lower())
            if arch:
                try:
                    r = requests.get(f"https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-{arch}-static.tar.xz",
                                     headers={"User-Agent": _BROWSER_UA}, timeout=400)
                    r.raise_for_status()
                    with tarfile.open(fileobj=io.BytesIO(r.content), mode="r:xz") as tf:
                        for m in tf.getmembers():
                            nm = os.path.basename(m.name)
                            if m.isfile() and nm in ("ffmpeg", "ffprobe"):
                                with open(os.path.join(base, nm), "wb") as f: f.write(tf.extractfile(m).read())
                                os.chmod(os.path.join(base, nm), 0o755)
                except Exception as _swl: _swallowed(_swl)
            if not (os.path.isfile(exe) and _ok()):
                try:
                    import glob
                    lib = os.path.join(base, "pylib")
                    for extra in ([], ["--break-system-packages"]):
                        r = subprocess.run([_sys.executable, "-m", "pip", "install", "--no-input", "--quiet", "--target", lib, "imageio-ffmpeg"] + extra,
                                           capture_output=True, timeout=600, stdin=subprocess.DEVNULL)
                        if r.returncode == 0: break
                    bins = glob.glob(os.path.join(lib, "imageio_ffmpeg", "binaries", "ffmpeg*"))
                    if bins:
                        shutil.copyfile(bins[0], exe); os.chmod(exe, 0o755)
                except Exception as _swl: _swallowed(_swl)
            if os.path.isfile(exe) and _ok():
                os.environ["PATH"] = base + os.pathsep + os.environ.get("PATH", "")
            elif os.path.isfile(exe):
                try: os.remove(exe)
                except Exception as _swl: _swallowed(_swl)
    except Exception as _swl:
        _swallowed(_swl)

try: threading.Thread(target=_ensure_ffmpeg, daemon=True, name="ensure-ffmpeg").start()   # توی پس‌زمینه؛ ربات منتظرش نمی‌مونه
except Exception as _swl: _swallowed(_swl)


_JSRT_LOCK = threading.Lock()
_JSRT_TRIED = [0.0]

def _ensure_js_runtime():
    """یوتیوب برای ساخت لینک دانلود به یک JS runtime نیاز داره. اگه deno/node/bun/quickjs روی سرور نیست،
    deno (یه فایل تک‌باینری) رو توی پوشه‌ی .runtime کنار core_bot.py دانلود و به PATH اضافه می‌کنه. هر خطایی بی‌صدا رد می‌شه."""
    try:
        if any(shutil.which(n) for n in ("deno", "node", "quickjs", "bun")): return
        import platform as _pf, zipfile, io
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".runtime")
        exe = os.path.join(base, "deno")
        if os.path.isfile(exe):
            os.environ["PATH"] = base + os.pathsep + os.environ.get("PATH", "")
            return
        if _pf.system() != "Linux": return
        with _JSRT_LOCK:
            if shutil.which("deno"): return
            if time.time() - _JSRT_TRIED[0] < 1800: return   # هر ۳۰ دقیقه حداکثر یک بار تلاش
            _JSRT_TRIED[0] = time.time()
            arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}.get(_pf.machine().lower())
            if not arch: return
            r = requests.get(f"https://github.com/denoland/deno/releases/latest/download/deno-{arch}-unknown-linux-gnu.zip",
                             timeout=180, headers={"User-Agent": _BROWSER_UA})
            r.raise_for_status()
            os.makedirs(base, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(r.content)) as z: z.extract("deno", base)
            os.chmod(exe, 0o755)
            ok = subprocess.run([exe, "--version"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL).returncode == 0
            if ok: os.environ["PATH"] = base + os.pathsep + os.environ.get("PATH", "")
            else: os.remove(exe)
    except Exception as _swl:
        _swallowed(_swl)


def _collect_files(workdir):
    out = []
    for name in sorted(os.listdir(workdir)):
        low = name.lower()
        if low.endswith(_VIDEO_EXTS + _IMAGE_EXTS + _AUDIO_EXTS) and os.path.getsize(os.path.join(workdir, name)) > 0:
            out.append(os.path.join(workdir, name))
    return out


def _tikwm_download(url, workdir):
    """راه پشتیبان تیک‌تاک وقتی yt-dlp از IP سرور بلاک شده (سرویس غیررسمی؛ ممکنه هر زمان تغییر کنه)."""
    h = {"User-Agent": _BROWSER_UA}
    j = requests.get("https://www.tikwm.com/api/", params={"url": url, "hd": 1}, headers=h, timeout=20).json()
    if j.get("code") != 0: raise RuntimeError(j.get("msg") or "tikwm failed")
    d = j.get("data") or {}
    media = d.get("hdplay") or d.get("play")
    if not media: raise RuntimeError("این پست ویدیو ندارد (اسلاید عکس پشتیبانی نمی‌شود).")
    if media.startswith("/"): media = "https://www.tikwm.com" + media
    path = os.path.join(workdir, f"001_{d.get('id') or 'tiktok'}.mp4")
    total = 0
    with requests.get(media, headers=h, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                total += len(chunk)
                if total > DL_MAX_BYTES: raise RuntimeError("حجم فایل بیشتر از حد مجاز است.")
                f.write(chunk)
    return {"title": d.get("title")}, [path]


def _pin_pick_image(d):
    """بهترین (بزرگ‌ترین) عکس از دیکشنری images پینترست."""
    imgs = (d or {}).get("images") or {}
    for k in ("orig", "originals", "1200x", "736x", "564x", "474x"):
        u = (imgs.get(k) or {}).get("url")
        if u: return u
    best = None
    for v in imgs.values():
        if isinstance(v, dict) and v.get("url") and (best is None or (v.get("width") or 0) > (best.get("width") or 0)): best = v
    return best["url"] if best else None


def _pin_pick_video(d):
    """بهترین ویدیوی mp4 از video_list پینترست (اولویت: بیشترین عرض)؛ اگه فقط HLS بود None."""
    vl = ((d or {}).get("videos") or {}).get("video_list") or {}
    best = None
    for k, v in vl.items():
        if not isinstance(v, dict): continue
        u = v.get("url") or ""
        if not u.split("?")[0].lower().endswith(".mp4"): continue
        if best is None or (v.get("width") or 0) > (best.get("width") or 0): best = v
    return best["url"] if best else None


def _pin_save(cands, code, workdir, idx=1):
    """اولین لینکِ قابل‌دانلود از cands رو توی workdir ذخیره می‌کنه؛ خروجی: مسیر فایل یا None."""
    h = {"User-Agent": _BROWSER_UA, "Referer": "https://www.pinterest.com/"}
    for u in cands:
        if not u: continue
        try:
            with requests.get(u, headers=h, stream=True, timeout=60) as r:
                if r.status_code != 200: continue
                low = u.lower().split("?")[0]
                ext = next((e for e in (".mp4", ".png", ".gif", ".webp") if low.endswith(e)), ".jpg")
                path = os.path.join(workdir, f"{idx:03d}_{code}{ext}")
                total = 0
                with open(path, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        total += len(chunk)
                        if total > DL_MAX_BYTES: raise RuntimeError("حجم فایل بیشتر از حد مجاز است.")
                        f.write(chunk)
            if os.path.getsize(path) > 1500: return path
            os.remove(path)
        except Exception as e:
            _bug(f"[DL] Pinterest media دانلود نشد: {e!r}")
    return None


def _pinterest_download(url, workdir):
    """(blocking) پینترست: عکس/ویدیو/اسلاید پین. چون yt-dlp فقط پین‌های ویدیویی رو می‌گیره، اینجا عکس‌ها هم پشتیبانی می‌شن.
    ترتیب: ۱) API وب پینترست ۲) متاتگ‌ها/JSON داخل صفحه. خروجی: (info, [مسیر فایل‌ها])"""
    h = {"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}
    r = requests.get(url, headers=h, timeout=25, allow_redirects=True)   # لینک کوتاه pin.it هم همین‌جا باز می‌شه
    final = r.url or url
    page = r.text if r.status_code == 200 else ""
    m = re.search(r"/pin/(?:[^/?#]*--)?(\d+)", final)
    pid = m.group(1) if m else None
    if not pid: raise RuntimeError("لینک پین پینترست معتبر نیست.")
    title, files = "", []

    # ۱) API وب (بدون لاگین برای پین‌های عمومی کار می‌کنه)
    try:
        data = json.dumps({"options": {"id": pid, "field_set_key": "detailed", "noCache": True}, "context": {}}, separators=(",", ":"))
        j = requests.get("https://www.pinterest.com/resource/PinResource/get/",
                         params={"source_url": f"/pin/{pid}/", "data": data},
                         headers={**h, "X-Requested-With": "XMLHttpRequest", "X-Pinterest-AppState": "active",
                                  "Referer": f"https://www.pinterest.com/pin/{pid}/"}, timeout=25).json()
        d = (j.get("resource_response") or {}).get("data") or {}
        title = (d.get("title") or d.get("grid_title") or d.get("description") or "").strip()
        vid = _pin_pick_video(d)
        if vid:
            p = _pin_save([vid], pid, workdir)
            if p: files.append(p)
        if not files:
            slots = (d.get("carousel_data") or {}).get("carousel_slots") or []
            if slots:
                for i, sl in enumerate(slots[:10], 1):
                    p = _pin_save([_pin_pick_image(sl)], pid, workdir, i)
                    if p: files.append(p)
            else:
                p = _pin_save([_pin_pick_image(d)], pid, workdir)
                if p: files.append(p)
    except Exception as e:
        _bug(f"[DL] Pinterest API: {e!r}")
    if files: return {"title": title}, files

    # ۲) صفحه‌ی خودِ پین
    if page:
        vids = [html.unescape(x).replace("\\u002F", "/").replace("\\/", "/") for x in re.findall(r'"(?:contentUrl|url)"\s*:\s*"(https:[^"]+?\.mp4[^"]*)"', page)]
        mv = re.search(r'<meta[^>]+property="og:video(?::url)?"[^>]+content="([^"]+)"', page)
        if mv: vids.insert(0, html.unescape(mv.group(1)))
        vids = [v for v in vids if v.split("?")[0].lower().endswith(".mp4")]
        if vids:
            p = _pin_save(vids[:3], pid, workdir)
            if p: files.append(p)
        if not files:
            imgs = [html.unescape(x) for x in re.findall(r'"orig"\s*:\s*\{[^}]*?"url"\s*:\s*"([^"]+)"', page)]
            mi = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page)
            if mi:
                u = html.unescape(mi.group(1))
                imgs.append(re.sub(r"/(?:\d+x\d*|\d+x)/", "/originals/", u)); imgs.append(u)
            p = _pin_save(imgs[:4], pid, workdir)
            if p: files.append(p)
        if not title:
            mt = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', page)
            if mt: title = html.unescape(mt.group(1)).strip()
    if files: return {"title": title}, files
    raise RuntimeError("این پین قابل دانلود نیست (خصوصیه یا حذف شده).")


_DL_GATE = threading.Semaphore(2)          # حداکثر ۲ دانلود هم‌زمان در کل سرور
_DL_LAST = {}                              # آخرین زمان درخواست هر پلتفرم
_DL_LAST_LOCK = threading.Lock()
_DL_MIN_GAP = {"Instagram": 8.0, "YouTube": 4.0, "TikTok": 3.0, "Pinterest": 3.0, "SoundCloud": 2.0}

def _dl_pace(platform):
    """بین درخواست‌های پشت‌سرهم هر پلتفرم فاصله می‌اندازد تا IP سرور محدود (rate-limit) نشود."""
    gap = _DL_MIN_GAP.get(platform, 4.0)
    with _DL_LAST_LOCK:
        now = time.time()
        wait = max(0.0, _DL_LAST.get(platform, 0) + gap - now)
        _DL_LAST[platform] = now + wait
    if wait: time.sleep(wait)

def _is_rate_limited(err):
    t = _ANSI_RE.sub("", str(err)).lower()
    return "429" in t or "too many requests" in t or ("rate" in t and "limit" in t)

def _download_social(url, platform, workdir):
    """(blocking) با صف و فاصله‌گذاری: حداکثر ۲ دانلود هم‌زمان؛ اگه محدودیت خورد با صبر دوباره تلاش می‌کند."""
    with _DL_GATE:
        last = None
        for delay in (0, 6, 20):
            if delay: time.sleep(delay)
            _dl_pace(platform)
            try:
                return _download_social_once(url, platform, workdir)
            except Exception as e:
                last = e
                if not _is_rate_limited(e): raise
                pass
                for f in os.listdir(workdir):
                    try: os.remove(os.path.join(workdir, f))
                    except Exception as _swl: _swallowed(_swl)
        raise last

def _download_social_once(url, platform, workdir):
    """(blocking) دانلود با yt-dlp و چند راه پشتیبان. خروجی: (info, [مسیر فایل‌ها])"""
    import yt_dlp
    attempts = []
    if platform == "YouTube":
        yck = _prepare_yt_cookies(workdir)
        ck_opt = {"cookiefile": yck} if yck else {}
        attempts = [dict(ck_opt), {**ck_opt, "extractor_args": {"youtube": {"player_client": ["tv", "mweb", "android_vr"]}}}]
        if yck:   # راه‌های اضافه (فقط وقتی دو تلاش بالا شکست خورد): کلاینت‌های وب که کوکی رو پشتیبانی می‌کنن
            attempts += [{**ck_opt, "extractor_args": {"youtube": {"player_client": ["web", "web_safari"]}}},
                         {**ck_opt, "format": "bv*+ba/b/best", "extractor_args": {"youtube": {"player_client": ["mweb", "tv_simply"]}}}]
    elif platform == "Instagram":
        ck = _prepare_ig_cookies(workdir)
        if ck: attempts.append({"cookiefile": ck})
        attempts.append({"http_headers": {"User-Agent": "facebookexternalhit/1.1"}})  # آخرین راه بدون لاگین
    else:
        attempts = [{}]
    last_err = None
    for extra in attempts:
        opts = _ytdlp_base_opts(platform, workdir); opts.update(extra)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
            files = _collect_files(workdir)
            if files:
                if info and info.get("entries"):
                    ents = [e for e in info["entries"] if e]
                    info = ents[0] if ents else info
                return info or {}, files
            last_err = RuntimeError("فایلی دانلود نشد (احتمالاً حجمش بیشتر از حد مجازه).")
        except Exception as e:
            last_err = e
            pass
    if platform == "Instagram":
        try:
            res = _ig_photo_fallback(url, workdir, locals().get("ck"))
            if res: return res
        except Exception as e:
            pass
    if platform == "TikTok":
        try: return _tikwm_download(url, workdir)
        except Exception as e:
            pass
    if platform == "Pinterest":
        for f in os.listdir(workdir):   # بقایای دانلود نیمه‌کاره‌ی yt-dlp
            try: os.remove(os.path.join(workdir, f))
            except Exception as _swl: _swallowed(_swl)
        try: return _pinterest_download(url, workdir)
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("دانلود ناموفق بود.")


def _dl_error_text(platform, err):
    raw = _ANSI_RE.sub("", str(err)).strip()
    t = raw.lower()
    if platform == "Instagram" and any(k in t for k in ("login", "log in", "cookie", "rate-limit", "empty media", "checkpoint", "private", "restricted")):
        return "اینستاگرام این پست رو بدون لاگین نمی‌ده؛ کوکی اکانت دوم تنظیم نشده یا منقضی شده (یا پست خصوصیه)."
    if "not a bot" in t or "sign in to confirm" in t:
        return "یوتیوب IP سرور رو مشکوک دونسته؛ برای رفعش فایل کوکی یوتیوب (yt_cookies.txt کنار core_bot.py) لازمه."
    if "requested format is not available" in t or "n challenge" in t:
        return "فرمت مناسب پیدا نشد؛ yt-dlp رو آپدیت کن و روی سرور JS runtime (deno/node) نصب باشه. برای بررسی کوکی و runtime دستور `.کوکی` رو بزن."
    if "429" in t or "too many requests" in t or "rate" in t and "limit" in t:
        return "محدودیت تعداد درخواست؛ چند دقیقه بعد دوباره تلاش کن."
    if "private" in t: return "این ویدیو خصوصیه."
    if any(k in t for k in ("unavailable", "removed", "not available", "does not exist", "deleted")):
        return "ویدیو در دسترس نیست یا حذف شده."
    if "unsupported url" in t: return "این لینک پشتیبانی نمی‌شود."
    if "ip address is blocked" in t or "blocked" in t: return "IP سرور توسط پلتفرم بلاک شده؛ برای یوتیوب فایل کوکی (yt_cookies.txt کنار core_bot.py) بذار یا IP سرور رو عوض کن."
    return raw[:180] or "دانلود ناموفق بود."


def _video_meta(path, info=None):
    """ابعاد/مدت/تامبنیل ویدیو با ffprobe و ffmpeg (اگه نصب باشن)؛ وگرنه از اطلاعات yt-dlp."""
    info = info or {}
    meta = {"width": int(info.get("width") or 0), "height": int(info.get("height") or 0),
            "duration": int(info.get("duration") or 0), "thumb": None}
    if shutil.which("ffprobe"):
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height:format=duration", "-of", "json", path],
                               capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
            j = json.loads(r.stdout or "{}")
            st = (j.get("streams") or [{}])[0]
            meta["width"] = int(st.get("width") or meta["width"]); meta["height"] = int(st.get("height") or meta["height"])
            meta["duration"] = int(float((j.get("format") or {}).get("duration") or meta["duration"]))
        except Exception as _swl: _swallowed(_swl)
    if shutil.which("ffmpeg"):
        out = path + ".thumb.jpg"
        for ss in ("1", "0"):
            try:
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", ss, "-i", path, "-frames:v", "1",
                                "-vf", "scale=320:-2", out], timeout=30, check=True, stdin=subprocess.DEVNULL)
                if os.path.exists(out) and os.path.getsize(out) > 0:
                    meta["thumb"] = out; break
            except Exception as _swl: _swallowed(_swl)
    return meta


# ───────────── دانلودر موزیک (فعلاً اسپاتیفای؛ ساندکلاد و اپل‌موزیک بعداً با همین دستور `.موزیک` اضافه می‌شن) ─────────────
# اسپاتیفای فایل قابل‌دانلود نمی‌ده؛ پس مشخصات آهنگ (اسم/خواننده/مدت) از اسپاتیفای خونده می‌شه و بهترین نسخه‌ی مشابه از یوتیوب/ساندکلاد دانلود می‌شه.
# برای اضافه‌کردن پلتفرم جدید: ۱) regex لینکش رو به MUSIC_URL_RE اضافه کن ۲) توی _music_platform تشخیصش بده
# ۳) یه تابع مثل _spotify_fetch بنویس که {"kind","name","tracks":[{"title","artist","duration","cover"}]} برگردونه و توی _music_fetch_meta صدا بزن.
MUSIC_URL_RE = re.compile(r'(?:https?://)?(?:open\.spotify\.com|play\.spotify\.com|spotify\.link|music\.apple\.com|itunes\.apple\.com|music\.youtube\.com|(?:www\.|m\.|on\.)?soundcloud\.com|snd\.sc)/[^\s<>"\']+|spotify:(?:track|playlist|album):[A-Za-z0-9]{22}', re.I)
_SP_ID_RE = re.compile(r'(?:open\.spotify\.com/(?:intl-[\w-]+/)?(?:embed/)?|play\.spotify\.com/|spotify:)(track|playlist|album)[/:]([A-Za-z0-9]{22})', re.I)
MUSIC_MAX_BYTES = 80 * 1024 * 1024
_MUSIC_BAD_WORDS = ("live", "remix", "cover", "karaoke", "slowed", "sped up", "speed up", "reverb", "8d", "nightcore", "instrumental", "mashup", "reaction", "tutorial")
_MUSIC_YT_SKIP_UNTIL = 0.0   # اگه یوتیوب IP سرور رو بلاک کرده بود، چند دقیقه برای آهنگ‌های بعدی اول سراغ ساندکلاد می‌ریم (وقت هدر نره)


class _MusicError(Exception):
    """خطاهایی که پیامشون فارسی و آماده‌ی نمایش به کاربره."""


def _music_platform(url):
    u = (url or "").lower()
    if "spotify" in u: return "Spotify"
    if "soundcloud.com" in u or "snd.sc" in u: return "SoundCloud"
    if "music.apple.com" in u or "itunes.apple.com" in u: return "Apple Music"
    if "music.youtube.com" in u: return "YouTube Music"
    return None


def _music_extract_url(message):
    """لینک موزیک رو از آرگومان دستور یا متن/کپشن/لینک‌های پیام ریپلای‌شده پیدا می‌کنه."""
    cands = []
    if len(message.command) >= 2:
        cands.append(" ".join(message.command[1:]))
    rep = message.reply_to_message
    if rep:
        cands.append(rep.text or rep.caption or "")
        for e in (rep.entities or rep.caption_entities or []):
            if getattr(e, "url", None): cands.append(e.url)
    for c in cands:
        m = MUSIC_URL_RE.search(c or "")
        if m:
            url = m.group(0).rstrip(".,;:!?)»”'\"")
            return url if url.lower().startswith(("http", "spotify:")) else "https://" + url
    return None


def _spotify_ref(url):
    """(kind, id) از لینک اسپاتیفای (track / playlist / album)؛ لینک کوتاه spotify.link رو هم باز می‌کنه."""
    m = _SP_ID_RE.search(url or "")
    if m: return m.group(1).lower(), m.group(2)
    if "spotify.link" in (url or "").lower():
        r = requests.get(url, headers={"User-Agent": _BROWSER_UA}, timeout=20, allow_redirects=True)
        for cand in [r.url] + [h.headers.get("Location", "") for h in r.history] + [(r.text or "")[:300000]]:
            m = _SP_ID_RE.search((cand or "").replace("\\/", "/"))
            if m: return m.group(1).lower(), m.group(2)
    return None, None


def _sp_ms_to_sec(v):
    try: v = float(v or 0)
    except Exception: return 0
    return int(v / 1000) if v > 1000 else int(v)


def _sp_artists(x):
    a = x.get("artists")
    if isinstance(a, list) and a:
        names = [(i.get("name") if isinstance(i, dict) else str(i)) for i in a]
        return ", ".join(n.strip() for n in names if n)
    return (x.get("subtitle") or "").strip()


def _sp_cover(ent):
    srcs = ((ent.get("coverArt") or {}).get("sources")) or ((ent.get("visualIdentity") or {}).get("image")) or []
    srcs = [z for z in srcs if isinstance(z, dict) and z.get("url")]
    if not srcs: return None
    return max(srcs, key=lambda z: z.get("width") or z.get("maxWidth") or 0)["url"]


def _spotify_entity(kind, sid):
    """صفحه‌ی embed اسپاتیفای (بدون لاگین و بدون API key) — دیتای آهنگ/پلی‌لیست داخل __NEXT_DATA__ هست."""
    last = None
    for suffix in ("", "?utm_source=oembed"):   # بعضی وقت‌ها فقط یکی از دو آدرس دیتا می‌ده
        try:
            r = requests.get(f"https://open.spotify.com/embed/{kind}/{sid}{suffix}",
                             headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=25)
            if r.status_code == 404:
                raise _MusicError("این لینک پیدا نشد؛ پلی‌لیست‌های خصوصی پشتیبانی نمی‌شن (باید عمومی باشه).")
            r.raise_for_status()
            m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
            if not m: raise RuntimeError("embed بدون دیتا")
            data = json.loads(m.group(1))
            ent = ((((data.get("props") or {}).get("pageProps") or {}).get("state") or {}).get("data") or {}).get("entity")
            if not ent: ent = _sp_find_entity(data)
            if not ent: raise RuntimeError("entity خالی")
            return ent
        except _MusicError: raise
        except Exception as e: last = e
    raise last


def _sp_find_entity(node, depth=0):
    """اگه ساختار JSON اسپاتیفای جابه‌جا شده بود، اولین دیکشنری شبیه «آهنگ/لیست» (name/title + artists/trackList) رو پیدا می‌کنه."""
    if depth > 8: return None
    if isinstance(node, dict):
        if (node.get("name") or node.get("title")) and (node.get("artists") or node.get("trackList") or node.get("duration")):
            return node
        for v in node.values():
            r = _sp_find_entity(v, depth + 1)
            if r: return r
    elif isinstance(node, list):
        for v in node[:50]:
            r = _sp_find_entity(v, depth + 1)
            if r: return r
    return None


def _spotify_track_fallback(sid):
    """راه پشتیبان آهنگ تکی: تگ‌های og صفحه‌ی آهنگ (اسم از og:title، خواننده از og:description)، و در آخر oEmbed."""
    try:
        r = requests.get(f"https://open.spotify.com/track/{sid}",
                         headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=20)
        page = r.text or ""
        def meta(prop):
            m = (re.search(r'<meta[^>]+property="%s"[^>]+content="(.*?)"' % prop, page)
                 or re.search(r'<meta[^>]+content="(.*?)"[^>]+property="%s"' % prop, page))
            return html.unescape(m.group(1)).strip() if m else ""
        title, desc = meta("og:title"), meta("og:description")
        artist = ""
        mt = re.match(r"^(.*?)\s+-\s+song(?: and lyrics)?\s+by\s+(.*?)(?:\s*\|\s*Spotify)?$", title, re.I)
        if mt: title, artist = mt.group(1).strip(), mt.group(2).strip()
        desc = re.sub(r"^Listen to .*? on Spotify\.\s*", "", desc, flags=re.I)
        if not artist and "·" in desc: artist = desc.split("·")[0].strip()
        if title: return [{"title": title, "artist": artist, "duration": 0, "cover": meta("og:image") or None, "id": sid}]
    except Exception as e:
        _bug(f"[DL] Spotify og {sid}: {e!r}")
    j = requests.get("https://open.spotify.com/oembed", params={"url": f"https://open.spotify.com/track/{sid}"},
                     headers={"User-Agent": _BROWSER_UA}, timeout=20).json()
    if j.get("title"): return [{"title": j["title"].strip(), "artist": "", "duration": 0, "cover": j.get("thumbnail_url"), "id": sid}]
    return []


def _spotify_track_info(sid):
    """(blocking) مشخصات دقیق یک آهنگ از embed خودش: {"cover","artist","duration","title"} — برای پلی‌لیست‌ها که توی دیتای لیست کاور هر آهنگ نیست."""
    ent = _spotify_entity("track", sid)
    return {"title": (ent.get("name") or ent.get("title") or "").strip(), "artist": _sp_artists(ent),
            "duration": _sp_ms_to_sec(ent.get("duration")), "cover": _sp_cover(ent)}


def _spotify_fetch(url):
    kind, sid = _spotify_ref(url)
    if not kind: raise _MusicError("لینک اسپاتیفای معتبر نیست.")
    ent = None
    try: ent = _spotify_entity(kind, sid)
    except _MusicError: raise
    except Exception as e: _bug(f"[DL] Spotify embed {kind}/{sid}: {e!r}")
    name, tracks = "", []
    if ent:
        name = (ent.get("name") or ent.get("title") or "").strip()
        if kind == "track":
            if name: tracks = [{"title": name, "artist": _sp_artists(ent), "duration": _sp_ms_to_sec(ent.get("duration")), "cover": _sp_cover(ent), "id": sid}]
        else:
            # آلبوم: کاور خودِ آلبوم برای همه‌ی آهنگ‌هاش درسته. پلی‌لیست: کاور لیست مال آهنگ‌ها نیست؛ کاور هر آهنگ جدا (موقع دانلود) گرفته می‌شه
            cover = _sp_cover(ent) if kind == "album" else None
            for it in ent.get("trackList") or []:
                if not isinstance(it, dict): continue
                t = (it.get("title") or it.get("name") or "").strip()
                if t:
                    mid = re.search(r"track[:/]([A-Za-z0-9]{22})", str(it.get("uri") or it.get("id") or ""))
                    tracks.append({"title": t, "artist": _sp_artists(it), "duration": _sp_ms_to_sec(it.get("duration")),
                                   "cover": cover, "id": mid.group(1) if mid else None})
    if kind == "track" and not tracks:
        try: tracks = _spotify_track_fallback(sid)
        except Exception as e: _bug(f"[DL] Spotify og {sid}: {e!r}")
    if not tracks:
        raise _MusicError("نتونستم اطلاعات این لینک رو از اسپاتیفای بخونم؛ لینک رو چک کن (پلی‌لیست باید عمومی باشه).")
    return {"platform": "Spotify", "kind": kind, "name": name or "Spotify", "tracks": tracks}


def _music_fetch_meta(url, platform):
    """(blocking) خروجی: {"kind": track|playlist|album, "name", "tracks": [{"title","artist","duration","cover"}]}"""
    if platform == "Spotify": return _spotify_fetch(url)
    if platform == "SoundCloud": return _soundcloud_fetch(url)
    if platform == "Apple Music": return _apple_fetch(url)
    if platform == "YouTube Music": return _ytdlp_music_fetch(url, "YouTube Music")
    raise _MusicError("این پلتفرم هنوز پشتیبانی نمی‌شه.")


# ───── اپل‌موزیک: مشخصات از iTunes API (عمومی)؛ فایل از طریق song.link پیدا می‌شه ─────
def _apple_art(u, size=600):
    return re.sub(r"/\d+x\d+(bb|cc)?\.(jpg|png)", f"/{size}x{size}bb.jpg", u) if u else None

def _apple_lookup(aid, cc="us", entity=None):
    prm = {"id": aid, "country": cc}
    if entity: prm["entity"] = entity
    r = requests.get("https://itunes.apple.com/lookup", params=prm, headers={"User-Agent": _BROWSER_UA}, timeout=20)
    r.raise_for_status()
    return r.json().get("results") or []

def _apple_track_dict(x):
    return {"title": (x.get("trackName") or "").strip(), "artist": (x.get("artistName") or "").strip(),
            "duration": int((x.get("trackTimeMillis") or 0) / 1000), "cover": _apple_art(x.get("artworkUrl100")),
            "src_url": x.get("trackViewUrl"), "apple_id": str(x.get("trackId") or ""), "id": None}

def _apple_track_info(aid, cc="us"):
    for x in _apple_lookup(aid, cc):
        if x.get("trackId"): return _apple_track_dict(x)
    raise RuntimeError("apple lookup خالی")

def _apple_fetch(url):
    m = re.search(r"/([a-z]{2})/(song|album|playlist)/(?:[^/?#]+/)?((?:pl\.)?[\w.-]+)", url or "", re.I)
    if not m: raise _MusicError("لینک اپل‌موزیک معتبر نیست.")
    cc, kind, ident = m.group(1).lower(), m.group(2).lower(), m.group(3)
    qi = re.search(r"[?&]i=(\d+)", url)
    try:
        if kind == "song" or qi:
            aid = qi.group(1) if qi else ident
            t = _apple_track_info(aid, cc)
            return {"platform": "Apple Music", "kind": "track", "name": t["title"], "tracks": [t]}
        if kind == "album":
            res = _apple_lookup(ident, cc, "song")
            tracks = [_apple_track_dict(x) for x in res if x.get("wrapperType") == "track" and x.get("trackName")]
            name = next((x.get("collectionName") for x in res if x.get("wrapperType") == "collection"), "Apple Music")
            if tracks: return {"platform": "Apple Music", "kind": "album", "name": name or "Apple Music", "tracks": tracks}
        else:   # پلی‌لیست: لیست آهنگ‌ها داخل JSON-LD صفحه
            r = requests.get(f"https://music.apple.com/{cc}/playlist/{ident}", headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=25)
            if r.status_code == 404: raise _MusicError("این پلی‌لیست پیدا نشد (باید عمومی باشه).")
            r.raise_for_status()
            lm = re.search(r'<script[^>]*id="schema:music-playlist"[^>]*>(.*?)</script>', r.text, re.S)
            data = json.loads(lm.group(1)) if lm else {}
            tracks = []
            for it in data.get("track") or []:
                tu = it.get("url") or ""
                qm = re.search(r"[?&]i=(\d+)", tu) or re.search(r"/(\d+)(?:[?#]|$)", tu)
                ba = it.get("byArtist")
                if isinstance(ba, list): ba = ", ".join((a.get("name") if isinstance(a, dict) else str(a)) for a in ba)
                elif isinstance(ba, dict): ba = ba.get("name")
                dm = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", it.get("duration") or "")
                dur = (int(dm.group(1) or 0) * 3600 + int(dm.group(2) or 0) * 60 + int(dm.group(3) or 0)) if dm else 0
                if it.get("name"):
                    tracks.append({"title": it["name"].strip(), "artist": (ba or "").strip(), "duration": dur, "cover": None,
                                   "src_url": tu or None, "apple_id": qm.group(1) if qm else "", "id": None})
            if tracks: return {"platform": "Apple Music", "kind": "playlist", "name": data.get("name") or "Apple Music", "tracks": tracks}
    except _MusicError: raise
    except Exception as e: _bug(f"[DL] Apple {kind}/{ident}: {e!r}")
    raise _MusicError("نتونستم اطلاعات این لینک رو از اپل‌موزیک بخونم؛ لینک رو چک کن (پلی‌لیست باید عمومی باشه).")


# ───── song.link (Odesli): لینک آهنگ در پلتفرم‌های دیگه (دقیقاً همون آهنگ، بر پایه‌ی ISRC/تطبیق خودِ سایت) ─────
_ODESLI_LOCK = threading.Lock()
_ODESLI_LAST = [0.0]

def _songlink_page_links(url):
    """صفحه‌ی عمومی song.link/<لینک> رو می‌خونه و لینک‌های YouTube Music / YouTube / SoundCloud همون آهنگ رو درمیاره.
    (API عمومی بسته شده؛ صفحه‌ی سایت هنوز کار می‌کنه.) اگه دیتا داخل HTML نباشه لیست خالی برمی‌گرده."""
    out, seen = [], set()
    pat = {
        "ytm": re.compile(r"https?://music\.youtube\.com/watch\?v=[\w-]{11}"),
        "yt": re.compile(r"https?://(?:www\.)?youtube\.com/watch\?v=[\w-]{11}|https?://youtu\.be/[\w-]{11}"),
        "sc": re.compile(r"https?://(?:www\.)?soundcloud\.com/[\w.-]+/(?!sets/|tracks$|likes$|albums$|popular|reposts$)[\w.-]+"),
    }
    found = {"ytm": [], "yt": [], "sc": []}
    for base in ("https://song.link/", "https://odesli.co/"):
        try:
            with _ODESLI_LOCK:
                wait = max(0.0, _ODESLI_LAST[0] + 3.0 - time.time())
                if wait: time.sleep(wait)
                _ODESLI_LAST[0] = time.time()
            r = requests.get(base + url, headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=30, allow_redirects=True)
            if r.status_code == 429:
                time.sleep(20); continue
            if r.status_code != 200: continue
            body = r.text.replace("\\u002F", "/").replace("\\u0026", "&").replace("\\/", "/").replace("&amp;", "&")
            for k, rx in pat.items():
                for m in rx.finditer(body):
                    u = m.group(0)
                    if u not in seen: seen.add(u); found[k].append(u)
            if found["ytm"] or found["yt"] or found["sc"]: break
        except Exception as e:
            _bug(f"[DL] song.link صفحه {base}: {e!r}")
    # صفحه‌ی song.link معمولاً لینک اول هر پلتفرم رو همون آهنگ می‌ذاره؛ فقط اولی هر گروه برداشته می‌شه
    for k, plat in (("ytm", "YouTube"), ("yt", "YouTube"), ("sc", "SoundCloud")):
        if found[k]:
            u = found[k][0].replace("music.youtube.com", "www.youtube.com")
            if (plat, u) not in out: out.append((plat, u))
    return out


def _odesli_links(url):
    """[(پلتفرم, لینک)] برای دانلود، به ترتیب اولویت: YouTube Music، YouTube، SoundCloud.
    اول (فقط اگه ODESLI_API_KEY داری و توی لیست مجاز هستی) API رسمی؛ وگرنه صفحه‌ی عمومی song.link."""
    if ODESLI_API_KEY:
        try:
            r = requests.get("https://api.song.link/v1-alpha.1/links", params={"url": url, "userCountry": "US", "songIfSingle": "true", "key": ODESLI_API_KEY},
                             headers={"User-Agent": _BROWSER_UA}, timeout=25)
            if r.status_code == 200:
                lp = r.json().get("linksByPlatform") or {}
                out = []
                for k in ("youtubeMusic", "youtube", "soundcloud"):
                    u = (lp.get(k) or {}).get("url")
                    if u: out.append(("SoundCloud" if k == "soundcloud" else "YouTube", u.replace("music.youtube.com", "www.youtube.com")))
                if out: return out
        except Exception as _swl: _swallowed(_swl)
    return _songlink_page_links(url)

def _soundcloud_fetch(url):
    return _ytdlp_music_fetch(url, "SoundCloud")


def _ytdlp_music_fetch(url, platform):
    """ساندکلاد / یوتیوب موزیک: آهنگ تکی یا پلی‌لیست. هر آهنگ لینک خودش رو داره و مستقیم از خود همون پلتفرم دانلود می‌شه (بدون سرچ).
    اسم/خواننده/کاور واقعی هر آهنگ موقع دانلود از خودِ اطلاعات پلتفرم جایگزین می‌شه (لیست‌ها معمولاً این فیلدها رو کامل نمی‌دن)."""
    import yt_dlp
    sc = platform == "SoundCloud"
    if sc and ("on.soundcloud.com" in url.lower() or "snd.sc" in url.lower()):   # لینک کوتاه
        try: url = requests.get(url, headers={"User-Agent": _BROWSER_UA}, timeout=20, allow_redirects=True).url
        except Exception as _swl: _swallowed(_swl)
    # آهنگ تکی: یوتیوب برای تک‌ویدیو «کل اطلاعات + انتخاب فرمت» رو هم حساب می‌کنه و اگه فرمت صوتی همون لحظه پیدا نشه خطا می‌ده
    # (توی پلی‌لیست extract_flat این مرحله رو رد می‌کنه؛ برای همین فقط آهنگ تکی خراب بود). اینجا فقط مشخصات لازمه نه فرمت.
    m_vid = None if sc else re.search(r"[?&]v=([\w-]{11})", url)
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True,
            "socket_timeout": 25, "playlistend": MUSIC_PLAYLIST_MAX + 1, "ignore_no_formats_error": True}
    wd = None
    if not sc:
        opts["noplaylist"] = bool(m_vid)   # لینک آهنگِ داخل رادیو/میکس (watch?v=...&list=...) فقط همان یک آهنگ
        try:
            wd = tempfile.mkdtemp(prefix="ytm_")
            ck = _prepare_yt_cookies(wd)
            if ck: opts["cookiefile"] = ck
        except Exception as _swl: _swallowed(_swl)
    if DL_PROXY.strip() and (DL_PROXY_ALL or not sc): opts["proxy"] = DL_PROXY.strip()
    try:
        with yt_dlp.YoutubeDL(opts) as ydl: info = ydl.extract_info(url, download=False)
    except Exception as e:
        if m_vid:   # آهنگ تکی: مشخصات واقعی (اسم/خواننده/کاور) موقع دانلود از خودِ ویدیو جایگزین می‌شه؛ پس با شناسه‌ی ویدیو ادامه بده
            _bug(f"[DL] {platform} خواندن مشخصات آهنگ تکی ناموفق بود؛ مستقیم با شناسه دانلود می‌شه: {e!r}")
            info = {"id": m_vid.group(1), "webpage_url": f"https://www.youtube.com/watch?v={m_vid.group(1)}"}
        else:
            raise _MusicError(f"خواندن لینک {platform} ناموفق بود: {_dl_error_text('SoundCloud' if sc else 'YouTube', e)}")
    finally:
        if wd: shutil.rmtree(wd, ignore_errors=True)
    def cover(e):
        th = [z for z in (e.get("thumbnails") or []) if isinstance(z, dict) and z.get("url")]
        if th: return max(th, key=lambda z: (z.get("width") or 0) * (z.get("height") or 0))["url"]
        return e.get("thumbnail")
    def mk(e, fallback_url=None):
        u = e.get("webpage_url") or e.get("url") or fallback_url
        if not sc and (not u or not str(u).startswith("http")) and e.get("id"): u = "https://www.youtube.com/watch?v=" + e["id"]
        if not u or not str(u).startswith("http"): return None
        if not sc: u = u.replace("music.youtube.com", "www.youtube.com")
        art = (e.get("artist") or e.get("uploader") or e.get("channel") or "").strip()
        art = re.sub(r"\s*-\s*Topic$", "", art)
        return {"title": (e.get("track") or e.get("title") or "").strip() or ("SoundCloud" if sc else "YouTube Music"), "artist": art,
                "duration": int(e.get("duration") or 0), "cover": cover(e), "url": u, "id": None, "src": "SoundCloud" if sc else "YouTube"}
    info = info or {}
    ents = [e for e in (info.get("entries") or []) if e]
    if ents:
        tracks = [t for t in (mk(e) for e in ents) if t]
        kind = "playlist"
    else:
        t = mk(info, url); tracks = [t] if t else []; kind = "track"
    if not tracks: raise _MusicError(f"آهنگی توی این لینک {platform} پیدا نشد (ممکنه خصوصی باشه).")
    return {"platform": platform, "kind": kind, "name": (info.get("title") or platform).strip(), "tracks": tracks}


def _music_download_direct(tr, workdir):
    """(blocking) دانلود مستقیم از لینک خودِ آهنگ (ساندکلاد / یوتیوب موزیک). خروجی: مسیر فایل صوتی.
    اسم، خواننده، مدت و کاور واقعی از اطلاعاتی که موقع دانلود از خود پلتفرم گرفته شده جایگزین می‌شه."""
    src = tr.get("src") or "SoundCloud"
    with _DL_GATE:
        _dl_pace(src)
        sub = tempfile.mkdtemp(dir=workdir, prefix="d_")
        inf = {}
        path = _music_to_mp3(_music_download_url(tr["url"], src, sub, inf))
    try:
        if inf:
            t = (inf.get("track") or inf.get("title") or "").strip()
            a = (inf.get("artist") or ", ".join(inf.get("artists") or []) or inf.get("uploader") or inf.get("channel") or "").strip()
            a = re.sub(r"\s*-\s*Topic$", "", a)
            if t: tr["title"] = t
            if a: tr["artist"] = a
            if inf.get("duration"): tr["duration"] = int(inf["duration"])
            th = [z for z in (inf.get("thumbnails") or []) if isinstance(z, dict) and z.get("url")]
            c = max(th, key=lambda z: (z.get("width") or 0) * (z.get("height") or 0))["url"] if th else inf.get("thumbnail")
            if c: tr["cover"] = c
    except Exception as _swl: _swallowed(_swl)
    return path


def _music_tokens(txt):
    return re.findall(r"\w+", (txt or "").lower())


def _music_core_title(title):
    """اسم اصلی آهنگ بدون پرانتز/براکت و پسوندهایی مثل «- Remastered 2011»، تا موقع تطبیق با عنوان یوتیوب الکی جریمه نشه."""
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", title or "")
    t = t.split(" - ")[0]
    return t.strip() or title or ""


def _music_score(e, title, artist, dur):
    """هرچی کمتر بهتر: اختلاف مدت با نسخه‌ی اصلی + جریمه‌ی ریمیکس/لایو/کاور و...؛ مگه اینکه خودِ اسم آهنگ اون کلمه رو داشته باشه.
    خواننده هم چک می‌شه: نتیجه‌ای که اسم خواننده‌ی اسپاتیفای توش (عنوان/کانال) نیست، آهنگ هم‌نام یه خواننده‌ی دیگه حساب می‌شه."""
    uploader = e.get("uploader") or e.get("channel") or ""
    t = ((e.get("title") or "") + " " + uploader).lower()
    orig = (title + " " + artist).lower()
    ed = e.get("duration") or 0
    s = 0.0
    if dur and ed:
        diff = abs(ed - dur); s += diff
        if diff > 20: s += 1000
    elif ed and ed > 900: s += 1000
    for w in _MUSIC_BAD_WORDS:
        if re.search(r"\b" + re.escape(w) + r"\b", t) and not re.search(r"\b" + re.escape(w) + r"\b", orig): s += 60
    ttoks = set(_music_tokens(t))
    toks = _music_tokens(_music_core_title(title))
    if toks: s += 60 * (1 - sum(1 for w in toks if w in ttoks) / len(toks))   # اسم آهنگ باید توی عنوان نتیجه باشه
    names = [a.strip() for a in re.split(r",|&|\bfeat\.?\b|\bft\.?\b|\bx\b|;|،", artist or "", flags=re.I) if a.strip()]
    if names:
        hit = any(all(w in ttoks for w in _music_tokens(n)) for n in names if _music_tokens(n))
        s += -5 if hit else 80
    if uploader.lower().endswith("- topic"): s -= 15   # کانال‌های «Artist - Topic» نسخه‌ی رسمی همون آهنگن
    return s


def _music_search(prefix, query, proxy, cookiefile=None):
    """(blocking) سرچ سبک (بدون دانلود) با yt-dlp؛ خروجی: لیست نتایج با کلید _url."""
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "skip_download": True, "socket_timeout": 25}
    if proxy: opts["proxy"] = proxy
    if cookiefile: opts["cookiefile"] = cookiefile
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(prefix + query, download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        if not e: continue
        u = e.get("webpage_url") or e.get("url") or ""
        if not u.startswith("http"):
            if e.get("id") and "youtube" in (e.get("ie_key") or "").lower(): u = "https://www.youtube.com/watch?v=" + e["id"]
            else: continue
        if "music.youtube.com" in u: u = u.replace("music.youtube.com", "www.youtube.com")
        e = dict(e); e["_url"] = u
        out.append(e)
    return out


def _music_download_url(url, src, workdir, info_out=None):
    import yt_dlp
    opts = _ytdlp_base_opts("YouTube" if src == "YouTube" else src, workdir)
    opts.update({"format": "bestaudio[ext=m4a]/bestaudio/best", "noplaylist": True, "max_filesize": MUSIC_MAX_BYTES})
    if src == "YouTube":
        yck = _prepare_yt_cookies(workdir)
        if yck: opts["cookiefile"] = yck
    with yt_dlp.YoutubeDL(opts) as ydl:
        _inf = ydl.extract_info(url, download=True)
    if info_out is not None and isinstance(_inf, dict): info_out.update(_inf)
    exts = _AUDIO_EXTS + (".webm", ".mp4", ".mkv")
    files = [os.path.join(workdir, n) for n in sorted(os.listdir(workdir))
             if n.lower().endswith(exts) and os.path.getsize(os.path.join(workdir, n)) > 0]
    if not files: raise RuntimeError("فایلی دانلود نشد (احتمالاً حجمش بیشتر از حد مجازه).")
    return files[0]


def _music_to_mp3(path):
    """فرمت‌های غیر m4a/mp3 (مثل webm/opus) رو اگه ffmpeg باشه به mp3 تبدیل می‌کنه تا تلگرام به‌عنوان آهنگ پخشش کنه."""
    if path.lower().endswith((".m4a", ".mp3")) or not shutil.which("ffmpeg"): return path
    out = os.path.splitext(path)[0] + ".mp3"
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-b:a", "192k", out],
                       timeout=180, check=True, stdin=subprocess.DEVNULL)
        if os.path.exists(out) and os.path.getsize(out) > 0: return out
    except Exception as _swl: _swallowed(_swl)
    return path


def _audio_duration(path):
    if not shutil.which("ffprobe"): return 0
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
                           capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        return int(float((r.stdout or "0").strip() or 0))
    except Exception as _swl:
        _swallowed(_swl); return 0


def _music_cover(url, workdir, size=320, name="cover.jpg", square=False):
    """کاور اسپاتیفای → تامبنیل jpg کوچیک برای آهنگ تلگرام (اگه نشد None)."""
    if not url: return None
    try:
        import io
        from PIL import Image
        r = requests.get(url, headers={"User-Agent": _BROWSER_UA}, timeout=15)
        if r.status_code != 200 or len(r.content) < 1000: return None
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        if square and im.width != im.height:   # کاور یوتیوب ۱۶:۹ است؛ وسطش را مربع می‌بُریم تا مثل کاور آهنگ دربیاید
            _m = min(im.width, im.height); _l, _t = (im.width - _m) // 2, (im.height - _m) // 2
            im = im.crop((_l, _t, _l + _m, _t + _m))
        im.thumbnail((size, size))
        p = os.path.join(workdir, name)
        im.save(p, "JPEG", quality=85)
        return p
    except Exception as _swl:
        _swallowed(_swl); return None


def _music_finalize(path, tr, cover_path=None):
    """فایل صوتی رو برای ذخیره توی «موزیک‌های گوشی» آماده می‌کنه: تگ‌های واقعی (اسم، خواننده، کاور) داخل خودِ فایل نوشته می‌شه
    و اسم فایل «Artist - Title» می‌شه (قبلاً اسم عددیِ yt-dlp بود و تگی نداشت). اگه ffmpeg نبود یا شکست خورد، فقط اسم فایل عوض می‌شه."""
    try:
        title = (tr.get("title") or "").strip(); artist = (tr.get("artist") or "").strip()
        if not title: return path
        ext = os.path.splitext(path)[1].lower() or ".mp3"
        base = f"{artist} - {title}" if artist else title
        base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", base)
        base = re.sub(r"\s+", " ", base).strip(" .")[:110] or "music"
        out = os.path.join(os.path.dirname(path), base + ext)
        if out == path: return path
        done = False
        if shutil.which("ffmpeg") and ext in (".mp3", ".m4a"):
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", path]
            use_cov = bool(cover_path and os.path.isfile(cover_path))
            if use_cov: cmd += ["-i", cover_path]
            cmd += ["-map", "0:a"] + (["-map", "1:v"] if use_cov else []) + ["-map_metadata", "-1", "-c", "copy"]
            if ext == ".mp3":
                cmd += ["-id3v2_version", "3"]
                if use_cov: cmd += ["-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
            elif use_cov:
                cmd += ["-disposition:v:0", "attached_pic"]
            cmd += ["-metadata", f"title={title}", "-metadata", f"artist={artist}", "-metadata", f"album_artist={artist}", out]
            try:
                subprocess.run(cmd, timeout=120, check=True, stdin=subprocess.DEVNULL, capture_output=True)
                done = os.path.exists(out) and os.path.getsize(out) > 0
            except Exception as _swl:
                _swallowed(_swl)
                if use_cov:   # بدون کاور هم تلاش کن (بعضی فایل‌ها کاور رو قبول نمی‌کنن)
                    try:
                        c2 = ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-map", "0:a", "-map_metadata", "-1", "-c", "copy"] + (["-id3v2_version", "3"] if ext == ".mp3" else []) + \
                             ["-metadata", f"title={title}", "-metadata", f"artist={artist}", "-metadata", f"album_artist={artist}", out]
                        subprocess.run(c2, timeout=120, check=True, stdin=subprocess.DEVNULL, capture_output=True)
                        done = os.path.exists(out) and os.path.getsize(out) > 0
                    except Exception as _swl2: _swallowed(_swl2)
        if not done:
            shutil.copyfile(path, out)
        try: os.remove(path)
        except Exception as _swl: _swallowed(_swl)
        return out
    except Exception as _swl:
        _swallowed(_swl); return path


def _yt_blocked(err):
    t = _ANSI_RE.sub("", str(err)).lower()
    return "not a bot" in t or "sign in to confirm" in t or _is_rate_limited(err)


def _music_download_track(tr, workdir):
    """(blocking) سرچ → انتخاب بهترین نتیجه (نزدیک‌ترین مدت، خواننده‌ی درست، بدون ریمیکس/لایو) → دانلود. خروجی: مسیر فایل صوتی.
    ترتیب منابع: YouTube Music (نسخه‌ی رسمی آهنگ) ← جستجوی عادی یوتیوب ← ساندکلاد. اگه نتیجه‌ی خوبی پیدا نشد، بهترینِ موجود (رفتار قبلی)."""
    global _MUSIC_YT_SKIP_UNTIL
    title, artist, dur = tr["title"], tr.get("artist") or "", int(tr.get("duration") or 0)
    # ۱) اول از طریق song.link همون آهنگ دقیق رو پیدا کن (بر پایه‌ی لینک خودِ اسپاتیفای/اپل‌موزیک، نه سرچ اسم)
    src_url = tr.get("src_url") or (f"https://open.spotify.com/track/{tr['id']}" if tr.get("id") else None)
    if src_url:
        try: links = _odesli_links(src_url)
        except Exception as e:
            links = []; _bug(f"[DL] song.link {src_url}: {e!r}")
        for plat, u in links:
            if plat == "YouTube" and time.time() < _MUSIC_YT_SKIP_UNTIL: continue
            try:
                with _DL_GATE:
                    _dl_pace(plat)
                    sub = tempfile.mkdtemp(dir=workdir, prefix="d_")
                    return _music_to_mp3(_music_download_url(u, plat, sub))
            except Exception as ex:
                if plat == "YouTube" and _yt_blocked(ex): _MUSIC_YT_SKIP_UNTIL = time.time() + 600
                _bug(f"[DL] دانلود از لینک song.link ({plat}) نشد: {ex!r}")
    # ۲) اگه song.link لینکی نداشت یا دانلود نشد: روش قبلی (سرچ)
    q_main = f"{artist} - {title} audio".strip(" -")
    q_plain = f"{artist} {title}".strip()
    sources = [("YouTube", ("https://music.youtube.com/search?q=" + urllib.parse.quote(q_plain) + "#songs"), ""),
               ("YouTube", "ytsearch5:", q_main),
               ("SoundCloud", "scsearch5:", q_plain)]
    if time.time() < _MUSIC_YT_SKIP_UNTIL: sources.sort(key=lambda x: x[0] != "SoundCloud")
    ck = None
    try: ck = _prepare_yt_cookies(workdir)
    except Exception as _swl: _swallowed(_swl)
    last = None
    fallback = None   # (score, src, entries) بهترین نتیجه‌ی «نه‌چندان خوب» تا اگه منبع بعدی بهتر نداشت ازش استفاده بشه

    def attempt(src, ents):
        nonlocal last
        for e in ents[:2]:   # بهترین نتیجه؛ اگه دانلود نشد، نفر بعدی
            sub = tempfile.mkdtemp(dir=workdir, prefix="d_")
            try:
                return _music_to_mp3(_music_download_url(e["_url"], src, sub))
            except Exception as ex:
                last = ex
                if src == "YouTube" and _yt_blocked(ex):
                    globals()["_MUSIC_YT_SKIP_UNTIL"] = time.time() + 600
                    break
        return None

    with _DL_GATE:
        for src, prefix, q in sources:
            try:
                _dl_pace(src)
                proxy = DL_PROXY.strip() if (src == "YouTube" or DL_PROXY_ALL) else ""
                ents = _music_search(prefix, q, proxy, ck if src == "YouTube" else None)
            except Exception as e:
                last = e
                if src == "YouTube" and _yt_blocked(e): _MUSIC_YT_SKIP_UNTIL = time.time() + 600
                continue
            if not ents:
                last = RuntimeError("نتیجه‌ای پیدا نشد."); continue
            scored = sorted(((_music_score(e, title, artist, dur), e) for e in ents), key=lambda x: x[0])
            best = scored[0][0]
            ents = [e for _, e in scored]
            if best >= 100:   # مدت یا خواننده نمی‌خونه؛ اول بقیه‌ی منابع رو هم امتحان کن
                if fallback is None or best < fallback[0]: fallback = (best, src, ents)
                continue
            path = attempt(src, ents)
            if path: return path
        if fallback:
            path = attempt(fallback[1], fallback[2])
            if path: return path
    raise last or RuntimeError("آهنگ پیدا نشد.")


def _music_error_text(err):
    if isinstance(err, _MusicError): return str(err)
    if _yt_blocked(err):
        return "یوتیوب IP سرور رو مشکوک دونسته و ساندکلاد هم نسخه‌ی مناسبی نداشت؛ برای رفعش فایل کوکی یوتیوب (yt_cookies.txt کنار core_bot.py) لازمه."
    return _dl_error_text("YouTube", err)


def _yt_cookie_check():
    """(blocking) گزارش سلامت کوکی یوتیوب + JS runtime + yt-dlp. مقدار کوکی‌ها هیچ‌جا نشون داده نمی‌شه."""
    import tempfile as _tf
    L = []
    work = _tf.mkdtemp(prefix="ckt_")
    try:
        # ۱) فایل کوکی
        local = _yt_local_cookie_file()
        if local: L.append(f"📄 فایل کوکی پیدا شد: `{os.path.basename(local)}`")
        else:
            names = "، ".join(f"`{n}`" for n in _YT_COOKIE_NAMES[:4])
            return "❌ فایل کوکی پیدا نشد.\nفایل رو دقیقاً کنار `core_bot.py` با یکی از این اسم‌ها بذار: " + names + "\n(بعد از گذاشتنش ربات رو ریستارت کن)."
        ck = _prepare_yt_cookies(work)
        if not ck: return "\n".join(L + ["❌ فایل کوکی خوانده نشد (خالیه یا خرابه)."])
        # ۲) محتوای کوکی
        rows = []
        with open(ck, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#HttpOnly_"): line = line[len("#HttpOnly_"):]
                elif not line or line.startswith("#"): continue
                part = line.split("\t")
                if len(part) >= 7: rows.append(part)
        yt = [r for r in rows if "youtube.com" in r[0] or "google.com" in r[0]]
        L.append(f"🍪 تعداد کوکی: {len(rows)} (مربوط به یوتیوب/گوگل: {len(yt)})")
        if not yt:
            L.append("❌ هیچ کوکی‌ای برای youtube.com / google.com توی فایل نیست؛ احتمالاً کوکی سایت دیگه‌ای export شده.")
        names = {r[5]: r for r in yt}
        key = [n for n in ("SID", "HSID", "SSID", "APISID", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO") if n in names]
        miss = [n for n in ("SID", "__Secure-3PSID", "LOGIN_INFO") if n not in names]
        L.append(f"🔑 کوکی‌های لاگین: {len(key)} از ۸" + (f" — کم‌شده: {', '.join(miss)}" if miss else ""))
        now = time.time(); exps = []
        for n in key:
            try:
                e = int(float(names[n][4]))
                if e > 0: exps.append((e, n))
            except Exception as _swl: _swallowed(_swl)
        if exps:
            e0, n0 = min(exps)
            if e0 < now: L.append(f"⚠️ کوکی `{n0}` منقضی شده.")
            else: L.append(f"⏳ اولین انقضا: {int((e0 - now) / 86400)} روز دیگه (`{n0}`)")
        # ۳) yt-dlp و JS runtime
        import yt_dlp
        rts = [n for n in ("deno", "node", "quickjs", "bun") if shutil.which(n)]
        try:
            import yt_dlp_ejs  # noqa: F401
            ejs = "نصب‌شده"
        except Exception: ejs = "نصب نیست (از گیت‌هاب گرفته می‌شه)"
        L.append(f"🧩 yt-dlp {yt_dlp.version.__version__} | JS runtime: " + (", ".join(rts) if rts else "❌ هیچ‌کدوم نصب نیست") + f" | yt-dlp-ejs: {ejs}")
        L.append("🎬 ffmpeg: " + ("نصب است" if shutil.which("ffmpeg") else "❌ نصب نیست (تگ و کاور آهنگ‌ها و ادغام ویدیو کار نمی‌کند؛ چند دقیقه بعد از اجرای ربات دوباره تست کن)"))
        # ۴) تست زنده: لاگین بودن (فید تاریخچه فقط با اکانت لاگین‌شده باز می‌شه)
        o = {"quiet": True, "no_warnings": True, "extract_flat": True, "playlistend": 1, "cookiefile": ck, "socket_timeout": 25}
        try:
            with yt_dlp.YoutubeDL(o) as y: y.extract_info("https://www.youtube.com/feed/history", download=False)
            L.append("✅ لاگین: کوکی فعاله و اکانت شناخته شد.")
        except Exception as e:
            t = _ANSI_RE.sub("", str(e)).lower()
            if any(k in t for k in ("sign in", "log in", "login", "authenticat", "cookies")):
                L.append("❌ لاگین: یوتیوب کوکی رو به‌عنوان اکانت لاگین‌شده قبول نکرد (منقضی/ابطال‌شده). دوباره export کن.")
            else:
                L.append("❔ لاگین: تست قطعی نبود — " + _ANSI_RE.sub("", str(e))[:120])
        # ۵) تست زنده: فرمت‌های ویدیو
        o2 = _ytdlp_base_opts("YouTube", work); o2.update({"cookiefile": ck, "skip_download": True, "format": None})
        o2.pop("format", None); o2.pop("max_filesize", None)
        try:
            with yt_dlp.YoutubeDL(o2) as y:
                info = y.extract_info("https://www.youtube.com/watch?v=jNQXAC9IVRw", download=False, process=False)
            fm = [f for f in (info.get("formats") or []) if (f.get("vcodec") not in (None, "none") or f.get("acodec") not in (None, "none"))]
            if fm: L.append(f"✅ فرمت ویدیو: {len(fm)} فرمت قابل دانلود پیدا شد.")
            else: L.append("❌ فرمت ویدیو: فقط تصویر/استوری‌برد برگشت؛ یعنی چالش جاوااسکریپت حل نشد (JS runtime نصب نیست یا yt-dlp قدیمیه).")
        except Exception as e:
            L.append("❌ فرمت ویدیو: " + _dl_error_text("YouTube", e)[:160])
        return "\n".join(L)
    except Exception as e:
        return "\n".join(L + [f"❌ خطا در تست: {_ANSI_RE.sub('', str(e))[:150]}"])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ig_cookie_check():
    """(blocking) گزارش سلامت کوکی اینستاگرام (اکانت دوم). مقدار کوکی‌ها هیچ‌جا نشون داده نمی‌شه."""
    import tempfile as _tf
    L = []
    work = _tf.mkdtemp(prefix="ckti_")
    try:
        src = _ig_cookie_source()
        if not src:
            return "❌ فایل کوکی پیدا نشد.\nفایل رو با اسم `ig_cookies.txt` کنار `core_bot.py` بذار و بعدش ربات رو ریستارت کن."
        L.append(f"📄 فایل کوکی: `{os.path.basename(src[1])}`")
        ck = _prepare_ig_cookies(work)
        if not ck: return "\n".join(L + ["❌ فایل کوکی خوانده نشد (خالیه یا خرابه)."])
        rows = []
        with open(ck, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#HttpOnly_"): line = line[len("#HttpOnly_"):]
                elif not line or line.startswith("#"): continue
                part = line.split("\t")
                if len(part) >= 7: rows.append(part)
        ig = [r for r in rows if "instagram.com" in r[0]]
        L.append(f"🍪 تعداد کوکی: {len(rows)} (مربوط به اینستاگرام: {len(ig)})")
        if not ig:
            return "\n".join(L + ["❌ هیچ کوکی‌ای برای instagram.com توی فایل نیست؛ احتمالاً کوکی سایت دیگه‌ای export شده."])
        names = {r[5]: r for r in ig}
        need = ("sessionid", "ds_user_id", "csrftoken")
        key = [n for n in need if n in names]
        miss = [n for n in need if n not in names]
        L.append(f"🔑 کوکی‌های لاگین: {len(key)} از {len(need)}" + (f" — کم‌شده: {', '.join(miss)}" if miss else ""))
        if "sessionid" not in names:
            return "\n".join(L + ["❌ لاگین: کوکی `sessionid` توی فایل نیست؛ از اکانتی که توش لاگین هستی دوباره export کن."])
        try:
            e0 = int(float(names["sessionid"][4]))
            if e0 > 0:
                if e0 < time.time(): L.append("⚠️ کوکی `sessionid` منقضی شده.")
                else: L.append(f"⏳ انقضای نشست: {int((e0 - time.time()) / 86400)} روز دیگه")
        except Exception as _swl: _swallowed(_swl)
        # تست زنده: اطلاعات اکانتِ لاگین‌شده فقط با کوکی معتبر برمی‌گرده
        cookies = {r[5]: r[6] for r in ig}
        px = {"http": DL_PROXY.strip(), "https": DL_PROXY.strip()} if (DL_PROXY.strip() and DL_PROXY_ALL) else None
        try:
            r = requests.get("https://www.instagram.com/api/v1/accounts/current_user/?edit=true",
                             headers={"User-Agent": _BROWSER_UA, "X-IG-App-ID": "936619743392459",
                                      "X-CSRFToken": cookies.get("csrftoken", ""), "X-Requested-With": "XMLHttpRequest",
                                      "Referer": "https://www.instagram.com/"},
                             cookies=cookies, timeout=25, allow_redirects=False, proxies=px)
            user = {}
            try: user = (r.json() or {}).get("user") or {}
            except Exception: pass
            if r.status_code == 200 and user.get("username"):
                L.append(f"✅ لاگین: کوکی فعاله و اکانت شناخته شد (@{user['username']}).")
            elif r.status_code in (301, 302, 400, 401, 403):
                L.append("❌ لاگین: اینستاگرام کوکی رو به‌عنوان اکانت لاگین‌شده قبول نکرد (منقضی/ابطال‌شده یا چک‌پوینت). دوباره export کن.")
            elif r.status_code == 429:
                L.append("❔ لاگین: اینستاگرام محدودیت درخواست داد؛ چند دقیقه بعد دوباره تست کن.")
            else:
                L.append(f"❔ لاگین: تست قطعی نبود (کد {r.status_code}).")
        except Exception as e:
            L.append("❔ لاگین: اتصال به اینستاگرام ناموفق بود — " + _ANSI_RE.sub("", str(e))[:120])
        return "\n".join(L)
    except Exception as e:
        return "\n".join(L + [f"❌ خطا در تست: {_ANSI_RE.sub('', str(e))[:150]}"])
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ───────────────────── کیوآر کد ─────────────────────
_QR_MAX_BYTES = 1800   # سقف محتوای QR (بیشتر از این اسکنش سخت می‌شود)

def _qr_kind(m):
    """پیام عکس/فیلم (یا فایل عکس/فیلم) دارد؟"""
    if not m: return False
    if getattr(m, "photo", None) or getattr(m, "video", None) or getattr(m, "animation", None) or getattr(m, "video_note", None): return True
    d = getattr(m, "document", None)
    mt = (getattr(d, "mime_type", None) or "") if d else ""
    return mt.startswith("image/") or mt.startswith("video/")

def _qr_readable(m):
    """پیامی که می‌شود کیوآرش را خواند: عکس، فایل عکس یا استیکر ثابت."""
    if not m: return False
    if getattr(m, "photo", None): return True
    d = getattr(m, "document", None)
    if d and (getattr(d, "mime_type", None) or "").startswith("image/"): return True
    st = getattr(m, "sticker", None)
    return bool(st and not getattr(st, "is_animated", False) and not getattr(st, "is_video", False))

def _qr_upload_file(path):
    """فایل را آپلود می‌کند و لینک مستقیم برمی‌گرداند (اول catbox که دائمی است، بعد uguu که ۳ ساعته است)."""
    errs = []
    try:
        with open(path, "rb") as _f:
            r = requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"}, files={"fileToUpload": (os.path.basename(path), _f)}, timeout=300)
        u = (r.text or "").strip()
        if r.status_code == 200 and u.startswith("http"): return u
        errs.append(f"catbox {r.status_code}")
    except Exception as e: errs.append(f"catbox {e!r}")
    try:
        with open(path, "rb") as _f:
            r = requests.post("https://uguu.se/upload.php", files={"files[]": (os.path.basename(path), _f)}, timeout=300)
        if r.status_code == 200: return r.json()["files"][0]["url"]
        errs.append(f"uguu {r.status_code}")
    except Exception as e: errs.append(f"uguu {e!r}")
    raise RuntimeError("; ".join(errs))

def _qr_compose(links, caption, limit=_QR_MAX_BYTES):
    """لینک‌ها بالا، کپشن پایین. اگه از ظرفیت QR بیشتر شد اول کپشن و بعد لینک‌های آخر کوتاه می‌شوند. خروجی: (متن, کوتاه‌شد؟)"""
    links = list(links); trimmed = False
    head = "\n".join(links)
    while links and len(head.encode("utf-8")) > limit:
        links.pop(); head = "\n".join(links); trimmed = True
    text = head
    caption = (caption or "").strip()
    if caption:
        room = limit - len(head.encode("utf-8")) - (2 if head else 0)
        if room <= 0: trimmed = True; caption = ""
        else:
            b = caption.encode("utf-8")
            if len(b) > room: caption = b[:room].decode("utf-8", "ignore").rstrip(); trimmed = True
        if caption: text = head + ("\n\n" if head else "") + caption
    return text, trimmed, len(links)

def _qr_make_png(text, path):
    """QR می‌سازد: اول با کتابخانه‌ی qrcode (محلی)، اگه نصب نبود با API."""
    try:
        import qrcode
    except ImportError:
        qrcode = None
    if qrcode is not None:
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
        q.add_data(text); q.make(fit=True)
        q.make_image(fill_color="black", back_color="white").save(path)
        return
    r = requests.post("https://api.qrserver.com/v1/create-qr-code/", data={"size": "700x700", "ecc": "L", "margin": "20", "data": text}, timeout=30)
    if r.status_code != 200 or r.content[:4] != b"\x89PNG": raise RuntimeError(f"qrserver {r.status_code}")
    with open(path, "wb") as f: f.write(r.content)

def _qr_decode_file(path):
    """همه‌ی کیوآرکدهای داخل عکس را می‌خواند (لیست رشته). اول به‌صورت محلی با OpenCV (اگه نصب باشد)، بعد با API."""
    try:
        from PIL import Image
    except Exception:
        Image = None
    try:
        import cv2, numpy as np
    except Exception:
        cv2 = None
    local_ran = False
    if cv2 is not None and Image is not None:
        try:
            local_ran = True
            pil = Image.open(path)
            try: pil.seek(0)
            except Exception: pass
            if pil.mode in ("RGBA", "LA", "P"):
                pil = pil.convert("RGBA"); bg = Image.new("RGBA", pil.size, (255, 255, 255, 255)); bg.alpha_composite(pil); pil = bg
            pil = pil.convert("RGB")
            if max(pil.size) > 2400: pil.thumbnail((2400, 2400))
            base = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
            dets = [cv2.QRCodeDetector()]
            if hasattr(cv2, "QRCodeDetectorAruco"): dets.insert(0, cv2.QRCodeDetectorAruco())
            for scale in (1.0, 0.5, 2.0):
                im = base if scale == 1.0 else cv2.resize(base, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
                for det in dets:
                    vals = []
                    try:
                        ok, infos, _pts, _ = det.detectAndDecodeMulti(im)
                        vals = [s for s in (infos or []) if s]
                    except Exception as _swl: _swallowed(_swl)
                    if not vals:
                        try:
                            s, _p, _ = det.detectAndDecode(im)
                            if s: vals = [s]
                        except Exception as _swl: _swallowed(_swl)
                    if vals: return list(dict.fromkeys(vals))
        except Exception as _swl: _swallowed(_swl)
    # جایگزین: API (محدودیت ۱ مگابایت دارد؛ پس عکس کوچک می‌شود)
    up = path
    tmp = None
    try:
        if Image is not None:
            pil = Image.open(path).convert("RGB")
            if max(pil.size) > 1200: pil.thumbnail((1200, 1200))
            tmp = path + ".qr.png"; pil.save(tmp, "PNG")
            if os.path.getsize(tmp) > 900_000: pil.save(tmp, "JPEG", quality=85)
            up = tmp
        with open(up, "rb") as _f:
            data = requests.post("https://api.qrserver.com/v1/read-qr-code/", files={"file": _f}, timeout=30).json()
        out = []
        for item in data or []:
            for sym in item.get("symbol") or []:
                if sym.get("data"): out.append(sym["data"])
        return list(dict.fromkeys(out))
    except Exception as _qe:
        if local_ran: _swallowed(_qe); return []   # اسکن محلی انجام شد و چیزی پیدا نکرد؛ خطای شبکه‌ی API مهم نیست
        raise
    finally:
        if tmp:
            try: os.remove(tmp)
            except Exception: pass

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
            "locks": {"pv": db_initial.get("locks_pv", False), "groups": {}, "pv_exceptions": set(db_initial.get("locks_pv_exceptions", [])), "pv_types": db_initial.get("locks_pv_types", {})}, "filters": {}, "force_join": {}, "auto_reply": {}, "auto_reply_words": dict(db_initial.get("auto_reply_words", {})), "content_words": dict(db_initial.get("content_words", {})), "content_ents": dict(db_initial.get("content_ents", {})), "auto_reply_status": db_initial.get("auto_reply_status", False), "auto_react": db_initial.get("auto_react", {}), "auto_react_status": db_initial.get("auto_react_status", False),
            "global_filter_words": set(db_initial.get("global_filter_words", [])), "filter_status": db_initial.get("filter_status", False),
            "auto_seen": {k: v for k, v in db_initial.get("auto_seen", {}).items() if k in ("contacts", "strangers")},
            "force_join_channels": db_initial.get("force_join_channels", []), "force_join_status": db_initial.get("force_join_status", False), "force_join_verified": set(),
            "monshi_status": False, "monshi_text": db_initial.get("monshi_text", "سلام! در اسرع وقت پاسخ می‌دهم. 🌹"), "monshi_delay": db_initial.get("monshi_delay", 60), "monshi_entities": db_initial.get("monshi_entities"), "monshi_media": db_initial.get("monshi_media") or None, "monshi_cache": {},
            "text_mode": split_legacy_quote(db_initial.get("text_mode"), db_initial.get("quote_mode"))[0], "quote_mode": split_legacy_quote(db_initial.get("text_mode"), db_initial.get("quote_mode"))[1], "text_link": "", "action_pv": db_initial.get("action_pv", None), "muted_users": {},
            "friends": dict(db_initial.get("friends") or {}), "friend_replies": get_friend_replies(db_initial), "enemies": dict(db_initial.get("enemies") or {}), "enemy_replies": get_enemy_replies(db_initial), "first_comment_channels": set(db_initial.get("first_comment_channels", [])), "first_comment_text": (lambda _t, _e: "کامنت اول 🥇" if (not _t or (_t == "اول! 🚀" and not _e)) else _t)(db_initial.get("first_comment_text"), db_initial.get("first_comment_entities")), "first_comment_entities": db_initial.get("first_comment_entities", []),
            "premium_emoji_status": db_initial.get("premium_emoji_status", False),
            "premium_emoji_map": db_initial.get("premium_emoji_map", {})
        }

    async def safe_edit(message, text, parse_mode=enums.ParseMode.DEFAULT, brand=True, quote=True, brand_newline=False):
        text = str(text)
        if text.startswith(("⏳", "🔍", "🧠 در حال")):
            try: await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
            except Exception as _swl: _swallowed(_swl)
            return
        command_lines = re.findall(r'(?m)^\s*(?:🔸|🎨|⌨️|🔗|❌|🗑|🧹|✅)\s*`?\.[\wآ-ی‌]+', text)
        if command_lines:
            brand = False
        if brand and not text.rstrip().endswith("AtlasSelf"):
            text = text.rstrip() + ("\nAtlasSelf" if brand_newline else " | AtlasSelf")
        try:
            if quote:
                plain = text.replace("**", "").replace("__", "").replace("`", "")
                entity = blockquote_entity(plain)
                await message.edit_text(plain, entities=[entity], parse_mode=None, disable_web_page_preview=True)
            else:
                await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
        except Exception:
            try: await message.edit_text(text, disable_web_page_preview=True, parse_mode=parse_mode)
            except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command(["ping", "پینگ"], prefixes="."))
    async def ping_cmd(client, message):
        start = time.time(); await safe_edit(message, "⏳..."); await safe_edit(message, f"🏓 **پونگ! سلف‌ربات فعال است.**\n⚡ سرعت: `{round((time.time() - start) * 1000)}ms`", brand_newline=True)



    # میانبرهای سریع به بخش‌های پنل: دستور بدون آرگومان، بخش همان قابلیت را باز می‌کند.
    PANEL_FEATURE_SHORTCUTS = {
        ".ساعت": "p_clock", ".حالت متن": "p_textmode", ".حالت_متن": "p_textmode",
        ".نگهبان": "p_guard", ".لوگو": "p_logo", ".قفل": "p_locks", ".قفل‌ها": "p_locks",
        ".اکشن": "p_action", ".منشی": "p_monshi", ".فیلترکلمات": "p_filter",
        ".پاسخ‌خودکار": "p_autoreply", ".عضویت اجباری": "p_forcejoin", ".سین": "p_readall",
        ".سین‌زن": "p_readall", ".دانلودر": "p_dl", ".ریکت": "p_react", ".اسپم": "p_spam",
        ".کیوار": "p_qr", ".پروفایل": "p_profile",
        ".ترجمه": "p_translate", ".انیمیشن": "p_anim", ".تاس": "p_cheat", ".ویس": "p_tts",
        ".اهنگ": "p_music", ".آهنگ": "p_music", ".تبچی": "p_tabchi", ".کامنت اول": "p_comment", ".زماندار": "p_schedule",
        ".ایموجی پریمیوم": "p_premium_emoji", ".ماشین حساب": "calc_main", ".محتوا": "p_content",
        ".دوست و دشمن": "p_friend", ".فضول": "p_nosy", ".فضول ها": "p_nosy", ".فضول‌ها": "p_nosy", ".فضولها": "p_nosy"
    }

    @app.on_message(filters.me & filters.text, group=-5)
    async def round_video_cmd(client, message):
        """تبدیل ویدیوی ریپلای‌شده به ویدیو گرد (ویدیو مسیج)؛ ویدیو اصلی دست‌نخورده می‌ماند."""
        t = " ".join((message.text or "").split())
        if t != ".ویدیو مسیج": return
        rep = message.reply_to_message
        is_vid = bool(rep and (rep.video or rep.animation or rep.video_note or (rep.document and (rep.document.mime_type or "").startswith("video/"))))
        if not is_vid:
            await safe_edit(message, "❌ روی یک ویدیو ریپلای کن و بنویس `.ویدیو مسیج`")
            raise StopPropagation
        await safe_edit(message, "⏳ در حال ساخت ویدیو گرد...")
        import shutil, tempfile
        tmp = tempfile.mkdtemp(prefix="rv_")
        src = out = None
        try:
            src = await client.download_media(rep, file_name=os.path.join(tmp, "in"))
            if not src: raise RuntimeError("download failed")
            media = rep.video or rep.animation or rep.video_note or rep.document
            dur = int(min(getattr(media, "duration", 0) or 60, 60)) or 60
            send_path = src
            if shutil.which("ffmpeg"):
                out = os.path.join(tmp, "out.mp4")
                proc = await asyncio.create_subprocess_exec(
                    "ffmpeg", "-y", "-i", src, "-t", "60",
                    "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=384:384",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", out,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                await asyncio.wait_for(proc.wait(), timeout=240)
                if proc.returncode == 0 and os.path.exists(out): send_path = out
            await client.send_video_note(message.chat.id, send_path, duration=dur, length=384, reply_to_message_id=rep.id)
            try: await message.delete()
            except Exception as _swl: _swallowed(_swl)
        except Exception as e:
            _bug(f"[ROUND-VIDEO] {e!r}")
            await safe_edit(message, "❌ ساخت ویدیو گرد ناموفق بود.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        raise StopPropagation

    @app.on_message(filters.me & filters.text, group=-4)
    async def copy_profile_cmd(client, message):
        """کپی عکس/اسم/بیو از کاربری که روی پیامش ریپلای شده روی اکانت خودم."""
        t = (message.text or "").strip()
        if not t.startswith(".کپی"): return
        what = t[len(".کپی"):].strip()
        if what not in ("پروفایل", "عکس", "اسم", "بیو"): return
        s_ = USER_SETTINGS.setdefault(uid, {})
        rep = message.reply_to_message
        if not rep or not rep.from_user:
            await safe_edit(message, f"❌ روی پیام یک کاربر ریپلای کن و بنویس `.کپی {what}`")
            raise StopPropagation
        target = rep.from_user
        await safe_edit(message, "⏳ در حال کپی پروفایل...")
        done, failed = [], []
        try:
            try: chat = await client.get_chat(target.id)
            except Exception: chat = None
            if what in ("پروفایل", "اسم"):
                try:
                    fname = (getattr(chat, "first_name", None) or target.first_name or "").strip()
                    lname = (getattr(chat, "last_name", None) or target.last_name or "").strip()
                    if not fname: raise ValueError("empty")
                    await client.update_profile(first_name=fname, last_name=lname)
                    s_["base_first_name"] = fname; s_["base_last_name"] = lname
                    done.append("اسم")
                except Exception: failed.append("اسم")
            if what in ("پروفایل", "بیو"):
                try:
                    bio = (getattr(chat, "bio", None) or "").strip()
                    if not bio: raise ValueError("empty")
                    await client.update_profile(bio=bio[:140 if s_.get("is_real_premium") else 70])
                    s_["base_bio"] = bio[:140 if s_.get("is_real_premium") else 70]
                    done.append("بیو")
                except Exception: failed.append("بیو")
            if what in ("پروفایل", "عکس"):
                path = None
                try:
                    file_id = None
                    async for ph in client.get_chat_photos(target.id, limit=1):
                        file_id = ph.file_id
                    if not file_id and chat is not None and getattr(chat, "photo", None):
                        file_id = chat.photo.big_file_id
                    if not file_id: raise ValueError("no photo")
                    path = await client.download_media(file_id)
                    if not path: raise ValueError("download")
                    await client.set_profile_photo(photo=path)
                    done.append("عکس")
                except Exception: failed.append("عکس")
                finally:
                    if path and os.path.exists(str(path)):
                        try: os.remove(path)
                        except Exception as _swl: _swallowed(_swl)
        except Exception as e:
            _bug(f"[COPY-PROFILE] {e!r}")
        if done:
            msg = "✅ " + " و ".join(done) + " کپی شد."
            if failed: msg += "\n⚠️ " + " و ".join(failed) + " کپی نشد (ندارد یا قابل دسترس نیست)."
        else:
            msg = "❌ چیزی برای کپی پیدا نشد یا قابل دسترس نیست."
        await safe_edit(message, msg)
        raise StopPropagation

    @app.on_message(filters.me & filters.text, group=-3)
    async def content_shortcuts(client, message):
        """ثبت/حذف محتوا (.محتوا .کلید = متن) و جایگزینی خودکار دستور ثبت‌شده با متنش."""
        raw_text = (message.text or "").strip()
        if not raw_text.startswith("."):
            return
        s_ = USER_SETTINGS.setdefault(uid, {})
        words = s_.get("content_words") or {}
        # ثبت / حذف
        if raw_text == ".محتوا" or raw_text.startswith((".محتوا ", ".محتوا\n")):
            rest = raw_text[len(".محتوا"):].strip()
            if rest.startswith("حذف ") or rest.startswith("حذف\n"):
                key = rest[3:].strip().lower()
                if key and not key.startswith("."): key = "." + key
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                cur = dict(db[str(uid)].get("content_words", {}))
                cur_e = dict(db[str(uid)].get("content_ents", {}))
                if key in cur:
                    cur.pop(key, None); cur_e.pop(key, None)
                    db[str(uid)]["content_words"] = cur
                    db[str(uid)]["content_ents"] = cur_e
                    save_db(db)
                    s_["content_words"] = cur; s_["content_ents"] = cur_e
                    await safe_edit(message, f"🗑 محتوای «{key}» حذف شد.")
                else:
                    await safe_edit(message, "❌ این محتوا ثبت نشده بود.")
                raise StopPropagation
            if "=" in rest:
                full = message.text or ""
                eq = full.index("=")
                lead = len(full) - len(full.lstrip())
                key = full[lead + len(".محتوا"):eq].strip().lower()
                tail = full[eq + 1:]
                start = eq + 1 + (len(tail) - len(tail.lstrip()))
                reply = full[start:].rstrip()
                if not key or not reply:
                    await safe_edit(message, "❌ دستور و متن جواب نباید خالی باشند.\n\n🔸 `.محتوا .شماره کارت = 603733.....`")
                    raise StopPropagation
                if not key.startswith("."): key = "." + key
                ents = serialize_entities(message.entities, _u16(full[:start]), _u16(reply))
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                cur = dict(db[str(uid)].get("content_words", {}))
                cur_e = dict(db[str(uid)].get("content_ents", {}))
                cur[key] = reply
                if ents: cur_e[key] = ents
                else: cur_e.pop(key, None)
                db[str(uid)]["content_words"] = cur
                db[str(uid)]["content_ents"] = cur_e
                save_db(db)
                s_["content_words"] = cur; s_["content_ents"] = cur_e
                await safe_edit(message, f"محتوا ثبت شد؛ از این به بعد {key} به متن ذخیره‌شده ادیت می‌شود")
                raise StopPropagation
            return  # «.محتوا» تنها → میانبر پنل
        # جایگزینی
        key = raw_text.lower()
        reply = words.get(key)
        if not reply:
            return
        stored_ents = (s_.get("content_ents") or {}).get(key) or []
        is_premium = bool(s_.get("is_real_premium", False))
        emap = s_.get("premium_emoji_map") or {}
        use_triggers = bool(s_.get("premium_emoji_status")) and bool(emap)
        text_out, ents_out = reply, list(stored_ents)
        if use_triggers:
            # تریگرهای ثبت‌شدهٔ ایموجی پریمیوم (.ثبت ایموجی) داخل متن محتوا هم تبدیل میشن
            try:
                n_text, t_ents, _only, hit = analyze_premium_text(reply, build_pyro_entities(stored_ents), emap, True)
                if hit:
                    text_out = n_text
                    ents_out = [{"type": "CUSTOM_EMOJI", **e} for e in t_ents]
            except Exception as e:
                _bug(f"[CONTENT] trigger {e!r}")
        has_custom = any(e.get("type") == "CUSTOM_EMOJI" for e in ents_out)
        try:
            if has_custom and not is_premium:
                # اکانت عادی: ایموجی پریمیوم از طریق ربات پنل ارسال میشه
                customs = sorted((e for e in ents_out if e.get("type") == "CUSTOM_EMOJI"), key=lambda e: e["offset"])
                ent_str = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in customs)
                query = f"raw_ent|{ent_str}|{text_out}"
                if len(query) > 250:
                    token = stash_psend_text(json.dumps({"ents": ent_str, "text": text_out}, ensure_ascii=False))
                    query = f"raw_ent|§ref§{token}|" if token else None
                sent = False
                if query:
                    try:
                        reply_id = message.reply_to_message_id if message.reply_to_message else None
                        results = await client.get_inline_bot_results(HELPER_BOT_USERNAME, query)
                        if results.results:
                            await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=reply_id)
                            sent = True
                    except FloodWait as fw:
                        await asyncio.sleep(fw.value)
                    except Exception as e:
                        _bug(f"[CONTENT] inline {e!r}")
                if sent:
                    try: await message.delete()
                    except Exception as _swl: _swallowed(_swl)
                else:
                    await message.edit_text(text_out, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
            else:
                pe = build_pyro_entities(ents_out)
                if pe:
                    await message.edit_text(text_out, entities=pe, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
                else:
                    await message.edit_text(text_out, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
        except StopPropagation:
            raise
        except Exception as e:
            _bug(f"[CONTENT] {e!r}")
        raise StopPropagation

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
            sent = await send_inline_tracked(app, uid, message.chat.id, sign_panel_query(uid, f"feature|{feature_key}"))
            if not sent:
                await safe_edit(message, "❌ دریافت اطلاعات بخش با خطا مواجه شد. لطفاً دوباره تلاش کنید.")
                return
            await message.delete()
            raise StopPropagation
        except StopPropagation:
            raise
        except Exception as e:
            _bug(f"[PANEL-SHORTCUT] {matched}: {e!r}")
            await safe_edit(message, "⚠️ بازکردن بخش موردنظر ناموفق بود.")
            raise StopPropagation

    @app.on_message(filters.me & filters.text & filters.regex(r"^(?:\.(?:پنل|panel|pnl)(?:\s[\s\S]*)?|(?:پنل|panel|pnl))\s*$", flags=re.IGNORECASE), group=-1)
    async def trigger_glass_panel(client, message):
        pass
        await safe_edit(message, "⏳ در حال ارتباط با پنل شیشه‌ای امکانات...")
        try:
            sent = await send_inline_tracked(app, uid, message.chat.id, sign_panel_query(uid, "panel"))
            if not sent: return await safe_edit(message, "❌ ارتباط با ربات پنل برقرار نشد. لطفاً مجدداً امتحان کنید.")
            await message.delete()
        except Exception as e:
            _bug(f"🔴 [PANEL-CMD] خطا برای {uid}: {repr(e)}")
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
        parts = message.command
        if len(parts) < 2:
            return await safe_edit(message, "👤 **مدیریت پروفایل**\n\nبدون نیاز به رفتن به پروفایل، اطلاعات حسابت رو مستقیم از همین چت تغییر بده.\n\n🔸 `.پروفایل عکس` (ریپلای روی یک عکس)\n🔸 `.پروفایل اسم رضا`\n🔸 `.پروفایل بیو [متن]`\n🔸 `.پروفایل یوزرنیم [ID]`")
        act = parts[1]
        try:
            if act == "عکس":
                if not message.reply_to_message or not message.reply_to_message.photo: return await safe_edit(message, "❌ لطفاً روی یک عکس کیوآر ریپلای کنید.")
                await safe_edit(message, "⏳ در حال تنظیم عکس پروفایل...")
                dl = await message.reply_to_message.download()
                await app.set_profile_photo(photo=dl); os.remove(dl)
                await safe_edit(message, "✅ عکس پروفایل شما با موفقیت تغییر کرد.")
            elif act == "اسم":
                fname = " ".join(parts[2:]).split("|", 1)[0].strip()[:64]   # فقط نام؛ فامیل پشتیبانی نمی‌شود
                if not fname: return await safe_edit(message, "❌ لطفاً نام موردنظر را وارد کنید.")
                await app.update_profile(first_name=fname)
                USER_SETTINGS[uid]["base_first_name"] = fname
                try:
                    from db_store import update_user as _upd_user_pn
                    def _pn(cur, _f=fname):
                        cur["profile_saved_name"] = _f
                        if cur.get("name_font_status") or cur.get("name_font_applied"):   # فونت چرخشی روشن است → اسم پایه همین نام جدید می‌شود
                            cur["name_font_base"] = _f; cur["name_font_base_session"] = cur.get("name_font_session")
                    _upd_user_pn(uid, _pn)
                except Exception as _swl: _swallowed(_swl)
                await safe_edit(message, f"✅ نام شما به {fname} تغییر یافت.")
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
        usage = ("⏱ زمان‌دار\n\nپیامت ذخیره می‌شه و دقیقاً سر ساعت مشخص‌شده توی همین چت ارسال می‌شه\n\n"
                 "🔸 .زماندار [زمان] [متن پیام]\n\n"
                 "مثال: .زماندار 60 سلام\nمثال: .زماندار 10m سلام\nمثال: .زماندار 2h سلام\n\n"
                 "واحدها: s ثانیه ، m دقیقه ، h ساعت ، d روز (بدون واحد = ثانیه)")
        parts = message.text.split(maxsplit=2)
        secs = _parse_schedule_delay(parts[1]) if len(parts) >= 3 else None
        if secs is None:
            return await safe_edit(message, usage, brand=False, quote=False)
        text = parts[2]

        # اگه توی متن ایموجی پریمیوم واقعی پیست شده بود، entity هاش رو با آفست تنظیم‌شده نگه می‌داریم (به‌شکل قابل‌ذخیره در JSON)
        ents = []
        if message.entities:
            idx = message.text.find(text)
            if idx != -1:
                prefix_utf16 = len(message.text[:idx].encode("utf-16-le")) // 2
                for e in message.entities:
                    if e.type == enums.MessageEntityType.CUSTOM_EMOJI and e.offset >= prefix_utf16 and e.custom_emoji_id:
                        ents.append({"offset": e.offset - prefix_utf16, "length": e.length, "custom_emoji_id": int(e.custom_emoji_id)})

        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        pending = db[str(uid)].setdefault("scheduled_msgs", {})
        if len(pending) >= SCHEDULE_MAX_PENDING:
            return await safe_edit(message, f"❌ حداکثر {SCHEDULE_MAX_PENDING} پیام زمان‌دار هم‌زمان قابل ذخیره است؛ صبر کن تا چندتا ارسال بشن.")
        send_at = time.time() + secs
        sid = f"{int(time.time() * 1000)}_{message.id}"
        pending[sid] = {"chat_id": message.chat.id, "text": text, "send_at": send_at, "entities": ents}
        save_db(db)

        when = get_iran_time() + timedelta(seconds=secs)
        when_str = when.strftime("%H:%M:%S") if secs < 86400 else when.strftime("%Y-%m-%d %H:%M:%S")
        try:
            await message.edit_text(f"✅ پیام شما ذخیره شد و ساعت `{when_str}` (به وقت ایران) ارسال می‌شود.")
            await asyncio.sleep(2)
            await message.delete()
        except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command("اسکرین", prefixes="."))
    async def screen_msg(client, message):
        if not message.reply_to_message: return await safe_edit(message, "❌ لطفاً روی پیام موردنظر ریپلای کنید.")
        await safe_edit(message, "⏳ در حال ساخت اسکرین‌شات...")
        bot_id = "QuotLyBot"
        sent_ids = []
        async def _wait_reply(after_id, timeout):
            # جواب ربات را سریع (هر ۰.۳ ثانیه) می‌گیرد؛ اولین پیامِ مدیای ربات بعد از پیام ما
            t0 = time.time()
            while time.time() - t0 < timeout:
                async for bm in app.get_chat_history(bot_id, limit=6):
                    if bm.id > after_id and not bm.outgoing and (bm.sticker or bm.photo or bm.document):
                        return bm
                await asyncio.sleep(0.3)
            return None
        try:
            bot_msg = None
            for attempt in (1, 2):
                try:
                    fwd = await message.reply_to_message.forward(bot_id)
                except Exception as _fe:
                    if attempt == 1 and ("USER_IS_BLOCKED" in str(_fe).upper() or "PeerIdInvalid" in type(_fe).__name__ or "Bot" in type(_fe).__name__):
                        try: await app.unblock_user(bot_id)
                        except Exception as _swl: _swallowed(_swl)
                        try: await app.send_message(bot_id, "/start")
                        except Exception as _swl: _swallowed(_swl)
                        await asyncio.sleep(1); continue
                    raise
                sent_ids.append(fwd.id)
                if attempt == 1:
                    # پیام ارسالی بلافاصله از چت ربات پاک می‌شود (ربات همان لحظه دریافتش کرده)
                    try: await app.delete_messages(bot_id, fwd.id)
                    except Exception as _swl: _swallowed(_swl)
                    bot_msg = await _wait_reply(fwd.id, 8)
                    if bot_msg: break
                else:
                    # اگه ربات بدون پیام اصلی جواب نداد، یک بار دیگر می‌فرستیم و این‌بار تا آمدن جواب نگهش می‌داریم
                    bot_msg = await _wait_reply(fwd.id, 15)
            if not bot_msg:
                for _i in sent_ids:
                    try: await app.delete_messages(bot_id, _i)
                    except Exception as _swl: _swallowed(_swl)
                return await safe_edit(message, "❌ دریافت اسکرین‌شات در حال حاضر امکان‌پذیر نیست.")
            dl = await bot_msg.download()
            try:
                await app.send_document(message.chat.id, dl, file_name="Screenshot.webp")
            finally:
                try: os.remove(dl)
                except Exception as _swl: _swallowed(_swl)
            await message.delete()
            # فقط همون پیام‌های ما + جواب ربات پاک می‌شن، نه کل چت با ربات
            try: await app.delete_messages(bot_id, sent_ids + [bot_msg.id])
            except Exception as _swl: _swallowed(_swl)
        except Exception as e:
            await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command(["سین مخاطبین", "سین غریبه"], prefixes="."))
    async def read_all_cmd(client, message):
        cmd = message.command[0]
        cat_map = {"سین مخاطبین": "contacts", "سین غریبه": "strangers"}
        cat = cat_map.get(cmd)
        if not cat: return
        s = USER_SETTINGS[uid]
        s.setdefault("auto_seen", {})
        s["auto_seen"][cat] = True
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        db[str(uid)]["auto_seen"] = s["auto_seen"]
        save_db(db)

        await safe_edit(message, "✅ سین‌زن خودکار این دسته روشن شد؛ از این لحظه با هر پیام جدید، کل همون چت سین می‌خوره.")

    @app.on_message(filters.me & filters.command("کیوار", prefixes="."))
    async def qr_manager_cmd(client, message):
        parts = message.command
        if len(parts) < 2: return await safe_edit(message, "⬛️ **مدیریت کیوآر کد**\n\nمتن، لینک، عکس یا فیلمی که ریپلای کنی رو تبدیل به کیوآرکد می‌کنه؛ برعکسش هم می‌تونه از روی یه عکس کیوآرکد، محتواش رو بخونه.\n\n🔸 `.کیوار ساخت [متن یا لینک]`\n🔸 `.کیوار ساخت` (با ریپلای روی عکس، فیلم، آلبوم یا متن)\n🔸 `.کیوار خواندن` (با ریپلای روی عکس کیوآرکد)\n\nℹ️ اگه ریپلای کپشن داشته باشه، لینک فایل‌ها بالا و متن کپشن پایین توی کیوآر قرار می‌گیره.")
        act = parts[1]
        rm = message.reply_to_message
        tmp_files = []
        try:
            if act == "ساخت":
                _m = re.match(r"^\S+\s+\S+\s*(.*)$", message.text or "", re.S)
                arg_text = (_m.group(1) if _m else "").strip()
                media_msgs, caption = [], ""
                if rm:
                    group = [rm]
                    if getattr(rm, "media_group_id", None):
                        try: group = await client.get_media_group(rm.chat.id, rm.id) or [rm]
                        except Exception as _swl: _swallowed(_swl)
                    media_msgs = [g for g in group if _qr_kind(g)]
                    if media_msgs:
                        caption = next(((g.caption or "").strip() for g in group if (g.caption or "").strip()), "") or arg_text
                    else:
                        caption = arg_text or (rm.text or rm.caption or "").strip()   # ریپلای روی متن ساده
                else:
                    caption = arg_text
                if not media_msgs and not caption: return await safe_edit(message, "❌ متنی یا فایلی برای ساخت کیوآر پیدا نشد.")
                links, failed = [], 0
                for i, mm in enumerate(media_msgs[:10], 1):
                    await safe_edit(message, f"⏳ دانلود و آپلود فایل {i} از {min(len(media_msgs), 10)}...")
                    try:
                        dl = await mm.download()
                        tmp_files.append(dl)
                        links.append(await asyncio.to_thread(_qr_upload_file, dl))
                    except FloodWait as e:
                        failed += 1; await asyncio.sleep(e.value + 1)
                    except Exception as e:
                        failed += 1; _swallowed(e)
                if media_msgs and not links: return await safe_edit(message, "❌ آپلود فایل با خطا مواجه شد؛ کمی بعد دوباره امتحان کن.")
                text, trimmed, used_links = _qr_compose(links, caption)
                if not text: return await safe_edit(message, "❌ محتوایی برای ساخت کیوآر نمانده.")
                await safe_edit(message, "⏳ ساخت QR Code...")
                fn = f"qr_{uid}.png"; tmp_files.append(fn)
                await asyncio.to_thread(_qr_make_png, text, fn)
                cap = "✅ QR Code ساخته شد."
                if used_links: cap += f"\n📎 {used_links} فایل داخل کیوآر است."
                if failed: cap += f"\n⚠️ {failed} فایل آپلود نشد."
                if trimmed: cap += "\n✂️ به‌خاطر ظرفیت کیوآر، بخشی از متن/لینک‌ها کوتاه شد."
                await app.send_photo(message.chat.id, fn, caption=cap)
                await message.delete()
            elif act == "خواندن":
                if not _qr_readable(rm): return await safe_edit(message, "❌ لطفاً روی یک عکس کیوآر ریپلای کنید.")
                await safe_edit(message, "⏳ اسکن تصویر...")
                dl = await rm.download(); tmp_files.append(dl)
                results = await asyncio.to_thread(_qr_decode_file, dl)
                if not results: return await safe_edit(message, "❌ هیچ کیوآر کدی در این تصویر پیدا نشد.")
                if len(results) == 1:
                    out = f"✅ **متن استخراج شده:**\n\n```\n{results[0]}\n```"
                else:
                    out = f"✅ **{len(results)} کیوآر پیدا شد:**\n\n" + "\n\n".join(f"**{i}.**\n```\n{r}\n```" for i, r in enumerate(results, 1))
                await safe_edit(message, out[:4000])
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
        except Exception as e:
            _swallowed(e)
            try: await safe_edit(message, f"❌ خطا: {str(e)[:200]}")
            except Exception as _swl: _swallowed(_swl)
        finally:
            for _t in tmp_files:
                try: os.remove(_t)
                except Exception: pass

    @app.on_message(filters.me & filters.command("پروکسی", prefixes="."))
    async def extract_vpn_proxy(client, message):
        await safe_edit(message, "⏳ استخراج پروکسی..."); results = []
        for ch in ["mitivpn", "vasl_bashim", "Zel2oVPN", "iproxy_Meli"]:
            try:
                async for msg in app.get_chat_history(ch, limit=20):
                    text = msg.text or msg.caption or ""
                    links = re.findall(r'(tg://proxy\?[^\s]+|https://t\.me/proxy\?[^\s]+)', text)
                    if links: results.extend(links)
                    if msg.entities:
                        for ent in msg.entities:
                            if ent.type == enums.MessageEntityType.TEXT_LINK and ent.url and 'proxy?' in ent.url: results.append(ent.url)
            except Exception as _swl: _swallowed(_swl)
        results = list(dict.fromkeys(results))

        if results:
            # ذخیره‌ی عمومی: همه‌ی کاربران از بخش پروکسی پنل همین لیست رو می‌بینن، بدون نیاز به زدن دستور
            db = load_db()
            if "config" not in db: db["config"] = {}
            db["config"]["shared_proxies"] = results[:10]
            db["config"]["shared_proxies_time"] = int(time.time())
            save_db(db)
            await safe_edit(message, "🛡 پروکسی‌های پرسرعت:\n\n" + "\n\n".join(results[:10]), brand=False, quote=False)
        else:
            await safe_edit(message, "❌ پروکسی جدیدی یافت نشد.", brand=False, quote=False)

    @app.on_message(filters.me & filters.command("ساعت", prefixes="."))
    async def clock_cmd(client, message):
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
                    except Exception: s["base_bio"] = ""
                db[str(uid)]["bio_clock_session"] = os.urandom(4).hex()
                db[str(uid)]["bio_clock_status"] = True; db[str(uid)]["bio_font"] = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 1
                save_db(db)
                await safe_edit(message, "✅ نمایش ساعت روی بیو فعال شد.")
            elif action == "خاموش": 
                db[str(uid)]["bio_clock_status"] = False
                save_db(db)   # برداشتن ساعت از بیو را حلقه‌ی پس‌زمینه (با تلاش مجدد) انجام می‌دهد
                await safe_edit(message, "❌ نمایش ساعت روی بیو غیرفعال شد.")
        elif target == "اسم":
            action = parts[2] if len(parts) > 2 else ""
            if action == "روشن":
                if not db[str(uid)].get("clock_status"):
                    try: 
                        me = await app.get_me()
                        s["base_first_name"] = (me.first_name or "User").split(" | ")[0]
                        s["base_last_name"] = (me.last_name or "").split(" | ")[0]
                    except Exception: 
                        s["base_first_name"] = "User"
                        s["base_last_name"] = ""
                db[str(uid)]["clock_session"] = os.urandom(4).hex()
                db[str(uid)]["clock_status"] = True; db[str(uid)]["font"] = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 1
                save_db(db)
                await safe_edit(message, "✅ نمایش ساعت در اسم فعال شد.")
            elif action == "خاموش": 
                db[str(uid)]["clock_status"] = False
                save_db(db)   # برداشتن ساعت از فامیل را حلقه‌ی پس‌زمینه (با تلاش مجدد) انجام می‌دهد؛ اسم دست‌نخورده می‌ماند
                await safe_edit(message, "❌ نمایش ساعت در اسم غیرفعال شد.")

    @app.on_message(filters.me & filters.command("میو", prefixes="."))
    async def meow_cmd(client, message):
        parts = message.command
        action = parts[1] if len(parts) > 1 else ""
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        cur = db[str(uid)].get("meow_chat")
        if action == "روشن":
            if cur and int(cur) != message.chat.id:
                title = db[str(uid)].get("meow_chat_title") or cur
                return await safe_edit(message, f"⚠️ میو الان توی چت «{title}» روشن است.\nاول همان‌جا `.میو خاموش` را بزن، بعد اینجا روشنش کن.")
            if cur:
                return await safe_edit(message, "😺 میو توی همین چت از قبل روشن است.")
            chat = message.chat
            title = getattr(chat, "title", None) or " ".join(x for x in [getattr(chat, "first_name", None), getattr(chat, "last_name", None)] if x) or str(chat.id)
            db[str(uid)]["meow_chat"] = chat.id
            db[str(uid)]["meow_chat_title"] = title
            save_db(db)
            USER_SETTINGS[uid]["meow_last"] = 0   # اولین میو فوراً می‌رود
            await safe_edit(message, "😺 میو روشن شد؛ «میو» توی همین چت هر 5 دقیقه فرستاده می‌شود. | AtlasSelf")
        elif action == "خاموش":
            if not cur:
                return await safe_edit(message, "😾 میو الان توی هیچ چتی روشن نیست.")
            db[str(uid)]["meow_chat"] = None
            db[str(uid)]["meow_chat_title"] = None
            save_db(db)
            USER_SETTINGS[uid]["meow_last"] = 0
            await safe_edit(message, "😿 میو خاموش شد.")
        else:
            await safe_edit(message, "`.میو روشن`\n`.میو خاموش`\nAtlasSelf", quote=False)

    @app.on_message(filters.me & filters.command("اسپم", prefixes="."))
    async def spam_tool(client, message):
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
        except Exception as _swl: _swallowed(_swl)

        async def run_spam():
            for i in range(total):
                if spam_num not in s["active_spams"]: return
                try:
                    await app.send_message(chat_id, spam_text)
                    s["active_spams"][spam_num]["sent"] = i + 1
                    if (i + 1) % 5 == 0 or i == total - 1: sync_spams_db()
                    await asyncio.sleep(delay)
                except FloodWait as e: await asyncio.sleep(e.value)
                except Exception: break
            s["active_spams"].pop(spam_num, None)
            sync_spams_db()

        asyncio.create_task(run_spam())

    @app.on_message(filters.me & filters.command("نگهبان", prefixes="."))
    async def guardian_cmd(client, message):
        s = USER_SETTINGS[uid]
        if "guardian" not in s:
            s["guardian"] = {
                "pv": {"delete": False, "edit": False, "ttl": False},
                "group": {"delete": False, "edit": False, "ttl": False}
            }
        parts = message.command
        if len(parts) < 2: 
            return await safe_edit(message, "🛡 **نگهبان چت پیشرفته**\n\n🔸 `.نگهبان پیوی حذف روشن`\n🔸 `.نگهبان گروه ویرایش روشن`\n🔸 `.نگهبان پیوی زماندار روشن`\n🎯 `.نگهبان افزودن` (فقط این گروه رو زیر نظر بگیر)\n📋 `.نگهبان لیست`")
        
        target = parts[1]
        
        if target == "لیست":
            if not s["guardian_targets"]: return await safe_edit(message, "📭 لیست خالی است؛ نگهبان روی تمام گروه‌ها فعال می‌باشد.")
            msg_str = "📋 **لیست گروه‌های تحت نظارت نگهبان:**\n"
            for t in s["guardian_targets"]: msg_str += f"🔸 `{t}`\n"
            return await safe_edit(message, msg_str)
            
        if target in ["افزودن", "حذف"] and len(parts) == 2:
            if target == "افزودن": s["guardian_targets"].add(message.chat.id)
            else: s["guardian_targets"].discard(message.chat.id)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["guardian_targets"] = list(s["guardian_targets"])
            save_db(db)
            if target == "افزودن": return await safe_edit(message, "✅ گروه فعلی به لیست نگهبان افزوده شد.")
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
        parts, s = message.command, USER_SETTINGS[uid]
        if len(parts) < 2:
            return await safe_edit(
                message,
                "🤖 **منشی هوشمند**\n\nوقتی کسی توی پیوی برات پیام بفرسته، بلافاصله از طرف تو یه پیام خودکار می‌ره؛ زمانی که تنظیم کردی، از ارسال دوباره‌ی پیام برای همون فرد جلوگیری می‌کنه.\n\n"
                f"🔸 `.منشی متن [متن]`\n🔸 روی یه پیام (متن/عکس/مدیا) ریپلای کن و بزن `.منشی متن` (متن، ایموجی پریمیوم و مدیاش ذخیره می‌شه)\n🔸 `.منشی مدیا حذف`\n🔸 `.منشی تایم [ثانیه]`\n✅ `.منشی روشن`\n❌ `.منشی خاموش`\n\n📝 متن فعلی: {s['monshi_text']}\n⏱ تایم فعلی: {s['monshi_delay']} ثانیه"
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
        elif act == "متن":
            try:
                full = message.text or ""
                toks = full.split(None, 2)
                src_ents, base, ents_pre, media_info = [], 0, None, None
                if len(toks) >= 3:
                    new_text = toks[2]
                    base = _u16(full[:len(full) - len(new_text)])
                    src_ents = message.entities or []
                else:
                    rid = _reply_id_of(message)
                    if not rid:
                        return await safe_edit(message, "❌ متن منشی رو بنویس یا روی یه پیام ریپلای کن.\n\n`.منشی متن [متن]`")
                    new_text = None
                    try:   # ریپلای: متن + ایموجی‌های پریمیوم مستقیم از سرور (خام)
                        rm = await _fetch_reply_raw(client, message, rid)
                        if rm is not None:
                            new_text = str(rm.message or "")
                            ents_pre = _raw_entities_to_dicts(rm.entities)
                    except Exception as e:
                        _bug(f"[MONSHI] خواندن خامِ پیام ریپلای‌شده ناموفق: {e!r}")
                    r = message.reply_to_message
                    if r is None:
                        try: r = await client.get_messages(message.chat.id, rid)
                        except Exception as _swl: _swallowed(_swl)
                    if r is not None:   # اگه پیام ریپلای‌شده عکس/مدیاست، همراه منشی ارسال می‌شه
                        for mt in ("photo", "video", "document", "animation", "audio", "voice", "video_note", "sticker"):
                            obj = getattr(r, mt, None)
                            if obj:   # مدیا همون لحظه توی دیتابیس (data/media) ذخیره می‌شه
                                media_info = {"type": mt, "file_id": obj.file_id, "path": await _persist_media(client, uid, "monshi", mt, obj.file_id, obj)}
                                break
                    if new_text is None:
                        if r is not None and (r.text or r.caption):
                            new_text = str(r.text or r.caption)
                            src_ents = (r.entities if r.text else r.caption_entities) or []
                        else:
                            new_text = ""
                    if not new_text.strip() and not media_info:
                        return await safe_edit(message, "❌ پیام ریپلای‌شده باید متن، کپشن یا مدیا داشته باشه.\n\n`.منشی متن [متن]`")
                if ents_pre is not None:
                    _tl = _u16(new_text)
                    ents = [e for e in ents_pre if e["type"] in _MONSHI_KEEP_TYPES and e["offset"] >= 0 and e["offset"] + e["length"] <= _tl]
                else:
                    ents = serialize_entities(src_ents, base, _u16(new_text))
                # تریگرهای ثبت‌شده‌ی ایموجی پریمیوم هم توی متن منشی به ایموجی پریمیوم تبدیل میشن
                emap = db[str(uid)].get("premium_emoji_map", {}) if db[str(uid)].get("premium_emoji_status") else {}
                if emap:
                    skip = [(e["offset"], e["offset"] + e["length"]) for e in ents]
                    ents += emap_entities(new_text, emap, skip)
                ents.sort(key=lambda e: e["offset"])
                _old_mp = (db[str(uid)].get("monshi_media") or {}).get("path")
                if _old_mp and _old_mp != (media_info or {}).get("path"): _remove_media_file(_old_mp)
                s["monshi_text"] = new_text
                s["monshi_entities"] = ents or None
                s["monshi_media"] = media_info
                db[str(uid)]["monshi_text"] = new_text
                db[str(uid)]["monshi_entities"] = ents
                db[str(uid)]["monshi_media"] = media_info
                save_db(db)
                n_prem = sum(1 for e in ents if e["type"] == "CUSTOM_EMOJI")
                extra = []
                if n_prem: extra.append(f"ایموجی پریمیوم: {n_prem}")
                if media_info: extra.append(f"مدیا: {_MONSHI_MEDIA_FA.get(media_info['type'], media_info['type'])}")
                await safe_edit(message, "✅ متن منشی آپدیت شد." + (f" ({' | '.join(extra)})" if extra else ""))
            except Exception as e:
                _bug(f"[MONSHI] ثبت متن ناموفق: {e!r}")
                await safe_edit(message, f"❌ ثبت متن منشی ناموفق بود: {type(e).__name__}: {str(e)[:150]}")
        elif act == "مدیا" and len(parts) >= 3 and parts[2] in ("حذف", "پاک"):
            _remove_media_file((db[str(uid)].get("monshi_media") or {}).get("path"))
            s["monshi_media"] = None
            db[str(uid)]["monshi_media"] = None
            save_db(db)
            await safe_edit(message, "🗑 مدیای منشی حذف شد؛ فقط متن ارسال می‌شه.")
        elif act == "تایم" and len(parts) >= 3 and parts[2].isdigit():
            s["monshi_delay"] = int(parts[2])
            db[str(uid)]["monshi_delay"] = s["monshi_delay"]
            save_db(db)
            await safe_edit(message, "✅ تایم منشی آپدیت شد.")

    @app.on_message(filters.me & filters.command("دانلود", prefixes="."))
    async def dl_cmd(client, message):
        if len(message.command) < 2 and not message.reply_to_message:
            return await safe_edit(
                message,
                "📥 **دانلودر مدیا**\n"
                "پلتفرم ها: اینستاگرام، یوتیوب، تیک‌تاک، پینترست\n\n"
                "لینک هر ویدیویی از این چهار پلتفرم رو بدی، خودش دانلود می‌کنه و تحویلت می‌ده.\n\n"
                "🔸 `.دانلود` [لینک]\n\nروی پیام حاوی لینک ریپلای کن و فقط `.دانلود` رو بزن هم کار می‌کنه."
            )
        url = _social_extract_url(message)
        platform = _social_platform(url) if url else None
        if not platform:
            if _music_extract_url(message):
                return await safe_edit(message, "🎧 این لینک موسیقیه؛ برای دانلودش از `.موزیک [لینک]` استفاده کن.")
            return await safe_edit(message, "❌ لینک واردشده معتبر یا پشتیبانی‌شده نیست.")

        chat_id = message.chat.id
        opt = {}
        if getattr(message, "message_thread_id", None):
            opt["message_thread_id"] = message.message_thread_id
        from pyrogram.types import InputMediaPhoto, InputMediaVideo

        await safe_edit(message, f"⏳ در حال دانلود از {platform}...")
        workdir = tempfile.mkdtemp(prefix="sdl_")
        try:
            info, files = await asyncio.to_thread(_download_social, url, platform, workdir)
            await safe_edit(message, "⏳ در حال آپلود...")
            title = str(info.get("title") or "").strip()
            cap = f"📥 دانلود شده از {platform}" + (f"\n{title[:180]}" if title else "") + f"\n{url}\nAtlas Self"

            def kind_of(path):
                low = path.lower()
                if low.endswith(_VIDEO_EXTS): return "video"
                if low.endswith(_IMAGE_EXTS): return "photo"
                if low.endswith(_AUDIO_EXTS): return "audio"
                return "document"

            visual = [f for f in files if kind_of(f) in ("video", "photo")]
            if len(files) > 1 and len(visual) == len(files) and len(files) <= 10:
                items = []
                for i, f in enumerate(files):
                    c = cap if i == 0 else ""
                    if kind_of(f) == "video":
                        mt = await asyncio.to_thread(_video_meta, f, None)
                        items.append(InputMediaVideo(f, caption=c, thumb=mt["thumb"], width=mt["width"], height=mt["height"],
                                                     duration=mt["duration"], supports_streaming=True))
                    else:
                        items.append(InputMediaPhoto(f, caption=c))
                await _tg_call(app.send_media_group, chat_id, items, opt=opt)
            else:
                for i, f in enumerate(files[:10]):
                    c = cap if i == 0 else ""
                    k = kind_of(f)
                    if k == "video":
                        mt = await asyncio.to_thread(_video_meta, f, info if len(files) == 1 else None)
                        await _tg_call(app.send_video, chat_id, f, caption=c, duration=mt["duration"], width=mt["width"],
                                       height=mt["height"], thumb=mt["thumb"], supports_streaming=True, opt=opt)
                    elif k == "photo": await _tg_call(app.send_photo, chat_id, f, caption=c, opt=opt)
                    elif k == "audio": await _tg_call(app.send_audio, chat_id, f, caption=c, opt=opt)
                    else: await _tg_call(app.send_document, chat_id, f, caption=c, opt=opt)
            try: await message.delete()
            except Exception as _swl: _swallowed(_swl)
        except Exception as e:
            _bug(f"[DL] {platform} {url}")
            await safe_edit(message, f"❌ {_dl_error_text(platform, e)}")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # ───────────────────── دانلودر موزیک (اسپاتیفای؛ بعداً ساندکلاد/اپل‌موزیک با همین دستور) ─────────────────────
    music_job = {"running": False, "stop": False}   # فقط برای پلی‌لیست/آلبوم: هم‌زمان یکی، و قابل‌توقف

    @app.on_message(filters.me & filters.command("موزیک", prefixes="."))
    async def music_dl_cmd(client, message):
        if len(message.command) >= 2 and message.command[1] == "توقف":
            if music_job["running"]:
                music_job["stop"] = True
                return await safe_edit(message, "🛑 دانلود پلی‌لیست بعد از آهنگ فعلی متوقف می‌شه.")
            return await safe_edit(message, "ℹ️ الان هیچ دانلود پلی‌لیستی در حال اجرا نیست.")
        if len(message.command) < 2 and not message.reply_to_message:
            return await safe_edit(
                message,
                "🎧 **دانلودر موزیک**\n"
                "پلتفرم ها: اسپاتیفای، اپل‌موزیک، ساندکلاد، یوتیوب‌موزیک\n\n"
                "لینک آهنگ، پلی‌لیست یا آلبوم از اسپاتیفای، اپل‌موزیک، ساندکلاد یا یوتیوب موزیک رو بده؛ آهنگ رو دانلود می‌کنه و توی همین چت می‌فرسته.\n\n"
                "🔸 `.موزیک` [لینک]\n🔸 `.موزیک توقف` (توقف دانلود پلی‌لیست)\n\n"
                "روی پیام حاوی لینک ریپلای کن و فقط `.موزیک` رو بزن هم کار می‌کنه."
            )
        url = _music_extract_url(message)
        platform = _music_platform(url) if url else None
        if not platform:
            return await safe_edit(message, "❌ لینک واردشده معتبر یا پشتیبانی‌شده نیست.\n\nفعلاً لینک اسپاتیفای (آهنگ، پلی‌لیست، آلبوم)، اپل‌موزیک (آهنگ، آلبوم، پلی‌لیست)، ساندکلاد (آهنگ، پلی‌لیست) و یوتیوب موزیک (آهنگ، پلی‌لیست) پشتیبانی می‌شه.")

        chat_id = message.chat.id
        opt = {}
        if getattr(message, "message_thread_id", None):
            opt["message_thread_id"] = message.message_thread_id

        await safe_edit(message, f"⏳ در حال خواندن لینک {platform}...")
        try:
            meta = await asyncio.to_thread(_music_fetch_meta, url, platform)
        except Exception as e:
            _bug(f"[DL] {platform} {url}")
            return await safe_edit(message, f"❌ {_music_error_text(e) if isinstance(e, _MusicError) else 'خواندن لینک ناموفق بود؛ لینک رو چک کن و دوباره تلاش کن.'}")

        found = len(meta["tracks"])
        tracks = meta["tracks"][:MUSIC_PLAYLIST_MAX]
        is_multi = meta["kind"] != "track"
        if is_multi:
            if music_job["running"]:
                return await safe_edit(message, "⏳ یه دانلود پلی‌لیست در حال اجراست؛ صبر کن تموم بشه یا با `.موزیک توقف` متوقفش کن.")
            music_job["running"] = True
            music_job["stop"] = False

        ok, failed = 0, []
        workdir = tempfile.mkdtemp(prefix="smu_")
        try:
            for i, tr in enumerate(tracks, 1):
                if music_job["stop"]: break
                label = f"{tr['artist']} - {tr['title']}" if tr.get("artist") else tr["title"]
                await safe_edit(message, f"⏳ {f'[{i}/{len(tracks)}] ' if is_multi else ''}در حال دانلود: {label[:80]}")
                tdir = tempfile.mkdtemp(dir=workdir, prefix="t_")
                try:
                    if meta["kind"] == "playlist" and tr.get("id") and not tr.get("_enriched"):
                        # کاور و مشخصات دقیق خودِ آهنگ (دیتای پلی‌لیست کاور هر آهنگ رو نداره)؛ اگه نشد همون مشخصات قبلی بدون کاور
                        try:
                            ex = await asyncio.to_thread(_spotify_track_info, tr["id"])
                            tr["cover"] = ex.get("cover") or tr.get("cover")
                            if ex.get("artist"): tr["artist"] = ex["artist"]
                            if ex.get("duration") and not tr.get("duration"): tr["duration"] = ex["duration"]
                        except Exception as _swl: _swallowed(_swl)
                        tr["_enriched"] = True
                    if tr.get("apple_id") and meta["kind"] == "playlist" and not tr.get("_enriched"):
                        try:
                            ex = await asyncio.to_thread(_apple_track_info, tr["apple_id"])
                            tr["cover"] = ex.get("cover") or tr.get("cover"); tr["src_url"] = ex.get("src_url") or tr.get("src_url")
                            if ex.get("artist"): tr["artist"] = ex["artist"]
                            if ex.get("duration") and not tr.get("duration"): tr["duration"] = ex["duration"]
                        except Exception as _swl: _swallowed(_swl)
                        tr["_enriched"] = True
                    if tr.get("url"): path = await asyncio.to_thread(_music_download_direct, tr, tdir)   # ساندکلاد: مستقیم از خودش
                    else: path = await asyncio.to_thread(_music_download_track, tr, tdir)
                    thumb = await asyncio.to_thread(_music_cover, tr.get("cover"), tdir)
                    cover_big = await asyncio.to_thread(_music_cover, tr.get("cover"), tdir, 640, "cover_big.jpg")
                    path = await asyncio.to_thread(_music_finalize, path, tr, cover_big or thumb)   # تگ و اسم درست داخل خودِ فایل
                    dur = tr.get("duration") or await asyncio.to_thread(_audio_duration, path)
                    cap = f"🎧 {tr['title']}" + (f"\n👤 {tr['artist']}" if tr.get("artist") else "") + "\nAtlas Self"
                    await _tg_call(app.send_audio, chat_id, path, caption=cap, title=tr["title"],
                                   performer=tr.get("artist") or None, duration=int(dur or 0), thumb=thumb, opt=opt)
                    ok += 1
                except Exception as e:
                    _bug(f"[DL] {platform} {label}")
                    failed.append(label)
                    if not is_multi:
                        return await safe_edit(message, f"❌ {_music_error_text(e)}\n\n🔎 جزئیات فنی: {_ANSI_RE.sub('', str(e))[:160]}")
                finally:
                    shutil.rmtree(tdir, ignore_errors=True)
                if is_multi: await asyncio.sleep(1.5)

            if is_multi:
                lines = [f"✅ {ok} از {len(tracks)} آهنگ «{meta['name'][:40]}» ارسال شد."]
                if found > len(tracks):
                    lines.append(f"ℹ️ این لیست {found} آهنگ داشت؛ فقط {len(tracks)} آهنگ اول دانلود شد (سقف {MUSIC_PLAYLIST_MAX}).")
                if music_job["stop"]: lines.append("🛑 با دستور توقف متوقف شد.")
                if failed: lines.append("❌ دانلود نشد:\n" + "\n".join(f"▫️ {n[:70]}" for n in failed[:15]))
                await safe_edit(message, "\n".join(lines))
            else:
                try: await message.delete()
                except Exception as _swl: _swallowed(_swl)
        finally:
            if is_multi: music_job["running"] = False
            shutil.rmtree(workdir, ignore_errors=True)

    # ───────────────────── دستورهای مخصوص ادمین (.کوکی .چنل .گروه .ربات) → فایل admin_cmds.py ─────────────────────
    # فقط برای اکانتی که آیدی‌اش همان ADMIN_ID است ثبت می‌شوند؛ برای بقیه این دستورها اصلاً وجود ندارند
    import admin_cmds
    admin_cmds.register_core(app, uid, admin_id=ADMIN_ID_ENV, helper_username=HELPER_BOT_USERNAME, safe_edit=safe_edit,
                             cookie_checks=(_yt_cookie_check, _ig_cookie_check), bug=_bug, swallowed=_swallowed)

    # ───────────────────── دانلودر تلگرام (کپی دقیق پیام از چت‌های محدود) ─────────────────────
    TG_LINK_RE = re.compile(r'(?:https?://)?(?:t|telegram)\.me/(c/)?([A-Za-z0-9_]+)(?:/\d+)?/(\d+)', re.I)
    TG_MEDIA_KINDS = ("photo", "video", "animation", "audio", "voice", "video_note", "sticker", "document")

    def _tg_extract_link(message):
        """لینک رو از آرگومان دستور یا از متن/کپشن/لینک‌های پیام ریپلای‌شده پیدا می‌کنه."""
        cands = []
        if len(message.command) >= 2:
            cands.append(" ".join(message.command[1:]))
        rep = message.reply_to_message
        if rep:
            cands.append(rep.text or rep.caption or "")
            for e in (rep.entities or rep.caption_entities or []):
                if getattr(e, "url", None):
                    cands.append(e.url)
        for c in cands:
            m = TG_LINK_RE.search(c or "")
            if m:
                return m
        return None

    async def _tg_call(fn, *args, opt=None, **kw):
        """ارسال با مدیریت FloodWait؛ پارامترهای اختیاری (تاپیک/اسپویلر) اگه نسخه‌ی پایروگرام پشتیبانی نکنه حذف می‌شن."""
        opt = dict(opt or {})
        flood_tries = 0
        while True:
            try:
                return await fn(*args, **kw, **opt)
            except FloodWait as e:
                flood_tries += 1
                if flood_tries > 2: raise
                await asyncio.sleep(min(e.value + 1, 60))
            except TypeError as e:
                bad = next((k for k in opt if k in str(e)), None)
                if not bad: raise
                opt.pop(bad)

    async def _tg_warm_peer(chat_ref):
        """نشست in_memory هست، پس بعد از ری‌استارت چت‌ها شناخته‌شده نیستن؛ با خوندن دیالوگ‌ها کش پیر ساخته می‌شه."""
        try:
            if isinstance(chat_ref, int):
                async for d in app.get_dialogs():
                    if d.chat and d.chat.id == chat_ref:
                        return True
                return False
            await app.get_chat(chat_ref)
            return True
        except Exception:
            return False

    async def _tg_get_messages(chat_ref, msg_id):
        from pyrogram.errors import PeerIdInvalid
        try:
            return await app.get_messages(chat_ref, msg_id)
        except (PeerIdInvalid, KeyError, ValueError):
            if not await _tg_warm_peer(chat_ref):
                raise PeerIdInvalid()
            return await app.get_messages(chat_ref, msg_id)

    def _tg_default_name(kind, obj, msg_id):
        import mimetypes
        mime = (getattr(obj, "mime_type", None) or "").lower()
        ext = {"photo": ".jpg", "voice": ".ogg", "video_note": ".mp4"}.get(kind)
        if not ext:
            ext = ({"application/x-tgsticker": ".tgs", "image/webp": ".webp", "video/webm": ".webm",
                    "audio/mpeg": ".mp3", "audio/ogg": ".ogg", "video/mp4": ".mp4"}.get(mime)
                   or mimetypes.guess_extension(mime) or ".bin")
        return f"{kind}_{msg_id}{ext}"

    async def _tg_download(src, tmp, prog):
        """رسانه‌ی یک پیام رو با اسم اصلی دانلود می‌کنه. خروجی: (kind, obj, path, thumb_path)"""
        kind = next((k for k in TG_MEDIA_KINDS if getattr(src, k, None)), None)
        if not kind:
            return None
        obj = getattr(src, kind)
        folder = os.path.join(tmp, str(src.id))
        os.makedirs(folder, exist_ok=True)
        name = os.path.basename(getattr(obj, "file_name", None) or "") or _tg_default_name(kind, obj, src.id)
        path = await app.download_media(src, file_name=os.path.join(folder, name), progress=prog)
        if not path:
            raise RuntimeError("دانلود فایل ناموفق بود")
        thumb = None
        thumbs = getattr(obj, "thumbs", None)
        if thumbs and kind in ("video", "animation", "audio", "document", "video_note"):
            try:
                thumb = await app.download_media(thumbs[0].file_id, file_name=os.path.join(folder, "thumb.jpg"))
            except Exception:
                thumb = None
        return kind, obj, path, thumb

    def _tg_media_kwargs(kind, obj, thumb, src):
        kw = {}
        if kind not in ("sticker", "video_note"):
            kw["caption"] = str(src.caption or "")
            kw["parse_mode"] = enums.ParseMode.DISABLED
            if src.caption_entities:
                kw["caption_entities"] = src.caption_entities
        g = lambda a: getattr(obj, a, None)
        if kind in ("video", "animation"):
            kw.update(duration=g("duration") or 0, width=g("width") or 0, height=g("height") or 0)
        if kind == "video":
            kw["supports_streaming"] = True if g("supports_streaming") is None else bool(g("supports_streaming"))
        if kind == "audio":
            kw.update(duration=g("duration") or 0, performer=g("performer"), title=g("title"))
        if kind == "voice":
            kw["duration"] = g("duration") or 0
        if kind == "video_note":
            kw.update(duration=g("duration") or 0, length=g("length") or 240)
        if thumb and kind in ("video", "animation", "audio", "document", "video_note"):
            kw["thumb"] = thumb
        return kw

    @app.on_message(filters.me & filters.command("تلگرام", prefixes="."))
    async def telegram_dl_cmd(client, message):
        if len(message.command) < 2 and not message.reply_to_message:
            return await safe_edit(
                message,
                "📥 **دانلودر تلگرام**\n\n"
                "لینک هر پیامی از گروه یا کانالی که فوروارد/دانلودش بسته هست رو بده، برات دانلود و تحویل می‌ده.\n\n"
                "🔸 `.تلگرام` [لینک]\n\nروی پیام حاوی لینک ریپلای کن و فقط `.تلگرام` رو بزن هم کار می‌کنه."
            )
        m = _tg_extract_link(message)
        if not m or (m.group(1) and not m.group(2).isdigit()):
            return await safe_edit(message, "❌ لینک تلگرام واردشده معتبر نیست.")
        is_private, chat_part, msg_id = m.group(1), m.group(2), int(m.group(3))
        chat_ref = int(f"-100{chat_part}") if is_private else chat_part
        chat_id = message.chat.id
        opt = {}
        # تاپیک انجمن (فروم): ارسال باید داخل همان تاپیکی برود که دستور در آن زده شد.
        thread_id = getattr(message, "message_thread_id", None)
        if not thread_id and getattr(message.chat, "is_forum", False):
            thread_id = getattr(message, "reply_to_top_message_id", None)
        if thread_id:
            import inspect
            try: _supports_thread = "message_thread_id" in inspect.signature(app.send_message).parameters
            except Exception: _supports_thread = True
            if _supports_thread: opt["message_thread_id"] = thread_id
            else: opt["reply_to_message_id"] = thread_id   # پایروگرام قدیمی: ریپلای به پیام ریشه‌ی تاپیک

        import shutil, tempfile
        from pyrogram.errors import PeerIdInvalid, ChannelPrivate, ChannelInvalid, MessageIdInvalid
        from pyrogram.types import InputMediaPhoto, InputMediaVideo, InputMediaDocument, InputMediaAudio

        tmp = tempfile.mkdtemp(prefix="tgdl_")
        state = {"t": 0.0}
        stage = {"v": "fetch"}   # fetch/download → send ؛ برای تشخیص اینکه خطا مربوط به مبدأ است یا مقصد

        async def _ensure_dest():
            """نشست in_memory است؛ مطمئن می‌شویم چتِ مقصد (گروه) در کش پایروگرام شناخته‌شده است."""
            try:
                await app.resolve_peer(chat_id)
                return
            except Exception as _swl:
                _swallowed(_swl)
            try:
                await app.get_chat(chat_id)
                return
            except Exception as _swl:
                _swallowed(_swl)
            await _tg_warm_peer(chat_id)

        async def prog(cur, total):
            now = time.time()
            if not total or now - state["t"] < 3: return
            state["t"] = now
            await safe_edit(message, f"⏳ در حال دانلود... {cur * 100 // total}٪ ({cur // 1048576}/{total // 1048576} MB)")

        await safe_edit(message, "⏳ در حال دریافت پیام...")
        try:
            src = await _tg_get_messages(chat_ref, msg_id)
            if not src or getattr(src, "empty", False):
                return await safe_edit(message, "❌ پیام پیدا نشد (لینک اشتباهه یا پیام حذف شده).")

            # ── آلبوم (چند رسانه‌ای) ──
            if src.media_group_id:
                group = await app.get_media_group(chat_ref, msg_id)
                items = []
                for gm in group:
                    res = await _tg_download(gm, tmp, prog)
                    if not res: continue
                    kind, obj, path, thumb = res
                    g = lambda a: getattr(obj, a, None)
                    cap = dict(caption=str(gm.caption or ""), parse_mode=enums.ParseMode.DISABLED)
                    if gm.caption_entities: cap["caption_entities"] = gm.caption_entities
                    if kind == "photo":
                        items.append(InputMediaPhoto(path, **cap))
                    elif kind == "video":
                        items.append(InputMediaVideo(path, thumb=thumb, width=g("width") or 0, height=g("height") or 0,
                                                     duration=g("duration") or 0, supports_streaming=True, **cap))
                    elif kind == "audio":
                        items.append(InputMediaAudio(path, thumb=thumb, duration=g("duration") or 0,
                                                     performer=g("performer"), title=g("title"), **cap))
                    else:
                        items.append(InputMediaDocument(path, thumb=thumb, **cap))
                if not items:
                    return await safe_edit(message, "❌ فرمت این آلبوم پشتیبانی نمی‌شود.")
                await safe_edit(message, "⏳ در حال آپلود...")
                stage["v"] = "send"; await _ensure_dest()
                await _tg_call(app.send_media_group, chat_id, items, opt=opt)

            # ── پیام‌های دارای رسانه ──
            elif any(getattr(src, k, None) for k in TG_MEDIA_KINDS):
                kind, obj, path, thumb = await _tg_download(src, tmp, prog)
                await safe_edit(message, "⏳ در حال آپلود...")
                stage["v"] = "send"; await _ensure_dest()
                kw = _tg_media_kwargs(kind, obj, thumb, src)
                o = dict(opt)
                if getattr(src, "has_media_spoiler", False) and kind in ("photo", "video", "animation"):
                    o["has_spoiler"] = True
                await _tg_call(getattr(app, f"send_{kind}"), chat_id, path, opt=o, **kw)

            # ── متن ساده ──
            elif src.text:
                stage["v"] = "send"; await _ensure_dest()
                kw = {"parse_mode": enums.ParseMode.DISABLED}
                if src.entities: kw["entities"] = src.entities
                await _tg_call(app.send_message, chat_id, str(src.text), opt=opt, **kw)

            # ── لوکیشن / مخاطب ──
            elif src.venue:
                v = src.venue
                await _tg_call(app.send_venue, chat_id, v.location.latitude, v.location.longitude, v.title, v.address, opt=opt)
            elif src.location:
                await _tg_call(app.send_location, chat_id, src.location.latitude, src.location.longitude, opt=opt)
            elif src.contact:
                c = src.contact
                await _tg_call(app.send_contact, chat_id, c.phone_number, c.first_name, last_name=c.last_name or "", opt=opt)
            else:
                return await safe_edit(message, "❌ نوع این پیام (نظرسنجی/بازی/...) پشتیبانی نمی‌شود.")

            try: await message.delete()
            except Exception as _swl: _swallowed(_swl)
        except (ChannelPrivate, ChannelInvalid, PeerIdInvalid) as e:
            _bug(f"[TG-DL] stage={stage['v']} {type(e).__name__}: {e}")
            if stage["v"] == "send":
                await safe_edit(message, "❌ ارسال به این چت ممکن نشد (دسترسی ارسال مدیا در این گروه/تاپیک را نداری یا چت شناخته نشد).")
            else:
                await safe_edit(message, "❌ به چتِ مبدأ لینک دسترسی ندارم؛ مطمئن شو اکانتت عضو همون گروه/کانال هست.")
        except MessageIdInvalid:
            await safe_edit(message, "❌ پیام پیدا نشد (شماره‌ی پیام در لینک نامعتبره).")
        except Exception as e:
            pass
            await safe_edit(message, f"❌ خطا ({type(e).__name__}): {str(e)[:200]}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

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
        except Exception: await safe_edit(message, info_text)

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
        except Exception as _swl: _swallowed(_swl)
        attempts = 0
        while attempts < 30:
            try:
                msg = await app.send_dice(message.chat.id, emoji=emoji)
                if msg.dice.value == target_val: break
                await msg.delete(); await asyncio.sleep(0.5); attempts += 1
            except FloodWait as e: await asyncio.sleep(e.value)
            except Exception: break

    @app.on_message(filters.me & filters.command(["ارز", "تتر", "بیتکوین", "اتریوم", "دوج", "ترون", "سولانا", "شیبا", "کاردانو", "ریپل", "تون", "نات‌کوین", "پپ", "لایت‌کوین", "بیت‌کوین‌کش", "بایننس‌کوین", "پولکادات", "چین‌لینک", "استلار", "مونرو", "اتریوم‌کلاسیک", "فایل‌کوین", "اپتوس", "آربیتروم", "اپتیمیزم", "آوالانچ", "نئو", "وی‌چین", "الگورند", "کازماس", "تزوس", "آیوتا", "زدکش", "دش", "ایاس", "کوانتوم", "ویوز", "زیلیکا", "انجین‌کوین", "دیسنترالند", "سندباکس", "اپیکوین", "چیلیز", "گالا", "فلوکی", "بونک", "وردکوین", "رندر", "هدرا", *IR_COMMANDS], prefixes="."))
    async def crypto_price(client, message):
        async def safe_edit_nl(m, t, **kw): return await safe_edit(m, t, brand_newline=True, **kw)
        cmd = message.command[0]
        await safe_edit(message, "⏳ در حال دریافت قیمت‌ها...")

        # --- 🆕 دلار / طلا (همه مدل‌ها) / سکه (همه مدل‌ها) ---
        ir_text_sections = []
        if cmd in IR_COMMANDS or cmd == "ارز":
            try:
                ir_prices = await asyncio.to_thread(fetch_ir_prices)
            except Exception:
                ir_prices = {}
            if cmd == "ارز":
                for g in ("دلار", "طلا", "سکه"):
                    t_ = build_ir_group_text(g, ir_prices)
                    if t_: ir_text_sections.append(t_)
            else:
                if cmd in IR_GROUPS:
                    t_ = build_ir_group_text(cmd, ir_prices)
                else:
                    k_ = IR_SINGLE_CMDS[cmd]
                    t_ = ("💰 **قیمت لحظه‌ای:**\n" + fmt_ir_price(k_, ir_prices[k_])) if k_ in ir_prices else None
                return await safe_edit_nl(message, (t_ + "\n\n📡 منبع: tgju.org") if t_ else "❌ قیمت در حال حاضر در دسترس نیست. کمی بعد دوباره امتحان کن.")

        try:
            res = await asyncio.to_thread(requests.get, "https://api.wallex.ir/v1/markets", headers={'User-Agent': 'Mozilla'}, timeout=10)
            data = res.json()['result']['symbols']
            
            coins = {
                "تتر": ("USDT", "💵"), "بیتکوین": ("BTC", "🪙"), "اتریوم": ("ETH", "💎"),
                "ترون": ("TRX", "🔴"), "دوج": ("DOGE", "🐕"), "سولانا": ("SOL", "🌞"),
                "شیبا": ("SHIB", "🐶"), "کاردانو": ("ADA", "💠"), "ریپل": ("XRP", "🌊"),
                "تون": ("TON", "💎"), "نات‌کوین": ("NOT", "🪙"), "پپ": ("PEPE", "🐸"),
                "لایت‌کوین": ("LTC", "🪙"), "بیت‌کوین‌کش": ("BCH", "💵"),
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
                out = ""
                if ir_text_sections:
                    out += "\n\n".join(ir_text_sections) + "\n\n"
                out += "💰 **قیمت لحظه‌ای بیش از ۵۰ ارز و کریپتو:**\n(برای قیمت تکی، نام ارز رو به‌عنوان دستور بفرست، مثال: `.تون`)\n\n"
                for c_name, (sym, emoji) in coins.items():
                    try:
                        p = float(data[f'{sym}TMN']['stats']['lastPrice'])
                        out += f"{emoji} **{c_name}:** `{p:,.0f}` تومان\n"
                    except Exception as _swl: _swallowed(_swl)
                await safe_edit_nl(message, out)
            else:
                if cmd in coins:
                    sym, emoji = coins[cmd]
                    try:
                        p = float(data[f'{sym}TMN']['stats']['lastPrice'])
                        await safe_edit_nl(message, f"{emoji} **قیمت لحظه‌ای {cmd}:**\n`{p:,.0f}` تومان")
                    except Exception: await safe_edit_nl(message, "❌ اطلاعات قیمت در حال حاضر در دسترس نیست.")
        except Exception: await safe_edit_nl(message, "❌ خطا در دریافت قیمت‌ها. لطفاً دوباره تلاش کنید.")

    @app.on_message(filters.me & filters.command("ترجمه", prefixes="."))
    async def translate_text(client, message):
        rep = message.reply_to_message
        src_text = ((rep.text or rep.caption) if rep else None) or ""
        if not src_text.strip():
            return await safe_edit(message, "🌍 **مترجم آنلاین**\n\nروی هر پیامی ریپلای کنی، متنش رو به هر زبونی که بخوای ترجمه می‌کنه.\n\n🔸 `.ترجمه [زبان]` (با ریپلای)\n\nمثال: `.ترجمه انگلیسی`")

        raw_lang = " ".join(message.command[1:]).strip().lower()
        if not raw_lang:   # بدون زبان: متن فارسی → انگلیسی، بقیه → فارسی
            fa = len(re.findall(r"[\u0600-\u06FF]", src_text)); lat = len(re.findall(r"[A-Za-z]", src_text))
            raw_lang = "en" if fa > lat else "fa"
        t_lang = LANG_MAP.get(raw_lang, raw_lang)
        if not re.fullmatch(r"[a-z]{2,3}(-[a-z]{2,4})?", t_lang):
            return await safe_edit(message, "❌ زبان واردشده شناسایی نشد. مثال: `.ترجمه انگلیسی` یا `.ترجمه en`")

        await safe_edit(message, "⏳ در حال ترجمه...")
        try:
            out = await translate_robust(src_text, t_lang)
            await safe_edit(message, f"🌍 **ترجمه ({t_lang}):**\n\n`{out.replace(chr(96), chr(39))[:3800]}`\nAtlas Self", brand=False)
        except Exception as e:
            _bug(f"[TRANSLATE] {type(e).__name__}: {e}")
            await safe_edit(message, "❌ ترجمه الان انجام نشد (سرویس ترجمه جواب نداد)؛ چند ثانیه بعد دوباره امتحان کن.")

    @app.on_message(filters.me & filters.command("ویس", prefixes="."))
    async def tts_voice(client, message):
        if len(message.command) < 2: return await safe_edit(message, "🎤 **متن به ویس**\n\nهر متنی بنویسی رو به یه ویس با صدای طبیعی تبدیل می‌کنه و توی همین چت می‌فرسته.\n\n🔸 `.ویس [متن]`")
        await safe_edit(message, "⏳ در حال تبدیل...")
        vf = f"voice_{uid}.mp3"
        try:
            text = " ".join(message.command[1:])
            await edge_tts.Communicate(text, "fa-IR-FaridNeural").save(vf)
            await app.send_voice(message.chat.id, voice=vf, reply_to_message_id=message.reply_to_message_id)
            try: await message.delete()
            except Exception as _swl: _swallowed(_swl)
        except Exception as e:
            _bug(f"[DEBUG] خطا در متن به ویس: {repr(e)}")
            await safe_edit(message, "❌ تبدیل متن به ویس انجام نشد.")
        finally:
            if os.path.exists(vf):
                try: os.remove(vf)
                except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command("لینک", prefixes="."))
    async def file_to_link_cmd(client, message):
        if not message.reply_to_message or not message.reply_to_message.media: return await safe_edit(message, "🔗 ریپلای کنید و بنویسید `.لینک`")
        await safe_edit(message, "⏳ در حال ساخت لینک...")
        try:
            fp = await message.reply_to_message.download()
            def ul():
                with open(fp, 'rb') as _f: return requests.post("https://uguu.se/upload.php", files={'files[]': _f}, timeout=120)
            res = await asyncio.to_thread(ul); os.remove(fp)
            if res.status_code == 200: await safe_edit(message, f"✅ **لینک مستقیم:**\n\n📥 `{res.json()['files'][0]['url']}`")
            else: await safe_edit(message, "❌ ساخت لینک مستقیم با خطا مواجه شد.")
        except Exception as e: await safe_edit(message, f"❌ خطا: {e}")

    @app.on_message(filters.me & filters.command("لوگو", prefixes="."))
    async def make_logo_cmd(client, message):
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
        except Exception: await safe_edit(message, "❌ ساخت لوگو با خطا مواجه شد.")

    @app.on_message(filters.me & filters.command("اهنگ", prefixes="."))
    async def search_music(client, message):
        parts = message.command
        if len(parts) < 2:
            return await safe_edit(message, "🎵 **جستجوی موسیقی**\n\nاسم آهنگ یا خواننده رو بنویس؛ پیدا می‌کنه و خودِ آهنگ رو توی همین چت می‌فرسته.\n\n🔸 `.اهنگ [اسم]`\n\nمثال: `.اهنگ شادمهر عقیلی`")
        query = " ".join(parts[1:])
        await safe_edit(message, "🔍 در حال سرچ...")

        def _download_audio():
            import yt_dlp
            wd = tempfile.mkdtemp(prefix="smus_")
            opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "outtmpl": os.path.join(wd, "%(id)s.%(ext)s"),
                "noplaylist": True, "quiet": True, "no_warnings": True,
                "socket_timeout": 20, "max_filesize": 50 * 1024 * 1024,
            }
            for search_prefix in ("ytsearch1:", "scsearch1:"):
                try:
                    if DL_PROXY.strip() and search_prefix == "ytsearch1:": opts["proxy"] = DL_PROXY.strip()
                    else: opts.pop("proxy", None)
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(search_prefix + query, download=True)
                        if info and "entries" in info:
                            info = info["entries"][0] if info["entries"] else None
                        if not info: continue
                        path = ydl.prepare_filename(info)
                        if os.path.exists(path):
                            # اسم آهنگ / خواننده مثل دانلودر موزیک: اول فیلدهای خودِ پلتفرم، بعد جداکردن «Artist - Title» از عنوان
                            title = (info.get("track") or info.get("title") or "").strip()
                            artist = (info.get("artist") or ", ".join(info.get("artists") or []) or "").strip()
                            if not info.get("track") and " - " in title:
                                _a, _t = title.split(" - ", 1)
                                artist = artist or _a.strip(); title = _t.strip() or title
                            title = re.sub(r"\s*[\(\[][^\)\]]*(official|video|audio|lyrics?|lyric video|clip|visualizer|موزیک ویدیو|ویدیو|لیریک)[^\)\]]*[\)\]]", "", title, flags=re.I).strip() or title
                            if not artist:
                                artist = re.sub(r"\s*-\s*Topic$", "", (info.get("uploader") or info.get("channel") or ""), flags=re.I).strip()
                            return {"path": path, "wd": wd, "title": title, "artist": artist, "duration": info.get("duration"), "thumb": info.get("thumbnail")}
                except Exception as e:
                    pass
            shutil.rmtree(wd, ignore_errors=True)
            return None

        res_m = None
        try:
            res_m = await asyncio.to_thread(_download_audio)
            if not res_m:
                return await safe_edit(message, "❌ اهنگ موردنظر یافت نشد.")
            path = res_m["path"]; wd = res_m["wd"]; title = res_m["title"]; performer = res_m["artist"]
            path = await asyncio.to_thread(_music_to_mp3, path)   # webm/opus → mp3 تا تگ و کاور داخل فایل بنشیند
            thumb = await asyncio.to_thread(_music_cover, res_m.get("thumb"), wd, 320, "cover.jpg", True)
            cover_big = await asyncio.to_thread(_music_cover, res_m.get("thumb"), wd, 640, "cover_big.jpg", True)
            path = await asyncio.to_thread(_music_finalize, path, {"title": title, "artist": performer}, cover_big or thumb)   # اسم/خواننده/کاور داخل خودِ فایل (بعد از ذخیره هم می‌ماند)
            dur = res_m.get("duration") or await asyncio.to_thread(_audio_duration, path)
            await app.send_audio(
                message.chat.id, path, title=title, performer=performer or None, duration=int(dur or 0), thumb=thumb,
                caption=(f"🎧 {title}" + (f"\n👤 {performer}" if performer else "")) if title else None,
                reply_to_message_id=message.reply_to_message_id if message.reply_to_message else None
            )
            await message.delete()
        except Exception as e:
            _bug(f"[DEBUG] خطا در ارسال آهنگ: {repr(e)}")
            await safe_edit(message, "❌ اهنگ موردنظر یافت نشد.")
        finally:
            if res_m and res_m.get("wd"): shutil.rmtree(res_m["wd"], ignore_errors=True)

    @app.on_message(filters.me & filters.command("قلب", prefixes="."))
    async def anim_cmd(client, message):
        for h in ["❤️", "🧡", "💛", "💚", "💙", "💜", "🤎", "🖤", "🤍", "💖"]:
            try: await message.edit_text(h); await asyncio.sleep(0.3)
            except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command("تگ", prefixes=".") & filters.group)
    async def tag_all_members(client, message):
        cid, parts = message.chat.id, message.command
        admins_only = len(parts) >= 2 and parts[1] == "ادمین"
        text_parts = parts[2:] if admins_only else parts[1:]
        txt = " ".join(text_parts)
        reply_to = message.reply_to_message.id if message.reply_to_message else None

        try: await message.delete()
        except Exception as _swl: _swallowed(_swl)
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
        except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command("حذف", prefixes="."))
    async def purge_msgs(client, message):
        if len(message.command) >= 2 and message.command[1] == "دوست":
            return await _friend_command(message, "del")
        if len(message.command) >= 3 and message.command[1] == "جواب" and message.command[2] == "دوست":
            return await _friend_command(message, "del_reply")
        if len(message.command) >= 2 and message.command[1] == "دشمن":
            return await _friend_command(message, "del", "enemy")
        if len(message.command) >= 3 and message.command[1] == "جواب" and message.command[2] == "دشمن":
            return await _friend_command(message, "del_reply", "enemy")
        if len(message.command) >= 2 and message.command[1] == "ایموجی":
            # .حذف ایموجی (عادی یا پریمیوم) — یا ریپلای روی پیام حاوی ایموجی پریمیوم
            text = message.text or ""
            ents = [e for e in (message.entities or []) if e.type == enums.MessageEntityType.CUSTOM_EMOJI]
            if not ents and message.reply_to_message:
                ents = [e for e in (message.reply_to_message.entities or []) if e.type == enums.MessageEntityType.CUSTOM_EMOJI]
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            emap = db[str(uid)].get("premium_emoji_map", {})
            removed = 0
            if ents:
                ids = {str(e.custom_emoji_id) for e in ents}
                for k in [k for k, v in emap.items() if str(v.get("id")) in ids]:
                    emap.pop(k, None); removed += 1
            else:
                for w in message.command[2:]:
                    if w in emap:
                        emap.pop(w, None); removed += 1
            if not removed:
                return await safe_edit(message, "❌ این ایموجی توی لیست ثبت‌شده‌ها نبود.\n\nمثال:\n`.حذف ایموجی (ایموجی عادی یا پریمیوم)`")
            db[str(uid)]["premium_emoji_map"] = emap
            if not emap: db[str(uid)]["premium_emoji_status"] = False
            save_db(db)
            USER_SETTINGS[uid]["premium_emoji_map"] = emap
            if not emap: USER_SETTINGS[uid]["premium_emoji_status"] = False
            return await safe_edit(message, f"🗑 {removed} ایموجی از لیست حذف شد. | تعداد فعال: {len(emap)}")

        if len(message.command) >= 2 and message.command[1] == "ریکت":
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

        if len(message.command) >= 3 and message.command[1] == "پاسخ":
            word = " ".join(message.command[2:]).strip().lower()
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            words = dict(db[str(uid)].get("auto_reply_words", {}))
            if word in words:
                words.pop(word, None)
                db[str(uid)]["auto_reply_words"] = words
                save_db(db)
                USER_SETTINGS[uid]["auto_reply_words"] = words
                return await safe_edit(message, f"🗑 پاسخ خودکار «{word}» حذف شد.")
            return await safe_edit(message, "❌ این کلمه در لیست پاسخ‌های خودکار نبود.")

        if len(message.command) >= 3 and message.command[1] == "فیلتر":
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

        if len(message.command) >= 3 and message.command[1] == "اسپم":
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

        if len(message.command) < 2 or not message.command[1].isdigit(): return await safe_edit(message, "🧹 **حذف پیام‌ها**\n\n🔸 `.حذف 50`")
        count, deleted = int(message.command[1]), 0
        try: await message.delete()
        except Exception as _swl: _swallowed(_swl)
        async for msg in app.get_chat_history(message.chat.id, limit=count):
            if msg.from_user and msg.from_user.id == message.from_user.id:
                try: await msg.delete(); deleted += 1
                except Exception as _swl: _swallowed(_swl)
        result_text = f"✅ {deleted} پیام شما پاک شد. | AtlasSelf"
        result_entity = blockquote_entity(result_text)
        r = await app.send_message(message.chat.id, result_text, entities=[result_entity], parse_mode=enums.ParseMode.DISABLED)
        await asyncio.sleep(3)
        try: await r.delete()
        except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.me & filters.command("قفل", prefixes="."))
    async def locks_cmd(client, message):
        parts, s = message.command, USER_SETTINGS[uid]["locks"]
        if len(parts) < 2: return await safe_edit(message, "🔐 **قفل‌های امنیتی**\n\n🔸 `.قفل پیوی روشن/خاموش` (پیوی رو کاملاً می‌بنده؛ پیام هرکسی جز افراد استثنا فوراً پاک میشه)\n🔸 `.قفل پیوی یوزرنیم روشن` (فقط پیام‌های حاوی یوزرنیم پاک میشه)\n🔸 `.افزودن استثنا [یوزرنیم یا آیدی عددی]`\n🔸 `.قفل [لینک/عکس/فوروارد/یوزرنیم/ویدیو] روشن/خاموش` (مخصوص گروه)")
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

        if len(parts) >= 3 and parts[1] == "جواب" and parts[2] == "دوست":
            return await _friend_command(message, "add_reply")
        if len(parts) >= 3 and parts[1] == "جواب" and parts[2] == "دشمن":
            return await _friend_command(message, "add_reply", "enemy")

        if len(parts) >= 2 and parts[1] == "پاسخ":
            body = (message.text or "").split(None, 2)
            body = body[2] if len(body) >= 3 else ""
            if "=" not in body:
                return await safe_edit(message, "💬 **پاسخ خودکار**\n\n🔸 `.افزودن پاسخ کلمه = پاسخ`\n🗑 `.حذف پاسخ کلمه`")
            word, reply = body.split("=", 1)
            word, reply = word.strip().lower(), reply.strip()
            if not word or not reply:
                return await safe_edit(message, "❌ کلمه و پاسخ نباید خالی باشند.\n\n🔸 `.افزودن پاسخ کلمه = پاسخ`")
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            words = dict(db[str(uid)].get("auto_reply_words", {}))
            words[word] = reply
            db[str(uid)]["auto_reply_words"] = words
            db[str(uid)]["auto_reply_status"] = True
            save_db(db)
            USER_SETTINGS[uid]["auto_reply_words"] = words
            USER_SETTINGS[uid]["auto_reply_status"] = True
            return await safe_edit(message, f"✅ پاسخ خودکار برای «{word}» ثبت شد.")

        if len(parts) >= 4 and parts[1] == "اجباری":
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

        if len(parts) < 3 or parts[1] != "استثنا":
            return await safe_edit(
                message,
                "🔓 **افزودن**\n\n"
                "🔸 `.افزودن استثنا [یوزرنیم یا آیدی عددی]` (استثنای قفل پیوی)\n"
                "🔸 `.افزودن اجباری [لینک] [اسم دکمه]` (عضویت اجباری پیوی)"
            )
        target = parts[2].replace("@", "")
        s = USER_SETTINGS[uid]["locks"]
        try:
            chat = await app.get_chat(target if not target.isdigit() else int(target))
            resolved = chat.id
        except Exception:
            resolved = int(target) if target.isdigit() else target
        s["pv_exceptions"].add(resolved)
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        db[str(uid)]["locks_pv_exceptions"] = list(s["pv_exceptions"])
        names = db[str(uid)].setdefault("locks_pv_exception_names", {})
        disp = None
        try:
            disp = " ".join(x for x in [getattr(chat, "first_name", None), getattr(chat, "last_name", None)] if x) or getattr(chat, "title", None) or (f"@{chat.username}" if getattr(chat, "username", None) else None)
        except Exception:
            disp = None
        if disp: names[str(resolved)] = disp
        await _backfill_exception_names(db)
        save_db(db)
        await safe_edit(message, f"✅ `{disp or target}` به لیست استثناهای قفل پیوی اضافه شد.")

    async def _backfill_exception_names(db):
        """برای استثناهای قدیمی که اسم ذخیره نشده، اسم رو از تلگرام می‌گیره."""
        udb = db.setdefault(str(uid), {})
        names = udb.setdefault("locks_pv_exception_names", {})
        for e in list(udb.get("locks_pv_exceptions", [])):
            if str(e) in names: continue
            try:
                c = await app.get_chat(e if isinstance(e, int) else (int(e) if str(e).isdigit() else e))
                n = " ".join(x for x in [getattr(c, "first_name", None), getattr(c, "last_name", None)] if x) or getattr(c, "title", None) or (f"@{c.username}" if getattr(c, "username", None) else None)
                if n: names[str(e)] = n
            except Exception as _swl:
                _swallowed(_swl)

    @app.on_message(filters.me & filters.command("حذف", prefixes=".") & filters.regex(r"^\.حذف\s+استثنا(\s|$)"), group=-1)
    async def remove_lock_exception_cmd(client, message):
        parts = message.command
        s = USER_SETTINGS[uid]["locks"]
        resolved = None
        if len(parts) >= 3:
            target = parts[2].replace("@", "")
            try:
                chat = await app.get_chat(target if not target.isdigit() else int(target))
                resolved = chat.id
            except Exception:
                resolved = int(target) if target.isdigit() else target
        elif message.reply_to_message and message.reply_to_message.from_user:
            resolved = message.reply_to_message.from_user.id
        else:
            message.stop_propagation()
            return await safe_edit(message, "🔓 **حذف استثنا**\n\n🔸 `.حذف استثنا [یوزرنیم یا آیدی عددی]`\n🔸 یا روی پیام فرد ریپلای کن و `.حذف استثنا` بزن")
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        names = db[str(uid)].setdefault("locks_pv_exception_names", {})
        found = resolved in s["pv_exceptions"] or str(resolved) in {str(x) for x in s["pv_exceptions"]}
        if not found:
            message.stop_propagation()
            return await safe_edit(message, "❌ این فرد در لیست استثناها نیست.")
        shown = names.get(str(resolved)) or str(resolved)
        s["pv_exceptions"] = {x for x in s["pv_exceptions"] if str(x) != str(resolved)}
        names.pop(str(resolved), None)
        db[str(uid)]["locks_pv_exceptions"] = list(s["pv_exceptions"])
        save_db(db)
        message.stop_propagation()
        await safe_edit(message, f"🗑 `{shown}` از لیست استثناهای قفل پیوی حذف شد.")

    @app.on_message(filters.me & filters.command("فیلتر", prefixes="."))
    async def filter_cmd(client, message):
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
        cid, parts, s = message.chat.id, message.command, USER_SETTINGS[uid]
        if len(parts) < 3 or parts[1] != "اسپم": return await safe_edit(message, "🛡 **آنتی اسپم**\n\n🔸 `.انتی اسپم روشن/خاموش`")
        if parts[2] == "روشن": s["anti_spam_groups"].add(cid); await safe_edit(message, "✅ آنتی اسپم فعال شد.")
        elif parts[2] == "خاموش": s["anti_spam_groups"].discard(cid); await safe_edit(message, "❌ آنتی اسپم خاموش شد.")

    @app.on_message(filters.me & filters.command(["سکوت", "ازادی"], prefixes="."))
    async def mute_user_cmd(client, message):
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
            except Exception: chat_link = f"tg://user?id={cid}" if message.chat.type == enums.ChatType.PRIVATE else ""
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

    @app.on_message(filters.me & filters.command("ریکت", prefixes="."))
    async def autoreact_cmd(client, message):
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

    @app.on_message(filters.me & filters.command(["کامنت", "متن"], prefixes="."))
    async def first_comment_cmd(client, message):
        parts, s = list(message.command), USER_SETTINGS[uid]
        # «.کامنت» و «.کامنت اول» (بدون زیردستور): بخش پنل از طریق میانبر PANEL_FEATURE_SHORTCUTS باز می‌شود؛ اینجا کاری نمی‌کند
        if parts[0] == "کامنت" and len(parts) < 3: return
        if parts[0] == "متن":
            if len(parts) < 3 or parts[1] != "کامنت":
                return await safe_edit(message, "📝 **کامنت اول**\n\n🔸 `.متن کامنت (متن)`\n🔸 `.کامنت افزودن @channel`\n🔸 `.کامنت حذف @channel`")
            parts = ["کامنت", "متن"] + parts[2:]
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

    # ───────────── فضول‌ها ─────────────
    # هرکس در پیوی به من پیام بدهد، توی گروه روی پیامم ریپلای کند یا منو تگ کند، با «اسم - یوزرنیم» ثبت می‌شود.
    # (روی دیسک فقط وقتی نوشته می‌شود که فرد تازه باشد یا اسم/یوزرنیمش عوض شده باشد؛ نه به‌ازای هر پیام)
    NOSY_MAX = 200
    nosy_state = {"data": None, "username": None}

    @app.on_message(~filters.me, group=-10)
    async def nosy_recorder(client, message):
        try:
            u = message.from_user
            if not u or u.is_bot or u.id == uid or u.id == 777000: return
            ctype = message.chat.type
            is_nosy = False
            if ctype == enums.ChatType.PRIVATE:
                is_nosy = True
            elif ctype in (enums.ChatType.GROUP, enums.ChatType.SUPERGROUP):
                rep = getattr(message, "reply_to_message", None)
                if rep is not None and getattr(rep, "from_user", None) and rep.from_user.id == uid:
                    is_nosy = True                                   # ریپلای روی پیام من
                elif getattr(message, "mentioned", False):
                    is_nosy = True                                   # تگ / ریپلای (فلگ خود تلگرام)
                else:
                    ents = list(message.entities or []) + list(message.caption_entities or [])
                    if ents:
                        for e in ents:
                            if e.type == enums.MessageEntityType.TEXT_MENTION and e.user and e.user.id == uid:
                                is_nosy = True; break
                        if not is_nosy and any(e.type == enums.MessageEntityType.MENTION for e in ents):
                            if nosy_state["username"] is None:
                                try: nosy_state["username"] = ((await client.get_me()).username or "").lower()
                                except Exception: nosy_state["username"] = ""
                            my_un = nosy_state["username"]
                            if my_un and re.search(r"(?<![\w])@" + re.escape(my_un) + r"(?![\w])", (message.text or message.caption or "").lower()):
                                is_nosy = True                       # تگ با @یوزرنیم
            if not is_nosy: return
            _slot = _nosy_slot()
            if nosy_state.get("slot") != _slot:   # روز فضولی (۰۳:۳۰ بامداد) عوض شده: لیست ریست و از دیتابیس دوباره خوانده می‌شود
                nosy_state["slot"] = _slot
                _nosy_daily_reset(uid)
                nosy_state["data"] = None
            name = " ".join(x for x in ((u.first_name or "").strip(), (u.last_name or "").strip()) if x) or "بدون نام"
            uname = u.username or None
            if nosy_state["data"] is None:
                nosy_state["data"] = dict((load_user(uid).get("nosy_list") or {}))
            data = nosy_state["data"]
            key = str(u.id)
            cur = data.get(key)
            if cur and cur.get("name") == name and cur.get("username") == uname: return
            data[key] = {"name": name, "username": uname, "ts": (cur or {}).get("ts") or int(time.time())}
            while len(data) > NOSY_MAX:
                data.pop(min(data, key=lambda k: data[k].get("ts", 0)), None)
            db = load_db()
            if str(uid) not in db: db[str(uid)] = {}
            db[str(uid)]["nosy_list"] = dict(data)
            save_db(db)
        except Exception as e:
            _bug(f"[NOSY] {e!r}")

    # ───────── دوست و دشمن ─────────
    # هر کسی که «دوست» (یا «دشمن») تنظیم شده باشه، توی هر چتی (بجز کانال) پیام بده، یکی از جواب‌های ثبت‌شده‌ی همون بخش تصادفی روی پیامش ریپلای می‌شه.
    friend_state = {"seen_mg": {}}
    FRIEND_MAX_REPLIES = 100
    FRIEND_MAX_FRIENDS = 500
    # تنظیمات هر بخش: کلید ذخیره‌ی افراد / جواب‌ها و واژه‌ی نمایشی
    FRIEND_KINDS = {
        "friend": {"word": "دوست", "plural": "دوست‌ها", "people": "friends", "replies": "friend_replies", "icon": "🤝", "default": DEFAULT_FRIEND_REPLIES},
        "enemy": {"word": "دشمن", "plural": "دشمن‌ها", "people": "enemies", "replies": "enemy_replies", "icon": "🔴", "default": DEFAULT_ENEMY_REPLIES},
    }

    def _friend_load():
        s = USER_SETTINGS[uid]
        for k in FRIEND_KINDS.values():
            s.setdefault(k["people"], {}); s.setdefault(k["replies"], [])
        return s

    def _friend_save():
        s = USER_SETTINGS[uid]
        db = load_db()
        if str(uid) not in db: db[str(uid)] = {}
        for k in FRIEND_KINDS.values():
            db[str(uid)][k["people"]] = dict(s[k["people"]])
            # تا وقتی لیست همون پیش‌فرضه، None ذخیره می‌شه تا پیش‌فرض همیشه زنده بمونه؛
            # با اضافه‌کردن جواب، لیست = پیش‌فرض + جواب‌های کاربر؛ با «پاکسازی» لیست خالی می‌شه و پیش‌فرض کنار می‌ره.
            _cur = list(s[k["replies"]])
            db[str(uid)][k["replies"]] = None if _cur == list(k["default"]) else _cur
        save_db(db)

    def _friend_label(info):
        name = (info.get("name") or "بدون نام")[:25]
        un = info.get("username")
        return f"{name} - @{un}" if un else f"{name} - بدون یوزرنیم"

    async def _friend_command(message, action, kind="friend"):
        st = _friend_load()
        K = FRIEND_KINDS[kind]
        W, PL, ICON = K["word"], K["plural"], K["icon"]
        people, replies = st[K["people"]], st[K["replies"]]
        text = (message.text or "").strip()
        rep = message.reply_to_message

        if action in ("set", "del"):
            u = rep.from_user if rep and rep.from_user else None
            if not u:
                cmd = f".تنظیم {W}" if action == "set" else f".حذف {W}"
                return await safe_edit(message, f"❌ روی پیام فرد موردنظر ریپلای کن و بزن `{cmd}`")
            key = str(u.id)
            if action == "set":
                if u.id == uid:
                    return await safe_edit(message, f"❌ نمی‌تونی خودت رو {W} تنظیم کنی.")
                if key not in people and len(people) >= FRIEND_MAX_FRIENDS:
                    return await safe_edit(message, f"❌ تعداد {PL} به سقف رسیده؛ اول چند نفر رو حذف کن.")
                name = " ".join(x for x in ((u.first_name or "").strip(), (u.last_name or "").strip()) if x) or "بدون نام"
                already = key in people
                people[key] = {"name": name, "username": u.username or None}
                _friend_save()
                if already:
                    return await safe_edit(message, f"✅ «{name}» از قبل {W} بود؛ اطلاعاتش به‌روز شد.")
                if not replies:
                    return await safe_edit(message, f"✅ «{name}» {W} تنظیم شد.\n⚠️ هنوز جوابی ثبت نکردی: `.افزودن جواب {W} [متن]`")
                return await safe_edit(message, f"✅ «{name}» {W} تنظیم شد.")
            if key not in people:
                return await safe_edit(message, f"❌ این فرد توی لیست {PL} نیست.")
            info = people.pop(key)
            _friend_save()
            return await safe_edit(message, f"🗑 «{info.get('name') or 'بدون نام'}» از {PL} حذف شد.")

        if action == "add_reply":
            m = re.match(r"^\.افزودن\s+جواب\s+" + W + r"\s+([\s\S]+)$", text)
            body = m.group(1).strip() if m else ""
            if not body:
                return await safe_edit(message, f"💬 **جواب {W}**\n\n🔸 `.افزودن جواب {W} [متن]`")
            if len(body) > 1000:
                return await safe_edit(message, "❌ متن جواب نباید بیشتر از ۱۰۰۰ کاراکتر باشه.")
            if body in replies:
                return await safe_edit(message, "❌ این جواب از قبل ثبت شده.")
            if len(replies) >= FRIEND_MAX_REPLIES:
                return await safe_edit(message, "❌ تعداد جواب‌ها به سقف رسیده؛ اول چندتا رو حذف کن.")
            replies.append(body)
            _friend_save()
            return await safe_edit(message, f"✅ جواب ثبت شد. | تعداد جواب‌ها: {len(replies)}")

        if action == "del_reply":
            m = re.match(r"^\.حذف\s+جواب\s+" + W + r"\s+([\s\S]+)$", text)
            body = m.group(1).strip() if m else ""
            if not body:
                return await safe_edit(message, f"🗑 **حذف جواب {W}**\n\n🔸 `.حذف جواب {W} [متن]`")
            if body in replies:
                replies.remove(body)
            elif body.isdigit() and 1 <= int(body) <= len(replies):
                replies.pop(int(body) - 1)
            else:
                return await safe_edit(message, "❌ این جواب توی لیست نیست.")
            _friend_save()
            return await safe_edit(message, f"🗑 جواب حذف شد. | تعداد جواب‌ها: {len(replies)}")

        if action == "list_replies":
            if not replies:
                return await safe_edit(message, f"📭 هنوز جوابی برای {PL} ثبت نشده.")
            lines, total = [], 0
            for i, r in enumerate(replies, 1):
                line = f"{i}. {r[:150]}"
                if total + len(line) > 3500:
                    lines.append(f"… و {len(replies) - i + 1} جواب دیگر"); break
                lines.append(line); total += len(line) + 1
            return await safe_edit(message, f"💬 **جواب‌های {W}**\n\n" + "\n".join(lines))

        if action == "clear_replies":
            n = len(replies)
            replies.clear()
            _friend_save()
            return await safe_edit(message, f"🧹 {n} جواب پاک شد." if n else "📭 لیست جواب‌ها از قبل خالی بود.")

        if action == "list":
            if not people:
                return await safe_edit(message, f"📭 هنوز {W}ی تنظیم نشده.")
            items = list(people.values())
            lines, total = [], 0
            for i, info in enumerate(items, 1):
                line = f"🔸 {_friend_label(info)}"
                if total + len(line) > 3500:
                    lines.append(f"… و {len(items) - i + 1} نفر دیگر"); break
                lines.append(line); total += len(line) + 1
            return await safe_edit(message, f"{ICON} **لیست {PL}**\n\n" + "\n".join(lines))

        if action == "clear":
            n = len(people)
            people.clear()
            _friend_save()
            return await safe_edit(message, f"🧹 {n} {W} پاک شد." if n else f"📭 لیست {PL} از قبل خالی بود.")

    @app.on_message(filters.me & filters.command(["تنظیم", "لیست", "پاکسازی"], prefixes="."))
    async def friend_misc_cmds(client, message):
        c = message.command
        sub = c[0] if c else ""
        for kind, K in FRIEND_KINDS.items():
            W = K["word"]
            if sub == "تنظیم" and len(c) == 2 and c[1] == W:
                return await _friend_command(message, "set", kind)
            if sub == "لیست" and len(c) == 2 and c[1] == W:
                return await _friend_command(message, "list", kind)
            if sub == "لیست" and len(c) == 3 and c[1] == "جواب" and c[2] == W:
                return await _friend_command(message, "list_replies", kind)
            if sub == "پاکسازی" and len(c) == 2 and c[1] == W:
                return await _friend_command(message, "clear", kind)
            if sub == "پاکسازی" and len(c) == 3 and c[1] == "جواب" and c[2] == W:
                return await _friend_command(message, "clear_replies", kind)

    async def _friend_auto_reply(client, message, kind, tag):
        try:
            u = message.from_user
            if not u or u.id == uid or getattr(message, "service", None): return
            if message.chat.type == enums.ChatType.CHANNEL: return
            st = _friend_load()
            K = FRIEND_KINDS[kind]
            people, replies = st[K["people"]], st[K["replies"]]
            if not people or not replies or str(u.id) not in people: return
            mg = getattr(message, "media_group_id", None)
            if mg:   # آلبوم: فقط یک‌بار جواب بده
                seen = friend_state["seen_mg"]
                if (kind, message.chat.id, mg) in seen: return
                if len(seen) > 200: seen.clear()
                seen[(kind, message.chat.id, mg)] = 1
            import random as _random
            _txt = _random.choice(replies)
            _s = USER_SETTINGS[uid]; _emap = _s.get("premium_emoji_map") or {}
            if _s.get("premium_emoji_status") and _emap:
                # جواب شامل ایموجی/کلمهٔ ثبت‌شدهٔ پریمیوم: اکانت پریمیوم → از خود اکانت؛ اکانت عادی → از طریق ربات پنل
                try: _nt, _pe, _only, _hit = analyze_premium_text(_txt, None, _emap, True)
                except Exception as _ae: _swallowed(_ae); _hit = False
                if _hit and _pe:
                    if _s.get("is_real_premium", False):
                        from pyrogram.types import MessageEntity as _PME
                        _pents = [_PME(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=e["offset"], length=e["length"], custom_emoji_id=int(e["custom_emoji_id"])) for e in _pe]
                        await client.send_message(message.chat.id, _nt, entities=_pents, parse_mode=enums.ParseMode.DISABLED, reply_to_message_id=message.id)
                        return
                    _es = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in sorted(_pe, key=lambda e: int(e["offset"])))
                    _q = f"raw_ent|{_es}|{_nt}"
                    if len(_q) > 250:
                        _tk = stash_psend_text(json.dumps({"ents": _es, "text": _nt}, ensure_ascii=False))
                        _q = f"raw_ent|§ref§{_tk}|" if _tk else None
                    if _q:
                        try:
                            _res = await client.get_inline_bot_results(HELPER_BOT_USERNAME, _q)
                            if _res.results:
                                await client.send_inline_bot_result(message.chat.id, _res.query_id, _res.results[0].id, reply_to_message_id=message.id)
                                return
                        except FloodWait: raise
                        except Exception as _ie: _bug(f"[{tag}] inline {_ie!r}")
            await client.send_message(message.chat.id, _txt, reply_to_message_id=message.id)
        except FloodWait as e:
            _swallowed(e)
        except Exception as e:
            _bug(f"[{tag}] {e!r}")

    @app.on_message(~filters.me & ~filters.channel, group=5)
    async def friend_auto_replier(client, message):
        await _friend_auto_reply(client, message, "friend", "FRIEND")

    # گروه جدا (۶)، چون توی هر گروه فقط اولین هندلر مطابق اجرا می‌شه
    @app.on_message(~filters.me & ~filters.channel, group=6)
    async def enemy_auto_replier(client, message):
        await _friend_auto_reply(client, message, "enemy", "ENEMY")

    @app.on_message(filters.private & ~filters.me, group=-20)
    async def auto_seen_reader(client, message):
        """سین خودکار: هر پیام از طرف مخاطب/غریبه‌ی پیوی ← کل همان چت سین می‌خورد. هندلر مستقل و اولین گروه است."""
        try:
            aseen = (USER_SETTINGS.get(uid) or {}).get("auto_seen") or {}
            if not (aseen.get("contacts") or aseen.get("strangers")): return
            u = message.from_user
            if not u or u.is_bot or u.id == uid or u.id == 777000: return
            want = aseen.get("contacts") if await _seen_is_contact(app, uid, u) else aseen.get("strangers")
            if want: seen_enqueue(app, uid, message.chat.id, message.id)
        except Exception as _swl:
            _swallowed(_swl)

    @app.on_message(~filters.me, group=0)
    async def master_incoming_processor(client, message):
        try:
            cid, mtype, sender, s = message.chat.id, message.chat.type, message.from_user.id if message.from_user else None, USER_SETTINGS[uid]

            if (mtype == enums.ChatType.PRIVATE and sender
                    and s.get("force_join_status") and s.get("force_join_channels")):
                not_joined = await check_force_join_missing(app, s, sender)
                if not_joined:
                    try: await message.delete()
                    except Exception as _swl: _swallowed(_swl)
                    try:
                        labels = "|".join(f"{c['label']}::{c['link']}" for c in s["force_join_channels"])
                        await send_inline_tracked(app, uid, cid, f"fj_gate|{uid}|{labels}")
                    except Exception as _swl: _swallowed(_swl)
                    return

            if cid in s["muted_users"] and sender in s["muted_users"][cid]:
                try: return await message.delete()
                except Exception as _swl: _swallowed(_swl)
            if cid in s["anti_spam_groups"] and sender:
                now = time.time(); u_spam = s["spam_tracker"].setdefault(cid, {}).setdefault(sender, [])
                u_spam.append(now); u_spam = [t for t in u_spam if now - t < 5]; s["spam_tracker"][cid][sender] = u_spam
                if len(u_spam) >= 5:
                    try: return await message.delete()
                    except Exception as _swl: _swallowed(_swl)
            if mtype == enums.ChatType.PRIVATE and s["locks"]["pv"] and sender not in s["locks"]["pv_exceptions"]:
                try: return await message.delete()
                except Exception as _swl: _swallowed(_swl)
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
                    except Exception as _swl: _swallowed(_swl)
            if s.get("auto_react_status") and sender and str(sender) in s["auto_react"]:
                try:
                    react_info = s["auto_react"][str(sender)]
                    await app.send_reaction(cid, message.id, react_info["value"] if isinstance(react_info, dict) else react_info)
                except Exception as _swl: _swallowed(_swl)
            targets = [cid]
            for t in targets:
                if t in s["force_join"] and sender:
                    try: 
                        chat_id = s["force_join"][t]
                        if not str(chat_id).startswith("-100") and not str(chat_id).startswith("@"): chat_id = f"-100{chat_id}"
                        member = await app.get_chat_member(chat_id, sender)
                        if member.status in [enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED, enums.ChatMemberStatus.RESTRICTED]: raise Exception
                    except Exception:
                        try:
                            await message.delete()
                            results = await app.get_inline_bot_results(HELPER_BOT_USERNAME, f"fjoin_warn")
                            warn = await app.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id)
                            await asyncio.sleep(5); await warn.delete(); return
                        except Exception as _swl: _swallowed(_swl)
                        break 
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
                        except Exception as _swl: _swallowed(_swl)
            if getattr(message, "text", None):
                tl = message.text.lower()
                if s.get("filter_status") and s.get("global_filter_words"):
                    if any(bw in tl for bw in s["global_filter_words"]):
                        try: return await message.delete()
                        except Exception as _swl: _swallowed(_swl)
                if s.get("auto_reply_status") and s.get("auto_reply_words"):
                    _ar_reply = s["auto_reply_words"].get(tl.strip())
                    if _ar_reply:
                        try: await message.reply_text(_ar_reply)
                        except Exception as _swl: _swallowed(_swl)
        except Exception as e: _bug(f"Incoming Error: {e}")

    async def _post_first_comment(m_chat_id, m_id, text, ents):
        """کامنت اول بدون تاخیر: فوراً تلاش می‌کند؛ فقط اگر پیام بحث (گروه کامنت) هنوز نرسیده بود، با فاصله‌های خیلی کوتاه دوباره."""
        last = None
        for wait in (0, 0.2, 0.4, 0.7, 1.0, 1.5, 2.0):
            if wait: await asyncio.sleep(wait)
            try:
                m = await app.get_discussion_message(m_chat_id, m_id)
                if not m: continue
                if ents:
                    from pyrogram.types import MessageEntity as PyroMessageEntity
                    entities = [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=e["offset"], length=e["length"], custom_emoji_id=int(e["custom_emoji_id"])) for e in ents]
                    return await m.reply_text(text, entities=entities, parse_mode=enums.ParseMode.DISABLED)
                return await m.reply_text(text)
            except FloodWait as e:
                await asyncio.sleep(min(int(e.value) + 1, 30)); last = e
            except Exception as e:
                last = e
        _bug(f"[DEBUG] خطا در کامنت اول: {last!r}")

    @app.on_message(filters.channel & ~filters.me, group=-1)
    async def auto_commenter(client, message):
        s = USER_SETTINGS[uid]
        try:
            _comment_enabled = bool(load_user(uid).get("first_comment_status", False))
        except Exception:
            _comment_enabled = False
        if _comment_enabled and (message.chat.username in s["first_comment_channels"] or str(message.chat.id) in s["first_comment_channels"]):
            # در پس‌زمینه ارسال می‌شود تا هیچ هندلر دیگری (مثل سین/تبچی) معطل نماند
            asyncio.get_event_loop().create_task(_post_first_comment(message.chat.id, message.id, s["first_comment_text"], s.get("first_comment_entities")))

    @app.on_message(~filters.me, group=2)
    async def action_trigger(client, message):
        s = USER_SETTINGS[uid]
        try:
            if message.chat.type == enums.ChatType.PRIVATE and s["action_pv"]: await app.send_chat_action(message.chat.id, ACTION_MAP[s["action_pv"]])
        except Exception as _swl: _swallowed(_swl)

    @app.on_message(filters.private & ~filters.me, group=3)
    async def monshi_responder(client, message):
        if not getattr(message, "text", None) and not getattr(message, "photo", None) and not getattr(message, "voice", None) and not getattr(message, "video", None) and not getattr(message, "document", None) and not getattr(message, "audio", None) and not getattr(message, "animation", None) and not getattr(message, "sticker", None):
            return
        s = USER_SETTINGS[uid]
        if not s["monshi_status"] or (message.from_user and message.from_user.is_bot): return
        cid = message.chat.id
        if time.time() - s["monshi_cache"].get(cid, 0) >= s["monshi_delay"]:
            try:
                text = s["monshi_text"] or ""
                ents = s.get("monshi_entities") or []
                customs = [e for e in ents if e.get("custom_emoji_id")]
                media = s.get("monshi_media") or None
                is_prem = bool(s.get("is_real_premium"))
                sent = False
                if media and media.get("file_id") and media.get("type") == "photo" and customs and not is_prem and text:
                    # عکس + کپشنِ حاوی ایموجی پریمیوم برای اکانت بدون پرمیوم: توی «یک پیام» از طریق ربات
                    try:
                        sent = bool(await _relay_banner_photo_via_bot(client, message.chat.id, media.get("path"), text, customs, reply_to_message_id=message.id))
                    except FloodWait: raise
                    except Exception as e: _bug(f"[MONSHI] ارسال عکس+کپشن از طریق ربات شکست خورد: {e!r}")
                if not sent and media and media.get("file_id"):
                    # مدیا (عکس/ویدیو/...) همراه منشی؛ اگه اکانت پرمیوم نیست و متن ایموجی پریمیوم داره، مدیا بدون کپشن می‌ره و متن جدا از طریق ربات
                    try:
                        mt = media.get("type")
                        kw = {"reply_to_message_id": message.id}
                        cap_in = bool(text) and mt not in ("sticker", "video_note") and (is_prem or not customs)
                        if cap_in:
                            kw["caption"] = text
                            if ents:
                                kw["caption_entities"] = build_pyro_entities(ents if is_prem else [e for e in ents if not e.get("custom_emoji_id")])
                                kw["parse_mode"] = enums.ParseMode.DISABLED
                        await _send_media(client, message.chat.id, mt, media["file_id"], media.get("path"), **kw)
                        sent = cap_in or not text
                    except FloodWait: raise
                    except Exception as e: _bug(f"[MONSHI] ارسال مدیا شکست خورد: {e!r}")
                if not sent and text and ents and is_prem:
                    # اکانت پرمیوم واقعی: مستقیم از خودِ اکانت (با ایموجی پریمیوم)
                    try:
                        await message.reply_text(text, entities=build_pyro_entities(ents), parse_mode=enums.ParseMode.DISABLED)
                        sent = True
                    except FloodWait: raise
                    except Exception: sent = False
                if not sent and text and customs and not is_prem:
                    # اکانت بدون پرمیوم: از طریق ربات ارسال میشه تا ایموجی پریمیوم درست نمایش داده بشه
                    try:
                        ent_str = "~".join(f"{e['offset']},{e['length']},{e['custom_emoji_id']}" for e in customs)
                        query = f"raw_ent|{ent_str}|{text}"
                        if len(query) > 250:
                            token = stash_psend_text(json.dumps({"ents": ent_str, "text": text}, ensure_ascii=False))
                            if token: query = f"raw_ent|§ref§{token}|-"
                        results = await client.get_inline_bot_results(HELPER_BOT_USERNAME, query)
                        if results.results:
                            await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=message.id)
                            sent = True
                    except FloodWait: raise
                    except Exception: sent = False
                if not sent and text and ents:
                    try:
                        fmt = [e for e in ents if not e.get("custom_emoji_id")] if not is_prem else ents
                        if fmt:
                            await message.reply_text(text, entities=build_pyro_entities(fmt), parse_mode=enums.ParseMode.DISABLED)
                            sent = True
                    except FloodWait: raise
                    except Exception: sent = False
                if not sent and text:
                    await message.reply_text(text)
                s["monshi_cache"][cid] = time.time()
            except Exception as _swl: _swallowed(_swl)

    @app.on_message(~filters.me, group=4)
    async def guardian_cacher_and_ttl(client, message):
        if message.from_user and message.from_user.is_bot: return
        s = USER_SETTINGS[uid]
        if "guardian" not in s: return
        s["message_cache"][message.id] = message
        if len(s["message_cache"]) > 500: s["message_cache"].pop(next(iter(s["message_cache"])))
        _mg = getattr(message, "media_group_id", None)
        if _mg:   # آلبوم: اگه بیش از ۳۰ ثانیه بعد از اولین عضو، عضو جدیدی بیاید یعنی به آلبوم اضافه شده
            _al = s.setdefault("album_seen", {}); _nw = time.time(); _first = _al.get(_mg)
            if _first is None:
                _al[_mg] = _nw
                if len(_al) > 300: _al.pop(next(iter(_al)))
            elif _nw - _first > 30:
                asyncio.create_task(_guard_album_added(message))
        if message.chat.type == enums.ChatType.PRIVATE and s["guardian"]["pv"]["ttl"]:
            is_ttl = False
            for m_type in ["photo", "video", "voice", "video_note"]:
                if getattr(message, m_type, None) and getattr(getattr(message, m_type), "ttl_seconds", None): is_ttl = True; break
            if is_ttl:
                try:
                    dl = await message.download()
                    await app.send_document("me", dl, caption=f"🔥 **زمان‌دار ذخیره شد!**\n👤 از: `{message.from_user.first_name}`")
                    os.remove(dl)
                except Exception as _swl: _swallowed(_swl)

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

    def _media_fid(m):
        for mt in ("photo", "video", "animation", "document", "audio", "voice", "video_note"):
            o = getattr(m, mt, None)
            if o: return o.file_id
        return None

    async def _guard_media_edit(message, old, link, sender_name):
        """ویرایش پیام مدیادار (عکس/ویدیو/آلبوم با کپشن): فقط کپشنِ قبل و بعد؛ اگه مدیا عوض شده باشد، مدیای قبلی (حذف‌شده) و جدید (اضافه‌شده) هم آپلود می‌شود و زیرش تغییر کپشن می‌آید."""
        new_cap = message.caption or ""
        old_cap = (old.caption or "") if old else None
        cap_changed = old is not None and old_cap != new_cap
        media_changed = old is not None and get_media_fingerprint(old) != get_media_fingerprint(message)
        who = [("\n👤 ",), (sender_name, "code")]
        tail = [("\n\n🔗 ",), ("مشاهده پیام در گروه", ("link", link))] if link else []
        def cap_block():
            return [("\n❌ ",), ("قبل:", "bold"), ("\n",), (old_cap or "[بدون کپشن]", None, old.caption_entities if old_cap else None),
                    ("\n✅ ",), ("بعد:", "bold"), ("\n",), (new_cap or "[حذف شد]", None, message.caption_entities if new_cap else None)]
        async def _text(segs):
            t, e = compose_with_entities(segs)
            try: await app.send_message("me", t, entities=e, parse_mode=enums.ParseMode.DISABLED)
            except Exception: await app.send_message("me", t, parse_mode=enums.ParseMode.DISABLED)
        async def _media(fid, segs):
            t, e = compose_with_entities(segs)
            await app.send_cached_media("me", fid, caption=t, caption_entities=e, parse_mode=enums.ParseMode.DISABLED)
        try:
            if old is None:   # پیام قبلاً توی کش نبوده: فقط کپشن جدید
                return await _text([("✏️ ",), ("کپشن ویرایش شد!", "bold")] + who + [("\n✅ ",), ("بعد:", "bold"), ("\n",), (new_cap or "[بدون کپشن]", None, message.caption_entities if new_cap else None)] + tail)
            if media_changed:
                ofid = _media_fid(old)
                if ofid:
                    try: await _media(ofid, [("🗑 ",), ("مدیای قبلی حذف شد!", "bold")] + who)
                    except Exception as _swl: _swallowed(_swl)
                head = [("➕ ",), ("مدیای جدید اضافه شد!", "bold")] + who
                cap_part = ([("\n\n✏️ ",), ("کپشن هم ویرایش شد:", "bold")] + cap_block()) if cap_changed else []
                nfid = _media_fid(message)
                t_full, _e = compose_with_entities(head + cap_part + tail)
                try:
                    if nfid and len(t_full) <= 1024:
                        await _media(nfid, head + cap_part + tail)
                    elif nfid:
                        await _media(nfid, head + tail)
                        if cap_part: await _text([("✏️ ",), ("کپشن هم ویرایش شد:", "bold")] + cap_block())
                    else:
                        await _text(head + cap_part + tail)
                except Exception as _swl:
                    _swallowed(_swl); await _text(head + cap_part + tail)
            elif cap_changed:
                await _text([("✏️ ",), ("کپشن ویرایش شد!", "bold")] + who + cap_block() + tail)
        except Exception as e:
            _bug(f"[DEBUG] خطا در نوتیف ویرایش مدیا: {repr(e)}")

    async def _guard_album_added(message):
        """عکس/ویدیوی تازه به یک آلبوم قدیمی اضافه شده: خودِ مدیا آپلود می‌شود و می‌نویسد اضافه شده."""
        try:
            s = USER_SETTINGS[uid]
            if s["guardian_targets"] and message.chat.id not in s["guardian_targets"]: return
            ct = message.chat.type
            is_pv = ct == enums.ChatType.PRIVATE; is_group = ct in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]
            if not is_pv and not is_group: return
            gc = s["guardian"]
            if (is_pv and not gc["pv"]["edit"]) or (is_group and not gc["group"]["edit"]): return
            fid = _media_fid(message)
            if not fid: return
            link = build_msg_link(message.chat, message.id) if is_group else None
            sender = (message.from_user.first_name if message.from_user else None) or "ناشناس"
            kind = "عکس" if message.photo else ("ویدیو" if message.video else "مدیا")
            segs = [("➕ ",), (f"{kind} به آلبوم اضافه شد!", "bold"), ("\n👤 ",), (sender, "code")]
            if message.caption: segs += [("\n\n📝 ",), ("کپشن:", "bold"), ("\n",), (message.caption, None, message.caption_entities)]
            if link: segs += [("\n\n🔗 ",), ("مشاهده پیام در گروه", ("link", link))]
            t, e = compose_with_entities(segs)
            if len(t) > 1024: t, e = compose_with_entities(segs[:4])
            await app.send_cached_media("me", fid, caption=t, caption_entities=e, parse_mode=enums.ParseMode.DISABLED)
        except Exception as e:
            _bug(f"[DEBUG] خطا در نوتیف افزودن به آلبوم: {repr(e)}")

    @app.on_edited_message(~filters.me)
    async def anti_edit(client, message):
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
        if get_media_fingerprint(message) or (old and get_media_fingerprint(old)):   # پیام مدیادار (عکس/ویدیو/آلبوم...) → فقط کپشن قبل/بعد و وضعیت مدیا
            await _guard_media_edit(message, old, link, sender_name)
            s["message_cache"][message.id] = message
            return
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
                pass
                await app.send_message("me", text_out, parse_mode=enums.ParseMode.DISABLED)
        except Exception as e:
            _bug(f"[DEBUG] خطا در نوتیف ویرایش: {repr(e)}")
        s["message_cache"][message.id] = message

    @app.on_deleted_messages()
    async def anti_delete(client, messages):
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
                            pass
                            await app.send_message("me", text_out, parse_mode=enums.ParseMode.DISABLED)
                except Exception as e:
                    _bug(f"[DEBUG] خطا در نوتیف حذف: {repr(e)}")

    # --- 🔵 ثبت ایموجی پریمیوم: آیدی خودکار از پیام ریپلای‌شده استخراج میشه ---
    @app.on_message(filters.me & filters.command(["ثبت"], prefixes="."))
    async def premium_emoji_register(client, message):
        text = message.text or ""
        parts0 = text.split()

        if len(parts0) >= 2 and parts0[1] == "بنر":
            rid = _reply_id_of(message)
            if not rid:
                return await safe_edit(message, "❌ باید روی پیامی که می‌خوای به‌عنوان بنر ثبت کنی ریپلای کنی.")
            try:
                src = message.reply_to_message
                if src is None:
                    try: src = await app.get_messages(message.chat.id, rid)
                    except Exception as _swl: _swallowed(_swl)
                # متن + entityها مستقیم از سرور (خام)؛ اگه نشد، از آبجکت pyrogram
                rawm, _dicts = None, None
                try:
                    rawm = await _fetch_reply_raw(app, message, rid)
                except Exception as e:
                    _bug(f"[TABCHI] خواندن خامِ پیام ریپلای‌شده ناموفق: {e!r}")
                if rawm is not None:
                    _text0 = rawm.message or ""
                    _dicts = _raw_entities_to_dicts(rawm.entities)
                    _pasted = _pyro_custom_entities(_dicts)
                    _via_bot = bool(getattr(rawm, "via_bot_id", None))
                else:
                    if src is None:
                        return await safe_edit(message, "❌ پیام ریپلای‌شده خونده نشد؛ دوباره امتحان کن.")
                    _text0 = src.text or src.caption or ""
                    _pasted = [e for e in (src.entities or src.caption_entities or []) if e.type == enums.MessageEntityType.CUSTOM_EMOJI and e.custom_emoji_id]
                    _via_bot = bool(getattr(src, "via_bot", None))
                db = load_db()
                if str(uid) not in db: db[str(uid)] = {}
                banners = db[str(uid)].get("tabchi_banners", {})
                new_num = str(len(banners) + 1)
                _emap = db[str(uid)].get("premium_emoji_map", {}) if db[str(uid)].get("premium_emoji_status") else {}
                # ایموجی پریمیومِ داخل پیام + تریگرهای ثبت‌شده (.ثبت ایموجی) → متن نهایی و entityهای بنر (مثل منشی)
                _t1, _e1, _only, _hit = analyze_premium_text(str(_text0), _pasted, _emap, bool(_emap))
                banner = {"text": _t1, "entities": _e1 or None, "mode": "کپی", "targets": {}, "is_group": False}

                try:
                    if src is not None and getattr(src, "media_group_id", None):
                        group_msgs = await app.get_media_group(src.chat.id, src.id)
                        group_items = []
                        _gtag = f"banner_{int(time.time())}"
                        for gi, m in enumerate(group_msgs):
                            for mt in ["photo", "video", "document", "animation", "audio"]:
                                obj = getattr(m, mt, None)
                                if obj:
                                    group_items.append({"type": mt, "file_id": obj.file_id, "caption": m.caption or "",
                                                        "path": await _persist_media(app, uid, f"{_gtag}_{gi}", mt, obj.file_id, obj)})
                                    break
                        banner["is_group"] = True
                        banner["group_items"] = group_items
                        # دیگه توی Saved Messages ذخیره/فوروارد نمی‌شه؛ مبدأ همون چتِ اصلیه
                        banner["source_chat_id"] = src.chat.id
                        banner["saved_msg_ids"] = [m.id for m in group_msgs]
                    else:
                        media_type, file_id, media_obj = None, None, None
                        if src is not None:
                            for mt in ["photo", "video", "document", "animation", "audio", "voice", "video_note", "sticker"]:
                                obj = getattr(src, mt, None)
                                if obj: media_type, file_id, media_obj = mt, obj.file_id, obj; break
                        banner["media_type"] = media_type
                        banner["file_id"] = file_id
                        if media_type and file_id:   # مدیا همون لحظه توی دیتابیس (data/media) ذخیره می‌شه
                            banner["media_path"] = await _persist_media(app, uid, f"banner_{int(time.time())}", media_type, file_id, media_obj)
                        # بنر دیگه توی Saved Messages ارسال/ذخیره نمی‌شه؛ مبدأ فوروارد همون پیام اصلیه
                        banner["origin_chat_id"], banner["origin_msg_id"] = message.chat.id, rid
                        banner["source_chat_id"], banner["source_msg_id"] = message.chat.id, rid
                except Exception as e:
                    _bug(f"[DEBUG] خطا در سیو بنر توی Saved Messages: {e!r}")
                    banner["media_type"], banner["file_id"] = None, None
                    banner["source_chat_id"], banner["source_msg_id"] = message.chat.id, rid

                banners[new_num] = banner
                db[str(uid)]["tabchi_banners"] = banners
                save_db(db)
                USER_SETTINGS[uid]["tabchi_banners"] = banners
                _emo_n = len(banner["entities"]) if banner.get("entities") else 0
                return await safe_edit(message, f"✅ بنر شماره {new_num} ثبت شد." + (f"\n💎 {_emo_n} ایموجی پریمیوم ذخیره شد." if _emo_n else ""))
            except Exception as e:
                _bug(f"[TABCHI] ثبت بنر ناموفق: {e!r}")
                return await safe_edit(message, f"❌ ثبت بنر ناموفق بود: {type(e).__name__}: {str(e)[:150]}")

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
            except Exception as _swl:
                _swallowed(_swl)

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
            except Exception as _swl:
                _swallowed(_swl)

            await safe_edit(message, f"✨ **ثبت شد!**\nاما ارتباط با ربات اینلاین برای نمایش پریمیوم برقرار نشد.\n📌 فعال: {len(emap)}")
        else:
            await safe_edit(
                message,
                "❌ فرمت دستور اشتباهه. مثال صحیح:\n"
                "`.ثبت ایموجی (ایموجی پریمیوم) (ایموجی ساده)`\n\n"
                "(ایموجی پریمیوم باید پیست‌شده باشه، نه تایپ‌شده — یا می‌تونی به‌جاش روی یه پیام حاوی ایموجی پریمیوم ریپلای کنی)\n\n"
                "برای پاکسازی همه:\n`.ثبت ایموجی پاکسازی`"
            )

    # --- 🔵 ایموجی پریمیوم روی کپشن مدیا (عکس/ویدیو/...): فقط برای اکانتی که پرمیوم واقعی داره، مستقیم از خودِ اکانت ---
    # (مسیر رله‌ی ربات فقط پیام متنی می‌سازه و مدیای اصلی رو از بین می‌بره، پس برای اکانت بدون پرمیوم قابل‌انجام نیست)
    @app.on_message(filters.me & filters.caption, group=1)
    async def caption_premium_emoji(client, message):
        s = USER_SETTINGS[uid]
        emap = s.get("premium_emoji_map") or {}
        _cap_has_prem = any(e.type == enums.MessageEntityType.CUSTOM_EMOJI for e in (message.caption_entities or []))
        if not (s.get("premium_emoji_status") and emap and (s.get("is_real_premium", False) or _cap_has_prem)): return
        raw = message.caption or ""
        if not raw: return

        # ایموجی‌های پریمیومِ پیست‌شده حفظ میشن و فقط متنِ عادیِ منطبق با تریگر تبدیل میشه
        try:
            new_cap, cap_ents, _only, trig_hit = analyze_premium_text(raw, message.caption_entities, emap, True)
        except Exception:
            return
        if not trig_hit: return
        out = [new_cap]
        ents = [(e["offset"], e["length"], e["custom_emoji_id"]) for e in cap_ents]
        if not ents: return

        from pyrogram.types import MessageEntity as PyroMessageEntity
        entities = [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=o, length=l, custom_emoji_id=int(e)) for o, l, e in ents]
        try:
            await message.edit_caption("".join(out), caption_entities=entities, parse_mode=enums.ParseMode.DISABLED)
        except Exception as e:
            pass

    # --- 🔵 آپدیت هندلر تکست مود برای ساپورت ایموجی پریمیوم ---
    @app.on_message(filters.me & filters.text & ~filters.command(["ping", "پینگ", "پنل", "panel", "pnl", "پروفایل", "لینک", "ارز", "تتر", "بیتکوین", "اتریوم", "دوج", "ترون", "سولانا", "شیبا", "کاردانو", "ریپل", "تون", "نات‌کوین", "پپ", "لایت‌کوین", "بیت‌کوین‌کش", "طلا", "بایننس‌کوین", "پولکادات", "چین‌لینک", "استلار", "مونرو", "اتریوم‌کلاسیک", "فایل‌کوین", "اپتوس", "آربیتروم", "اپتیمیزم", "آوالانچ", "نئو", "وی‌چین", "الگورند", "کازماس", "تزوس", "آیوتا", "زدکش", "دش", "ایاس", "کوانتوم", "ویوز", "زیلیکا", "انجین‌کوین", "دیسنترالند", "سندباکس", "اپیکوین", "چیلیز", "گالا", "فلوکی", "بونک", "وردکوین", "رندر", "هدرا", "لوگو", "ترجمه", "اهنگ", "ویس", "تگ", "تاس", "دارت", "بسکتبال", "فوتبال", "بولینگ", "کازینو", "ساعت", "تبچی", "اسپم", "پاکسازی", "حذف", "دانلود", "تلگرام", "موزیک", *(__import__("admin_cmds").ADMIN_COMMAND_NAMES if (ADMIN_ID_ENV and str(uid) == ADMIN_ID_ENV) else []), "قفل", "فیلتر", "اجباری", "پاسخ", "ریکت", "نگهبان", "انتی", "سکوت", "ازادی", "منشی", "اکشن", "حالت", "ایدی", "قلب", "کامنت", "سین مخاطبین", "سین غریبه", "سین گروه", "سین کانال", "کیوار", "پروکسی", "زماندار", "اسکرین", "انقضا", "ثبت", "افزودن", "تنظیم", "لیست", "تایم", "دلار", "سکه", "طلا۱۸", "طلا18", "طلا۲۴", "طلا24", "مثقال", "اونس", "امامی", "بهار", "نیم", "ربع", "گرمی"], prefixes=[".", "/", ""]))
    async def auto_text_formatter(client, message):
        s = USER_SETTINGS[uid]
        m = s.get("text_mode")
        quote_on = bool(s.get("quote_mode"))
        txt = message.text
        emap = s.get("premium_emoji_map") or {}
        is_premium = bool(s.get("is_real_premium", False))
        # اگه پیام خودش ایموجی پریمیوم واقعی داره، یعنی اکانت پریمیومه (حتی اگه تشخیص پرچم شکست خورده باشه)
        # تا ایموجی پریمیومِ فرستاده‌شده توسط خود کاربر هیچ‌وقت با تریگر ثبت‌شده عوض نشه
        if not is_premium and any(e.type == enums.MessageEntityType.CUSTOM_EMOJI for e in (message.entities or [])):
            is_premium = True
        from pyrogram.types import MessageEntity as PyroMessageEntity

        # ── تحلیل پیام: ایموجی پریمیوم پیست‌شده + تریگرها + اینکه پیام «فقط ایموجی» هست یا نه ──
        use_triggers = bool(s.get("premium_emoji_status")) and bool(emap)
        new_text, p_ents, only_emoji, trig_hit = analyze_premium_text(
            txt, (message.entities if is_premium else None), emap, use_triggers
        )
        # حالت متن (بولد/کج/تدریجی/...) فقط وقتی اعمال میشه که واقعاً متنی توی پیام باشه؛ پیامِ فقط-ایموجی حالت نمی‌گیره
        mode_active = bool((m or quote_on) and not txt.startswith((".", "/")) and not only_emoji)

        def _pyro_ents(ent_dicts):
            return [PyroMessageEntity(type=enums.MessageEntityType.CUSTOM_EMOJI, offset=e["offset"], length=e["length"], custom_emoji_id=int(e["custom_emoji_id"])) for e in ent_dicts]

        async def _flood_retry(coro_fn):
            try: return await coro_fn()
            except FloodWait as fw:
                await asyncio.sleep(fw.value)
                try: return await coro_fn()
                except Exception: return None
            except Exception:
                return None

        # ══════════ حالت «تدریجی» ══════════
        if mode_active and m == "تدریجی":
            if is_premium:
                g_text, g_ents = new_text, p_ents            # ایموجی پریمیوم از طریق خود اکانت حفظ میشه
            else:
                # اکانت عادی: ایموجی پریمیوم نمیاد، همون ایموجی عادی (fallback تریگر) استفاده میشه
                g_text, g_ents = (new_text if trig_hit else txt), []
            chunks = split_tg_text(g_text)
            first, _ = chunks[0]
            first_ents = slice_ent_dicts(g_ents, 0, _u16(first))
            # توکن‌ها: هر کاراکتر عادی یه قدم، هر ایموجی پریمیوم هم یه قدم (که وسطش بریده نشه)
            ent_at = {e["offset"]: e for e in first_ents}
            pos_u16, idx, shown = 0, 0, []
            while idx < len(first):
                e = ent_at.get(pos_u16)
                if e:
                    seg, got = [], 0
                    while idx < len(first) and got < e["length"]:
                        ch = first[idx]; seg.append(ch); got += 2 if ord(ch) > 0xFFFF else 1; idx += 1
                    seg_s = "".join(seg)
                else:
                    seg_s = first[idx]; idx += 1
                pos_u16 += _u16(seg_s)
                shown.append((first[:idx], pos_u16))
            for prefix, plen in shown:
                cur_ents = slice_ent_dicts(first_ents, 0, plen)
                async def _step(prefix=prefix, cur_ents=cur_ents):
                    if cur_ents:
                        return await message.edit_text(prefix, entities=_pyro_ents(cur_ents), parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
                    return await message.edit_text(prefix, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
                await _flood_retry(_step)  # خطاهایی مثل MessageNotModified رد میشن و میره سراغ کاراکتر بعدی
                await asyncio.sleep(0.4)
            for piece, start in chunks[1:]:
                piece_ents = slice_ent_dicts(g_ents, _u16(g_text[:start]), _u16(piece))
                async def _snd(piece=piece, piece_ents=piece_ents):
                    return await client.send_message(message.chat.id, piece, entities=_pyro_ents(piece_ents) if piece_ents else None, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
                await _flood_retry(_snd)
                await asyncio.sleep(0.5)
            return

        # ══════════ اکانت عادی (بدون پریمیوم) که از تریگر ایموجی پریمیوم استفاده کرده → از طریق ربات (via) ══════════
        if trig_hit and not is_premium:
            mode_code = MODE_CODE_MAP.get(m, "none") if (mode_active and m) else "none"   # پیام فقط-ایموجی => بدون حالت
            if mode_active and quote_on: mode_code = "q" if mode_code == "none" else mode_code + "+q"   # نقل‌قول مستقل و ترکیب‌پذیر
            link = s.get("text_link", "") if mode_code.startswith("link") else ""
            pieces = [pc for pc, _ in split_tg_text(txt)]
            reply_id = message.reply_to_message_id if message.reply_to_message else None
            sent_count = 0
            for piece in pieces:
                query = f"p_send|{mode_code}|{link}|{piece}"
                if len(query) > 250:
                    token = stash_psend_text(piece)
                    if token: query = f"p_send|{mode_code}|{link}|§ref§{token}"
                    else: break
                try:
                    results = await client.get_inline_bot_results(HELPER_BOT_USERNAME, query)
                    if not results.results: break
                    await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id, reply_to_message_id=reply_id)
                    sent_count += 1
                except FloodWait as fw:
                    await asyncio.sleep(fw.value)
                    break
                except Exception:
                    break
                if len(pieces) > 1: await asyncio.sleep(0.6)
            if sent_count:
                # اگه وسط راه خطا شد، باقی متن بدون تبدیل ارسال میشه تا چیزی گم نشه
                for piece in pieces[sent_count:]:
                    try: await client.send_message(message.chat.id, piece, disable_web_page_preview=True)
                    except Exception as _swl: _swallowed(_swl)
                    await asyncio.sleep(0.5)
                try: await message.delete()
                except Exception as _swl: _swallowed(_swl)
                return
            # ارسال از طریق ربات ممکن نشد: میفته روی مسیر عادی (متن با ایموجی عادی + حالت)

        # ══════════ بقیه‌ی حالت‌ها (بولد/کج/...): اکانت پریمیوم → ایموجی پریمیوم مستقیماً از خود اکانت ══════════
        if not mode_active:
            # حالت متن لازم نیست؛ فقط اگه اکانت پریمیوم باشه و تریگر پریمیوم داشته باشه، خودِ اکانت پیام رو با ایموجی پریمیوم ادیت می‌کنه
            if is_premium and trig_hit:
                chunks = split_tg_text(new_text)
                for _idx, (piece, start) in enumerate(chunks):
                    pe = slice_ent_dicts(p_ents, _u16(new_text[:start]), _u16(piece))
                    kw = dict(entities=_pyro_ents(pe) if pe else None, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
                    try:
                        if _idx == 0: await message.edit_text(piece, **kw)
                        else:
                            await client.send_message(message.chat.id, piece, **kw)
                            await asyncio.sleep(0.5)
                    except Exception as e:
                        pass
            return

        # اکانت پریمیوم: متن بعد از جایگزینی تریگرها + ایموجی‌های پریمیوم؛ اکانت عادی: متن اصلی
        full_text = new_text if is_premium else txt
        all_ents = p_ents if is_premium else []

        async def _render(txt2, base_u16, is_first):
            async def _out(text, **kw):
                if is_first: return await message.edit_text(text, **kw)
                return await client.send_message(message.chat.id, text, **kw)
            q_len = _u16(txt2)
            premium_ents = _pyro_ents(slice_ent_dicts(all_ents, base_u16, q_len))

            if quote_on and m != "تدریجی":
                try:
                    if await send_with_quote(client, message, txt2, m, s.get("text_link", ""), premium_ents, is_first):
                        return
                except FloodWait as fw:
                    await asyncio.sleep(fw.value)
                    return await _render(txt2, base_u16, is_first)
                except Exception as _swl:
                    _swallowed(_swl)
                # نقل‌قول نشد: متن با همان استایل (بدون نقل‌قول) ارسال می‌شود

            mode_entity_type = {
                "بولد": enums.MessageEntityType.BOLD,
                "کج": enums.MessageEntityType.ITALIC,
                "مونو": enums.MessageEntityType.CODE,
                "خط‌خورده": enums.MessageEntityType.STRIKETHROUGH,
                "زیرخط": enums.MessageEntityType.UNDERLINE,
                "اسپویلر": getattr(enums.MessageEntityType, "SPOILER", None),
            }.get(m)

            entities = list(premium_ents)
            if mode_entity_type is not None:
                entities.append(PyroMessageEntity(type=mode_entity_type, offset=0, length=q_len))
            elif m == "link":
                entities.append(PyroMessageEntity(type=enums.MessageEntityType.TEXT_LINK, offset=0, length=q_len, url=s.get("text_link", "")))
            elif m == "اسپویلر":
                # فال‌بک نادر: اگه نسخه‌ی پایروگرام نوع SPOILER رو نداشته باشه
                try: await _out(f"||{txt2}||", parse_mode=enums.ParseMode.MARKDOWN, disable_web_page_preview=True)
                except Exception as _swl: _swallowed(_swl)
                return

            try:
                await _out(txt2, entities=entities if entities else None, parse_mode=enums.ParseMode.DISABLED, disable_web_page_preview=True)
            except Exception as e:
                _bug(f"[DEBUG] خطا در حالت متن ({m}): {e}")

        _chunks = split_tg_text(full_text)
        for _idx, (_piece, _start) in enumerate(_chunks):
            await _render(_piece, _u16(full_text[:_start]), _idx == 0)
            if _idx > 0: await asyncio.sleep(0.5)

running_clients = {}
bg_tasks = {}  

_DEAD_SESSION_MARKERS = ("AUTH_KEY_UNREGISTERED", "AUTHKEYUNREGISTERED", "SESSION_REVOKED", "SESSIONREVOKED",
                         "SESSION_EXPIRED", "SESSIONEXPIRED", "USER_DEACTIVATED", "USERDEACTIVATED", "AUTH_KEY_INVALID", "AUTHKEYINVALID",
                         "AUTH_KEY_DUPLICATED", "AUTHKEYDUPLICATED")

def is_dead_session_error(e):
    """True اگه خطا یعنی نشست تلگرام کاربر بسته شده (ربات از اکانتش اخراج شده / اکانت حذف یا مسدود شده)."""
    try:
        blob = (type(e).__name__ + " " + str(e) + " " + repr(e)).upper()
    except Exception:
        return False
    return any(m in blob for m in _DEAD_SESSION_MARKERS)

async def handle_revoked_session(uid, client=None):
    """نشست بسته شد: کلاینت متوقف، وضعیت کاربر به «متصل نیست» برمی‌گرده (دکمه‌ی ورود و فعال‌سازی) و دیگه میلی‌آمپر کم نمیشه."""
    print(f"[SELF] ⚠️ {uid} نشست تلگرام بسته شد ⇒ «متصل نیست»", flush=True)
    cl = running_clients.pop(uid, None) or client
    t = bg_tasks.pop(uid, None)
    if t is not None:
        try: t.cancel()
        except Exception as _swl: _swallowed(_swl)
    if cl is not None:
        try: await cl.stop()
        except Exception:
            try: await cl.disconnect()
            except Exception as _swl: _swallowed(_swl)
    try:
        db = load_db()
        u = db.get(str(uid))
        if u is not None:
            u["status"] = "inactive"
            u["session"] = None
            u["paused_at"] = None
            u["last_drain_time"] = int(time.time())
            u["notify_on"] = False
            u["session_revoked"] = True
            save_db(db)
    except Exception as e:
        _bug(f"[SESSION-REVOKED] db error: {e!r}")

async def check_clients_health():
    """هر چرخه، سلامت نشست کلاینت‌های روشن رو چک می‌کنه؛ اگه نشست بسته شده بود کاربر رو به حالت اولیه برمی‌گردونه."""
    sem = asyncio.Semaphore(10)
    async def _one(uid, cl):
        async with sem:
            try:
                await asyncio.wait_for(cl.get_me(), timeout=25)
            except Exception as e:
                if is_dead_session_error(e):
                    await handle_revoked_session(uid, cl)
    items = list(running_clients.items())
    if items:
        await asyncio.gather(*[_one(u, c) for u, c in items], return_exceptions=True)

def hide_annoying_errors(loop, context):
    if "Peer id invalid" not in str(context.get("exception")): loop.default_exception_handler(context)

_last_health = 0.0
_starting = set()          # کاربرانی که همین الان در حال روشن‌شدن‌اند
_start_backoff = {}        # uid -> (تعداد شکست، زمان تلاش بعدی)
_start_sem = None

# ───── کلاینت موقتِ «مشاهده»: پنل ادمین بدون روشن بودن سلفِ کاربر هم چت‌ها رو می‌بینه / پیام حذف و ارسال می‌کنه ─────
_FCACHE = {}           # (uid, folder_id) -> (زمان، ردیف‌های چت‌های آن پوشه)
_viewers = {}          # uid -> Client (فقط وقتی سلف واقعی کاربر خاموشه)
_ADMIN_IPC_TYPES = {"list_chats", "chat_history", "send_text", "msg_action", "chat_action", "send_media", "delete_msg", "get_media", "chat_photo",
                    "emoji_files", "tg_sets", "tg_set", "tg_files", "send_sticker", "send_gif"}

def _ipc_write_error(req, err):
    try:
        fp = os.path.join(IPC_DIR, f"res_{req}.json")
        with open(fp + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"error": err, "ok": False, "chats": [], "messages": []}, f)
        os.replace(fp + ".tmp", fp)
    except Exception as _swl: _swallowed(_swl)

async def _stop_viewer(uid):
    cl = _viewers.pop(uid, None)
    if cl is not None:
        try: await cl.stop()
        except Exception as _swl: _swallowed(_swl)

async def _run_viewer(uid):
    cl = None
    try:
        data = load_db().get(str(uid), {})
        session_string = decrypt_session(data.get("session")) if data.get("session") and not data.get("session_revoked") else None
        pending = []
        for fn in sorted(os.listdir(IPC_DIR)):
            if fn.startswith(f"{uid}_") and fn.endswith(".json"): pending.append(fn)
        if not session_string:
            for fn in pending:   # بدون نشست فعال: جواب خطا بده تا ادمین منتظر نمونه
                try:
                    with open(os.path.join(IPC_DIR, fn), "r", encoding="utf-8") as f: j = json.load(f)
                    os.remove(os.path.join(IPC_DIR, fn)); _ipc_write_error(j.get("req"), "NoSession")
                except Exception as _swl: _swallowed(_swl)
            return
        cl = Client(name=f"view_{uid}", session_string=session_string, api_id=API_ID, api_hash=API_HASH, in_memory=True,
                    device_model=data.get("device_model") or "Atlas", system_version=data.get("system_version") or "1.0",
                    app_version=data.get("app_version") or "1.0.0")
        try:
            await cl.start()
        except Exception as e:
            if is_dead_session_error(e):
                try: await handle_revoked_session(uid, cl)
                except Exception as _swl: _swallowed(_swl)
            for fn in pending:
                try:
                    with open(os.path.join(IPC_DIR, fn), "r", encoding="utf-8") as f: j = json.load(f)
                    os.remove(os.path.join(IPC_DIR, fn)); _ipc_write_error(j.get("req"), type(e).__name__)
                except Exception as _swl: _swallowed(_swl)
            cl = None
            return
        _viewers[uid] = cl
        await ipc_worker(cl, uid, viewer=True)
    except Exception as e:
        _bug(f"[VIEWER] {uid}: {e!r}")
    finally:
        _viewers.pop(uid, None)
        if cl is not None:
            try: await cl.stop()
            except Exception as _swl: _swallowed(_swl)
        _starting.discard(("v", uid))

async def viewer_dispatcher():
    """هر ثانیه صف ipc رو نگاه می‌کنه؛ برای کاربری که سلفش روشن نیست و درخواست ادمین داره، کلاینت موقت می‌سازه."""
    os.makedirs(IPC_DIR, exist_ok=True)
    while True:
        try:
            want = set()
            for fn in os.listdir(IPC_DIR):
                if not fn.endswith(".json") or fn.startswith("res_"): continue
                head = fn.split("_", 1)[0]
                if not head.isdigit(): continue
                u = int(head)
                if u in running_clients or u in _starting or u in _viewers or ("v", u) in _starting: continue
                try:
                    with open(os.path.join(IPC_DIR, fn), "r", encoding="utf-8") as f: j = json.load(f)
                except Exception: continue
                if j.get("type") in _ADMIN_IPC_TYPES: want.add(u)
            for u in want:
                _starting.add(("v", u))
                asyncio.create_task(_run_viewer(u))
        except Exception as _swl: _swallowed(_swl)
        await asyncio.sleep(1)

async def _start_client(uid, data, loop):
    """روشن‌کردن کلاینت یک کاربر؛ هم‌زمان حداکثر ۴ کلاینت، و با backoff نمایی برای خطاهای تکراری."""
    global _start_sem
    if _start_sem is None:
        _start_sem = asyncio.Semaphore(4)
    try:
        await _stop_viewer(uid)   # همزمان دو کلاینت با یک نشست نباشه
        async with _start_sem:
            session_string = decrypt_session(data.get("session"))
            if not session_string:
                pass
                _start_backoff[uid] = (1, time.time() + 300)
                return
            pass
            client = None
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
                _start_backoff.pop(uid, None)
                try:
                    me_info = await client.get_me()
                    USER_SETTINGS[uid]["is_real_premium"] = bool(me_info.is_premium)
                except Exception:
                    USER_SETTINGS[uid]["is_real_premium"] = False
                bg_tasks[uid] = loop.create_task(background_tasks(client, uid))
                loop.create_task(ipc_worker(client, uid))
                loop.create_task(online_keeper(client, uid))
                loop.create_task(scheduled_sender(client, uid))
                loop.create_task(tabchi_sender(client, uid))
                print(f"[SELF] ✅ {uid} روشن شد", flush=True)
                if data.get("notify_on"):
                    try: await client.send_message("me", "✅ سلف شما روشن شد و آمادهٔ کار است.\nبرای باز کردن پنل، دستور `.پنل` را در هر چتی بفرستید.")
                    except Exception as _swl: _swallowed(_swl)
                    _db2 = load_db()
                    if str(uid) in _db2:
                        _db2[str(uid)]["notify_on"] = False
                        save_db(_db2)
            except Exception as e:
                if is_dead_session_error(e):
                    await handle_revoked_session(uid, client)
                else:
                    fails = _start_backoff.get(uid, (0, 0))[0] + 1
                    delay = min(900, 30 * (2 ** min(fails, 5)))
                    _start_backoff[uid] = (fails, time.time() + delay)
                    _bug(f"[SELF] ❌ {uid} روشن نشد: {type(e).__name__}: {str(e)[:120]} (تلاش بعدی {delay} ثانیه دیگر)")
    finally:
        _starting.discard(uid)

async def main():
    loop = asyncio.get_event_loop()
    loop.set_exception_handler(hide_annoying_errors)
    print("[START] ✅ موتور سلف (core) روشن شد", flush=True)
    loop.create_task(viewer_dispatcher())   # پنل ادمین بدون روشن بودن سلفِ کاربر هم کار کند
    while True:
        try:
            _stamp = core_wake_stamp()   # قبل از بررسی خوانده می‌شود تا سیگنالِ وسط کار از دست نرود
            db = load_db()
            needs_save = False
            now_ts = int(time.time())

            for uid_str, data in list(db.items()):
                if not uid_str.isdigit(): continue   # config و کلیدهای غیرکاربری
                uid = int(uid_str)
                status = data.get("status", "inactive")

                if "mah_balance" not in data:
                    data["mah_balance"] = data.get("coin_balance", data.get("wallet_balance", 0))
                    needs_save = True
                for _old_key in ("active_modules", "has_full_package"):   # باقیمانده‌ی فروشگاه ماژول
                    if _old_key in data:
                        data.pop(_old_key, None)
                        needs_save = True
                if data.get("text_mode") == "نقل‌قول":   # نقل‌قول حالا مستقل است (.حالت نقل‌قول روشن/خاموش)
                    data["text_mode"], data["quote_mode"] = split_legacy_quote(data.get("text_mode"), data.get("quote_mode"))
                    needs_save = True
                if "last_drain_time" not in data:
                    data["last_drain_time"] = now_ts
                    needs_save = True

                if not isinstance(data.get("last_drain_time"), (int, float)):
                    data["last_drain_time"] = now_ts
                    needs_save = True

                last_drain = data["last_drain_time"]

                if status == "active":
                    if now_ts - last_drain >= 3600 and uid not in running_clients:
                        # سلف واقعاً روشن نیست (مثلاً راه‌اندازی شکست خورده یا هنوز بالا نیامده) ⇒ شارژ کم نمی‌شود
                        data["last_drain_time"] = now_ts
                        needs_save = True
                    elif now_ts - last_drain >= 3600:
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

            _blocked = {str(x) for x in db.get("config", {}).get("blocked_users", [])}   # بلاک‌شده‌ها سلفشان اجرا نمی‌شود (و اگر روشن بود خاموش می‌شود)
            for uid_str, data in list(db.items()):
                if not uid_str.isdigit(): continue   # config و کلیدهای غیرکاربری
                uid = int(uid_str)
                if data.get("status") == "active" and uid_str not in _blocked:
                    if uid not in running_clients and uid not in _starting and time.time() >= _start_backoff.get(uid, (0, 0))[1]:
                        _starting.add(uid)
                        asyncio.create_task(_start_client(uid, dict(data), loop))
                else:
                    if uid in running_clients:
                        try:
                            await running_clients[uid].stop()
                        except Exception as _swl: _swallowed(_swl)
                        del running_clients[uid]
                        print(f"[SELF] ⏹ {uid} خاموش شد ({data.get('status', 'inactive')})", flush=True)
                        _t = bg_tasks.pop(uid, None)
                        if _t is not None:
                            try: _t.cancel()
                            except Exception as _swl: _swallowed(_swl)

            global _last_health
            if time.time() - _last_health >= 60:
                _last_health = time.time()
                await check_clients_health()
            # تا ۶۰ ثانیه صبر می‌کنیم، ولی اگه master سیگنال داد (لاگین / روشن / خاموش) فوراً ادامه می‌دیم
            for _ in range(120):
                await asyncio.sleep(0.5)
                if core_wake_stamp() != _stamp: break
        except Exception as e:
            _bug(f"Main Loop Error: {e}")
            await asyncio.sleep(10)

if __name__ == "__main__":
    asyncio.run(main())
