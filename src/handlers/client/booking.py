# FILE: src/handlers/client/booking.py
# (O'zbek tiliga tarjima qilingan versiya)

import datetime

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from aiogram.utils.keyboard import InlineKeyboardBuilder
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from src.repositories.booking import BookingRepository
from sqlalchemy.ext.asyncio import AsyncSession
import asyncio

# To'g'ri import yo'llari
from src.db.database import async_session_maker
from src.db.models import EventType, User
from src.db.enums import DepositMethod
from src.services.notifications import format_date_uz_notification
from src.services.pricing_service import PricingService, format_money_uz
from src.services.waitlist_service import (
    DateIsFreeError,
    WaitlistError,
    WaitlistService,
)
from src.services.booking_service import BookingConflictError, BookingRequest, BookingService
from src.services.notifications import notify_admins_deposit_submitted, notify_owners_new_booking


class BookingForm(StatesGroup):
    waiting_for_date = State()
    waiting_for_name = State()
    waiting_for_phone = State()
    waiting_for_guest_count = State()
    waiting_for_confirmation = State()
    waiting_for_deposit_amount = State()
    waiting_for_deposit_proof = State()


client_booking_router = Router()

# ... imports ...

@client_booking_router.callback_query(F.data.startswith("book_venue_direct:"))
async def start_booking_form(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    """Bosh menyudan kelgan to'yxona va tadbir turi kelgach, kalendarni ko'rsatish."""
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await query.answer()

    # Event turi tanlanganligini state'dan tekshirish
    user_data = await state.get_data()
    if not user_data.get("event_type_id"):
        # Agar yo'q bo'lsa (boshqa oqim orqali kelib qolgan bo'lsa), boshiga qaytarish
        await query.message.answer("Xatolik: Avval tadbir turini tanlashingiz kerak.")
        return

    # Booking Repository Initialization
    booking_repo = BookingRepository(session)

    # Hozirgi oy uchun band qilingan sanalarni olish
    now = datetime.datetime.now()
    booked_days = await booking_repo.get_booked_day_numbers(venue_id, now.year, now.month)

    calendar = CustomCalendar()

    await query.message.delete()

    # Qayta boshlash klayvialish qoshish
    markup = await calendar.start_calendar(year=now.year, month=now.month, booked_days=booked_days)
    markup.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Ortga (To'yxona tanlash)", callback_data="back_to_venue_list")])
    markup.inline_keyboard.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")])

    await query.message.answer(
        "Marhamat, kerakli sanani tanlang:\n🔴 - Band, 🟢 - Bo'sh / Bugun",
        reply_markup=markup
    )
    await state.set_state(BookingForm.waiting_for_date)


@client_booking_router.callback_query(BookingForm.waiting_for_date, SimpleCalendarCallback.filter())
async def process_booking_date_calendar(query: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext, session: AsyncSession):
    calendar = CustomCalendar()

    # Initialize Repo
    booking_repo = BookingRepository(session)
    user_data = await state.get_data()
    venue_id = user_data.get("venue_id")

    if callback_data.act == "change-month":
        new_year = int(callback_data.year)
        new_month = int(callback_data.month)

        # Yangi oy uchun band kunlarni olish
        booked_days = await booking_repo.get_booked_day_numbers(venue_id, new_year, new_month)

        calendar = CustomCalendar()

        new_markup = await calendar.start_calendar(
            year=new_year,
            month=new_month,
            booked_days=booked_days
        )
        new_markup.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Ortga (To'yxona tanlash)", callback_data="back_to_venue_list")])
        new_markup.inline_keyboard.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")])

        if new_markup != query.message.reply_markup:
             await query.message.edit_reply_markup(reply_markup=new_markup)

        await query.answer()
        return

    # Handle Selection
    selected, date = await calendar.process_selection(query, callback_data)

    if selected:
        booking_date = date.date()
        if booking_date <= datetime.date.today():
            await query.answer("Faqat kelajakdagi sanani band qilishingiz mumkin.", show_alert=True)
            return

        user_data = await state.get_data()
        venue_id = user_data.get("venue_id")
        service = BookingService(session)
        if not await service.is_date_available(venue_id, booking_date):
            # A taken date is a lead, not a dead end: offer the waitlist.
            await query.answer("Bu sana band.", show_alert=False)
            await _offer_waitlist(query, session, venue_id, booking_date)
            return

        await state.update_data(booking_date=booking_date.isoformat())

        # O'tish `waiting_for_name` bosqichiga, name ni so'rash
        user = await session.get(User, query.from_user.id)
        if user and user.full_name and user.phone_number:
            keyboard = InlineKeyboardBuilder()
            keyboard.add(
                InlineKeyboardButton(text=f"✅ {user.full_name} | {user.phone_number}", callback_data="use_saved_info")
            )
            keyboard.add(
                InlineKeyboardButton(text="✏️ Boshqa ma'lumot kiritish", callback_data="enter_new_info")
            )
            keyboard.adjust(1)
            keyboard.row(
                InlineKeyboardButton(text="⬅️ Ortga (Sana tanlash)", callback_data=f"book_venue_direct:{venue_id}"),
                InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
            )
            await query.message.edit_text(
                "Sizning ma'lumotlaringiz saqlangan. Ulardan foydalanamizmi?",
                reply_markup=keyboard.as_markup()
            )
        else:
            keyboard = InlineKeyboardBuilder()
            keyboard.row(
                InlineKeyboardButton(text="⬅️ Ortga (Sana tanlash)", callback_data=f"book_venue_direct:{venue_id}"),
                InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
            )
            await query.message.edit_text("Tushunarli. Ism-sharifingizni to'liq kiriting:", reply_markup=keyboard.as_markup())

        await state.set_state(BookingForm.waiting_for_name)



@client_booking_router.callback_query(BookingForm.waiting_for_name, F.data == "use_saved_info")
async def use_saved_info_handler(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    user = await session.get(User, query.from_user.id)
    if user:
        await state.update_data(client_name=user.full_name)
        await state.update_data(client_phone=user.phone_number)

        await query.answer("Saqlangan ma'lumotlar qabul qilindi!")

        keyboard = InlineKeyboardBuilder()
        keyboard.add(InlineKeyboardButton(text="100 gacha", callback_data="guest_count:100"))
        keyboard.add(InlineKeyboardButton(text="100-200", callback_data="guest_count:150"))
        keyboard.add(InlineKeyboardButton(text="200-300", callback_data="guest_count:250"))
        keyboard.add(InlineKeyboardButton(text="300-400", callback_data="guest_count:350"))
        keyboard.add(InlineKeyboardButton(text="400+", callback_data="guest_count:450"))
        keyboard.adjust(2)

        await query.message.edit_text(
            f"👤 Ism: {user.full_name}\n📞 Telefon: {user.phone_number}\n\nAjoyib. Taxminan nechta mehmon kutilmoqda? Quyidagi tugmalardan birini tanlang yoki yozib yuboring:",
            reply_markup=keyboard.as_markup()
        )
        await state.set_state(BookingForm.waiting_for_guest_count)
    else:
         await query.answer("Xatolik user topilmadi", show_alert=True)
         await query.message.edit_text("Ism-sharifingizni to'liq kiriting:")

@client_booking_router.callback_query(BookingForm.waiting_for_name, F.data == "enter_new_info")
async def enter_new_info_handler(query: CallbackQuery, state: FSMContext):
    await query.answer()
    await query.message.edit_text("Tushunarli. Ism-sharifingizni to'liq kiriting:")



@client_booking_router.message(BookingForm.waiting_for_name)
async def process_client_name(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("Iltimos, ism-sharifingizni to'liq kiriting.")
        return
    await state.update_data(client_name=message.text)

    phone_keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]
        ],
        resize_keyboard=True,
        one_time_keyboard=True
    )

    await message.answer(
        "Rahmat. Endi bog'lanish uchun telefon raqamingizni kiriting yoki quyidagi tugmani bosib yuboring:",
        reply_markup=phone_keyboard
    )
    await state.set_state(BookingForm.waiting_for_phone)


@client_booking_router.message(BookingForm.waiting_for_phone)
async def process_client_phone(message: Message, state: FSMContext):
    if message.contact:
        phone_number = message.contact.phone_number
    elif message.text:
        phone_number = message.text.strip()
    else:
        await message.answer("Iltimos, telefon raqamingizni matn ko'rinishida kiriting yoki pastdagi tugmani bosing.")
        return

    digits = "".join(ch for ch in phone_number if ch.isdigit())
    if len(digits) < 9:
        await message.answer("Telefon raqam juda qisqa ko'rinyapti. Iltimos, to'g'ri raqam kiriting.")
        return

    await state.update_data(client_phone=phone_number)

    remove_kb = ReplyKeyboardRemove()
    await message.answer("Raqam qabul qilindi.", reply_markup=remove_kb)

    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="100 gacha", callback_data="guest_count:100"))
    keyboard.add(InlineKeyboardButton(text="100-200", callback_data="guest_count:150"))
    keyboard.add(InlineKeyboardButton(text="200-300", callback_data="guest_count:250"))
    keyboard.add(InlineKeyboardButton(text="300-400", callback_data="guest_count:350"))
    keyboard.add(InlineKeyboardButton(text="400+", callback_data="guest_count:450"))
    keyboard.adjust(2)

    await message.answer("Ajoyib. Taxminan nechta mehmon kutilmoqda? Quyidagi tugmalardan birini tanlang yoki sonda kiritib yuboring:", reply_markup=keyboard.as_markup())
    await state.set_state(BookingForm.waiting_for_guest_count)

@client_booking_router.callback_query(BookingForm.waiting_for_guest_count, F.data.startswith("guest_count:"))
async def process_guest_count_callback(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    guest_count_val = int(query.data.split(":")[1])
    await state.update_data(guest_count=guest_count_val)
    await query.answer()
    await request_booking_confirmation(query.message, state, session, edit=True)

@client_booking_router.message(BookingForm.waiting_for_guest_count)
async def process_guest_count_message(message: Message, state: FSMContext, session: AsyncSession):
    try:
        guest_count = int(message.text)
    except ValueError:
        await message.answer("Iltimos, mehmonlar sonini raqam bilan to'g'ri kiriting.")
        return
    if guest_count <= 0:
        await message.answer("Mehmonlar soni 0 dan katta bo'lishi kerak.")
        return
    await state.update_data(guest_count=guest_count)
    await request_booking_confirmation(message, state, session, edit=False)


async def request_booking_confirmation(message: Message, state: FSMContext, session: AsyncSession, edit: bool = False):
    form_data = await state.get_data()

    from src.db.models import Venue, EventType
    venue_obj = await session.get(Venue, form_data.get("venue_id"))
    event_type_obj = await session.get(EventType, form_data.get("event_type_id"))

    venue_name = venue_obj.name if venue_obj else "Noma'lum"
    event_type_name = event_type_obj.name if event_type_obj else "Noma'lum"

    # Show the estimate before they commit — this is the number clients
    # currently have to phone and ask for.
    price_block = ""
    if venue_obj:
        booking_date = form_data.get("booking_date")
        guest_count = form_data.get("guest_count")
        quote = await PricingService(session).quote(
            venue_obj,
            date=datetime.date.fromisoformat(booking_date) if booking_date else None,
            guest_count=int(guest_count) if guest_count else None,
        )
        if quote:
            price_block = f"\n💰 <b>Narx:</b> {format_money_uz(quote.price_per_guest)} / kishi\n"
            if quote.total:
                price_block += f"💵 <b>Taxminiy summa:</b> {format_money_uz(quote.total)}\n"
            if quote.min_applied:
                price_block += "<i>Eng kam paket summasi qo'llandi.</i>\n"
            price_block += "<i>Yakuniy summa menejer bilan kelishiladi.</i>\n"

    text = (
        f"<b>Iltimos, ma'lumotlarni tasdiqlang:</b>\n\n"
        f"📍 <b>To'yxona:</b> {venue_name}\n"
        f"🎉 <b>Tadbir:</b> {event_type_name}\n"
        f"📅 <b>Sana:</b> {form_data.get('booking_date')}\n"
        f"👥 <b>Mehmonlar:</b> {form_data.get('guest_count')}\n"
        f"👤 <b>Ism:</b> {form_data.get('client_name')}\n"
        f"📞 <b>Telefon:</b> {form_data.get('client_phone')}\n"
        f"{price_block}\n"
        f"Barcha ma'lumotlar to'g'rimi?"
    )

    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="confirm_booking_final"),
        InlineKeyboardButton(text="❌ Bekor qilish", callback_data="back_to_main_menu")
    )

    if edit:
        await message.edit_text(text, reply_markup=keyboard.as_markup())
    else:
        await message.answer(text, reply_markup=keyboard.as_markup())
    await state.set_state(BookingForm.waiting_for_confirmation)


@client_booking_router.callback_query(BookingForm.waiting_for_confirmation, F.data == "confirm_booking_final")
async def finalize_booking(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    await query.answer()
    form_data = await state.get_data()

    booking_date_str = form_data.get("booking_date")
    booking_date = datetime.date.fromisoformat(booking_date_str) if booking_date_str else None

    service = BookingService(session)
    try:
        new_booking = await service.create_soft_hold(
            BookingRequest(
                venue_id=form_data.get("venue_id"),
                date=booking_date,
                event_type_id=form_data.get("event_type_id"),
                client_name=form_data.get("client_name"),
                client_phone=form_data.get("client_phone"),
                guest_count=form_data.get("guest_count"),
                client_telegram_id=query.from_user.id,
            )
        )
    except BookingConflictError:
        await query.message.edit_text(
            "Kechirasiz, bu sana hozirgina boshqa buyurtma bilan band qilindi. Iltimos, boshqa sana tanlang."
        )
        await state.clear()
        return

    # Update User Info
    user = await session.get(User, query.from_user.id)
    if user:
        user.full_name = form_data.get("client_name")
        user.phone_number = form_data.get("client_phone")
        session.add(user)
    else:
        # Should exist due to /start, but strictly creating if missing for robustness
        user = User(
            telegram_id=query.from_user.id,
            full_name=form_data.get("client_name"),
            phone_number=form_data.get("client_phone")
        )
        session.add(user)

    await session.commit()
    await session.refresh(new_booking)

    asyncio.create_task(
        notify_owners_new_booking(
            bot=query.bot,
            session_maker=async_session_maker,
            booking_id=new_booking.id
        )
    )

    hold_text = ""
    if new_booking.hold_expires_at:
        hold_text = f"\n\nSana vaqtincha saqlandi. Admin javob bermaguncha yoki muddat tugamaguncha boshqa mijozlar bu sanani tanlay olmaydi."

    await query.message.answer(
        "<b>So'rovingiz uchun tashakkur!</b>\n\n"
        "Sizning buyurtmangiz ko'rib chiqilmoqda. Menejerimiz tez orada tafsilotlarni tasdiqlash uchun siz bilan bog'lanadi."
        f"{hold_text}"
    )
    await state.clear()


@client_booking_router.callback_query(F.data.startswith("submit_deposit:"))
async def start_deposit_upload(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(deposit_booking_id=booking_id)
    await state.set_state(BookingForm.waiting_for_deposit_amount)
    await query.message.answer(
        "Depozit uchun qancha summa to'ladingiz? Iltimos, summani so'mda raqam bilan yozing.\n\n"
        "Masalan: 1000000"
    )
    await query.answer()


@client_booking_router.message(BookingForm.waiting_for_deposit_amount)
async def process_deposit_amount(message: Message, state: FSMContext):
    raw_amount = (message.text or "").strip()
    digits = "".join(ch for ch in raw_amount if ch.isdigit())
    if not digits:
        await message.answer("Iltimos, summani raqam bilan kiriting. Masalan: 1000000")
        return

    amount = int(digits)
    if amount <= 0:
        await message.answer("Summa 0 dan katta bo'lishi kerak.")
        return
    if amount > 1_000_000_000:
        await message.answer("Summa juda katta ko'rinyapti. Iltimos, to'g'ri summani kiriting.")
        return

    await state.update_data(deposit_paid_amount=amount)
    amount_text = f"{amount:,} so'm".replace(",", " ")
    await message.answer(
        f"Summa qabul qilindi: <b>{amount_text}</b>\n\n"
        "Endi to'lov muvaffaqiyatli o'tgani haqidagi skrinshotni rasm sifatida yuboring."
    )
    await state.set_state(BookingForm.waiting_for_deposit_proof)


@client_booking_router.message(BookingForm.waiting_for_deposit_proof, F.photo)
async def process_deposit_proof(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    booking_id = data.get("deposit_booking_id")
    paid_amount = data.get("deposit_paid_amount")
    if not booking_id:
        await message.answer("Buyurtma topilmadi. Iltimos, /start orqali qaytadan urinib ko'ring.")
        await state.clear()
        return
    if not paid_amount:
        await message.answer("Avval depozit summasini kiriting.")
        await state.set_state(BookingForm.waiting_for_deposit_amount)
        return

    file_id = message.photo[-1].file_id
    service = BookingService(session)
    try:
        booking = await service.submit_deposit_proof(
            booking_id,
            file_id,
            DepositMethod.TRANSFER,
            paid_amount=paid_amount,
        )
        await session.commit()
    except Exception:
        await session.rollback()
        await message.answer("Depozit skrinshotini qabul qilishda xatolik yuz berdi. Iltimos, admin bilan bog'laning.")
        await state.clear()
        return

    asyncio.create_task(
        notify_admins_deposit_submitted(
            bot=message.bot,
            session_maker=async_session_maker,
            booking_id=booking.id,
        )
    )
    amount_text = f"{paid_amount:,} so'm".replace(",", " ")
    await message.answer(
        f"✅ Depozit skrinshoti qabul qilindi.\n"
        f"<b>Ko'rsatilgan summa:</b> {amount_text}\n\n"
        "Admin tekshirgach, buyurtma holati yangilanadi."
    )
    await state.clear()


@client_booking_router.message(BookingForm.waiting_for_deposit_proof)
async def process_deposit_proof_invalid(message: Message):
    await message.answer("Iltimos, skrinshotni rasm sifatida yuboring.")


@client_booking_router.callback_query(F.data.startswith("deposit_in_person:"))
async def choose_in_person_deposit(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        booking = await service.declare_in_person_deposit(booking_id)
        await session.commit()
    except Exception:
        await session.rollback()
        await query.answer("Tanlovni saqlashda xatolik yuz berdi.", show_alert=True)
        return

    asyncio.create_task(
        notify_admins_deposit_submitted(
            bot=query.bot,
            session_maker=async_session_maker,
            booking_id=booking.id,
        )
    )
    await query.message.edit_text(
        "✅ Shaxsan depozit berish tanlovi qabul qilindi. Admin tasdiqlagach, buyurtmangiz yakuniy band qilinadi."
    )
    await query.answer()


# --- Navbat (waitlist) ---

async def _offer_waitlist(query: CallbackQuery, session: AsyncSession, venue_id: int, date):
    """Show the waitlist offer for a date that is already taken."""
    already = await WaitlistService(session).list_for_client(query.from_user.id)
    if any(e.venue_id == venue_id and e.date == date for e in already):
        await query.message.answer(
            f"⏳ Siz allaqachon <b>{format_date_uz_notification(date)}</b> sanasi uchun "
            f"navbatdasiz.\n\nSana bo'shasa, sizga darhol xabar beramiz."
        )
        return

    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(
            text="🔔 Navbatga yozilish",
            callback_data=f"waitlist_join:{venue_id}:{date.isoformat()}",
        )
    )
    keyboard.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu"))

    await query.message.answer(
        f"😔 <b>{format_date_uz_notification(date)}</b> sanasi allaqachon band.\n\n"
        f"Agar bu sana bo'shab qolsa, sizga birinchilardan bo'lib xabar berishimiz mumkin.\n"
        f"⚠️ Navbat sanani band qilmaydi — birinchi band qilgan mijoz oladi.",
        reply_markup=keyboard.as_markup(),
    )


@client_booking_router.callback_query(F.data.startswith("waitlist_join:"))
async def join_waitlist_handler(query: CallbackQuery, session: AsyncSession, state: FSMContext):
    _, venue_id_raw, date_raw = query.data.split(":")
    venue_id = int(venue_id_raw)
    date = datetime.date.fromisoformat(date_raw)

    user = await session.get(User, query.from_user.id)
    service = WaitlistService(session)
    try:
        await service.join(
            venue_id=venue_id,
            date=date,
            client_telegram_id=query.from_user.id,
            client_name=user.full_name if user else query.from_user.full_name,
            client_phone=user.phone_number if user else None,
        )
    except DateIsFreeError:
        # It freed up between rendering the offer and tapping it.
        await session.rollback()
        await query.answer("Bu sana endi bo'sh! Uni band qilishingiz mumkin.", show_alert=True)
        return
    except WaitlistError as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    await session.commit()
    await state.clear()
    await query.answer("Navbatga yozildingiz.", show_alert=True)
    await query.message.edit_text(
        f"🔔 <b>Navbatga yozildingiz</b>\n\n"
        f"<b>Sana:</b> {format_date_uz_notification(date)}\n\n"
        f"Bu sana bo'shashi bilan sizga xabar yuboramiz.\n"
        f"Navbatdan chiqish uchun \"📅 Mening buyurtmalarim\" bo'limiga kiring.",
        reply_markup=None,
    )


@client_booking_router.callback_query(F.data.startswith("waitlist_leave:"))
async def leave_waitlist_handler(query: CallbackQuery, session: AsyncSession):
    entry_id = int(query.data.split(":")[1])
    service = WaitlistService(session)
    try:
        await service.leave(entry_id, query.from_user.id)
    except WaitlistError as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    await session.commit()
    await query.answer("Navbatdan chiqdingiz.", show_alert=True)
    await query.message.edit_text("Siz navbatdan chiqdingiz.", reply_markup=None)
