# FILE: src/handlers/admin/actions.py
# (O'zbek tiliga tarjima qilingan versiya)

from __future__ import annotations

import datetime
from html import escape

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# To'g'ri import yo'llari
from src.db.enums import BookingStatus
from src.db.models import Booking, BookingNote
from src.keyboards.custom_calendar import CustomCalendar, SimpleCalendarCallback
from src.repositories.booking import BookingRepository
from src.services.admin_audit import audit_booking_change, snapshot_booking, snapshot_booking_by_id
# O'zbekcha sanalarni formatlash uchun
from src.services.booking_service import BookingConflictError, BookingService, InvalidBookingTransitionError, status_label_uz
from src.services.notifications import (
    format_date_uz_notification,
    notify_client_of_status_change,
    send_booking_receipt_pdf,
)
from src.handlers.admin.filters import IsAdmin


admin_actions_router = Router()


class AdminBookingAction(StatesGroup):
    waiting_for_reschedule_date = State()
    waiting_for_reschedule_reason = State()
    waiting_for_cancel_reason = State()
    waiting_for_admin_note = State()
    waiting_for_client_message = State()
    waiting_for_edit_note = State()


CLIENT_MESSAGE_TEMPLATES = {
    "deposit": "Depozit bo'yicha savolingiz bo'lsa, shu chat orqali yozishingiz mumkin. Menejer siz bilan bog'lanadi.",
    "contact": "Iltimos, qo'shimcha tafsilotlar uchun menejer bilan bog'laning.",
    "thanks": "Murojaatingiz uchun rahmat. Buyurtmangiz bo'yicha ma'lumotlar tekshirilyapti.",
}



# --- Buyurtmani Tasdiqlash Uchun Handler ---
@admin_actions_router.callback_query(F.data.startswith("owner_confirm_booking:"), IsAdmin())
async def confirm_booking(query: CallbackQuery, session: AsyncSession):
    """Adminning dastlabki tasdiqlashi: mijozga depozit yo'riqnomasini yuboradi."""
    booking_id = int(query.data.split(":")[1])

    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.request_deposit(booking_id, actor_telegram_id=query.from_user.id)
        await audit_booking_change(session, query.from_user.id, "deposit_requested", old_snapshot, booking)
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    booking_result = await session.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
    )
    booking = booking_result.scalar_one()

    await notify_client_of_status_change(query.bot, booking)

    await query.answer("Depozit yo'riqnomasi mijozga yuborildi.", show_alert=True)
    original_message = query.message.text
    admin_who_confirmed = query.from_user.full_name
    new_text = original_message + f"\n\n<b>💳 {admin_who_confirmed} tomonidan depozit so'raldi</b>"
    await query.message.edit_text(new_text, reply_markup=None)


# --- Buyurtmani Rad Etish Uchun Handler ---
@admin_actions_router.callback_query(F.data.startswith("owner_decline_booking:"), IsAdmin())
async def decline_booking(query: CallbackQuery, session: AsyncSession):
    """Adminning 'Rad etish' tugmasini bosishini qayta ishlaydi."""
    booking_id = int(query.data.split(":")[1])

    booking_query = await session.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
    )
    booking = booking_query.scalar_one_or_none()

    if not booking:
        await query.answer("Xatolik: Buyurtma mavjud emas.", show_alert=True)
        return

    service = BookingService(session)
    try:
        old_snapshot = snapshot_booking(booking)
        booking = await service.decline(booking_id, actor_telegram_id=query.from_user.id)
        await audit_booking_change(session, query.from_user.id, "booking_declined", old_snapshot, booking)
        await session.commit()
    except InvalidBookingTransitionError as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    await notify_client_of_status_change(query.bot, booking)
    await query.answer("Buyurtma so'rovi rad etildi.", show_alert=True)

    original_message = query.message.text
    admin_who_declined = query.from_user.full_name
    new_text = original_message + f"\n\n<b>❌ {admin_who_declined} tomonidan Rad etildi</b>"

    await query.message.edit_text(new_text, reply_markup=None)


@admin_actions_router.callback_query(F.data.startswith("admin_approve_deposit:"), IsAdmin())
async def approve_deposit(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.approve_deposit_and_confirm(booking_id, actor_telegram_id=query.from_user.id)
        await audit_booking_change(session, query.from_user.id, "deposit_approved_booking_confirmed", old_snapshot, booking)
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    booking_result = await session.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
    )
    booking = booking_result.scalar_one()
    booking.event_type_name = booking.event_type.name if booking.event_type else "Noma'lum"

    await notify_client_of_status_change(query.bot, booking)
    await _send_booking_pdf(query, booking)
    await query.answer("Depozit tasdiqlandi va buyurtma band qilindi.", show_alert=True)
    if query.message.photo:
        await query.message.edit_caption(
            caption=(query.message.caption or "") + "\n\n<b>✅ Depozit tasdiqlandi, buyurtma band qilindi</b>",
            reply_markup=None,
        )
    else:
        await query.message.edit_text(
            (query.message.text or "") + "\n\n<b>✅ Depozit tasdiqlandi, buyurtma band qilindi</b>",
            reply_markup=None,
        )


@admin_actions_router.callback_query(F.data.startswith("admin_reject_deposit:"), IsAdmin())
async def reject_deposit(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.reject_deposit(booking_id, actor_telegram_id=query.from_user.id)
        await audit_booking_change(session, query.from_user.id, "deposit_rejected", old_snapshot, booking)
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    if booking.client_telegram_id:
        await query.bot.send_message(
            booking.client_telegram_id,
            "❌ Depozit skrinshoti tasdiqlanmadi. Iltimos, to'g'ri skrinshot yuboring yoki menejer bilan bog'laning.",
        )
    await query.answer("Depozit rad etildi.", show_alert=True)
    if query.message.photo:
        await query.message.edit_caption(
            caption=(query.message.caption or "") + "\n\n<b>❌ Depozit rad etildi</b>",
            reply_markup=None,
        )
    else:
        await query.message.edit_text((query.message.text or "") + "\n\n<b>❌ Depozit rad etildi</b>", reply_markup=None)


@admin_actions_router.callback_query(F.data.startswith("admin_mark_in_person_deposit:"), IsAdmin())
async def mark_in_person_deposit(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.mark_in_person_deposit(booking_id, actor_telegram_id=query.from_user.id)
        await audit_booking_change(session, query.from_user.id, "in_person_deposit_confirmed", old_snapshot, booking)
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    booking_result = await session.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
    )
    booking = booking_result.scalar_one()
    booking.event_type_name = booking.event_type.name if booking.event_type else "Noma'lum"
    await notify_client_of_status_change(query.bot, booking)
    await _send_booking_pdf(query, booking)
    await query.answer("Shaxsan depozit tasdiqlandi va buyurtma band qilindi.", show_alert=True)
    await query.message.edit_text(
        (query.message.text or "") + "\n\n<b>✅ Shaxsan depozit tasdiqlandi, buyurtma band qilindi</b>",
        reply_markup=None,
    )


@admin_actions_router.callback_query(F.data.startswith("admin_reschedule_booking:"), IsAdmin())
async def start_reschedule_booking(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    booking = await session.get(Booking, booking_id, options=[selectinload(Booking.venue)])
    if not booking:
        await query.answer("Buyurtma topilmadi.", show_alert=True)
        return

    now = datetime.datetime.now()
    booked_days = await BookingRepository(session).get_booked_day_numbers(booking.venue_id, now.year, now.month)
    calendar = CustomCalendar()
    markup = await calendar.start_calendar(year=now.year, month=now.month, booked_days=booked_days)
    markup.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking.id}")])

    await state.update_data(admin_action_booking_id=booking.id)
    await state.set_state(AdminBookingAction.waiting_for_reschedule_date)
    await query.message.edit_text(
        f"📅 <b>#{booking.id} buyurtma sanasini o'zgartirish</b>\n\n"
        f"Hozirgi sana: {booking.date.strftime('%d.%m.%Y')}\n"
        "Yangi bo'sh sanani tanlang:",
        reply_markup=markup,
    )
    await query.answer()


@admin_actions_router.callback_query(
    AdminBookingAction.waiting_for_reschedule_date,
    SimpleCalendarCallback.filter(),
    IsAdmin(),
)
async def process_reschedule_date(
    query: CallbackQuery,
    callback_data: SimpleCalendarCallback,
    state: FSMContext,
    session: AsyncSession,
):
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    booking = await session.get(Booking, booking_id)
    if not booking:
        await state.clear()
        await query.answer("Buyurtma topilmadi.", show_alert=True)
        return

    calendar = CustomCalendar()
    if callback_data.act == "change-month":
        new_year = int(callback_data.year)
        new_month = int(callback_data.month)
        booked_days = await BookingRepository(session).get_booked_day_numbers(booking.venue_id, new_year, new_month)
        markup = await calendar.start_calendar(year=new_year, month=new_month, booked_days=booked_days)
        markup.inline_keyboard.append([InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking.id}")])
        await query.message.edit_reply_markup(reply_markup=markup)
        await query.answer()
        return

    selected, selected_date = await calendar.process_selection(query, callback_data)
    if not selected:
        await query.answer()
        return

    new_date = selected_date.date()
    await state.update_data(reschedule_new_date=new_date.isoformat())
    await state.set_state(AdminBookingAction.waiting_for_reschedule_reason)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⏭ Sababsiz davom etish", callback_data="admin_reschedule_skip_reason"))
    keyboard.row(InlineKeyboardButton(text="⬅️ Sanani qayta tanlash", callback_data=f"admin_reschedule_booking:{booking.id}"))
    await query.message.edit_text(
        f"📅 <b>#{booking.id} sana o'zgarishi</b>\n\n"
        f"Yangi sana: {new_date.strftime('%d.%m.%Y')}\n\n"
        "Mijozga ko'rinadigan sabab yoki izoh yozing. Masalan: Mijoz bilan kelishilgan yangi sana.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.message(AdminBookingAction.waiting_for_reschedule_reason, IsAdmin())
async def process_reschedule_reason(message: Message, state: FSMContext, session: AsyncSession):
    reason = (message.text or "").strip()
    if len(reason) < 3:
        await message.answer("Iltimos, sababni kamida 3 ta belgi bilan yozing yoki sababsiz davom etish tugmasini bosing.")
        return
    if len(reason) > 500:
        await message.answer("Sabab juda uzun. Iltimos, 500 belgidan qisqaroq yozing.")
        return

    await _finalize_reschedule(message, state, session, message.from_user.id, reason)


@admin_actions_router.callback_query(AdminBookingAction.waiting_for_reschedule_reason, F.data == "admin_reschedule_skip_reason", IsAdmin())
async def process_reschedule_without_reason(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    await _finalize_reschedule(query, state, session, query.from_user.id, "Admin tomonidan sana o'zgartirildi.")


async def _finalize_reschedule(
    event: Message | CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    admin_telegram_id: int,
    reason: str,
) -> None:
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    new_date_raw = data.get("reschedule_new_date")
    if not booking_id or not new_date_raw:
        await _answer_reschedule_error(event, "Sana tanlovi topilmadi. Iltimos, qaytadan urinib ko'ring.")
        await state.clear()
        return

    new_date = datetime.date.fromisoformat(new_date_raw)
    booking = await session.get(Booking, booking_id)
    if not booking:
        await _answer_reschedule_error(event, "Buyurtma topilmadi.")
        await state.clear()
        return

    service = BookingService(session)
    try:
        old_snapshot = snapshot_booking(booking)
        booking = await service.reschedule(
            booking_id,
            new_date,
            reason=reason,
            actor_telegram_id=admin_telegram_id,
        )
        await audit_booking_change(
            session,
            admin_telegram_id,
            "booking_rescheduled",
            old_snapshot,
            booking,
            note=f"New date: {new_date.isoformat()}; reason: {reason}",
        )
        await session.commit()
    except BookingConflictError:
        await session.rollback()
        await _answer_reschedule_error(event, "Bu sana allaqachon band.")
        return
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await _answer_reschedule_error(event, str(e))
        await state.clear()
        return

    booking = await _reload_booking(session, booking.id)
    if booking.client_telegram_id:
        await event.bot.send_message(
            booking.client_telegram_id,
            f"📅 <b>Buyurtma sanasi o'zgartirildi.</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Yangi sana:</b> {format_date_uz_notification(booking.date)}\n"
            f"<b>Sabab:</b> {escape(reason)}",
        )

    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking.id}"))
    success_text = (
        f"✅ #{booking.id} buyurtma sanasi {booking.date.strftime('%d.%m.%Y')} ga o'zgartirildi.\n\n"
        f"Sabab: {escape(reason)}"
    )
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(success_text, reply_markup=keyboard.as_markup())
        await event.answer("Sana o'zgartirildi.")
    else:
        await event.answer(success_text, reply_markup=keyboard.as_markup())


async def _answer_reschedule_error(event: Message | CallbackQuery, text: str) -> None:
    if isinstance(event, CallbackQuery):
        await event.answer(text, show_alert=True)
    else:
        await event.answer(text)


@admin_actions_router.callback_query(F.data.startswith("admin_cancel_booking:"), IsAdmin())
async def start_admin_cancel_booking(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(admin_action_booking_id=booking_id)
    await state.set_state(AdminBookingAction.waiting_for_cancel_reason)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
    await query.message.edit_text(
        f"🚫 <b>#{booking_id} buyurtmani bekor qilish</b>\n\n"
        "Mijozga ko'rinadigan sababni yozing. Masalan: Sana bo'yicha kelishuv bekor qilindi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.message(AdminBookingAction.waiting_for_cancel_reason, IsAdmin())
async def process_admin_cancel_reason(message: Message, state: FSMContext, session: AsyncSession):
    reason = (message.text or "").strip()
    if len(reason) < 3:
        await message.answer("Iltimos, bekor qilish sababini kamida 3 ta belgi bilan yozing.")
        return

    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.cancel(booking_id, reason=reason, actor_telegram_id=message.from_user.id)
        await audit_booking_change(
            session,
            message.from_user.id,
            "booking_cancelled",
            old_snapshot,
            booking,
            note=reason,
        )
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await message.answer(str(e))
        await state.clear()
        return

    booking = await _reload_booking(session, booking.id)
    await notify_client_of_status_change(message.bot, booking)
    await message.answer(f"✅ #{booking.id} buyurtma bekor qilindi.")
    await state.clear()


@admin_actions_router.callback_query(F.data.startswith("admin_approve_cancel:"), IsAdmin())
async def approve_cancellation_request(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.cancel(
            booking_id,
            reason="Mijoz so'rovi asosida bekor qilindi.",
            actor_telegram_id=query.from_user.id,
        )
        await audit_booking_change(
            session,
            query.from_user.id,
            "cancellation_request_approved",
            old_snapshot,
            booking,
            note="Mijoz so'rovi asosida bekor qilindi.",
        )
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    booking = await _reload_booking(session, booking.id)
    await notify_client_of_status_change(query.bot, booking)
    await query.answer("Buyurtma bekor qilindi.", show_alert=True)
    await query.message.edit_text(
        (query.message.text or query.message.caption or "") + "\n\n<b>✅ Bekor qilish so'rovi tasdiqlandi</b>",
        reply_markup=None,
    )


@admin_actions_router.callback_query(F.data.startswith("admin_reject_cancel:"), IsAdmin())
async def reject_cancellation_request(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking = await service.reject_cancellation(
            booking_id,
            reason="Bekor qilish so'rovi rad etildi.",
            actor_telegram_id=query.from_user.id,
        )
        await audit_booking_change(
            session,
            query.from_user.id,
            "cancellation_request_rejected",
            old_snapshot,
            booking,
            note="Bekor qilish so'rovi rad etildi.",
        )
        await session.commit()
    except (InvalidBookingTransitionError, ValueError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    booking = await _reload_booking(session, booking.id)
    if booking.client_telegram_id:
        await query.bot.send_message(
            booking.client_telegram_id,
            f"↩️ <b>Bekor qilish so'rovingiz rad etildi.</b>\n\n"
            f"<b>Buyurtma:</b> #{booking.id}\n"
            f"<b>Holat:</b> {status_label_uz(booking.status)}\n"
            f"Menejer buyurtmani amalda qoldirdi.",
        )
    await query.answer("Bekor qilish so'rovi rad etildi.", show_alert=True)
    await query.message.edit_text(
        (query.message.text or query.message.caption or "") + "\n\n<b>↩️ Bekor qilish so'rovi rad etildi</b>",
        reply_markup=None,
    )


@admin_actions_router.callback_query(F.data.startswith("admin_add_note:"), IsAdmin())
async def start_admin_note(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(admin_action_booking_id=booking_id)
    await state.set_state(AdminBookingAction.waiting_for_admin_note)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
    await query.message.edit_text(
        f"🔒 <b>#{booking_id} uchun admin izoh</b>\n\n"
        "Bu izoh faqat adminlarga ko'rinadi. Matnni yuboring:",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.message(AdminBookingAction.waiting_for_admin_note, IsAdmin())
async def process_admin_note(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking_note = await service.add_admin_note(
            booking_id,
            message.text or "",
            actor_telegram_id=message.from_user.id,
        )
        booking = await _reload_booking(session, booking_note.booking_id)
        await audit_booking_change(
            session,
            message.from_user.id,
            "admin_note_added",
            old_snapshot,
            booking,
            note=(message.text or "").strip(),
        )
        await session.commit()
    except (ValueError, InvalidBookingTransitionError) as e:
        await session.rollback()
        await message.answer(str(e))
        return

    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking.id}"))
    keyboard.row(InlineKeyboardButton(text="🗂 Izohlarni boshqarish", callback_data=f"admin_manage_notes:{booking.id}"))
    await message.answer(
        f"✅ #{booking.id} uchun admin izoh #{booking_note.id} saqlandi.",
        reply_markup=keyboard.as_markup(),
    )


@admin_actions_router.callback_query(F.data.startswith("admin_message_client:"), IsAdmin())
async def start_client_message(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(admin_action_booking_id=booking_id)
    keyboard = InlineKeyboardBuilder()
    for template_key, template_text in CLIENT_MESSAGE_TEMPLATES.items():
        keyboard.row(
            InlineKeyboardButton(
                text=f"📌 {template_key}",
                callback_data=f"admin_client_msg_template:{booking_id}:{template_key}",
            )
        )
    keyboard.row(InlineKeyboardButton(text="✍️ Boshqa xabar yozish", callback_data=f"admin_client_msg_custom:{booking_id}"))
    keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
    await query.message.edit_text(
        f"👁 <b>#{booking_id} mijoziga xabar</b>\n\n"
        "Tayyor shablonni tanlang yoki yangi xabar yozing. Xabar yuborishdan oldin preview ko'rsatiladi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.callback_query(F.data.startswith("admin_client_msg_custom:"), IsAdmin())
async def start_custom_client_message(query: CallbackQuery, state: FSMContext):
    booking_id = int(query.data.split(":")[1])
    await state.update_data(admin_action_booking_id=booking_id)
    await state.set_state(AdminBookingAction.waiting_for_client_message)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⬅️ Shablonlarga qaytish", callback_data=f"admin_message_client:{booking_id}"))
    await query.message.edit_text(
        f"✍️ <b>#{booking_id} mijoziga xabar</b>\n\nMatnni yuboring:",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.callback_query(F.data.startswith("admin_client_msg_template:"), IsAdmin())
async def preview_template_client_message(query: CallbackQuery, state: FSMContext):
    _, booking_id, template_key = query.data.split(":", 2)
    message_text = CLIENT_MESSAGE_TEMPLATES.get(template_key)
    if not message_text:
        await query.answer("Shablon topilmadi.", show_alert=True)
        return

    await state.update_data(
        admin_action_booking_id=int(booking_id),
        pending_client_message=message_text,
    )
    await _show_client_message_preview(query.message, int(booking_id), message_text, edit=True)
    await query.answer()


@admin_actions_router.message(AdminBookingAction.waiting_for_client_message, IsAdmin())
async def process_client_message(message: Message, state: FSMContext):
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    message_text = (message.text or "").strip()
    if len(message_text) < 2:
        await message.answer("Xabar juda qisqa. Iltimos, aniqroq matn yuboring.")
        return
    if len(message_text) > 1500:
        await message.answer("Xabar juda uzun. Iltimos, 1500 belgidan qisqaroq yozing.")
        return

    await state.update_data(pending_client_message=message_text)
    await _show_client_message_preview(message, booking_id, message_text)


@admin_actions_router.callback_query(F.data == "admin_client_msg_cancel", IsAdmin())
async def cancel_client_message_preview(query: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
    await query.message.edit_text(
        "Xabar yuborish bekor qilindi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.callback_query(F.data == "admin_client_msg_confirm", IsAdmin())
async def confirm_client_message(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    booking_id = data.get("admin_action_booking_id")
    message_text = data.get("pending_client_message")
    if not booking_id or not message_text:
        await query.answer("Preview muddati tugagan. Iltimos, qaytadan urinib ko'ring.", show_alert=True)
        await state.clear()
        return

    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        booking_note = await service.add_client_visible_message(
            booking_id,
            message_text,
            actor_telegram_id=query.from_user.id,
        )
        booking = await _reload_booking(session, booking_note.booking_id)
        await audit_booking_change(
            session,
            query.from_user.id,
            "client_message_sent",
            old_snapshot,
            booking,
            note=message_text,
        )
        await session.commit()
    except (ValueError, InvalidBookingTransitionError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    if booking.client_telegram_id:
        await query.bot.send_message(
            booking.client_telegram_id,
            f"💬 <b>Menejerdan xabar</b>\n\n"
            f"<b>Buyurtma:</b> #{booking.id}\n"
            f"<b>To'yxona:</b> {escape(booking.venue.name)}\n\n"
            f"{escape(message_text)}",
        )

    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking.id}"))
    keyboard.row(InlineKeyboardButton(text="🗂 Izohlarni boshqarish", callback_data=f"admin_manage_notes:{booking.id}"))
    await query.message.edit_text(
        f"✅ #{booking.id} mijoziga xabar #{booking_note.id} yuborildi va saqlandi.",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.callback_query(F.data.startswith("admin_manage_notes:"), IsAdmin())
async def manage_booking_notes(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    service = BookingService(session)
    notes = await service.get_booking_notes(booking_id)

    keyboard = InlineKeyboardBuilder()
    if not notes:
        keyboard.row(InlineKeyboardButton(text="🔒 Admin izoh qo'shish", callback_data=f"admin_add_note:{booking_id}"))
        keyboard.row(InlineKeyboardButton(text="👁 Mijozga xabar", callback_data=f"admin_message_client:{booking_id}"))
        keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
        await query.message.edit_text(
            f"🗂 <b>#{booking_id} izohlari</b>\n\nHozircha izoh yoki xabar yo'q.",
            reply_markup=keyboard.as_markup(),
        )
        await query.answer()
        return

    text = f"🗂 <b>#{booking_id} izohlari</b>\n\n"
    for note in notes[:10]:
        kind = "👁 Mijoz" if note.visible_to_client else "🔒 Admin"
        edited = " (edited)" if note.edited_at else ""
        created_at = note.created_at.strftime("%d.%m %H:%M") if note.created_at else ""
        text += f"#{note.id} | {kind} | {created_at}{edited}\n{escape(note.text[:220])}\n\n"
        keyboard.row(
            InlineKeyboardButton(text=f"✏️ #{note.id}", callback_data=f"admin_edit_note:{note.id}"),
            InlineKeyboardButton(text=f"🗑 #{note.id}", callback_data=f"admin_delete_note:{note.id}"),
        )

    keyboard.row(
        InlineKeyboardButton(text="🔒 Admin izoh qo'shish", callback_data=f"admin_add_note:{booking_id}"),
        InlineKeyboardButton(text="👁 Mijozga xabar", callback_data=f"admin_message_client:{booking_id}"),
    )
    keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))
    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()


@admin_actions_router.callback_query(F.data.startswith("admin_edit_note:"), IsAdmin())
async def start_edit_note(query: CallbackQuery, state: FSMContext, session: AsyncSession):
    note_id = int(query.data.split(":")[1])
    note = await session.get(BookingNote, note_id)
    if not note or note.deleted_at:
        await query.answer("Izoh topilmadi.", show_alert=True)
        return

    await state.update_data(edit_note_id=note.id, admin_action_booking_id=note.booking_id)
    await state.set_state(AdminBookingAction.waiting_for_edit_note)
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⬅️ Izohlarga qaytish", callback_data=f"admin_manage_notes:{note.booking_id}"))
    await query.message.edit_text(
        f"✏️ <b>#{note.id} izohni tahrirlash</b>\n\n"
        f"Hozirgi matn:\n{escape(note.text)}\n\n"
        "Yangi matnni yuboring:",
        reply_markup=keyboard.as_markup(),
    )
    await query.answer()


@admin_actions_router.message(AdminBookingAction.waiting_for_edit_note, IsAdmin())
async def process_edit_note(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    note_id = data.get("edit_note_id")
    booking_id = data.get("admin_action_booking_id")
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        note = await service.edit_booking_note(note_id, message.text or "", actor_telegram_id=message.from_user.id)
        booking = await _reload_booking(session, note.booking_id)
        await audit_booking_change(
            session,
            message.from_user.id,
            "booking_note_edited",
            old_snapshot,
            booking,
            note=(message.text or "").strip(),
        )
        await session.commit()
    except (ValueError, InvalidBookingTransitionError) as e:
        await session.rollback()
        await message.answer(str(e))
        return

    await state.clear()
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="🗂 Izohlarga qaytish", callback_data=f"admin_manage_notes:{note.booking_id}"))
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{note.booking_id}"))
    await message.answer(f"✅ #{note.id} izoh yangilandi.", reply_markup=keyboard.as_markup())


@admin_actions_router.callback_query(F.data.startswith("admin_delete_note:"), IsAdmin())
async def delete_note(query: CallbackQuery, session: AsyncSession):
    note_id = int(query.data.split(":")[1])
    note = await session.get(BookingNote, note_id)
    if not note or note.deleted_at:
        await query.answer("Izoh topilmadi.", show_alert=True)
        return

    booking_id = note.booking_id
    service = BookingService(session)
    try:
        old_snapshot = await snapshot_booking_by_id(session, booking_id)
        note = await service.delete_booking_note(note_id, actor_telegram_id=query.from_user.id)
        booking = await _reload_booking(session, note.booking_id)
        await audit_booking_change(
            session,
            query.from_user.id,
            "booking_note_deleted",
            old_snapshot,
            booking,
            note=note.text[:300],
        )
        await session.commit()
    except (ValueError, InvalidBookingTransitionError) as e:
        await session.rollback()
        await query.answer(str(e), show_alert=True)
        return

    await manage_booking_notes(query, session)


async def _show_client_message_preview(message: Message, booking_id: int, message_text: str, edit: bool = False) -> None:
    keyboard = InlineKeyboardBuilder()
    keyboard.row(
        InlineKeyboardButton(text="✅ Yuborish", callback_data="admin_client_msg_confirm"),
        InlineKeyboardButton(text="❌ Bekor qilish", callback_data="admin_client_msg_cancel"),
    )
    keyboard.row(InlineKeyboardButton(text="✍️ Qayta yozish", callback_data=f"admin_client_msg_custom:{booking_id}"))
    preview_text = (
        f"👁 <b>Xabar preview #{booking_id}</b>\n\n"
        f"{escape(message_text)}\n\n"
        "Shu xabar mijozga yuborilsinmi?"
    )
    if edit:
        await message.edit_text(preview_text, reply_markup=keyboard.as_markup())
    else:
        await message.answer(preview_text, reply_markup=keyboard.as_markup())


async def _reload_booking(session: AsyncSession, booking_id: int) -> Booking:
    result = await session.execute(
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
    )
    booking = result.scalar_one()
    booking.event_type_name = booking.event_type.name if booking.event_type else "Noma'lum"
    return booking


async def _send_booking_pdf(query: CallbackQuery, booking: Booking):
    """Thin adapter over the shared sender, kept so call sites stay unchanged."""
    await send_booking_receipt_pdf(query.bot, booking)
