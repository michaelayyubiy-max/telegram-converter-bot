import os
import uuid
import html
import asyncio
from pathlib import Path
from aiogram import Router, F
from aiogram.enums import ParseMode
from aiogram.types import Message, FSInputFile
from config import MAX_DOWNLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_BYTES
from utils.helpers import format_size, detect_file_category, is_url_text, extract_first_url, get_temp_dir
from utils.keyboards import (
    get_conversion_keyboard, get_quick_video_keyboard, get_quick_photo_keyboard,
    get_batch_collecting_keyboard, get_batch_keyboard
)
from utils.task_store import task_store
from converters.media_downloader import get_url_metadata, download_media_package, is_direct_file_url

router = Router()

# Buffer for Telegram media groups (albums): {(user_id, media_group_id): {"items": [...], "task": asyncio.Task, "message": Message}}
_media_group_buffer = {}

def detect_batch_type(items: list) -> str:
    cats = {it.get("category", "unknown") for it in items}
    if len(cats) == 1:
        only = next(iter(cats))
        if only in ("image", "pdf", "docx", "audio", "video", "text"):
            return only
    if cats and cats.issubset({"image", "pdf", "docx", "text"}):
        return "doc_mix"
    return "mixed"

def format_batch_summary(items: list, batch_type: str) -> str:
    count = len(items)
    total_size = sum(it.get("file_size", 0) for it in items)
    type_labels = {
        "image": f"🖼 <b>{count} ta rasm qabul qilindi!</b>",
        "pdf": f"📕 <b>{count} ta PDF fayl qabul qilindi!</b>",
        "docx": f"📝 <b>{count} ta Word fayl qabul qilindi!</b>",
        "audio": f"🎵 <b>{count} ta audio fayl qabul qilindi!</b>",
        "video": f"🎬 <b>{count} ta video fayl qabul qilindi!</b>",
        "text": f"📝 <b>{count} ta matn qabul qilindi!</b>",
        "mixed": f"📚 <b>{count} ta fayl qabul qilindi!</b>",
    }
    header = type_labels.get(batch_type, type_labels["mixed"])
    return (
        f"{header}\n\n"
        f"📊 <b>Umumiy hajmi:</b> <b>{html.escape(format_size(total_size))}</b>\n\n"
        f"👇 <i>Hammasini bitta faylga birlashtirasizmi yoki har birini alohida aylantirasizmi? Tanlang:</i>"
    )

async def _process_collected_items(message: Message, user_id: int, items: list, single_reply_fn=None):
    active_batch_id = task_store.get_active_batch(user_id)
    if active_batch_id:
        batch = task_store.get_task(active_batch_id)
        if batch:
            batch["items"].extend(items)
            batch["batch_type"] = detect_batch_type(batch["items"])
            count = len(batch["items"])
            kb = get_batch_collecting_keyboard(active_batch_id, count)
            await message.reply(
                f"✅ <b>{len(items)} ta fayl qo'shildi!</b> Jami: <b>{count} ta fayl</b>\n\n"
                f"Yana fayl yuborishingiz yoki <b>«✅ Tayyor»</b> tugmasini bosishingiz mumkin.",
                reply_markup=kb,
                parse_mode=ParseMode.HTML
            )
            return

    if len(items) == 1 and single_reply_fn is not None:
        await single_reply_fn(items[0])
        return

    batch_id = uuid.uuid4().hex[:8]
    batch_type = detect_batch_type(items)
    task_store.add_task(batch_id, {
        "task_id": batch_id,
        "category": "batch",
        "batch_type": batch_type,
        "items": items,
        "user_id": user_id,
    })
    kb = get_batch_keyboard(batch_id, batch_type, len(items))
    await message.reply(
        format_batch_summary(items, batch_type),
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )

async def _flush_media_group(key: tuple):
    await asyncio.sleep(1.2)
    entry = _media_group_buffer.pop(key, None)
    if not entry:
        return
    items = entry["items"]
    message = entry["message"]
    user_id = key[0]
    await _process_collected_items(message, user_id, items, single_reply_fn=entry.get("single_reply_fn"))

async def _handle_incoming_item(message: Message, item: dict, single_reply_fn):
    user_id = message.from_user.id
    if message.media_group_id:
        key = (user_id, message.media_group_id)
        if key not in _media_group_buffer:
            _media_group_buffer[key] = {
                "items": [],
                "message": message,
                "single_reply_fn": single_reply_fn,
                "task": None,
            }
        _media_group_buffer[key]["items"].append(item)
        old_task = _media_group_buffer[key].get("task")
        if old_task and not old_task.done():
            old_task.cancel()
        _media_group_buffer[key]["task"] = asyncio.create_task(_flush_media_group(key))
        return

    await _process_collected_items(message, user_id, [item], single_reply_fn=single_reply_fn)

CATEGORY_TITLES = {
    "pdf": "📕 PDF Hujjati",
    "docx": "📝 Microsoft Word",
    "xlsx": "📑 Excel Jadvali",
    "csv": "📊 CSV Jadvali",
    "pptx": "📽 PowerPoint Taqdimoti",
    "image": "🖼 Rasm",
    "video": "🎬 Video",
    "video_note": "⚪ Dumaloq Video (Note)",
    "audio": "🎵 Audio / Musiqa",
    "voice": "🎙 Ovozli Xabar",
    "archive": "📦 Arxiv (ZIP/TAR)",
    "json": "💻 JSON Fayli",
    "yaml": "💻 YAML Fayli",
    "xml": "💻 XML Fayli",
    "text": "📄 Matn / Ma'lumot",
    "url": "🌐 Ijtimoiy tarmoq / Havola",
    "unknown": "📁 Noma'lum Fayl"
}

# 1. Handle Document
@router.message(F.document)
async def handle_document(message: Message):
    doc = message.document
    if doc.file_size and doc.file_size > MAX_DOWNLOAD_SIZE_BYTES:
        await message.reply(
            f"⚠️ <b>Fayl hajmi juda katta!</b>\n\n"
            f"Telegram botlari cheklovi sababli 20 MB dan katta fayllarni yuklab bo'lmaydi.\n"
            f"Sizning faylingiz hajmi: <b>{html.escape(format_size(doc.file_size))}</b>\n\n"
            f"Iltimos, 20 MB dan kichik fayl yuboring.",
            parse_mode=ParseMode.HTML
        )
        return

    cat = detect_file_category(doc.file_name or "file.bin", doc.mime_type or "")
    task_id = uuid.uuid4().hex[:8]
    file_name = doc.file_name or "fayl.bin"
    item = {
        "task_id": task_id,
        "file_id": doc.file_id,
        "file_name": file_name,
        "file_size": doc.file_size or 0,
        "category": cat,
        "mime_type": doc.mime_type,
        "user_id": message.from_user.id
    }

    async def reply_single(it):
        task_store.add_task(it["task_id"], it)
        cat_name = CATEGORY_TITLES.get(it["category"], "📁 Fayl")
        kb = get_conversion_keyboard(it["category"], it["task_id"], original_ext=it["file_name"])
        await message.reply(
            f"📁 <b>Fayl qabul qilindi!</b>\n\n"
            f"📄 <b>Nomi:</b> <code>{html.escape(it['file_name'])}</code>\n"
            f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(it['file_size']))}</b>\n"
            f"📂 <b>Turi:</b> {html.escape(cat_name)}\n\n"
            f"👇 <i>Qaysi formatga aylantirmoqchisiz? Quyidagi variantlardan birini tanlang:</i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    await _handle_incoming_item(message, item, reply_single)

# 2. Handle Photo
@router.message(F.photo)
async def handle_photo(message: Message):
    photo = message.photo[-1] # Highest resolution
    if photo.file_size and photo.file_size > MAX_DOWNLOAD_SIZE_BYTES:
        await message.reply("⚠️ Rasm hajmi 20 MB dan katta!")
        return

    task_id = uuid.uuid4().hex[:8]
    item = {
        "task_id": task_id,
        "file_id": photo.file_id,
        "file_name": f"image_{task_id}.jpg",
        "file_size": photo.file_size or 0,
        "category": "image",
        "user_id": message.from_user.id
    }

    async def reply_single(it):
        task_store.add_task(it["task_id"], it)
        kb = get_conversion_keyboard("image", it["task_id"], original_ext="jpg")
        await message.reply(
            f"🖼 <b>Rasm qabul qilindi!</b>\n\n"
            f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(it['file_size']))}</b>\n"
            f"📐 <b>O'lchami:</b> <code>{photo.width}x{photo.height}</code> px\n\n"
            f"👇 <i>Qaysi formatga aylantirmoqchisiz? Tanlang:</i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    await _handle_incoming_item(message, item, reply_single)

# 3. Handle Video
@router.message(F.video)
async def handle_video(message: Message):
    video = message.video
    if video.file_size and video.file_size > MAX_DOWNLOAD_SIZE_BYTES:
        await message.reply(
            f"⚠️ <b>Video hajmi juda katta!</b> (<code>{html.escape(format_size(video.file_size))}</code>)\n"
            f"Telegram botlari uchun 20 MB cheklovi mavjud.",
            parse_mode=ParseMode.HTML
        )
        return

    task_id = uuid.uuid4().hex[:8]
    file_name = video.file_name or f"video_{task_id}.mp4"
    item = {
        "task_id": task_id,
        "file_id": video.file_id,
        "file_name": file_name,
        "file_size": video.file_size or 0,
        "category": "video",
        "duration": video.duration,
        "user_id": message.from_user.id
    }

    async def reply_single(it):
        task_store.add_task(it["task_id"], it)
        kb = get_conversion_keyboard("video", it["task_id"], original_ext="mp4")
        await message.reply(
            f"🎬 <b>Video qabul qilindi!</b>\n\n"
            f"📄 <b>Nomi:</b> <code>{html.escape(it['file_name'])}</code>\n"
            f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(it['file_size']))}</b>\n"
            f"⏱ <b>Davomiyligi:</b> <code>{video.duration}</code> soniya\n\n"
            f"👇 <i>Qaysi formatga aylantirmoqchisiz? Tanlang:</i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    await _handle_incoming_item(message, item, reply_single)

# 4. Handle Video Note (Circle video)
@router.message(F.video_note)
async def handle_video_note(message: Message):
    vn = message.video_note
    task_id = uuid.uuid4().hex[:8]
    task_store.add_task(task_id, {
        "task_id": task_id,
        "file_id": vn.file_id,
        "file_name": f"round_video_{task_id}.mp4",
        "file_size": vn.file_size or 0,
        "category": "video_note",
        "duration": vn.duration,
        "user_id": message.from_user.id
    })

    kb = get_conversion_keyboard("video_note", task_id, original_ext="mp4")
    await message.reply(
        f"⚪ <b>Dumaloq video qabul qilindi!</b>\n\n"
        f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(vn.file_size or 0))}</b>\n"
        f"⏱ <b>Davomiyligi:</b> <code>{vn.duration}</code> soniya\n\n"
        f"👇 <i>Quyidagi variantlardan birini tanlang:</i>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )

# 5. Handle Audio
@router.message(F.audio)
async def handle_audio(message: Message):
    audio = message.audio
    if audio.file_size and audio.file_size > MAX_DOWNLOAD_SIZE_BYTES:
        await message.reply(
            f"⚠️ Audio hajmi 20 MB dan katta (<code>{html.escape(format_size(audio.file_size))}</code>)!",
            parse_mode=ParseMode.HTML
        )
        return

    task_id = uuid.uuid4().hex[:8]
    file_name = audio.file_name or f"audio_{task_id}.mp3"
    item = {
        "task_id": task_id,
        "file_id": audio.file_id,
        "file_name": file_name,
        "file_size": audio.file_size or 0,
        "category": "audio",
        "duration": audio.duration,
        "performer": audio.performer,
        "title": audio.title,
        "user_id": message.from_user.id
    }

    async def reply_single(it):
        task_store.add_task(it["task_id"], it)
        kb = get_conversion_keyboard("audio", it["task_id"], original_ext="mp3")
        title_text = f"{audio.performer} - {audio.title}" if audio.performer and audio.title else it["file_name"]
        await message.reply(
            f"🎵 <b>Audio qabul qilindi!</b>\n\n"
            f"🎶 <b>Nomi:</b> <code>{html.escape(title_text)}</code>\n"
            f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(it['file_size']))}</b>\n"
            f"⏱ <b>Davomiyligi:</b> <code>{audio.duration}</code> soniya\n\n"
            f"👇 <i>Qaysi formatga aylantirmoqchisiz? Tanlang:</i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    await _handle_incoming_item(message, item, reply_single)

# 6. Handle Voice Note
@router.message(F.voice)
async def handle_voice(message: Message):
    voice = message.voice
    task_id = uuid.uuid4().hex[:8]
    task_store.add_task(task_id, {
        "task_id": task_id,
        "file_id": voice.file_id,
        "file_name": f"voice_{task_id}.ogg",
        "file_size": voice.file_size or 0,
        "category": "voice",
        "duration": voice.duration,
        "user_id": message.from_user.id
    })

    kb = get_conversion_keyboard("voice", task_id, original_ext="ogg")
    await message.reply(
        f"🎙 <b>Ovozli xabar qabul qilindi!</b>\n\n"
        f"📊 <b>Hajmi:</b> <b>{html.escape(format_size(voice.file_size or 0))}</b>\n"
        f"⏱ <b>Davomiyligi:</b> <code>{voice.duration}</code> soniya\n\n"
        f"👇 <i>Qaysi formatga o'tkazmoqchisiz? Tanlang:</i>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )

# 7. Handle Sticker
@router.message(F.sticker)
async def handle_sticker(message: Message):
    sticker = message.sticker
    if sticker.is_animated or sticker.is_video:
        ext = "webm" if sticker.is_video else "tgs"
    else:
        ext = "webp"

    task_id = uuid.uuid4().hex[:8]
    task_store.add_task(task_id, {
        "task_id": task_id,
        "file_id": sticker.file_id,
        "file_name": f"sticker_{task_id}.{ext}",
        "file_size": sticker.file_size or 0,
        "category": "image",
        "is_sticker": True,
        "user_id": message.from_user.id
    })

    kb = get_conversion_keyboard("image", task_id, original_ext=ext)
    await message.reply(
        f"🎭 <b>Stiker qabul qilindi!</b>\n\n"
        f"Emoji: {html.escape(sticker.emoji or '⭐️')}\n"
        f"Hajmi: <b>{html.escape(format_size(sticker.file_size or 0))}</b>\n\n"
        f"👇 <i>Qaysi formatga aylantirmoqchisiz? Tanlang:</i>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )

# 8. Handle Raw Text or URL (non-command)
@router.message(F.text & ~F.text.startswith("/"))
async def handle_text(message: Message):
    if message.text in ["ℹ️ Bot haqida", "📋 Qo'llab-quvvatlanadigan formatlar", "💡 Yordam", "⚡ Tezkor QR-kod"]:
        return

    text = message.text.strip()
    if not text:
        return

    # Check if message contains a social media or web URL
    if is_url_text(text):
        url = extract_first_url(text)
        is_direct, direct_ext = is_direct_file_url(url)
        
        # If it is a direct document file (pdf, docx, xlsx, etc.), show conversion keyboard
        if is_direct and direct_ext not in ["mp4", "mov", "mkv", "avi", "webm", "jpg", "jpeg", "png", "webp"]:
            wait_msg = await message.reply("🔍 <b>Havola tekshirilmoqda...</b>", parse_mode=ParseMode.HTML)
            try:
                meta = await asyncio.to_thread(get_url_metadata, url)
                task_id = uuid.uuid4().hex[:8]
                task_store.add_task(task_id, {
                    "task_id": task_id,
                    "url": url,
                    "platform": meta["platform"],
                    "icon": meta["icon"],
                    "title": meta["title"],
                    "is_direct_file": True,
                    "direct_ext": direct_ext,
                    "category": "url",
                    "user_id": message.from_user.id
                })
                kb = get_conversion_keyboard("url", task_id)
                await wait_msg.edit_text(
                    f"{meta['icon']} <b>Fayl havolasi qabul qilindi!</b>\n\n"
                    f"📄 <b>Nomi:</b> <code>{html.escape(meta['title'])}</code>\n\n"
                    f"👇 <i>Qaysi formatga aylantirmoqchisiz? Quyidagi variantlardan birini tanlang:</i>",
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                await wait_msg.edit_text(
                    f"⚠️ <b>Havolani tekshirishda xatolik:</b>\n<code>{html.escape(str(e)[:150])}</code>",
                    parse_mode=ParseMode.HTML
                )
            return

        # Direct media download (YouTube, TikTok, Instagram, Pinterest, Twitter, Facebook, etc.)
        wait_msg = await message.reply("⏳ <b>Yuklab olinmoqda...</b>\n<i>Iltimos, biroz kuting...</i>", parse_mode=ParseMode.HTML)
        out_dir = str(get_temp_dir("media_pkg"))
        try:
            pkg = await asyncio.to_thread(download_media_package, url, out_dir)
            media_type = pkg.get("media_type", "video")
            primary_file = pkg.get("primary_file")

            if not primary_file or not os.path.exists(primary_file):
                raise RuntimeError("Fayl yuklab olinmadi yoki havola mavjud emas.")

            # 1. VIDEO HANDLING
            if media_type == "video":
                task_id = uuid.uuid4().hex[:8]
                file_size = os.path.getsize(primary_file)
                task_store.add_task(task_id, {
                    "task_id": task_id,
                    "local_path": primary_file,
                    "file_name": os.path.basename(primary_file),
                    "file_size": file_size,
                    "category": "video",
                    "user_id": message.from_user.id
                })
                kb = get_quick_video_keyboard(task_id)

                caption_lines = [
                    f"🎬 <b>{html.escape(pkg['title'])}</b>\n",
                    f"{pkg['icon']} <b>Manba:</b> {pkg['platform']}"
                ]
                if pkg.get("author"):
                    caption_lines.append(f"👤 <b>Muallif:</b> {html.escape(str(pkg['author']))}")
                if pkg.get("duration"):
                    m, s = divmod(int(pkg["duration"]), 60)
                    caption_lines.append(f"⏱ <b>Davomiyligi:</b> <code>{m:02d}:{s:02d}</code>")
                caption_lines.append(f"📊 <b>Hajmi:</b> <b>{format_size(file_size)}</b>\n")
                caption_lines.append("⚡ @aylantirpdf_bot")
                video_caption = "\n".join(caption_lines)

                # Send VIDEO first!
                v_file = FSInputFile(primary_file, filename=f"{pkg['clean_stem']}.mp4")
                try:
                    await message.bot.send_video(
                        chat_id=message.chat.id,
                        video=v_file,
                        caption=video_caption,
                        reply_markup=kb,
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    await message.bot.send_video(
                        chat_id=message.chat.id,
                        video=v_file,
                        caption=f"🎬 {pkg['title']}\n{pkg['icon']} Manba: {pkg['platform']}\n\n⚡ @aylantirpdf_bot",
                        reply_markup=kb
                    )

                # Send extra items under video: Audio (MP3)
                if pkg.get("audio_file") and os.path.exists(pkg["audio_file"]):
                    audio_size = os.path.getsize(pkg["audio_file"])
                    if audio_size < MAX_UPLOAD_SIZE_BYTES:
                        a_file = FSInputFile(pkg["audio_file"], filename=f"{pkg['clean_stem']}.mp3")
                        audio_caption = (
                            f"🎵 <b>Musiqasi:</b> <code>{html.escape(pkg.get('audio_title') or pkg['title'])}</code>\n"
                            f"📊 <b>Hajmi:</b> <b>{format_size(audio_size)}</b>\n\n"
                            f"⚡ @aylantirpdf_bot"
                        )
                        try:
                            await message.bot.send_audio(
                                chat_id=message.chat.id,
                                audio=a_file,
                                caption=audio_caption,
                                title=pkg.get("audio_title") or pkg["title"][:50],
                                performer=pkg.get("author") or pkg["platform"],
                                parse_mode=ParseMode.HTML
                            )
                        except Exception:
                            pass

                # Extra photos if carousel/multi-item
                if pkg.get("extra_photos"):
                    for ep in pkg["extra_photos"]:
                        if os.path.exists(ep):
                            try:
                                await message.bot.send_photo(chat_id=message.chat.id, photo=FSInputFile(ep))
                            except Exception:
                                pass

            # 2. PHOTO HANDLING (e.g. Pinterest photo or Instagram single photo)
            elif media_type in ["photo", "album"]:
                task_id = uuid.uuid4().hex[:8]
                file_size = os.path.getsize(primary_file)
                task_store.add_task(task_id, {
                    "task_id": task_id,
                    "local_path": primary_file,
                    "file_name": os.path.basename(primary_file),
                    "file_size": file_size,
                    "category": "image",
                    "user_id": message.from_user.id
                })
                kb = get_quick_photo_keyboard(task_id)

                p_caption = (
                    f"🖼 <b>{html.escape(pkg['title'])}</b>\n\n"
                    f"{pkg['icon']} <b>Manba:</b> {pkg['platform']}\n"
                    f"📊 <b>Hajmi:</b> <b>{format_size(file_size)}</b>\n\n"
                    f"⚡ @aylantirpdf_bot"
                )
                p_file = FSInputFile(primary_file)
                await message.bot.send_photo(
                    chat_id=message.chat.id,
                    photo=p_file,
                    caption=p_caption,
                    reply_markup=kb,
                    parse_mode=ParseMode.HTML
                )

                # Send extra photos if album
                if pkg.get("extra_photos"):
                    for ep in pkg["extra_photos"]:
                        if os.path.exists(ep):
                            try:
                                await message.bot.send_photo(chat_id=message.chat.id, photo=FSInputFile(ep))
                            except Exception:
                                pass

                # Send music/audio if present
                if pkg.get("audio_file") and os.path.exists(pkg["audio_file"]):
                    audio_size = os.path.getsize(pkg["audio_file"])
                    if audio_size < MAX_UPLOAD_SIZE_BYTES:
                        a_file = FSInputFile(pkg["audio_file"], filename=f"{pkg['clean_stem']}.mp3")
                        audio_caption = (
                            f"🎵 <b>Musiqasi:</b> <code>{html.escape(pkg.get('audio_title') or pkg['title'])}</code>\n\n"
                            f"⚡ @aylantirpdf_bot"
                        )
                        try:
                            await message.bot.send_audio(
                                chat_id=message.chat.id,
                                audio=a_file,
                                caption=audio_caption,
                                title=pkg.get("audio_title") or pkg["title"][:50],
                                performer=pkg.get("author") or pkg["platform"],
                                parse_mode=ParseMode.HTML
                            )
                        except Exception:
                            pass

            # 3. DOCUMENT HANDLING
            else:
                doc_file = FSInputFile(primary_file)
                await message.bot.send_document(
                    chat_id=message.chat.id,
                    document=doc_file,
                    caption=f"📁 <b>{html.escape(pkg['title'])}</b>\n\n⚡ @aylantirpdf_bot",
                    parse_mode=ParseMode.HTML
                )

            # Clean up status message
            try:
                await wait_msg.delete()
            except Exception:
                pass

        except Exception as e:
            raw_err = str(e)
            if "private" in raw_err.lower() or "cheklangan" in raw_err.lower() or "removed" in raw_err.lower() or "yopiq" in raw_err.lower():
                err_text = "Ushbu media yopiq (private) profilga tegishli yoki o'chirib tashlangan."
            elif "too large" in raw_err.lower() or "50mb" in raw_err.lower():
                err_text = "Fayl hajmi Telegram Bot API limiti (50MB) dan oshib ketdi."
            else:
                err_text = html.escape(raw_err[:130])

            try:
                await wait_msg.edit_text(
                    f"❌ <b>Xatolik yuz berdi:</b>\n{err_text}\n\n<i>Iltimos, havolani tekshirib qayta yuboring.</i>",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
        return

    # Normal text conversion
    task_id = uuid.uuid4().hex[:8]
    item = {
        "task_id": task_id,
        "raw_text": text,
        "file_name": f"matn_{task_id}.txt",
        "file_size": len(text.encode("utf-8")),
        "category": "text",
        "user_id": message.from_user.id
    }

    async def reply_single(it):
        task_store.add_task(it["task_id"], it)
        kb = get_conversion_keyboard("text", it["task_id"])
        preview = (text[:100] + "...") if len(text) > 100 else text
        await message.reply(
            f"📝 <b>Matn qabul qilindi!</b>\n\n"
            f"💬 <i>«{html.escape(preview)}»</i>\n"
            f"📊 Belgilar soni: <code>{len(text)} ta</code>\n\n"
            f"👇 <i>Qaysi formatga aylantirmoqchisiz? Tanlang:</i>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML
        )

    await _handle_incoming_item(message, item, reply_single)
