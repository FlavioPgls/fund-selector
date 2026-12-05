"""Illustrative weighted scorecard (an exercise, not a recommendation).

Each criterion is normalised to a 0-1 score across the compared instruments, either
with min-max scaling or with ranks; the total is the weighted average of the available
criterion scores, times 100. When a criterion is not available for an instrument
(e.g. the tracking error of the benchmark itself, or the TER of a CSV fund), the
weights of that instrument are re-normalised over the remaining criteria.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SCORE_CRITERIA: dict[str, tuple[str, bool]] = {
    # criterion: (column, higher_is_better)
    "Rendimento": ("cagr", True),
    "Rischio": ("volatility", False),
    "Sharpe": ("sharpe", True),
    "Drawdown": ("max_drawdown", True),
    "Tracking error": ("tracking_error", False),
    "Costi": ("ter", False),
}

METHOD_MINMAX = "Min-max"
METHOD_RANK = "Ranking"


def criterion_values(
    metrics: pd.DataFrame, bench: pd.DataFrame, ters: dict[str, float | None], labels: list[str]
) -> pd.DataFrame:
    """Raw values of every criterion (rows = instruments, columns = criteria)."""
    data = {
        "Rendimento": metrics.loc[labels, "cagr"],
        "Rischio": metrics.loc[labels, "volatility"],
        "Sharpe": metrics.loc[labels, "sharpe"],
        "Drawdown": metrics.loc[labels, "max_drawdown"],
        "Tracking error": bench.reindex(labels)["tracking_error"],
        "Costi": pd.Series({lab: ters.get(lab) for lab in labels}, dtype="float64"),
    }
    return pd.DataFrame(data, index=labels).astype(float)


def normalise(values: pd.Series, higher_is_better: bool, method: str = METHOD_MINMAX) -> pd.Series:
    """Map values to [0, 1], 1 being the best. Missing values stay NaN; ties share scores."""
    clean = values.dropna()
    out = pd.Series(np.nan, index=values.index, dtype=float)
    if clean.empty:
        return out
    if clean.nunique() == 1:
        out[clean.index] = 1.0
        return out
    if method == METHOD_RANK:
        ranks = clean.rank(ascending=not higher_is_better, method="average")  # 1 = best
        out[clean.index] = (len(clean) - ranks) / (len(clean) - 1)
        return out
    span = clean.max() - clean.min()
    scaled = (clean - clean.min()) / span
    out[clean.index] = scaled if higher_is_better else 1.0 - scaled
    return out


def score(
    values: pd.DataFrame, weights: dict[str, float], method: str = METHOD_MINMAX
) -> tuple[pd.DataFrame, pd.Series]:
    """Criterion scores (0-1) and total score (0-100) per instrument."""
    scores = pd.DataFrame(
        {c: normalise(values[c], SCORE_CRITERIA[c][1], method) for c in values.columns},
        index=values.index,
    )
    w = pd.Series(weights, dtype=float).reindex(scores.columns).fillna(0.0)
    available = scores.notna().astype(float) * w
    denominator = available.sum(axis=1).replace(0.0, np.nan)
    total = (scores.fillna(0.0) * w).sum(axis=1) / denominator * 100.0
    return scores, total


def ranking(total: pd.Series) -> pd.Series:
    """Position of each instrument (1 = highest score); equal scores share the same position."""
    return total.round(9).rank(ascending=False, method="min").astype(int)


def scenario_rankings(
    values: pd.DataFrame, weights: dict[str, float], method: str = METHOD_MINMAX
) -> pd.DataFrame:
    """Rankings under the chosen weights, equal weights and each criterion alone."""
    scenarios: dict[str, dict[str, float]] = {
        "Pesi scelti": weights,
        "Pesi uguali": dict.fromkeys(values.columns, 1.0),
    }
    for criterion in values.columns:
        name = criterion if criterion in ("Sharpe",) else criterion.lower()
        scenarios[f"Solo {name}"] = {c: float(c == criterion) for c in values.columns}
    result = {}
    for name, w in scenarios.items():
        _, total = score(values, w, method)
        result[name] = ranking(total.fillna(-1.0))
    return pd.DataFrame(result)


def first_place_frequency(
    values: pd.DataFrame, method: str = METHOD_MINMAX, draws: int = 2000, seed: int = 42
) -> pd.Series:
    """Share of random weight vectors (uniform on the simplex) for which each instrument ranks first.

    A simple robustness check: an instrument that ranks first for most weightings is less
    dependent on the specific weights chosen. Deterministic thanks to the fixed seed.
    """
    rng = np.random.default_rng(seed)
    criteria = list(values.columns)
    wins = pd.Series(0.0, index=values.index)
    for w in rng.dirichlet(np.ones(len(criteria)), size=draws):
        _, total = score(values, dict(zip(criteria, w, strict=True)), method)
        rounded = total.fillna(-1.0).round(9)
        leaders = rounded[rounded == rounded.max()].index
        wins[leaders] += 1.0 / len(leaders)  # a shared first place is split evenly
    return wins / draws
