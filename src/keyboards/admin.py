from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

def get_admin_dashboard_keyboard() -> InlineKeyboardBuilder:
    """Asosiy admin paneli klaviaturasini qaytaradi."""
    builder = InlineKeyboardBuilder()

    builder.row(
        InlineKeyboardButton(text="⏳ Kutilayotgan So'rovlar", callback_data="admin_pending_requests")
    )
    builder.row(
        InlineKeyboardButton(text="💳 Depozit Tekshiruvi", callback_data="admin_deposit_queue")
    )
    builder.row(
        InlineKeyboardButton(text="🚫 Bekor qilish so'rovlari", callback_data="admin_cancellation_queue")
    )
    
    builder.add(
        InlineKeyboardButton(text="📅 Bugungi Jadval", callback_data="admin_today"),
        InlineKeyboardButton(text="➕ Buyurtma Qo'shish", callback_data="admin_add_booking"),
    )
    builder.add(
        InlineKeyboardButton(text="🗓️ Oylik Ko'rish", callback_data="admin_view_month"),
        InlineKeyboardButton(text="🔍 Qidiruv", callback_data="admin_search"),
    )
    builder.row(
        InlineKeyboardButton(text="🏛️ To'yxonalarni Boshqarish", callback_data="admin_manage_venues")
    )
    builder.row(
        InlineKeyboardButton(text="📢 Xabar Yuborish (Broadcast)", callback_data="admin_broadcast_start")
    )
    builder.row(
        InlineKeyboardButton(text="📝 Tarkibni Tahrirlash", callback_data="admin_content_editor")
    )
    builder.row(
        InlineKeyboardButton(text="📥 Yuklab Olish (Eksport)", callback_data="admin_export")
    )
    builder.adjust(1, 2, 2, 1, 1)
    return builder


def get_back_to_admin_menu_keyboard() -> InlineKeyboardBuilder:
    """'Orqaga' tugmasi bilan klaviatura qaytaradi."""
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="⬅️ Boshqaruv Paneliga", callback_data="back_to_admin_panel"))
    return builder
