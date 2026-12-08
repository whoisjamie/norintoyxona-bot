import asyncio
from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.enums import AdminRole
from src.handlers.admin.filters import IsAdmin
from src.db.models import User

admin_broadcast_router = Router()

class AdminBroadcast(StatesGroup):
    waiting_for_message = State()
    waiting_for_confirm = State()

@admin_broadcast_router.message(Command("broadcast"), IsAdmin(AdminRole.OWNER))
async def start_broadcast_command(message: Message, state: FSMContext):
    """Starts the broadcast process via command."""
    await start_broadcast_logic(message, state)

@admin_broadcast_router.callback_query(F.data == "admin_broadcast_start", IsAdmin(AdminRole.OWNER))
async def start_broadcast_callback(query: CallbackQuery, state: FSMContext):
    """Starts the broadcast process via button."""
    await query.answer()
    await start_broadcast_logic(query.message, state)

async def start_broadcast_logic(message: Message, state: FSMContext):
    await message.answer(
        "📢 <b>Xabar yuborish (Broadcast)</b>\n\n"
        "Barcha foydalanuvchilarga yubormoqchi bo'lgan xabaringizni kiriting "
        "(matn, rasm, video bo'lishi mumkin).\n\n"
        "Bekor qilish uchun /cancel deb yozing."
    )
    await state.set_state(AdminBroadcast.waiting_for_message)

@admin_broadcast_router.message(AdminBroadcast.waiting_for_message)
async def process_broadcast_message(message: Message, state: FSMContext):
    """Captures the message to broadcast."""
    # Copy the message ID and Chat ID to copy it later
    await state.update_data(
        message_id=message.message_id,
        chat_id=message.chat.id
    )
    
    # Send preview (by copying it back to admin)
    await message.answer("Sizning xabaringiz quyidagicha ko'rinadi:")
    try:
        await message.copy_to(chat_id=message.chat.id)
    except Exception as e:
        await message.answer(f"Xatolik: {e}")
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Tasdiqlash va Yuborish", callback_data="confirm_broadcast"),
            InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_broadcast")
        ]
    ])
    
    await message.answer(
        "Xabarni tasdiqlaysizmi?",
        reply_markup=keyboard
    )
    await state.set_state(AdminBroadcast.waiting_for_confirm)

@admin_broadcast_router.callback_query(F.data == "cancel_broadcast", AdminBroadcast.waiting_for_confirm)
async def cancel_broadcast(query: CallbackQuery, state: FSMContext):
    await state.clear()
    await query.message.edit_text("Xabar yuborish bekor qilindi.")
    await query.answer()

@admin_broadcast_router.callback_query(F.data == "confirm_broadcast", AdminBroadcast.waiting_for_confirm)
async def confirm_broadcast(query: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot):
    data = await state.get_data()
    message_id = data.get("message_id")
    chat_id = data.get("chat_id")
    
    await query.message.edit_text("🚀 Xabar yuborish boshlandi...")
    await state.clear() # Clear state immediately to avoid locking
    
    # Fetch all users
    result = await session.execute(select(User.telegram_id))
    user_ids = result.scalars().all()
    
    count = 0
    blocked = 0
    errors = 0
    
    status_msg = await query.message.answer(f"Status: 0 / {len(user_ids)}")
    
    for uid in user_ids:
        try:
            await bot.copy_message(chat_id=uid, from_chat_id=chat_id, message_id=message_id)
            count += 1
        except Exception as e:
            # Simple error classification
            err_str = str(e).lower()
            if "blocked" in err_str or "user is deactivated" in err_str:
                blocked += 1
                # Optional: Mark user as inactive in DB
            else:
                errors += 1
        
        # Respect limits (approx 20-30 msg/sec)
        await asyncio.sleep(0.05) 
        
        # Update status every 50 users
        if (count + blocked + errors) % 50 == 0:
            try:
                await status_msg.edit_text(f"Yuborilmoqda: {count + blocked + errors} / {len(user_ids)}")
            except:
                pass

    await status_msg.edit_text(
        f"✅ <b>Xabar yuborish yakunlandi!</b>\n\n"
        f"Jami foydalanuvchilar: {len(user_ids)}\n"
        f"✅ Muvaffaqiyatli: {count}\n"
        f"🚫 Bloklagan/O'chirgan: {blocked}\n"
        f"⚠️ Boshqa xatolar: {errors}"
    )
