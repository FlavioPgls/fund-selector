"""Page 4 — forward-looking, deterministic simulation of the impact of costs."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import charts, config, ui
from fundselector.costs import (
    CAPITAL_GAIN_RATE,
    STAMP_DUTY_RATE,
    WHITELIST_RATE,
    breakeven_extra_return,
)
from fundselector.formatting import fmt_date, fmt_eur, fmt_pct, join_labels
from fundselector.kid import KidError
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
    "strumenti **a parità di rendimento lordo ipotizzato**, in prospettiva. La fiscalità italiana "
    "si può includere con l'opzione qui sotto. Il rendimento lordo è un'ipotesi illustrativa, non "
    "una previsione.",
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

if "w_cost_tax" not in state:
    state["w_cost_tax"] = ui.cost_tax_from_state()
taxed = st.toggle(
    "Includi la fiscalità italiana (persona fisica, regime amministrato)",
    key="w_cost_tax",
    help="Aggiunge alla tabella dei costi i proventi distribuiti e la quota di titoli di Stato.",
)
state["p_cost_tax"] = taxed
if taxed:
    with st.expander("Regole fiscali applicate e semplificazioni", icon=":material/gavel:"):
        st.markdown(
            f"""
- **Aliquota** {fmt_pct(CAPITAL_GAIN_RATE, 0)} su proventi e plusvalenze; la parte riferibile a
  titoli di Stato italiani ed esteri della *white list* è tassata al {fmt_pct(WHITELIST_RATE, 1)}.
  L'aliquota effettiva è la media ponderata con la quota indicata in tabella (ad esempio 100%
  per un ETF di titoli di Stato dell'area euro: {fmt_pct(WHITELIST_RATE, 1)}).
- **Proventi distribuiti**: tassati quando sono pagati (qui ogni mese, 1/12 del rendimento da
  distribuzione annuo) e reinvestiti al netto, pagando metà spread e nessuna commissione fissa.
  Gli strumenti ad accumulazione rinviano invece l'imposta alla vendita.
- **Plusvalenza finale**: tassata alla vendita, sulla differenza tra incasso netto e costo fiscale
  (versamenti comprese le commissioni, più i proventi reinvestiti). Le minusvalenze non sono
  compensate: per gli ETF e i fondi le plusvalenze sono *redditi di capitale*, le minusvalenze
  *redditi diversi*. Per gli ETC sull'oro anche le plusvalenze sono *redditi diversi* e
  potrebbero essere compensate con minusvalenze pregresse, qui non considerate.
- **Imposta di bollo** {fmt_pct(STAMP_DUTY_RATE, 2)} annuo sul controvalore, calcolata mese per
  mese e trattata come un prelievo dalla posizione (nella realtà è addebitata sul conto).
- Non sono modellati: regime dichiarativo o gestito, crediti d'imposta, eventi successori,
  variazioni future delle norme. Le stime non sostituiscono una verifica con l'intermediario o
  un consulente fiscale.
"""
        )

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
        ui.DIST_COLUMN: st.column_config.NumberColumn(
            "Proventi (% annuo)",
            min_value=0.0,
            max_value=15.0,
            step=0.1,
            format="%.2f",
            help=(
                "Per gli strumenti a distribuzione è precompilato con i proventi degli ultimi 12 "
                "mesi divisi per l'ultimo prezzo (Yahoo Finance): un dato storico, non una "
                "previsione. Zero per gli strumenti ad accumulazione."
            ),
        ),
        ui.WHITELIST_COLUMN: st.column_config.NumberColumn(
            "Titoli di Stato white list (%)",
            min_value=0.0,
            max_value=100.0,
            step=5.0,
            format="%.0f",
            help=(
                "Quota del portafoglio in titoli di Stato di Paesi della white list, tassata al "
                "12,5%. Ipotesi: 100% per gli ETF di titoli di Stato dell'area euro, 0% per gli "
                "altri. Il dato effettivo è pubblicato dall'emittente ogni semestre."
            ),
        ),
    },
    column_order=None if taxed else [c for c in ui.COST_COLUMNS if c not in ui.TAX_COLUMNS],
)
state["p_cost_rows"] = {
    str(label): {k: (None if pd.isna(v) else float(v)) for k, v in row.items()}
    for label, row in edited.iterrows()
}
yahoo_ter = [label for label in result.labels if result.infos[label].ter_from_yahoo]
st.caption(
    "Valori iniziali: TER indicativo dell'anagrafica; spread 10 pb e commissioni a zero sono "
    "ipotesi da adattare al proprio intermediario. Per i fondi comuni (CSV) spread e commissione "
    "di negoziazione sono azzerati."
    + (
        ""
        if not yahoo_ter
        else f" Il TER di {yahoo_ter[0]} è quello pubblicato da Yahoo Finance: non è verificato "
        "e va controllato sul KID."
        if len(yahoo_ter) == 1
        else f" I TER di {join_labels(yahoo_ter)} sono quelli pubblicati da Yahoo Finance: non "
        "sono verificati e vanno controllati sul KID."
    )
)
if taxed:
    dated = [
        f"{label} {fmt_pct(info.distribution_yield, 2)}"
        for label, info in result.infos.items()
        if label in result.labels
        and info.instrument is not None
        and info.instrument.distribution != config.ACC
        and info.distribution_yield
    ]
    if dated and result.data_updated_at:
        st.caption(
            f"Proventi degli ultimi 12 mesi rilevati al {fmt_date(result.data_updated_at)}: "
            f"{', '.join(dated)}. I proventi futuri possono essere diversi."
        )

# ---------------------------------------------------------------------------
# Assisted reading of the KID
# ---------------------------------------------------------------------------
with st.expander("Leggi i costi dal KID dell'emittente (PDF)", icon=":material/description:"):
    st.markdown(
        "Carica il **KID** (documento contenente le informazioni chiave) di uno degli strumenti, "
        "scaricato dal sito dell'emittente. L'app cerca le voci previste dalla normativa PRIIPs "
        "(ISIN, indicatore di rischio, costi di ingresso e uscita, commissioni di gestione, costi "
        "di transazione, commissioni di performance, periodo di detenzione) e mostra per ciascuna "
        "il passaggio del documento da cui è stata letta. Il file è elaborato in memoria e non "
        "viene salvato."
    )
    kid_target = st.selectbox(
        "Strumento a cui si riferisce il KID",
        result.labels,
        format_func=lambda lab: styles[lab].name,
        key="w_kid_target",
    )
    kid_file = st.file_uploader("KID in formato PDF", type=["pdf"], key="w_kid_file")
    if kid_file is not None:
        try:
            kid = ui.read_kid_cached(kid_file.getvalue())
        except KidError as exc:
            st.error(str(exc))
        else:
            info = result.infos[kid_target]
            expected = info.instrument.isin if info.instrument is not None else None
            found_isin = str(kid.isin.value) if kid.isin else None
            owners = [
                lab
                for lab in result.labels
                if result.infos[lab].instrument is not None
                and result.infos[lab].instrument.isin == found_isin
            ]
            if found_isin is None:
                st.warning("ISIN non trovato nel documento: verifica a mano che sia il KID giusto.")
            elif expected == found_isin:
                st.success(f"ISIN {found_isin}: corrisponde a {kid_target}.")
            elif owners:
                st.warning(
                    f"L'ISIN del KID ({found_isin}) è quello di {', '.join(owners)}, non di "
                    f"{kid_target}: scegli lo strumento corretto prima di applicare i costi."
                )
            elif expected:
                st.warning(
                    f"L'ISIN del KID ({found_isin}) è diverso da quello in anagrafica per "
                    f"{kid_target} ({expected}): verifica di aver caricato il documento corretto."
                )
            else:
                st.info(
                    f"ISIN del KID: {found_isin}. Per {kid_target} non c'è un ISIN in anagrafica "
                    "con cui confrontarlo."
                )

            def pct(item: object, decimals: int = 2) -> str:
                return "non trovato" if item is None else fmt_pct(float(item.value), decimals)

            rows = [
                ("ISIN", found_isin or "non trovato", kid.isin),
                (
                    "Indicatore sintetico di rischio (SRI)",
                    f"{kid.sri.value} su 7" if kid.sri else "non trovato",
                    kid.sri,
                ),
                ("Costi di ingresso", pct(kid.entry_cost), kid.entry_cost),
                ("Costi di uscita", pct(kid.exit_cost), kid.exit_cost),
                (
                    "Commissioni di gestione e altri costi",
                    pct(kid.management_fee),
                    kid.management_fee,
                ),
                ("Costi di transazione", pct(kid.transaction_cost), kid.transaction_cost),
                ("Commissioni di performance", pct(kid.performance_fee), kid.performance_fee),
                (
                    "Periodo di detenzione raccomandato",
                    f"{kid.holding_period.value} anni" if kid.holding_period else "non trovato",
                    kid.holding_period,
                ),
            ]
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Voce": a,
                            "Valore letto": b,
                            "Passaggio del documento": c.excerpt if c else "",
                        }
                        for a, b, c in rows
                    ]
                ),
                hide_index=True,
                height="content",
                column_config={
                    "Passaggio del documento": st.column_config.TextColumn(width="large")
                },
            )
            st.caption(
                f"Lingua rilevata: {kid.language}. Controlla ogni valore sul documento: la lettura "
                "automatica può sbagliare se il layout non è standard."
            )
            for warning in kid.warnings:
                st.warning(warning)
            if kid.management_fee is not None and info.ter is not None:
                gap = float(kid.management_fee.value) - info.ter
                if abs(gap) >= 0.00005:
                    st.info(
                        f"Le commissioni di gestione del KID ({pct(kid.management_fee)}) "
                        f"differiscono dal TER indicativo in anagrafica ({fmt_pct(info.ter, 2)}): "
                        "fa fede il KID più recente."
                    )
            include_tc = st.checkbox(
                "Includi i costi di transazione nel costo annuo del simulatore",
                value=True,
                help=(
                    "Il TER non comprende i costi di transazione del portafoglio, che però riducono "
                    "il rendimento del fondo: sommarli dà un costo annuo più completo."
                ),
                disabled=kid.transaction_cost is None,
            )

            def apply_kid() -> None:
                rows_state = dict(state.get("p_cost_rows") or {})
                row = dict(rows_state.get(kid_target, {}))
                annual = float(kid.management_fee.value)
                if include_tc and kid.transaction_cost is not None:
                    annual += float(kid.transaction_cost.value)
                row["TER (%)"] = round(max(annual, 0.0) * 100, 4)
                if kid.entry_cost is not None:
                    row["Sottoscrizione (%)"] = round(float(kid.entry_cost.value) * 100, 4)
                if kid.exit_cost is not None:
                    row["Rimborso (%)"] = round(float(kid.exit_cost.value) * 100, 4)
                rows_state[kid_target] = row
                state["p_cost_rows"] = rows_state
                state.pop(editor_key, None)
                state["w_cost_base"] = ui.cost_rows_from_state(result)
                state["kid_applied"] = (kid_target, found_isin or "ISIN non trovato")

            st.button(
                f"Applica i costi del KID a {kid_target}",
                on_click=apply_kid,
                disabled=kid.management_fee is None,
                icon=":material/input:",
            )
if state.get("kid_applied"):
    applied_label, applied_isin = state["kid_applied"]
    if applied_label in result.labels:
        st.caption(
            f"Costi di {applied_label} aggiornati dal KID ({applied_isin}): colonna TER = "
            "commissioni di gestione e altri costi, più i costi di transazione se selezionati."
        )

table, sims, assumptions, missing_ter = ui.compute_costs(result, common, edited, taxed)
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
net_word = "netto di costi e imposte" if taxed else "finale"
k1.metric("Capitale versato", fmt_eur(table.loc[best, "contributed"], 0))
k2.metric(f"Valore {net_word} più alto ({top_names})", fmt_eur(table.loc[best, "final_net"], 0))
k3.metric(
    f"Valore {net_word} più basso ({bottom_names})", fmt_eur(table.loc[worst, "final_net"], 0)
)
k4.metric(
    "Differenza massima",
    fmt_eur(table.loc[best, "final_net"] - table.loc[worst, "final_net"], 0),
    help="Valore finale più alto meno valore finale più basso, con le ipotesi inserite.",
)

columns = {
    "TER": table["ter"].map(lambda v: fmt_pct(v, 2)),
    "Valore netto": table["final_net"].map(lambda v: fmt_eur(v, 0)),
}
if taxed:
    columns["Prima delle imposte"] = table["final_pre_tax"].map(lambda v: fmt_eur(v, 0))
columns |= {
    "Senza costi": table["final_gross"].map(lambda v: fmt_eur(v, 0)),
    "Costi pagati": table["costs_paid"].map(lambda v: fmt_eur(v, 0)),
    "Impatto totale": table["cost_impact"].map(lambda v: fmt_eur(v, 0)),
    "Impatto %": table["cost_impact_pct"].map(lambda v: fmt_pct(v, 1)),
}
if taxed:
    columns |= {
        "Imposte pagate": table["taxes_paid"].map(lambda v: fmt_eur(v, 0)),
        "Impatto imposte": table["tax_impact"].map(lambda v: fmt_eur(v, 0)),
    }
columns |= {
    "Scarto dal più alto": table["gap_vs_best"].map(lambda v: fmt_eur(v, 0)),
    "Break-even": [
        "riferimento" if gap >= -0.5 else fmt_pct(be, 2)
        for gap, be in zip(table["gap_vs_best"], table["breakeven"], strict=True)
    ],
}
summary = pd.DataFrame(columns)
summary.index = [styles[label].name for label in table.index]
st.dataframe(
    summary,
    height="content",
    column_config={
        "Valore netto": st.column_config.TextColumn(
            help="Valore finale al netto di tutti i costi" + (" e delle imposte." if taxed else ".")
        ),
        "Prima delle imposte": st.column_config.TextColumn(
            help="Valore finale al netto dei costi, prima di bollo e imposte su proventi e plusvalenza."
        ),
        "Impatto imposte": st.column_config.TextColumn(
            help="Valore prima delle imposte meno valore netto: imposte pagate più il rendimento perso."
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
st.caption(
    f"Ipotesi: {assumptions}."
    + (
        " L'ultimo punto delle curve include l'imposta sulla plusvalenza."
        if taxed
        else " Imposte non considerate."
    )
)

paths = {label: sims[label].path for label in result.labels}
note = "Simulazione prospettica deterministica · " + assumptions
ui.show_plot(charts.cost_paths_chart(paths, styles, note, taxed))
ui.show_plot(charts.cost_area_chart(paths, styles, note, taxed))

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
    all_params, _ = ui.build_cost_params(common, edited, taxed)
    needed = breakeven_extra_return(all_params[etf], all_params[active])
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
