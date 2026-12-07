from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from statistics import mean
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


BOOKING_SLUGS = {
    "Pension Sandbogaard": "pension-sandbogaard",
    "Badepensionat Sandloppen": "badepensionat-sandloppen",
    "Hotel Sandvig Havn": "sandvig-havn-allinge",
    "Langebjerg Pension & Spisested": "pension-langebjerg",
    "KokkenBerg Restaurant & Hotel": "kokkenberg",
    "Pension Holmegaard": "pension-holmegaard",
    "The Falcon Hotel": "the-falcon-allinge",
    "Hotel & Restaurant Nordlandet": "nordlandet",
}


COMPETITORS = (
    ("Pension Sandbogaard", 899, False, "Fra-pris uden specifik julidato.", "https://sandbogaard.dk/vaerelser/"),
    ("Badepensionat Sandloppen", 1140, True, "Højsæsonliste med åbningstider for 2025.", "https://www.sandloppen.dk/priser/"),
    ("Hotel Sandvig Havn", 1295, True, "Standardværelse i højsæsonen.", "https://www.hotelsandvighavn.com/vaerelser-lejligheder"),
    ("Hotel Hammersø", 1380, True, "Listepris fra 4. juli. Én nat koster 1.570 kr., hvis den tilbydes.", "https://hotel-hammersoe.dk/da/hotel/vaerelser/dobbeltvaerelse-landside"),
    ("Langebjerg Pension & Spisested", None, False, "Juli-pris afklares ved booking.", "https://langebjerg.dk/vaerelserne/"),
    ("KokkenBerg Restaurant & Hotel", None, False, "Juli-pris afklares ved booking.", "https://kokkenberg.dk/book-ophold/"),
    ("Pension Holmegaard", None, False, "Juli-pris og morgenmadsvilkår afklares ved booking.", ""),
    ("The Falcon Hotel", None, False, "Juli-pris med morgenmad afklares ved booking.", "https://www.thefalconhotel.dk/da/vaerelser"),
    ("Hotel & Restaurant Nordlandet", None, False, "Dobbeltværelse med morgenmad. Juli-pris afklares ved booking.", "https://hotelnordlandet.com/da/rooms/"),
)


def booking_url(name, checkin, checkout):
    params = {
        "checkin": checkin, "checkout": checkout, "group_adults": 2,
        "group_children": 0, "no_rooms": 1, "selected_currency": "DKK",
    }
    if slug := BOOKING_SLUGS.get(name):
        return f"https://www.booking.com/hotel/dk/{slug}.da.html?{urlencode(params)}"
    params["ss"] = f"{name}, Allinge-Sandvig"
    return f"https://www.booking.com/searchresults.da.html?{urlencode(params)}"


def selected_market_price(row):
    if not row["Medregn"]:
        return None, ""
    for source in ("Booking.com", "Egen prisliste"):
        price = row[source]
        if price is not None and price > 0:
            return price, source
    return None, ""


def market_price_summary(rows, premium):
    prices = [price for row in rows if (price := selected_market_price(row)[0]) is not None]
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


def create_market_price_pdf(rows, premium, season, own_price=None, checkin=None):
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
    if checkin:
        story.append(Paragraph(f"Booking.com: pris for én nat med ankomst {checkin:%d.%m.%Y}.", body))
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

    data = [["Overnatningssted", "Booking.com", "Egen prisliste", "Kilde medregnet"]]
    for row in rows:
        name = escape(row["Overnatningssted"])
        entries = [Paragraph(name, body)]
        for source, link_key in (("Booking.com", "Booking-link"), ("Egen prisliste", "Hotel-link")):
            price, link = row[source], row.get(link_key)
            label = format_kr(price) if price is not None and price > 0 else "Mangler"
            if link:
                label = f'<link href="{escape(link)}" color="#23584e">{label}</link>'
            entries.append(Paragraph(label, body))
        data.append([*entries, selected_market_price(row)[1]])
    table = Table(data, colWidths=[145, 77, 78, document.width - 300], repeatRows=1)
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
            "Der medregnes højst én pris pr. hotel. Booking.com bruges først, og hotellets "
            "egen pris bruges, hvis Booking.com-feltet er tomt. Prisfelterne linker til kilderne.",
            body,
        ),
    ])
    document.build(story)
    return buffer.getvalue()
