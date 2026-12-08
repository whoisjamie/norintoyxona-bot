# FILE: src/services/notifications.py
# (O'zbek tiliga tarjima qilingan versiya)

from __future__ import annotations

import datetime
from aiogram import Bot
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

# To'g'ri import yo'li
from src.db.enums import AdminRole, BookingStatus, DepositMethod
from src.db.models import Booking, Admin
from src.services.booking_service import BookingService
from src.services.waitlist_service import WaitlistService


# --- O'zbekcha oylar uchun lug'at ---
MONTHS_UZ = [
    "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
    "Iyul", "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"
]

TASHKENT_TZ = datetime.timezone(datetime.timedelta(hours=5))
OPERATIONS_ADMIN_ROLES = (AdminRole.OWNER, AdminRole.MANAGER)
ADMIN_REVIEW_REMINDER_AFTER = datetime.timedelta(hours=6)
HOLD_EXPIRING_REMINDER_WINDOW = datetime.timedelta(hours=2)
DEPOSIT_PROOF_REVIEW_AFTER = datetime.timedelta(hours=2)
EVENT_REMINDER_WEEK_DAYS = 7


def format_date_uz_notification(date_obj: datetime.date) -> str:
    """Sanani o'zbek tilida formatlaydi (masalan, "5-Oktyabr, 2025")."""
    month_name = MONTHS_UZ[date_obj.month - 1]
    return f"{date_obj.day}-{month_name}, {date_obj.year}"


def _now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _today_tashkent() -> datetime.date:
    return datetime.datetime.now(TASHKENT_TZ).date()


async def _get_operations_admins(session) -> list[Admin]:
    admins_query = await session.execute(select(Admin).where(Admin.role.in_(OPERATIONS_ADMIN_ROLES)))
    return list(admins_query.scalars().all())


def _booking_view_keyboard(booking_id: int):
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking_id}"))
    return keyboard.as_markup()


async def _safe_send_message(bot: Bot, chat_id: int, text: str, reply_markup=None) -> bool:
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
        return True
    except Exception as e:
        print(f"Xabar yuborishda xatolik ({chat_id}): {e}")
        return False


async def get_owner_action_keyboard(booking_id: int) -> InlineKeyboardBuilder:
    """Admin uchun 'Tasdiqlash'/'Rad etish' tugmalarini yaratadi."""
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(
            text="✅ Tasdiqlash",
            callback_data=f"owner_confirm_booking:{booking_id}"
        ),
        InlineKeyboardButton(
            text="❌ Rad etish",
            callback_data=f"owner_decline_booking:{booking_id}"
        )
    )
    return builder


async def notify_owners_new_booking(bot: Bot, session_maker: async_sessionmaker, booking_id: int):
    """Buyurtma tafsilotlarini oladi va adminlarga xabar yuboradi."""
    async with session_maker() as session:
        query = select(Booking).where(Booking.id == booking_id).options(
            selectinload(Booking.venue),
            selectinload(Booking.event_type)
        )
        result = await session.execute(query)
        booking = result.scalar_one_or_none()

        if not booking:
            print(f"Xatolik: ID {booking_id} bo'lgan buyurtma topilmadi.")
            return

        # Sanani o'zbek tilida formatlash
        formatted_date_uz = format_date_uz_notification(booking.date)

        # Xabar matnini tarjima qilish
        message_text = (
            f"<b>📩 YANGI BUYURTMA SO'ROVI</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Sana:</b> {formatted_date_uz}\n"
            f"<b>Tadbir:</b> {booking.event_type.name} ({booking.guest_count} kishi)\n\n"
            f"<b>Mijoz:</b> {booking.client_name}\n"
            f"<b>Telefon:</b> {booking.client_phone}"
        )

        keyboard_builder = await get_owner_action_keyboard(booking.id)

        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        owners = admins_query.scalars().all()

        for owner in owners:
            try:
                await bot.send_message(
                    chat_id=owner.user_id,
                    text=message_text,
                    reply_markup=keyboard_builder.as_markup()
                )
            except Exception as e:
                print(f"Admin {owner.user_id} ga xabar yuborishda xatolik: {e}")


async def notify_admins_deposit_submitted(bot: Bot, session_maker: async_sessionmaker, booking_id: int):
    """Deposit skrinshoti yoki shaxsan to'lash tanlovi haqida adminlarga xabar beradi."""
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(Booking.id == booking_id)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        booking = result.scalar_one_or_none()
        if not booking:
            return

        formatted_date = format_date_uz_notification(booking.date)
        method_text = "Kartaga o'tkazma" if booking.deposit_method == "TRANSFER" else "Shaxsan to'lash"
        paid_amount_text = _format_money(getattr(booking, "deposit_paid_amount", None))
        requested_amount_text = _format_money(getattr(booking, "deposit_amount", None))
        text = (
            f"<b>💳 DEPOZIT TEKSHIRUVI</b>\n\n"
            f"<b>Buyurtma:</b> #{booking.id}\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Sana:</b> {formatted_date}\n"
            f"<b>Tadbir:</b> {booking.event_type.name}\n"
            f"<b>Mijoz:</b> {booking.client_name}\n"
            f"<b>Telefon:</b> {booking.client_phone}\n"
            f"<b>Usul:</b> {method_text}\n"
            f"<b>So'ralgan depozit:</b> {requested_amount_text}\n"
            f"<b>Mijoz ko'rsatgan summa:</b> {paid_amount_text}"
        )

        keyboard = InlineKeyboardBuilder()
        keyboard.add(
            InlineKeyboardButton(text="✅ Depozitni tasdiqlash", callback_data=f"admin_approve_deposit:{booking.id}"),
            InlineKeyboardButton(text="❌ Depozitni rad etish", callback_data=f"admin_reject_deposit:{booking.id}"),
        )
        keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking.id}"))

        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        admins = admins_query.scalars().all()
        for admin in admins:
            try:
                if booking.deposit_proof_file_id:
                    await bot.send_photo(
                        chat_id=admin.user_id,
                        photo=booking.deposit_proof_file_id,
                        caption=text,
                        reply_markup=keyboard.as_markup(),
                    )
                else:
                    await bot.send_message(admin.user_id, text, reply_markup=keyboard.as_markup())
            except Exception as e:
                print(f"Admin {admin.user_id} ga depozit xabari yuborishda xatolik: {e}")


def _format_money(amount: int | None) -> str:
    return f"{amount:,} so'm".replace(",", " ") if amount else "Ko'rsatilmagan"


async def send_admin_review_reminders(bot: Bot, session_maker: async_sessionmaker):
    """6 soatdan beri admin ko'rmagan yangi holdlar haqida owner/managerlarga eslatadi."""
    now = _now_utc()
    threshold = now - ADMIN_REVIEW_REMINDER_AFTER
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.HELD,
                Booking.requested_at <= threshold,
                Booking.admin_review_reminder_sent_at.is_(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        bookings = result.scalars().all()
        admins = await _get_operations_admins(session)

        changed = False
        for booking in bookings:
            formatted_date = format_date_uz_notification(booking.date)
            text = (
                f"⏳ <b>Ko'rib chiqilmagan buyurtma</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Tadbir:</b> {booking.event_type.name}\n"
                f"<b>Mijoz:</b> {booking.client_name} ({booking.client_phone})\n\n"
                f"Bu so'rov 6 soatdan beri admin tasdig'ini kutmoqda."
            )
            sent = False
            for admin in admins:
                sent = await _safe_send_message(bot, admin.user_id, text, reply_markup=_booking_view_keyboard(booking.id)) or sent
            if sent:
                booking.admin_review_reminder_sent_at = now
                changed = True

        if changed:
            await session.commit()
        else:
            await session.rollback()


async def send_hold_expiring_reminders(bot: Bot, session_maker: async_sessionmaker):
    """Hold muddati 2 soat ichida tugaydigan buyurtmalar haqida mijoz va adminlarga eslatadi."""
    now = _now_utc()
    deadline = now + HOLD_EXPIRING_REMINDER_WINDOW
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.HELD,
                Booking.hold_expires_at.is_not(None),
                Booking.hold_expires_at > now,
                Booking.hold_expires_at <= deadline,
                Booking.hold_expiring_reminder_sent_at.is_(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        bookings = result.scalars().all()
        admins = await _get_operations_admins(session)

        changed = False
        for booking in bookings:
            formatted_date = format_date_uz_notification(booking.date)
            hold_deadline_text = booking.hold_expires_at.strftime("%d.%m.%Y %H:%M") if booking.hold_expires_at else "-"
            client_text = (
                f"⏰ <b>Bandlov muddati yaqinlashmoqda</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Muddat:</b> {hold_deadline_text}\n\n"
                f"Admin tasdig'idan oldin hold muddati tugashi mumkin. Savollar bo'lsa menejer bilan bog'laning."
            )
            admin_text = (
                f"⏰ <b>Hold muddati tugash arafasida</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Mijoz:</b> {booking.client_name} ({booking.client_phone})\n"
                f"<b>Muddat:</b> {hold_deadline_text}"
            )

            sent = False
            if booking.client_telegram_id:
                sent = await _safe_send_message(bot, booking.client_telegram_id, client_text) or sent
            for admin in admins:
                sent = await _safe_send_message(bot, admin.user_id, admin_text, reply_markup=_booking_view_keyboard(booking.id)) or sent
            if sent:
                booking.hold_expiring_reminder_sent_at = now
                changed = True

        if changed:
            await session.commit()
        else:
            await session.rollback()


async def send_deposit_proof_review_reminders(bot: Bot, session_maker: async_sessionmaker):
    """2 soatdan beri tekshirilmagan deposit prooflar haqida owner/managerlarga eslatadi."""
    now = _now_utc()
    threshold = now - DEPOSIT_PROOF_REVIEW_AFTER
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.DEPOSIT_SUBMITTED,
                Booking.deposit_submitted_at.is_not(None),
                Booking.deposit_submitted_at <= threshold,
                Booking.deposit_proof_reminder_sent_at.is_(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        bookings = result.scalars().all()
        admins = await _get_operations_admins(session)

        changed = False
        for booking in bookings:
            formatted_date = format_date_uz_notification(booking.date)
            text = (
                f"💳 <b>Depozit tekshiruvi kutmoqda</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Mijoz:</b> {booking.client_name} ({booking.client_phone})\n"
                f"<b>Mijoz ko'rsatgan summa:</b> {_format_money(booking.deposit_paid_amount)}\n\n"
                f"Depozit ma'lumoti 2 soatdan beri tasdiq kutmoqda."
            )
            sent = False
            for admin in admins:
                sent = await _safe_send_message(bot, admin.user_id, text, reply_markup=_booking_view_keyboard(booking.id)) or sent
            if sent:
                booking.deposit_proof_reminder_sent_at = now
                changed = True

        if changed:
            await session.commit()
        else:
            await session.rollback()


async def send_event_reminders(bot: Bot, session_maker: async_sessionmaker):
    """Tasdiqlangan buyurtmalar uchun bir martalik hafta/ertaga eslatmalarini yuboradi."""
    now = _now_utc()
    today = _today_tashkent()
    tomorrow = today + datetime.timedelta(days=1)
    week_end = today + datetime.timedelta(days=EVENT_REMINDER_WEEK_DAYS)

    async with session_maker() as session:
        admins = await _get_operations_admins(session)
        changed = False

        tomorrow_result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.BOOKED,
                Booking.date == tomorrow,
                Booking.event_reminder_tomorrow_sent_at.is_(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        for booking in tomorrow_result.scalars().all():
            formatted_date = format_date_uz_notification(booking.date)
            client_text = (
                f"🔔 <b>Tadbiringiz ertaga</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n\n"
                f"Menejer bilan oxirgi tafsilotlarni kelishib olishni unutmang."
            )
            admin_text = (
                f"🔔 <b>Ertangi tadbir</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Tadbir:</b> {booking.event_type.name}\n"
                f"<b>Mijoz:</b> {booking.client_name} ({booking.client_phone})"
            )
            sent = False
            if booking.client_telegram_id:
                sent = await _safe_send_message(bot, booking.client_telegram_id, client_text) or sent
            for admin in admins:
                sent = await _safe_send_message(bot, admin.user_id, admin_text, reply_markup=_booking_view_keyboard(booking.id)) or sent
            if sent:
                booking.event_reminder_tomorrow_sent_at = now
                changed = True

        week_result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.BOOKED,
                Booking.date > tomorrow,
                Booking.date <= week_end,
                Booking.event_reminder_week_sent_at.is_(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        for booking in week_result.scalars().all():
            formatted_date = format_date_uz_notification(booking.date)
            client_text = (
                f"📅 <b>Tadbiringiz shu hafta</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n\n"
                f"Kerakli tayyorgarliklarni yakunlash uchun menejer bilan bog'lanishingiz mumkin."
            )
            admin_text = (
                f"📅 <b>Shu hafta tadbir bor</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Tadbir:</b> {booking.event_type.name}\n"
                f"<b>Mijoz:</b> {booking.client_name} ({booking.client_phone})"
            )
            sent = False
            if booking.client_telegram_id:
                sent = await _safe_send_message(bot, booking.client_telegram_id, client_text) or sent
            for admin in admins:
                sent = await _safe_send_message(bot, admin.user_id, admin_text, reply_markup=_booking_view_keyboard(booking.id)) or sent
            if sent:
                booking.event_reminder_week_sent_at = now
                changed = True

        if changed:
            await session.commit()
        else:
            await session.rollback()


async def notify_admins_cancellation_requested(bot: Bot, session_maker: async_sessionmaker, booking_id: int):
    """Mijoz bekor qilish so'rovi yuborganda owner/managerlarga xabar beradi."""
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(Booking.id == booking_id)
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        booking = result.scalar_one_or_none()
        if not booking:
            return

        formatted_date = format_date_uz_notification(booking.date)
        reason_text = booking.cancellation_request_reason or "Sabab kiritilmagan"
        text = (
            f"<b>🚫 BEKOR QILISH SO'ROVI</b>\n\n"
            f"<b>Buyurtma:</b> #{booking.id}\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Sana:</b> {formatted_date}\n"
            f"<b>Tadbir:</b> {booking.event_type.name}\n"
            f"<b>Mijoz:</b> {booking.client_name}\n"
            f"<b>Telefon:</b> {booking.client_phone}\n"
            f"<b>Sabab:</b> {reason_text}"
        )

        keyboard = InlineKeyboardBuilder()
        keyboard.add(
            InlineKeyboardButton(text="✅ Bekor qilish", callback_data=f"admin_approve_cancel:{booking.id}"),
            InlineKeyboardButton(text="↩️ Saqlab qolish", callback_data=f"admin_reject_cancel:{booking.id}"),
        )
        keyboard.row(InlineKeyboardButton(text="📄 Buyurtmani ko'rish", callback_data=f"admin_view_booking:{booking.id}"))

        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        admins = admins_query.scalars().all()
        for admin in admins:
            try:
                await bot.send_message(admin.user_id, text, reply_markup=keyboard.as_markup())
            except Exception as e:
                print(f"Admin {admin.user_id} ga bekor qilish so'rovi yuborishda xatolik: {e}")


async def send_deposit_deadline_reminders(bot: Bot, session_maker: async_sessionmaker):
    """Depozit muddati yaqinlashganda mijozga bir martalik eslatmalar yuboradi."""
    now = datetime.datetime.now(datetime.timezone.utc)
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(
                Booking.status == BookingStatus.DEPOSIT_PENDING,
                Booking.deposit_deadline_at.is_not(None),
            )
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        bookings = result.scalars().all()

        changed = False
        for booking in bookings:
            if not booking.client_telegram_id or not booking.deposit_deadline_at:
                continue

            deadline = booking.deposit_deadline_at
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=datetime.timezone.utc)
            remaining = deadline - now
            reminder_key = None
            reminder_label = None
            if datetime.timedelta(hours=0) < remaining <= datetime.timedelta(hours=2):
                if not booking.deposit_reminder_2h_sent_at:
                    reminder_key = "deposit_reminder_2h_sent_at"
                    reminder_label = "2 soatdan kam"
            elif datetime.timedelta(hours=2) < remaining <= datetime.timedelta(hours=12):
                if not booking.deposit_reminder_12h_sent_at:
                    reminder_key = "deposit_reminder_12h_sent_at"
                    reminder_label = "12 soatdan kam"

            if not reminder_key or not reminder_label:
                continue

            formatted_date = format_date_uz_notification(booking.date)
            deadline_text = deadline.strftime("%d.%m.%Y %H:%M")
            text = (
                f"⏰ <b>Depozit eslatmasi</b>\n\n"
                f"<b>Buyurtma:</b> #{booking.id}\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n"
                f"<b>Muddat:</b> {deadline_text}\n\n"
                f"Depozit muddatiga {reminder_label} qoldi. To'lovdan so'ng 'Mening buyurtmalarim' orqali skrinshot yuboring."
            )
            try:
                await bot.send_message(booking.client_telegram_id, text)
                setattr(booking, reminder_key, now)
                changed = True
            except Exception as e:
                print(f"Mijozga depozit eslatmasini yuborishda xatolik: {e}")

        if changed:
            await session.commit()
        else:
            await session.rollback()


async def expire_stale_holds_and_notify(bot: Bot, session_maker: async_sessionmaker):
    """Muddati o'tgan vaqtinchalik bandlovlarni yopadi va tomonlarga xabar beradi."""
    async with session_maker() as session:
        result = await session.execute(
            select(Booking)
            .where(Booking.status.in_(["HELD", "DEPOSIT_PENDING"]), Booking.hold_expires_at.is_not(None))
            .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        )
        candidates = result.scalars().all()
        service = BookingService(session)
        expired_count = await service.expire_stale_holds()
        if not expired_count:
            await session.rollback()
            return

        expired = [booking for booking in candidates if booking.status == "EXPIRED"]
        await session.commit()

        admins_query = await session.execute(select(Admin).where(Admin.role.in_([AdminRole.OWNER, AdminRole.MANAGER])))
        admins = admins_query.scalars().all()
        for booking in expired:
            formatted_date = format_date_uz_notification(booking.date)
            client_text = (
                f"⏰ <b>Buyurtma muddati tugadi.</b>\n\n"
                f"<b>To'yxona:</b> {booking.venue.name}\n"
                f"<b>Sana:</b> {formatted_date}\n\n"
                f"Qayta band qilish uchun /start orqali yangi so'rov yuboring."
            )
            if booking.client_telegram_id:
                try:
                    await bot.send_message(booking.client_telegram_id, client_text)
                except Exception as e:
                    print(f"Mijozga muddat tugashi xabarini yuborishda xatolik: {e}")

            admin_text = (
                f"⏰ <b>Bandlov muddati tugadi</b>\n\n"
                f"#{booking.id} | {booking.venue.name} | {formatted_date}\n"
                f"Mijoz: {booking.client_name} ({booking.client_phone})"
            )
            for admin in admins:
                try:
                    await bot.send_message(admin.user_id, admin_text)
                except Exception as e:
                    print(f"Adminga muddat tugashi xabarini yuborishda xatolik: {e}")


# --- Mijozga Xabar Yuborish Xizmati ---
# Bot handler'lari va admin API bir xil xabarlarni yuborishi uchun shu yerda.
async def notify_client_of_status_change(bot: Bot, booking: Booking):
    """Mijozga buyurtma holati o'zgarganligi haqida xabar yuboradi."""

    # Sanani o'zbek tilida formatlash
    formatted_date_uz = format_date_uz_notification(booking.date)

    if booking.status == BookingStatus.DEPOSIT_PENDING:
        venue = booking.venue
        deposit_amount = booking.deposit_amount or venue.recommended_deposit_amount if venue else None
        amount_text = f"{deposit_amount:,} so'm".replace(",", " ") if deposit_amount else "Menejer bilan kelishilgan summa"
        card_text = venue.deposit_card_number if venue and venue.deposit_card_number else "Menejer yuboradi"
        receiver_text = venue.deposit_receiver_name if venue and venue.deposit_receiver_name else "Menejer yuboradi"
        deadline_text = ""
        if booking.deposit_deadline_at:
            deadline_text = f"\n<b>Muddat:</b> {booking.deposit_deadline_at.strftime('%d.%m.%Y %H:%M')}"
        message_to_client = (
            f"✅ <b>Buyurtmangiz dastlabki ma'qullandi.</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Sana:</b> {formatted_date_uz}\n\n"
            f"Bandlovni yakunlash uchun tavsiya etilgan depozit:\n"
            f"<b>Summa:</b> {amount_text}\n"
            f"<b>Karta:</b> {card_text}\n"
            f"<b>Qabul qiluvchi:</b> {receiver_text}"
            f"{deadline_text}\n\n"
            f"To'lovdan so'ng 'Mening buyurtmalarim' bo'limidan skrinshot yuboring yoki depozitni shaxsan berishni tanlang."
        )
    elif booking.status == BookingStatus.DEPOSIT_SUBMITTED:
        method = "shaxsan depozit" if booking.deposit_method == DepositMethod.IN_PERSON else "depozit skrinshoti"
        message_to_client = (
            f"💳 <b>{method.capitalize()} qabul qilindi.</b>\n\n"
            f"Admin tekshirgach, buyurtma holati yangilanadi."
        )
    elif booking.status == BookingStatus.BOOKED:
        message_to_client = (
            f"🎉 <b>Tabriklaymiz! Sizning buyurtmangiz tasdiqlandi!</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"Sana: {formatted_date_uz}\n\n"
            f"Menejerimiz keyingi qadamlar yuzasidan tez orada siz bilan bog'lanadi."
        )
    elif booking.status == BookingStatus.DECLINED:
        message_to_client = (
            f"😔 <b>Afsus...</b>\n\n"
            f"Sizning <b>{booking.venue.name}</b> to'yxonasini "
            f"<b>{formatted_date_uz}</b> sanasiga qilgan buyurtma so'rovingiz tasdiqlanmadi.\n\n"
            f"Agar boshqa variantlar mavjud bo'lsa, menejerimiz siz bilan bog'lanadi."
        )
    elif booking.status == BookingStatus.CANCELLED:
        reason_text = f"\n<b>Sabab:</b> {booking.cancel_reason}" if booking.cancel_reason else ""
        message_to_client = (
            f"🚫 <b>Buyurtmangiz bekor qilindi.</b>\n\n"
            f"<b>To'yxona:</b> {booking.venue.name}\n"
            f"<b>Sana:</b> {formatted_date_uz}"
            f"{reason_text}"
        )
    else:
        return

    if booking.client_telegram_id:
        try:
            await bot.send_message(booking.client_telegram_id, message_to_client)
        except Exception as e:
            print(f"Mijoz {booking.client_telegram_id} ga holat haqida xabar yuborishda xatolik: {e}")


async def send_booking_receipt_pdf(bot: Bot, booking: Booking) -> None:
    """Mijozga tasdiqlangan buyurtma uchun PDF chek yuboradi."""
    from aiogram.types import BufferedInputFile

    from src.services.pdf_generator import generate_booking_pdf

    if not booking.client_telegram_id:
        return
    try:
        pdf_buffer = generate_booking_pdf(booking, booking.venue)
        pdf_file = BufferedInputFile(pdf_buffer.read(), filename=f"booking_{booking.id}.pdf")
        await bot.send_document(
            chat_id=booking.client_telegram_id,
            document=pdf_file,
            caption="📄 <b>Buyurtma Cheki</b>\n\nMarhamat, buyurtmangiz tasdiqlangani haqidagi rasmiy chek.",
        )
    except Exception as e:
        print(f"PDF generation/sending error: {e}")


# --- Navbat (waitlist) ---

async def notify_waitlist_for_freed_dates(bot: Bot, session_maker: async_sessionmaker):
    """Tell waiting clients that a date they wanted has become available.

    A sweep rather than a hook on each transition: hold expiry, cancel,
    decline and reschedule all free a date, from both the bot and the admin
    API, and a sweep cannot miss one of those paths or a path added later.

    Each entry is notified exactly once. `mark_notified` moves it out of
    ACTIVE, so a date that frees, refills and frees again does not message the
    same client twice.
    """
    async with session_maker() as session:
        service = WaitlistService(session)

        await service.expire_past_entries()
        entries = await service.find_entries_for_freed_dates()

        if not entries:
            await session.commit()
            return

        # Mark before sending: a crash mid-send costs one missed notification,
        # whereas marking afterwards could re-notify everyone on restart.
        notified = []
        for entry in entries:
            await service.mark_notified(entry)
            notified.append(
                (
                    entry.client_telegram_id,
                    entry.venue.name if entry.venue else "To'yxona",
                    entry.date,
                )
            )
        await session.commit()

    for client_telegram_id, venue_name, date in notified:
        formatted_date = format_date_uz_notification(date)
        text = (
            f"🎉 <b>Kutgan sanangiz bo'shadi!</b>\n\n"
            f"<b>To'yxona:</b> {venue_name}\n"
            f"<b>Sana:</b> {formatted_date}\n\n"
            f"Bu sana hozir bo'sh. Band qilish uchun /start bosing.\n"
            f"⚠️ Diqqat: sana birinchi band qilgan mijozga beriladi."
        )
        try:
            await bot.send_message(client_telegram_id, text)
        except Exception as e:
            print(f"Navbatdagi mijoz {client_telegram_id} ga xabar yuborishda xatolik: {e}")
