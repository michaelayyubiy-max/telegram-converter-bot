import os
import html
import asyncio
import traceback
from pathlib import Path
from aiogram import Router, F, Bot
from aiogram.enums import ParseMode
from aiogram.types import CallbackQuery, FSInputFile
from config import TEMP_DIR
from utils.helpers import get_temp_path, get_temp_dir, safe_remove, format_size
from utils.keyboards import get_batch_collecting_keyboard, get_batch_keyboard
from utils.task_store import task_store
from utils.stats import stats_store
from handlers.file_handler import detect_batch_type, format_batch_summary
from converters import (
    pdf_to_docx, pdf_to_images, pdf_to_txt, pdf_to_html, pdf_compress, pdf_to_xlsx,
    docx_to_pdf, docx_to_txt, docx_to_html, docx_to_images, docx_to_speech,
    xlsx_to_pdf, xlsx_to_csv, xlsx_to_json, xlsx_to_html,
    csv_to_xlsx, csv_to_pdf, csv_to_json, csv_to_html,
    pptx_to_pdf, pptx_to_txt, pptx_to_images,
    merge_pdfs,
    convert_image_format, convert_to_telegram_sticker,
    convert_to_grayscale, invert_image_colors, compress_image,
    scan_qr_code, ocr_extract_text,
    images_to_pdf, images_to_docx,
    convert_audio, audio_to_voice_note, change_audio_speed, boost_audio_volume,
    video_to_mp3, video_to_voice, video_to_gif, video_to_round_note,
    compress_video, convert_video_format, mute_video, change_video_speed,
    text_to_pdf, text_to_docx, text_to_speech, text_to_qr,
    html_to_docx, html_to_pdf, html_to_clean_text,
    json_to_csv, json_to_yaml, yaml_to_json,
    extract_archive, create_zip_archive,
    download_social_media
)

router = Router()

@router.callback_query(F.data.startswith("cancel:"))
async def cb_cancel(callback: CallbackQuery):
    task_id = callback.data.split(":")[1]
    if task_store.get_active_batch(callback.from_user.id) == task_id:
        task_store.clear_active_batch(callback.from_user.id)
    task_store.remove_task(task_id)
    try:
        await callback.message.edit_text("❌ <b>Amal bekor qilindi.</b>", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    await callback.answer()

@router.callback_query(F.data.startswith("addmore:"))
async def cb_add_more(callback: CallbackQuery):
    task_id = callback.data.split(":")[1]
    task = task_store.get_task(task_id)
    if not task:
        await callback.answer("⚠️ Ushbu fayl muddati tugagan. Qaytadan yuboring.", show_alert=True)
        return

    if task.get("category") != "batch":
        first_item = dict(task)
        batch_data = {
            "task_id": task_id,
            "category": "batch",
            "batch_type": detect_batch_type([first_item]),
            "items": [first_item],
            "user_id": callback.from_user.id,
        }
        task_store.add_task(task_id, batch_data)
        task = batch_data

    task_store.set_active_batch(callback.from_user.id, task_id)
    count = len(task["items"])
    kb = get_batch_collecting_keyboard(task_id, count)
    await callback.message.edit_text(
        f"➕ <b>Qo'shimcha fayl rejimi yoqildi!</b> (Hozir: <b>{count} ta fayl</b>)\n\n"
        f"Yana rasm, PDF yoki boshqa fayllarni yuboring.\n"
        f"Tugatgach <b>«✅ Tayyor»</b> tugmasini bosing.",
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@router.callback_query(F.data.startswith("bdone:"))
async def cb_batch_done(callback: CallbackQuery):
    batch_id = callback.data.split(":")[1]
    batch = task_store.get_task(batch_id)
    task_store.clear_active_batch(callback.from_user.id)
    if not batch or not batch.get("items"):
        await callback.answer("⚠️ Fayllar muddati tugagan. Qaytadan yuboring.", show_alert=True)
        return

    batch["batch_type"] = detect_batch_type(batch["items"])
    kb = get_batch_keyboard(batch_id, batch["batch_type"], len(batch["items"]))
    await callback.message.edit_text(
        format_batch_summary(batch["items"], batch["batch_type"]),
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

async def _convert_batch_item(in_path: str, item: dict, sub_target: str, work_dir: Path) -> tuple:
    """Converts a single item inside a batch. Returns (out_path, display_name, send_type)."""
    cat = item.get("category", "")
    file_name = item.get("file_name", "file")
    base_stem = Path(file_name).stem

    if cat == "image":
        if sub_target in ("png", "jpg", "webp", "pdf"):
            out_path = str(work_dir / f"{base_stem}.{sub_target}")
            await asyncio.to_thread(convert_image_format, in_path, out_path, sub_target)
            send_type = "photo" if sub_target in ("png", "jpg") else "document"
            return out_path, f"{base_stem}.{sub_target}", send_type
        if sub_target == "sticker":
            out_path = str(work_dir / f"{base_stem}_stiker.webp")
            await asyncio.to_thread(convert_to_telegram_sticker, in_path, out_path)
            return out_path, f"{base_stem}_stiker.webp", "document"
        if sub_target == "compress_img":
            out_path = str(work_dir / f"{base_stem}_siqilgan.jpg")
            await asyncio.to_thread(compress_image, in_path, out_path)
            return out_path, f"{base_stem}_siqilgan.jpg", "photo"

    elif cat == "pdf":
        if sub_target == "pdf":
            return in_path, f"{base_stem}.pdf", "document"
        if sub_target == "docx":
            out_path = str(work_dir / f"{base_stem}.docx")
            await asyncio.to_thread(pdf_to_docx, in_path, out_path)
            return out_path, f"{base_stem}.docx", "document"
        if sub_target == "txt":
            out_path = str(work_dir / f"{base_stem}.txt")
            await asyncio.to_thread(pdf_to_txt, in_path, out_path)
            return out_path, f"{base_stem}.txt", "document"
        if sub_target == "compress_pdf":
            out_path = str(work_dir / f"{base_stem}_siqilgan.pdf")
            await asyncio.to_thread(pdf_compress, in_path, out_path)
            return out_path, f"{base_stem}_siqilgan.pdf", "document"
        if sub_target == "images":
            img_dir = str(work_dir / f"imgs_{base_stem}")
            out_path = await asyncio.to_thread(pdf_to_images, in_path, img_dir, "png")
            return out_path, f"{base_stem}_rasmlar.zip", "document"

    elif cat == "docx":
        if sub_target == "pdf":
            out_path = str(work_dir / f"{base_stem}.pdf")
            await asyncio.to_thread(docx_to_pdf, in_path, out_path)
            return out_path, f"{base_stem}.pdf", "document"
        if sub_target == "txt":
            out_path = str(work_dir / f"{base_stem}.txt")
            await asyncio.to_thread(docx_to_txt, in_path, out_path)
            return out_path, f"{base_stem}.txt", "document"

    elif cat == "audio":
        if sub_target == "mp3":
            out_path = str(work_dir / f"{base_stem}.mp3")
            await asyncio.to_thread(convert_audio, in_path, out_path, "mp3")
            return out_path, f"{base_stem}.mp3", "audio"
        if sub_target == "voice":
            out_path = str(work_dir / f"{base_stem}_voice.ogg")
            await asyncio.to_thread(audio_to_voice_note, in_path, out_path)
            return out_path, f"{base_stem}_voice.ogg", "voice"

    elif cat == "video":
        if sub_target == "mp3":
            out_path = str(work_dir / f"{base_stem}.mp3")
            await asyncio.to_thread(video_to_mp3, in_path, out_path)
            return out_path, f"{base_stem}.mp3", "audio"
        if sub_target == "compress_vid":
            out_path = str(work_dir / f"{base_stem}_siqilgan.mp4")
            await asyncio.to_thread(compress_video, in_path, out_path)
            return out_path, f"{base_stem}_siqilgan.mp4", "video"

    elif cat == "text":
        raw_text = item.get("raw_text", "")
        if not raw_text and os.path.exists(in_path):
            with open(in_path, "r", encoding="utf-8", errors="ignore") as f:
                raw_text = f.read()
        if sub_target == "pdf":
            out_path = str(work_dir / f"{base_stem}.pdf")
            await asyncio.to_thread(text_to_pdf, raw_text, out_path, "")
            return out_path, f"{base_stem}.pdf", "document"
        if sub_target == "docx":
            out_path = str(work_dir / f"{base_stem}.docx")
            await asyncio.to_thread(text_to_docx, raw_text, out_path, "")
            return out_path, f"{base_stem}.docx", "document"

    raise ValueError(f"Qo'llab-quvvatlanmaydigan format: {cat} -> {sub_target}")

@router.callback_query(F.data.startswith("b:"))
async def cb_batch_convert(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("Noto'g'ri so'rov.", show_alert=True)
        return

    batch_id = parts[1]
    action = parts[2]
    task_store.clear_active_batch(callback.from_user.id)

    batch = task_store.get_task(batch_id)
    if not batch or not batch.get("items"):
        await callback.answer("⚠️ Ushbu fayllar muddati tugagan. Qaytadan yuboring.", show_alert=True)
        return

    await callback.answer()
    items = batch["items"]
    batch_type = batch.get("batch_type", "mixed")
    progress_msg = await callback.message.edit_text(
        f"⏳ <b>{len(items)} ta fayl yuklab olinmoqda va qayta ishlanmoqda...</b>\n<i>Iltimos, biroz kuting...</i>",
        parse_mode=ParseMode.HTML
    )

    work_dir = get_temp_dir("batch")
    chat_id = callback.message.chat.id
    try:
        input_paths = []
        for idx, it in enumerate(items, 1):
            fname = it.get("file_name", f"file_{idx}.bin")
            ext = Path(fname).suffix or ".bin"
            in_path = str(work_dir / f"in_{idx:03d}_{Path(fname).stem}{ext}")
            if it.get("local_path") and os.path.exists(it["local_path"]):
                in_path = it["local_path"]
            elif "raw_text" in it:
                with open(in_path, "w", encoding="utf-8") as f:
                    f.write(it["raw_text"])
            elif "file_id" in it:
                file_obj = await bot.get_file(it["file_id"])
                await bot.download_file(file_obj.file_path, destination=in_path)
            input_paths.append(in_path)

        # 1. Merge actions
        if action in ("merge_pdf", "merge_docx", "merge_txt", "merge_zip"):
            if action == "merge_pdf":
                if batch_type == "image":
                    out_path = str(work_dir / "rasmlar_birlashtirilgan.pdf")
                    display_name = "rasmlar_birlashtirilgan.pdf"
                    await asyncio.to_thread(images_to_pdf, input_paths, out_path)
                elif batch_type == "text":
                    combined_text = "\n\n".join(it.get("raw_text", "") for it in items if it.get("raw_text"))
                    out_path = str(work_dir / "matnlar_birlashtirilgan.pdf")
                    display_name = "matnlar_birlashtirilgan.pdf"
                    await asyncio.to_thread(text_to_pdf, combined_text, out_path, "")
                elif batch_type == "pdf":
                    out_path = str(work_dir / "pdf_birlashtirilgan.pdf")
                    display_name = "pdf_birlashtirilgan.pdf"
                    await asyncio.to_thread(merge_pdfs, input_paths, out_path)
                else:
                    pdf_parts = []
                    for idx, (in_path, it) in enumerate(zip(input_paths, items), 1):
                        icat = it.get("category", "")
                        if icat == "pdf":
                            pdf_parts.append(in_path)
                        elif icat == "image":
                            part_pdf = str(work_dir / f"part_{idx:03d}.pdf")
                            await asyncio.to_thread(images_to_pdf, [in_path], part_pdf)
                            pdf_parts.append(part_pdf)
                        elif icat == "docx":
                            part_pdf = str(work_dir / f"part_{idx:03d}.pdf")
                            await asyncio.to_thread(docx_to_pdf, in_path, part_pdf)
                            pdf_parts.append(part_pdf)
                        elif icat == "text":
                            raw_t = it.get("raw_text", "")
                            if not raw_t and os.path.exists(in_path):
                                with open(in_path, "r", encoding="utf-8", errors="ignore") as f:
                                    raw_t = f.read()
                            part_pdf = str(work_dir / f"part_{idx:03d}.pdf")
                            await asyncio.to_thread(text_to_pdf, raw_t, part_pdf, "")
                            pdf_parts.append(part_pdf)
                    out_path = str(work_dir / "birlashtirilgan.pdf")
                    display_name = "birlashtirilgan.pdf"
                    await asyncio.to_thread(merge_pdfs, pdf_parts, out_path)
            elif action == "merge_docx":
                if batch_type == "text":
                    combined_text = "\n\n".join(it.get("raw_text", "") for it in items if it.get("raw_text"))
                    out_path = str(work_dir / "matnlar_birlashtirilgan.docx")
                    display_name = "matnlar_birlashtirilgan.docx"
                    await asyncio.to_thread(text_to_docx, combined_text, out_path, "")
                else:
                    out_path = str(work_dir / "rasmlar_birlashtirilgan.docx")
                    display_name = "rasmlar_birlashtirilgan.docx"
                    await asyncio.to_thread(images_to_docx, input_paths, out_path)
            elif action == "merge_txt":
                combined_text = "\n\n".join(it.get("raw_text", "") for it in items if it.get("raw_text"))
                out_path = str(work_dir / "matnlar_birlashtirilgan.txt")
                display_name = "matnlar_birlashtirilgan.txt"
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(combined_text)
            else:
                out_path = str(work_dir / "fayllar_arxivi.zip")
                display_name = "fayllar_arxivi.zip"
                await asyncio.to_thread(create_zip_archive, input_paths, out_path)

            out_size = os.path.getsize(out_path)
            caption_html = (
                f"✅ <b>Tayyor! ({len(items)} ta fayl birlashtirildi)</b>\n"
                f"📄 <code>{html.escape(display_name)}</code>\n"
                f"📊 Hajmi: <b>{html.escape(format_size(out_size))}</b>\n\n"
                f"⚡ @aylantirpdf_bot"
            )
            await bot.send_document(
                chat_id,
                FSInputFile(out_path, filename=display_name),
                caption=caption_html,
                parse_mode=ParseMode.HTML
            )
            stats_store.record_conversion(callback.from_user.id)
            await progress_msg.edit_text("✅ <b>Barcha fayllar muvaffaqiyatli birlashtirildi va yuborildi!</b>", parse_mode=ParseMode.HTML)

        # 2. Convert each item individually
        elif action.startswith("each_"):
            sub_target = action[len("each_"):]
            sent_count = 0
            for idx, (in_path, it) in enumerate(zip(input_paths, items), 1):
                out_path, display_name, send_type = await _convert_batch_item(in_path, it, sub_target, work_dir)
                out_file = FSInputFile(out_path, filename=display_name)
                caption_html = f"✅ <b>{idx}/{len(items)}</b> — <code>{html.escape(display_name)}</code>\n⚡ @aylantirpdf_bot"
                if send_type == "photo":
                    await bot.send_photo(chat_id, out_file, caption=caption_html, parse_mode=ParseMode.HTML)
                elif send_type == "audio":
                    await bot.send_audio(chat_id, out_file, caption=caption_html, parse_mode=ParseMode.HTML)
                elif send_type == "voice":
                    await bot.send_voice(chat_id, out_file, caption=caption_html, parse_mode=ParseMode.HTML)
                elif send_type == "video":
                    await bot.send_video(chat_id, out_file, caption=caption_html, parse_mode=ParseMode.HTML)
                else:
                    await bot.send_document(chat_id, out_file, caption=caption_html, parse_mode=ParseMode.HTML)
                sent_count += 1

            await progress_msg.edit_text(
                f"✅ <b>Barcha {sent_count} ta fayl alohida aylantirildi va yuborildi!</b>",
                parse_mode=ParseMode.HTML
            )
            stats_store.record_conversion(callback.from_user.id)

    except Exception as e:
        traceback.print_exc()
        await progress_msg.edit_text(
            f"❌ <b>Xatolik:</b> {html.escape(str(e)[:150])}",
            parse_mode=ParseMode.HTML
        )
    finally:
        safe_remove(str(work_dir))
        task_store.remove_task(batch_id)
        import gc
        gc.collect()

@router.callback_query(F.data.startswith("c:"))
async def cb_convert(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split(":")
    if len(parts) < 3:
        await callback.answer("Noto'g'ri so'rov.", show_alert=True)
        return
        
    task_id = parts[1]
    target = parts[2]
    
    task = task_store.get_task(task_id)
    if not task:
        await callback.answer("⚠️ Ushbu fayl muddati tugagan. Iltimos, qaytadan yuboring.", show_alert=True)
        try:
            await callback.message.edit_text("⚠️ <b>Amal muddati tugagan.</b> Iltimos, qaytadan yuboring.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        return

    await callback.answer()
    progress_msg = await callback.message.edit_text(
        "⏳ <b>Yuklab olinmoqda va aylantirilmoqda...</b>\n<i>Iltimos, biroz kuting...</i>",
        parse_mode=ParseMode.HTML
    )

    clean_paths = []
    try:
        category = task.get("category", "")
        file_name = task.get("file_name", "file")
        base_stem = Path(file_name).stem
        
        out_path = None
        text_result = None
        target_ext = ""
        send_type = "document"
        custom_display_name = ""

        # --- A. SPECIAL CATEGORY: SOCIAL MEDIA / WEB URL ---
        if category == "url":
            url = task["url"]
            out_dir = str(get_temp_dir("url_media"))
            clean_paths.append(out_dir)
            
            sub_target = target.replace("url_", "")
            out_path, send_type, custom_display_name = await asyncio.to_thread(
                download_social_media, url, sub_target, out_dir
            )
            base_stem = Path(custom_display_name).stem
            target_ext = Path(custom_display_name).suffix.lstrip(".")

        # --- B. STANDARD FILE & TEXT CONVERSIONS ---
        else:
            # 1. Download file or write text
            if task.get("local_path") and os.path.exists(task["local_path"]):
                in_path = task["local_path"]
            elif "raw_text" in task:
                in_path = str(get_temp_path("raw_text", ".txt"))
                with open(in_path, "w", encoding="utf-8") as f:
                    f.write(task["raw_text"])
                clean_paths.append(in_path)
            elif "file_id" in task:
                ext = Path(file_name).suffix or ".bin"
                in_path = str(get_temp_path("input", ext))
                clean_paths.append(in_path)
                file_obj = await bot.get_file(task["file_id"])
                await bot.download_file(file_obj.file_path, destination=in_path)
            else:
                raise RuntimeError("Fayl topilmadi yoki muddati tugagan.")

            # 2. Category logic
            if category == "pdf":
                if target == "docx":
                    target_ext = "docx"
                    out_path = str(get_temp_path(f"{base_stem}", ".docx"))
                    await asyncio.to_thread(pdf_to_docx, in_path, out_path)
                elif target == "xlsx":
                    target_ext = "xlsx"
                    out_path = str(get_temp_path(f"{base_stem}", ".xlsx"))
                    await asyncio.to_thread(pdf_to_xlsx, in_path, out_path)
                elif target == "images":
                    target_ext = "zip"
                    out_dir = str(get_temp_dir("pdf_imgs"))
                    clean_paths.append(out_dir)
                    out_path = await asyncio.to_thread(pdf_to_images, in_path, out_dir, "png")
                    if out_path.endswith(".png"):
                        target_ext = "png"
                elif target == "txt":
                    target_ext = "txt"
                    out_path = str(get_temp_path(f"{base_stem}", ".txt"))
                    await asyncio.to_thread(pdf_to_txt, in_path, out_path)
                elif target == "html":
                    target_ext = "html"
                    out_path = str(get_temp_path(f"{base_stem}", ".html"))
                    await asyncio.to_thread(pdf_to_html, in_path, out_path)
                elif target == "compress_pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}_compressed", ".pdf"))
                    await asyncio.to_thread(pdf_compress, in_path, out_path)

            elif category == "docx":
                if target == "pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}", ".pdf"))
                    await asyncio.to_thread(docx_to_pdf, in_path, out_path)
                elif target == "txt":
                    target_ext = "txt"
                    out_path = str(get_temp_path(f"{base_stem}", ".txt"))
                    await asyncio.to_thread(docx_to_txt, in_path, out_path)
                elif target == "tts":
                    target_ext = "mp3"
                    out_path = str(get_temp_path(f"{base_stem}_audio", ".mp3"))
                    await asyncio.to_thread(docx_to_speech, in_path, out_path)
                    send_type = "audio"
                elif target == "html":
                    target_ext = "html"
                    out_path = str(get_temp_path(f"{base_stem}", ".html"))
                    await asyncio.to_thread(docx_to_html, in_path, out_path)
                elif target == "images":
                    target_ext = "zip"
                    out_dir = str(get_temp_dir("docx_imgs"))
                    clean_paths.append(out_dir)
                    out_path = await asyncio.to_thread(docx_to_images, in_path, out_dir)
                    if out_path.endswith(".png"):
                        target_ext = "png"

            elif category == "image":
                if target == "ocr":
                    text_result = await asyncio.to_thread(ocr_extract_text, in_path)
                elif target == "qrscan":
                    text_result = await asyncio.to_thread(scan_qr_code, in_path)
                elif target == "sticker":
                    target_ext = "webp"
                    out_path = str(get_temp_path(f"{base_stem}_sticker", ".webp"))
                    await asyncio.to_thread(convert_to_telegram_sticker, in_path, out_path)
                    send_type = "sticker"
                elif target == "gray":
                    target_ext = "png"
                    out_path = str(get_temp_path(f"{base_stem}_gray", ".png"))
                    await asyncio.to_thread(convert_to_grayscale, in_path, out_path)
                    send_type = "photo"
                elif target == "compress_img":
                    target_ext = "jpg"
                    out_path = str(get_temp_path(f"{base_stem}_compressed", ".jpg"))
                    await asyncio.to_thread(compress_image, in_path, out_path)
                    send_type = "photo"
                elif target in ["png", "jpg", "webp", "bmp", "ico", "pdf", "tiff"]:
                    target_ext = target
                    out_path = str(get_temp_path(f"{base_stem}", f".{target}"))
                    await asyncio.to_thread(convert_image_format, in_path, out_path, target)
                    if target in ["png", "jpg", "webp"]:
                        send_type = "photo"
                    else:
                        send_type = "document"

            elif category in ["video", "video_note"]:
                if target == "mp3":
                    target_ext = "mp3"
                    out_path = str(get_temp_path(f"{base_stem}", ".mp3"))
                    await asyncio.to_thread(video_to_mp3, in_path, out_path)
                    send_type = "audio"
                elif target == "voice":
                    target_ext = "ogg"
                    out_path = str(get_temp_path(f"{base_stem}", ".ogg"))
                    await asyncio.to_thread(video_to_voice, in_path, out_path)
                    send_type = "voice"
                elif target == "gif":
                    target_ext = "gif"
                    out_path = str(get_temp_path(f"{base_stem}", ".gif"))
                    await asyncio.to_thread(video_to_gif, in_path, out_path)
                    send_type = "animation"
                elif target == "note":
                    target_ext = "mp4"
                    out_path = str(get_temp_path(f"{base_stem}_note", ".mp4"))
                    await asyncio.to_thread(video_to_round_note, in_path, out_path)
                    send_type = "video_note"
                elif target == "compress_vid":
                    target_ext = "mp4"
                    out_path = str(get_temp_path(f"{base_stem}_compressed", ".mp4"))
                    await asyncio.to_thread(compress_video, in_path, out_path)
                    send_type = "video"
                elif target == "mute":
                    target_ext = "mp4"
                    out_path = str(get_temp_path(f"{base_stem}_muted", ".mp4"))
                    await asyncio.to_thread(mute_video, in_path, out_path)
                    send_type = "video"
                elif target == "vspeed_125":
                    target_ext = "mp4"
                    out_path = str(get_temp_path(f"{base_stem}_1.25x", ".mp4"))
                    await asyncio.to_thread(change_video_speed, in_path, out_path, 1.25)
                    send_type = "video"
                elif target in ["mp4", "mkv", "avi", "mov", "webm"]:
                    target_ext = target
                    out_path = str(get_temp_path(f"{base_stem}_conv", f".{target}"))
                    await asyncio.to_thread(convert_video_format, in_path, out_path, target)
                    send_type = "video"

            elif category in ["audio", "voice"]:
                if target == "voice":
                    target_ext = "ogg"
                    out_path = str(get_temp_path(f"{base_stem}", ".ogg"))
                    await asyncio.to_thread(audio_to_voice_note, in_path, out_path)
                    send_type = "voice"
                elif target == "speed_125":
                    ext_a = Path(file_name).suffix or ".mp3"
                    target_ext = ext_a.lstrip(".")
                    out_path = str(get_temp_path(f"{base_stem}_1.25x", ext_a))
                    await asyncio.to_thread(change_audio_speed, in_path, out_path, 1.25)
                    send_type = "audio" if category == "audio" else "voice"
                elif target == "speed_150":
                    ext_a = Path(file_name).suffix or ".mp3"
                    target_ext = ext_a.lstrip(".")
                    out_path = str(get_temp_path(f"{base_stem}_1.5x", ext_a))
                    await asyncio.to_thread(change_audio_speed, in_path, out_path, 1.50)
                    send_type = "audio" if category == "audio" else "voice"
                elif target == "boost":
                    ext_a = Path(file_name).suffix or ".mp3"
                    target_ext = ext_a.lstrip(".")
                    out_path = str(get_temp_path(f"{base_stem}_boosted", ext_a))
                    await asyncio.to_thread(boost_audio_volume, in_path, out_path, 1.5)
                    send_type = "audio"
                elif target in ["mp3", "wav", "m4a", "flac"]:
                    target_ext = target
                    out_path = str(get_temp_path(f"{base_stem}", f".{target}"))
                    await asyncio.to_thread(convert_audio, in_path, out_path, target)
                    send_type = "audio"

            elif category == "xlsx":
                if target == "pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}", ".pdf"))
                    await asyncio.to_thread(xlsx_to_pdf, in_path, out_path)
                elif target == "csv":
                    target_ext = "csv"
                    out_path = str(get_temp_path(f"{base_stem}", ".csv"))
                    await asyncio.to_thread(xlsx_to_csv, in_path, out_path)
                elif target == "json":
                    target_ext = "json"
                    out_path = str(get_temp_path(f"{base_stem}", ".json"))
                    await asyncio.to_thread(xlsx_to_json, in_path, out_path)
                elif target == "html":
                    target_ext = "html"
                    out_path = str(get_temp_path(f"{base_stem}", ".html"))
                    await asyncio.to_thread(xlsx_to_html, in_path, out_path)

            elif category == "csv":
                if target == "xlsx":
                    target_ext = "xlsx"
                    out_path = str(get_temp_path(f"{base_stem}", ".xlsx"))
                    await asyncio.to_thread(csv_to_xlsx, in_path, out_path)
                elif target == "pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}", ".pdf"))
                    await asyncio.to_thread(csv_to_pdf, in_path, out_path)
                elif target == "json":
                    target_ext = "json"
                    out_path = str(get_temp_path(f"{base_stem}", ".json"))
                    await asyncio.to_thread(csv_to_json, in_path, out_path)
                elif target == "html":
                    target_ext = "html"
                    out_path = str(get_temp_path(f"{base_stem}", ".html"))
                    await asyncio.to_thread(csv_to_html, in_path, out_path)

            elif category == "pptx":
                if target == "pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}", ".pdf"))
                    await asyncio.to_thread(pptx_to_pdf, in_path, out_path)
                elif target == "images":
                    target_ext = "zip"
                    out_dir = str(get_temp_dir("pptx_imgs"))
                    clean_paths.append(out_dir)
                    out_path = await asyncio.to_thread(pptx_to_images, in_path, out_dir)
                elif target == "txt":
                    target_ext = "txt"
                    out_path = str(get_temp_path(f"{base_stem}", ".txt"))
                    await asyncio.to_thread(pptx_to_txt, in_path, out_path)

            elif category == "archive":
                if target == "extract":
                    out_dir = str(get_temp_dir("extracted"))
                    clean_paths.append(out_dir)
                    files, summary = await asyncio.to_thread(extract_archive, in_path, out_dir)
                    if len(files) == 1:
                        out_path = files[0]
                        target_ext = Path(out_path).suffix.lstrip(".")
                    elif len(files) > 1:
                        target_ext = "zip"
                        out_path = str(get_temp_path(f"{base_stem}_extracted", ".zip"))
                        await asyncio.to_thread(create_zip_archive, files, out_path)
                    else:
                        text_result = "⚠️ Arxiv ichida fayllar topilmadi."

            elif category in ["json", "yaml", "xml"]:
                if target == "csv":
                    target_ext = "csv"
                    out_path = str(get_temp_path(f"{base_stem}", ".csv"))
                    await asyncio.to_thread(json_to_csv, in_path, out_path)
                elif target == "yaml":
                    target_ext = "yaml"
                    out_path = str(get_temp_path(f"{base_stem}", ".yaml"))
                    await asyncio.to_thread(json_to_yaml, in_path, out_path)
                elif target == "json":
                    target_ext = "json"
                    out_path = str(get_temp_path(f"{base_stem}", ".json"))
                    await asyncio.to_thread(yaml_to_json, in_path, out_path)
                elif target == "txt":
                    target_ext = "txt"
                    out_path = in_path

            elif category == "text":
                raw_text = task.get("raw_text", "")
                if not raw_text and in_path and os.path.exists(in_path):
                    with open(in_path, "r", encoding="utf-8", errors="ignore") as f:
                        raw_text = f.read()

                is_html_file = (file_name.lower().endswith((".html", ".htm"))) or ("<html" in raw_text[:500].lower())
                doc_title = ""

                if target == "pdf":
                    target_ext = "pdf"
                    out_path = str(get_temp_path(f"{base_stem}", ".pdf"))
                    if is_html_file:
                        await asyncio.to_thread(html_to_pdf, raw_text, out_path, doc_title)
                    else:
                        await asyncio.to_thread(text_to_pdf, raw_text, out_path, doc_title)
                elif target == "docx":
                    target_ext = "docx"
                    out_path = str(get_temp_path(f"{base_stem}", ".docx"))
                    if is_html_file:
                        await asyncio.to_thread(html_to_docx, raw_text, out_path, doc_title)
                    else:
                        await asyncio.to_thread(text_to_docx, raw_text, out_path, doc_title)
                elif target == "tts":
                    target_ext = "mp3"
                    out_path = str(get_temp_path(f"ovoz_{task_id}", ".mp3"))
                    speech_text = html_to_clean_text(raw_text) if is_html_file else raw_text
                    await asyncio.to_thread(text_to_speech, speech_text, out_path)
                    send_type = "audio"
                elif target == "qr":
                    target_ext = "png"
                    out_path = str(get_temp_path(f"qr_{task_id}", ".png"))
                    qr_text = html_to_clean_text(raw_text)[:500] if is_html_file else raw_text[:500]
                    await asyncio.to_thread(text_to_qr, qr_text, out_path)
                    send_type = "photo"
                elif target == "html":
                    target_ext = "html"
                    out_path = str(get_temp_path(f"{base_stem}", ".html"))
                    if is_html_file:
                        with open(out_path, "w", encoding="utf-8") as f:
                            f.write(raw_text)
                    else:
                        html_content = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(doc_title)}</title></head><body><pre style='font-size:14px;white-space:pre-wrap;'>{html.escape(raw_text)}</pre></body></html>"
                        with open(out_path, "w", encoding="utf-8") as f:
                            f.write(html_content)
                elif target == "txt":
                    target_ext = "txt"
                    out_path = str(get_temp_path(f"{base_stem}", ".txt"))
                    clean_text = html_to_clean_text(raw_text) if is_html_file else raw_text
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(clean_text)

        chat_id = callback.message.chat.id
        
        # 3. Handle pure text result (OCR or QR Scan)
        if text_result:
            safe_text = html.escape(text_result)
            await progress_msg.edit_text(
                f"✅ <b>Natija:</b>\n\n<pre>{safe_text}</pre>\n\n⚡ @aylantirpdf_bot",
                parse_mode=ParseMode.HTML
            )
            return

        # 4. Handle file delivery
        if out_path and os.path.exists(out_path):
            clean_paths.append(out_path)
            
            final_ext = target_ext or Path(out_path).suffix.lstrip(".")
            display_filename = custom_display_name or f"{base_stem}.{final_ext}"
            
            out_file = FSInputFile(out_path, filename=display_filename)
            out_size = os.path.getsize(out_path)
            
            caption_html = (
                f"✅ <b>Tayyor!</b>\n"
                f"📄 <code>{html.escape(display_filename)}</code>\n"
                f"📊 Hajmi: <b>{html.escape(format_size(out_size))}</b>\n\n"
                f"⚡ @aylantirpdf_bot"
            )
            plain_caption = f"✅ Tayyor!\n📄 {display_filename}\n📊 Hajmi: {format_size(out_size)}\n\n⚡ @aylantirpdf_bot"

            async def safe_send(send_func, *args, **kwargs):
                try:
                    await send_func(*args, **kwargs, caption=caption_html, parse_mode=ParseMode.HTML)
                except Exception:
                    await send_func(*args, **kwargs, caption=plain_caption)

            if send_type == "audio":
                await safe_send(bot.send_audio, chat_id, out_file)
            elif send_type == "voice":
                await safe_send(bot.send_voice, chat_id, out_file)
            elif send_type == "video_note":
                await bot.send_video_note(chat_id, out_file)
                await callback.message.answer(caption_html, parse_mode=ParseMode.HTML)
            elif send_type == "video":
                await safe_send(bot.send_video, chat_id, out_file)
            elif send_type == "animation":
                await safe_send(bot.send_animation, chat_id, out_file)
            elif send_type == "photo":
                await safe_send(bot.send_photo, chat_id, out_file)
            elif send_type == "sticker":
                await safe_send(bot.send_document, chat_id, out_file)
            else:
                await safe_send(bot.send_document, chat_id, out_file)

            await progress_msg.edit_text("✅ <b>Muvaffaqiyatli aylantirildi va yuborildi!</b>", parse_mode=ParseMode.HTML)
            stats_store.record_conversion(callback.from_user.id)
        else:
            await progress_msg.edit_text("❌ <b>Aylantirishda xatolik yuz berdi.</b> Iltimos qaytadan urinib ko'ring.", parse_mode=ParseMode.HTML)

    except asyncio.TimeoutError:
        await progress_msg.edit_text(
            "⚠️ <b>Aylantirish vaqti tugadi!</b>\n\n"
            "Fayl juda katta (sahifalari ko'p) bo'lgani sababli jarayon to'xtatildi.\n"
            "Iltimos, faylning kichikroq hajmini yuboring.",
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        traceback.print_exc()
        raw_err = str(e)
        if "Failed to open file" in raw_err or "no objects found" in raw_err or "not a valid" in raw_err.lower() or "shikastlangan" in raw_err:
            err_msg = "Ushbu fayl formati noto'g'ri yoki fayl shikastlangan."
        elif "Out of memory" in raw_err:
            err_msg = "Fayl hajmi juda katta bo'lgani sababli aylantirib bo'lmadi."
        elif "too big" in raw_err.lower() or "payload too large" in raw_err.lower() or "file_too_big" in raw_err.lower():
            err_msg = "Fayl hajmi Telegram Bot API limiti (50MB) dan oshib ketdi. Iltimos, qisqaroq video yoki audio (MP3) formatini tanlang."
        elif "private video" in raw_err.lower() or "this video has been removed" in raw_err.lower() or "video unavailable" in raw_err.lower():
            err_msg = "Ushbu video YouTube tomonidan cheklangan, yopiq (private) yoki o'chirib tashlangan. Iltimos, boshqa ommaviy havola yuborib ko'ring."
        elif "login" in raw_err.lower() and "instagram" in raw_err.lower():
            err_msg = "Ushbu Instagram posti yopiq profilga (private) tegishli bo'lgani sababli yuklab bo'lmadi."
        elif "cheklangan" in raw_err or "yopiq" in raw_err:
            err_msg = raw_err
        else:
            import re
            clean_err = re.sub(r'/[^\s\'"]+', '...', raw_err)[:150]
            err_msg = html.escape(clean_err)
            
        await progress_msg.edit_text(
            f"❌ <b>Xatolik:</b> {err_msg}",
            parse_mode=ParseMode.HTML
        )
    finally:
        safe_remove(*clean_paths)
        task_store.remove_task(task_id)
        import gc
        gc.collect()
