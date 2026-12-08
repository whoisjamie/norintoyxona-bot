import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from src.db.models import Base, User, Venue, EventType

# Use in-memory SQLite for testing.
# NOTE: SQLite ignores the Postgres partial unique index
# `uq_bookings_active_venue_date`, so the real double-booking guard is NOT
# exercised here. See tests/integration/ for the Postgres-backed concurrency test.
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest_asyncio.fixture
async def test_engine():
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

@pytest_asyncio.fixture
async def session(test_engine):
    async_session = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as s:
        yield s
        await s.rollback()

@pytest_asyncio.fixture
async def sample_user(session):
    user = User(telegram_id=123456789, full_name="Test User", phone_number="+998901234567")
    session.add(user)
    await session.commit()
    return user

@pytest_asyncio.fixture
async def sample_venue(session):
    venue = Venue(
        name="Test Palace",
        capacity=200,
        description="Test venue",
        deposit_card_number="8600000000000000",
        deposit_receiver_name="Test Receiver",
        recommended_deposit_amount=1000000,
        deposit_deadline_hours=24,
    )
    session.add(venue)
    await session.commit()
    return venue


@pytest_asyncio.fixture
async def sample_event_type(session):
    event_type = EventType(name="Wedding")
    session.add(event_type)
    await session.commit()
    return event_type
