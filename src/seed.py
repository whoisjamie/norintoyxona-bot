# FILE: src/seed.py
# (O'zbek tiliga tarjima qilingan versiya)

import asyncio
import os

from sqlalchemy import func, select

# To'g'ri import yo'llari
from src.db.database import async_session_maker
from src.db.models import Venue, Admin, EventType, FAQ


# --- Boshlang'ich ma'lumotlarni aniqlash ---
# Har bir to'yxona uchun 5-6 ta rasm yo'lini vergul bilan ajratib yozing
# Har bir to'yxona uchun 5-6 ta rasm yo'lini vergul bilan ajratib yozing
VENUE_A_PHOTO_PATHS = ""
VENUE_B_PHOTO_PATHS = ""


VENUES_DATA = [
    {
        "name": "Mahmudjon ota zamin",
        "capacity": 500,
        "location_url": "https://maps.google.com/?q=40.9943,71.6483",
        "description": "Katta to'ylar va tantanalar uchun mo'ljallangan hashamatli zal.",
        "latitude": 40.9943,
        "longitude": 71.6483,
        "photo_file_ids": VENUE_A_PHOTO_PATHS,
        "channel_url": "https://t.me/jamshiddev", # Placeholder
        "deposit_card_number": "8600 0000 0000 0000",
        "deposit_receiver_name": "Mahmudjon ota zamin",
        "recommended_deposit_amount": 1000000,
        "deposit_deadline_hours": 24,
    },
    {
        "name": "Oqshom",
        "capacity": 300,
        "location_url": "https://maps.google.com/?q=41.0456,71.6123",
        "description": "Kichikroq davralar uchun mo'ljallangan shinam va zamonaviy maskan.",
        "latitude": 41.0456,
        "longitude": 71.6123,
        "photo_file_ids": VENUE_B_PHOTO_PATHS,
        "channel_url": "https://t.me/jamshiddev", # Placeholder
        "deposit_card_number": "8600 0000 0000 0000",
        "deposit_receiver_name": "Oqshom",
        "recommended_deposit_amount": 1000000,
        "deposit_deadline_hours": 24,
    },
]

class SeedConfigError(RuntimeError):
    """Raised when seeding cannot proceed safely."""


def get_admin_id() -> int | None:
    """Read ADMIN_ID from the environment.

    Returns None when unset. Never falls back to a hardcoded id: silently
    seeding somebody else's telegram id as owner would hand over the bot.
    """
    raw = (os.getenv("ADMIN_ID") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise SeedConfigError(
            f"ADMIN_ID must be a numeric telegram id, got {raw!r}."
        ) from exc

# Tadbir turlari o'zbek tilida
EVENT_TYPES_DATA = [
    {"name": "To'y"},
    {"name": "Tug'ilgan kun"},
    {"name": "Korporativ tadbir"},
    {"name": "Yubiley"},
    {"name": "Unashtiruv"},
]

# FAQ savol-javoblari o'zbek tilida
FAQS_DATA = [
    {
        "question": "To'y uchun boshlang'ich narx qancha?",
        "answer": "To'y paketlarimiz 30,000,000 so'mdan boshlanadi. Bunga zal ijarasi, standart bezaklar va xizmat ko'rsatish xodimlari kiradi. Batafsil ma'lumot uchun biz bilan bog'laning."
    },
    {
        "question": "Ovqatlanish xizmati (catering) bormi?",
        "answer": "Ha, bizda milliy va xalqaro taomlarning keng assortimentini taqdim etuvchi eksklyuziv ichki ovqatlanish jamoasi mavjud. Tashqaridan ovqat olib kelishga ruxsat etilmaydi."
    },
    {
        "question": "Avtoturargoh (parking) mavjudmi?",
        "answer": "Albatta! Bizda 100 dan ortiq avtomobil uchun mo'ljallangan katta, xavfsiz va bepul avtoturargoh mavjud."
    },
]


async def seed_data():
    """Ma'lumotlar bazasini boshlang'ich ma'lumotlar bilan to'ldiradi."""
    print("Ma'lumotlar bazasi to'ldirilmoqda...")

    async with async_session_maker() as session:
        # To'yxonalarni qo'shish
        for venue_data in VENUES_DATA:
            exists = await session.scalar(select(Venue).where(Venue.name == venue_data["name"]))
            if not exists:
                session.add(Venue(**venue_data))
                print(f"To'yxona qo'shildi: {venue_data['name']}")

        # Adminlarni qo'shish
        admin_id = get_admin_id()
        existing_admin_count = await session.scalar(select(func.count()).select_from(Admin))

        if admin_id is not None:
            exists = await session.get(Admin, admin_id)
            if not exists:
                session.add(Admin(user_id=admin_id, role="owner"))
                print(f"Admin qo'shildi: {admin_id}")
        elif existing_admin_count:
            print(
                "WARNING: ADMIN_ID o'rnatilmagan, lekin bazada allaqachon "
                f"{existing_admin_count} ta admin bor. Admin seeding o'tkazib yuborildi."
            )
        else:
            raise SeedConfigError(
                "ADMIN_ID o'rnatilmagan va bazada birorta ham admin yo'q — "
                "botni boshqaradigan odam qolmaydi. .env fayliga o'zingizning "
                "telegram ID'ingizni qo'shing: ADMIN_ID=123456789"
            )

        # Tadbir turlarini qo'shish
        for event_type_data in EVENT_TYPES_DATA:
            exists = await session.scalar(select(EventType).where(EventType.name == event_type_data["name"]))
            if not exists:
                session.add(EventType(**event_type_data))
                print(f"Tadbir turi qo'shildi: {event_type_data['name']}")

        # FAQ savol-javoblarini qo'shish
        for faq_data in FAQS_DATA:
            exists = await session.scalar(select(FAQ).where(FAQ.question == faq_data["question"]))
            if not exists:
                session.add(FAQ(**faq_data))
                print(f"FAQ qo'shildi: {faq_data['question']}")

        await session.commit()
        print("Barcha ma'lumotlar muvaffaqiyatli qo'shildi.")


async def main():
    await seed_data()


if __name__ == "__main__":
    asyncio.run(main())
