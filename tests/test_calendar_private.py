from datetime import date
from unittest.mock import MagicMock

import pandas as pd
import pytest

from modules.calendar_private import (FIELDS, TABLE, check_private_overlap, load_private_stays,
                                      private_occupancy, save_private_stay, with_private_occupancy)
from modules.calendar_drag import accept_move, drag_data
from modules.calendar_save import build_move_request
from modules.calendar_view import build_calendar, prepare_bookings
from modules.optimizer_search import search_improvements


def stays(room=6):
    return pd.DataFrame([dict(id=11, room_number=room, checkin_date="2027-06-01",
                             checkout_date="2027-06-05", name="Familien", notes="Ankommer sent",
                             updated_at="2026-12-13T10:00:00+00:00")])


def bookings():
    return pd.DataFrame([dict(id=1, season=2027, booking_number=145, room_number=7,
                             checkin_date="2027-06-01", checkout_date="2027-06-05",
                             movable=True, web="web")])


def test_private_stays_are_yellow_locked_and_have_hover_details():
    original = stays()
    rows = prepare_bookings(with_private_occupancy(bookings(), original), 2027)
    fig = build_calendar(rows, pd.DataFrame(), 2027)
    private = next(trace for trace in fig.data if trace.marker.color == "#facc15")
    assert private.text[0] == "PVT"
    assert private.textfont.color == "#422006"
    assert "Familien" in str(private.customdata) or "Familien" in str(private.hovertemplate)
    assert "Ankommer sent" in str(private.customdata)
    item = next(item for item in drag_data(rows, "2027-06-01", "2027-06-05")["items"] if item["id"] == "-11")
    assert item["locked"] and item["color"] == "#facc15"
    assert "booking_number" not in original


def test_private_stays_block_drag_and_save_but_never_move_themselves():
    rows = prepare_bookings(with_private_occupancy(bookings(), stays()), 2027)
    with pytest.raises(ValueError, match="optaget"):
        accept_move(bookings().assign(checkin_date=pd.Timestamp("2027-06-01"),
                                      checkout_date=pd.Timestamp("2027-06-05")), {}, {"id": "1", "room": 6}, occupancy=rows)
    source = bookings().iloc[0].to_dict()
    with pytest.raises(ValueError, match="overlapper"):
        build_move_request(rows, {"1": source}, {"1": 6}, 2027, today="2026-12-13")
    with pytest.raises(ValueError, match="låst"):
        accept_move(rows, {}, {"id": "-11", "room": 1})


def test_optimizer_respects_private_blockers_without_allocating_booking_numbers():
    rows = with_private_occupancy(bookings(), stays(room=1), optimizer=True)
    result = search_improvements(rows, 2027, date(2026, 12, 13))
    assert not result["errors"]
    options = result["recommendations"][0]["options"]
    assert options
    assert all(option["target_room"] != 1 for option in options)
    assert all(move["id"] > 0 for option in options for move in option["moves"])


def test_adjacent_private_stays_and_self_edit_are_allowed():
    check_private_overlap(stays(), 6, "2027-06-05", "2027-06-08")
    check_private_overlap(stays(), 1, "2027-06-01", "2027-06-05")
    check_private_overlap(stays(), 6, "2027-06-01", "2027-06-05", exclude_id=11)
    with pytest.raises(ValueError, match="privat ophold"):
        check_private_overlap(stays(), 6, "2027-06-04", "2027-06-07")
    with pytest.raises(ValueError, match="Afrejse"):
        check_private_overlap(stays(), 6, "2027-06-04", "2027-06-04")


def test_private_cross_year_appears_in_both_calendar_seasons():
    private = stays().assign(checkin_date="2027-12-30", checkout_date="2028-01-03")
    rows = private_occupancy(private)
    assert len(prepare_bookings(rows, 2027)) == 1
    assert len(prepare_bookings(rows, 2028)) == 1


def test_private_save_is_separate_and_rejects_stale_update():
    client, table = MagicMock(), MagicMock()
    client.table.return_value = table
    table.select.return_value.order.return_value.range.return_value.execute.return_value.data = []
    saved = stays().iloc[0].to_dict()
    table.insert.return_value.execute.return_value.data = [saved]
    table.select.return_value.eq.return_value.execute.return_value.data = [saved]
    assert save_private_stay(client, 6, "2027-06-01", "2027-06-05", "Familien", "Ankommer sent")["id"] == 11
    assert all(call.args[0] == TABLE for call in client.table.call_args_list)
    assert "booking_number" not in table.insert.call_args.args[0]
    assert "web" not in table.insert.call_args.args[0]
    table.update.return_value.eq.return_value.eq.return_value.execute.return_value.data = []
    with pytest.raises(ValueError, match="ændret"):
        save_private_stay(client, 6, "2027-06-01", "2027-06-05", original=saved)


def test_private_read_failure_is_not_treated_as_an_empty_calendar():
    client = MagicMock()
    client.table.return_value.select.return_value.order.return_value.range.return_value.execute.side_effect = RuntimeError("offline")
    with pytest.raises(RuntimeError, match="offline"):
        load_private_stays(client)


def test_empty_private_occupancy_keeps_bookings_unchanged():
    pd.testing.assert_frame_equal(with_private_occupancy(bookings(), pd.DataFrame(columns=FIELDS)), bookings())
