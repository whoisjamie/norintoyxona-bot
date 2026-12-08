from sqlalchemy import select
from src.repositories.base import BaseRepository
from src.db.models import Venue

class VenueRepository(BaseRepository[Venue]):
    def __init__(self, session):
        super().__init__(session, Venue)
        
    # BaseRepository.get_all() covers result.scalars().all()
    # But if we need complex ordering:
    async def get_all_active(self):
        # Assuming all in DB are active for now
        return await self.get_all()
