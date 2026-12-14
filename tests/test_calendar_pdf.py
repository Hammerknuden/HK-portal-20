from datetime import datetime, timezone
from io import BytesIO

import pandas as pd
from pypdf import PdfReader

from modules.calendar_pdf import create_calendar_pdf


def rows():
    return pd.DataFrame([
        dict(id=1, season=2027, booking_number=145, room_number=1, web="web", movable=True,
             navn="Ægir Østergaard", checkin_date="2027-06-01", checkout_date="2027-06-05"),
        dict(id=-11, season=2027, booking_number="PVT", room_number=6, web="pvt", movable=False,
             navn="Familien", checkin_date="2027-07-01", checkout_date="2027-07-07"),
    ])


def test_full_saved_season_and_timestamp_on_every_page():
    data = rows()
    original = data.copy(deep=True)
    pdf = create_calendar_pdf(data, pd.DataFrame(), 2027,
                              generated_at=datetime(2026, 12, 14, 11, 34, 56, tzinfo=timezone.utc))
    reader = PdfReader(BytesIO(pdf))
    assert len(reader.pages) == 2
    texts = [page.extract_text() for page in reader.pages]
    assert "145" in texts[0] and "PVT" in texts[-1] and "Familien" in texts[-1]
    assert "Ægir" in texts[0]
    for index, (page, text) in enumerate(zip(reader.pages, texts), start=1):
        assert "14-12-2026 kl. 12:34:56 CET" in text
        assert f"Side {index} af 2" in text
        assert float(page.mediabox.width) > float(page.mediabox.height)
    pd.testing.assert_frame_equal(data, original)


def test_long_booking_numbers_and_overlaps_are_not_lost():
    data = pd.DataFrame([dict(id=index, season=2027, booking_number=12345678900 + index,
                             room_number=7, web="bc", movable=True, navn=f"Gæst {index}",
                             checkin_date="2027-06-01", checkout_date="2027-06-02")
                         for index in range(1, 15)])
    pdf = create_calendar_pdf(data, pd.DataFrame(), 2027)
    reader = PdfReader(BytesIO(pdf))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert len(reader.pages) >= 2
    for number in data.booking_number:
        assert str(number) in text
    assert "Temporary (2/2)" in text
    assert "Bookingnøgler" in text


def test_cancelled_and_other_season_bookings_do_not_print():
    data = rows()
    cancelled = data.iloc[[0]].copy().assign(id=2, web="cansl")
    outside = data.iloc[[0]].copy().assign(id=3, booking_number=888888,
                                         checkin_date="2028-07-01", checkout_date="2028-07-03")
    reader = PdfReader(BytesIO(create_calendar_pdf(pd.concat([data, cancelled, outside]), pd.DataFrame(), 2027)))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "145" not in text
    assert "888888" not in text
    assert "PVT" in text


def test_empty_season_produces_a_readable_single_page():
    reader = PdfReader(BytesIO(create_calendar_pdf(pd.DataFrame(), pd.DataFrame(), 2027)))
    assert len(reader.pages) == 1
    assert "Ingen gemte ophold" in reader.pages[0].extract_text()


def test_events_and_year_boundary_stays_are_included():
    data = rows().iloc[[0]].copy().assign(checkin_date="2026-12-30", checkout_date="2027-01-03")
    events = pd.DataFrame([dict(event="Nytårskoncert", start_date="2027-01-01", end_date="2027-01-01")])
    reader = PdfReader(BytesIO(create_calendar_pdf(data, events, 2027)))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "145" in text and "Nytårskoncert" in text
