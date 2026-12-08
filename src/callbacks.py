from aiogram.filters.callback_data import CallbackData


class EventTypeSelectCallback(CallbackData, prefix="event_type_select"):
    event_type_id: int


class VenueSelectCallback(CallbackData, prefix="venue_select"):
    venue_id: int
