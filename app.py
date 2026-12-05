"""Fund Selector — Streamlit entry point: page configuration, navigation and home page."""

from __future__ import annotations

import logging

import streamlit as st

import bootstrap  # noqa: F401  (adds src/ to sys.path)
from fundselector import config, ui

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def home() -> None:
    """Landing page: what the tool does, quick start and disclaimer."""
    ui.inject_css()
    ui.init_state()
    ui.synthetic_banner()

    st.markdown("<div class='fs-kicker'>Fund selection sistematica</div>", unsafe_allow_html=True)
    st.title("Fund Selector")
    st.markdown(
        "<div class='fs-subtitle'>Confronta da 2 a 5 fondi o ETF della stessa categoria su "
        "rendimento, rischio, fedeltà al benchmark e costi, con una scheda PDF motivata.</div>",
        unsafe_allow_html=True,
    )

    cards = [
        (
            "Confronta",
            "Scegli una categoria e da 2 a 5 strumenti: ETF quotati su Borsa Italiana, "
            "qualsiasi simbolo di Yahoo Finance o un fondo comune importato da CSV.",
        ),
        (
            "Misura",
            "Rendimento, volatilità, Sharpe e Sortino, drawdown, VaR, tracking error, beta, "
            "alpha e l'impatto dei costi nel tempo, con formule e convenzioni dichiarate.",
        ),
        (
            "Spiega",
            "Una conclusione generata con regole trasparenti, sempre accompagnata dai numeri "
            "e dai limiti dell'analisi, esportabile in una scheda PDF di 4 pagine.",
        ),
    ]
    # CSS grid instead of st.columns: the cards move to a new row when they would get too
    # narrow, instead of squeezing the text (and breaking words) at medium widths.
    st.markdown(
        "<div class='fs-grid' style='--fs-min: 220px'>"
        + "".join(
            f"<div class='fs-card'><h4>{title}</h4><p>{text}</p></div>" for title, text in cards
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.write("")
    # A horizontal container sizes each button to its label and wraps on narrow screens,
    # so the labels are never truncated (fixed-width columns cut them at medium widths).
    actions = st.container(horizontal=True, gap="small")
    if actions.button("Inizia dalla selezione", type="primary", icon=":material/tune:"):
        st.switch_page(ui.PAGE_SELECTION)
    if actions.button("Carica un confronto di esempio", icon=":material/play_arrow:"):
        ui.load_example()
        st.switch_page(ui.PAGE_PERFORMANCE)
    example = ", ".join(i.short for i in config.instruments_in(config.EXAMPLE_CATEGORY))
    st.caption(
        f"Esempio: categoria «{config.EXAMPLE_CATEGORY}» ({example}), ultimi 5 anni, "
        "benchmark = primo strumento della categoria."
    )

    st.divider()
    st.subheader("Come si usa")
    flow = [
        ("1", "Selezione", "categoria, strumenti, benchmark, periodo"),
        ("2", "Performance e rischio", "metriche e grafici sul periodo comune"),
        ("3", "Benchmark", "tracking error, beta, alpha, capture ratio"),
        ("4", "Costi", "simulazione prospettica a parità di rendimento lordo"),
        ("5", "Scheda PDF", "conclusione modificabile e download"),
    ]
    st.markdown(
        "<div class='fs-grid' style='--fs-min: 150px'>"
        + "".join(
            f"<div class='fs-card'><div class='fs-kicker'>Passo {num}</div><h4>{title}</h4>"
            f"<p>{text}</p></div>"
            for num, title, text in flow
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    st.divider()
    st.caption(ui.data_status_text())
    ui.disclaimer_box()


def main() -> None:
    st.set_page_config(
        page_title="Fund Selector",
        page_icon=":material/query_stats:",
        layout="wide",
        initial_sidebar_state="auto",
    )
    pages = {
        "": [st.Page(home, title="Home", icon=":material/home:", default=True)],
        "Analisi": [
            st.Page(ui.PAGE_SELECTION, title="Selezione e periodo", icon=":material/tune:"),
            st.Page(
                ui.PAGE_PERFORMANCE, title="Performance e rischio", icon=":material/show_chart:"
            ),
            st.Page(
                ui.PAGE_BENCHMARK, title="Confronto vs benchmark", icon=":material/compare_arrows:"
            ),
            st.Page(ui.PAGE_COSTS, title="Impatto dei costi", icon=":material/euro:"),
        ],
        "Risultati": [
            st.Page(ui.PAGE_REPORT, title="Scheda PDF", icon=":material/picture_as_pdf:"),
            st.Page(
                ui.PAGE_SCORECARD, title="Scorecard (esercizio)", icon=":material/leaderboard:"
            ),
        ],
        "Informazioni": [
            st.Page(ui.PAGE_METHOD, title="Metodologia e limiti", icon=":material/menu_book:"),
        ],
    }
    navigation = st.navigation(pages)
    ui.sidebar_footer()
    navigation.run()


main()
