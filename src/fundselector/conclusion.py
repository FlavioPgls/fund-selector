"""Deterministic, rule-based conclusion text (no language model).

The same inputs always produce the same text, so every sentence can be traced back
to a number in the tables. The wording is conditional and descriptive: the tool
compares and explains, it never recommends buying anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pandas as pd

from fundselector.formatting import (
    fmt_date,
    fmt_eur,
    fmt_number,
    fmt_pct,
    fmt_ratio,
    fmt_years,
)
from fundselector.metrics import rank_groups

if TYPE_CHECKING:
    from fundselector.analysis import AnalysisResult
    from fundselector.robustness import Robustness

ROBUSTNESS_HEADING = "Robustezza rispetto al periodo"
SECTION_HEADINGS = (
    "Evidenze per criterio",
    "Per quale criterio di scelta emerge ciascuno strumento",
    ROBUSTNESS_HEADING,
    "Limiti",
)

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
    benchmark_index_type: str | None = None  # set when the benchmark is an official index
    taxed: bool = False  # the cost table includes Italian taxation
    robustness: Robustness | None = None
    low_fit: dict[str, float] = field(default_factory=dict)  # label -> monthly R² (< 0.5)
    ter_from_yahoo: list[str] = field(default_factory=list)  # TER read from Yahoo Finance


@dataclass
class Conclusion:
    intro: str
    criteria: list[str] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    robustness: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        """Plain text with section headings, suitable for the editable text area."""
        parts = [self.intro, "", "Evidenze per criterio"]
        parts += [f"• {s}" for s in self.criteria]
        parts += ["", "Per quale criterio di scelta emerge ciascuno strumento"]
        parts += [f"• {s}" for s in self.profiles]
        if self.robustness:
            parts += ["", ROBUSTNESS_HEADING]
            parts += [f"• {s}" for s in self.robustness]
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


Winners = dict[str, list[str]]


def _who(labels: list[str]) -> str:
    return _join(labels)


def _verb(labels: list[str], singular: str, plural: str) -> str:
    return singular if len(labels) == 1 else plural


def _criterion_return(inp: ConclusionInputs, winners: Winners) -> str | None:
    col = inp.metrics.loc[inp.labels, "cagr"]
    best, worst = rank_groups(col, higher_is_better=True, decimals=3)
    winners["Rendimento"] = best
    if not best:
        return None
    dd = inp.metrics.loc[inp.labels, "max_drawdown"]
    _, deepest = rank_groups(dd, higher_is_better=True, decimals=3)
    text = (
        f"Nel periodo analizzato {_who(best)} {_verb(best, 'ha', 'hanno')} registrato il "
        f"rendimento annualizzato più alto ({fmt_pct(col[best[0]])})"
    )
    if len(best) == 1 and best == deepest:
        text += f" ma anche il drawdown massimo più profondo ({fmt_pct(dd[best[0]])})"
    return text + f"; il più basso è quello di {_who(worst)} ({fmt_pct(col[worst[0]])})."


def _criterion_risk(inp: ConclusionInputs, winners: Winners) -> str | None:
    col = inp.metrics.loc[inp.labels, "volatility"]
    best, worst = rank_groups(col, higher_is_better=False, decimals=3)
    winners["Rischio"] = best
    if not best:
        return None
    return (
        f"La volatilità annualizzata più contenuta è quella di {_who(best)} "
        f"({fmt_pct(col[best[0]])}), la più elevata quella di {_who(worst)} "
        f"({fmt_pct(col[worst[0]])})."
    )


def _criterion_sharpe(inp: ConclusionInputs, winners: Winners) -> str | None:
    col = inp.metrics.loc[inp.labels, "sharpe"]
    best, worst = rank_groups(col, higher_is_better=True, decimals=2)
    winners["Rendimento per unità di rischio"] = best
    if not best:
        return None
    return (
        f"Rapportando il rendimento al rischio (Sharpe ratio, tasso privo di rischio ipotizzato "
        f"{fmt_pct(inp.risk_free)}), il valore più alto è di {_who(best)} "
        f"({fmt_ratio(col[best[0]])}), il più basso di {_who(worst)} ({fmt_ratio(col[worst[0]])})."
    )


def _criterion_drawdown(inp: ConclusionInputs, winners: Winners) -> str | None:
    col = inp.metrics.loc[inp.labels, "max_drawdown"]
    best, worst = rank_groups(col, higher_is_better=True, decimals=3)
    winners["Drawdown"] = best
    if not best:
        return None
    when = ""
    if (
        len(worst) == 1
        and "dd_trough" in inp.metrics
        and pd.notna(inp.metrics.loc[worst[0], "dd_trough"])
    ):
        when = f", con minimo il {fmt_date(inp.metrics.loc[worst[0], 'dd_trough'])}"
    return (
        f"Il massimo drawdown meno profondo è stato quello di {_who(best)} "
        f"({fmt_pct(col[best[0]])}); il più profondo quello di {_who(worst)} "
        f"({fmt_pct(col[worst[0]])}{when})."
    )


def _criterion_tracking(inp: ConclusionInputs, winners: Winners) -> str | None:
    """Fidelity to the benchmark, leaving out instruments weakly related to it."""
    winners["Fedeltà al benchmark"] = []
    others = [lab for lab in inp.labels if lab != inp.benchmark]
    weak = [lab for lab in others if lab in inp.low_fit]
    reference = (
        f"all'indice ufficiale {inp.benchmark}"
        if inp.benchmark_index_type
        else f"al benchmark (proxy: {inp.benchmark})"
    )
    text = _tracking_sentence(inp, [lab for lab in others if lab not in weak], reference, winners)
    if not weak:
        return text
    values = ", ".join(f"{lab} {fmt_number(inp.low_fit[lab], 2)}" for lab in weak)
    note = (
        f"{_who(weak)} {_verb(weak, 'ha', 'hanno')} un legame debole con il benchmark "
        f"{inp.benchmark} (R² dei rendimenti mensili: {values}): tracking error e tracking "
        "difference confrontano mercati diversi e non sono usati per questo criterio."
    )
    return f"{text} {note}" if text else note


def _tracking_sentence(
    inp: ConclusionInputs, others: list[str], reference: str, winners: Winners
) -> str | None:
    if not others:
        return None
    te = inp.bench.loc[others, "tracking_error"].dropna()
    if te.empty and "tracking_difference_reg" in inp.bench:
        # Different closing times: the tracking error is not measurable, the drift is.
        est = inp.bench.loc[others, "tracking_difference_reg"].dropna()
        if est.empty:
            return None
        closeness = est.abs()
        best, _ = rank_groups(closeness, higher_is_better=False, decimals=4)
        winners["Fedeltà al benchmark"] = best if len(est) > 1 else list(est.index)
        low, high = est.idxmin(), est.idxmax()
        spread = (
            f"va da {fmt_pct(est[low], 2, sign=True)} ({low}) a "
            f"{fmt_pct(est[high], 2, sign=True)} ({high})"
            if len(est) > 1
            else f"è {fmt_pct(est.iloc[0], 2, sign=True)} ({est.index[0]})"
        )
        return (
            f"Rispetto {reference}, la tracking difference annua stimata per regressione "
            f"{spread}; il tracking error non è stimabile in modo affidabile perché strumenti e "
            "benchmark chiudono in orari diversi."
        )
    if te.empty:
        return None
    td = inp.bench.loc[te.index, "tracking_difference"]
    if len(te) == 1:
        label = str(te.index[0])
        winners["Fedeltà al benchmark"] = [label]
        return (
            f"Rispetto {reference}, {label} presenta un tracking error di {fmt_pct(te[label], 2)} "
            f"e una tracking difference annua di {fmt_pct(td[label], 2, sign=True)}."
        )
    best, worst = rank_groups(te, higher_is_better=False, decimals=4)
    winners["Fedeltà al benchmark"] = best
    if not best:
        return None
    text = (
        f"Rispetto {reference}, il tracking error più basso è quello di "
        f"{_who(best)} ({fmt_pct(te[best[0]], 2)}), il più alto di {_who(worst)} "
        f"({fmt_pct(te[worst[0]], 2)})"
    )
    td_best, td_worst = rank_groups(td, higher_is_better=True, decimals=4)
    if td_best:
        text += (
            f"; la tracking difference annua va da {fmt_pct(td[td_worst[0]], 2, sign=True)} "
            f"({_who(td_worst)}) a {fmt_pct(td[td_best[0]], 2, sign=True)} ({_who(td_best)})"
        )
    return text + "."


def _criterion_costs(inp: ConclusionInputs, winners: Winners) -> str | None:
    ters = pd.Series({lab: inp.ters.get(lab) for lab in inp.labels}, dtype="float64").dropna()
    winners["Costi"] = []
    if len(ters) < 2:
        return None
    best, worst = rank_groups(ters, higher_is_better=False, decimals=4)
    winners["Costi"] = best
    if not best:
        return (
            f"Gli strumenti hanno lo stesso TER indicativo ({fmt_pct(ters.iloc[0], 2)}): "
            "sui costi correnti non emergono differenze."
        )
    text = (
        f"Il TER indicativo più basso è quello di {_who(best)} ({fmt_pct(ters[best[0]], 2)}), il "
        f"più alto quello di {_who(worst)} ({fmt_pct(ters[worst[0]], 2)})"
    )
    from_yahoo = [lab for lab in ters.index if lab in inp.ter_from_yahoo]
    if from_yahoo:
        text += (
            f"; {_verb(from_yahoo, 'il TER', 'i TER')} di {_who(from_yahoo)} "
            f"{_verb(from_yahoo, 'proviene', 'provengono')} da Yahoo Finance e non "
            f"{_verb(from_yahoo, 'è verificato', 'sono verificati')}"
        )
    table = inp.cost_table
    if table is not None and len(table) >= 2:
        top, bottom = rank_groups(table["final_net"], higher_is_better=True, decimals=0)
        if top:
            high = table.loc[top[0], "final_net"]
            low = table.loc[bottom[0], "final_net"]
            assumptions = f" ({inp.cost_assumptions})" if inp.cost_assumptions else ""
            net_of = "di costi e imposte" if inp.taxed else "dei costi"
            text += (
                f". Con le ipotesi del simulatore{assumptions}, il valore finale netto {net_of} "
                "più alto sarebbe "
                f"quello di {_who(top)} ({fmt_eur(high, 0)}), il più basso quello di "
                f"{_who(bottom)} ({fmt_eur(low, 0)}): una differenza di {fmt_eur(high - low, 0)}"
            )
    return text + "."


def _leaders_text(leaders: list[str]) -> str:
    return _who(leaders) if leaders else "pari merito"


def _window_name(name: str) -> str:
    return name.lower() if name.startswith("Massimo") else name


def _years_text(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        n = round(value)
        return f"{n} {'anno' if n == 1 else 'anni'}"
    return f"{fmt_number(value, 1)} anni"


def robustness_sentences(rob: Robustness | None) -> list[str]:
    """Descriptive sentences on how much the ranking depends on the period."""
    if rob is None:
        return []
    out: list[str] = []
    names = list(rob.window_cagr.index)
    span = f"{fmt_date(rob.history_start)} – {fmt_date(rob.history_end)}"
    stable = rob.stable_return_leader
    if len(names) >= 2:
        if stable:
            out.append(
                f"Sulla storia comune ({span}) il rendimento annualizzato più alto è di "
                f"{_who(stable)} su tutte le finestre che terminano all'ultima data "
                f"({_join([_window_name(n) for n in names])}): il primato per rendimento non "
                "dipende dalla durata del periodo."
            )
        else:
            parts = []
            for name in names:
                leaders = rob.leaders_return[name]
                value = f" ({fmt_pct(rob.window_cagr.loc[name, leaders[0]])})" if leaders else ""
                parts.append(f"{_window_name(name)}: {_leaders_text(leaders)}{value}")
            out.append(
                "Il primato per rendimento annualizzato cambia con la durata del periodo "
                f"(finestre che terminano il {fmt_date(rob.history_end)}): {'; '.join(parts)}."
            )
        sharpe_groups = {tuple(v) for v in rob.leaders_sharpe.values()}
        if len(sharpe_groups) == 1 and all(rob.leaders_sharpe.values()):
            out.append(
                "Per rendimento corretto per il rischio (Sharpe ratio) il valore più alto è "
                f"sempre di {_who(list(next(iter(sharpe_groups))))}."
            )
        else:
            parts = [
                f"{_window_name(name)} {_leaders_text(rob.leaders_sharpe[name])}" for name in names
            ]
            out.append(f"Per Sharpe ratio il primo posto varia: {', '.join(parts)}.")
    if rob.calendar_wins is not None and len(rob.calendar_years) >= 2:
        wins = rob.calendar_wins.sort_values(ascending=False)
        leaders = [f"{lab} in {_years_text(v)}" for lab, v in wins.items() if v > 0]
        never = [str(lab) for lab, v in wins.items() if v <= 0]
        text = (
            f"Negli anni solari completi dal {rob.calendar_years[0]} al {rob.calendar_years[-1]} "
            f"({len(rob.calendar_years)} anni) il rendimento più alto è stato di {_join(leaders)}"
        )
        if never:
            text += (
                f"; {_join(never)} non {_verb(never, 'è', 'sono')} mai "
                f"{_verb(never, 'stato', 'stati')} in testa"
            )
        if any(abs(v - round(v)) > 1e-9 for v in wins):
            text += " (gli anni a pari merito sono divisi tra gli strumenti)"
        undecided = len(rob.calendar_years) - round(float(wins.sum()))
        if undecided > 0:
            text += (
                f"; in {_years_text(undecided)} i rendimenti sono risultati uguali al decimo di "
                "punto"
            )
        out.append(text + ".")
    if rob.rolling_share is not None and rob.rolling_windows >= 12:
        share = rob.rolling_share.sort_values(ascending=False)
        parts = [f"{lab} nel {fmt_pct(v, 0)}" for lab, v in share.items() if v > 0]
        first = rob.rolling_first_end.strftime("%m/%Y") if rob.rolling_first_end else ""
        last = rob.rolling_last_end.strftime("%m/%Y") if rob.rolling_last_end else ""
        out.append(
            f"Sulle {rob.rolling_windows} finestre mobili di 3 anni (con fine tra {first} e "
            f"{last}) il rendimento annualizzato più alto è stato di {_join(parts)} dei casi."
        )
    if out and not stable:
        out.append(
            "Quando il primato cambia tra finestre, la conclusione dipende in modo importante "
            "dal periodo scelto e va letta con maggiore cautela."
        )
    return out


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
    winners: Winners = {}
    sentences: list[str] = []
    for criterion in inp.criteria:
        sentence = _BUILDERS[criterion](inp, winners)
        if sentence:
            sentences.append(sentence)

    profiles: list[str] = []
    for label in inp.labels:
        tops = [PROFILE_LABELS[c] for c in inp.criteria if label in winners.get(c, [])]
        if tops:
            profiles.append(f"{label} emerge per: {_join(tops)}.")
        else:
            profiles.append(f"{label} non risulta in testa su nessuno dei criteri considerati.")
    profiles.append(
        "Nessuno strumento è indicato come scelta migliore in assoluto: la preferenza dipende "
        "dal peso attribuito a ciascun criterio, dall'orizzonte temporale e dal profilo "
        "dell'investitore."
    )

    if inp.benchmark_index_type:
        bench_limit = (
            f"Il benchmark è l'indice ufficiale {inp.benchmark} "
            f"({inp.benchmark_index_type.lower()}), con orari di chiusura diversi da quelli "
            "degli strumenti; TER e dati anagrafici sono indicativi e vanno verificati sul KID."
        )
    else:
        bench_limit = (
            "Il benchmark è un proxy (un ETF di riferimento) e non l'indice ufficiale; TER e "
            "dati anagrafici sono indicativi e vanno verificati sul KID."
        )
    qualitative = (
        "L'analisi è quantitativa: non considera gestore, processo, liquidità, rischio di "
        "controparte e aspetti ESG; la fiscalità è stimata con regole semplificate (persona "
        "fisica, regime amministrato) e non sostituisce una verifica con l'intermediario."
        if inp.taxed
        else "L'analisi è quantitativa: non considera gestore, processo, liquidità, rischio di "
        "controparte, fiscalità e aspetti ESG."
    )
    limits = [
        f"Il periodo analizzato è {_horizon_word(inp.years)} ({fmt_years(inp.years)}): i "
        "rendimenti passati non sono indicativi di quelli futuri e i risultati possono cambiare "
        "sensibilmente con un periodo diverso.",
        bench_limit,
        qualitative,
    ]
    return Conclusion(
        intro=intro,
        criteria=sentences,
        profiles=profiles,
        limits=limits,
        robustness=robustness_sentences(inp.robustness),
    )


def inputs_from_analysis(
    result: AnalysisResult,
    cost_table: pd.DataFrame | None = None,
    cost_assumptions: str | None = None,
    criteria: tuple[str, ...] = CRITERIA,
    taxed: bool = False,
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
        benchmark_index_type=result.infos[result.benchmark].index_type,
        taxed=taxed,
        robustness=result.robustness,
        low_fit=dict(result.low_fit),
        ter_from_yahoo=[label for label in result.labels if result.infos[label].ter_from_yahoo],
    )
