# FILE: src/handlers/admin/monthly_view.py
# (O'zbek tiliga tarjima qilingan versiya)

import calendar
from datetime import date

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# To'g'ri import yo'llari
from src.db.models import Booking
from src.db.enums import BookingStatus
from src.handlers.admin.filters import IsAdmin
# O'zbekcha sanalar uchun lug'atlarni import qilish
from src.services.booking_service import status_label_uz
from src.services.digests import MONTHS_UZ, WEEKDAYS_UZ


class AdminMonthlyView(StatesGroup):
    waiting_for_month_selection = State()


admin_monthly_view_router = Router()


def format_monthly_results(bookings: list[Booking], selected_month: date) -> str:
    """Bir oylik buyurtmalar ro'yxatini formatlaydi."""
    month_name = MONTHS_UZ[selected_month.month - 1]
    formatted_month = f"{month_name} {selected_month.year}"

    if not bookings:
        return f"🗓️ **{formatted_month}** oyi uchun buyurtmalar topilmadi."

    sorted_bookings = sorted(bookings, key=lambda b: b.date)

    message_text = f"🗓️ **{formatted_month} oyidagi buyurtmalar:**\n\n"
    for booking in sorted_bookings:
        weekday_name = WEEKDAYS_UZ[booking.date.weekday()]
        month_name = MONTHS_UZ[booking.date.month - 1]

        # Format: "Shanba, 5-Okt"
        date_str = f"{weekday_name}, {booking.date.day}-{month_name[:3]}"
        status_uz = status_label_uz(booking.status)

        message_text += (
            f"<b>{date_str}:</b> {booking.venue.name} - {status_uz}\n"
            f"  - Mijoz: {booking.client_name}\n\n"
        )
    return message_text


@admin_monthly_view_router.callback_query(F.data == "admin_view_month", IsAdmin())
async def start_monthly_view(query: CallbackQuery, state: FSMContext):
    """Oylik ko'rish uchun kalendarni ko'rsatadi."""
    await query.answer()
    await state.set_state(AdminMonthlyView.waiting_for_month_selection)

    calendar_keyboard = CustomCalendar()
    await query.message.edit_text(
        "Ko'rmoqchi bo'lgan oyingizdan ixtiyoriy kunni tanlang:",
        reply_markup=await calendar_keyboard.start_calendar()
    )


@admin_monthly_view_router.callback_query(AdminMonthlyView.waiting_for_month_selection, SimpleCalendarCallback.filter(), IsAdmin())
async def process_month_selection(query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext, session: AsyncSession):
    """Tanlangan sanani qayta ishlaydi va o'sha oydagi barcha buyurtmalarni ko'rsatadi."""
    calendar_keyboard = CustomCalendar()
    selected, date_obj = await calendar_keyboard.process_selection(query, callback_data)

    if selected:
        selected_date = date_obj.date()

        first_day_of_month = selected_date.replace(day=1)
        _, last_day_num = calendar.monthrange(selected_date.year, selected_date.month)
        last_day_of_month = selected_date.replace(day=last_day_num)

        db_query = select(Booking).where(
            Booking.date.between(first_day_of_month, last_day_of_month)
        ).options(selectinload(Booking.venue)).order_by(Booking.date)

        results = await session.execute(db_query)
        bookings_in_month = results.scalars().all()

        result_text = format_monthly_results(bookings_in_month, selected_date)

        from src.handlers.admin.dashboard import get_back_to_admin_menu_keyboard
        keyboard = get_back_to_admin_menu_keyboard()

        await query.message.edit_text(result_text, reply_markup=keyboard.as_markup())
        await state.clear()
