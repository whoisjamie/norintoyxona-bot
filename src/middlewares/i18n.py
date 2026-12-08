import json
import os
from typing import Dict, Any, Callable, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession
from src.db.models import User

class SimpleI18nMiddleware(BaseMiddleware):
    def __init__(self, locales_dir: str = "src/locales", default_lang: str = "uz"):
        self.locales = {}
        self.default_lang = default_lang
        # Load locales
        # Assuming run from root
        if not os.path.exists(locales_dir):
            print(f"Warning: Locales dir {locales_dir} not found. CWD: {os.getcwd()}")
            return
            
        for filename in os.listdir(locales_dir):
            if filename.endswith(".json"):
                lang = filename.split(".")[0]
                try:
                    with open(os.path.join(locales_dir, filename), "r", encoding="utf-8") as f:
                        self.locales[lang] = json.load(f)
                except Exception as e:
                    print(f"Error loading locale {filename}: {e}")

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        session: AsyncSession = data.get("session")
        user_lang = self.default_lang
        
        user_id = None
        if isinstance(event, (Message, CallbackQuery)):
             user_id = event.from_user.id

        # Use session to get user lang if available
        # Note: This adds a DB query to every update. Middleware cache or Redis is better, 
        # but for this scale it's acceptable.
        if user_id and session:
            try:
                user = await session.get(User, user_id)
                if user:
                    user_lang = user.language
            except Exception as e:
                print(f"Error fetching user language: {e}")
        
        # Define get_text helper
        def get_text(key: str, **kwargs) -> str:
            # Fallback to default lang if key missing in user lang
            lang_dict = self.locales.get(user_lang, self.locales.get(self.default_lang, {}))
            text = lang_dict.get(key)
            if text is None:
                # Try default lang
                text = self.locales.get(self.default_lang, {}).get(key, key)
            
            if kwargs and isinstance(text, str):
                try:
                    return text.format(**kwargs)
                except KeyError:
                    return text
            return text

        data["i18n"] = get_text
        data["current_lang"] = user_lang
        
        return await handler(event, data)
