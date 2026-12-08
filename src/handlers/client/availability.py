# FILE: src/handlers/client/availability.py
# (To'liq o'zbek tiliga o'girilgan versiya)

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from src.repositories.booking import BookingRepository
from sqlalchemy.ext.asyncio import AsyncSession
import datetime

# To'g'ri import yo'llari
from src.services.booking_service import BookingService


class CheckAvailability(StatesGroup):
    waiting_for_date_selection = State()


client_availability_router = Router()


@client_availability_router.callback_query(F.data.startswith("check_availability:"))
async def start_availability_check(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await state.set_state(CheckAvailability.waiting_for_date_selection)

    # Repo init
    booking_repo = BookingRepository(session)
    now = datetime.datetime.now()
    booked_days = await booking_repo.get_booked_day_numbers(venue_id, now.year, now.month)

    calendar = CustomCalendar()

    await query.message.delete()
    await query.message.answer(
        "Iltimos, kalendardan kerakli sanani tanlang:\n"
        "🔴 - Band, 🟢 - Bo'sh",
        reply_markup=await calendar.start_calendar(
            year=now.year,
            month=now.month,
            booked_days=booked_days
        )
    )
    await query.answer()


@client_availability_router.callback_query(CheckAvailability.waiting_for_date_selection, SimpleCalendarCallback.filter())
async def process_date_selection(query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext, session: AsyncSession):
    booking_repo = BookingRepository(session)
    user_data = await state.get_data()
    venue_id = user_data.get("venue_id")
    
    # 1. NAVIGATSIYA
    if callback_data.act == "change-month":
        new_year = int(callback_data.year)
        new_month = int(callback_data.month)
        
        booked_days = await booking_repo.get_booked_day_numbers(venue_id, new_year, new_month)
        
        calendar = CustomCalendar()
        
        new_markup = await calendar.start_calendar(
            year=new_year,
            month=new_month,
            booked_days=booked_days
        )
        if new_markup != query.message.reply_markup:
             await query.message.edit_reply_markup(reply_markup=new_markup)
        
        await query.answer()
        return

    # 2. SELECTION
    calendar = CustomCalendar()
    selected, date = await calendar.process_selection(query, callback_data)

    if selected:
        check_date = date.date()

        if not venue_id:
            await query.message.edit_text("Xatolik yuz berdi. Iltimos, /start buyrug'i yordamida qaytadan boshlang.")
            await state.clear()
            return

        service = BookingService(session)
        booking = await service.get_active_booking(venue_id, check_date)
        
        formatted_date_uz = check_date.strftime("%d.%m.%Y")


        if booking:
            status_uz = "BAND"
            response_text = f"❌ Ushbu to'yxona {formatted_date_uz} sanasida allaqachon <b>{status_uz}</b>."
            await query.message.edit_text(response_text)
        else:
            response_text = f"✅ Ajoyib! Ushbu to'yxona {formatted_date_uz} sanasida <b>BO'SH</b>."
            
            await query.message.edit_text(response_text)

        await state.clear()
