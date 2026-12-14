"""Calendar with fixed-date room moves and atomic saving."""

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from datetime import datetime
from zoneinfo import ZoneInfo

from auth import require_login
from modules.calendar_view import build_calendar, prepare_bookings
from modules.calendar_drag import accept_move, preview_moves, render_drag_calendar
from modules.calendar_save import active_rows, build_move_request, load_calendar_rows, save_move_request
from modules.calendar_tools import render_booking_creation, render_booking_admin, render_calendar_optimizer
from modules.calendar_private import load_private_stays, with_private_occupancy, render_private_stays
from portal_access import get_database_client, uses_supabase_auth


st.set_page_config(page_title="Kalender", layout="wide")
require_login()
# Touch devices have no hover to reveal Streamlit's sidebar controls.
st.markdown("""
<style>
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
    visibility: visible !important;
    opacity: 1 !important;
}
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stSidebarCollapsedControl"] button,
[data-testid="collapsedControl"] button {
    min-width: 44px;
    min-height: 44px;
}
</style>
""", unsafe_allow_html=True)
load_dotenv()
st.subheader("Kalender")
st.caption("Flyt mellem værelser med faste datoer.")
optimizer_pending = st.session_state.get("calendar_tools_optimizer_preview", {}).get("save_pending", False)
season = st.selectbox("Sæson", [2026, 2027, 2028], key="calendar_season",
                      disabled=st.session_state.get("calendar_save_pending", False) or optimizer_pending)
client = get_database_client()

try:
    rows = client.table("hk_dtb").select("*").eq("season", season).execute().data
    bookings = prepare_bookings(pd.DataFrame(rows or []), season)
except Exception:
    st.error("Bookingerne kunne ikke hentes. Prøv at genindlæse siden.")
    st.stop()

try:
    private_stays = load_private_stays(client)
    calendar_rows = prepare_bookings(with_private_occupancy(bookings, private_stays), season)
except Exception:
    st.error("Private ophold kunne ikke hentes. Installér kalenderens pvt SQL-opdatering, "
             "eller kontrollér forbindelsen. Kalenderen afventer den samlede belægning.")
    st.stop()

try:
    rows = client.table("Events").select("*").eq("season", season).execute().data
    events = pd.DataFrame(rows or [])
except Exception:
    st.warning("Events kunne ikke hentes. Kalenderen viser kun bookinger.")
    events = pd.DataFrame()

st.write(f"Antal bookinger i sæson {season}:", len(bookings))
st.subheader("Belægningsplan")
st.caption(
    "Farver: web = grøn · bc = blå · FM = orange · Låst = rød (overstyrer typen) · "
    "Private ophold (pvt) = gul · Øvrige = grå. Bookingnummeret bestemmer nuancen."
)
zoom = st.checkbox("Zoom til fire uger", value=True, key="calendar_zoom_today",
                   help="Omkring dags dato i bookingperioden; ellers periodens første eller sidste fire uger.")
st.caption("Træk en booking direkte i kalenderen op eller ned til et andet værelse. "
           "Tryk kort på en booking for at se detaljer på iPad. "
           "Datoerne er faste; røde, låste bookinger bliver stående. "
           "Zoom og tidslinjen nederst ændrer datovisningen. "
           "Gem flytninger kontrollerer overlap og låse.")
if calendar_rows.empty:
    st.info("Ingen bookinger at vise i den valgte sæson.")
moves_key = f"calendar_moves_{season}"
sources_key = f"calendar_sources_{season}"
if moves_key not in st.session_state:
    st.session_state[moves_key] = {}
if sources_key not in st.session_state:
    st.session_state[sources_key] = {}
pending = st.session_state.get("calendar_save_pending", False)
if "calendar_saved_message" in st.session_state:
    st.success(st.session_state.pop("calendar_saved_message"))


def cancel_room_moves():
    st.session_state[moves_key] = {}
    st.session_state[sources_key] = {}
    st.session_state.pop("calendar_save_request", None)
    st.session_state["calendar_drag_revision"] = st.session_state.get("calendar_drag_revision", 0) + 1


preview = preview_moves(calendar_rows, st.session_state[moves_key])
figure = build_calendar(preview, events, season, zoom)
# Preserve manual zoom during edits, but discard a viewport from an older
# zoom policy or a different initial booking/date window.
view_key = "booking-window-v2:" + f"{season}:{zoom}:" + ":".join(
    pd.Timestamp(value).isoformat() for value in figure.layout.xaxis.range
)
drag_key = f"calendar_drag_{season}"


def handle_room_move():
    # Apply before the page reruns, so it never renders the old room on drop.
    request = st.session_state[drag_key].move
    if st.session_state.get("calendar_save_pending") or st.session_state.get("calendar_tools_optimizer_choice"):
        return
    try:
        occupancy = active_rows(with_private_occupancy(load_calendar_rows(client), load_private_stays(client)))
        updated = accept_move(bookings, st.session_state[moves_key], request, occupancy=occupancy)
        identity = str(request["id"])
        if identity in updated and identity not in st.session_state[sources_key]:
            source = bookings[bookings.id.astype(str) == identity].iloc[0].to_dict()
            st.session_state[sources_key][identity] = source
        if identity not in updated:
            st.session_state[sources_key].pop(identity, None)
        st.session_state[moves_key] = updated
    except ValueError as error:
        st.session_state["calendar_move_error"] = str(error)
        st.session_state["calendar_drag_revision"] = st.session_state.get("calendar_drag_revision", 0) + 1
    except Exception:
        st.session_state["calendar_move_error"] = "Belægningen kunne ikke kontrolleres. Flytningen er annulleret."
        st.session_state["calendar_drag_revision"] = st.session_state.get("calendar_drag_revision", 0) + 1


def handle_booking_select():
    request = st.session_state[drag_key].select
    try:
        identity = int(request["id"])
    except (TypeError, KeyError, ValueError):
        return
    if identity < 0:
        st.session_state["calendar_clicked_private"] = -identity
    else:
        st.session_state["calendar_clicked_booking"] = request


render_drag_calendar(preview, *figure.layout.xaxis.range,
                     key=drag_key, on_move=handle_room_move,
                     on_select=handle_booking_select,
                     disabled=pending or bool(st.session_state.get("calendar_tools_optimizer_choice")),
                     revision=st.session_state.get("calendar_drag_revision", 0),
                     figure=figure, view_key=view_key)
reset_column, save_column = st.columns(2)
with reset_column:
    st.button("Nulstil flytninger", disabled=pending or not st.session_state[moves_key],
              on_click=cancel_room_moves)
with save_column:
    save_clicked = st.button("Gem flytning", disabled=not st.session_state[moves_key] and not pending)
with st.expander("Sæson-PDF til bookingmappen"):
    st.caption("A4 på langs, fire uger pr. side, med kørselsdato og klokkeslæt. "
               "Hele den gemte bookingperiode medtages, inklusive private ophold og events. "
               "Zoom på skærmen ændrer ikke udskriften.")
    if st.session_state[moves_key] or pending or optimizer_pending:
        st.info("Gem eller nulstil flytninger, og afklar eventuelle igangværende gemninger, før PDF'en dannes.")
    if st.button("Opret sæson-PDF", disabled=bool(st.session_state[moves_key]) or pending or optimizer_pending):
        from modules.calendar_pdf import create_calendar_pdf
        generated_at = datetime.now(ZoneInfo("Europe/Copenhagen"))
        try:
            pdf_data = create_calendar_pdf(calendar_rows, events, season, generated_at=generated_at)
        except Exception:
            st.error("PDF'en kunne ikke dannes. Prøv igen eller genindlæs siden.")
        else:
            st.download_button("Download sæsonkalender (PDF)", data=pdf_data,
                               file_name=f"Kalender_{season}_{generated_at:%Y%m%d_%H%M%S}.pdf",
                               mime="application/pdf", on_click="ignore")
if "calendar_move_error" in st.session_state:
    st.error(st.session_state.pop("calendar_move_error"))
if st.session_state[moves_key]:
    st.info(f"{len(st.session_state[moves_key])} værelsesflytning(er) i kladde – ikke gemt.")
    summary = []
    for identity, destination in st.session_state[moves_key].items():
        source = st.session_state[sources_key].get(identity, {})
        summary.append({"Booking": source.get("booking_number"),
                        "Fra værelse": source.get("room_number"), "Til værelse": destination,
                        "Ankomst": str(source.get("checkin_date", ""))[:10],
                        "Afrejse": str(source.get("checkout_date", ""))[:10]})
    st.dataframe(pd.DataFrame(summary), hide_index=True)
    st.button("Annuller flytninger", disabled=pending, on_click=cancel_room_moves)
if pending:
    st.warning("Gemningen er endnu ikke bekræftet. Prøv Gem flytninger igen for at afklare "
               "samme gemning. Kladden er fastholdt indtil da.")
if save_clicked:
    try:
        writer = get_database_client(allow_booking_writes=True)
        if not pending:
            request = build_move_request(with_private_occupancy(load_calendar_rows(client), load_private_stays(client)),
                                         st.session_state[sources_key],
                                         st.session_state[moves_key], season)
            st.session_state["calendar_save_request"] = request
        st.session_state["calendar_save_pending"] = True
        save_move_request(writer, st.session_state["calendar_save_request"],
                          authenticated=uses_supabase_auth())
    except Exception as error:
        code = str(getattr(error, "code", ""))
        if code in {"P0001", "42501", "55P03", "57014", "PGRST202"}:
            st.session_state["calendar_save_pending"] = False
            st.session_state.pop("calendar_save_request", None)
            if code == "PGRST202":
                st.error("Kalenderens SQL-funktion skal installeres i Supabase først. "
                         "Ingen flytninger er gemt.")
            else:
                st.error("Databasen afviste flytningen. Ingen flytninger er gemt. "
                         "Nulstil kladden og kontrollér overlap, låse og skriveadgang.")
        elif st.session_state.get("calendar_save_pending"):
            st.error("Gemningen eller genlæsningen kunne ikke bekræftes. "
                     "Prøv Gem flytninger igen med samme kladde.")
        elif isinstance(error, ValueError):
            # No request was sent: restore persisted positions immediately.
            st.session_state[moves_key] = {}
            st.session_state[sources_key] = {}
            st.session_state.pop("calendar_save_request", None)
            st.session_state["calendar_move_error"] = str(error) + " Kladden er annulleret."
            st.session_state["calendar_drag_revision"] = st.session_state.get("calendar_drag_revision", 0) + 1
            st.rerun()
        else:
            st.error("Bookingerne kunne ikke kontrolleres. Prøv igen.")
        # Refresh controls whenever the request changes between pending/resolved.
        if code == "P0001":
            st.session_state[moves_key] = {}
            st.session_state[sources_key] = {}
            st.session_state["calendar_move_error"] = "Flytningen blev afvist. Kladden er annulleret, og bookingerne viser deres gemte placering."
            st.session_state["calendar_drag_revision"] = st.session_state.get("calendar_drag_revision", 0) + 1
            st.rerun()
        if pending and not st.session_state.get("calendar_save_pending"):
            st.session_state["calendar_move_error"] = "Gemningen blev afvist. Ingen flytninger er gemt."
            st.rerun()
        if st.session_state.get("calendar_save_pending") and not pending:
            st.rerun()
    else:
        st.session_state["calendar_save_pending"] = False
        st.session_state.pop("calendar_save_request", None)
        st.session_state[moves_key] = {}
        st.session_state[sources_key] = {}
        st.session_state["calendar_saved_message"] = "Flytningerne er gemt og genlæst fra Supabase."
        st.rerun()

# Use saved positions for the copied tools; drafts must be resolved first.
if st.session_state[moves_key] or st.session_state.get("calendar_save_pending"):
    st.info("Gem eller nulstil flytningerne, før du bruger bookingadministration og optimering.")
else:
    writer = get_database_client(allow_booking_writes=True)
    optimizer_selected = bool(st.session_state.get("calendar_tools_optimizer_choice"))
    if not optimizer_selected:
        render_private_stays(st, writer, private_stays, season)
        render_booking_creation(st, writer, season)
        render_booking_admin(st, writer, bookings)
    else:
        st.info("Afslut den valgte optimering, før du redigerer bookinger eller flytter i kalenderen.")
    render_calendar_optimizer(st, writer, season)
