"""
دستورهای مخصوص ادمین (فقط برای اکانتی که آیدی‌اش همان ADMIN_ID است ثبت می‌شوند؛ برای بقیه اصلاً وجود ندارند).

بخش سلف (Pyrogram) — register_core:
  .کوکی   تست سلامت کوکی یوتیوب و اینستاگرام
  .چنل    ریپلای روی هر پیام (مثلاً توی Saved Messages) → همان پیام با مدیا/کپشن/استایل و ایموجی پریمیوم توی @AtlasSelf ارسال می‌شود
  .گروه   مثل بالا، توی @AtlasSelfGap
  .ربات   مثل بالا، ولی به‌صورت «via @ربات‌اینلاین» توسط خود اکانت توی چت @AtlasSelfBot ارسال می‌شود
          (چون ربات به ربات نمی‌تواند پیام بدهد)

بخش ربات اینلاین (aiogram) — register_panel / handle_inline:
  سلف پیام را (همراه مدیا) برای ربات اینلاین می‌فرستد و entityهای ایموجی پریمیوم (با آیدی هر ایموجی) را داخل یک فایل کوچک
  در پوشه‌ی ipc_queue (مشترک بین سلف و ربات) می‌گذارد. ربات اینلاین (که ادمین چنل/گروه است) پیام را با همان آیدی ایموجی‌ها
  می‌سازد و می‌فرستد. برای .ربات هم ربات نتیجه‌ی اینلاین را می‌سازد و سلف آن را با اکانت خودش می‌فرستد.
"""
import asyncio
import json
import os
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
        token = os.urandom(6).hex()
        _cleanup_old_jobs()
        _job_write(token, {
            "kind": kind, "target": TARGETS[kind], "text": text, "ents": _ents_to_dicts(ents),
            "status": "pending", "ts": time.time(),
        })
        await safe_edit(message, "⏳ در حال ارسال...", brand=False)
        try:
            # ۱) کپی پیام (مدیا + کپشن) برای ربات اینلاین؛ ۲) دستور کنترلی به‌صورت ریپلای روی آن
            copied = await client.copy_message(helper_username, src.chat.id, src.id)
            await client.send_message(helper_username, f"/apost {token}", reply_to_message_id=copied.id)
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


def register_panel(dp, bot, admin_id, bug=print):
    """هندلر پیام /apost <token> (فقط از ادمین)"""
    from aiogram import Router
    from aiogram.filters import Command, CommandObject
    from aiogram.types import Message

    router = Router()

    @router.message(Command("apost"))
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
                ents = _aio_entities(job["ents"])
                if mtype:
                    await bot.copy_message(job["target"], src.chat.id, src.message_id,
                                           caption=job["text"] or None, caption_entities=ents or None, parse_mode=None)
                else:
                    await bot.send_message(job["target"], job["text"], entities=ents or None, parse_mode=None)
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

    dp.include_router(router)


async def handle_inline(inline_query, admin_id):
    """جواب کوئری اینلاین apost|<token> (فقط ادمین). True یعنی کوئری مال این ماژول بود."""
    from aiogram.types import (
        InlineQueryResultArticle, InputTextMessageContent, InlineQueryResultCachedPhoto, InlineQueryResultCachedVideo,
        InlineQueryResultCachedMpeg4Gif, InlineQueryResultCachedDocument, InlineQueryResultCachedAudio,
        InlineQueryResultCachedVoice, InlineQueryResultCachedSticker,
    )
    q = inline_query.query or ""
    if not q.startswith("apost|"):
        return False
    if str(inline_query.from_user.id) != str(admin_id):
        await inline_query.answer([], cache_time=0, is_personal=True)
        return True
    job = _job_read(q.split("|", 1)[1].strip())
    if not job or job.get("kind") != "bot" or job.get("status") != "ready":
        await inline_query.answer([], cache_time=0, is_personal=True)
        return True
    text, ents = job.get("text") or "", _aio_entities(job.get("ents"))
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
