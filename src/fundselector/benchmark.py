"""Relative metrics of an instrument against a benchmark (proxy).

Formulas (``r`` = instrument returns, ``b`` = benchmark returns, aligned):

* Active return ``a = r - b`` per period.
* Tracking error = ``std(a) * sqrt(ppy)``.
* Estimated tracking difference (regression): OLS slope ``k`` of ``ln(P_i / P_b)`` on time
  in years, expressed on the same scale as the CAGR difference:
  ``(1 + CAGR_b) * (exp(k) - 1)``. It uses every observation, so it is barely affected by
  the noise of the first and last prices (e.g. different closing times).
* Asynchronous closes: when ``max(corr(r_t, b_t-1), corr(r_t-1, b_t))`` exceeds 0.15 the
  instrument and the benchmark close at different times (for instance an ETF listed in
  Milan and an index computed at the New York close). Daily active returns are then
  dominated by the timing mismatch: tracking error and information ratio are reported as
  not available and beta, alpha and R² are computed on monthly returns.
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

ASYNC_THRESHOLD = 0.15
MIN_MONTHS_FOR_REGRESSION = 6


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


def tracking_difference_regression(prices: pd.Series, bench_prices: pd.Series) -> float:
    """Annual drift of the price ratio estimated by OLS on every observation.

    Returned on the scale of :func:`tracking_difference`: ``(1 + CAGR_b) * (exp(k) - 1)``
    where ``k`` is the slope of ``ln(P_i / P_b)`` against time in years.
    """
    ratio = np.log((prices / bench_prices).to_numpy(dtype=float))
    index = pd.DatetimeIndex(prices.index)
    t = (index - index[0]).days.to_numpy(dtype=float) / 365.25
    if len(ratio) < 3 or np.allclose(t[-1], 0.0):
        return float("nan")
    slope = np.polyfit(t, ratio, 1)[0]
    return float((1.0 + cagr(bench_prices)) * np.expm1(slope))


def lagged_correlation(returns: pd.Series, bench_returns: pd.Series) -> float:
    """Highest correlation between one series and the other lagged by one period."""
    forward = returns.corr(bench_returns.shift(1))
    backward = returns.shift(1).corr(bench_returns)
    values = [v for v in (forward, backward) if pd.notna(v)]
    return float(max(values)) if values else float("nan")


def asynchronous_labels(returns: pd.DataFrame, benchmark: str, instruments: list[str]) -> list[str]:
    """Instruments whose closing times differ from the benchmark's (lag correlation > 0.15)."""
    return [
        name
        for name in instruments
        if name != benchmark
        and lagged_correlation(returns[name], returns[benchmark]) > ASYNC_THRESHOLD
    ]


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


def smoothed_relative_performance(
    prices: pd.Series, bench_prices: pd.Series, window: int
) -> pd.Series:
    """Relative performance averaged over the last ``window`` observations.

    Used when instrument and benchmark close at different times: the daily ratio then
    jumps around its trend and the moving average shows the trend itself.
    """
    return relative_performance(prices, bench_prices).rolling(window, min_periods=1).mean()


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
        "tracking_difference_reg",
        "Tracking difference stimata",
        "pct",
        True,
        "Andamento annuo del rapporto di prezzo strumento/benchmark stimato con una regressione "
        "su tutte le osservazioni: poco sensibile ai prezzi di inizio e fine periodo e allo "
        "sfasamento degli orari di chiusura.",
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


def benchmark_specs(include_estimated_td: bool) -> tuple[MetricSpec, ...]:
    """Specs to display: the estimated tracking difference only when it adds information."""
    if include_estimated_td:
        return BENCHMARK_SPECS
    return tuple(s for s in BENCHMARK_SPECS if s.key != "tracking_difference_reg")


def benchmark_table(
    prices: pd.DataFrame,
    returns: pd.DataFrame,
    monthly: pd.DataFrame,
    benchmark: str,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
    instruments: list[str] | None = None,
    asynchronous: list[str] | None = None,
) -> pd.DataFrame:
    """Relative metrics for each instrument; the benchmark itself gets NaN (n.d.).

    ``asynchronous`` lists the instruments whose closing times differ from the benchmark's
    (detected on the given returns when ``None``): their tracking error and information
    ratio are not available and their regression uses monthly returns.
    """
    names = instruments or [c for c in prices.columns if c != benchmark]
    if asynchronous is None:
        asynchronous = asynchronous_labels(returns, benchmark, names)
    rows: dict[str, dict[str, float]] = {}
    keys = [spec.key for spec in BENCHMARK_SPECS]
    nan = float("nan")
    for name in names:
        if name == benchmark:
            rows[name] = {key: nan for key in keys}
            continue
        up, down = capture_ratios(monthly[name], monthly[benchmark])
        row = {
            "tracking_difference": tracking_difference(prices[name], prices[benchmark]),
            "tracking_difference_reg": tracking_difference_regression(
                prices[name], prices[benchmark]
            ),
            "up_capture": up,
            "down_capture": down,
        }
        if name in asynchronous:
            enough = len(monthly) >= MIN_MONTHS_FOR_REGRESSION
            reg = (
                regression_stats(monthly[name], monthly[benchmark], rf_annual, 12)
                if enough
                else RegressionStats(nan, nan, nan)
            )
            row |= {"tracking_error": nan, "information_ratio": nan}
        else:
            reg = regression_stats(returns[name], returns[benchmark], rf_annual, periods_per_year)
            row |= {
                "tracking_error": tracking_error(
                    returns[name], returns[benchmark], periods_per_year
                ),
                "information_ratio": information_ratio(
                    returns[name], returns[benchmark], periods_per_year
                ),
            }
        row |= {"beta": reg.beta, "alpha": reg.alpha_annual, "r_squared": reg.r_squared}
        rows[name] = row
    return pd.DataFrame.from_dict(rows, orient="index", columns=keys)
