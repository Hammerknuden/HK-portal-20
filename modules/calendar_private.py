"""Private stays live outside bookings and are only added to occupancy views."""
from datetime import date, timedelta

import pandas as pd


TABLE = "calendar_private_stays"
FIELDS = ["id", "room_number", "checkin_date", "checkout_date", "name", "notes", "updated_at"]


def load_private_stays(client):
    rows, offset = [], 0
    while True:
        batch = (client.table(TABLE).select(",".join(FIELDS)).order("id")
                 .range(offset, offset + 999).execute().data or [])
        rows.extend(batch)
        if len(batch) < 1000:
            return pd.DataFrame(rows, columns=FIELDS)
        offset += 1000


def private_occupancy(stays, *, optimizer=False):
    """Negative IDs identify read-only blockers, never actual booking rows.

    The booking-number column is an in-memory adapter for existing algorithms;
    no booking number is stored or allocated for a private stay.
    """
    if stays.empty:
        return pd.DataFrame()
    rows = stays.copy()
    rows["id"] = -pd.to_numeric(rows["id"]).astype("int64")
    for field in ("checkin_date", "checkout_date"):
        rows[field] = pd.to_datetime(rows[field], errors="raise")
    rows["season"] = rows.checkin_date.dt.year
    rows["booking_number"] = 0 if optimizer else "PVT"
    rows["web"] = "pvt"
    rows["movable"] = False
    rows["navn"] = rows["name"].fillna("")
    rows["comments"] = rows["notes"].fillna("")
    return rows


def with_private_occupancy(bookings, stays, *, optimizer=False):
    blockers = private_occupancy(stays, optimizer=optimizer)
    if blockers.empty:
        return bookings.copy()
    if bookings.empty:
        return blockers
    return pd.concat([bookings, blockers], ignore_index=True)


def check_private_overlap(stays, room, start, end, exclude_id=None):
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if end <= start:
        raise ValueError("Afrejse skal være efter ankomst.")
    if stays.empty:
        return
    occupied = stays[(pd.to_numeric(stays.room_number) == int(room))
                     & (pd.to_datetime(stays.checkin_date) < end)
                     & (pd.to_datetime(stays.checkout_date) > start)]
    if exclude_id is not None:
        occupied = occupied[occupied.id.astype(str) != str(exclude_id)]
    if not occupied.empty:
        raise ValueError(f"Værelse {room} er optaget af et privat ophold (pvt).")


def save_private_stay(client, room, start, end, name="", notes="", original=None):
    if type(room) is not int or room not in range(1, 8):
        raise ValueError("Vælg et værelse mellem 1 og 7.")
    check_private_overlap(load_private_stays(client), room, start, end,
                          original["id"] if original else None)
    payload = dict(room_number=room, checkin_date=pd.Timestamp(start).date().isoformat(),
                   checkout_date=pd.Timestamp(end).date().isoformat(),
                   name=name.strip(), notes=notes.strip())
    query = client.table(TABLE)
    if original:
        query = query.update(payload).eq("id", int(original["id"])).eq("updated_at", original["updated_at"])
    else:
        query = query.insert(payload)
    rows = query.execute().data or []
    if len(rows) != 1:
        raise ValueError("Opholdet er ændret eller kunne ikke gemmes. Genindlæs før et nyt forsøg.")
    verified = client.table(TABLE).select("*").eq("id", rows[0]["id"]).execute().data or []
    if len(verified) != 1 or any(verified[0].get(key) != value for key, value in payload.items()):
        raise ValueError("Gemningen kunne ikke genlæses. Genindlæs før et nyt forsøg.")
    return verified[0]


def delete_private_stay(client, original):
    rows = (client.table(TABLE).delete().eq("id", int(original["id"]))
            .eq("updated_at", original["updated_at"]).execute().data or [])
    if len(rows) != 1:
        raise ValueError("Opholdet er ændret eller allerede slettet. Genindlæs siden.")


def render_private_stays(st, client, stays, season, *, expanded=False):
    visible = stays.copy()
    if not visible.empty:
        visible = visible[(pd.to_datetime(visible.checkin_date) < pd.Timestamp(season + 1, 1, 1))
                          & (pd.to_datetime(visible.checkout_date) > pd.Timestamp(season, 1, 1))]
    clicked = st.session_state.pop("calendar_clicked_private", None)
    selection_key = "calendar_private_selected"
    ids = visible.id.tolist()
    if clicked in ids:
        st.session_state[selection_key] = clicked
    if st.session_state.get(selection_key) not in [None, *ids]:
        st.session_state.pop(selection_key, None)
    with st.expander("Private ophold (pvt)", expanded=expanded or clicked in ids):
        st.caption("Gul i kalenderen. Intet bookingnummer, ingen statistik eller gæstemails. Perioden reserverer værelset.")
        identity = st.selectbox("Privat ophold", [None, *ids], key=selection_key,
                                format_func=lambda value: "Nyt privat ophold" if value is None else
                                f"PVT · {visible.loc[visible.id == value, 'name'].iloc[0] or 'Privat'} · "
                                f"{visible.loc[visible.id == value, 'checkin_date'].iloc[0]}")
        original = None if identity is None else visible[visible.id == identity].iloc[0].to_dict()
        initial = date.today() if date.today().year == season else date(season, 6, 1)
        token = f"{season}_{identity}_{original['updated_at'] if original else 'new'}"
        with st.form("calendar_private_form_" + token):
            room = st.selectbox("Værelse", list(range(1, 8)),
                                index=int(original["room_number"]) - 1 if original else 5)
            start = st.date_input("Ankomst", value=pd.Timestamp(original["checkin_date"]).date() if original else initial)
            end = st.date_input("Afrejse", value=pd.Timestamp(original["checkout_date"]).date() if original else initial + timedelta(days=2))
            name = st.text_input("Navn eller kort tekst", value=original["name"] if original else "")
            notes = st.text_area("Note", value=original["notes"] if original else "")
            save = st.form_submit_button("Gem privat ophold")
            remove = st.form_submit_button("Slet privat ophold", disabled=original is None)
        if save or remove:
            try:
                if remove:
                    delete_private_stay(client, original)
                else:
                    saved = save_private_stay(client, int(room), start, end, name, notes, original)
                    st.session_state["calendar_clicked_private"] = saved["id"]
            except Exception as error:
                st.error(f"Privat ophold kunne ikke gemmes: {error}")
            else:
                st.session_state["calendar_saved_message"] = "Privat ophold slettet." if remove else "Privat ophold gemt."
                st.rerun()
