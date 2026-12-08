# FILE: src/handlers/client/faq.py
# (O'zbek tiliga tarjima qilingan versiya)

from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.filters.callback_data import CallbackData
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# To'g'ri import yo'li
from src.db.models import FAQ


class FaqSelectCallback(CallbackData, prefix="faq_select"):
    faq_id: int


faq_router = Router()


async def get_faq_list_keyboard(session: AsyncSession) -> InlineKeyboardBuilder:
    """Har bir FAQ savoli uchun tugma bilan klaviatura yaratadi."""
    builder = InlineKeyboardBuilder()
    faqs = await session.execute(select(FAQ.id, FAQ.question).order_by(FAQ.id))
    for faq in faqs:
        builder.add(
            InlineKeyboardButton(
                text=faq.question,
                callback_data=FaqSelectCallback(faq_id=faq.id).pack()
            )
        )
    builder.adjust(1)
    return builder


@faq_router.callback_query(F.data == "show_faq")
async def show_faq_list(query: CallbackQuery, session: AsyncSession):
    """FAQ savollari ro'yxatini ko'rsatadi."""
    await query.answer()
    keyboard = await get_faq_list_keyboard(session)
    await query.message.edit_text(
        "<b>Ko'p beriladigan savollar (FAQ)</b>\n\n"
        "Javobni ko'rish uchun quyidagi savollardan birini tanlang:",
        reply_markup=keyboard.as_markup()
    )


@faq_router.callback_query(FaqSelectCallback.filter())
async def show_faq_answer(query: CallbackQuery, callback_data: FaqSelectCallback, session: AsyncSession):
    """Tanlangan savolga javobni ko'rsatadi."""
    await query.answer()

    result = await session.execute(select(FAQ).where(FAQ.id == callback_data.faq_id))
    faq = result.scalar_one()

    back_button = InlineKeyboardButton(text="⬅️ Savollarga qaytish", callback_data="show_faq")
    keyboard = InlineKeyboardBuilder().add(back_button)

    # "Q" (Question) o'rniga "S" (Savol) ishlatamiz
    message_text = f"<b>S: {faq.question}</b>\n\n{faq.answer}"

    await query.message.edit_text(message_text, reply_markup=keyboard.as_markup())