from __future__ import annotations

# FILE: src/services/digests.py
# (O'zbek tiliga tarjima qilingan versiya)

import datetime
import csv
import io
from collections import defaultdict

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

# To'g'ri import yo'li
from src.db.models import Booking, Admin
from src.db.enums import AdminRole, BookingStatus
from src.services.booking_service import status_label_uz


# --- O'zbekcha sanalar uchun lug'atlar ---
MONTHS_UZ = [
    "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
    "Iyul", "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"
]
WEEKDAYS_UZ = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]


def format_date_uz(date_obj: datetime.date) -> str:
    """Sanani o'zbek tilida formatlaydi (masalan, "5-Oktyabr, 2025-yil")."""
    month_name = MONTHS_UZ[date_obj.month - 1]
    return f"{date_obj.day}-{month_name}, {date_obj.year}-yil"


async def create_daily_digest(session: AsyncSession) -> str:
    """Ma'lumotlar bazasidan kunlik hisobotni oladi va formatlaydi."""
    today = datetime.date.today()

    bookings_query = await session.execute(
        select(Booking).where(Booking.date == today).options(selectinload(Booking.venue))
    )
    bookings_today = bookings_query.scalars().all()

    formatted_today_uz = format_date_uz(today)

    if not bookings_today:
        return (
            f"☀️ **Kunlik Hisobot ({formatted_today_uz})**\n\n"
            f"Bugun uchun band qilingan joylar yo'q. Barcha to'yxonalar bo'sh."
        )

    message_text = f"☀️ **Kunlik Hisobot ({formatted_today_uz})**\n\n"
    for booking in bookings_today:
        status_uz = status_label_uz(booking.status)
        message_text += (
            f"<b>📍 {booking.venue.name}:</b> {status_uz}\n"
            f"   - Mijoz: {booking.client_name}\n\n"
        )
    return message_text


async def create_weekly_digest(session: AsyncSession) -> str:
    """Haftalik hisobotni oladi va formatlaydi."""
    today = datetime.date.today()
    start_of_week = today - datetime.timedelta(days=today.weekday())
    end_of_week = start_of_week + datetime.timedelta(days=6)

    bookings_query = await session.execute(
        select(Booking).where(Booking.date.between(start_of_week, end_of_week)).options(
            selectinload(Booking.venue),
            selectinload(Booking.event_type)
        ).order_by(Booking.date)
    )
    bookings_this_week = bookings_query.scalars().all()

    # Sana diapazonini formatlash
    start_month_uz = MONTHS_UZ[start_of_week.month - 1][:3]
    end_month_uz = MONTHS_UZ[end_of_week.month - 1][:3]
    date_range_uz = f"{start_of_week.day}-{start_month_uz} dan {end_of_week.day}-{end_month_uz} gacha"

    if not bookings_this_week:
        return (
            f"🗓️ **Haftalik Hisobot ({date_range_uz})**\n\n"
            f"Ushbu hafta uchun band qilingan joylar yo'q."
        )

    bookings_by_day = defaultdict(list)
    for booking in bookings_this_week:
        bookings_by_day[booking.date].append(booking)

    message_text = f"🗓️ **Haftalik Hisobot ({date_range_uz})**\n\n"

    for date, day_bookings in sorted(bookings_by_day.items()):
        weekday_name_uz = WEEKDAYS_UZ[date.weekday()]
        month_name_uz = MONTHS_UZ[date.month - 1]

        message_text += f"<b><u>{weekday_name_uz}, {date.day}-{month_name_uz}</u></b>\n"
        for booking in day_bookings:
            message_text += f"  - {booking.venue.name}: {booking.event_type.name} ({booking.client_name})\n"
        message_text += "\n"

    return message_text


async def send_digest_to_owners(bot: Bot, session_maker: async_sessionmaker, digest_creator_func):
    """Hisobotni yaratadi va barcha adminlarga yuboradi."""
    async with session_maker() as session:
        digest_message = await digest_creator_func(session)

        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        owners = admins_query.scalars().all()

        for owner in owners:
            try:
                await bot.send_message(owner.user_id, digest_message)
            except Exception as e:
                print(f"Admin {owner.user_id} ga hisobot yuborishda xatolik: {e}")

async def create_daily_export_csv(session: AsyncSession) -> tuple[bytes | None, str]:
    """Kundalik buyurtmalar ro'yxatini CSV ko'rinishida generatsiya qiladi."""
    today = datetime.date.today()

    result = await session.execute(
        select(Booking)
        .where(Booking.date >= today, Booking.status == BookingStatus.BOOKED)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        .order_by(Booking.date)
    )
    bookings_to_export = result.scalars().all()

    if not bookings_to_export:
        return None, f"buyurtmalar_hisoboti_{today}.csv"

    string_io = io.StringIO()
    csv_writer = csv.writer(string_io)

    csv_writer.writerow([
        "Buyurtma ID", "Sana", "Holati", "To'yxona", 
        "Tadbir Turi", "Mijoz Ismi", "Mijoz Telefoni", "Mehmonlar Soni"
    ])

    for booking in bookings_to_export:
        status_uz = status_label_uz(booking.status)
        csv_writer.writerow([
            booking.id, booking.date, status_uz, booking.venue.name,
            booking.event_type.name, booking.client_name, 
            booking.client_phone, booking.guest_count
        ])

    return string_io.getvalue().encode('utf-8'), f"buyurtmalar_hisoboti_{today}.csv"

async def send_export_to_owners(bot: Bot, session_maker: async_sessionmaker):
    """CSV hisobotni yaratadi va barcha adminlarga yuboradi."""
    from aiogram.types import BufferedInputFile
    
    async with session_maker() as session:
        csv_bytes, filename = await create_daily_export_csv(session)
        
        if not csv_bytes:
            # Agar ma'lumot bo'lmasa xabar jo'natmaslik ham mumkin yoki "Ma'lumot yo'q" deb jo'natish mumkin
            return

        input_file = BufferedInputFile(file=csv_bytes, filename=filename)
        
        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        owners = admins_query.scalars().all()

        for owner in owners:
            try:
                await bot.send_document(
                    owner.user_id, 
                    document=input_file,
                    caption="Sizning avtomatik kundalik buyurtmalar hisobotingiz (17:00)."
                )
            except Exception as e:
                print(f"Admin {owner.user_id} ga eksport yuborishda xatolik: {e}")
