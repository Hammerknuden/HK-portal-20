from datetime import date, datetime, timedelta, timezone

import pandas as pd

from modules.season_market_pricing import (
    COMPETITORS,
    booking_url,
    create_market_price_pdf,
    format_kr,
    market_price_summary,
)


def render_market_pricing(st, season, own_price, supabase):
    with st.expander(f"Prissammenligning i Sandvig · juli {season}"):
        season_query = supabase.table("high_season")
        try:
            saved = (
                season_query.select("market_pricing").eq("season", season).single().execute()
                .data["market_pricing"]
            )
        except Exception:
            st.warning("Sæsonens prissammenligning kunne ikke hentes. Gemning er midlertidigt slået fra.")
            can_save, saved = False, None
        else:
            can_save = True
        settings = saved or {}
        saved_checkin = date.fromisoformat(settings.get("checkin", f"{season}-07-17"))
        checkin = st.date_input(
            "Ankomst for Booking.com (én nat)",
            value=saved_checkin,
            min_value=date(season, 7, 1),
            max_value=date(season, 7, 31),
            format="DD-MM-YYYY",
            key=f"market_checkin_{season}",
        )
        day = checkin.isoformat()
        checkout = (checkin + timedelta(days=1)).isoformat()
        booking_by_day = settings.get("booking_prices", {})
        booking_prices = booking_by_day.get(day, {})
        hotel_prices = settings.get("hotel_prices", {})
        included_hotels = settings.get("included", {})
        st.caption(
            "Åbn kilderne og indtast totalprisen i kr. for to voksne med eget bad og morgenmad. "
            "Booking.com-priser gemmes pr. ankomstdato. Hotellets egen prisliste gemmes for sæsonen."
        )
        if season == 2027:
            st.caption("Startværdierne i Egen prisliste er offentliggjorte priser indsamlet i december 2026.")
        if updated_at := settings.get("updated_at"):
            st.caption(f"Senest gemt {date.fromisoformat(updated_at[:10]):%d.%m.%Y}.")
        defaults = pd.DataFrame([
            {
                "Overnatningssted": name,
                "Booking.com": booking_prices.get(name),
                "Egen prisliste": hotel_prices.get(name, price if season == 2027 else None),
                "Medregn": included_hotels.get(name, included if season == 2027 else False),
                "Booking-link": booking_url(name, day, checkout),
                "Hotel-link": url or None,
                "Prisgrundlag": note,
            }
            for name, price, included, note, url in COMPETITORS
        ]).astype({"Booking.com": "float64", "Egen prisliste": "float64"})
        edited = st.data_editor(
            defaults,
            key=f"market_prices_{day}_{updated_at}",
            hide_index=True,
            width="stretch",
            disabled=["Overnatningssted", "Prisgrundlag", "Booking-link", "Hotel-link"],
            column_config={
                "Booking.com": st.column_config.NumberColumn(
                    "Booking.com", min_value=1, step=1, format="%d kr."
                ),
                "Egen prisliste": st.column_config.NumberColumn(
                    "Egen prisliste", min_value=1, step=1, format="%d kr."
                ),
                "Booking-link": st.column_config.LinkColumn("Booking.com-opslag", display_text="Se dato"),
                "Hotel-link": st.column_config.LinkColumn("Hotellets hjemmeside", display_text="Se hotel"),
            },
        )
        rows = edited.astype(object).where(edited.notna(), None).to_dict("records")
        premium = st.number_input(
            "Tillæg for Hammerknudens faciliteter (kr.)",
            min_value=0,
            value=settings.get("premium", 75),
            step=5,
            key=f"market_premium_{season}_{updated_at}",
            help="Vejledende tillæg for bl.a. egen terrasse og minikøkken.",
        )
        count, average, suggestion = market_price_summary(rows, premium)
        if count:
            market, proposal, current = st.columns(3)
            market.metric(f"Gennemsnit af {count} priser", format_kr(average))
            proposal.metric("Forslag pr. nat", format_kr(suggestion))
            current.metric("Hammerknudens pris inkl. morgenmad", format_kr(own_price))
            st.caption(
                "Én pris pr. markeret hotel. Booking.com bruges først, og hotellets egen pris bruges, "
                "hvis Booking.com-feltet er tomt. Forslaget afrundes til nærmeste 50 kr. efter tillæg."
            )
        else:
            st.info("Indtast og markér mindst én pris for at beregne et prisforslag.")

        if st.button("Gem opdaterede konkurrentpriser", key=f"market_save_{season}", disabled=not can_save):
            payload = {
                "checkin": day,
                "booking_prices": {
                    **booking_by_day,
                    day: {row["Overnatningssted"]: row["Booking.com"] for row in rows},
                },
                "hotel_prices": {row["Overnatningssted"]: row["Egen prisliste"] for row in rows},
                "included": {row["Overnatningssted"]: row["Medregn"] for row in rows},
                "premium": premium,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            update = supabase.table("high_season").update({"market_pricing": payload}).eq("season", season)
            if updated_at:
                update = update.eq("market_pricing->>updated_at", updated_at)
            else:
                update = update.is_("market_pricing", "null")
            try:
                result = update.execute()
            except Exception:
                st.error("Gemningen kunne ikke bekræftes. Genindlæs Setup og kontrollér priserne.")
            else:
                if len(result.data or []) != 1:
                    st.error("Priserne blev ikke gemt. Genindlæs Setup, før du prøver igen.")
                else:
                    st.session_state["setup_saved_message"] = f"Konkurrentpriser for {season} er gemt."
                    st.rerun()

        st.download_button(
            "Hent prissammenligning (PDF)",
            data=create_market_price_pdf(rows, premium, season, own_price, checkin),
            file_name=f"prissammenligning_sandvig_juli_{season}.pdf",
            mime="application/pdf",
        )
