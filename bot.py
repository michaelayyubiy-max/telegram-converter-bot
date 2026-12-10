import asyncio
import logging
import sys
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from config import BOT_TOKEN, ADMIN_CHAT_ID
from handlers import common_router, file_router, callback_router
from utils.stats import stats_store

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

async def setup_commands(bot: Bot):
    commands = [
        BotCommand(command="start", description="Botni ishga tushirish"),
        BotCommand(command="help", description="Yordam va qo'llanma"),
        BotCommand(command="formats", description="Barcha formatlar ro'yxati"),
    ]
    await bot.set_my_commands(commands)

import os
from aiohttp import web

async def handle_health(request):
    return web.Response(text="Telegram Converter Bot is running OK!")

async def start_health_server():
    port = int(os.getenv("PORT", 8080))
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_get("/health", handle_health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"Health-check server running on port {port}")
    return runner

async def main():
    if not BOT_TOKEN or "TOKEN" in BOT_TOKEN:
        logger.error("BOT_TOKEN sozlanmagan!")
        return

    logger.info("Universal Converter Bot ishga tushmoqda...")
    
    # Start health-check server for cloud/container deployment
    health_runner = await start_health_server()

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher()

    # Track every user on any message (not just /start)
    @dp.message.middleware()
    async def track_users_middleware(handler, event, data):
        user = getattr(event, "from_user", None)
        if user:
            is_new = stats_store.record_user(user.id, user.full_name or "", user.username or "")
            if is_new and user.id != ADMIN_CHAT_ID:
                try:
                    import html as _html
                    st = stats_store.get_stats()
                    uname = f"@{_html.escape(user.username)}" if user.username else "yo'q"
                    await bot.send_message(
                        ADMIN_CHAT_ID,
                        f"🆕 <b>Yangi foydalanuvchi!</b>\n"
                        f"👤 {_html.escape(user.full_name or 'Noma’lum')} ({uname})\n"
                        f"🆔 <code>{user.id}</code>\n"
                        f"📊 Jami: <b>{st['total_users']} ta</b>",
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    pass
        return await handler(event, data)

    # Register routers in priority order
    dp.include_router(common_router)
    dp.include_router(callback_router)
    dp.include_router(file_router)

    # Setup bot commands menu
    await setup_commands(bot)

    # Do not drop pending updates so offline messages get processed
    await bot.delete_webhook(drop_pending_updates=False)

    bot_info = await bot.get_me()
    logger.info(f"Bot muvaffaqiyatli ishga tushdi: @{bot_info.username} ({bot_info.first_name})")

    try:
        while True:
            try:
                await dp.start_polling(bot)
                break
            except (KeyboardInterrupt, SystemExit):
                break
            except Exception as poll_err:
                logger.error(f"Polling xatoligi: {poll_err}. 5 soniyadan keyin qayta ulanadi...")
                await asyncio.sleep(5)
    finally:
        await health_runner.cleanup()
        await bot.session.close()
        logger.info("Bot to'xtatildi.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot to'xtatildi.")
