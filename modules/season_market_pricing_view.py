from datetime import date, datetime, timedelta, timezone

import pandas as pd

from modules.season_market_pricing import (
    COMPETITORS,
    DIRECT_BOOKING_URLS,
    DIRECT_TOTAL_FIELD,
    STAY_NIGHTS,
    STAY_SOURCES,
    booking_url,
    create_market_price_pdf,
    format_kr,
    market_price_summary,
    nightly_price,
)


def render_market_pricing(st, season, own_price, supabase):
    with st.expander(f"Prissammenligning i Sandvig · juli {season}"):
        table_name = "market_price_comparisons"
        try:
            records = (
                supabase.table(table_name).select("market_pricing")
                .eq("season", season).execute().data
            )
            saved = records[0]["market_pricing"] if records else None
        except Exception:
            st.warning("Sæsonens prissammenligning kunne ikke hentes. Gemning er midlertidigt slået fra.")
            can_save, saved = False, None
        else:
            can_save = True
        settings = saved or {}
        saved_checkin = date.fromisoformat(settings.get("checkin", f"{season}-07-17"))
        checkin = st.date_input(
            "Ankomst for prissammenligning (fire nætter)",
            value=saved_checkin,
            min_value=date(season, 7, 1),
            max_value=date(season, 7, 31),
            format="DD-MM-YYYY",
            key=f"market_checkin_{season}",
        )
        day = checkin.isoformat()
        departure = checkin + timedelta(days=STAY_NIGHTS)
        checkout = departure.isoformat()
        totals_by_day = settings.get("four_night_totals", {})
        stay_totals = totals_by_day.get(day, {})
        hotel_prices = settings.get("hotel_prices", {})
        included_hotels = settings.get("included", {})
        st.caption(
            f"Sammenlign {checkin:%d.%m.%Y} til {departure:%d.%m.%Y} for to voksne med eget bad og morgenmad. "
            "Indtast Booking.com som total for fire nætter. Ved direkte booking kan du indtaste en natpris "
            "eller markere, at beløbet dækker alle fire nætter."
        )
        if season == 2027:
            st.caption("Startværdierne i Egen prisliste er offentliggjorte priser indsamlet i december 2026.")
        if updated_at := settings.get("updated_at"):
            st.caption(f"Senest gemt {date.fromisoformat(updated_at[:10]):%d.%m.%Y}.")
        defaults = pd.DataFrame([
            {
                "Overnatningssted": name,
                "Booking.com": stay_totals.get("Booking.com", {}).get(name),
                "Direkte booking": stay_totals.get("Direkte booking", {}).get(name),
                DIRECT_TOTAL_FIELD: stay_totals.get(DIRECT_TOTAL_FIELD, {}).get(
                    name, stay_totals.get("Direkte booking", {}).get(name) is not None
                ),
                "Egen prisliste": hotel_prices.get(name, price if season == 2027 else None),
                "Medregn": included_hotels.get(name, included if season == 2027 else False),
                "Booking-link": booking_url(name, day, checkout),
                "Hotel-link": url or None,
                "Direkte link": DIRECT_BOOKING_URLS.get(name) or url or None,
                "Prisgrundlag": note,
            }
            for name, price, included, note, url in COMPETITORS
        ]).astype({source: "float64" for source in (*STAY_SOURCES, "Egen prisliste")})
        edited = st.data_editor(
            defaults,
            key=f"market_four_nights_{day}_{updated_at}",
            hide_index=True,
            width="stretch",
            disabled=["Overnatningssted", "Prisgrundlag", "Booking-link", "Direkte link", "Hotel-link"],
            column_config={
                "Booking.com": st.column_config.NumberColumn(
                    "Booking.com · total", min_value=0.01, step=0.01, format="%.2f kr."
                ),
                "Direkte booking": st.column_config.NumberColumn(
                    "Direkte booking · pris", min_value=0.01, step=0.01, format="%.2f kr.",
                ),
                DIRECT_TOTAL_FIELD: st.column_config.CheckboxColumn(
                    DIRECT_TOTAL_FIELD, help="Fjern fluebenet, hvis beløbet allerede er pr. nat."
                ),
                "Egen prisliste": st.column_config.NumberColumn(
                    "Egen prisliste · pr. nat", min_value=0.01, step=0.01, format="%.2f kr.",
                    help="Indtast hotellets annoncerede pris for én nat. Beløbet bruges direkte.",
                ),
                "Booking-link": st.column_config.LinkColumn("Booking.com-opslag", display_text="Se dato"),
                "Direkte link": st.column_config.LinkColumn("Hotellets booking", display_text="Åbn hotel"),
                "Hotel-link": st.column_config.LinkColumn("Prisliste eller hotelinfo", display_text="Se kilde"),
            },
        )
        rows = edited.astype(object).where(edited.notna(), None).to_dict("records")
        if season == 2027:
            for row, (_, price, _, _, _) in zip(rows, COMPETITORS):
                row["Oprindelig listepris"] = price
        if edited[list(STAY_SOURCES)].notna().any().any():
            per_night = pd.DataFrame([
                {"Overnatningssted": row["Overnatningssted"], **{
                    source: float(price) if (price := nightly_price(row, source)) is not None else None
                    for source in STAY_SOURCES
                }}
                for row in rows
            ]).astype({source: "float64" for source in STAY_SOURCES})
            st.dataframe(
                per_night.dropna(subset=list(STAY_SOURCES), how="all"),
                hide_index=True,
                column_config={
                    source: st.column_config.NumberColumn(f"{source} · pr. nat", format="%.2f kr.")
                    for source in STAY_SOURCES
                },
            )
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
                "Én pris pr. markeret hotel. Booking.com bruges først, derefter direkte booking "
                "og til sidst hotellets prisliste. Forslaget afrundes til nærmeste 50 kr. efter tillæg."
            )
        else:
            st.info("Indtast og markér mindst én pris for at beregne et prisforslag.")

        if st.button("Gem opdaterede konkurrentpriser", key=f"market_save_{season}", disabled=not can_save):
            payload = {
                **settings,
                "checkin": day,
                "four_night_totals": {
                    **totals_by_day,
                    day: {
                        source: {row["Overnatningssted"]: row[source] for row in rows}
                        for source in (*STAY_SOURCES, DIRECT_TOTAL_FIELD)
                    },
                },
                "hotel_prices": {row["Overnatningssted"]: row["Egen prisliste"] for row in rows},
                "included": {row["Overnatningssted"]: row["Medregn"] for row in rows},
                "premium": premium,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                table = supabase.table(table_name)
                if saved is None:
                    update = table.insert({"season": season, "market_pricing": payload})
                else:
                    update = table.update({"market_pricing": payload}).eq("season", season)
                    if updated_at:
                        update = update.eq("market_pricing->>updated_at", updated_at)
                    else:
                        update = update.is_("market_pricing->>updated_at", "null")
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
            data=create_market_price_pdf(rows, season, checkin),
            file_name=f"prissammenligning_sandvig_juli_{season}.pdf",
            mime="application/pdf",
        )
