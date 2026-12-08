import pytest
from unittest.mock import AsyncMock, patch
from aiogram.types import Message, User as TelegramUser, Chat
from src.handlers.client.start import start_handler
from src.db.models import User

@pytest.mark.asyncio
async def test_start_handler_creates_user(session):
    # Mock message
    mock_message = AsyncMock(spec=Message)
    mock_message.from_user = TelegramUser(id=999, is_bot=False, first_name="Start", last_name="Tester")
    mock_message.chat = Chat(id=999, type="private")
    mock_message.answer = AsyncMock()
    
    # Mock i18n
    i18n = lambda x: x
    mock_state = AsyncMock()
    
    # Run handler
    # We need to mock get_main_menu_keyboard internal call or just let it run if it uses DB
    # get_main_menu_keyboard uses VenueRepository.
    # We need to populate venues or mock it.
    
    # Let's populate venues using fixture if we had one, or manual
    # But for now let's just run it. If it fails on venue select, it's fine, we test User creation first.
    
    # But wait, get_main_menu_keyboard queries DB.
    # If DB is empty, it returns empty list of venues.
    
    await start_handler(mock_message, session, i18n, mock_state)
    
    # Verify User created
    user = await session.get(User, 999)
    assert user is not None
    assert user.full_name == "Start Tester"
    
    # Verify message sent
    mock_message.answer.assert_called_once()
