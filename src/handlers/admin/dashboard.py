# FILE: src/handlers/admin/dashboard.py
# (O'zbek tiliga tarjima qilingan versiya)

import datetime
from html import escape

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardButton, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# To'g'ri import yo'llari
from src.db.models import Booking, Venue
from src.db.enums import ACTIVE_BOOKING_STATUSES, AdminRole, BookingStatus, DepositMethod
from src.handlers.admin.filters import IsAdmin
from src.keyboards.admin import get_admin_dashboard_keyboard, get_back_to_admin_menu_keyboard
# O'zbekcha sanalar uchun lug'atlarni import qilish
from src.services.admin_audit import get_booking_audit_logs
from src.services.booking_service import status_label_uz
from src.services.digests import MONTHS_UZ


admin_dashboard_router = Router()


@admin_dashboard_router.message(Command("admin"), IsAdmin())
async def admin_dashboard(message: Message):
    keyboard = get_admin_dashboard_keyboard()
    await message.answer(
        "<b>Admin Dashboardga xush kelibsiz!</b>\n\n"
        "Statistikani ko'rish uchun /stats buyrug'ini yuboring.",
        reply_markup=keyboard.as_markup()
    )

@admin_dashboard_router.callback_query(F.data == "admin_dashboard", IsAdmin())
async def admin_dashboard_callback(query: CallbackQuery):
    keyboard = get_admin_dashboard_keyboard()
    await query.message.edit_text(
        "<b>Admin Dashboardga xush kelibsiz!</b>\n\n"
        "Statistikani ko'rish uchun /stats buyrug'ini yuboring.",
        reply_markup=keyboard.as_markup()
    )
    await query.answer()


@admin_dashboard_router.callback_query(F.data == "back_to_admin_panel", IsAdmin())
async def back_to_admin_panel_handler(query: CallbackQuery):
    """'Boshqaruv Paneliga' tugmasini bosishni qayta ishlaydi."""
    await query.answer()
    keyboard = get_admin_dashboard_keyboard()
    await query.message.edit_text("🔑 **Boshqaruv Paneli**", reply_markup=keyboard.as_markup())


@admin_dashboard_router.callback_query(F.data == "admin_today", IsAdmin())
async def today_schedule(query: CallbackQuery, session: AsyncSession):
    """'Bugungi Jadval' tugmasini bosishni qayta ishlaydi."""
    today = datetime.date.today()

    bookings_query = await session.execute(
        select(Booking).where(Booking.date == today).options(selectinload(Booking.venue))
    )
    bookings_today = bookings_query.scalars().all()

    venues_query = await session.execute(select(Venue))
    all_venues = venues_query.scalars().all()

    # Bugungi sanani o'zbek tilida formatlash
    month_name = MONTHS_UZ[today.month - 1]
    formatted_date_uz = f"{today.day}-{month_name}, {today.year}-yil"

    message_text = f"🗓️ **Bugungi Jadval ({formatted_date_uz})**\n\n"

    booked_venue_ids = {booking.venue_id for booking in bookings_today if booking.status in ACTIVE_BOOKING_STATUSES}

    if not bookings_today:
        message_text += "Bugun uchun buyurtmalar yo'q. Barcha to'yxonalar bo'sh."
    else:
        for booking in bookings_today:
            status_uz = status_label_uz(booking.status)
            message_text += (
                f"<b>📍 {booking.venue.name}:</b> {status_uz}\n"
                f"   - Mijoz: {booking.client_name} ({booking.guest_count} kishi)\n"
                f"   - Telefon: {booking.client_phone}\n\n"
            )

    free_venues_text = ""
    for venue in all_venues:
        if venue.id not in booked_venue_ids:
            free_venues_text += f"✅ <b>{venue.name}:</b> BO'SH\n"

    if free_venues_text:
        message_text += "\n" + free_venues_text

    keyboard = get_back_to_admin_menu_keyboard()
    await query.message.edit_text(message_text, reply_markup=keyboard.as_markup())
    await query.answer()

@admin_dashboard_router.callback_query(F.data.startswith("admin_pending_requests"), IsAdmin())
async def show_pending_requests(query: CallbackQuery, session: AsyncSession):
    """Fetches and displays bookings waiting for admin's first decision."""
    
    # Parse page number
    try:
        page = int(query.data.split(":")[1])
    except (IndexError, ValueError):
        page = 1

    limit = 5
    offset = (page - 1) * limit

    # Count total pending bookings
    count_query = await session.execute(
        select(func.count()).select_from(Booking).where(Booking.status.in_([BookingStatus.HELD, BookingStatus.PENDING]))
    )
    total_count = count_query.scalar()

    # Fetch current page bookings
    bookings_query = await session.execute(
        select(Booking)
        .where(Booking.status.in_([BookingStatus.HELD, BookingStatus.PENDING]))
        .options(selectinload(Booking.venue))
        .order_by(Booking.created_at.asc())
        .offset(offset)
        .limit(limit)
    )
    pending_bookings = bookings_query.scalars().all()

    if not pending_bookings:
        await query.answer("Hozirda yangi so'rovlar mavjud emas.", show_alert=True)
        # If we are on page 1 and it's empty, update message.
        if page == 1:
             await query.message.edit_text(
                "⏳ **Kutilayotgan Buyurtma So'rovlari**\n\n"
                "Hozirda yangi so'rovlar mavjud emas.",
                reply_markup=get_back_to_admin_menu_keyboard().as_markup()
            )
        return

    # Delete previous message to "refresh" the view or avoid clutter
    # BUT, editing is better for UX if possible. However, the original code sent multiple messages.
    # To implement proper pagination, we should ideally use a single message per page OR list them.
    # Since we want to show details and actions for EACH booking, maybe sending 5 messages is okay?
    # NO, clogging chat is bad.
    # Better approach: Show a LIST of requests with concise info, and buttons to "View" each?
    # OR: Show one request at a time? "Request 1 of 10".
    # User asked for "Pagination".
    # Let's show ONE message with the list, and buttons for each?
    # Example:
    # 1. 12-Oct - Venue A - Client X
    # ...
    # [View 1] [View 2] ...
    # [Prev] [Next]
    
    # Alternatively: Just show them all in one big message if it fits? (Telegram limit 4096 chars).
    # 5 requests should fit.
    # But we need ACTION buttons (Confirm/Decline) for EACH. In a single message, we can't easily attach buttons for each row unless we use inline links or something.
    # Standard pattern: Show a list.
    # [ 12-Oct Venue A (Client X) ] -> Button opens detail view.
    
    # Let's refactor to "List View".
    
    from src.services.notifications import format_date_uz_notification
    
    text = f"⏳ **Kutilayotgan So'rovlar (Sahifa {page})**\nTotal: {total_count}\n\n"
    
    keyboard = InlineKeyboardBuilder()
    
    for booking in pending_bookings:
        date_str = format_date_uz_notification(booking.date)
        button_text = f"{date_str} | {booking.venue.name[:10]}... | {booking.client_name}"
        # Callback to view specific booking detail
        keyboard.add(InlineKeyboardButton(text=button_text, callback_data=f"admin_view_booking:{booking.id}"))
    
    keyboard.adjust(1)
    
    # Navigation Buttons
    nav_buttons = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"admin_pending_requests:{page-1}"))
    
    if offset + limit < total_count:
        nav_buttons.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"admin_pending_requests:{page+1}"))
    
    if nav_buttons:
        keyboard.row(*nav_buttons)
        
    keyboard.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))

    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()


@admin_dashboard_router.callback_query(F.data.startswith("admin_deposit_queue"), IsAdmin())
async def show_deposit_queue(query: CallbackQuery, session: AsyncSession):
    try:
        page = int(query.data.split(":")[1])
    except (IndexError, ValueError):
        page = 1

    limit = 5
    offset = (page - 1) * limit
    count_query = await session.execute(
        select(func.count()).select_from(Booking).where(Booking.status == BookingStatus.DEPOSIT_SUBMITTED)
    )
    total_count = count_query.scalar()

    bookings_query = await session.execute(
        select(Booking)
        .where(Booking.status == BookingStatus.DEPOSIT_SUBMITTED)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        .order_by(Booking.deposit_submitted_at.asc())
        .offset(offset)
        .limit(limit)
    )
    bookings = bookings_query.scalars().all()

    keyboard = InlineKeyboardBuilder()
    if not bookings:
        keyboard.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))
        await query.message.edit_text(
            "💳 <b>Depozit Tekshiruvi</b>\n\nTekshiriladigan depozitlar yo'q.",
            reply_markup=keyboard.as_markup(),
        )
        await query.answer()
        return

    from src.services.notifications import format_date_uz_notification

    text = f"💳 <b>Depozit Tekshiruvi (Sahifa {page})</b>\nJami: {total_count}\n\n"
    for booking in bookings:
        date_str = format_date_uz_notification(booking.date)
        method = "Shaxsan" if booking.deposit_method == DepositMethod.IN_PERSON else "Karta"
        keyboard.add(
            InlineKeyboardButton(
                text=f"{date_str} | {booking.venue.name[:10]}... | {method}",
                callback_data=f"admin_view_booking:{booking.id}",
            )
        )

    keyboard.adjust(1)
    nav_buttons = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"admin_deposit_queue:{page-1}"))
    if offset + limit < total_count:
        nav_buttons.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"admin_deposit_queue:{page+1}"))
    if nav_buttons:
        keyboard.row(*nav_buttons)
    keyboard.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))

    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()


@admin_dashboard_router.callback_query(F.data.startswith("admin_cancellation_queue"), IsAdmin())
async def show_cancellation_queue(query: CallbackQuery, session: AsyncSession):
    try:
        page = int(query.data.split(":")[1])
    except (IndexError, ValueError):
        page = 1

    limit = 5
    offset = (page - 1) * limit
    count_query = await session.execute(
        select(func.count()).select_from(Booking).where(Booking.status == BookingStatus.CANCELLATION_REQUESTED)
    )
    total_count = count_query.scalar()

    bookings_query = await session.execute(
        select(Booking)
        .where(Booking.status == BookingStatus.CANCELLATION_REQUESTED)
        .options(selectinload(Booking.venue), selectinload(Booking.event_type))
        .order_by(Booking.cancellation_requested_at.asc())
        .offset(offset)
        .limit(limit)
    )
    bookings = bookings_query.scalars().all()

    keyboard = InlineKeyboardBuilder()
    if not bookings:
        keyboard.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))
        await query.message.edit_text(
            "🚫 <b>Bekor qilish so'rovlari</b>\n\nHozircha so'rovlar yo'q.",
            reply_markup=keyboard.as_markup(),
        )
        await query.answer()
        return

    from src.services.notifications import format_date_uz_notification

    text = f"🚫 <b>Bekor qilish so'rovlari (Sahifa {page})</b>\nJami: {total_count}\n\n"
    for booking in bookings:
        date_str = format_date_uz_notification(booking.date)
        keyboard.add(
            InlineKeyboardButton(
                text=f"{date_str} | {booking.venue.name[:10]}... | {booking.client_name}",
                callback_data=f"admin_view_booking:{booking.id}",
            )
        )

    keyboard.adjust(1)
    nav_buttons = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"admin_cancellation_queue:{page-1}"))
    if offset + limit < total_count:
        nav_buttons.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"admin_cancellation_queue:{page+1}"))
    if nav_buttons:
        keyboard.row(*nav_buttons)
    keyboard.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))

    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()

@admin_dashboard_router.callback_query(F.data.startswith("admin_view_booking:"), IsAdmin())
async def view_booking_detail(query: CallbackQuery, session: AsyncSession):
    """Displays details of a specific booking with action buttons."""
    booking_id = int(query.data.split(":")[1])
    
    booking = await session.get(
        Booking,
        booking_id,
        options=[
            selectinload(Booking.venue),
            selectinload(Booking.event_type),
            selectinload(Booking.status_history),
        ],
    )
    
    if not booking:
        await query.answer("Buyurtma topilmadi.", show_alert=True)
        return

    from src.services.notifications import format_date_uz_notification
    formatted_date = format_date_uz_notification(booking.date)
    
    status_uz = status_label_uz(booking.status)
    
    text = (
        f"📄 **Buyurtma Tafsilotlari #{booking.id}**\n\n"
        f"<b>📍 To'yxona:</b> {booking.venue.name}\n"
        f"<b>📅 Sana:</b> {formatted_date}\n"
        f"<b>🎉 Tadbir:</b> {booking.event_type.name}\n"
        f"<b>👤 Mijoz:</b> {booking.client_name}\n"
        f"<b>📞 Telefon:</b> {booking.client_phone}\n"
        f"<b>👥 Mehmonlar:</b> {booking.guest_count}\n"
        f"<b>📊 Holat:</b> {status_uz}\n"
    )
    if booking.hold_expires_at:
        text += f"<b>⏰ Saqlash muddati:</b> {booking.hold_expires_at.strftime('%d.%m.%Y %H:%M')}\n"
    if booking.deposit_status:
        text += f"<b>💳 Depozit holati:</b> {booking.deposit_status}\n"
    if booking.deposit_amount:
        requested_amount = f"{booking.deposit_amount:,} so'm".replace(",", " ")
        text += f"<b>💳 So'ralgan depozit:</b> {requested_amount}\n"
    if booking.deposit_paid_amount:
        paid_amount = f"{booking.deposit_paid_amount:,} so'm".replace(",", " ")
        text += f"<b>💳 Mijoz ko'rsatgan summa:</b> {paid_amount}\n"
    if booking.deposit_method:
        method = "Shaxsan" if booking.deposit_method == DepositMethod.IN_PERSON else "Karta orqali"
        text += f"<b>💳 Depozit usuli:</b> {method}\n"
    if booking.cancellation_requested_at:
        text += f"<b>🚫 Bekor qilish so'rovi:</b> {booking.cancellation_requested_at.strftime('%d.%m.%Y %H:%M')}\n"
    if booking.cancellation_request_reason:
        text += f"<b>🚫 Sabab:</b> {booking.cancellation_request_reason}\n"
    if booking.rescheduled_from_date:
        text += f"<b>📅 Oldingi sana:</b> {booking.rescheduled_from_date.strftime('%d.%m.%Y')}\n"
    
    if booking.notes:
        text += f"<b>📝 Izoh:</b> {escape(booking.notes)}\n"
    if booking.admin_notes:
        admin_notes = escape(booking.admin_notes[-700:])
        text += f"\n<b>🔒 Admin izohlari:</b>\n{admin_notes}\n"
    if booking.client_visible_notes:
        client_notes = escape(booking.client_visible_notes[-700:])
        text += f"\n<b>👁 Mijozga ko'rinadigan xabarlar:</b>\n{client_notes}\n"

    if booking.status_history:
        text += "\n<b>🕓 Timeline:</b>\n"
        for history in booking.status_history[:6]:
            created_at = history.created_at.strftime("%d.%m %H:%M") if history.created_at else ""
            from_status = status_label_uz(history.from_status) if history.from_status else "-"
            to_status = status_label_uz(history.to_status) if history.to_status else "-"
            note = f" — {escape(history.note[:120])}" if history.note else ""
            visibility = " 👁" if history.visible_to_client else ""
            text += f"{created_at} | {escape(history.action)} | {from_status} → {to_status}{visibility}{note}\n"

    keyboard = InlineKeyboardBuilder()
    
    # Action Buttons
    if booking.status in {BookingStatus.PENDING, BookingStatus.HELD}:
        keyboard.add(
            InlineKeyboardButton(text="✅ Depozit so'rash", callback_data=f"owner_confirm_booking:{booking.id}"),
            InlineKeyboardButton(text="❌ Rad etish", callback_data=f"owner_decline_booking:{booking.id}")
        )
    elif booking.status == BookingStatus.DEPOSIT_SUBMITTED:
        keyboard.add(
            InlineKeyboardButton(text="✅ Depozitni tasdiqlash", callback_data=f"admin_approve_deposit:{booking.id}"),
            InlineKeyboardButton(text="❌ Depozitni rad etish", callback_data=f"admin_reject_deposit:{booking.id}"),
        )
    elif booking.status == BookingStatus.DEPOSIT_PENDING:
        keyboard.add(InlineKeyboardButton(text="❌ Rad etish", callback_data=f"owner_decline_booking:{booking.id}"))
    elif booking.status == BookingStatus.CANCELLATION_REQUESTED:
        keyboard.add(
            InlineKeyboardButton(text="✅ Bekor qilish", callback_data=f"admin_approve_cancel:{booking.id}"),
            InlineKeyboardButton(text="↩️ Saqlab qolish", callback_data=f"admin_reject_cancel:{booking.id}"),
        )

    if booking.status in ACTIVE_BOOKING_STATUSES:
        keyboard.row(
            InlineKeyboardButton(text="📅 Sana o'zgartirish", callback_data=f"admin_reschedule_booking:{booking.id}"),
            InlineKeyboardButton(text="🚫 Buyurtmani bekor qilish", callback_data=f"admin_cancel_booking:{booking.id}"),
        )

    keyboard.row(
        InlineKeyboardButton(text="🔒 Admin izoh", callback_data=f"admin_add_note:{booking.id}"),
        InlineKeyboardButton(text="👁 Mijozga xabar", callback_data=f"admin_message_client:{booking.id}"),
    )
    keyboard.row(InlineKeyboardButton(text="🗂 Izohlarni boshqarish", callback_data=f"admin_manage_notes:{booking.id}"))
    keyboard.row(InlineKeyboardButton(text="🧾 Audit log", callback_data=f"admin_booking_audit:{booking.id}"))
    
    keyboard.row(InlineKeyboardButton(text="⬅️ Ro'yxatga qaytish", callback_data="admin_pending_requests"))
    
    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()


@admin_dashboard_router.callback_query(F.data.startswith("admin_booking_audit:"), IsAdmin(AdminRole.OWNER))
async def view_booking_audit(query: CallbackQuery, session: AsyncSession):
    booking_id = int(query.data.split(":")[1])
    logs = await get_booking_audit_logs(session, booking_id, limit=15)

    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="⬅️ Buyurtmaga qaytish", callback_data=f"admin_view_booking:{booking_id}"))

    if not logs:
        await query.message.edit_text(
            f"🧾 <b>Audit log #{booking_id}</b>\n\nHozircha admin amallari yozilmagan.",
            reply_markup=keyboard.as_markup(),
        )
        await query.answer()
        return

    text = f"🧾 <b>Audit log #{booking_id}</b>\n\n"
    for log in logs:
        created_at = log.created_at.strftime("%d.%m.%Y %H:%M") if log.created_at else ""
        note = f"\n   {escape(log.note[:180])}" if log.note else ""
        text += (
            f"{created_at} | admin:{log.admin_telegram_id}\n"
            f"   action: <code>{escape(log.action)}</code>{note}\n"
        )

    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()
