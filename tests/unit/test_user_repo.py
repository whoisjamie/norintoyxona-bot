import pytest
from src.repositories.user import UserRepository
from src.db.models import User

@pytest.mark.asyncio
async def test_user_repository_create_or_update(session):
    repo = UserRepository(session)
    
    # 1. Create New
    user = await repo.create_or_update(telegram_id=111, full_name="John Doe")
    await session.commit()
    
    assert user.telegram_id == 111
    assert user.full_name == "John Doe"

    # 2. Update Existing
    updated_user = await repo.create_or_update(telegram_id=111, full_name="Jane Doe")
    await session.commit()
    
    assert updated_user.telegram_id == user.telegram_id
    assert updated_user.full_name == "Jane Doe"
    
    # Verify count
    all_users = await repo.get_all()
    assert len(all_users) == 1
