# FILE: src/handlers/admin/manual_booking.py
# (O'zbek tiliga tarjima qilingan versiya)

import datetime

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# To'g'ri import yo'llari
from src.callbacks import EventTypeSelectCallback
from src.db.models import Booking, Venue
from src.db.enums import BookingStatus
from src.handlers.admin.filters import IsAdmin
from src.handlers.client.start import get_event_types_keyboard
from src.repositories.booking import BookingRepository
from src.services.booking_service import BookingService, now_utc


class AdminManualBooking(StatesGroup):
    waiting_for_venue = State()
    waiting_for_date = State()
    waiting_for_event_type = State()
    waiting_for_client_name = State()
    waiting_for_client_phone = State()
    waiting_for_guest_count = State()


admin_manual_booking_router = Router()


async def get_venue_choice_keyboard(session: AsyncSession) -> InlineKeyboardBuilder:
    """Adminning to'yxona tanlashi uchun klaviatura yaratadi."""
    builder = InlineKeyboardBuilder()
    venues = (await session.execute(select(Venue))).scalars().all()
    for venue in venues:
        builder.add(InlineKeyboardButton(text=venue.name, callback_data=f"admin_select_venue:{venue.id}"))
    builder.adjust(1)
    return builder


@admin_manual_booking_router.callback_query(F.data == "admin_add_booking", IsAdmin())
async def start_manual_booking(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Admin uchun buyurtma qo'shish jarayonini boshlaydi."""
    await query.answer()
    keyboard = await get_venue_choice_keyboard(session)
    await query.message.edit_text(
        "<b>1/6-qadam:</b> Qaysi to'yxonani band qilmoqchisiz?",
        reply_markup=keyboard.as_markup()
    )
    await state.set_state(AdminManualBooking.waiting_for_venue)


@admin_manual_booking_router.callback_query(AdminManualBooking.waiting_for_venue, F.data.startswith("admin_select_venue:"), IsAdmin())
async def process_manual_venue(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Tanlangan to'yxonani qayta ishlaydi va sanani tanlash uchun kalendarni ko'rsatadi."""
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await query.answer()

    # The venue is known here, so mark its taken dates — otherwise the admin
    # picks blind and only finds the conflict on submit.
    now = datetime.datetime.now()
    booked_days = await BookingRepository(session).get_booked_day_numbers(
        venue_id, now.year, now.month
    )

    calendar = CustomCalendar()
    await query.message.edit_text(
        "<b>2/6-qadam:</b> Yaxshi. Endi kalendardan buyurtma sanasini tanlang.\n"
        "🔴 - Band, 🟢 - Bo'sh",
        reply_markup=await calendar.start_calendar(
            year=now.year, month=now.month, booked_days=booked_days
        ),
    )
    await state.set_state(AdminManualBooking.waiting_for_date)


@admin_manual_booking_router.callback_query(AdminManualBooking.waiting_for_date, SimpleCalendarCallback.filter(), IsAdmin())
async def process_manual_date(query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext, session: AsyncSession):
    """Kalendardan tanlangan sanani qayta ishlaydi."""
    calendar = CustomCalendar()
    selected, date = await calendar.process_selection(query, callback_data)

    if selected:
        booking_date = date.date()

        user_data = await state.get_data()
        service = BookingService(session)
        if not await service.is_date_available(user_data["venue_id"], booking_date):
            await query.answer(f"Bu sana allaqachon band qilingan! Boshqa sanani tanlang.", show_alert=True)
            await query.message.edit_text(
                "<b>2/6-qadam:</b> Bu sana bo'sh emas. Iltimos, boshqasini tanlang.",
                reply_markup=await calendar.start_calendar()
            )
            return

        await state.update_data(booking_date=booking_date.isoformat())
        keyboard = await get_event_types_keyboard(session)
        await query.message.edit_text(
            "<b>3/6-qadam:</b> Tadbir turini tanlang:",
            reply_markup=keyboard.as_markup()
        )
        await state.set_state(AdminManualBooking.waiting_for_event_type)


@admin_manual_booking_router.callback_query(AdminManualBooking.waiting_for_event_type, EventTypeSelectCallback.filter(), IsAdmin())
async def process_manual_event_type(query: CallbackQuery, callback_data: EventTypeSelectCallback, state: FSMContext):
    await state.update_data(event_type_id=callback_data.event_type_id)
    await query.answer()
    await query.message.edit_text("<b>4/6-qadam:</b> Mijozning to'liq ism-sharifini kiriting:")
    await state.set_state(AdminManualBooking.waiting_for_client_name)


@admin_manual_booking_router.message(AdminManualBooking.waiting_for_client_name, IsAdmin())
async def process_manual_client_name(message: Message, state: FSMContext):
    await state.update_data(client_name=message.text)
    await message.answer("<b>5/6-qadam:</b> Mijozning telefon raqamini kiriting:")
    await state.set_state(AdminManualBooking.waiting_for_client_phone)


@admin_manual_booking_router.message(AdminManualBooking.waiting_for_client_phone, IsAdmin())
async def process_manual_client_phone(message: Message, state: FSMContext):
    await state.update_data(client_phone=message.text)
    await message.answer("<b>6/6-qadam:</b> Va nihoyat, nechta mehmon kutilmoqda?")
    await state.set_state(AdminManualBooking.waiting_for_guest_count)


@admin_manual_booking_router.message(AdminManualBooking.waiting_for_guest_count, IsAdmin())
async def process_manual_guest_count_and_save(message: Message, state: FSMContext, session: AsyncSession):
    try:
        guest_count = int(message.text)
    except ValueError:
        await message.answer("Iltimos, raqam bilan to'g'ri kiriting.")
        return

    form_data = await state.get_data()
    
    booking_date_str = form_data.get("booking_date")
    booking_date = datetime.date.fromisoformat(booking_date_str) if booking_date_str else None

    new_booking = Booking(
        venue_id=form_data.get("venue_id"), date=booking_date, status=BookingStatus.BOOKED,
        client_name=form_data.get("client_name"), client_phone=form_data.get("client_phone"),
        guest_count=guest_count, event_type_id=form_data.get("event_type_id"),
        confirmed_at=now_utc(),
    )

    session.add(new_booking)
    await session.commit()

    await message.answer(
        f"✅ **Buyurtma Muvaffaqiyatli Qo'shildi!**\n\n"
        f"<b>{new_booking.client_name}</b> uchun <b>{new_booking.date.strftime('%Y-%m-%d')}</b> sanasiga buyurtma "
        f"jadvalga qo'shildi."
    )
    await state.clear()

    from src.keyboards.admin import get_admin_dashboard_keyboard
    await message.answer("Boshqaruv Paneliga qaytish:", reply_markup=get_admin_dashboard_keyboard().as_markup())
