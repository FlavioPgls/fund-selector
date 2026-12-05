"""Metrics checked against values computed by hand (calculation in each comment)."""

import numpy as np
import pandas as pd
import pytest

from fundselector.metrics import (
    METRIC_SPECS,
    annualized_volatility,
    cagr,
    calendar_year_returns,
    calmar_ratio,
    compute_metrics,
    downside_deviation,
    drawdown_series,
    historical_cvar,
    historical_var,
    max_drawdown_info,
    metrics_table,
    monthly_stats,
    periodic_risk_free,
    rank_groups,
    rolling_returns,
    rolling_sharpe,
    rolling_volatility,
    sharpe_ratio,
    sortino_ratio,
    total_return,
)
from tests.conftest import daily_index


def test_total_return() -> None:
    # 100 -> 121: 121 / 100 - 1 = 21%
    prices = pd.Series([100.0, 110.0, 121.0], index=daily_index(3))
    assert total_return(prices) == pytest.approx(0.21)


def test_cagr_on_exact_four_years() -> None:
    # 01/01/2020 -> 01/01/2024 = 1461 days = 4 * 365.25 -> exactly 4 years.
    # 100 -> 146.41 = 100 * 1.1^4, so CAGR = 10%.
    prices = pd.Series([100.0, 146.41], index=pd.to_datetime(["2020-01-01", "2024-01-01"]))
    assert cagr(prices) == pytest.approx(0.10, abs=1e-12)


def test_annualized_volatility() -> None:
    # returns +1%, -1%, +1%, -1%: mean 0, sample variance = 4 * 0.0001 / 3 = 0.000133333
    # std = 0.011547005; annualised: * sqrt(252) = 0.183303028
    returns = pd.Series([0.01, -0.01, 0.01, -0.01])
    assert annualized_volatility(returns, 252) == pytest.approx(0.183303028, rel=1e-8)


def test_periodic_risk_free() -> None:
    # (1 + 6.16778%)^(1/12) - 1 = 0.5% per month
    assert periodic_risk_free(1.005**12 - 1, 12) == pytest.approx(0.005)


def test_sharpe_ratio_with_and_without_rf() -> None:
    # monthly returns 2%, 0%, 1%, 3%: mean 1.5%, deviations +0.5, -1.5, -0.5, +1.5 (%)
    # sample var = (0.000025 + 0.000225 + 0.000025 + 0.000225) / 3 = 0.000166667
    # std = 0.012909944; Sharpe(rf=0) = 0.015 * 12 / (0.012909944 * sqrt 12) = 4.024922
    returns = pd.Series([0.02, 0.00, 0.01, 0.03])
    assert sharpe_ratio(returns, 0.0, 12) == pytest.approx(4.024922, rel=1e-6)
    # rf = 0.5% per month: excess mean = 1.0% -> 0.12 / 0.044721360 = 2.683282
    assert sharpe_ratio(returns, 1.005**12 - 1, 12) == pytest.approx(2.683282, rel=1e-6)


def test_sharpe_undefined_for_constant_returns() -> None:
    assert np.isnan(sharpe_ratio(pd.Series([0.01, 0.01, 0.01]), 0.0, 12))


def test_sortino_ratio() -> None:
    # returns 2%, -1%, 3%, -2%, target 0: shortfalls 0, -1%, 0, -2%
    # downside dev = sqrt((0.0001 + 0.0004) / 4) * sqrt(12) = 0.0111803 * 3.4641016 = 0.0387298
    # mean = 0.5% -> annualised 6% -> Sortino = 0.06 / 0.0387298 = 1.549193
    returns = pd.Series([0.02, -0.01, 0.03, -0.02])
    assert downside_deviation(returns, 0.0, 12) == pytest.approx(0.0387298, rel=1e-5)
    assert sortino_ratio(returns, 0.0, 12) == pytest.approx(1.549193, rel=1e-6)


def test_max_drawdown_with_recovery() -> None:
    # 100, 120 (peak, 02/01), 90 (trough, 03/01), 95, 130 (recovery, 05/01), 125
    # max DD = 90 / 120 - 1 = -25%; duration peak -> recovery = 3 days
    prices = pd.Series([100.0, 120.0, 90.0, 95.0, 130.0, 125.0], index=daily_index(6))
    info = max_drawdown_info(prices)
    assert info.max_drawdown == pytest.approx(-0.25)
    assert info.peak_date == pd.Timestamp("2024-01-02")
    assert info.trough_date == pd.Timestamp("2024-01-03")
    assert info.recovery_date == pd.Timestamp("2024-01-05")
    assert info.duration_days == 3
    assert info.recovered


def test_max_drawdown_not_recovered() -> None:
    # 100 (peak) -> 80 (trough, -20%) -> 90: never back to 100; duration to the end = 2 days
    prices = pd.Series([100.0, 80.0, 90.0], index=daily_index(3))
    info = max_drawdown_info(prices)
    assert info.max_drawdown == pytest.approx(-0.20)
    assert info.recovery_date is None
    assert not info.recovered
    assert info.duration_days == 2
    assert drawdown_series(prices).iloc[-1] == pytest.approx(-0.10)


def test_max_drawdown_monotonic_series() -> None:
    info = max_drawdown_info(pd.Series([1.0, 2.0, 3.0], index=daily_index(3)))
    assert info.max_drawdown == 0.0
    assert info.peak_date is None


def test_calmar() -> None:
    # 10% CAGR / |-25%| = 0.4
    assert calmar_ratio(0.10, -0.25) == pytest.approx(0.4)
    assert np.isnan(calmar_ratio(0.10, 0.0))


def test_historical_var_and_cvar() -> None:
    # 100 returns: -50%, -49%, ..., +49%. Quantile 5% with linear interpolation:
    # position 0.05 * 99 = 4.95 -> -46% + 0.95 * 1% = -45.05%
    # CVaR = mean of returns <= VaR = mean(-50, -49, -48, -47, -46) = -48%
    returns = pd.Series(np.round(np.arange(-0.50, 0.50, 0.01), 2))
    assert historical_var(returns) == pytest.approx(-0.4505)
    assert historical_cvar(returns) == pytest.approx(-0.48)


def test_monthly_stats() -> None:
    stats = monthly_stats(pd.Series([0.02, -0.01, 0.03, 0.0]))
    assert stats.best == pytest.approx(0.03)
    assert stats.worst == pytest.approx(-0.01)
    assert stats.pct_positive == pytest.approx(0.5)  # 2 of 4 months > 0
    assert stats.n_months == 4
    assert np.isnan(monthly_stats(pd.Series([], dtype=float)).best)


def test_calendar_year_returns_and_partial_flags() -> None:
    # 2022: 100 -> 110 = +10% (starts 03/01, complete)
    # 2023: 110 -> 121 = +10%
    # 2024: 121 -> 133.1 = +10% (ends 28/03: partial)
    prices = pd.DataFrame(
        {"A": [100.0, 110.0, 99.0, 121.0, 133.1]},
        index=pd.to_datetime(
            ["2022-01-03", "2022-12-30", "2023-06-30", "2023-12-29", "2024-03-28"]
        ),
    )
    returns, partial = calendar_year_returns(prices)
    assert list(returns.index) == [2022, 2023, 2024]
    assert returns["A"].tolist() == pytest.approx([0.10, 0.10, 0.10])
    assert partial == {2022: False, 2023: False, 2024: True}


def test_calendar_first_year_partial_when_starting_late() -> None:
    prices = pd.DataFrame({"A": [100.0, 105.0]}, index=pd.to_datetime(["2023-06-01", "2023-12-29"]))
    _, partial = calendar_year_returns(prices)
    assert partial == {2023: True}


def test_rolling_returns() -> None:
    # with 2 periods per year, a 1-year window is 2 observations:
    # 121 / 100 - 1 = 21%, 133.1 / 110 - 1 = 21%
    prices = pd.DataFrame({"A": [100.0, 110.0, 121.0, 133.1]}, index=daily_index(4))
    rolled = rolling_returns(prices, 1, periods_per_year=2)
    assert rolled["A"].tolist() == pytest.approx([0.21, 0.21])
    # 2-year window (4 observations) does not fit in 4 prices -> empty
    assert rolling_returns(prices, 2, periods_per_year=2).empty


def test_rolling_volatility_and_sharpe_shapes() -> None:
    returns = pd.DataFrame({"A": [0.01, -0.01] * 10})
    vol = rolling_volatility(returns, 4, 252)
    assert len(vol) == 17
    assert vol["A"].iloc[0] == pytest.approx(0.183303028, rel=1e-8)
    sharpe = rolling_sharpe(returns, 4, 0.0, 252)
    assert sharpe["A"].iloc[0] == pytest.approx(0.0, abs=1e-12)


def test_compute_metrics_and_table() -> None:
    prices = pd.DataFrame(
        {"A": [100.0, 102.0, 101.0, 104.0, 103.0], "B": [100.0, 99.0, 101.0, 100.0, 102.0]},
        index=pd.bdate_range("2024-01-01", periods=5),
    )
    returns = prices.pct_change().iloc[1:]
    monthly = pd.DataFrame({"A": [0.01, -0.02], "B": [0.0, 0.01]})
    table = metrics_table(prices, returns, monthly, 0.0, 252)
    assert set(table.index) == {"A", "B"}
    assert {spec.key for spec in METRIC_SPECS} == set(table.columns)
    single = compute_metrics(prices["A"], returns["A"], monthly["A"], 0.0)
    assert single["total_return"] == pytest.approx(0.03)
    assert single["max_drawdown"] == pytest.approx(101 / 102 - 1)


def test_rank_groups_handles_ties() -> None:
    values = pd.Series({"B": 0.05, "A": 0.05, "C": 0.01})
    assert rank_groups(values, higher_is_better=True) == (["A", "B"], ["C"])
    assert rank_groups(values, higher_is_better=False) == (["C"], ["A", "B"])
    assert rank_groups(pd.Series({"A": 1.0, "B": 1.0}), True) == ([], [])
    assert rank_groups(pd.Series({"A": 1.0}), True) == ([], [])
    # 0.6839 and 0.6831 both display as 0,68: tied at two decimals, distinct otherwise
    close = pd.Series({"X": 0.6839, "Y": 0.6831, "Z": 0.66})
    assert rank_groups(close, True, decimals=2) == (["X", "Y"], ["Z"])
    assert rank_groups(close, True) == (["X"], ["Z"])
