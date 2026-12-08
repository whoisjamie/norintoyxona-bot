import calendar
from datetime import datetime
from typing import Set

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram_calendar.simple_calendar import SimpleCalendar, SimpleCalendarCallback

class CustomCalendar(SimpleCalendar):
    def __init__(self, locale: str = None, show_alerts: bool = False):
        super().__init__(locale=locale, show_alerts=show_alerts)

    async def start_calendar(
        self,
        year: int = datetime.now().year,
        month: int = datetime.now().month,
        booked_days: Set[int] = None
    ) -> InlineKeyboardMarkup:
        if booked_days is None:
            booked_days = set()

        today = datetime.now()
        now_year = today.year
        now_month = today.month
        now_day = today.day

        kb = InlineKeyboardBuilder()

        # Month Year Header
        kb.row(
            InlineKeyboardButton(
                text="<<",
                callback_data=SimpleCalendarCallback(act="PREV-YEAR", year=year, month=month, day=1).pack()
            ),
            InlineKeyboardButton(
                text=f"{str(year)}",
                callback_data=SimpleCalendarCallback(act="IGNORE", year=year, month=month, day=1).pack()
            ),
            InlineKeyboardButton(
                text=">>",
                callback_data=SimpleCalendarCallback(act="NEXT-YEAR", year=year, month=month, day=1).pack()
            )
        )

        # Uzbek month names, hardcoded on purpose: relying on system locales
        # made the calendar depend on locale packages being present in the
        # image. 1-indexed to match `month`.
        MONTHS_UZ = [
            "", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
            "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"
        ]
        month_name = MONTHS_UZ[month] if 1 <= month <= 12 else calendar.month_name[month]

        kb.row(
            InlineKeyboardButton(
                text="<",
                callback_data=SimpleCalendarCallback(act="PREV-MONTH", year=year, month=month, day=1).pack()
            ),
            InlineKeyboardButton(
                text=month_name,
                callback_data=SimpleCalendarCallback(act="IGNORE", year=year, month=month, day=1).pack()
            ),
            InlineKeyboardButton(
                text=">",
                callback_data=SimpleCalendarCallback(act="NEXT-MONTH", year=year, month=month, day=1).pack()
            )
        )

        # Week Days
        week_days = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
        kb.row(*[InlineKeyboardButton(text=day, callback_data="IGNORE") for day in week_days])

        # Calendar Rows
        month_days = calendar.monthcalendar(year, month)
        for week in month_days:
            row = []
            for day in week:
                if day == 0:
                    row.append(InlineKeyboardButton(text=" ", callback_data="IGNORE"))
                    continue

                is_booked = day in booked_days
                is_past = (year < now_year) or (year == now_year and month < now_month) or (year == now_year and month == now_month and day < now_day)

                if is_booked:
                    row.append(InlineKeyboardButton(
                        text=f"{day}🔴",
                        callback_data=SimpleCalendarCallback(act="DAY", year=year, month=month, day=day).pack()
                    ))
                elif is_past:
                    row.append(InlineKeyboardButton(
                        text=f"{day}⚪️",
                        callback_data=SimpleCalendarCallback(act="DAY", year=year, month=month, day=day).pack()
                    ))
                else:
                    row.append(InlineKeyboardButton(
                        text=f"{day}🟢",
                        callback_data=SimpleCalendarCallback(act="DAY", year=year, month=month, day=day).pack()
                    ))
            kb.row(*row)

        return kb.as_markup()
