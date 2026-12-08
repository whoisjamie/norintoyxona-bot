# FILE: src/handlers/misc.py
# (Improved version with better UX and admin-specific responses, translated to Uzbek)

from aiogram import Router
from aiogram.types import Message, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.handlers.admin.filters import IsAdmin

# Import the admin filter to make the handler smarter

misc_router = Router()


# --- Admin-specific catch-all handler ---
# This handler will only trigger if the user IS an admin and no other handler caught the message.
@misc_router.message(IsAdmin())
async def unknown_admin_command_handler(message: Message):
    """
    Handles unknown commands from an admin user.
    """
    # Create a button to quickly access the admin panel
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="🔑 Admin Panel", callback_data="back_to_admin_panel"))

    await message.answer(
        "Kechirasiz, admin, bu buyruqni tushunmadim.\n"
        "Boshqaruv paneliga kirish uchun /admin buyrug'ini ishlating yoki quyidagi tugmani bosing.",
        reply_markup=builder.as_markup()
    )


# --- Regular user catch-all handler ---
# This handler will trigger for any user who is NOT an admin.
@misc_router.message()
async def unknown_user_command_handler(message: Message):
    """
    Handles unknown commands from a regular user.
    """
    # Create a button to guide the user back to the start
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="back_to_main_menu"))

    await message.answer(
        "Kechirasiz, bu buyruqni tushunmadim. Iltimos, boshlash uchun /start buyrug'ini ishlating yoki quyidagi tugmani bosing.",
        reply_markup=builder.as_markup()
    )
