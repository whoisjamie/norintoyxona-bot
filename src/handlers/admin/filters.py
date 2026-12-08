from __future__ import annotations

from aiogram.filters import Filter
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from src.db.models import Admin
from src.db.enums import AdminRole


class IsAdmin(Filter):
    def __init__(self, *roles: AdminRole | str):
        self.roles = {str(role) for role in roles}

    async def __call__(self, message: Message | CallbackQuery, session: AsyncSession) -> bool:
        """
        Checks if the user sending the message is in the admins table.
        """
        user = message.from_user
        if not user:
            return False
        result = await session.execute(
            select(Admin).where(Admin.user_id == user.id)
        )
        admin = result.scalar_one_or_none()
        if not admin:
            return False
        if not self.roles:
            return True
        return admin.role in self.roles
