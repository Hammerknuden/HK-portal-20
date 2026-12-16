"""Readable vector calendar for the booking binder, using saved occupancy only."""
from datetime import datetime
from io import BytesIO
from pathlib import Path

import reportlab
from zoneinfo import ZoneInfo

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth, registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from modules.calendar_view import ROOMS, prepare_bookings
from modules.timeline_colors import booking_color


# Embed the fonts shipped with ReportLab: identical Danish glyphs on server,
# desktop and printer, without relying on system font substitution.
_FONT_DIR = Path(reportlab.__file__).parent / "fonts"
for _name, _file in (("CalendarSans", "Vera.ttf"), ("CalendarBold", "VeraBd.ttf"),
                     ("CalendarItalic", "VeraIt.ttf")):
    registerFont(TTFont(_name, str(_FONT_DIR / _file)))


WIDTH, HEIGHT = landscape(A4)
LEFT, RIGHT, LABEL = 34, 30, 78
GRID_LEFT = LEFT + LABEL
GRID_WIDTH = WIDTH - RIGHT - GRID_LEFT
DAY_WIDTH = GRID_WIDTH / 28
GRID_TOP = HEIGHT - 124
MAX_GRID_HEIGHT = 310


def _text(value):
    return "" if value is None or pd.isna(value) else str(value)


def _fit(text, width, font="CalendarSans", size=9):
    if stringWidth(text, font, size) <= width:
        return text
    while text and stringWidth(text + "...", font, size) > width:
        text = text[:-1]
    return text + "..." if text else ""


def _number(value):
    text = _text(value)
    return text[:-2] if text.endswith(".0") else text


def _event_colour(value):
    try:
        return colors.toColor(_text(value) or "#64748b")
    except ValueError:
        return colors.HexColor("#64748b")


class _CalendarCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.saved_pages = []

    def showPage(self):
        self.saved_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self.saved_pages)
        for state in self.saved_pages:
            self.__dict__.update(state)
            self.setFillColor(colors.HexColor("#475569"))
            self.setFont("CalendarSans", 8)
            self.drawString(LEFT, 23, "Kun gemte ophold. Afrejsedagen er ledig. PVT har intet bookingnummer.")
            self.drawRightString(WIDTH - RIGHT, 23, f"Side {self._pageNumber} af {total}")
            super().showPage()
        super().save()


def _header(pdf, season, timestamp, start=None, end=None, continuation=False):
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.setFont("CalendarBold", 9)
    pdf.drawString(LEFT, HEIGHT - 30, "HAMMERKNUDEN SOMMERPENSION")
    pdf.setFont("CalendarSans", 9)
    pdf.drawRightString(WIDTH - RIGHT, HEIGHT - 30, f"Udskrevet {timestamp}")
    pdf.setFont("CalendarBold", 21)
    pdf.drawString(LEFT, HEIGHT - 58, f"Sæsonkalender {season}")
    pdf.setFont("CalendarSans", 11)
    if start is not None:
        title = f"{start:%d-%m-%Y} til {(end - pd.Timedelta(days=1)):%d-%m-%Y}"
        pdf.drawString(LEFT, HEIGHT - 79, title + (" - fortsat" if continuation else ""))
    for index, (label, colour) in enumerate((("web", "#16a34a"), ("bc", "#2563eb"),
                                            ("FM", "#ea580c"), ("Låst", "#dc2626"),
                                            ("pvt", "#facc15"), ("Øvrige", "#94a3b8"))):
        x = WIDTH - RIGHT - 306 + index * 51
        pdf.setFillColor(colors.HexColor(colour))
        pdf.rect(x, HEIGHT - 77, 9, 9, fill=1, stroke=0)
        pdf.setFillColor(colors.HexColor("#334155"))
        pdf.setFont("CalendarSans", 9)
        pdf.drawString(x + 13, HEIGHT - 76, label)


def _lanes(rows):
    lanes = []
    for row in rows.sort_values(["checkin_date", "checkout_date", "id"], kind="stable").to_dict("records"):
        lane = next((lane for lane in lanes if lane[-1]["checkout_date"] <= row["checkin_date"]), None)
        if lane is None:
            lanes.append([row])
        else:
            lane.append(row)
    return lanes or [[]]


def _groups(rows, max_height=MAX_GRID_HEIGHT):
    pages, page, height = [], [], 0
    for room, label in ROOMS.items():
        lanes = _lanes(rows[rows.room_number == room])
        lane_count = max(1, min(9, int((max_height - 6) // 29)))
        chunks = [lanes[index:index + lane_count] for index in range(0, len(lanes), lane_count)]
        for index, chunk in enumerate(chunks):
            row_height = max(38, len(chunk) * 29 + 6)
            if page and height + row_height > max_height:
                pages.append(page)
                page, height = [], 0
            title = label if len(chunks) == 1 else f"{label} ({index + 1}/{len(chunks)})"
            page.append((title, chunk, row_height))
            height += row_height
    return [*pages, page] if page else pages


def _event_labels(events, start):
    """Place names inside the coloured periods, in a band above the rooms."""
    labels, lanes = [], []
    for begin, finish, title, colour, _ in sorted(events, key=lambda event: event[0]):
        x1 = GRID_LEFT + max(0, (begin - start).days) * DAY_WIDTH
        x2 = GRID_LEFT + min(28, (finish - start).days + 1) * DAY_WIDTH
        width = x2 - x1 - 6
        lines, line = [], ""
        # Character wrapping also handles a long event name in a one-day area.
        for character in title or "Event":
            if line and stringWidth(line + character, "CalendarBold", 8) > width:
                lines.append(line.strip())
                line = ""
            line += character
        if line:
            lines.append(line.strip())
        if len(lines) > 4:
            lines = [*lines[:3], _fit("".join(lines[3:]), width, "CalendarBold", 8)]
        lane = next((index for index, value in enumerate(lanes) if value[0] <= x1), len(lanes))
        height = len(lines) * 10 + 7
        if lane == len(lanes):
            lanes.append([x2, height])
        else:
            lanes[lane] = [x2, max(lanes[lane][1], height)]
        labels.append((x1, x2, lines, colour, lane))
    band = min(180, sum(value[1] for value in lanes) + 5) if lanes else 0
    offsets = [sum(value[1] for value in lanes[:index]) for index in range(len(lanes))]
    return labels, offsets, band


def _key_pages(pdf, entries, bottom, season, timestamp, start, end):
    """Keep full long booking numbers and event names readable, on extra pages if needed."""
    column_width = (WIDTH - LEFT - RIGHT - 24) / 2
    lines = []
    for entry in entries:
        text, colour = entry if isinstance(entry, tuple) else (entry, None)
        first_line = True
        for line in simpleSplit(text, "CalendarSans", 9, column_width - 12):
            # Also wrap an unusually long unbroken word; never clip or loop.
            while stringWidth(line, "CalendarSans", 9) > column_width - 12:
                cut = len(line)
                while stringWidth(line[:cut], "CalendarSans", 9) > column_width - 12:
                    cut -= 1
                lines.append((line[:cut], colour if first_line else None))
                first_line = False
                line = line[cut:]
            lines.append((line, colour if first_line else None))
            first_line = False
        lines.append(("", None))
    first = True
    while lines:
        if not first:
            _header(pdf, season, timestamp, start, end, continuation=True)
            bottom = GRID_TOP + 10
        pdf.setFillColor(colors.HexColor("#334155"))
        pdf.setFont("CalendarBold", 9)
        pdf.drawString(LEFT, bottom, "Bookingnøgler og events" if first else "Bookingnøgler og events - fortsat")
        pdf.setFont("CalendarSans", 9)
        for column in range(2):
            y = bottom - 16
            while lines and y >= 55:
                line, colour = lines.pop(0)
                if line:
                    x = LEFT + column * (column_width + 24)
                    if colour is not None:
                        pdf.setFillColor(colour)
                        pdf.rect(x, y - 1, 8, 8, fill=1, stroke=0)
                    pdf.setFillColor(colors.HexColor("#334155"))
                    pdf.drawString(x + 12, y, line)
                y -= 12 if line else 5
        if lines:
            pdf.setFont("CalendarItalic", 8)
            pdf.drawString(LEFT, 40, "Bookingnøgler og events fortsætter på næste side.")
        pdf.showPage()
        first = False


def create_calendar_pdf(bookings, events, season, *, generated_at=None):
    """Print every occupied season date, in Monday-aligned four-week windows.

    Separate lanes and continuation sheets preserve overlaps (e.g. Temporary).
    Short bars use a reference key rather than shrinking an unreadable number.
    """
    moment = generated_at or datetime.now(ZoneInfo("Europe/Copenhagen"))
    moment = (moment.replace(tzinfo=ZoneInfo("Europe/Copenhagen")) if moment.tzinfo is None
              else moment.astimezone(ZoneInfo("Europe/Copenhagen")))
    timestamp = moment.strftime("%d-%m-%Y kl. %H:%M:%S %Z")
    rows = prepare_bookings(bookings, season)
    if not rows.empty:
        rows = rows.copy()
        rows["room_number"] = pd.to_numeric(rows.room_number, errors="coerce")
        rows = rows[rows.room_number.isin(ROOMS)].copy()
    buffer = BytesIO()
    pdf = _CalendarCanvas(buffer, pagesize=(WIDTH, HEIGHT), pageCompression=1)
    pdf.setTitle(f"Sæsonkalender {season} - {timestamp}")
    pdf.setAuthor("Hammerknuden Sommerpension")
    pdf.setCreator("Hammerknuden Portal")
    if rows.empty:
        _header(pdf, season, timestamp)
        pdf.setFont("CalendarSans", 13)
        pdf.drawString(LEFT, HEIGHT - 125, "Ingen gemte ophold i den valgte sæson.")
        pdf.showPage()
        pdf.save()
        return buffer.getvalue()
    first = max(rows.checkin_date.min(), pd.Timestamp(season, 1, 1))
    last = min(rows.checkout_date.max(), pd.Timestamp(season + 1, 1, 1))
    start = first.normalize() - pd.Timedelta(days=first.weekday())
    while start < last:
        end = start + pd.Timedelta(days=28)
        visible = rows[(rows.checkin_date < end) & (rows.checkout_date > start)].copy()
        # Include empty four-week gaps: page order remains a continuous calendar.
        if visible.empty:
            visible = rows.iloc[:0].copy()
        event_rows = []
        for event in events.to_dict("records"):
            begin = pd.to_datetime(event.get("start_date"), errors="coerce")
            finish = pd.to_datetime(event.get("end_date"), errors="coerce")
            if pd.notna(begin) and pd.notna(finish) and begin < end and finish >= start and finish >= begin:
                try:
                    opacity = float(event.get("opacity", 0.10))
                except (TypeError, ValueError):
                    opacity = 0.10
                if pd.isna(opacity):
                    opacity = 0.10
                event_rows.append((begin, finish, _text(event.get("event")),
                                   _event_colour(event.get("color")), max(0, min(1, opacity))))
        event_labels, event_offsets, event_band = _event_labels(event_rows, start)
        for part, group in enumerate(_groups(visible, MAX_GRID_HEIGHT - event_band)):
            _header(pdf, season, timestamp, start, end, continuation=part > 0)
            room_top = GRID_TOP - event_band
            grid_bottom = room_top - sum(item[2] for item in group)
            for day in range(28):
                current = start + pd.Timedelta(days=day)
                x = GRID_LEFT + day * DAY_WIDTH
                if current.weekday() >= 5:
                    pdf.setFillColor(colors.HexColor("#f1f5f9"))
                    pdf.rect(x, grid_bottom, DAY_WIDTH, GRID_TOP - grid_bottom, fill=1, stroke=0)
                if current.year != season:
                    pdf.setFillColor(colors.HexColor("#e2e8f0"))
                    pdf.rect(x, grid_bottom, DAY_WIDTH, GRID_TOP - grid_bottom, fill=1, stroke=0)
                pdf.setFillColor(colors.HexColor("#334155"))
                pdf.setFont("CalendarBold", 9)
                pdf.drawCentredString(x, GRID_TOP + 7, str(current.day))
                if current.weekday() == 0:
                    pdf.setFont("CalendarBold", 8)
                    pdf.drawString(x + 3, GRID_TOP + 25,
                                   f"Uge {current.isocalendar().week} / {current.month:02d}")
            pdf.drawCentredString(GRID_LEFT + GRID_WIDTH, GRID_TOP + 7, str(end.day))
            for begin, finish, _, colour, opacity in event_rows:
                x1 = GRID_LEFT + max(0, (begin - start).days) * DAY_WIDTH
                x2 = GRID_LEFT + min(28, (finish - start).days + 1) * DAY_WIDTH
                pdf.setFillColor(colors.Color(*(1 - opacity + channel * opacity
                                               for channel in (colour.red, colour.green, colour.blue))))
                pdf.rect(x1, grid_bottom, x2 - x1, GRID_TOP - grid_bottom, fill=1, stroke=0)
                pdf.setFillColor(colour)
                pdf.rect(x1, GRID_TOP - 3, x2 - x1, 3, fill=1, stroke=0)
            # Keep date boundaries sharp over event shading.
            for day in range(29):
                x = GRID_LEFT + day * DAY_WIDTH
                pdf.setStrokeColor(colors.HexColor("#cbd5e1"))
                pdf.setLineWidth(0.7 if day % 7 == 0 else 0.25)
                pdf.line(x, GRID_TOP, x, grid_bottom)
            if event_band:
                pdf.setFillColor(colors.HexColor("#334155"))
                pdf.setFont("CalendarBold", 9)
                pdf.drawString(LEFT, GRID_TOP - 16, "Events")
                for x1, x2, lines, colour, lane in event_labels:
                    offset = event_offsets[lane]
                    height = len(lines) * 10 + 5
                    if offset + height > event_band:
                        continue  # Full names are also retained in the event key below.
                    top = GRID_TOP - 3 - offset
                    pdf.setFillColor(colors.Color(*(0.84 + channel * 0.16 for channel in
                                                   (colour.red, colour.green, colour.blue))))
                    pdf.setStrokeColor(colour)
                    pdf.setLineWidth(0.5)
                    pdf.rect(x1, top - height, x2 - x1, height, fill=1, stroke=1)
                    pdf.setFillColor(colors.HexColor("#334155"))
                    pdf.setFont("CalendarBold", 8)
                    for index, line in enumerate(lines):
                        pdf.drawString(x1 + 3, top - 10 - index * 10, line)
                pdf.setStrokeColor(colors.HexColor("#cbd5e1"))
                pdf.line(LEFT, room_top, WIDTH - RIGHT, room_top)
            keys, y = [], room_top
            for label, lanes, row_height in group:
                pdf.setFillColor(colors.HexColor("#334155"))
                pdf.setFont("CalendarBold", 9)
                pdf.drawString(LEFT, y - 22, label)
                for lane_index, lane in enumerate(lanes):
                    top = y - 5 - lane_index * 29
                    for row in lane:
                        left = max(row["checkin_date"], start, pd.Timestamp(season, 1, 1))
                        right = min(row["checkout_date"], end, pd.Timestamp(season + 1, 1, 1))
                        if left >= right:
                            continue
                        x = GRID_LEFT + (left - start).days * DAY_WIDTH
                        width = (right - left).days * DAY_WIDTH
                        private = _text(row.get("web")).lower() == "pvt"
                        label_text = "PVT" if private else _number(row.get("booking_number"))
                        name = _text(row.get("navn"))
                        if stringWidth(label_text, "CalendarBold", 9) > width - 5:
                            key = chr(65 + len(keys) // 26) + chr(65 + len(keys) % 26)
                            keys.append(f"{key}: {label_text} | Vær. {int(row['room_number'])} | "
                                        f"{row['checkin_date']:%d-%m} til {row['checkout_date']:%d-%m} | {name}")
                            label_text = key
                        colour = colors.HexColor(booking_color(row.get("booking_number"), row.get("web"), row.get("movable", True)))
                        pdf.setFillColor(colour)
                        pdf.setStrokeColor(colors.HexColor("#334155"))
                        pdf.setLineWidth(0.35)
                        pdf.rect(x, top - 24, width, 24, fill=1, stroke=1)
                        pdf.setFillColor(colors.HexColor("#422006") if private else colors.white)
                        pdf.setFont("CalendarBold", 9)
                        pdf.drawString(x + 3, top - 10, label_text)
                        pdf.setFont("CalendarSans", 8)
                        pdf.drawString(x + 3, top - 20, _fit(name, width - 6, size=8))
                        pdf.setFillColor(colors.HexColor("#334155"))
                        pdf.setFont("CalendarBold", 8)
                        if row["checkin_date"] < left:
                            pdf.drawString(x - 6, top - 15, "<")
                        if row["checkout_date"] > right:
                            pdf.drawString(x + width + 1, top - 15, ">")
                y -= row_height
                pdf.setStrokeColor(colors.HexColor("#cbd5e1"))
                pdf.setLineWidth(0.4)
                pdf.line(LEFT, y, WIDTH - RIGHT, y)
            pdf.setStrokeColor(colors.HexColor("#64748b"))
            pdf.rect(GRID_LEFT, grid_bottom, GRID_WIDTH, GRID_TOP - grid_bottom, fill=0, stroke=1)
            keys.extend((f"Event {begin:%d-%m} til {finish:%d-%m}: {title}", colour)
                        for begin, finish, title, colour, _ in event_rows)
            if keys:
                _key_pages(pdf, keys, grid_bottom - 23, season, timestamp, start, end)
            else:
                pdf.showPage()
        start = end
    pdf.save()
    return buffer.getvalue()
