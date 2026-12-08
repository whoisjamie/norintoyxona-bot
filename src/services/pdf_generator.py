import io
import logging
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

# Uzbek Latin uses oʻ and gʻ, whose apostrophe is U+02BB MODIFIER LETTER TURNED
# COMMA. Helvetica cannot render it, so venue names and messages come out
# mangled. DejaVu covers it; the Dockerfile installs fonts-dejavu-core.
_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)

BODY_FONT = "Helvetica"
BOLD_FONT = "Helvetica-Bold"


def _register_unicode_font() -> None:
    """Register a Unicode font if one is available on this machine.

    Falls back to Helvetica with a warning rather than failing: a receipt with
    imperfect glyphs still beats no receipt, and local dev often lacks DejaVu.
    """
    global BODY_FONT, BOLD_FONT

    regular = next((p for p in _FONT_CANDIDATES if Path(p).is_file() and "Bold" not in p), None)
    if not regular:
        logger.warning(
            "No Unicode TTF found; PDF receipts will use Helvetica and may "
            "mangle Uzbek oʻ/gʻ. Install fonts-dejavu-core."
        )
        return

    try:
        pdfmetrics.registerFont(TTFont("NtxSans", regular))
        BODY_FONT = "NtxSans"

        bold = Path(regular).with_name(Path(regular).stem + "-Bold.ttf")
        if bold.is_file():
            pdfmetrics.registerFont(TTFont("NtxSans-Bold", str(bold)))
            BOLD_FONT = "NtxSans-Bold"
        else:
            # Better a consistent regular weight than a font that cannot
            # render half the characters.
            BOLD_FONT = "NtxSans"
    except Exception:
        logger.exception("Could not register %s; falling back to Helvetica", regular)


_register_unicode_font()

def generate_booking_pdf(booking, venue) -> io.BytesIO:
    """
    Generates a PDF receipt for the booking.
    Returns: BytesIO object containing the PDF.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    
    # Custom Styles
    # bulletFontName defaults to Helvetica independently of fontName, so set
    # both — otherwise any bulleted text would silently lose its glyphs.
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontName=BOLD_FONT,
        bulletFontName=BOLD_FONT,
        fontSize=24,
        spaceAfter=30,
        alignment=1 # Center
    )

    normal_style = ParagraphStyle(
        'CustomNormal',
        parent=styles['Normal'],
        fontName=BODY_FONT,
        bulletFontName=BODY_FONT,
    )
    
    elements = []
    
    # Header
    elements.append(Paragraph(f"To'yxona Band Qilish - Tasdiqnoma", title_style))
    elements.append(Spacer(1, 12))
    
    # Booking Info
    deposit_amount = getattr(booking, "deposit_amount", None)
    deposit_amount_text = f"{deposit_amount:,} so'm".replace(",", " ") if deposit_amount else "Ko'rsatilmagan"
    deposit_paid_amount = getattr(booking, "deposit_paid_amount", None)
    deposit_paid_amount_text = f"{deposit_paid_amount:,} so'm".replace(",", " ") if deposit_paid_amount else "Ko'rsatilmagan"
    deposit_method = getattr(booking, "deposit_method", None) or "Ko'rsatilmagan"
    deposit_status = getattr(booking, "deposit_status", None) or "Ko'rsatilmagan"

    data = [
        ["Ma'lumot", "Tafsilotlar"],
        ["Buyurtma ID", str(booking.id)],
        ["Sana", booking.date.strftime("%d.%m.%Y")],
        ["To'yxona", venue.name],
        ["Mijoz", booking.client_name],
        ["Telefon", booking.client_phone],
        ["Mehmonlar soni", str(booking.guest_count)],
        ["Tadbir turi", str(booking.event_type_name) if hasattr(booking, 'event_type_name') else "Noma'lum"],
        ["Depozit usuli", str(deposit_method)],
        ["Depozit holati", str(deposit_status)],
        ["So'ralgan depozit", deposit_amount_text],
        ["To'langan depozit", deposit_paid_amount_text],
        # No emoji: text fonts carry no colour-emoji glyphs, so ✅ printed as
        # an empty box on the receipt.
        ["Holat", "TASDIQLANGAN"]
    ]
    
    table = Table(data, colWidths=[2.5*inch, 3.5*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (1, 0), colors.HexColor('#003366')),
        ('TEXTCOLOR', (0, 0), (1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (-1, -1), BODY_FONT),
        ('FONTNAME', (0, 0), (-1, 0), BOLD_FONT),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTSIZE', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))
    
    elements.append(table)
    elements.append(Spacer(1, 40))
    
    # Footer
    elements.append(Paragraph(f"Ushbu hujjat {datetime.now().strftime('%Y-%m-%d %H:%M')} da yaratildi.", normal_style))
    elements.append(Paragraph("Eslatma: Iltimos, ushbu chekni to'yxonaga borganingizda ko'rsating.", normal_style))
    
    doc.build(elements)
    buffer.seek(0)
    return buffer
