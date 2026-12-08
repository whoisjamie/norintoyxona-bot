from __future__ import annotations

import asyncio
from html import escape

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.database import async_session_maker
from src.db.enums import ACTIVE_BOOKING_STATUSES, BookingStatus
from src.db.models import Booking
from src.repositories.booking import BookingRepository
from src.services.waitlist_service import WaitlistService
from src.services.booking_service import BookingService, InvalidBookingTransitionError, status_label_uz
from src.services.notifications import notify_admins_cancellation_requested


client_my_bookings_router = Router()


class CancellationRequestForm(StatesGroup):
    waiting_for_reason = State()


@client_my_bookings_router.callback_query(F.data == "my_bookings")
async def show_my_bookings(query: CallbackQuery, session: AsyncSession, i18n: dict):
    await query.answer()

    booking_repo = BookingRepository(session)
    bookings = await booking_repo.get_user_bookings(query.from_user.id)
    waitlist_entries = await WaitlistService(session).list_for_client(query.from_user.id)

    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu"))

    if not bookings and not waitlist_entries:
        await query.message.edit_text(
            "Sizda hozircha buyurtmalar yo'q.",
            reply_markup=keyboard.as_markup(),
        )
        return

    text = "📅 <b>Mening buyurtmalarim</b>\n\n"

    inactive_statuses = {BookingStatus.DECLINED, BookingStatus.CANCELLED, BookingStatus.EXPIRED}
    for booking in bookings:
        status = BookingStatus(booking.status)
        status_emoji = "✅" if status == BookingStatus.BOOKED else "❌" if status in inactive_statuses else "⏳"
        text += (
            f"#{booking.id} | 📍 {booking.venue.name} | {booking.event_type.name}\n"
            f"Sana: {booking.date.strftime('%d.%m.%Y')}\n"
            f"Holat: {status_emoji} {status_label_uz(status)}\n"
            f"Mehmonlar: {booking.guest_count}\n"
        )
        text += "—\n"

        keyboard.row(
            InlineKeyboardButton(text=f"📄 #{booking.id} tafsilotlar", callback_data=f"client_booking_detail:{booking.id}")
        )

    if waitlist_entries:
        text += "\n🔔 <b>Navbatdagi sanalar</b>\n"
        text += "<i>Navbat sanani band qilmaydi — bo'shasa xabar beramiz.</i>\n\n"
        for entry in waitlist_entries:
            marker = "🎉 Bo'shadi!" if entry.notified_at else "⏳ Kutilmoqda"
            text += (
                f"📍 {entry.venue.name if entry.venue else '—'}\n"
                f"Sana: {entry.date.strftime('%d.%m.%Y')} — {marker}\n—\n"
            )
            keyboard.row(
                InlineKeyboardButton(
                    text=f"🔕 {entry.date.strftime('%d.%m')} navbatdan chiqish",
                    callback_data=f"waitlist_leave:{entry.id}",
                )
            )

    await query.message.edit_text(text, reply_markup=keyboard.as_markup())


@client_my_bookings_router.callback_query(F.data.startswith("client_booking_detail:"))
async def show_booking_detail(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    booking = await BookingRepository(session).get_user_booking_detail(query.from_user.id, booking_id)
    if not booking:
        await query.answer("Buyurtma topilmadi.", show_alert=True)
        return

    text, keyboard = _render_booking_detail(booking)
    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()


@client_my_bookings_router.callback_query(F.data.startswith("client_cancel_request:"))
async def show_cancel_request_confirmation(query: CallbackQuery):
    booking_id = int(query.data.split(":")[1])
    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(text="✅ Ha, so'rov yuborish", callback_data=f"client_cancel_confirm:{booking_id}"),
        InlineKeyboardButton(text="↩️ Ortga", callback_data=f"client_booking_detail:{booking_id}"),
    )
    await query.message.edit_text(
        f"🚫 <b>#{booking_id} buyurtmani bekor qilish so'rovi</b>\n\n"
        "Bu so'rov adminga yuboriladi. Admin tasdiqlamaguncha buyurtma sanasi band holatda qoladi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@client_my_bookings_router.callback_query(F.data.startswith("client_cancel_confirm:"))
async def ask_cancel_reason(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(cancel_booking_id=booking_id)
    await state.set_state(CancellationRequestForm.waiting_for_reason)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⏭ Sababsiz yuborish", callback_data="client_cancel_skip_reason"))
    keyboard.row(InlineKeyboardButton(text="↩️ Ortga", callback_data=f"client_booking_detail:{booking_id}"))
    await query.message.edit_text(
        f"🚫 <b>#{booking_id} bekor qilish sababi</b>\n\n"
        "Iltimos, qisqa sabab yozing. Masalan: Sana o'zgardi, mehmonlar soni o'zgardi, boshqa joy tanlandi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@client_my_bookings_router.message(CancellationRequestForm.waiting_for_reason)
async def submit_cancel_reason(message: Message, state: FSMContext, session: AsyncSession):
    reason = (message.text or "").strip()
    if len(reason) < 3:
        await message.answer("Iltimos, sababni kamida 3 ta belgi bilan yozing yoki sababsiz yuborish tugmasini bosing.")
        return
    if len(reason) > 500:
        await message.answer("Sabab juda uzun. Iltimos, 500 belgidan qisqaroq yozing.")
        return

    data = await state.get_data()
    booking_id = data.get("cancel_booking_id")
    await _submit_cancel_request(
        bot_message=message,
        state=state,
        session=session,
        booking_id=booking_id,
        client_telegram_id=message.from_user.id,
        reason=reason,
    )


@client_my_bookings_router.callback_query(CancellationRequestForm.waiting_for_reason, F.data == "client_cancel_skip_reason")
async def submit_cancel_without_reason(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    booking_id = data.get("cancel_booking_id")
    await _submit_cancel_request(
        bot_message=query,
        state=state,
        session=session,
        booking_id=booking_id,
        client_telegram_id=query.from_user.id,
        reason="Mijoz sabab kiritmadi.",
    )


async def _submit_cancel_request(
    bot_message: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    booking_id: int,
    client_telegram_id: int,
    reason: str,
):
    if not booking_id:
        await _answer_cancel_error(bot_message, "Buyurtma topilmadi. Iltimos, qaytadan urinib ko'ring.")
        await state.clear()
        return

    service = BookingService(session)
    try:
        booking = await service.request_cancellation(
            booking_id=booking_id,
            client_telegram_id=client_telegram_id,
            reason=reason,
        )
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await _answer_cancel_error(bot_message, str(e))
        await state.clear()
        return

    asyncio.create_task(
        notify_admins_cancellation_requested(
            bot=bot_message.bot,
            session_maker=async_session_maker,
            booking_id=booking.id,
        )
    )
    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtma tafsilotlari", callback_data=f"client_booking_detail:{booking.id}"))
    keyboard.row(InlineKeyboardButton(text="📅 Mening buyurtmalarim", callback_data="my_bookings"))
    text = "✅ Bekor qilish so'rovi adminga yuborildi. Javob berilgach sizga xabar keladi."
    if isinstance(bot_message, CallbackQuery):
        await bot_message.message.edit_text(text, reply_markup=keyboard.as_markup())
        await bot_message.answer()
    else:
        await bot_message.answer(text, reply_markup=keyboard.as_markup())


async def _answer_cancel_error(bot_message: Message | CallbackQuery, text: str):
    if isinstance(bot_message, CallbackQuery):
        await bot_message.answer(text, show_alert=True)
    else:
        await bot_message.answer(text)


def _render_booking_detail(booking: Booking) -> tuple[str, InlineKeyboardBuilder]:
    status = BookingStatus(booking.status)
    text = (
        f"📄 <b>Buyurtma #{booking.id}</b>\n\n"
        f"<b>To'yxona:</b> {escape(booking.venue.name)}\n"
        f"<b>Tadbir:</b> {escape(booking.event_type.name)}\n"
        f"<b>Sana:</b> {booking.date.strftime('%d.%m.%Y')}\n"
        f"<b>Holat:</b> {status_label_uz(status)}\n"
        f"<b>Mehmonlar:</b> {booking.guest_count or '-'}\n"
        f"<b>Ism:</b> {escape(booking.client_name)}\n"
        f"<b>Telefon:</b> {escape(booking.client_phone)}\n"
    )

    if booking.hold_expires_at:
        text += f"<b>Saqlash muddati:</b> {booking.hold_expires_at.strftime('%d.%m.%Y %H:%M')}\n"
    if booking.deposit_status and booking.deposit_status != "NOT_REQUESTED":
        text += f"<b>Depozit:</b> {escape(str(booking.deposit_status))}\n"
    if booking.deposit_deadline_at:
        text += f"<b>Depozit muddati:</b> {booking.deposit_deadline_at.strftime('%d.%m.%Y %H:%M')}\n"
    if booking.deposit_amount:
        amount_text = f"{booking.deposit_amount:,} so'm".replace(",", " ")
        text += f"<b>Tavsiya depozit:</b> {amount_text}\n"
    if booking.deposit_paid_amount:
        paid_amount_text = f"{booking.deposit_paid_amount:,} so'm".replace(",", " ")
        text += f"<b>Siz ko'rsatgan depozit:</b> {paid_amount_text}\n"

    visible_notes = [
        note for note in booking.booking_notes
        if note.visible_to_client and note.deleted_at is None
    ]
    if visible_notes:
        text += "\n<b>Menejer xabarlari:</b>\n"
        for note in visible_notes[:3]:
            created_at = note.created_at.strftime("%d.%m %H:%M") if note.created_at else ""
            edited = " (edited)" if note.edited_at else ""
            text += f"{created_at}{edited}: {escape(note.text[:350])}\n"
    elif booking.client_visible_notes:
        text += f"\n<b>Menejer xabari:</b>\n{escape(booking.client_visible_notes[-700:])}\n"

    timeline = [
        history for history in booking.status_history
        if history.visible_to_client or history.action not in {
            "admin_note_added",
            "admin_note_edited",
            "admin_note_deleted",
        }
    ]
    if timeline:
        text += "\n<b>Status timeline:</b>\n"
        for history in timeline[:6]:
            created_at = history.created_at.strftime("%d.%m %H:%M") if history.created_at else ""
            to_status = status_label_uz(history.to_status) if history.to_status else history.action
            note_text = f" - {escape(history.note[:120])}" if history.note and history.visible_to_client else ""
            text += f"{created_at} | {to_status}{note_text}\n"

    keyboard = InlineKeyboardBuilder()
    if status == BookingStatus.DEPOSIT_PENDING:
        keyboard.row(
            InlineKeyboardButton(text="💳 Skrinshot yuborish", callback_data=f"submit_deposit:{booking.id}"),
            InlineKeyboardButton(text="🤝 Shaxsan beraman", callback_data=f"deposit_in_person:{booking.id}"),
        )
    if status in ACTIVE_BOOKING_STATUSES and status != BookingStatus.CANCELLATION_REQUESTED:
        keyboard.row(InlineKeyboardButton(text="🚫 Bekor qilish so'rash", callback_data=f"client_cancel_request:{booking.id}"))
    elif status == BookingStatus.CANCELLATION_REQUESTED:
        text += "\nBekor qilish so'rovi admin tekshiruvida.\n"

    keyboard.row(InlineKeyboardButton(text="📅 Mening buyurtmalarim", callback_data="my_bookings"))
    keyboard.row(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu"))
    return text, keyboard
