from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from statistics import mean
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


COMPETITORS = (
    ("Pension Sandbogaard", 899, False, "Fra-pris uden specifik julidato.", "https://sandbogaard.dk/vaerelser/"),
    ("Badepensionat Sandloppen", 1140, True, "Højsæsonliste med åbningstider for 2025.", "https://www.sandloppen.dk/priser/"),
    ("Hotel Sandvig Havn", 1295, True, "Standardværelse i højsæsonen.", "https://www.hotelsandvighavn.com/vaerelser-lejligheder"),
    ("Hotel Hammersø", 1380, True, "Listepris fra 4. juli. Én nat koster 1.570 kr., hvis den tilbydes.", "https://hotel-hammersoe.dk/da/hotel/vaerelser/dobbeltvaerelse-landside"),
    ("Langebjerg Pension & Spisested", None, False, "Juli-pris afklares ved booking.", "https://langebjerg.dk/vaerelserne/"),
    ("KokkenBerg Restaurant & Hotel", None, False, "Juli-pris afklares ved booking.", "https://kokkenberg.dk/book-ophold/"),
    ("Pension Holmegaard", None, False, "Juli-pris og morgenmadsvilkår afklares ved booking.", "https://www.booking.com/hotel/dk/pension-holmegaard.da.html"),
    ("The Falcon Hotel", None, False, "Juli-pris med morgenmad afklares ved booking.", "https://www.thefalconhotel.dk/da/vaerelser"),
    ("Hotel & Restaurant Nordlandet", None, False, "Dobbeltværelse med morgenmad. Juli-pris afklares ved booking.", "https://hotelnordlandet.com/da/rooms/"),
)


def market_price_summary(rows, premium):
    prices = [
        row["Pris"] for row in rows
        if row["Medregn"] and row["Pris"] is not None and row["Pris"] > 0
    ]
    if not prices:
        return 0, None, None
    average = mean(Decimal(str(price)) for price in prices)
    units = ((average + Decimal(str(premium))) / 50).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return len(prices), average, int(units * 50)


def format_kr(amount):
    amount = Decimal(str(amount)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{amount:,}".replace(",", ".") + " kr."


def create_market_price_pdf(rows, premium, season, own_price=None):
    count, average, suggestion = market_price_summary(rows, premium)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title=f"Prisliste for Sandvig | Juli {season}")
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    story = [
        Paragraph(f"Prisliste for Sandvig | Juli {season}", styles["Title"]),
        Paragraph("Dobbeltværelse til to med eget bad og morgenmad. Priser pr. værelse pr. nat.", body),
        Spacer(1, 12),
    ]
    if own_price is not None:
        story.append(Paragraph(f"Hammerknudens pris inkl. morgenmad: {format_kr(own_price)}", body))
    if count:
        story.extend([
            Paragraph(f"Gennemsnit af {count} valgte priser: {format_kr(average)}", body),
            Paragraph(f"<b>Forslag til Hammerknuden: {format_kr(suggestion)} pr. nat.</b> "
                      f"Gennemsnit + {format_kr(premium)}, afrundet til nærmeste 50 kr.", body),
        ])
    else:
        story.append(Paragraph("Vælg mindst én pris for at beregne et prisforslag.", body))
    story.append(Spacer(1, 12))

    data = [["Overnatningssted", "Pris", "Medregnet", "Prisgrundlag"]]
    for row in rows:
        price = row["Pris"]
        has_price = price is not None and price > 0
        name, url = escape(row["Overnatningssted"]), escape(row["Kilde"])
        data.append([
            Paragraph(f'<link href="{url}" color="#23584e">{name}</link>', body),
            format_kr(price) if has_price else "Mangler",
            "Ja" if has_price and row["Medregn"] else "",
            Paragraph(escape(row["Prisgrundlag"]), body),
        ])
    table = Table(data, colWidths=[145, 66, 66, document.width - 277], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef4f1")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey),
    ]))
    story.extend([
        table,
        Spacer(1, 12),
        Paragraph(
            "Standardværdierne er offentliggjorte listepriser og fra-priser. "
            "Stednavnene linker til kilderne. Lokalt prisgrundlag indsamlet i december 2026.",
            body,
        ),
    ])
    document.build(story)
    return buffer.getvalue()
