"""Page 3 — tracking difference/error, beta, alpha, information ratio, capture ratios, regimes."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import charts, ui
from fundselector.analysis import low_fit_message
from fundselector.benchmark import (
    benchmark_specs,
    benchmark_table,
    regression_stats,
    rolling_tracking_difference,
    rolling_tracking_error,
)
from fundselector.data import period_returns
from fundselector.formatting import fmt_number, fmt_pct
from fundselector.regimes import regime_summary, worst_benchmark_months

ui.page_header(
    "Confronto rispetto al benchmark",
    "Quanto fedelmente ogni strumento segue il riferimento e come si comporta nei mercati "
    "in rialzo e in ribasso.",
)
result = ui.require_analysis()
ui.analysis_context(result)
styles = ui.styles_for(result)
note = ui.chart_note(result)
bench = result.benchmark
others = [label for label in result.labels if label != bench]

bench_info = result.infos[bench]
notes = result.bench_notes
st.info(f"Benchmark: **{bench}** · {bench_info.name}. {notes[0]}", icon=":material/info:")
if len(notes) > 1:
    with st.expander("Come interpretare il confronto con l'indice", icon=":material/help:"):
        for line in notes[1:]:
            st.markdown(f"- {line}")
if result.low_fit:
    st.warning(
        low_fit_message(result.low_fit, bench)
        + " Nelle tabelle questi strumenti sono esclusi dai segni ▲/▼.",
        icon=":material/warning:",
    )
synchronous = [label for label in others if label not in result.asynchronous]
if not others:
    st.warning(
        "Tutti gli strumenti selezionati coincidono con il benchmark: scegli un benchmark diverso "
        "nella pagina di selezione per calcolare le metriche relative."
    )
    st.page_link(ui.PAGE_SELECTION, label="Modifica la selezione", icon=":material/tune:")
    st.stop()

# ---------------------------------------------------------------------------
# Frequency of the relative metrics
# ---------------------------------------------------------------------------
FREQUENCIES = {"Giornaliera": (None, 252), "Settimanale": ("W-FRI", 52), "Mensile": ("ME", 12)}
available = [k for k, (_, ppy) in FREQUENCIES.items() if ppy <= result.periods_per_year]
frequency = st.segmented_control(
    "Frequenza dei rendimenti per tracking error, beta e alpha",
    available,
    default=available[0],
    required=True,
    help=(
        "I prezzi di chiusura giornalieri di borsa contengono rumore (spread, orario dell'ultimo "
        "scambio): il tracking error giornaliero risulta più alto di quello calcolato "
        "dall'emittente sul NAV. Le frequenze settimanale e mensile attenuano questo effetto."
    ),
)
rule, ppy = FREQUENCIES[frequency or available[0]]
if rule is None or ppy == result.periods_per_year:
    prices, returns, ppy = result.prices, result.returns, result.periods_per_year
else:
    prices = result.prices.resample(rule).last().dropna()
    returns = period_returns(prices)

table = benchmark_table(
    prices,
    returns,
    result.monthly,
    bench,
    result.selection.risk_free,
    ppy,
    instruments=result.labels,
    asynchronous=result.asynchronous,
)
st.subheader("Metriche relative")
specs = benchmark_specs(result.show_estimated_td)
display = ui.comparison_table(table, specs, result.bench_rank_labels, styles, result.labels)
column_help = {}
if bench in result.labels:
    column_help[styles[bench].name] = (
        "Lo strumento coincide con il benchmark: le metriche relative non sono applicabili (n.d.)."
    )
ui.show_table(display, column_help)
ui.table_legend()
st.markdown(
    "**Come leggere.** Un *tracking error* basso indica che lo strumento replica da vicino il "
    "benchmark; la *tracking difference* misura di quanto, in media annua, è rimasto sopra o sotto "
    "(per due ETF sullo stesso indice riflette soprattutto costi e tecnica di replica). Un *beta* "
    "vicino a 1 e un *R²* vicino a 1 indicano un'esposizione quasi identica; up/down capture sopra "
    "il 100% indicano che lo strumento amplifica rispettivamente i rialzi e i ribassi del benchmark."
)
FREQ_ADJECTIVE = {"Giornaliera": "giornalieri", "Settimanale": "settimanali", "Mensile": "mensili"}
st.caption(
    f"Calcolo su rendimenti {FREQ_ADJECTIVE[frequency or available[0]]} ({ppy} per anno); capture "
    "ratio su rendimenti mensili. Alpha di Jensen annualizzata linearmente (intercetta × periodi per anno)."
)
if bench in result.labels:
    st.caption(f"n.d. = non applicabile: {bench} è il benchmark stesso.")
if result.asynchronous:
    st.caption(
        f"n.d. per {', '.join(result.asynchronous)}: con orari di chiusura diversi lo scarto "
        "giornaliero misura soprattutto lo sfasamento, non la qualità della replica. Beta, alpha "
        "e R² sono calcolati su rendimenti mensili; la *tracking difference stimata* usa tutte le "
        "osservazioni ed è il dato più affidabile."
    )

# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
st.subheader("Rendimento cumulato relativo")
relative, smoothed = result.relative_frame()
ui.show_plot(
    charts.lines_chart(
        relative,
        styles,
        f"Performance relativa rispetto a {bench} (base 100"
        + (", media mobile di un mese)" if smoothed else ")"),
        "Strumento / benchmark × 100",
        note,
        percent=False,
        reference=100.0,
    )
)
st.caption(
    "Sopra 100 lo strumento ha fatto meglio del benchmark dall'inizio del periodo, sotto 100 peggio."
    + (
        " Per gli strumenti che chiudono in orari diversi dal benchmark la curva è una media "
        "mobile di circa un mese: il rapporto giornaliero oscilla per lo sfasamento degli orari."
        if smoothed
        else ""
    )
)

window = result.periods_per_year
if len(result.prices) > window:
    tab_td, tab_te = st.tabs(
        ["Tracking difference rolling 12 mesi", "Tracking error rolling 12 mesi"]
    )
    with tab_td:
        rolling_td = pd.DataFrame(
            {
                label: rolling_tracking_difference(
                    result.prices[label], result.prices[bench], window
                )
                for label in others
            }
        )
        ui.show_plot(
            charts.lines_chart(
                rolling_td,
                styles,
                f"Tracking difference a 12 mesi rispetto a {bench}",
                "Differenza di rendimento a 12 mesi (%)",
                note,
                reference=0.0,
            )
        )
        if result.asynchronous:
            st.caption(
                "Con chiusure non sincrone ogni valore contiene lo sfasamento dei prezzi di inizio "
                "e fine finestra: conta la tendenza più dei singoli punti."
            )
    with tab_te:
        if not synchronous:
            st.info(
                "Tracking error non stimabile: strumenti e benchmark chiudono in orari diversi."
            )
        else:
            rolling_te = pd.DataFrame(
                {
                    label: rolling_tracking_error(
                        result.returns[label],
                        result.returns[bench],
                        window,
                        result.periods_per_year,
                    )
                    for label in synchronous
                }
            )
            ui.show_plot(
                charts.lines_chart(
                    rolling_te,
                    styles,
                    f"Tracking error a 12 mesi rispetto a {bench}",
                    "Tracking error annualizzato (%)",
                    note,
                )
            )
else:
    st.info("Il periodo è troppo breve per le metriche rolling a 12 mesi.")

st.subheader("Rendimenti mensili rispetto al benchmark")
if len(result.monthly) < 3:
    st.info("Servono almeno 3 mesi completi per il grafico di regressione.")
else:
    chosen = st.selectbox("Strumento", others, format_func=lambda lab: styles[lab].name)
    monthly_fit = regression_stats(result.monthly[chosen], result.monthly[bench], 0.0, 12)
    intercept = monthly_fit.alpha_annual / 12
    ui.show_plot(
        charts.regression_scatter(
            result.monthly[bench],
            result.monthly[chosen],
            monthly_fit.beta,
            intercept,
            styles[chosen],
            bench,
            note,
        )
    )
    st.caption(
        f"Regressione semplice dei rendimenti mensili (senza tasso privo di rischio): beta "
        f"{fmt_number(monthly_fit.beta, 2)}, R² {fmt_number(monthly_fit.r_squared, 2)}. Punti "
        "vicini alla retta indicano un comportamento molto simile al benchmark."
    )

# ---------------------------------------------------------------------------
# Market regimes
# ---------------------------------------------------------------------------
st.subheader("Comportamento nei diversi regimi di mercato")
if len(result.monthly) < 6:
    st.info("Servono almeno 6 mesi completi per l'analisi per regimi.")
else:
    summary = regime_summary(result.monthly, bench, others)
    shown = summary.copy()
    for column in shown.columns:
        if column.startswith("Mesi"):
            shown[column] = shown[column].map(lambda v: fmt_number(v, 0))
        else:
            shown[column] = shown[column].map(lambda v: fmt_pct(v, 2))
    shown.index = [styles[label].name for label in shown.index]
    st.dataframe(shown, height="content")
    st.caption(
        "Rendimento medio mensile dello strumento nei mesi in cui il benchmark è salito o sceso, "
        "e scarto medio rispetto al benchmark negli stessi mesi."
    )
    n_worst = st.slider("Peggiori mesi del benchmark da analizzare", 3, 12, 5)
    worst = worst_benchmark_months(result.monthly, bench, others, n_worst)
    worst_display = worst.map(lambda v: fmt_pct(v, 1))
    worst_display.columns = [styles[c].name for c in worst_display.columns]
    worst_display.index = [d.strftime("%m/%Y") for d in worst_display.index]
    st.dataframe(worst_display, height="content")
    st.caption(
        f"I {n_worst} mesi peggiori del benchmark nel periodo e il rendimento di ciascuno strumento "
        "negli stessi mesi: un modo semplice per osservare la protezione (o l'amplificazione) "
        "nelle fasi di stress."
    )

st.page_link(ui.PAGE_COSTS, label="Prosegui: Impatto dei costi", icon=":material/arrow_forward:")
