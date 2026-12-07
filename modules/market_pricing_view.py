from modules.market_pricing import (
    COMPETITORS,
    create_market_price_pdf,
    format_kr,
    market_price_summary,
)


def render_market_pricing(st, season, own_price):
    with st.expander(f"Prissammenligning i Sandvig · juli {season}"):
        st.caption(
            "Dobbeltværelse til to med eget bad og morgenmad. Indtast prisen pr. nat "
            "og markér de priser, der skal med i gennemsnittet. Ændringer gælder i denne session."
        )
        st.caption(
            "Startværdierne er listepriser og fra-priser indsamlet i december 2026. "
            "Kontrollér aktuelle priser og eventuelle tillæg for én nat ved kilden."
        )
        rows = st.data_editor(
            [
                {"Overnatningssted": name, "Pris": price, "Medregn": included,
                 "Prisgrundlag": note, "Kilde": url}
                for name, price, included, note, url in COMPETITORS
            ],
            key=f"market_prices_{season}",
            hide_index=True,
            width="stretch",
            disabled=["Overnatningssted", "Prisgrundlag", "Kilde"],
            column_config={
                "Pris": st.column_config.NumberColumn(
                    "Pris pr. nat", min_value=1, step=1, format="%d kr."
                ),
                "Kilde": st.column_config.LinkColumn("Kilde", display_text="Åbn kilde"),
            },
        )
        premium = st.number_input(
            "Tillæg for Hammerknudens faciliteter (kr.)",
            min_value=0,
            value=75,
            step=5,
            key=f"market_premium_{season}",
            help="Vejledende tillæg for bl.a. egen terrasse og minikøkken.",
        )
        count, average, suggestion = market_price_summary(rows, premium)
        if count:
            market, proposal, current = st.columns(3)
            market.metric(f"Gennemsnit af {count} priser", format_kr(average))
            proposal.metric("Forslag pr. nat", format_kr(suggestion))
            current.metric("Hammerknudens pris inkl. morgenmad", format_kr(own_price))
            st.caption("Forslaget er gennemsnittet plus tillægget, afrundet til nærmeste 50 kr.")
        else:
            st.info("Indtast og markér mindst én pris for at beregne et prisforslag.")

        st.download_button(
            "Hent prissammenligning (PDF)",
            data=create_market_price_pdf(rows, premium, season, own_price),
            file_name=f"prissammenligning_sandvig_juli_{season}.pdf",
            mime="application/pdf",
        )
