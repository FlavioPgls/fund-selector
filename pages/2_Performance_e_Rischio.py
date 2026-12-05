"""Page 2 — returns, volatility, drawdown, risk/return, calendar and rolling returns."""

from __future__ import annotations

import streamlit as st

import bootstrap  # noqa: F401
from fundselector import charts, config, ui
from fundselector.formatting import fmt_pct
from fundselector.metrics import METRIC_SPECS, drawdown_series, rolling_sharpe, rolling_volatility

ui.page_header(
    "Performance e rischio",
    "Rendimenti, volatilità, drawdown e rischio di coda sul periodo comune a tutti gli strumenti.",
)
result = ui.require_analysis()
ui.analysis_context(result)
styles = ui.styles_for(result)
note = ui.chart_note(result)

# ---------------------------------------------------------------------------
# Metrics table
# ---------------------------------------------------------------------------
st.subheader("Tabella delle metriche")
var_label = f"VaR/CVaR storici al 95% su rendimenti {result.frequency_plural}"
table = ui.comparison_table(result.metrics, METRIC_SPECS, result.labels, styles, result.all_columns)
ui.show_table(table)
ui.table_legend()
st.caption(
    f"Volatilità = deviazione standard dei rendimenti {result.frequency_plural} × "
    f"√{result.periods_per_year}. Sharpe e Sortino con tasso privo di rischio "
    f"{fmt_pct(result.selection.risk_free)} (ipotesi). {var_label}, espressi come rendimento. "
    "Miglior/peggior mese e mesi positivi su mesi solari completi."
)

with st.expander("Come leggere le metriche", icon=":material/help:"):
    for spec in METRIC_SPECS:
        st.markdown(f"- **{spec.label}**: {spec.help}")

# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
st.subheader("Performance cumulata")
log_scale = st.toggle(
    "Scala logaritmica",
    value=False,
    help="Utile su periodi lunghi: pendenze uguali = rendimenti percentuali uguali.",
)
ui.show_plot(charts.performance_chart(result.prices, styles, note, log_scale=log_scale))

st.subheader("Drawdown")
ui.show_plot(charts.drawdown_chart(drawdown_series(result.prices), styles, note))
st.caption(
    "Il grafico «underwater» mostra di quanto ciascuno strumento si trova sotto il massimo "
    "precedente: più ampie e lunghe sono le aree, più severe sono state le perdite temporanee."
)

col_left, col_right = st.columns(2)
with col_left:
    ui.show_plot(charts.risk_return_scatter(result.metrics, styles, note))
with col_right:
    ui.show_plot(charts.correlation_heatmap(result.correlation, note))
st.caption(
    "A sinistra: in alto a sinistra si trovano gli strumenti con più rendimento per unità di "
    "volatilità. A destra: correlazioni vicine a 1 indicano strumenti che si muovono quasi "
    "allo stesso modo (tipico di ETF sullo stesso indice)."
)

st.subheader("Rendimenti per anno solare")
ui.show_plot(charts.calendar_chart(result.calendar, result.partial_years, styles, note))
calendar_display = result.calendar.copy()
calendar_display.index = [
    f"{y} (parziale)" if result.partial_years.get(int(y)) else str(y)
    for y in calendar_display.index
]
calendar_display = calendar_display.map(lambda v: fmt_pct(v, 1))
calendar_display.columns = [styles[c].name for c in calendar_display.columns]
st.dataframe(calendar_display.T, height="auto")
st.caption(
    "Il primo e l'ultimo anno del periodo possono essere parziali: il rendimento si riferisce "
    "solo alla porzione d'anno coperta dall'analisi."
)

st.subheader("Rendimenti rolling")
tab_1y, tab_3y = st.tabs(["Finestra di 1 anno", "Finestra di 3 anni (annualizzati)"])
with tab_1y:
    if result.rolling_1y.empty:
        st.info("Il periodo analizzato è troppo breve per i rendimenti rolling a 1 anno.")
    else:
        ui.show_plot(
            charts.lines_chart(
                result.rolling_1y,
                styles,
                "Rendimento rolling a 1 anno",
                "Rendimento a 12 mesi (%)",
                note,
                reference=0.0,
            )
        )
with tab_3y:
    if result.rolling_3y.empty:
        st.info(
            "Servono più di 3 anni di storia comune per i rendimenti rolling a 3 anni: "
            "scegli il periodo «Massimo comune» se disponibile."
        )
    else:
        ui.show_plot(
            charts.lines_chart(
                result.rolling_3y,
                styles,
                "Rendimento rolling a 3 anni, annualizzato",
                "Rendimento annualizzato (%)",
                note,
                reference=0.0,
            )
        )
st.caption(
    "Ogni punto è il rendimento ottenuto da chi avesse investito un anno (o tre anni) prima di "
    "quella data: aiuta a capire quanto il risultato dipenda dal momento di ingresso."
)

st.subheader("Metriche rolling a 12 mesi")
window = result.periods_per_year
if len(result.returns) <= window:
    st.info("Il periodo analizzato è troppo breve per le metriche rolling a 12 mesi.")
else:
    tab_vol, tab_sharpe = st.tabs(["Volatilità", "Sharpe ratio"])
    with tab_vol:
        ui.show_plot(
            charts.lines_chart(
                rolling_volatility(result.returns, window, result.periods_per_year),
                styles,
                "Volatilità annualizzata rolling a 12 mesi",
                "Volatilità (%)",
                note,
            )
        )
    with tab_sharpe:
        ui.show_plot(
            charts.lines_chart(
                rolling_sharpe(
                    result.returns, window, result.selection.risk_free, result.periods_per_year
                ),
                styles,
                "Sharpe ratio rolling a 12 mesi",
                "Sharpe ratio",
                note,
                percent=False,
                reference=0.0,
            )
        )

st.page_link(
    ui.PAGE_BENCHMARK, label="Prosegui: Confronto vs benchmark", icon=":material/arrow_forward:"
)
st.caption(config.DATA_SOURCE_NOTE + ". " + ui.data_status_text())
