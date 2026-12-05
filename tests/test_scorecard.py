"""Scorecard: normalisation, weighting, missing criteria, ties and sensitivity (hand-computed)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fundselector.scorecard import (
    METHOD_MINMAX,
    METHOD_RANK,
    criterion_values,
    first_place_frequency,
    normalise,
    ranking,
    scenario_rankings,
    score,
)


def values_frame(**columns: list[float]) -> pd.DataFrame:
    return pd.DataFrame(columns, index=["A", "B", "C"], dtype=float)


def test_minmax_higher_and_lower_is_better() -> None:
    returns = pd.Series([0.10, 0.05, 0.00], index=["A", "B", "C"])
    assert normalise(returns, higher_is_better=True).tolist() == pytest.approx([1.0, 0.5, 0.0])
    risk = pd.Series([0.20, 0.10, 0.15], index=["A", "B", "C"])
    assert normalise(risk, higher_is_better=False).tolist() == pytest.approx([0.0, 1.0, 0.5])


def test_rank_method_ignores_distances() -> None:
    returns = pd.Series([0.10, 0.09, 0.00], index=["A", "B", "C"])
    assert normalise(returns, True, METHOD_MINMAX).tolist() == pytest.approx([1.0, 0.9, 0.0])
    assert normalise(returns, True, METHOD_RANK).tolist() == pytest.approx([1.0, 0.5, 0.0])


def test_normalise_equal_values_and_missing() -> None:
    same = pd.Series([0.14, 0.14, np.nan], index=["A", "B", "C"])
    out = normalise(same, higher_is_better=False)
    assert out["A"] == out["B"] == 1.0 and np.isnan(out["C"])
    assert normalise(pd.Series([np.nan, np.nan]), True).isna().all()


def test_weighted_total_by_hand() -> None:
    values = values_frame(Rendimento=[0.10, 0.05, 0.00], Rischio=[0.20, 0.10, 0.15])
    scores, total = score(values, {"Rendimento": 50, "Rischio": 50})
    # A: (1*50 + 0*50)/100 = 50; B: (0.5*50 + 1*50)/100 = 75; C: (0 + 0.5*50)/100 = 25
    assert total.tolist() == pytest.approx([50.0, 75.0, 25.0])
    assert scores.loc["B", "Rischio"] == pytest.approx(1.0)
    assert ranking(total).to_dict() == {"A": 2, "B": 1, "C": 3}


def test_missing_criterion_reweights_available_ones() -> None:
    values = values_frame(Rendimento=[0.10, 0.05, 0.00], **{"Tracking error": [np.nan, 0.01, 0.02]})
    _, total = score(values, {"Rendimento": 50, "Tracking error": 50})
    # A has no tracking error (it is the benchmark): its score is its return score alone
    assert total["A"] == pytest.approx(100.0)
    assert total["B"] == pytest.approx((0.5 * 50 + 1.0 * 50) / 100 * 100)


def test_zero_weights_give_no_score() -> None:
    values = values_frame(Rendimento=[0.10, 0.05, 0.00])
    _, total = score(values, {"Rendimento": 0})
    assert total.isna().all()


def test_ranking_shares_positions_on_ties() -> None:
    total = pd.Series([50.0, 50.0, 25.0], index=["A", "B", "C"])
    assert ranking(total).to_dict() == {"A": 1, "B": 1, "C": 3}


def test_scenarios_include_single_criteria() -> None:
    values = values_frame(
        Rendimento=[0.10, 0.05, 0.00], Rischio=[0.20, 0.10, 0.15], Sharpe=[0.5, 0.6, 0.0]
    )
    table = scenario_rankings(values, {"Rendimento": 100, "Rischio": 0, "Sharpe": 0})
    assert list(table.columns) == [
        "Pesi scelti",
        "Pesi uguali",
        "Solo rendimento",
        "Solo rischio",
        "Solo Sharpe",
    ]
    assert table["Solo rendimento"].to_dict() == {"A": 1, "B": 2, "C": 3}
    assert table["Solo rischio"].to_dict() == {"B": 1, "C": 2, "A": 3}


def test_first_place_frequency_dominant_and_tied() -> None:
    dominant = values_frame(Rendimento=[0.10, 0.05, 0.00], Rischio=[0.10, 0.15, 0.20])
    wins = first_place_frequency(dominant, draws=200)
    assert wins["A"] == pytest.approx(1.0) and wins.sum() == pytest.approx(1.0)
    twins = values_frame(Rendimento=[0.10, 0.10, 0.00], Rischio=[0.10, 0.10, 0.20])
    shared = first_place_frequency(twins, draws=200)
    assert shared["A"] == pytest.approx(0.5) and shared["B"] == pytest.approx(0.5)


def test_first_place_frequency_is_deterministic() -> None:
    values = values_frame(Rendimento=[0.10, 0.08, 0.00], Rischio=[0.20, 0.10, 0.15])
    assert first_place_frequency(values).equals(first_place_frequency(values))


def test_criterion_values_collects_every_source() -> None:
    labels = ["A", "B"]
    metrics = pd.DataFrame(
        {
            "cagr": [0.1, 0.2],
            "volatility": [0.15, 0.2],
            "sharpe": [0.5, 0.8],
            "max_drawdown": [-0.2, -0.3],
        },
        index=labels,
    )
    bench = pd.DataFrame({"tracking_error": [np.nan, 0.01]}, index=labels)
    values = criterion_values(metrics, bench, {"A": 0.002, "B": None}, labels)
    assert values.loc["B", "Tracking error"] == pytest.approx(0.01)
    assert np.isnan(values.loc["A", "Tracking error"]) and np.isnan(values.loc["B", "Costi"])
    assert values.loc["A", "Costi"] == pytest.approx(0.002)
