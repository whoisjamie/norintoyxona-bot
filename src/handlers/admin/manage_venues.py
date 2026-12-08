import os

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, ContentType
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import AdminRole
from src.db.models import Venue
from src.handlers.admin.filters import IsAdmin

admin_manage_venues_router = Router()

class AdminVenueManagement(StatesGroup):
    waiting_for_photo = State()
    waiting_for_channel_link = State()
    waiting_for_deposit_card = State()
    waiting_for_deposit_receiver = State()
    waiting_for_deposit_amount = State()
    waiting_for_deposit_deadline = State()

async def get_venues_list_keyboard(session: AsyncSession) -> InlineKeyboardBuilder:
    builder = InlineKeyboardBuilder()
    venues = (await session.execute(select(Venue))).scalars().all()
    for venue in venues:
        builder.row(InlineKeyboardButton(text=f"🏛️ {venue.name}", callback_data=f"admin_edit_venue:{venue.id}"))
    builder.row(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))
    return builder

def get_venue_edit_keyboard(venue_id: int) -> InlineKeyboardBuilder:
    builder = InlineKeyboardBuilder()
    builder.add(
        InlineKeyboardButton(text="📷 Rasm qo'shish", callback_data=f"admin_add_venue_photo:{venue_id}"),
        InlineKeyboardButton(text="🗑️ Rasmlarni tozalash", callback_data=f"admin_clear_venue_photos:{venue_id}")
    )
    builder.row(
        InlineKeyboardButton(text="🔗 Kanal linkini o'zgartirish", callback_data=f"admin_set_venue_channel:{venue_id}")
    )
    builder.row(
        InlineKeyboardButton(text="💳 Depozit kartasi", callback_data=f"admin_set_venue_deposit_card:{venue_id}"),
        InlineKeyboardButton(text="👤 Depozit egasi", callback_data=f"admin_set_venue_deposit_receiver:{venue_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="💰 Depozit summasi", callback_data=f"admin_set_venue_deposit_amount:{venue_id}"),
        InlineKeyboardButton(text="⏰ Depozit muddati", callback_data=f"admin_set_venue_deposit_deadline:{venue_id}"),
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_manage_venues")
    )
    return builder

@admin_manage_venues_router.callback_query(F.data == "admin_manage_venues", IsAdmin(AdminRole.OWNER))
async def list_venues(query: CallbackQuery, session: AsyncSession):
    keyboard = await get_venues_list_keyboard(session)
    await query.message.edit_text("<b>To'yxonalarni Boshqarish</b>\n\nTahrirlash uchun to'yxonani tanlang:", reply_markup=keyboard.as_markup())
    await query.answer()

@admin_manage_venues_router.callback_query(F.data.startswith("admin_edit_venue:"), IsAdmin(AdminRole.OWNER))
async def edit_venue_menu(query: CallbackQuery, session: AsyncSession):
    venue_id = int(query.data.split(":")[1])
    venue = await session.get(Venue, venue_id)
    
    if not venue:
        await query.answer("To'yxona topilmadi!", show_alert=True)
        return

    photo_count = len(venue.photo_file_ids.split(',')) if venue.photo_file_ids else 0
    channel_info = venue.channel_url if venue.channel_url else "Kiritilmagan"
    deposit_amount = f"{venue.recommended_deposit_amount:,} so'm".replace(",", " ") if venue.recommended_deposit_amount else "Kiritilmagan"

    text = (
        f"🏛️ <b>{venue.name}</b>\n\n"
        f"<b>Sig'imi:</b> {venue.capacity}\n"
        f"<b>Rasmlar soni:</b> {photo_count}\n"
        f"<b>Kanal havolasi:</b> {channel_info}\n\n"
        f"<b>Depozit karta:</b> {venue.deposit_card_number or 'Kiritilmagan'}\n"
        f"<b>Depozit egasi:</b> {venue.deposit_receiver_name or 'Kiritilmagan'}\n"
        f"<b>Depozit summa:</b> {deposit_amount}\n"
        f"<b>Depozit muddati:</b> {venue.deposit_deadline_hours or 24} soat\n\n"
        "Qanday o'zgarish kiritmoqchisiz?"
    )
    
    keyboard = get_venue_edit_keyboard(venue_id)
    await query.message.edit_text(text, reply_markup=keyboard.as_markup())
    await query.answer()

@admin_manage_venues_router.callback_query(F.data.startswith("admin_add_venue_photo:"), IsAdmin(AdminRole.OWNER))
async def start_add_photo(query: CallbackQuery, state: FSMContext):
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await state.set_state(AdminVenueManagement.waiting_for_photo)
    await query.message.answer("Iltimos, ushbu to'yxona uchun rasm yuboring (bitta rasm):")
    await query.answer()

@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_photo, F.photo, IsAdmin(AdminRole.OWNER))
async def process_venue_photo(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    venue_id = data.get("venue_id")
    venue = await session.get(Venue, venue_id)
    
    if not venue:
        await message.answer("Xatolik: To'yxona topilmadi.")
        await state.clear()
        return

    # Get the largest photo file_id
    file_id = message.photo[-1].file_id
    
    current_photos = venue.photo_file_ids.split(',') if venue.photo_file_ids else []
    current_photos.append(file_id)
    
    # Update DB
    venue.photo_file_ids = ",".join(current_photos)
    await session.commit()
    
    await message.answer(f"✅ Rasm qo'shildi! Jami rasmlar: {len(current_photos)}")
    
    # Return to menu
    keyboard = get_venue_edit_keyboard(venue_id)
    await message.answer("Yana rasm qo'shasizmi yoki qaytasizmi?", reply_markup=keyboard.as_markup())
    await state.clear()

@admin_manage_venues_router.callback_query(F.data.startswith("admin_clear_venue_photos:"), IsAdmin(AdminRole.OWNER))
async def clear_venue_photos(query: CallbackQuery, session: AsyncSession):
    venue_id = int(query.data.split(":")[1])
    venue = await session.get(Venue, venue_id)
    
    if venue:
        venue.photo_file_ids = ""
        await session.commit()
        await query.answer("Rasmlar tozalandi!", show_alert=True)
        # Refresh view
        await edit_venue_menu(query, session)
    else:
        await query.answer("Xatolik!", show_alert=True)

@admin_manage_venues_router.callback_query(F.data.startswith("admin_set_venue_channel:"), IsAdmin(AdminRole.OWNER))
async def start_set_channel(query: CallbackQuery, state: FSMContext):
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await state.set_state(AdminVenueManagement.waiting_for_channel_link)
    await query.message.answer("Telegram kanal havolasini yuboring (masalan: https://t.me/kanalim):")
    await query.answer()

@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_channel_link, F.text, IsAdmin(AdminRole.OWNER))
async def process_venue_channel(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    venue_id = data.get("venue_id")
    venue = await session.get(Venue, venue_id)
    
    if venue:
        venue.channel_url = message.text.strip()
        await session.commit()
        await message.answer("✅ Kanal havolasi yangilandi!")
        
        # Return to menu using a fake callback query message update? 
        # Easier to just send a new message with the menu
        pass
    
    # Show menu again
    keyboard = get_venue_edit_keyboard(venue_id)
    await message.answer("Tahrirlash menyusi:", reply_markup=keyboard.as_markup())
    await state.clear()


async def _start_venue_text_edit(query: CallbackQuery, state: FSMContext, state_value: State, prompt: str):
    venue_id = int(query.data.split(":")[1])
    await state.update_data(venue_id=venue_id)
    await state.set_state(state_value)
    await query.message.answer(prompt)
    await query.answer()


@admin_manage_venues_router.callback_query(F.data.startswith("admin_set_venue_deposit_card:"), IsAdmin(AdminRole.OWNER))
async def start_set_deposit_card(query: CallbackQuery, state: FSMContext):
    await _start_venue_text_edit(query, state, AdminVenueManagement.waiting_for_deposit_card, "Depozit karta raqamini yuboring:")


@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_deposit_card, F.text, IsAdmin(AdminRole.OWNER))
async def process_deposit_card(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    venue = await session.get(Venue, data.get("venue_id"))
    if venue:
        venue.deposit_card_number = message.text.strip()
        await session.commit()
        await message.answer("✅ Depozit karta raqami yangilandi.")
    await message.answer("Tahrirlash menyusi:", reply_markup=get_venue_edit_keyboard(data.get("venue_id")).as_markup())
    await state.clear()


@admin_manage_venues_router.callback_query(F.data.startswith("admin_set_venue_deposit_receiver:"), IsAdmin(AdminRole.OWNER))
async def start_set_deposit_receiver(query: CallbackQuery, state: FSMContext):
    await _start_venue_text_edit(query, state, AdminVenueManagement.waiting_for_deposit_receiver, "Depozit qabul qiluvchi ism-familiyasini yuboring:")


@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_deposit_receiver, F.text, IsAdmin(AdminRole.OWNER))
async def process_deposit_receiver(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    venue = await session.get(Venue, data.get("venue_id"))
    if venue:
        venue.deposit_receiver_name = message.text.strip()
        await session.commit()
        await message.answer("✅ Depozit egasi yangilandi.")
    await message.answer("Tahrirlash menyusi:", reply_markup=get_venue_edit_keyboard(data.get("venue_id")).as_markup())
    await state.clear()


@admin_manage_venues_router.callback_query(F.data.startswith("admin_set_venue_deposit_amount:"), IsAdmin(AdminRole.OWNER))
async def start_set_deposit_amount(query: CallbackQuery, state: FSMContext):
    await _start_venue_text_edit(query, state, AdminVenueManagement.waiting_for_deposit_amount, "Tavsiya etilgan depozit summasini raqam bilan yuboring:")


@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_deposit_amount, F.text, IsAdmin(AdminRole.OWNER))
async def process_deposit_amount(message: Message, state: FSMContext, session: AsyncSession):
    try:
        amount = int(message.text.replace(" ", ""))
    except ValueError:
        await message.answer("Iltimos, summani raqam bilan kiriting.")
        return
    data = await state.get_data()
    venue = await session.get(Venue, data.get("venue_id"))
    if venue:
        venue.recommended_deposit_amount = amount
        await session.commit()
        await message.answer("✅ Depozit summasi yangilandi.")
    await message.answer("Tahrirlash menyusi:", reply_markup=get_venue_edit_keyboard(data.get("venue_id")).as_markup())
    await state.clear()


@admin_manage_venues_router.callback_query(F.data.startswith("admin_set_venue_deposit_deadline:"), IsAdmin(AdminRole.OWNER))
async def start_set_deposit_deadline(query: CallbackQuery, state: FSMContext):
    await _start_venue_text_edit(query, state, AdminVenueManagement.waiting_for_deposit_deadline, "Depozit muddatini soatlarda kiriting (masalan, 24):")


@admin_manage_venues_router.message(AdminVenueManagement.waiting_for_deposit_deadline, F.text, IsAdmin(AdminRole.OWNER))
async def process_deposit_deadline(message: Message, state: FSMContext, session: AsyncSession):
    try:
        hours = int(message.text)
    except ValueError:
        await message.answer("Iltimos, muddatni soatlarda raqam bilan kiriting.")
        return
    if hours <= 0:
        await message.answer("Muddat 0 dan katta bo'lishi kerak.")
        return
    data = await state.get_data()
    venue = await session.get(Venue, data.get("venue_id"))
    if venue:
        venue.deposit_deadline_hours = hours
        await session.commit()
        await message.answer("✅ Depozit muddati yangilandi.")
    await message.answer("Tahrirlash menyusi:", reply_markup=get_venue_edit_keyboard(data.get("venue_id")).as_markup())
    await state.clear()
