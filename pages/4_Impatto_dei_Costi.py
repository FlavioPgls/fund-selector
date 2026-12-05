"""Page 4 — forward-looking, deterministic simulation of the impact of costs."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import charts, ui
from fundselector.costs import CostParams, breakeven_extra_return
from fundselector.formatting import fmt_eur, fmt_pct
from fundselector.metrics import rank_groups

ui.page_header(
    "Impatto dei costi nel tempo",
    "Simulazione prospettica: stessi versamenti e stesso rendimento lordo ipotizzato, costi diversi.",
)
result = ui.require_analysis()
ui.synthetic_banner(result)
styles = ui.styles_for(result)
state = st.session_state

st.info(
    "**Nessun doppio conteggio del TER.** I prezzi storici di ETF e fondi sono già al netto del "
    "TER: per questo il simulatore non viene applicato ai rendimenti storici. Confronta gli "
    "strumenti **a parità di rendimento lordo ipotizzato**, in prospettiva. Le imposte (capital "
    "gain, bollo) non sono modellate. Il rendimento lordo è un'ipotesi illustrativa, non una "
    "previsione.",
    icon=":material/info:",
)

# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------
st.subheader("Ipotesi comuni")
common = ui.cost_common_from_state()
c1, c2, c3, c4 = st.columns(4)
common["initial"] = c1.number_input(
    "Investimento iniziale (€)",
    min_value=0.0,
    max_value=10_000_000.0,
    step=1_000.0,
    value=common["initial"],
    format="%.0f",
)
common["monthly"] = c2.number_input(
    "Versamento mensile, PAC (€)",
    min_value=0.0,
    max_value=100_000.0,
    step=50.0,
    value=common["monthly"],
    format="%.0f",
    help="Lascia 0 per un investimento in unica soluzione.",
)
common["years"] = float(
    c3.number_input(
        "Orizzonte (anni)", min_value=1, max_value=50, step=1, value=int(common["years"])
    )
)
common["gross_pct"] = c4.number_input(
    "Rendimento lordo annuo ipotizzato (%)",
    min_value=-10.0,
    max_value=20.0,
    step=0.5,
    value=common["gross_pct"],
    format="%.1f",
    help="Ipotesi illustrativa uguale per tutti gli strumenti (default 5%), non una previsione.",
)
state["p_cost_common"] = common
if common["initial"] <= 0 and common["monthly"] <= 0:
    st.warning("Inserisci un investimento iniziale o un versamento mensile.")
    st.stop()

st.subheader("Costi per strumento")
editor_key = "w_cost_editor_" + "_".join(result.labels)
if editor_key not in state:
    state["w_cost_base"] = ui.cost_rows_from_state(result)
edited = st.data_editor(
    state["w_cost_base"],
    key=editor_key,
    num_rows="fixed",
    column_config={
        "TER (%)": st.column_config.NumberColumn(
            "TER (%)",
            min_value=0.0,
            max_value=10.0,
            step=0.01,
            format="%.2f",
            help="Precompilato con il TER indicativo (da verificare sul KID). Per i fondi da CSV va inserito.",
        ),
        "Sottoscrizione (%)": st.column_config.NumberColumn(
            "Sottoscrizione (%)",
            min_value=0.0,
            max_value=10.0,
            step=0.1,
            format="%.2f",
            help="Commissione d'ingresso su ogni versamento.",
        ),
        "Rimborso (%)": st.column_config.NumberColumn(
            "Rimborso (%)",
            min_value=0.0,
            max_value=10.0,
            step=0.1,
            format="%.2f",
            help="Commissione d'uscita sul valore al disinvestimento.",
        ),
        "Negoziazione (€/operazione)": st.column_config.NumberColumn(
            "Negoziazione (€)",
            min_value=0.0,
            max_value=100.0,
            step=0.5,
            format="%.2f",
            help="Commissione fissa del broker per ogni acquisto e per la vendita finale.",
        ),
        "Spread denaro-lettera (pb)": st.column_config.NumberColumn(
            "Spread (pb)",
            min_value=0.0,
            max_value=500.0,
            step=1.0,
            format="%.0f",
            help="Spread stimato in punti base: metà si paga in acquisto e metà in vendita.",
        ),
    },
)
state["p_cost_rows"] = {
    str(label): {k: (None if pd.isna(v) else float(v)) for k, v in row.items()}
    for label, row in edited.iterrows()
}
st.caption(
    "Valori iniziali: TER indicativo dell'anagrafica; spread 10 pb e commissioni a zero sono "
    "ipotesi da adattare al proprio intermediario. Per i fondi comuni (CSV) spread e commissione "
    "di negoziazione sono azzerati."
)

table, sims, assumptions, missing_ter = ui.compute_costs(result, common, edited)
if missing_ter:
    st.warning(
        f"TER non disponibile per {', '.join(missing_ter)}: è considerato pari a 0. Inseriscilo dal "
        "KID del fondo per un confronto corretto."
    )
state["cost_output"] = {"table": table, "assumptions": assumptions, "missing_ter": missing_ter}

# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
st.subheader("Risultati")
best, worst = table.index[0], table.index[-1]
top_group, bottom_group = rank_groups(table["final_net"], higher_is_better=True, decimals=0)
top_names = ", ".join(top_group) if top_group else "tutti"
bottom_names = ", ".join(bottom_group) if bottom_group else "tutti"
k1, k2, k3, k4 = st.columns(4)
k1.metric("Capitale versato", fmt_eur(table.loc[best, "contributed"], 0))
k2.metric(f"Valore finale più alto ({top_names})", fmt_eur(table.loc[best, "final_net"], 0))
k3.metric(f"Valore finale più basso ({bottom_names})", fmt_eur(table.loc[worst, "final_net"], 0))
k4.metric(
    "Differenza massima",
    fmt_eur(table.loc[best, "final_net"] - table.loc[worst, "final_net"], 0),
    help="Valore finale più alto meno valore finale più basso, con le ipotesi inserite.",
)

summary = pd.DataFrame(
    {
        "TER": table["ter"].map(lambda v: fmt_pct(v, 2)),
        "Valore netto": table["final_net"].map(lambda v: fmt_eur(v, 0)),
        "Senza costi": table["final_gross"].map(lambda v: fmt_eur(v, 0)),
        "Costi pagati": table["costs_paid"].map(lambda v: fmt_eur(v, 0)),
        "Impatto totale": table["cost_impact"].map(lambda v: fmt_eur(v, 0)),
        "Impatto %": table["cost_impact_pct"].map(lambda v: fmt_pct(v, 1)),
        "Scarto dal più alto": table["gap_vs_best"].map(lambda v: fmt_eur(v, 0)),
        "Break-even": [
            "riferimento" if gap >= -0.5 else fmt_pct(be, 2)
            for gap, be in zip(table["gap_vs_best"], table["breakeven"], strict=True)
        ],
    }
)
summary.index = [styles[label].name for label in table.index]
st.dataframe(
    summary,
    height="content",
    column_config={
        "Valore netto": st.column_config.TextColumn(
            help="Valore finale al netto di tutti i costi."
        ),
        "Senza costi": st.column_config.TextColumn(
            help="Valore finale con lo stesso rendimento lordo e nessun costo."
        ),
        "Impatto %": st.column_config.TextColumn(
            help="Impatto totale dei costi in percentuale del valore senza costi."
        ),
        "Break-even": st.column_config.TextColumn(
            help="Extra rendimento lordo annuo necessario per pareggiare il valore finale più alto."
        ),
    },
)
st.markdown(
    "**Come leggere.** *Costi pagati* somma le commissioni effettivamente prelevate; *impatto totale* "
    "aggiunge il rendimento che quelle somme avrebbero generato se fossero rimaste investite "
    "(valore senza costi − valore netto). Il *break-even* è il rendimento lordo annuo aggiuntivo "
    f"che uno strumento dovrebbe ottenere per pareggiare il valore finale di {best} sull'orizzonte "
    "scelto."
)
st.caption(f"Ipotesi: {assumptions}. Imposte non considerate.")

paths = {label: sims[label].path for label in result.labels}
note = "Simulazione prospettica deterministica · " + assumptions
ui.show_plot(charts.cost_paths_chart(paths, styles, note))
ui.show_plot(charts.cost_area_chart(paths, styles, note))

# ---------------------------------------------------------------------------
# Active fund vs ETF
# ---------------------------------------------------------------------------
st.subheader("Fondo attivo e ETF: quanto deve sovraperformare il prodotto più caro?")
csv_labels = [lab for lab in result.labels if result.infos[lab].ticker == "CSV"]
by_cost = table.sort_values("ter").index.tolist()
default_active = csv_labels[0] if csv_labels else by_cost[-1]
default_etf = next((lab for lab in by_cost if lab != default_active), by_cost[0])
a1, a2 = st.columns(2)
active = a1.selectbox(
    "Strumento più costoso (es. fondo attivo da CSV)",
    result.labels,
    index=result.labels.index(default_active),
    format_func=lambda lab: styles[lab].name,
)
etf = a2.selectbox(
    "Strumento di confronto (es. ETF indicizzato)",
    result.labels,
    index=result.labels.index(default_etf),
    format_func=lambda lab: styles[lab].name,
)
if active == etf:
    st.info("Scegli due strumenti diversi.")
else:
    years = int(common["years"])
    gross = common["gross_pct"] / 100.0

    def params_for(label: str) -> CostParams:
        row = edited.loc[label]
        ter = 0.0 if pd.isna(row["TER (%)"]) else float(row["TER (%)"]) / 100
        return CostParams(
            common["initial"],
            common["monthly"],
            years,
            gross,
            ter,
            float(row["Sottoscrizione (%)"] or 0) / 100,
            float(row["Rimborso (%)"] or 0) / 100,
            float(row["Negoziazione (€/operazione)"] or 0),
            float(row["Spread denaro-lettera (pb)"] or 0),
        )

    needed = breakeven_extra_return(params_for(etf), params_for(active))
    history = result.metrics.loc[active, "cagr"] - result.metrics.loc[etf, "cagr"]
    m1, m2 = st.columns(2)
    m1.metric(
        f"Extra rendimento lordo annuo richiesto a {active}",
        fmt_pct(needed, 2),
        help="Dal simulatore: pareggia il valore finale netto dei due strumenti con le ipotesi inserite.",
    )
    m2.metric(
        f"Differenza storica di CAGR {active} − {etf}",
        fmt_pct(history, 2, sign=True),
        help="Nel periodo analizzato, su prezzi già al netto del TER (ma non di commissioni di ingresso/uscita).",
    )
    verdict = "ha più che compensato" if history > 0 else "non ha compensato"
    st.markdown(
        f"Nel periodo {result.period_text()} lo scarto di rendimento annualizzato di {active} rispetto "
        f"a {etf}, **già al netto dei costi correnti**, è stato {fmt_pct(history, 2, sign=True)}: "
        f"l'eventuale extra-rendimento lordo {verdict} la differenza dei costi correnti. In "
        f"prospettiva, con le ipotesi inserite, {active} dovrebbe ottenere {fmt_pct(needed, 2)} "
        "annuo di rendimento lordo in più per arrivare allo stesso valore finale. Il passato non "
        "garantisce che una sovraperformance si ripeta."
    )
    if active in csv_labels:
        st.caption(
            "Per un fondo attivo da CSV, confronta anche alpha e information ratio nella pagina "
            "del benchmark scegliendo l'ETF come benchmark."
        )

st.page_link(ui.PAGE_REPORT, label="Prosegui: Scheda PDF", icon=":material/arrow_forward:")
