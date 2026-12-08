from typing import Optional
from sqlalchemy import select
from src.repositories.base import BaseRepository
from src.db.models import User

class UserRepository(BaseRepository[User]):
    def __init__(self, session):
        super().__init__(session, User)

    async def get_by_telegram_id(self, telegram_id: int) -> Optional[User]:
        result = await self.session.execute(select(User).where(User.telegram_id == telegram_id))
        return result.scalar_one_or_none()

    async def create_or_update(self, telegram_id: int, full_name: str) -> User:
        user = await self.get_by_telegram_id(telegram_id)
        if not user:
            user = User(telegram_id=telegram_id, full_name=full_name)
            self.session.add(user)
        else:
            if user.full_name != full_name:
                user.full_name = full_name
                self.session.add(user) # Mark as modified
        
        # We don't commit here to allow atomic transactions with other operations if needed.
        # But for simple usage, caller should commit.
        return user
