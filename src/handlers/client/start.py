# FILE: src/handlers/client/start.py
# (O'zbek tiliga tarjima qilingan versiya)

import os
from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardButton, CallbackQuery, InputMediaPhoto, FSInputFile, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from src.db.models import Venue, User, EventType
from src.repositories.venue import VenueRepository
from src.services.pricing_service import format_money_uz
from src.repositories.user import UserRepository
from src.callbacks import EventTypeSelectCallback, VenueSelectCallback
from aiogram.filters.callback_data import CallbackData

class VenueGalleryCallback(CallbackData, prefix="venue_gallery"):
    venue_id: int
    photo_index: int
    action: str  # "prev", "next", "back", "show"


client_start_router = Router()

async def get_event_types_keyboard(session: AsyncSession) -> InlineKeyboardBuilder:
    """Tadbir turlarini chiqaruvchi klaviatura."""
    keyboard_builder = InlineKeyboardBuilder()
    result = await session.execute(select(EventType))
    event_types = result.scalars().all()

    for event in event_types:
        keyboard_builder.add(
            InlineKeyboardButton(
                text=event.name,
                callback_data=EventTypeSelectCallback(event_type_id=event.id).pack()
            )
        )
    keyboard_builder.adjust(2)
    keyboard_builder.row(
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
    )
    return keyboard_builder


async def get_venues_list_keyboard(session: AsyncSession, event_type_id: int) -> InlineKeyboardBuilder:
    """To'yxonalar ro'yxati klaviaturasi (Event type tanlangach)."""
    keyboard_builder = InlineKeyboardBuilder()

    venue_repo = VenueRepository(session)
    venues = await venue_repo.get_all()

    venue_buttons = [
        InlineKeyboardButton(
            text=f"🏛️ {venue.name}",
            # Pass event_type_id along with venue_id if needed, but we can store it in FSM state instead.
            # To avoid refactoring all callbacks right now, we will just use VenueSelectCallback and rely on FSM State for event type.
            callback_data=VenueSelectCallback(venue_id=venue.id).pack(),
        ) for venue in venues
    ]
    keyboard_builder.add(*venue_buttons)
    keyboard_builder.adjust(1)

    keyboard_builder.row(
        InlineKeyboardButton(text="⬅️ Ortga (Tadbirlar turi)", callback_data="start_new_booking")
    )
    keyboard_builder.row(
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
    )
    return keyboard_builder

async def get_main_menu_keyboard(session: AsyncSession, _: callable) -> InlineKeyboardBuilder:
    """Asosiy menyu klaviaturasini yaratadi va qaytaradi (Avval tadbir turi tanlanadi)."""
    keyboard_builder = InlineKeyboardBuilder()

    # 0. Mini App tugmasi — faqat WEBAPP_URL sozlangan bo'lsa ko'rinadi.
    # Chat orqali band qilish quyida o'z holicha qoladi: yoshi kattaroq
    # mijozlar odatdagidek davom etaveradi.
    webapp_url = (os.getenv("WEBAPP_URL") or "").strip()
    if webapp_url.startswith("https://"):
        keyboard_builder.row(
            InlineKeyboardButton(
                text="✨ Ilova orqali band qilish",
                web_app=WebAppInfo(url=webapp_url),
            )
        )

    # 1. Tadbir turini tanlash tugmasi (Yangi jarayon boshlanishi)
    keyboard_builder.row(
        InlineKeyboardButton(text="🎉 Yangi tadbir band qilish", callback_data="start_new_booking")
    )

    # 2. Mening buyurtmalarim tugmasi
    keyboard_builder.row(
        InlineKeyboardButton(text="📅 Mening buyurtmalarim", callback_data="my_bookings")
    )

    # 3. FAQ / Yordam tugmasi
    keyboard_builder.row(
        InlineKeyboardButton(text="❓ Ko'p so'raladigan savollar", callback_data="show_faq")
    )
    return keyboard_builder


def get_venue_menu_keyboard(venue_id: int, channel_url: str = None) -> InlineKeyboardBuilder:
    """To'yxona uchun maxsus amallar klaviaturasini yaratadi."""
    keyboard_builder = InlineKeyboardBuilder()

    if channel_url:
        keyboard_builder.row(
            InlineKeyboardButton(text="📢 Kanalni ko'rish", url=channel_url)
        )

    # Removed Check Availability button as per new plan
    # Direct "Book" button proceeds to Calendar
    keyboard_builder.row(
        InlineKeyboardButton(text="📅 Shu to'yxonani band qilish", callback_data=f"book_venue_direct:{venue_id}")
    )
    keyboard_builder.row(
        InlineKeyboardButton(text="⬅️ Ortga (To'yxonalar ro'yxati)", callback_data="back_to_venue_list")
    )
    keyboard_builder.row(
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
    )
    return keyboard_builder

def get_gallery_keyboard(venue_id: int, current_index: int, total_photos: int, channel_url: str = None) -> InlineKeyboardBuilder:
    """Gallery pagination keyboard."""
    builder = InlineKeyboardBuilder()

    # Navigation Row
    prev_index = (current_index - 1) % total_photos
    next_index = (current_index + 1) % total_photos

    builder.row(
        InlineKeyboardButton(
            text="⬅️",
            callback_data=VenueGalleryCallback(venue_id=venue_id, photo_index=prev_index, action="prev").pack()
        ),
        InlineKeyboardButton(
            text=f"{current_index + 1} / {total_photos}",
            callback_data="ignore"
        ),
        InlineKeyboardButton(
            text="➡️",
            callback_data=VenueGalleryCallback(venue_id=venue_id, photo_index=next_index, action="next").pack()
        )
    )

    # Actions (Same as Venue Menu)
    if channel_url:
        builder.row(InlineKeyboardButton(text="📢 Kanalni ko'rish", url=channel_url))

    builder.row(
        InlineKeyboardButton(text="📅 Shu to'yxonani band qilish", callback_data=f"book_venue_direct:{venue_id}")
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ Ortga (To'yxonalar ro'yxati)", callback_data="back_to_venue_list")
    )
    builder.row(
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="back_to_main_menu")
    )

    return builder


from aiogram.fsm.context import FSMContext

@client_start_router.message(CommandStart())
async def start_handler(message: Message, session: AsyncSession, i18n: dict, state: FSMContext):
    """/start buyrug'i uchun ishlovchi."""
    _ = i18n
    await state.clear()
    user_repo = UserRepository(session)

    # Save/Update User via Repository
    user = await user_repo.create_or_update(
        telegram_id=message.from_user.id,
        full_name=message.from_user.full_name
    )
    await session.commit()

    keyboard = await get_main_menu_keyboard(session, _)
    await message.answer(
        _("welcome"),
        reply_markup=keyboard.as_markup()
    )


@client_start_router.callback_query(F.data == "start_new_booking")
async def start_new_booking_flow(query: CallbackQuery, session: AsyncSession):
    """'Yangi tadbir band qilish' bosilganda tadbir turlarini chiqaradi."""
    await query.answer()
    keyboard = await get_event_types_keyboard(session)
    try:
        await query.message.edit_text(
            "Qanday tadbir rejalashtiryapsiz? Tadbir turini tanlang:",
            reply_markup=keyboard.as_markup()
        )
    except Exception:
        await query.message.delete()
        await query.message.answer(
            "Qanday tadbir rejalashtiryapsiz? Tadbir turini tanlang:",
            reply_markup=keyboard.as_markup()
        )

@client_start_router.callback_query(EventTypeSelectCallback.filter())
async def select_event_type_handler(query: CallbackQuery, callback_data: EventTypeSelectCallback, session: AsyncSession, state: FSMContext):
    """Tadbir turi tanlanganda, to'yxonalar ro'yxatini ko'rsatadi."""
    await query.answer()

    # Save the selected event type in FSM state so it's ready for booking
    await state.update_data(event_type_id=callback_data.event_type_id)

    keyboard = await get_venues_list_keyboard(session, callback_data.event_type_id)
    await query.message.edit_text(
        "Ajoyib! Endi o'zingizga yoqqan to'yxonani tanlang:",
        reply_markup=keyboard.as_markup()
    )

@client_start_router.callback_query(F.data == "back_to_venue_list")
async def back_to_venue_list_handler(query: CallbackQuery, session: AsyncSession, state: FSMContext):
    """To'yxona tafsilotlaridan ortga (Ro'yxatga) qaytish."""
    await query.answer()

    user_data = await state.get_data()
    event_type_id = user_data.get("event_type_id")

    if not event_type_id:
        # If no event type in state, fallback to Event types menu
        keyboard = await get_event_types_keyboard(session)
        text = "Qanday tadbir rejalashtiryapsiz? Tadbir turini tanlang:"
    else:
        keyboard = await get_venues_list_keyboard(session, event_type_id)
        text = "O'zingizga yoqqan to'yxonani tanlang:"

    try:
        await query.message.delete() # Because the previous message might have a photo
        await query.message.answer(text, reply_markup=keyboard.as_markup())
    except Exception:
        pass


@client_start_router.callback_query(VenueSelectCallback.filter())
async def select_venue_handler(query: CallbackQuery, callback_data: VenueSelectCallback, session: AsyncSession):
    await query.answer()

    venue = await session.get(Venue, callback_data.venue_id)
    if not venue:
        await query.message.answer("Kechirasiz, bunday to'yxona topilmadi.")
        return

    message_text = (
        f"<b>{venue.name}</b>\n\n"
        f"<i>{venue.description}</i>\n\n"
        f"<b>Sig'imi:</b> {venue.capacity} kishigacha\n"
        f"{_venue_price_line(venue)}"
    )
    keyboard = get_venue_menu_keyboard(venue_id=venue.id, channel_url=venue.channel_url)

    # ... (venue fetching logic remains, assuming we are inside select_venue_handler) ...
    # Wait, replace_file_content targets specific lines.
    # The target block is lines 93 to 141 (image handling).

    await query.message.delete()

    current_photo_index = 0
    markup = get_venue_menu_keyboard(venue.id, venue.channel_url) # Default menu

    if venue.photo_file_ids:
        raw_paths = [path.strip() for path in venue.photo_file_ids.split(',') if path.strip()]
        media_group = []
        for path in raw_paths:
            if "/" in path or "\\" in path:
                if not os.path.isabs(path):
                     path = os.path.join(os.getcwd(), path)
                media_group.append(FSInputFile(path))
            else:
                media_group.append(path)

        if media_group:
            # Gallery Mode
            photo_to_send = media_group[current_photo_index]

            # Create Gallery Keyboard if more than 1 photo
            if len(media_group) > 1:
                markup = get_gallery_keyboard(venue.id, current_photo_index, len(media_group), venue.channel_url)

            try:
                await query.message.answer_photo(
                    photo=photo_to_send,
                    caption=message_text,
                    reply_markup=markup.as_markup()
                )
            except Exception as e:
                print(f"Error sending photo: {e}")
                await query.message.answer(
                    f"⚠️ Rasmlarni yuklashda xatolik yuz berdi.\n\n{message_text}",
                    reply_markup=get_venue_menu_keyboard(venue.id, venue.channel_url).as_markup()
                )
            return

    # Fallback if no photos
    await query.message.answer(message_text, reply_markup=keyboard.as_markup())

    if venue.latitude and venue.longitude:
        await query.bot.send_location(
            chat_id=query.message.chat.id,
            latitude=venue.latitude,
            longitude=venue.longitude
        )


@client_start_router.callback_query(F.data == "back_to_main_menu")
async def back_to_main_menu_handler(query: CallbackQuery, session: AsyncSession, i18n: dict, state: FSMContext):
    """'Orqaga' tugmasini bosganda ishlaydi."""
    _ = i18n
    await query.answer()
    await state.clear() # Clear booking state on returning to main menu
    try:
        await query.message.delete()
    except Exception:
        pass

    keyboard = await get_main_menu_keyboard(session, _)
    await query.message.answer(
        _("welcome"),
        reply_markup=keyboard.as_markup()
    )


@client_start_router.callback_query(VenueGalleryCallback.filter())
async def gallery_navigation_handler(query: CallbackQuery, callback_data: VenueGalleryCallback, session: AsyncSession):
    """Handles Previous/Next buttons in gallery."""
    # await query.answer() # Don't answer immediately to allow smooth pagination or answer with cache_time=0

    venue = await session.get(Venue, callback_data.venue_id)
    if not venue or not venue.photo_file_ids:
        await query.answer("Rasm topilmadi.")
        return

    raw_paths = [path.strip() for path in venue.photo_file_ids.split(',') if path.strip()]
    media_group = []
    for path in raw_paths:
        if "/" in path or "\\" in path:
            if not os.path.isabs(path):
                    path = os.path.join(os.getcwd(), path)
            media_group.append(FSInputFile(path))
        else:
            media_group.append(path)

    total_photos = len(media_group)
    new_index = callback_data.photo_index

    # Wrap around logic is handled in keyboard generation, but good to be safe
    if new_index < 0: new_index = total_photos - 1
    if new_index >= total_photos: new_index = 0

    photo = media_group[new_index]

    text = (
        f"<b>{venue.name}</b>\n\n"
        f"<i>{venue.description}</i>\n\n"
        f"<b>Sig'imi:</b> {venue.capacity} kishigacha\n"
    )

    markup = get_gallery_keyboard(venue.id, new_index, total_photos, venue.channel_url)

    photo_obj = photo
    if isinstance(photo, FSInputFile):
        # InputMediaPhoto needs media as InputFile or string
        media = InputMediaPhoto(media=photo, caption=text)
        try:
             await query.message.edit_media(media=media, reply_markup=markup.as_markup())
        except Exception as e:
            # edit_media with FSInputFile sometimes tricky if file is new upload.
            # But here we assume local file path is stable.
            # However, edit_media usually prefers file_id or URL.
            # If using FSInputFile, it re-uploads.
             await query.message.edit_media(media=media, reply_markup=markup.as_markup())
    else:
        # It's a file_id
        media = InputMediaPhoto(media=photo, caption=text)
        await query.message.edit_media(media=media, reply_markup=markup.as_markup())

    await query.answer()


# The language switcher (/lang, "Tilni o'zgartirish", set_lang:*) was removed
# deliberately. It persisted uz/ru/en, but only 2 of the 24 locale keys were
# ever used: every screen, notification, digest and PDF label is hardcoded
# Uzbek. A user who picked Русский still got a fully Uzbek bot, which is worse
# than offering no choice at all.
#
# `User.language` and the i18n middleware are kept: the Mini App reads the
# language from Telegram and translates properly, and a real translation of
# the bot can re-add this menu once the strings actually exist.


def _venue_price_line(venue) -> str:
    """One line of pricing for a venue card, or nothing when no price is set."""
    if not venue.price_per_guest:
        return ""
    line = f"<b>Narx:</b> {format_money_uz(venue.price_per_guest)} / kishi\n"
    if venue.min_total:
        line += f"<b>Eng kam summa:</b> {format_money_uz(venue.min_total)}\n"
    return line
