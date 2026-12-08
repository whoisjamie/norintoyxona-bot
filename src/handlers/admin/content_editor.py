from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import AdminRole
from src.handlers.admin.filters import IsAdmin
from src.db.models import FAQ, EventType

admin_content_router = Router()

class ContentEditor(StatesGroup):
    # FAQ States
    waiting_for_faq_question = State()
    waiting_for_faq_answer = State()
    # Event Type States
    waiting_for_event_name = State()

# --- MAIN MENU FOR EDITOR ---
@admin_content_router.callback_query(F.data == "admin_content_editor", IsAdmin(AdminRole.OWNER))
async def content_editor_menu(query: CallbackQuery):
    keyboard = InlineKeyboardBuilder()
    keyboard.row(InlineKeyboardButton(text="❓ FAQ larni boshqarish", callback_data="admin_manage_faq"))
    keyboard.row(InlineKeyboardButton(text="🎉 Tadbir turlarini boshqarish", callback_data="admin_manage_events"))
    keyboard.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_dashboard"))
    
    await query.message.edit_text("<b>Tarkibni Boshqarish (Content Editor)</b>\n\nQaysi bo'limni tahrirlamoqchisiz?", reply_markup=keyboard.as_markup())
    await query.answer()

# --- FAQ MANAGEMENT ---
@admin_content_router.callback_query(F.data == "admin_manage_faq", IsAdmin(AdminRole.OWNER))
async def list_faqs(query: CallbackQuery, session: AsyncSession):
    result = await session.execute(select(FAQ))
    faqs = result.scalars().all()
    
    builder = InlineKeyboardBuilder()
    for faq in faqs:
        builder.row(
            InlineKeyboardButton(text=f"🗑 {faq.question[:20]}...", callback_data=f"delete_faq:{faq.id}")
        )
    builder.row(InlineKeyboardButton(text="➕ Yangi FAQ qo'shish", callback_data="add_new_faq"))
    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_content_editor"))
    
    await query.message.edit_text(f"<b>FAQ Ro'yxati ({len(faqs)})</b>\n\nO'chirish uchun ustiga bosing:", reply_markup=builder.as_markup())
    await query.answer()

@admin_content_router.callback_query(F.data == "add_new_faq", IsAdmin(AdminRole.OWNER))
async def start_add_faq(query: CallbackQuery, state: FSMContext):
    await query.message.answer("Yangi savol matnini kiriting:")
    await state.set_state(ContentEditor.waiting_for_faq_question)
    await query.answer()

@admin_content_router.message(ContentEditor.waiting_for_faq_question, IsAdmin(AdminRole.OWNER))
async def process_faq_question(message: Message, state: FSMContext):
    await state.update_data(question=message.text)
    await message.answer("Endi javob matnini kiriting:")
    await state.set_state(ContentEditor.waiting_for_faq_answer)

@admin_content_router.message(ContentEditor.waiting_for_faq_answer, IsAdmin(AdminRole.OWNER))
async def process_faq_answer(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    question = data.get("question")
    answer = message.text
    
    new_faq = FAQ(question=question, answer=answer)
    session.add(new_faq)
    await session.commit()
    
    await message.answer("✅ Yangi FAQ qo'shildi!")
    await state.clear()
    # Ideally redirect back to list, but message edit is hard from here without keeping original message id
    # Just show a button to go back
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ FAQ ro'yxatiga qaytish", callback_data="admin_manage_faq")]])
    await message.answer("Davom etish:", reply_markup=kb)

@admin_content_router.callback_query(F.data.startswith("delete_faq:"), IsAdmin(AdminRole.OWNER))
async def delete_faq(query: CallbackQuery, session: AsyncSession):
    faq_id = int(query.data.split(":")[1])
    faq = await session.get(FAQ, faq_id)
    if faq:
        await session.delete(faq)
        await session.commit()
        await query.answer("FAQ o'chirildi!", show_alert=True)
    else:
        await query.answer("FAQ topilmadi.", show_alert=True)
    
    # Refresh list
    await list_faqs(query, session)


# --- EVENT TYPE MANAGEMENT ---
@admin_content_router.callback_query(F.data == "admin_manage_events", IsAdmin(AdminRole.OWNER))
async def list_event_types(query: CallbackQuery, session: AsyncSession):
    result = await session.execute(select(EventType))
    events = result.scalars().all()
    
    builder = InlineKeyboardBuilder()
    for event in events:
        builder.row(
            InlineKeyboardButton(text=f"🗑 {event.name}", callback_data=f"delete_event:{event.id}")
        )
    builder.row(InlineKeyboardButton(text="➕ Yangi Tadbir Turi qo'shish", callback_data="add_new_event"))
    builder.row(InlineKeyboardButton(text="⬅️ Orqaga", callback_data="admin_content_editor"))
    
    await query.message.edit_text(f"<b>Tadbir Turlari ({len(events)})</b>\n\nO'chirish uchun ustiga bosing:", reply_markup=builder.as_markup())
    await query.answer()

@admin_content_router.callback_query(F.data == "add_new_event", IsAdmin(AdminRole.OWNER))
async def start_add_event(query: CallbackQuery, state: FSMContext):
    await query.message.answer("Yangi tadbir turi nomini kiriting:")
    await state.set_state(ContentEditor.waiting_for_event_name)
    await query.answer()

@admin_content_router.message(ContentEditor.waiting_for_event_name, IsAdmin(AdminRole.OWNER))
async def process_event_name(message: Message, state: FSMContext, session: AsyncSession):
    name = message.text
    
    # Check duplicate
    exists = await session.scalar(select(EventType).where(EventType.name == name))
    if exists:
        await message.answer("Bunday tadbir turi allaqachon mavjud!")
        return

    new_event = EventType(name=name)
    session.add(new_event)
    await session.commit()
    
    await message.answer("✅ Yangi Tadbir Turi qo'shildi!")
    await state.clear()
    
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Ro'yxatga qaytish", callback_data="admin_manage_events")]])
    await message.answer("Davom etish:", reply_markup=kb)

@admin_content_router.callback_query(F.data.startswith("delete_event:"), IsAdmin(AdminRole.OWNER))
async def delete_event(query: CallbackQuery, session: AsyncSession):
    event_id = int(query.data.split(":")[1])
    # Check if used in bookings? Ideally yes, but soft delete is better. 
    # For now direct delete might fail if foreign key constraint exists.
    # User asked for simple management.
    try:
        event = await session.get(EventType, event_id)
        if event:
            await session.delete(event)
            await session.commit()
            await query.answer("Tadbir turi o'chirildi!", show_alert=True)
        else:
            await query.answer("Topilmadi.", show_alert=True)
    except Exception as e:
        await query.answer("Xatolik! Bu tur band qilingan bo'lishi mumkin.", show_alert=True)
        print(f"Error deleting event: {e}")
    
    # Refresh list
    await list_event_types(query, session)
