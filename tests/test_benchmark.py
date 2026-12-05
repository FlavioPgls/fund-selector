"""Benchmark-relative metrics on constructed series (hand calculations in comments)."""

import numpy as np
import pandas as pd
import pytest

from fundselector.benchmark import (
    active_returns,
    benchmark_table,
    capture_ratios,
    information_ratio,
    regression_stats,
    relative_performance,
    rolling_tracking_difference,
    rolling_tracking_error,
    tracking_difference,
    tracking_error,
)
from tests.conftest import daily_index

BENCH = pd.Series([0.010, -0.020, 0.015, 0.005, -0.010, 0.020, -0.005, 0.012])


def test_identical_series_have_zero_te_unit_beta_zero_alpha() -> None:
    assert tracking_error(BENCH, BENCH) == pytest.approx(0.0)
    reg = regression_stats(BENCH, BENCH, 0.02)
    assert reg.beta == pytest.approx(1.0)
    assert reg.alpha_annual == pytest.approx(0.0, abs=1e-12)
    assert reg.r_squared == pytest.approx(1.0)
    assert np.isnan(information_ratio(BENCH, BENCH))  # TE = 0 -> undefined


def test_tracking_error_known_value() -> None:
    # active returns alternate +0.1% / -0.1%: mean 0, sample variance 4e-6 / 3
    # std = 0.00115470; TE = 0.00115470 * sqrt(252) = 0.0183303
    bench = pd.Series([0.01, 0.02, -0.01, 0.00])
    fund = bench + pd.Series([0.001, -0.001, 0.001, -0.001])
    assert active_returns(fund, bench).tolist() == pytest.approx([0.001, -0.001, 0.001, -0.001])
    assert tracking_error(fund, bench, 252) == pytest.approx(0.0183303, rel=1e-5)


def test_constant_gap_gives_zero_tracking_error() -> None:
    # a constant daily gap has zero dispersion: TE = 0 even though returns differ
    assert tracking_error(BENCH + 0.0001, BENCH) == pytest.approx(0.0, abs=1e-12)


def test_tracking_difference_known_value() -> None:
    # 4 years (1461 days): fund 100 -> 146.41 (CAGR 10%), benchmark 100 -> 136.048896
    # (1.08^4, CAGR 8%) -> TD = +2.0%
    idx = pd.to_datetime(["2020-01-01", "2024-01-01"])
    fund = pd.Series([100.0, 146.41], index=idx)
    bench = pd.Series([100.0, 100 * 1.08**4], index=idx)
    assert tracking_difference(fund, bench) == pytest.approx(0.02, abs=1e-12)


def test_beta_of_scaled_series() -> None:
    # fund = 2 x benchmark with rf = 0 -> beta 2, alpha 0, R² 1
    reg = regression_stats(2 * BENCH, BENCH, 0.0)
    assert reg.beta == pytest.approx(2.0)
    assert reg.alpha_annual == pytest.approx(0.0, abs=1e-12)
    assert reg.r_squared == pytest.approx(1.0)


def test_alpha_of_shifted_series() -> None:
    # fund = benchmark + 0.01% per day, rf = 0 -> beta 1, alpha = 0.0001 * 252 = 2.52%
    reg = regression_stats(BENCH + 0.0001, BENCH, 0.0, 252)
    assert reg.beta == pytest.approx(1.0)
    assert reg.alpha_annual == pytest.approx(0.0252)


def test_information_ratio_known_value() -> None:
    # active = 0.2%, 0, 0.2%, 0: mean 0.1% -> 0.252 annualised; TE = 0.0183303 (see above)
    # IR = 0.252 / 0.0183303 = 13.7477
    bench = pd.Series([0.01, 0.02, -0.01, 0.00])
    fund = bench + pd.Series([0.002, 0.0, 0.002, 0.0])
    assert information_ratio(fund, bench, 252) == pytest.approx(13.7477, rel=1e-4)


def test_capture_ratios() -> None:
    # benchmark months: +2% (up), -1% (down); fund +1% and -0.5% -> 50% up, 50% down
    bench = pd.Series([0.02, -0.01])
    fund = pd.Series([0.01, -0.005])
    up, down = capture_ratios(fund, bench)
    assert up == pytest.approx(0.5)
    assert down == pytest.approx(0.5)


def test_capture_ratios_geometric_mean() -> None:
    # up months bench +2%, +4% -> geo mean sqrt(1.02*1.04) - 1 = 0.0299515
    # fund +1%, +2% -> sqrt(1.01*1.02) - 1 = 0.0149876 -> up capture 0.500397
    bench = pd.Series([0.02, -0.01, 0.04])
    fund = pd.Series([0.01, -0.01, 0.02])
    up, down = capture_ratios(fund, bench)
    assert up == pytest.approx(0.500397, rel=1e-5)
    assert down == pytest.approx(1.0)


def test_identical_series_capture_is_one() -> None:
    up, down = capture_ratios(BENCH, BENCH)
    assert up == pytest.approx(1.0)
    assert down == pytest.approx(1.0)


def test_relative_and_rolling_series() -> None:
    fund = pd.Series([100.0, 110.0, 121.0], index=daily_index(3))
    bench = pd.Series([100.0, 100.0, 110.0], index=daily_index(3))
    rel = relative_performance(fund, bench)
    assert rel.tolist() == pytest.approx([100.0, 110.0, 110.0])
    # window 2: fund 21%, benchmark 10% -> +11%
    assert rolling_tracking_difference(fund, bench, window=2).tolist() == pytest.approx([0.11])
    te = rolling_tracking_error(fund.pct_change().iloc[1:], bench.pct_change().iloc[1:], 2, 252)
    assert len(te) == 1


def test_benchmark_table_marks_benchmark_as_not_applicable() -> None:
    idx = pd.bdate_range("2024-01-01", periods=9)
    bench_prices = (1 + pd.concat([pd.Series([0.0]), BENCH])).cumprod().to_numpy() * 100
    prices = pd.DataFrame({"A": bench_prices * 1.0, "B": bench_prices}, index=idx)
    prices["A"] = prices["A"] * np.linspace(1.0, 1.01, 9)
    returns = prices.pct_change().iloc[1:]
    monthly = pd.DataFrame({"A": [0.02, -0.01], "B": [0.01, -0.02]})
    table = benchmark_table(prices, returns, monthly, "B", 0.0, 252, instruments=["A", "B"])
    assert table.loc["B"].isna().all()
    assert table.loc["A", "beta"] == pytest.approx(1.0, abs=0.05)
    assert table.loc["A", "tracking_difference"] > 0
