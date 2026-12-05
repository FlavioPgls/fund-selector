"""Robustness of the ranking across windows, calendar years and rolling 3-year windows."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from fundselector.conclusion import robustness_sentences
from fundselector.robustness import FULL_WINDOW, analyse_robustness


def growth_frame(rates: dict[str, list[tuple[str, float]]], start: str, end: str) -> pd.DataFrame:
    """Business-day prices growing at piecewise constant annual rates on calendar time."""
    index = pd.bdate_range(start, end)
    gaps = np.diff(index.values).astype("timedelta64[D]").astype(float) / 365.25
    frame = {}
    for label, pieces in rates.items():
        rate = np.zeros(len(index))
        for since, value in pieces:
            rate[index >= pd.Timestamp(since)] = value
        factors = np.concatenate([[1.0], (1 + rate[1:]) ** gaps])
        frame[label] = 100 * np.cumprod(factors)
    return pd.DataFrame(frame, index=index)


def test_dominant_instrument_leads_everywhere() -> None:
    prices = growth_frame(
        {"A": [("2014-01-01", 0.08)], "B": [("2014-01-01", 0.05)]}, "2014-01-01", "2025-12-31"
    )
    rob = analyse_robustness(prices, ["A", "B"], 0.0, 252)
    assert rob is not None
    assert list(rob.window_cagr.index) == ["1 anno", "3 anni", "5 anni", "10 anni", FULL_WINDOW]
    assert rob.window_cagr.loc["5 anni", "A"] == pytest.approx(0.08, abs=1e-6)
    assert rob.stable_return_leader == ["A"]
    assert rob.calendar_years == list(range(2014, 2026))  # 2014 starts on 01/01: complete
    assert rob.calendar_wins is not None and rob.calendar_wins["A"] == pytest.approx(12)
    assert rob.rolling_share is not None and rob.rolling_share["A"] == pytest.approx(1.0)
    # 144 month-ends, 36-month windows: 144 - 36 = 108 windows
    assert rob.rolling_windows == 108
    text = " ".join(robustness_sentences(rob))
    assert "non dipende dalla durata del periodo" in text
    assert "B non è mai stato in testa" in text
    assert "cautela" not in text


def test_leader_changes_with_the_period() -> None:
    prices = growth_frame(
        {
            "A": [("2016-01-01", 0.12), ("2022-01-01", 0.02)],
            "B": [("2016-01-01", 0.04), ("2022-01-01", 0.09)],
        },
        "2016-01-01",
        "2025-12-31",
    )
    rob = analyse_robustness(prices, ["A", "B"], 0.0, 252)
    assert rob is not None
    assert rob.leaders_return["1 anno"] == ["B"]
    # 10 years cover the whole history: no separate "Massimo comune" window
    assert list(rob.window_cagr.index)[-1] == "10 anni"
    assert rob.leaders_return["10 anni"] == ["A"]
    assert rob.stable_return_leader is None
    assert rob.calendar_wins is not None
    assert rob.calendar_wins["A"] == pytest.approx(6) and rob.calendar_wins["B"] == pytest.approx(4)
    sentences = robustness_sentences(rob)
    assert any("cambia con la durata del periodo" in s for s in sentences)
    assert "cautela" in sentences[-1]


def test_identical_series_have_no_leader() -> None:
    prices = growth_frame(
        {"A": [("2019-01-01", 0.06)], "B": [("2019-01-01", 0.06)]}, "2019-01-01", "2025-12-31"
    )
    rob = analyse_robustness(prices, ["A", "B"], 0.0, 252)
    assert rob is not None
    assert all(not v for v in rob.leaders_return.values())
    assert rob.calendar_wins is not None and rob.calendar_wins.sum() == 0
    text = " ".join(robustness_sentences(rob))
    assert "pari merito" in text and "uguali al decimo di punto" in text


def test_short_history_has_a_single_window() -> None:
    prices = growth_frame(
        {"A": [("2025-01-01", 0.06)], "B": [("2025-01-01", 0.03)]}, "2025-01-01", "2025-09-30"
    )
    rob = analyse_robustness(prices, ["A", "B"], 0.0, 252)
    assert rob is not None and list(rob.window_cagr.index) == [FULL_WINDOW]
    assert rob.rolling_share is None
    assert analyse_robustness(prices, ["A"], 0.0, 252) is None
