import html
from aiogram import Router, F, Bot
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.enums import ParseMode
from config import ADMIN_CHAT_ID
from utils.keyboards import get_main_reply_keyboard
from utils.task_store import task_store
from utils.stats import stats_store

router = Router()

START_TEXT = """
👋 <b>Assalomu alaykum! Barcha turdagi fayllar va havolalarni aylantiruvchi universal botga xush kelibsiz!</b>

🚀 <b>Men sizga istalgan fayl yoki havolani kerakli formatga o'tkazib beraman:</b>

🌐 <b>Ijtimoiy tarmoqlar va Havolalar:</b>
• Instagram, TikTok, YouTube, Twitter/X, Pinterest, Facebook, Threads, Reddit va h.k.
• Havola yuboring ➔ <b>Video (MP4), Musiqa (MP3), Ovozli xabar, Dumaloq video (Note), GIF, Rasm</b>

📄 <b>Hujjatlar:</b>
• PDF ➔ Word (DOCX), Excel (XLSX), Rasmlar (PNG/JPG ZIP), Matn (TXT), HTML, Siqish
• Word (DOCX) ➔ PDF, Matn (TXT), HTML, Rasmlar
• Excel (XLSX, CSV) ➔ PDF, CSV, JSON, HTML
• PowerPoint (PPTX) ➔ PDF, Slaydlar rasmi (ZIP), Matn (TXT)

🖼 <b>Rasmlar (JPG, PNG, WEBP, BMP, ICO, TIFF, HEIC, HEIF, SVG):</b>
• Formatlarni o'zgartirish (PNG, JPG, WEBP, ICO, PDF, TIFF)
• iPhone rasmlarini ochish va aylantirish (HEIC / HEIF)
• Telegram Stiker qilish (512x512)
• Rasm ichidagi matnni o'qib olish (OCR)
• Rasm ichidagi QR-kodni o'qish (Scan QR)
• Oq-qora qilish va hajmini siqish

🎬 <b>Video (MP4, MKV, AVI, MOV, WEBM):</b>
• Videodan musiqani ajratish (MP3)
• Ovozli xabar qilish (Voice message - OGG)
• GIF animatsiya yaratish
• Telegram dumaloq video (Video Note)
• Videoni siqish (hajmini kamaytirish)
• Ovozini o'chirish (Mute) va tezlashtirish (1.25x)

🎵 <b>Musiqa va Ovoz:</b>
• MP3, WAV, OGG, M4A, FLAC formatlar
• Musiqani Telegram ovozli xabariga aylantirish
• Ovozli xabarni MP3 qilish
• Tezlikni oshirish (1.25x, 1.5x) va kuchaytirish

📦 <b>Arxivlar va Ma'lumotlar:</b>
• ZIP / TAR arxivlarni ochish
• JSON ➔ CSV, YAML
• Matn ➔ PDF, DOCX, QR-kod, HTML

👇 <b>Boshlash uchun istalgan fayl, rasm, video, ovoz, matn yoki havola yuboring!</b>
"""

HELP_TEXT = """
💡 <b>Botdan qanday foydalanish kerak?</b>

1️⃣ <b>Fayl yoki havola yuboring:</b>
• Istalgan hujjat, rasm, audio, video yoki matn
• Yoki <b>Instagram, TikTok, YouTube, Twitter</b> va boshqa sayt havolasini yuboring.

2️⃣ <b>Formatni tanlang:</b>
• Bot sizga fayl yoki havola turiga mos formatlar ro'yxatini chiqaradi.

3️⃣ <b>Natijani oling:</b>
• Bot tezkorlik bilan aylantirib, sizga tayyor faylni qaytarib beradi.

📌 <b>Fayl hajmi cheklovi:</b> Telegram orqali 50 MB gacha bo'lgan natijaviy fayllar yuboriladi. Katta videolar avtomatik siqib moslashtiriladi.

👨‍💻 <b>Admin / Qo'llab-quvvatlash:</b> <a href="https://t.me/Maxsudiy">@Maxsudiy</a>
Savol, taklif va yordam uchun adminga murojaat qilishingiz mumkin.
"""

FORMATS_TEXT = """
📋 <b>Qo'llab-quvvatlanadigan formatlar ro'yxati:</b>

🔹 <b>Ijtimoiy tarmoqlar va Veb:</b>
• Instagram (Reels, Post, Story)
• TikTok (Suv belgisiz video va musiqa)
• YouTube & YouTube Shorts
• Twitter / X
• Facebook & Reels
• Pinterest
• Threads, Reddit, SoundCloud va barcha internet havolalari

🔹 <b>Hujjatlar:</b>
• PDF (.pdf)
• Microsoft Word (.docx, .doc, .odt, .rtf)
• Microsoft Excel (.xlsx, .xls)
• CSV va TSV jadvallari (.csv, .tsv)
• PowerPoint (.pptx, .ppt)
• Matnli fayllar (.txt, .md, .log, .html)

🔹 <b>Rasmlar:</b>
• JPG, JPEG, PNG, WEBP, BMP, ICO, TIFF, GIF
• iPhone fotolari: HEIC, HEIF
• Vektor grafika: SVG

🔹 <b>Audio va Musiqa:</b>
• MP3, WAV, OGG, M4A, AAC, FLAC, OPUS, WMA, AIFF

🔹 <b>Video:</b>
• MP4, MKV, AVI, MOV, WEBM, FLV, 3GP, M4V, WMV, TS

🔹 <b>Ma'lumotlar va Kod:</b>
• JSON, YAML, XML, CSV

🔹 <b>Arxivlar:</b>
• ZIP, TAR, GZ, TGZ, BZ2, 7Z, RAR
"""

ABOUT_TEXT = """
🤖 <b>Universal File & Media Converter Bot</b>
Versiya: 3.0 Ultimate
Tezkor, xavfsiz va barcha turdagi fayllarni hamda ijtimoiy tarmoq videolarini o'zaro sifatli aylantirish tizimi.

👨‍💻 <b>Admin / Bog'lanish:</b> <a href="https://t.me/Maxsudiy">@Maxsudiy</a>

⚡ Bot Python, FFmpeg, yt-dlp, PyMuPDF, OpenCV, RapidOCR va ReportLab texnologiyalari asosida ishlaydi.
"""

MENU_BUTTONS = {
    "ℹ️ Bot haqida",
    "📋 Qo'llab-quvvatlanadigan formatlar",
    "💡 Yordam",
    "⚡ Tezkor QR-kod",
    "📩 Takliflar",
}

@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot):
    user = message.from_user
    task_store.set_waiting_suggestion(user.id, False)
    is_new = stats_store.record_user(user.id, user.full_name or "", user.username or "")
    if is_new and user.id != ADMIN_CHAT_ID:
        try:
            st = stats_store.get_stats()
            uname = f"@{html.escape(user.username)}" if user.username else "yo'q"
            await bot.send_message(
                ADMIN_CHAT_ID,
                f"🆕 <b>Yangi foydalanuvchi!</b>\n"
                f"👤 {html.escape(user.full_name or 'Noma’lum')} ({uname})\n"
                f"🆔 <code>{user.id}</code>\n"
                f"📊 Jami: <b>{st['total_users']} ta</b>",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass
    await message.answer(START_TEXT, parse_mode=ParseMode.HTML, reply_markup=get_main_reply_keyboard())

@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if message.from_user.id != ADMIN_CHAT_ID:
        return
    st = stats_store.get_stats()
    await message.answer(
        f"📊 <b>Bot statistikasi</b>\n\n"
        f"👥 <b>Jami foydalanuvchilar:</b> <b>{st['total_users']}</b> ta\n"
        f"🆕 <b>Bugungi yangi:</b> <b>{st['new_today']}</b> ta\n"
        f"🟢 <b>Bugun faol:</b> <b>{st['active_today']}</b> ta\n"
        f"⚡ <b>Jami aylantirishlar:</b> <b>{st['total_conversions']}</b> ta (bugun: <b>{st['conversions_today']}</b> ta)",
        parse_mode=ParseMode.HTML
    )

@router.message(Command("help"))
@router.message(F.text == "💡 Yordam")
async def cmd_help(message: Message):
    task_store.set_waiting_suggestion(message.from_user.id, False)
    await message.answer(HELP_TEXT, parse_mode=ParseMode.HTML)

@router.message(Command("formats"))
@router.message(F.text == "📋 Qo'llab-quvvatlanadigan formatlar")
async def cmd_formats(message: Message):
    task_store.set_waiting_suggestion(message.from_user.id, False)
    await message.answer(FORMATS_TEXT, parse_mode=ParseMode.HTML)

@router.message(F.text == "ℹ️ Bot haqida")
async def cmd_about(message: Message):
    task_store.set_waiting_suggestion(message.from_user.id, False)
    await message.answer(ABOUT_TEXT, parse_mode=ParseMode.HTML)

@router.message(F.text == "⚡ Tezkor QR-kod")
async def cmd_quick_qr(message: Message):
    task_store.set_waiting_suggestion(message.from_user.id, False)
    await message.answer("📱 QR-kod yaratish uchun istalgan matn yoki havolani yozib yuboring!")

@router.message(F.text == "📩 Takliflar")
async def cmd_suggestions(message: Message):
    task_store.set_waiting_suggestion(message.from_user.id, True)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_suggestion")]
    ])
    await message.answer(
        "📩 <b>Taklif va murojaatlar bo'limi</b>\n\n"
        "Botni yaxshilash bo'yicha taklif, fikr yoki muammolaringizni yozib yuboring — xabaringiz to'g'ridan-to'g'ri adminga yetkaziladi.",
        reply_markup=kb,
        parse_mode=ParseMode.HTML
    )

@router.callback_query(F.data == "cancel_suggestion")
async def cb_cancel_suggestion(callback: CallbackQuery):
    task_store.set_waiting_suggestion(callback.from_user.id, False)
    try:
        await callback.message.edit_text("❌ <b>Taklif yuborish bekor qilindi.</b>", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    await callback.answer()

@router.message(
    lambda m: m.from_user is not None
    and task_store.is_waiting_suggestion(m.from_user.id)
    and not (m.text and (m.text.startswith("/") or m.text in MENU_BUTTONS))
)
async def handle_suggestion_message(message: Message, bot: Bot):
    user = message.from_user
    task_store.set_waiting_suggestion(user.id, False)

    full_name = html.escape(user.full_name or "Noma'lum")
    username = f"@{html.escape(user.username)}" if user.username else "yo'q"
    header = (
        f"📩 <b>Yangi taklif / murojaat!</b>\n\n"
        f"👤 <b>Foydalanuvchi:</b> {full_name}\n"
        f"🔗 <b>Username:</b> {username}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
    )

    try:
        if message.text:
            await bot.send_message(
                ADMIN_CHAT_ID,
                f"{header}\n💬 <b>Xabar:</b>\n{html.escape(message.text)}",
                parse_mode=ParseMode.HTML
            )
        else:
            await bot.send_message(ADMIN_CHAT_ID, header, parse_mode=ParseMode.HTML)
            await message.forward(ADMIN_CHAT_ID)
        await message.reply(
            "✅ <b>Taklifingiz qabul qilindi va adminga yuborildi!</b>\nFikringiz uchun rahmat!",
            parse_mode=ParseMode.HTML,
            reply_markup=get_main_reply_keyboard()
        )
    except Exception:
        await message.reply(
            "⚠️ Taklifni yuborishda vaqtinchalik xatolik yuz berdi. Keyinroq qayta urinib ko'ring.",
            parse_mode=ParseMode.HTML
        )
