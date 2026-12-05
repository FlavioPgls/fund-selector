"""Page 7 — illustrative weighted scorecard with sensitivity analysis (not a recommendation)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import charts, ui
from fundselector.formatting import fmt_number, fmt_pct, fmt_ratio
from fundselector.scorecard import (
    METHOD_MINMAX,
    METHOD_RANK,
    SCORE_CRITERIA,
    criterion_values,
    first_place_frequency,
    scenario_rankings,
    score,
)

ui.page_header(
    "Scorecard (esercizio illustrativo)",
    "Assegna un peso a ciascun criterio e osserva come cambia l'ordinamento. Non è una raccomandazione.",
)
result = ui.require_analysis()
ui.synthetic_banner(result)
styles = ui.styles_for(result)
state = st.session_state

st.warning(
    "Esercizio illustrativo: il punteggio dipende interamente dai pesi scelti e dal periodo "
    "analizzato. Serve a rendere esplicito il compromesso tra criteri, non a indicare un prodotto "
    "da acquistare.",
    icon=":material/warning:",
)

st.subheader("Pesi dei criteri")
defaults = {
    "Rendimento": 20,
    "Rischio": 20,
    "Sharpe": 20,
    "Drawdown": 15,
    "Tracking error": 10,
    "Costi": 15,
}
saved = state.get("p_weights") or defaults
cols = st.columns(len(SCORE_CRITERIA))
weights: dict[str, float] = {}
for col, criterion in zip(cols, SCORE_CRITERIA, strict=True):
    weights[criterion] = float(
        col.number_input(f"{criterion} (%)", 0, 100, int(saved.get(criterion, 0)), step=5)
    )
state["p_weights"] = {k: int(v) for k, v in weights.items()}
total_weight = sum(weights.values())
if total_weight != 100:
    st.error(f"La somma dei pesi deve essere 100% (attualmente {fmt_number(total_weight, 0)}%).")
    st.stop()
method = st.radio(
    "Normalizzazione",
    [METHOD_MINMAX, METHOD_RANK],
    horizontal=True,
    help="Min-max: distanza relativa tra migliore e peggiore. Ranking: solo l'ordine conta.",
)

values = criterion_values(
    result.metrics,
    result.bench,
    {label: result.infos[label].ter for label in result.labels},
    result.labels,
)
criterion_scores, total = score(values, weights, method)

st.latex(
    r"\text{Punteggio}_i = 100 \cdot \frac{\sum_c w_c\, s_{i,c}}{\sum_{c\,\text{disponibili}} w_c},"
    r"\qquad s_{i,c} = \frac{x_{i,c} - \min_c}{\max_c - \min_c}\ \text{(min-max, invertito se «meno è meglio»)}"
)
st.caption(
    "Con il metodo Ranking, s = (n − posizione) / (n − 1). Se un criterio non è disponibile per uno "
    "strumento (tracking error del benchmark stesso, TER di un fondo da CSV) i pesi di quello "
    "strumento sono riproporzionati sui criteri disponibili."
)

ui.show_plot(
    charts.scorecard_chart(total, styles, f"Metodo: {method.lower()} · " + ui.chart_note(result))
)

display = pd.DataFrame(index=values.index)


def format_raw(value: float, criterion: str) -> str:
    if criterion == "Sharpe":
        return fmt_ratio(value)
    return fmt_pct(value, 2 if criterion in ("Tracking error", "Costi") else 1)


for criterion in values.columns:
    raw = pd.Series([format_raw(v, criterion) for v in values[criterion]], index=values.index)
    normalised = criterion_scores[criterion].map(lambda v: fmt_number(v, 2))
    display[criterion] = raw + " → " + normalised
display["Punteggio"] = total.map(lambda v: fmt_number(v, 1))
display.index = [styles[label].name for label in display.index]
st.dataframe(display, height="content")
st.caption(
    "Per ogni criterio: valore osservato → punteggio normalizzato tra 0 (peggiore) e 1 (migliore)."
)

st.subheader("Analisi di sensibilità ai pesi")
scenarios = scenario_rankings(values, weights, method)
scenarios.index = [styles[label].name for label in scenarios.index]
st.dataframe(scenarios.map(lambda v: f"{int(v)}°"), height="content")
st.caption(
    "Posizione di ciascuno strumento con i pesi scelti, con pesi uguali e considerando un solo criterio."
)

wins = first_place_frequency(values, method)
wins_display = pd.DataFrame(
    {"Primo posto su 2.000 combinazioni casuali di pesi": wins.map(lambda v: fmt_pct(v, 1))}
)
wins_display.index = [styles[label].name for label in wins_display.index]
st.dataframe(wins_display, height="content")
st.caption(
    "Robustezza: quota di combinazioni di pesi estratte a caso (uniformi, seme fisso) in cui lo "
    "strumento risulta primo. Valori lontani dal 100% indicano che il «primo posto» dipende "
    "fortemente dai pesi."
)
