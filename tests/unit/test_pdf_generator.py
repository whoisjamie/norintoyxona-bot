"""Tests for the booking receipt PDF.

The reason this file exists: Uzbek Latin writes oʻ and gʻ with U+02BB, which
Helvetica cannot render. Receipts used to come out with venue names mangled.
"""

import datetime
import types

import pytest

from src.services import pdf_generator
from src.services.pdf_generator import generate_booking_pdf

# A venue name using both affected characters.
UZBEK_NAME = "Toʻyxona Gʻalaba"


def _fake_booking():
    return types.SimpleNamespace(
        id=42,
        date=datetime.date(2026, 9, 17),
        client_name="Dilnoza Rasulova",
        client_phone="+998901234567",
        guest_count=250,
        event_type_name="Toʻy",
        deposit_amount=1_000_000,
        deposit_paid_amount=1_000_000,
        deposit_method="TRANSFER",
        deposit_status="APPROVED",
    )


def test_receipt_generates_and_is_a_pdf():
    buffer = generate_booking_pdf(_fake_booking(), types.SimpleNamespace(name=UZBEK_NAME))
    content = buffer.read()

    assert content.startswith(b"%PDF-")
    assert len(content) > 1000


def test_uzbek_characters_do_not_crash_generation():
    """Whatever font is available, a receipt must still be produced."""
    booking = _fake_booking()
    booking.client_name = "Gʻulomjon Oʻrinov"

    buffer = generate_booking_pdf(booking, types.SimpleNamespace(name=UZBEK_NAME))

    assert buffer.read().startswith(b"%PDF-")


@pytest.mark.skipif(
    pdf_generator.BODY_FONT == "Helvetica",
    reason="No Unicode TTF on this machine; only the fallback path is exercised.",
)
def test_unicode_font_is_embedded_when_available():
    """When a Unicode font is found, it must actually be applied.

    Registering the font but leaving the styles on Helvetica would look fine in
    code review and still produce mangled receipts, so this checks the output:
    /FontFile2 is a TrueType font embedded in the PDF, which never appears when
    only the base-14 fonts are used.
    """
    buffer = generate_booking_pdf(_fake_booking(), types.SimpleNamespace(name=UZBEK_NAME))
    content = buffer.read()

    assert b"/FontFile2" in content, "no TrueType font embedded — styles still on Helvetica"
    # Note: a bare /BaseFont /Helvetica always appears — reportlab writes a
    # default canvas font resource whether or not any text uses it. Its
    # presence proves nothing, so it is not asserted on.


def test_missing_optional_fields_are_handled():
    booking = _fake_booking()
    booking.deposit_amount = None
    booking.deposit_paid_amount = None
    booking.deposit_method = None
    booking.deposit_status = None

    buffer = generate_booking_pdf(booking, types.SimpleNamespace(name=UZBEK_NAME))

    assert buffer.read().startswith(b"%PDF-")
