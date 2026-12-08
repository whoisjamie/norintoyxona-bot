# FILE: src/handlers/admin/export.py
# (O'zbek tiliga tarjima qilingan versiya)

import csv
import datetime
import io

from aiogram import Router, F
from aiogram.types import CallbackQuery, BufferedInputFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# To'g'ri import yo'llari
from src.db.enums import AdminRole
from src.handlers.admin.filters import IsAdmin
from src.services.digests import create_daily_export_csv

admin_export_router = Router()

@admin_export_router.callback_query(F.data == "admin_export", IsAdmin(AdminRole.OWNER))
async def export_bookings_handler(query: CallbackQuery, session: AsyncSession):
    """'Export Bookings' tugmasini bosishni qayta ishlaydi. CSV fayl yaratadi va yuboradi."""
    await query.answer("Buyurtmalar hisoboti yaratilmoqda...", show_alert=False)

    csv_bytes, filename = await create_daily_export_csv(session)

    if not csv_bytes:
        await query.message.answer("Eksport qilish uchun kelgusi tasdiqlangan buyurtmalar mavjud emas.")
        return

    input_file = BufferedInputFile(
        file=csv_bytes,
        filename=filename
    )

    await query.message.answer_document(
        document=input_file,
        caption="Bu yerda kelgusi buyurtmalar hisoboti."
    )
