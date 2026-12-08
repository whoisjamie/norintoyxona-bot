from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, date

from src.handlers.admin.filters import IsAdmin
from src.db.models import User, Booking, EventType, Venue
from src.db.enums import BookingStatus

admin_analytics_router = Router()

@admin_analytics_router.message(Command("stats"), IsAdmin())
async def show_stats(message: Message, session: AsyncSession):
    """Shows advanced analytics about the bot usage."""
    await message.answer("📊 Statistika yuklanmoqda... Iltimos kuting.")
    
    # 1. Total Users
    user_count = await session.scalar(select(func.count(User.telegram_id)))
    
    # 2. Total Bookings
    total_bookings = await session.scalar(select(func.count(Booking.id)))
    
    # 3. Bookings by Status
    held_bookings = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.HELD))
    deposit_pending = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.DEPOSIT_PENDING))
    deposit_submitted = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.DEPOSIT_SUBMITTED))
    confirmed_bookings = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.BOOKED))
    declined_bookings = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.DECLINED))
    cancelled_bookings = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.CANCELLED))
    expired_bookings = await session.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.EXPIRED))
    
    # 4. Top Event Type
    # Group by event_type_id, count, order by count desc, limit 1
    top_event_stmt = (
        select(EventType.name, func.count(Booking.id).label("count"))
        .join(Booking, Booking.event_type_id == EventType.id)
        .group_by(EventType.name)
        .order_by(desc("count"))
        .limit(1)
    )
    top_event = await session.execute(top_event_stmt)
    top_event_row = top_event.first()
    top_event_name = top_event_row[0] if top_event_row else "Ma'lumot yo'q"
    top_event_count = top_event_row[1] if top_event_row else 0

    # 5. Most Popular Venue
    top_venue_stmt = (
        select(Venue.name, func.count(Booking.id).label("count"))
        .join(Booking, Booking.venue_id == Venue.id)
        .group_by(Venue.name)
        .order_by(desc("count"))
        .limit(1)
    )
    top_venue = await session.execute(top_venue_stmt)
    top_venue_row = top_venue.first()
    top_venue_name = top_venue_row[0] if top_venue_row else "Ma'lumot yo'q"
    top_venue_count = top_venue_row[1] if top_venue_row else 0

    report = (
        "<b>📊 Bot Statistikasi</b>\n\n"
        f"👥 <b>Foydalanuvchilar:</b> {user_count}\n"
        f"📅 <b>Jami Buyurtmalar:</b> {total_bookings}\n"
        f"⏳ <b>Vaqtincha band:</b> {held_bookings}\n"
        f"💳 <b>Depozit kutilmoqda:</b> {deposit_pending}\n"
        f"🔎 <b>Depozit tekshirilyapti:</b> {deposit_submitted}\n"
        f"✅ <b>Tasdiqlangan:</b> {confirmed_bookings}\n\n"
        f"❌ <b>Rad etilgan:</b> {declined_bookings}\n"
        f"🚫 <b>Bekor qilingan:</b> {cancelled_bookings}\n"
        f"⌛ <b>Muddati tugagan:</b> {expired_bookings}\n\n"
        f"🏆 <b>Eng mashhur tadbir:</b> {top_event_name} ({top_event_count} ta)\n"
        f"🏛 <b>Eng mashhur to'yxona:</b> {top_venue_name} ({top_venue_count} ta)\n"
    )
    
    await message.answer(report)
