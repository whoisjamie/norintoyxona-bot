try:
    from enum import StrEnum
except ImportError:
    from enum import Enum

    class StrEnum(str, Enum):
        def __str__(self) -> str:
            return self.value

class BookingStatus(StrEnum):
    PENDING = "PENDING"
    HELD = "HELD"
    DEPOSIT_PENDING = "DEPOSIT_PENDING"
    DEPOSIT_SUBMITTED = "DEPOSIT_SUBMITTED"
    CANCELLATION_REQUESTED = "CANCELLATION_REQUESTED"
    BOOKED = "BOOKED"
    DECLINED = "DECLINED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class AdminRole(StrEnum):
    OWNER = "owner"
    MANAGER = "manager"
    VIEWER = "viewer"


class DepositMethod(StrEnum):
    TRANSFER = "TRANSFER"
    IN_PERSON = "IN_PERSON"


class DepositStatus(StrEnum):
    NOT_REQUESTED = "NOT_REQUESTED"
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class WaitlistStatus(StrEnum):
    #: Waiting for the date to free up.
    ACTIVE = "ACTIVE"
    #: The date freed and the client was told. They may or may not act on it.
    NOTIFIED = "NOTIFIED"
    #: The client went on to book this venue/date.
    CONVERTED = "CONVERTED"
    #: The client withdrew.
    CANCELLED = "CANCELLED"
    #: The date passed without ever freeing up.
    EXPIRED = "EXPIRED"


ACTIVE_BOOKING_STATUSES = (
    BookingStatus.HELD,
    BookingStatus.DEPOSIT_PENDING,
    BookingStatus.DEPOSIT_SUBMITTED,
    BookingStatus.CANCELLATION_REQUESTED,
    BookingStatus.BOOKED,
)

#: Entries still worth acting on. NOTIFIED stays here so a client who was told
#: about a freed date keeps seeing it, and is not told twice.
OPEN_WAITLIST_STATUSES = (
    WaitlistStatus.ACTIVE,
    WaitlistStatus.NOTIFIED,
)
