"""Deterministic, rule-based conclusion text (no language model).

The same inputs always produce the same text, so every sentence can be traced back
to a number in the tables. The wording is conditional and descriptive: the tool
compares and explains, it never recommends buying anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pandas as pd

from fundselector.formatting import fmt_date, fmt_eur, fmt_pct, fmt_ratio, fmt_years
from fundselector.metrics import best_and_worst

if TYPE_CHECKING:
    from fundselector.analysis import AnalysisResult

CRITERIA: tuple[str, ...] = (
    "Rendimento",
    "Rischio",
    "Rendimento per unità di rischio",
    "Drawdown",
    "Fedeltà al benchmark",
    "Costi",
)

PROFILE_LABELS: dict[str, str] = {
    "Rendimento": "rendimento storico più alto",
    "Rischio": "minimo rischio (volatilità)",
    "Rendimento per unità di rischio": "miglior rapporto rendimento/rischio",
    "Drawdown": "drawdown più contenuto",
    "Fedeltà al benchmark": "maggiore fedeltà al benchmark",
    "Costi": "minimo costo (TER indicativo)",
}


@dataclass
class ConclusionInputs:
    """Numbers the conclusion is built from (all already computed elsewhere)."""

    labels: list[str]
    names: dict[str, str]
    metrics: pd.DataFrame
    bench: pd.DataFrame
    benchmark: str
    ters: dict[str, float | None]
    start: pd.Timestamp
    end: pd.Timestamp
    years: float
    risk_free: float
    category: str
    cost_table: pd.DataFrame | None = None
    cost_assumptions: str | None = None
    criteria: tuple[str, ...] = CRITERIA


@dataclass
class Conclusion:
    intro: str
    criteria: list[str] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        """Plain text with section headings, suitable for the editable text area."""
        parts = [self.intro, "", "Evidenze per criterio"]
        parts += [f"• {s}" for s in self.criteria]
        parts += ["", "Per quale criterio di scelta emerge ciascuno strumento"]
        parts += [f"• {s}" for s in self.profiles]
        parts += ["", "Limiti"]
        parts += [f"• {s}" for s in self.limits]
        return "\n".join(parts)


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " e " + items[-1]


def _horizon_word(years: float) -> str:
    if years < 3:
        return "breve"
    if years < 7:
        return "di media lunghezza"
    return "relativamente lungo"


def _criterion_return(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    col = inp.metrics.loc[inp.labels, "cagr"]
    best, worst = best_and_worst(col, higher_is_better=True)
    winners["Rendimento"] = best
    if best is None or worst is None:
        return None
    dd = inp.metrics.loc[inp.labels, "max_drawdown"]
    _, deepest = best_and_worst(dd, higher_is_better=True)
    text = (
        f"Nel periodo analizzato {best} ha registrato il rendimento annualizzato più alto "
        f"({fmt_pct(col[best])})"
    )
    if deepest == best:
        text += f" ma anche il drawdown massimo più profondo ({fmt_pct(dd[best])})"
    return text + f"; il più basso è quello di {worst} ({fmt_pct(col[worst])})."


def _criterion_risk(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    col = inp.metrics.loc[inp.labels, "volatility"]
    best, worst = best_and_worst(col, higher_is_better=False)
    winners["Rischio"] = best
    if best is None or worst is None:
        return None
    return (
        f"La volatilità annualizzata più contenuta è quella di {best} ({fmt_pct(col[best])}), "
        f"la più elevata quella di {worst} ({fmt_pct(col[worst])})."
    )


def _criterion_sharpe(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    col = inp.metrics.loc[inp.labels, "sharpe"]
    best, worst = best_and_worst(col, higher_is_better=True)
    winners["Rendimento per unità di rischio"] = best
    if best is None or worst is None:
        return None
    return (
        f"Rapportando il rendimento al rischio (Sharpe ratio, tasso privo di rischio ipotizzato "
        f"{fmt_pct(inp.risk_free)}), il valore più alto è di {best} ({fmt_ratio(col[best])}), "
        f"il più basso di {worst} ({fmt_ratio(col[worst])})."
    )


def _criterion_drawdown(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    col = inp.metrics.loc[inp.labels, "max_drawdown"]
    best, worst = best_and_worst(col, higher_is_better=True)
    winners["Drawdown"] = best
    if best is None or worst is None:
        return None
    trough = inp.metrics.loc[worst, "dd_trough"]
    when = f", con minimo il {fmt_date(trough)}" if pd.notna(trough) else ""
    return (
        f"Il massimo drawdown meno profondo è stato quello di {best} ({fmt_pct(col[best])}); "
        f"il più profondo quello di {worst} ({fmt_pct(col[worst])}{when})."
    )


def _criterion_tracking(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    others = [lab for lab in inp.labels if lab != inp.benchmark]
    te = inp.bench.loc[others, "tracking_error"].dropna() if others else pd.Series(dtype=float)
    winners["Fedeltà al benchmark"] = None
    if te.empty:
        return None
    td = inp.bench.loc[te.index, "tracking_difference"]
    if len(te) == 1:
        label = te.index[0]
        winners["Fedeltà al benchmark"] = label
        return (
            f"Rispetto al benchmark (proxy: {inp.benchmark}), {label} presenta un tracking error "
            f"di {fmt_pct(te[label], 2)} e una tracking difference annua di "
            f"{fmt_pct(td[label], 2, sign=True)}."
        )
    best, worst = best_and_worst(te, higher_is_better=False)
    winners["Fedeltà al benchmark"] = best
    if best is None or worst is None:
        return None
    td_best, td_worst = best_and_worst(td, higher_is_better=True)
    text = (
        f"Rispetto al benchmark (proxy: {inp.benchmark}), il tracking error più basso è quello di "
        f"{best} ({fmt_pct(te[best], 2)}), il più alto di {worst} ({fmt_pct(te[worst], 2)})"
    )
    if td_best and td_worst:
        text += (
            f"; la tracking difference annua va da {fmt_pct(td[td_worst], 2, sign=True)} "
            f"({td_worst}) a {fmt_pct(td[td_best], 2, sign=True)} ({td_best})"
        )
    return text + "."


def _criterion_costs(inp: ConclusionInputs, winners: dict[str, str | None]) -> str | None:
    ters = pd.Series({lab: inp.ters.get(lab) for lab in inp.labels}, dtype="float64").dropna()
    winners["Costi"] = None
    if len(ters) < 2:
        return None
    best, worst = best_and_worst(ters, higher_is_better=False)
    winners["Costi"] = best
    if best is None or worst is None:
        return (
            f"Gli strumenti hanno lo stesso TER indicativo ({fmt_pct(ters.iloc[0], 2)}): "
            "sui costi correnti non emergono differenze."
        )
    text = (
        f"Il TER indicativo più basso è quello di {best} ({fmt_pct(ters[best], 2)}), il più alto "
        f"quello di {worst} ({fmt_pct(ters[worst], 2)})"
    )
    table = inp.cost_table
    if table is not None and len(table) >= 2:
        top, bottom = table.index[0], table.index[-1]
        gap = table.loc[top, "final_net"] - table.loc[bottom, "final_net"]
        assumptions = f" ({inp.cost_assumptions})" if inp.cost_assumptions else ""
        text += (
            f". Con le ipotesi del simulatore{assumptions}, la differenza di valore finale tra "
            f"{top} e {bottom} sarebbe di {fmt_eur(gap, 0)}"
        )
    return text + "."


_BUILDERS = {
    "Rendimento": _criterion_return,
    "Rischio": _criterion_risk,
    "Rendimento per unità di rischio": _criterion_sharpe,
    "Drawdown": _criterion_drawdown,
    "Fedeltà al benchmark": _criterion_tracking,
    "Costi": _criterion_costs,
}


def build_conclusion(inp: ConclusionInputs) -> Conclusion:
    """Build the conclusion from the computed numbers (deterministic)."""
    names = _join(inp.labels)
    intro = (
        f"Sulla base dei criteri selezionati e dei dati disponibili, il confronto tra {names} "
        f"(categoria «{inp.category}») nel periodo {fmt_date(inp.start)} – {fmt_date(inp.end)} "
        f"({fmt_years(inp.years)}) evidenzia quanto segue. Le osservazioni descrivono il passato "
        "e non costituiscono una raccomandazione."
    )
    winners: dict[str, str | None] = {}
    sentences: list[str] = []
    for criterion in inp.criteria:
        sentence = _BUILDERS[criterion](inp, winners)
        if sentence:
            sentences.append(sentence)

    profiles: list[str] = []
    for label in inp.labels:
        tops = [PROFILE_LABELS[c] for c in inp.criteria if winners.get(c) == label]
        if tops:
            profiles.append(f"{label} emerge per: {_join(tops)}.")
        else:
            profiles.append(f"{label} non risulta in testa su nessuno dei criteri considerati.")
    profiles.append(
        "Nessuno strumento è indicato come scelta migliore in assoluto: la preferenza dipende "
        "dal peso attribuito a ciascun criterio, dall'orizzonte temporale e dal profilo "
        "dell'investitore."
    )

    limits = [
        f"Il periodo analizzato è {_horizon_word(inp.years)} ({fmt_years(inp.years)}): i "
        "rendimenti passati non sono indicativi di quelli futuri e i risultati possono cambiare "
        "sensibilmente con un periodo diverso.",
        "Il benchmark è un proxy (un ETF di riferimento) e non l'indice ufficiale; TER e dati "
        "anagrafici sono indicativi e vanno verificati sul KID.",
        "L'analisi è quantitativa: non considera gestore, processo, liquidità, rischio di "
        "controparte, fiscalità e aspetti ESG.",
    ]
    return Conclusion(intro=intro, criteria=sentences, profiles=profiles, limits=limits)


def inputs_from_analysis(
    result: AnalysisResult,
    cost_table: pd.DataFrame | None = None,
    cost_assumptions: str | None = None,
    criteria: tuple[str, ...] = CRITERIA,
) -> ConclusionInputs:
    """Collect the conclusion inputs from an analysis result."""
    return ConclusionInputs(
        labels=list(result.labels),
        names={label: result.name(label) for label in result.labels},
        metrics=result.metrics,
        bench=result.bench,
        benchmark=result.benchmark,
        ters={label: result.infos[label].ter for label in result.labels},
        start=result.start,
        end=result.end,
        years=result.years,
        risk_free=result.selection.risk_free,
        category=result.selection.category,
        cost_table=cost_table,
        cost_assumptions=cost_assumptions,
        criteria=criteria,
    )
