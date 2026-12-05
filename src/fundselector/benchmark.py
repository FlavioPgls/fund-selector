"""Relative metrics of an instrument against a benchmark (proxy).

Formulas (``r`` = instrument returns, ``b`` = benchmark returns, aligned):

* Active return ``a = r - b`` per period.
* Tracking error = ``std(a) * sqrt(ppy)``.
* Tracking difference = ``CAGR(instrument) - CAGR(benchmark)`` (annualised, compound).
* Beta, Jensen's alpha, R²: OLS regression of ``r - rf`` on ``b - rf`` per period;
  alpha is annualised linearly (``intercept * ppy``).
* Information ratio = ``mean(a) * ppy / tracking error``.
* Up/down capture (monthly): ratio of the geometric mean monthly return of the
  instrument to that of the benchmark, over months in which the benchmark rose
  (up) or fell (down).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from fundselector.config import TRADING_DAYS_PER_YEAR
from fundselector.metrics import MetricSpec, cagr, periodic_risk_free


def active_returns(returns: pd.Series, bench_returns: pd.Series) -> pd.Series:
    """Per-period difference between instrument and benchmark returns."""
    return returns - bench_returns


def tracking_error(
    returns: pd.Series, bench_returns: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Annualised standard deviation of active returns."""
    active = active_returns(returns, bench_returns)
    if len(active) < 2:
        return float("nan")
    return float(active.std(ddof=1) * np.sqrt(periods_per_year))


def tracking_difference(prices: pd.Series, bench_prices: pd.Series) -> float:
    """Difference of annualised compound returns (instrument minus benchmark)."""
    return float(cagr(prices) - cagr(bench_prices))


@dataclass(frozen=True)
class RegressionStats:
    beta: float
    alpha_annual: float
    r_squared: float


def regression_stats(
    returns: pd.Series,
    bench_returns: pd.Series,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> RegressionStats:
    """CAPM-style OLS of excess returns: beta, annualised Jensen's alpha and R²."""
    rf = periodic_risk_free(rf_annual, periods_per_year)
    y = (returns - rf).to_numpy(dtype=float)
    x = (bench_returns - rf).to_numpy(dtype=float)
    if len(x) < 3 or np.allclose(np.var(x), 0.0):
        return RegressionStats(float("nan"), float("nan"), float("nan"))
    fit = stats.linregress(x, y)
    return RegressionStats(
        beta=float(fit.slope),
        alpha_annual=float(fit.intercept * periods_per_year),
        r_squared=float(fit.rvalue**2),
    )


def information_ratio(
    returns: pd.Series, bench_returns: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Annualised mean active return divided by the tracking error."""
    te = tracking_error(returns, bench_returns, periods_per_year)
    if te == 0 or np.isnan(te):
        return float("nan")
    mean_active = active_returns(returns, bench_returns).mean() * periods_per_year
    return float(mean_active / te)


def _geometric_mean(returns: pd.Series) -> float:
    return float(np.prod(1.0 + returns.to_numpy()) ** (1.0 / len(returns)) - 1.0)


def capture_ratios(monthly: pd.Series, bench_monthly: pd.Series) -> tuple[float, float]:
    """Up- and down-market capture ratios (1.0 = 100%) on monthly returns."""
    up = bench_monthly > 0
    down = bench_monthly < 0
    up_capture = float("nan")
    down_capture = float("nan")
    if up.any():
        denominator = _geometric_mean(bench_monthly[up])
        if denominator != 0:
            up_capture = _geometric_mean(monthly[up]) / denominator
    if down.any():
        denominator = _geometric_mean(bench_monthly[down])
        if denominator != 0:
            down_capture = _geometric_mean(monthly[down]) / denominator
    return up_capture, down_capture


def relative_performance(prices: pd.Series, bench_prices: pd.Series) -> pd.Series:
    """Cumulative relative performance (instrument / benchmark), rebased to 100."""
    return (prices / prices.iloc[0]) / (bench_prices / bench_prices.iloc[0]) * 100.0


def rolling_tracking_difference(
    prices: pd.Series, bench_prices: pd.Series, window: int = TRADING_DAYS_PER_YEAR
) -> pd.Series:
    """Rolling 12-month return difference (instrument minus benchmark)."""
    r_i = prices / prices.shift(window) - 1.0
    r_b = bench_prices / bench_prices.shift(window) - 1.0
    return (r_i - r_b).dropna()


def rolling_tracking_error(
    returns: pd.Series,
    bench_returns: pd.Series,
    window: int = TRADING_DAYS_PER_YEAR,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.Series:
    """Rolling annualised tracking error over ``window`` observations."""
    active = active_returns(returns, bench_returns)
    return (active.rolling(window).std(ddof=1) * np.sqrt(periods_per_year)).dropna()


BENCHMARK_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec(
        "tracking_difference",
        "Tracking difference (annua)",
        "pct",
        True,
        "Differenza tra il rendimento annualizzato dello strumento e quello del benchmark.",
    ),
    MetricSpec(
        "tracking_error",
        "Tracking error (annuo)",
        "pct",
        False,
        "Variabilità dello scarto di rendimento rispetto al benchmark.",
    ),
    MetricSpec(
        "beta",
        "Beta",
        "ratio",
        None,
        "Sensibilità ai movimenti del benchmark (1 = stessa ampiezza).",
    ),
    MetricSpec(
        "alpha",
        "Alpha di Jensen (annuo)",
        "pct",
        True,
        "Rendimento non spiegato dal benchmark, al netto del tasso privo di rischio.",
    ),
    MetricSpec(
        "r_squared",
        "R²",
        "ratio",
        None,
        "Quota della variabilità spiegata dal benchmark (da 0 a 1).",
    ),
    MetricSpec(
        "information_ratio",
        "Information ratio",
        "ratio",
        True,
        "Rendimento attivo annualizzato per unità di tracking error.",
    ),
    MetricSpec(
        "up_capture",
        "Up capture",
        "pct",
        True,
        "Quota dei rialzi mensili del benchmark catturata dallo strumento.",
    ),
    MetricSpec(
        "down_capture",
        "Down capture",
        "pct",
        False,
        "Quota dei ribassi mensili del benchmark subita dallo strumento.",
    ),
)


def benchmark_table(
    prices: pd.DataFrame,
    returns: pd.DataFrame,
    monthly: pd.DataFrame,
    benchmark: str,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
    instruments: list[str] | None = None,
) -> pd.DataFrame:
    """Relative metrics for each instrument; the benchmark itself gets NaN (n.d.)."""
    names = instruments or [c for c in prices.columns if c != benchmark]
    rows: dict[str, dict[str, float]] = {}
    keys = [spec.key for spec in BENCHMARK_SPECS]
    for name in names:
        if name == benchmark:
            rows[name] = {key: float("nan") for key in keys}
            continue
        reg = regression_stats(returns[name], returns[benchmark], rf_annual, periods_per_year)
        up, down = capture_ratios(monthly[name], monthly[benchmark])
        rows[name] = {
            "tracking_difference": tracking_difference(prices[name], prices[benchmark]),
            "tracking_error": tracking_error(returns[name], returns[benchmark], periods_per_year),
            "beta": reg.beta,
            "alpha": reg.alpha_annual,
            "r_squared": reg.r_squared,
            "information_ratio": information_ratio(
                returns[name], returns[benchmark], periods_per_year
            ),
            "up_capture": up,
            "down_capture": down,
        }
    return pd.DataFrame.from_dict(rows, orient="index", columns=keys)
