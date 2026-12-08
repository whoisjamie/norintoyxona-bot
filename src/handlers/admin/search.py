# FILE: src/handlers/admin/search.py
# (O'zbek tiliga tarjima qilingan versiya)

import datetime

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# To'g'ri import yo'llari
from src.db.models import Booking
from src.db.enums import BookingStatus
from src.handlers.admin.filters import IsAdmin
from src.services.booking_service import status_label_uz


class AdminSearch(StatesGroup):
    waiting_for_client_query = State()
    waiting_for_date_query = State()


admin_search_router = Router()


def get_admin_search_choice_keyboard() -> InlineKeyboardBuilder:
    """Qidiruv usulini tanlash uchun klaviaturani qaytaradi."""
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="👤 Mijoz bo'yicha", callback_data="admin_search_by_client"),
        InlineKeyboardButton(text="📅 Sana bo'yicha", callback_data="admin_search_by_date")
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel")
    )
    return builder


def format_search_results(bookings: list[Booking]) -> str:
    """Buyurtmalar ro'yxatini o'qiladigan matn formatiga o'tkazadi."""
    if not bookings:
        return "🚫 Sizning so'rovingizga mos buyurtmalar topilmadi."

    sorted_bookings = sorted(bookings, key=lambda b: b.date)

    message_text = "🔎 **Qidiruv Natijalari:**\n\n"
    for booking in sorted_bookings:
        status_uz = status_label_uz(booking.status)
        message_text += (
            f"<b>Buyurtma IDsi:</b> {booking.id}\n"
            f"  <b>To'yxona:</b> {booking.venue.name}\n"
            f"  <b>Sana:</b> {booking.date.strftime('%Y-%m-%d')}\n"
            f"  <b>Holati:</b> {status_uz}\n"
            f"  <b>Mijoz:</b> {booking.client_name} ({booking.client_phone})\n"
            f"  <b>Mehmonlar:</b> {booking.guest_count}\n\n"
        )
    return message_text


# --- Qidiruv Oqimi Ishlovchilari ---

@admin_search_router.callback_query(F.data == "admin_search", IsAdmin())
async def start_search(query: CallbackQuery):
    """Qidiruv jarayonini tanlovlar taklif qilish orqali boshlaydi."""
    await query.answer()
    keyboard = get_admin_search_choice_keyboard()
    await query.message.edit_text(
        "Buyurtmalarni qanday usulda qidirmoqchisiz?",
        reply_markup=keyboard.as_markup()
    )


@admin_search_router.callback_query(F.data == "admin_search_by_client", IsAdmin())
async def search_by_client_start(query: CallbackQuery, state: FSMContext):
    """Adminning mijoz ismi yoki telefon raqamini kiritishini so'raydi."""
    await query.answer()
    await state.set_state(AdminSearch.waiting_for_client_query)
    await query.message.edit_text("Iltimos, mijozning to'liq ismini yoki telefon raqamini kiriting:")


@admin_search_router.message(AdminSearch.waiting_for_client_query, IsAdmin())
async def process_client_search_query(message: Message, state: FSMContext, session: AsyncSession):
    """Adminning mijoz bo'yicha qidiruv so'rovini qayta ishlaydi."""
    search_pattern = f"%{message.text.strip()}%"
    db_query = select(Booking).where(
        or_(
            Booking.client_name.ilike(search_pattern),
            Booking.client_phone.ilike(search_pattern)
        )
    ).options(selectinload(Booking.venue))

    results = await session.execute(db_query)
    found_bookings = results.scalars().all()

    result_text = format_search_results(found_bookings)
    await message.answer(result_text)
    await state.clear()

    keyboard = get_admin_search_choice_keyboard()
    await message.answer("Yana qidirishni xohlaysizmi?", reply_markup=keyboard.as_markup())


@admin_search_router.callback_query(F.data == "admin_search_by_date", IsAdmin())
async def search_by_date_start(query: CallbackQuery, state: FSMContext):
    """Adminning qidiruv sanasini tanlashi uchun kalendarni ko'rsatadi."""
    await query.answer()
    await state.set_state(AdminSearch.waiting_for_date_query)

    calendar = CustomCalendar()
    await query.message.edit_text(
        "Buyurtmalarni ko'rish uchun kalendardan sanani tanlang:",
        reply_markup=await calendar.start_calendar()
    )


@admin_search_router.callback_query(AdminSearch.waiting_for_date_query, SimpleCalendarCallback.filter(), IsAdmin())
async def process_date_search_query(query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext, session: AsyncSession):
    """Adminning kalendardan tanlagan sanasini qayta ishlaydi."""
    calendar = CustomCalendar()
    selected, date = await calendar.process_selection(query, callback_data)

    if selected:
        search_date = date.date()
        db_query = select(Booking).where(Booking.date == search_date).options(selectinload(Booking.venue))
        results = await session.execute(db_query)
        found_bookings = results.scalars().all()

        # Oylarni o'zbek tilida chiqarish uchun
        from src.services.digests import MONTHS_UZ
        month_name = MONTHS_UZ[search_date.month - 1]
        formatted_date = f"{search_date.day}-{month_name}, {search_date.year}"

        result_text = f"🔎 **{formatted_date} sanasidagi buyurtmalar:**\n\n"
        result_text += format_search_results(found_bookings).replace("🔎 **Qidiruv Natijalari:**\n\n", "")

        await query.message.edit_text(result_text)
        await state.clear()

        keyboard = get_admin_search_choice_keyboard()
        await query.message.answer("Yana qidirishni xohlaysizmi?", reply_markup=keyboard.as_markup())
