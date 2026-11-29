"""
دستورهای مخصوص ادمین (فقط برای اکانتی که آیدی‌اش همان ADMIN_ID است ثبت می‌شوند؛ برای بقیه اصلاً وجود ندارند).

بخش سلف (Pyrogram) — register_core:
  .کوکی   تست سلامت کوکی یوتیوب و اینستاگرام
  .چنل    ریپلای روی هر پیام (مثلاً توی Saved Messages) → همان پیام با مدیا/کپشن/استایل و ایموجی پریمیوم توی @AtlasSelf ارسال می‌شود
          (ایموجی‌های پریمیوم موقع کپی با آیدی‌شان جایگزین می‌شوند و موقع ارسال دوباره به ایموجی پریمیوم تبدیل می‌شوند)
  .گروه   مثل بالا، توی @AtlasSelfGap
  .ربات   مثل بالا، ولی به‌صورت «via @ربات‌اینلاین» توسط خود اکانت توی چت @AtlasSelfBot ارسال می‌شود
          (چون ربات به ربات نمی‌تواند پیام بدهد)
  .ادمین  یک پیام + دکمه‌ی «باز کردن مینی اپ ادمین» می‌فرستد؛ لینک از متغیر محیطی ADMIN_MINIAPP_URL خوانده می‌شود
          (لینک مستقیم مینی اپ در BotFather مثل https://t.me/ربات/اسم؛ بدون https:// هم قبول می‌شود)

بخش ربات اینلاین (aiogram) — register_panel / handle_inline:
  سلف پیام را (همراه مدیا) برای ربات اینلاین می‌فرستد و entityهای ایموجی پریمیوم (با آیدی هر ایموجی) را داخل یک فایل کوچک
  در پوشه‌ی ipc_queue (مشترک بین سلف و ربات) می‌گذارد. ربات اینلاین (که ادمین چنل/گروه است) پیام را با همان آیدی ایموجی‌ها
  می‌سازد و می‌فرستد. برای .ربات هم ربات نتیجه‌ی اینلاین را می‌سازد و سلف آن را با اکانت خودش می‌فرستد.
"""
import asyncio
import json
import os
import re
import time

IPC_DIR = "ipc_queue"
JOB_PREFIX = "apost_"

# مقصدها (قابل‌تغییر)
TARGETS = {
    "channel": "@AtlasSelf",
    "group": "@AtlasSelfGap",
    "bot": "@AtlasSelfBot",
}
# نام دستور → نوع مقصد
POST_COMMANDS = {"چنل": "channel", "گروه": "group", "ربات": "bot"}

# یوزرنیم «مستر بات» را خود مستر بات موقع روشن‌شدن توی این فایل می‌نویسد (سلف و ربات‌ها پوشه‌ی مشترک دارند)
MASTER_USERNAME_FILE = os.path.join(IPC_DIR, "master_bot_username.txt")


def admin_miniapp_link():
    """لینک مینی اپ ادمین (متغیر محیطی ADMIN_MINIAPP_URL) نرمال‌شده؛ تنظیم نشده = رشته‌ی خالی."""
    try:
        import env_config as _env
        v = _env.get("ADMIN_MINIAPP_URL", "") or ""
    except Exception:
        v = os.environ.get("ADMIN_MINIAPP_URL", "")
    v = v.strip().strip("<>\"'")
    if v.startswith("@"):
        v = "https://t.me/" + v[1:]
    elif re.match(r"^(www\.)?(t|telegram)\.me/", v, re.I):
        v = "https://" + v
    elif v and not re.match(r"^(https?|tg)://", v, re.I):
        v = "https://" + v
    return v


def write_master_username(username):
    try:
        os.makedirs(IPC_DIR, exist_ok=True)
        with open(MASTER_USERNAME_FILE, "w", encoding="utf-8") as f:
            f.write(str(username or "").lstrip("@"))
    except Exception:
        pass


def read_master_username():
    try:
        with open(MASTER_USERNAME_FILE, "r", encoding="utf-8") as f:
            return f.read().strip().lstrip("@") or None
    except Exception:
        return None


# ───────────────────── تبدیل ایموجی پریمیوم ⇄ آیدی ایموجی ─────────────────────
# اکانت سلف پریمیوم ندارد؛ پس موقع کپی پیام، هر ایموجی پریمیوم با «آیدی»اش جایگزین می‌شود:
#     {pe:<آیدی>:<ایموجی ساده>}      مثل   {pe:5368324170671202286:😀}
# و موقع ارسال به چنل/گروه/ربات، دوباره همین الگوها به ایموجی پریمیوم واقعی (custom_emoji) تبدیل می‌شوند.
# (خودت هم می‌توانی دستی همین الگو را بنویسی؛ بخش «:ایموجی ساده» اختیاری است.)
# offset/length همه‌ی entityها بر اساس UTF-16 است، پس موقع جایگزینی باید دوباره محاسبه شوند.
_PE_RE = re.compile(r"\{pe:(\d+)(?::([^{}]*))?\}")
_PE_DEFAULT_FALLBACK = "⭐"


def _u16(s):
    return len(s.encode("utf-16-le")) // 2


def _remap_pos(pos, repls, is_end):
    """جای قدیمی یک offset را بعد از جایگزینی‌ها (old_off, old_len, new_len) به جای جدید می‌برد."""
    delta = 0
    for off, old_len, new_len in repls:
        if off + old_len <= pos:
            delta += new_len - old_len
        elif off < pos:      # وسط یک قطعه‌ی جایگزین‌شده افتاده
            return off + delta + (new_len if is_end else 0)
        else:
            break
    return pos + delta


def _remap_entities(ents, repls, drop_custom):
    out = []
    for d in ents or []:
        if drop_custom and d.get("type") == "custom_emoji":
            continue
        o = d["offset"]
        no = _remap_pos(o, repls, False)
        ne = _remap_pos(o + d["length"], repls, True)
        if ne <= no:
            continue
        nd = dict(d)
        nd["offset"], nd["length"] = no, ne - no
        out.append(nd)
    return out


def encode_premium_emoji(text, ents):
    """(متن، entityها) → متنی که ایموجی‌های پریمیومش با {pe:آیدی:ایموجی} عوض شده + entityهای باقی‌مانده."""
    customs = sorted((d for d in ents or [] if d.get("type") == "custom_emoji" and d.get("custom_emoji_id")),
                     key=lambda d: d["offset"])
    if not customs:
        return text, list(ents or [])
    raw = (text or "").encode("utf-16-le")
    parts, repls, last = [], [], 0
    for d in customs:
        o, l = d["offset"], d["length"]
        if o < last:
            continue
        parts.append(raw[last * 2:o * 2].decode("utf-16-le", "ignore"))
        fb = raw[o * 2:(o + l) * 2].decode("utf-16-le", "ignore").replace("{", "").replace("}", "").replace(":", "")
        marker = "{pe:%s:%s}" % (d["custom_emoji_id"], fb)
        parts.append(marker)
        repls.append((o, l, _u16(marker)))
        last = o + l
    parts.append(raw[last * 2:].decode("utf-16-le", "ignore"))
    return "".join(parts), _remap_entities(ents, repls, drop_custom=True)


def decode_premium_emoji(text, ents):
    """عکس encode: هر {pe:آیدی:ایموجی} → یک entity از نوع custom_emoji روی همان ایموجی ساده."""
    text = text or ""
    if "{pe:" not in text:
        return text, list(ents or [])
    out, repls, new_ents = [], [], []
    last, old16, new16 = 0, 0, 0
    for m in _PE_RE.finditer(text):
        before = text[last:m.start()]
        old16 += _u16(before)
        new16 += _u16(before)
        m16 = _u16(m.group(0))
        fb = m.group(2) or _PE_DEFAULT_FALLBACK
        fb16 = _u16(fb)
        out += [before, fb]
        repls.append((old16, m16, fb16))
        new_ents.append({"type": "custom_emoji", "offset": new16, "length": fb16, "custom_emoji_id": m.group(1)})
        old16 += m16
        new16 += fb16
        last = m.end()
    out.append(text[last:])
    merged = _remap_entities(ents, repls, drop_custom=False) + new_ents
    merged.sort(key=lambda d: (d["offset"], -d["length"]))
    return "".join(out), merged


# فهرست دستورهایی که این فایل ثبت می‌کند (core_bot برای کنار گذاشتن‌شان از هندلر عمومی متن استفاده می‌کند)
ADMIN_COMMAND_NAMES = ["کوکی", *POST_COMMANDS.keys()]


# ───────────────────────── ابزارهای مشترک (فایل کار) ─────────────────────────
def _job_path(token):
    return os.path.join(IPC_DIR, f"{JOB_PREFIX}{token}.json")


def _job_write(token, job):
    os.makedirs(IPC_DIR, exist_ok=True)
    p = _job_path(token)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def _job_read(token):
    try:
        with open(_job_path(token), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _job_remove(token):
    try: os.remove(_job_path(token))
    except Exception: pass


def _cleanup_old_jobs(max_age=3600):
    try:
        now = time.time()
        for fn in os.listdir(IPC_DIR):
            if fn.startswith(JOB_PREFIX):
                fp = os.path.join(IPC_DIR, fn)
                if now - os.path.getmtime(fp) > max_age:
                    try: os.remove(fp)
                    except Exception: pass
    except Exception:
        pass


# ═════════════════════════════ بخش سلف (Pyrogram) ═════════════════════════════
def register_core(app, uid, *, admin_id, helper_username, safe_edit, cookie_checks, bug, swallowed):
    """فقط وقتی uid همان ادمین باشد هندلرها ثبت می‌شوند."""
    from pyrogram import filters

    if not admin_id or str(uid) != str(admin_id):
        return

    # ───────── .کوکی ─────────
    @app.on_message(filters.me & filters.command("کوکی", prefixes="."))
    async def yt_cookie_test_cmd(client, message):
        yt_check, ig_check = cookie_checks
        await safe_edit(message, "⏳ در حال تست کوکی یوتیوب و اینستاگرام (حدود ۱۵ تا ۴۰ ثانیه)...")

        async def _run(fn, label):
            try: return await asyncio.to_thread(fn)
            except Exception as e:
                bug(f"[DL] تست کوکی {label}")
                return f"❌ تست انجام نشد: {str(e)[:150]}"

        yt_report, ig_report = await asyncio.gather(_run(yt_check, "یوتیوب"), _run(ig_check, "اینستاگرام"))
        await safe_edit(message, "🍪 **نتیجه‌ی تست کوکی‌ها**\n\n"
                                 "▶️ **یوتیوب**\n" + yt_report + "\n\n"
                                 "📸 **اینستاگرام**\n" + ig_report)

    # ───────── .چنل / .گروه / .ربات ─────────
    def _ents_to_dicts(ents):
        out = []
        for e in ents or []:
            t = getattr(getattr(e, "type", None), "name", None)
            if not t: continue
            d = {"type": t.lower(), "offset": e.offset, "length": e.length}
            if t == "CUSTOM_EMOJI": d["custom_emoji_id"] = str(e.custom_emoji_id)
            elif t == "TEXT_LINK": d["url"] = e.url
            elif t == "PRE": d["language"] = getattr(e, "language", None) or None
            out.append(d)
        return out

    async def _wait_status(token, want, timeout=25):
        end = time.time() + timeout
        while time.time() < end:
            j = _job_read(token)
            if j and j.get("status") in want:
                return j
            await asyncio.sleep(0.3)
        return _job_read(token)

    async def _post_cmd(client, message, kind):
        src = message.reply_to_message
        if not src:
            return await safe_edit(message, f"❌ روی پیامی که می‌خوای بفرستی ریپلای کن و `.{[k for k, v in POST_COMMANDS.items() if v == kind][0]}` بزن.", brand=False)
        if getattr(src, "video_note", None) and kind == "bot":
            return await safe_edit(message, "❌ ویدیو مسیج به‌صورت اینلاین قابل ارسال نیست.", brand=False)

        text = src.text or src.caption or ""
        ents = src.entities if src.text else src.caption_entities
        # اکانت پریمیوم ندارد: ایموجی‌های پریمیوم پیام با آیدی‌شان جایگزین می‌شوند؛ ربات موقع ارسال دوباره تبدیل‌شان می‌کند
        text, ents_d = encode_premium_emoji(text, _ents_to_dicts(ents))
        token = os.urandom(6).hex()
        _cleanup_old_jobs()
        _job_write(token, {
            "kind": kind, "target": TARGETS[kind], "text": text, "ents": ents_d,
            "status": "pending", "ts": time.time(),
        })
        await safe_edit(message, "⏳ در حال ارسال...", brand=False)
        try:
            # ۱) کپی پیام (مدیا + کپشن) برای ربات اینلاین؛ ۲) دستور کنترلی به‌صورت ریپلای روی آن
            # .چنل و .گروه از طریق «مستر بات» ارسال می‌شوند؛ .ربات (اینلاین) همچنان با ربات اینلاین
            sender_bot = helper_username
            if kind in ("channel", "group"):
                sender_bot = read_master_username() or helper_username
            copied = await client.copy_message(sender_bot, src.chat.id, src.id)
            await client.send_message(sender_bot, f"/apost {token}", reply_to_message_id=copied.id)
            if kind in ("channel", "group"):
                j = await _wait_status(token, ("ok", "error"))
                if j and j.get("status") == "ok":
                    await safe_edit(message, f"✅ توی {TARGETS[kind]} ارسال شد.", brand=False)
                else:
                    err = (j or {}).get("error") or "ربات اینلاین جواب نداد (مطمئن شو ادمین مقصد هست و /start شده)."
                    await safe_edit(message, f"❌ ارسال نشد: {err}", brand=False)
                    return
            else:
                j = await _wait_status(token, ("ready", "error"))
                if not j or j.get("status") != "ready":
                    err = (j or {}).get("error") or "ربات اینلاین جواب نداد."
                    return await safe_edit(message, f"❌ ارسال نشد: {err}", brand=False)
                results = await client.get_inline_bot_results(helper_username, f"apost|{token}")
                if not results or not results.results:
                    return await safe_edit(message, "❌ ربات اینلاین نتیجه‌ای نساخت.", brand=False)
                await client.send_inline_bot_result(TARGETS["bot"].lstrip("@"), results.query_id, results.results[0].id)
                await safe_edit(message, f"✅ توی {TARGETS['bot']} ارسال شد.", brand=False)
        except Exception as e:
            bug(f"[APOST] {kind}: {e!r}")
            return await safe_edit(message, f"❌ ارسال ناموفق: {str(e)[:150]}", brand=False)
        finally:
            _job_remove(token)
        await asyncio.sleep(2)
        try: await message.delete()
        except Exception as _swl: swallowed(_swl)

    # ───────── .ادمین ─────────
    @app.on_message(filters.me & filters.command("ادمین", prefixes="."))
    async def admin_miniapp_cmd(client, message):
        """پیام + دکمه‌ی مینی اپ ادمین را از طریق ربات اینلاین توی همین چت می‌فرستد."""
        if not admin_miniapp_link():
            return await safe_edit(message, "⚠️ لینک مینی اپ ادمین تنظیم نشده.\nمتغیر محیطی `ADMIN_MINIAPP_URL` را مقدار بده و دوباره امتحان کن.", brand=False)
        try:
            results = await client.get_inline_bot_results(helper_username, "adminapp")
            if not results or not results.results:
                return await safe_edit(message, "❌ ربات اینلاین نتیجه‌ای نساخت (از ربات پنل /start زده شده؟).", brand=False)
            await client.send_inline_bot_result(message.chat.id, results.query_id, results.results[0].id)
            try: await message.delete()
            except Exception as _swl: swallowed(_swl)
        except Exception as e:
            bug(f"[ADMIN-MINIAPP] {e!r}")
            await safe_edit(message, f"❌ ارسال ناموفق: {str(e)[:150]}", brand=False)

    for _name, _kind in POST_COMMANDS.items():
        def _mk(kind):
            async def _h(client, message): return await _post_cmd(client, message, kind)
            return _h
        app.on_message(filters.me & filters.command(_name, prefixes="."))(_mk(_kind))


# ═════════════════════════ بخش ربات اینلاین (aiogram) ═════════════════════════
def _aio_entities(ents):
    from aiogram.types import MessageEntity
    out = []
    for d in ents or []:
        try:
            out.append(MessageEntity(type=d["type"], offset=d["offset"], length=d["length"],
                                     custom_emoji_id=d.get("custom_emoji_id"), url=d.get("url"), language=d.get("language")))
        except Exception:
            continue
    return out


def _job_text_ents(job):
    """متن و entityهای نهایی کار؛ الگوهای {pe:آیدی:ایموجی} اینجا به ایموجی پریمیوم واقعی تبدیل می‌شوند."""
    text, ents = decode_premium_emoji(job.get("text") or "", job.get("ents"))
    return text, _aio_entities(ents)


def _media_of(m):
    """(نوع, file_id) مدیای پیام یا (None, None)"""
    if m.animation: return "animation", m.animation.file_id
    if m.photo: return "photo", m.photo[-1].file_id
    if m.video: return "video", m.video.file_id
    if m.document: return "document", m.document.file_id
    if m.audio: return "audio", m.audio.file_id
    if m.voice: return "voice", m.voice.file_id
    if m.sticker: return "sticker", m.sticker.file_id
    if m.video_note: return "video_note", m.video_note.file_id
    return None, None


def _make_apost_handler(bot, admin_id, bug):
    from aiogram.filters import CommandObject
    from aiogram.types import Message

    async def apost_cmd(message: Message, command: CommandObject):
        if not message.from_user or str(message.from_user.id) != str(admin_id):
            return
        token = (command.args or "").strip()
        job = _job_read(token)
        src = message.reply_to_message
        if not job or not src:
            return
        try:
            mtype, fid = _media_of(src)
            if job["kind"] == "bot":
                job.update({"media_type": mtype, "file_id": fid, "status": "ready"})
                _job_write(token, job)
            else:
                jtext, ents = _job_text_ents(job)
                if mtype:
                    await bot.copy_message(job["target"], src.chat.id, src.message_id,
                                           caption=jtext or None, caption_entities=ents or None, parse_mode=None)
                else:
                    await bot.send_message(job["target"], jtext, entities=ents or None, parse_mode=None)
                job["status"] = "ok"
                _job_write(token, job)
        except Exception as e:
            bug(f"[APOST] {e!r}")
            job["status"] = "error"
            job["error"] = str(e)[:150]
            _job_write(token, job)
        finally:
            for mid in (message.message_id, src.message_id):
                try: await bot.delete_message(message.chat.id, mid)
                except Exception: pass

    return apost_cmd


def register_master(dp, bot, admin_id, bug=print):
    """ثبت مستقیم روی dp مستر بات (باید قبل از هندلر عمومی پیام ثبت شود)؛ ارسال پیام ادمین به چنل/گروه با ایموجی پریمیوم."""
    from aiogram.filters import Command
    dp.message.register(_make_apost_handler(bot, admin_id, bug), Command("apost"))


def register_panel(dp, bot, admin_id, bug=print):
    """هندلر پیام /apost <token> (فقط از ادمین)"""
    from aiogram import Router
    from aiogram.filters import Command, CommandObject
    from aiogram.types import Message

    router = Router()

    router.message.register(_make_apost_handler(bot, admin_id, bug), Command("apost"))

    dp.include_router(router)


async def handle_inline(inline_query, admin_id):
    """جواب کوئری اینلاین apost|<token> و adminapp (فقط ادمین). True یعنی کوئری مال این ماژول بود."""
    from aiogram.types import (
        InlineQueryResultArticle, InputTextMessageContent, InlineQueryResultCachedPhoto, InlineQueryResultCachedVideo,
        InlineQueryResultCachedMpeg4Gif, InlineQueryResultCachedDocument, InlineQueryResultCachedAudio,
        InlineQueryResultCachedVoice, InlineQueryResultCachedSticker,
    )
    q = inline_query.query or ""
    if q.strip().lower() == "adminapp":
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        link = admin_miniapp_link()
        if str(inline_query.from_user.id) != str(admin_id) or not link:
            await inline_query.answer([], cache_time=0, is_personal=True)
            return True
        btn = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🛠 باز کردن مینی اپ ادمین", url=link)]])
        try:
            await inline_query.answer([InlineQueryResultArticle(
                id="adminapp", title="مینی اپ ادمین",
                input_message_content=InputTextMessageContent(message_text="🛠 <b>مینی اپ ادمین</b>\n\nبرای ورود روی دکمه‌ی زیر بزن.", parse_mode="HTML"),
                reply_markup=btn)], cache_time=0, is_personal=True)
        except Exception:
            await inline_query.answer([], cache_time=0, is_personal=True)
        return True
    if not q.startswith("apost|"):
        return False
    if str(inline_query.from_user.id) != str(admin_id):
        await inline_query.answer([], cache_time=0, is_personal=True)
        return True
    job = _job_read(q.split("|", 1)[1].strip())
    if not job or job.get("kind") != "bot" or job.get("status") != "ready":
        await inline_query.answer([], cache_time=0, is_personal=True)
        return True
    text, ents = _job_text_ents(job)
    mt, fid, rid = job.get("media_type"), job.get("file_id"), "apost"
    cap = dict(caption=text or None, caption_entities=ents or None, parse_mode=None)
    if mt == "photo": r = InlineQueryResultCachedPhoto(id=rid, photo_file_id=fid, **cap)
    elif mt == "video": r = InlineQueryResultCachedVideo(id=rid, video_file_id=fid, title="video", **cap)
    elif mt == "animation": r = InlineQueryResultCachedMpeg4Gif(id=rid, mpeg4_file_id=fid, **cap)
    elif mt == "document": r = InlineQueryResultCachedDocument(id=rid, document_file_id=fid, title="file", **cap)
    elif mt == "audio": r = InlineQueryResultCachedAudio(id=rid, audio_file_id=fid, **cap)
    elif mt == "voice": r = InlineQueryResultCachedVoice(id=rid, voice_file_id=fid, title="voice", **cap)
    elif mt == "sticker": r = InlineQueryResultCachedSticker(id=rid, sticker_file_id=fid)
    else:
        r = InlineQueryResultArticle(id=rid, title="پیام",
                                     input_message_content=InputTextMessageContent(message_text=text or "⠀", entities=ents or None, parse_mode=None))
    await inline_query.answer([r], cache_time=0, is_personal=True)
    return True
