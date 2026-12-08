from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from statistics import mean
from urllib.parse import urlencode
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


STAY_NIGHTS = 4
STAY_SOURCES = ("Booking.com", "Direkte booking")
DIRECT_TOTAL_FIELD = "Direkte pris er for 4 nætter"

DIRECT_BOOKING_URLS = {
    "Pension Sandbogaard": "https://sandbogaard.dk/booking/",
    "Langebjerg Pension & Spisested": "https://booking.octopuspms.com/RoomBook?Code=aa091dc6-adef-4936-a29a-aacfcb2e7831",
    "The Falcon Hotel": "https://book.thefalconhotel.dk/da/accommodation/list",
    "Hotel & Restaurant Nordlandet": "https://hotelnordlandet.com/da/booking/",
}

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


def nightly_price(row, source):
    amount = row[source]
    if amount is None or not amount > 0:
        return None
    price = Decimal(str(amount))
    is_total = source == "Booking.com" or (
        source == "Direkte booking" and row.get(DIRECT_TOTAL_FIELD, True)
    )
    return price / STAY_NIGHTS if is_total else price


def selected_market_price(row):
    if not row["Medregn"]:
        return None, ""
    for source in (*STAY_SOURCES, "Egen prisliste"):
        if (price := nightly_price(row, source)) is not None:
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


def format_kr(amount, decimals=0):
    amount = Decimal(str(amount)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return f"{amount:,.{decimals}f}".translate(str.maketrans(",.", ".,")) + " kr."


def create_market_price_pdf(rows, season, checkin=None):
    prices = [price for row in rows if (price := selected_market_price(row)[0]) is not None]
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title=f"Prisliste for Sandvig | Juli {season}")
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    story = [
        Paragraph(f"Prisliste for Sandvig | Juli {season}", styles["Title"]),
        Paragraph("Dobbeltværelse til to med eget bad og morgenmad. Priser pr. værelse pr. nat.", body),
    ]
    if checkin:
        checkout = checkin + timedelta(days=STAY_NIGHTS)
        story.append(Paragraph(f"Sammenligningsperiode {checkin:%d.%m.%Y} til {checkout:%d.%m.%Y}.", body))
    story.append(Spacer(1, 12))

    data = [[Paragraph(f"<b>{label}</b>", body) for label in (
        "Overnatningssted", "Booking.com<br/>Pris pr. nat", "Hotellets hjemmeside<br/>Pris pr. nat", "Kommentar",
    )]]
    for row in rows:
        booking = nightly_price(row, "Booking.com")
        website = nightly_price(row, "Direkte booking")
        comment = row.get("Prisgrundlag", "")
        if website is not None:
            comment = ""
        elif (website := nightly_price(row, "Egen prisliste")) is not None:
            initial = row.get("Oprindelig listepris")
            comment = "Listepris pr. nat." + (f" {comment}" if initial == website else "")
        elif booking is not None:
            comment = "Ingen direkte pris registreret."
        data.append([
            Paragraph(escape(row["Overnatningssted"]), body),
            format_kr(booking, 2) if booking is not None else "-",
            format_kr(website, 2) if website is not None else "-",
            Paragraph(escape(comment), body),
        ])
    table = Table(data, colWidths=[125, 86, 118, document.width - 329], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef4f1")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 1), (2, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.lightgrey),
    ]))
    summary = (
        f"Gennemsnit af {len(prices)} valgte udbydere: {format_kr(mean(prices), 2)} pr. nat."
        if prices else "Ingen valgte udbydere med en registreret pris."
    )
    story.extend([table, Spacer(1, 12), Paragraph(f"<b>{summary}</b>", body)])
    document.build(story)
    return buffer.getvalue()
