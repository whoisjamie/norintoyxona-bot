# FILE: src/main.py
# (To'liq, tozalangan va tartiblangan versiya)

import asyncio
import logging
import os
from typing import Any, Awaitable, Callable, Dict

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import TelegramObject, Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import async_sessionmaker
from aiogram.fsm.storage.redis import RedisStorage
# --- Loyihaning barcha qismlarini import qilish ---

# Ma'lumotlar bazasi bilan ishlash
from src.db.database import async_session_maker as db_session_maker

# Xizmatlar (Services)
from src.services.digests import create_daily_digest, create_weekly_digest, send_digest_to_owners, send_export_to_owners
from src.services.notifications import (
    expire_stale_holds_and_notify,
    notify_waitlist_for_freed_dates,
    send_admin_review_reminders,
    send_deposit_deadline_reminders,
    send_deposit_proof_review_reminders,
    send_event_reminders,
    send_hold_expiring_reminders,
)

# Handler'lar (Routers)
# Mijozlar uchun
from src.handlers.client.start import client_start_router
from src.handlers.client.faq import faq_router
from src.handlers.client.availability import client_availability_router
from src.handlers.client.booking import client_booking_router
from src.handlers.client.my_bookings import client_my_bookings_router
# Adminlar uchun
from src.handlers.admin.dashboard import admin_dashboard_router
from src.handlers.admin.actions import admin_actions_router
from src.handlers.admin.search import admin_search_router
from src.handlers.admin.manual_booking import admin_manual_booking_router
from src.handlers.admin.export import admin_export_router
from src.handlers.admin.monthly_view import admin_monthly_view_router
from src.handlers.admin.manage_venues import admin_manage_venues_router
from src.handlers.admin.broadcast import admin_broadcast_router
from src.handlers.admin.content_editor import admin_content_router
from src.handlers.admin.analytics import admin_analytics_router
# Qolgan holatlar uchun
from src.handlers.misc import misc_router


class DbSessionMiddleware:
    """Har bir handler'ni ma'lumotlar bazasi sessiyasi bilan ta'minlaydi."""
    def __init__(self, session_pool: async_sessionmaker):
        self.session_pool = session_pool

    async def __call__(
            self,
            handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
            event: TelegramObject,
            data: Dict[str, Any],
    ) -> Any:
        async with self.session_pool() as session:
            data["session"] = session
            return await handler(event, data)


async def main():
    """Bot, dispatcher va rejalashtiruvchini ishga tushiradi."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    logger = logging.getLogger(__name__)
    logger.info("Bot ishga tushmoqda...")

    load_dotenv()
    bot_token = os.getenv("BOT_TOKEN")
    if not bot_token:
        logger.critical("XATO: BOT_TOKEN o'rnatilmagan!")
        return

    # Redis Storage Setup
    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")
    try:
        storage = RedisStorage.from_url(redis_url)
        logger.info(f"Using Redis Storage at {redis_url}")
    except Exception as e:
        logger.error(f"Failed to connect to Redis, falling back to MemoryStorage: {e}")
        storage = MemoryStorage()

    bot = Bot(token=bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(storage=storage)

    scheduler = AsyncIOScheduler(timezone="Asia/Tashkent")
    scheduler.add_job(
        send_digest_to_owners, trigger="cron", hour=9, minute=0,
        kwargs={"bot": bot, "session_maker": db_session_maker, "digest_creator_func": create_daily_digest}
    )
    scheduler.add_job(
        send_digest_to_owners, trigger="cron", day_of_week="sun", hour=20, minute=0,
        kwargs={"bot": bot, "session_maker": db_session_maker, "digest_creator_func": create_weekly_digest}
    )
    scheduler.add_job(
        send_export_to_owners, trigger="cron", hour=17, minute=0,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        expire_stale_holds_and_notify, trigger="interval", minutes=30,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        send_deposit_deadline_reminders, trigger="interval", minutes=30,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        send_admin_review_reminders, trigger="interval", minutes=60,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        send_hold_expiring_reminders, trigger="interval", minutes=30,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        send_deposit_proof_review_reminders, trigger="interval", minutes=30,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    scheduler.add_job(
        send_event_reminders, trigger="cron", hour=8, minute=30,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )
    # Runs more often than the hold sweeper: a freed date is perishable, and
    # this is how a waiting client hears about it.
    scheduler.add_job(
        notify_waitlist_for_freed_dates, trigger="interval", minutes=10,
        kwargs={"bot": bot, "session_maker": db_session_maker}
    )

    # Middleware registration
    from src.middlewares.logger import ErrorLoggingMiddleware
    dp.update.outer_middleware(ErrorLoggingMiddleware())
    dp.update.middleware(DbSessionMiddleware(session_pool=db_session_maker))
    
    # I18n Middleware (must be after DbSession to access session)
    from src.middlewares.i18n import SimpleI18nMiddleware
    dp.update.middleware(SimpleI18nMiddleware(locales_dir=os.path.join(os.getcwd(), "src", "locales")))

    # Barcha router'larni to'g'ri tartibda ulash
    dp.include_router(client_start_router)
    dp.include_router(faq_router)
    dp.include_router(client_availability_router)
    dp.include_router(client_booking_router)
    dp.include_router(client_my_bookings_router)
    dp.include_router(admin_dashboard_router)
    dp.include_router(admin_actions_router)
    dp.include_router(admin_search_router)
    dp.include_router(admin_manual_booking_router)
    dp.include_router(admin_export_router)
    dp.include_router(admin_monthly_view_router)
    dp.include_router(admin_manage_venues_router)
    dp.include_router(admin_broadcast_router)
    dp.include_router(admin_content_router)
    dp.include_router(admin_analytics_router)

    # Eng oxirida barcha qolgan holatlarni ushlovchi router
    dp.include_router(misc_router)

    try:
        scheduler.start()
        logger.info("Rejalashtiruvchi ishga tushdi.")
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Bot yangilanishlarni qabul qilishni boshladi...")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        scheduler.shutdown()
        logger.info("Bot va rejalashtiruvchi to'g'ri to'xtatildi.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Bot foydalanuvchi tomonidan to'xtatildi.")
