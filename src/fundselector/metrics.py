"""Return and risk metrics on total-return price series.

Conventions (documented in the Methodology page):

* Returns are simple returns between consecutive observations of the aligned series.
* Annualisation uses ``periods_per_year`` (252 for daily data): volatility scales with
  the square root of time, mean returns linearly.
* CAGR uses calendar time: ``(P_end / P_start) ** (365.25 / days) - 1``.
* Sharpe and Sortino use the arithmetic mean of excess returns over the per-period
  risk-free rate ``(1 + rf) ** (1 / periods_per_year) - 1``.
* Historical VaR/CVaR are reported as (negative) returns at the 95% level.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from fundselector.config import TRADING_DAYS_PER_YEAR, VAR_CONFIDENCE


# ---------------------------------------------------------------------------
# Return measures
# ---------------------------------------------------------------------------
def total_return(prices: pd.Series) -> float:
    """Cumulative return over the whole series."""
    return float(prices.iloc[-1] / prices.iloc[0] - 1.0)


def years_between(start: pd.Timestamp, end: pd.Timestamp) -> float:
    """Calendar years between two dates (days / 365.25)."""
    return (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25


def cagr(prices: pd.Series) -> float:
    """Compound annual growth rate based on calendar time."""
    years = years_between(prices.index[0], prices.index[-1])
    if years <= 0:
        return float("nan")
    return float((prices.iloc[-1] / prices.iloc[0]) ** (1.0 / years) - 1.0)


def periodic_risk_free(rf_annual: float, periods_per_year: int = TRADING_DAYS_PER_YEAR) -> float:
    """Convert an annual rate into the equivalent compound rate per period."""
    return float((1.0 + rf_annual) ** (1.0 / periods_per_year) - 1.0)


# ---------------------------------------------------------------------------
# Risk measures
# ---------------------------------------------------------------------------
def annualized_volatility(
    returns: pd.Series, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Sample standard deviation of returns times sqrt(periods per year)."""
    if len(returns) < 2:
        return float("nan")
    return float(returns.std(ddof=1) * np.sqrt(periods_per_year))


def sharpe_ratio(
    returns: pd.Series, rf_annual: float, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Annualised mean excess return divided by annualised volatility of excess returns."""
    if len(returns) < 2:
        return float("nan")
    excess = returns - periodic_risk_free(rf_annual, periods_per_year)
    std = excess.std(ddof=1)
    if std == 0 or np.isnan(std):
        return float("nan")
    return float(excess.mean() * periods_per_year / (std * np.sqrt(periods_per_year)))


def downside_deviation(
    returns: pd.Series, target: float = 0.0, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Annualised downside deviation: sqrt(mean(min(r - target, 0)^2)) * sqrt(ppy)."""
    if len(returns) == 0:
        return float("nan")
    shortfall = np.minimum(returns.to_numpy() - target, 0.0)
    return float(np.sqrt(np.mean(shortfall**2)) * np.sqrt(periods_per_year))


def sortino_ratio(
    returns: pd.Series, rf_annual: float, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> float:
    """Annualised mean excess return over the downside deviation below the risk-free rate."""
    if len(returns) < 2:
        return float("nan")
    rf = periodic_risk_free(rf_annual, periods_per_year)
    dd = downside_deviation(returns, rf, periods_per_year)
    if dd == 0 or np.isnan(dd):
        return float("nan")
    return float((returns - rf).mean() * periods_per_year / dd)


def historical_var(returns: pd.Series, confidence: float = VAR_CONFIDENCE) -> float:
    """Historical Value at Risk: the (1 - confidence) quantile of returns (a negative number).

    Uses linear interpolation between order statistics (``numpy.quantile`` default).
    """
    if len(returns) == 0:
        return float("nan")
    return float(np.quantile(returns.to_numpy(), 1.0 - confidence))


def historical_cvar(returns: pd.Series, confidence: float = VAR_CONFIDENCE) -> float:
    """Historical Expected Shortfall: mean of the returns at or below the VaR."""
    if len(returns) == 0:
        return float("nan")
    var = historical_var(returns, confidence)
    tail = returns[returns <= var]
    return float(tail.mean()) if len(tail) else var


# ---------------------------------------------------------------------------
# Drawdown
# ---------------------------------------------------------------------------
def drawdown_series(prices: pd.Series) -> pd.Series:
    """Percentage distance from the running maximum (0 at new highs, negative below)."""
    return prices / prices.cummax() - 1.0


@dataclass(frozen=True)
class DrawdownInfo:
    """Maximum drawdown with its dates.

    ``duration_days`` runs from peak to recovery (calendar days) or, when the drawdown
    is not recovered yet, from peak to the end of the series.
    """

    max_drawdown: float
    peak_date: pd.Timestamp | None
    trough_date: pd.Timestamp | None
    recovery_date: pd.Timestamp | None
    duration_days: int | None

    @property
    def recovered(self) -> bool:
        return self.recovery_date is not None


def max_drawdown_info(prices: pd.Series) -> DrawdownInfo:
    """Deepest peak-to-trough decline, with peak, trough and recovery dates."""
    dd = drawdown_series(prices)
    max_dd = float(dd.min())
    if max_dd >= 0:
        return DrawdownInfo(0.0, None, None, None, None)
    trough = dd.idxmin()
    peak = prices.loc[:trough].idxmax()
    after = prices.loc[trough:]
    recovered = after[after >= prices.loc[peak]]
    recovery = recovered.index[0] if len(recovered) else None
    end = recovery if recovery is not None else prices.index[-1]
    return DrawdownInfo(
        max_drawdown=max_dd,
        peak_date=pd.Timestamp(peak),
        trough_date=pd.Timestamp(trough),
        recovery_date=pd.Timestamp(recovery) if recovery is not None else None,
        duration_days=int((pd.Timestamp(end) - pd.Timestamp(peak)).days),
    )


def calmar_ratio(cagr_value: float, max_drawdown: float) -> float:
    """CAGR divided by the absolute maximum drawdown over the same period."""
    if max_drawdown == 0 or np.isnan(max_drawdown):
        return float("nan")
    return float(cagr_value / abs(max_drawdown))


# ---------------------------------------------------------------------------
# Monthly, calendar and rolling views
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MonthlyStats:
    best: float
    worst: float
    pct_positive: float
    n_months: int


def monthly_stats(monthly: pd.Series) -> MonthlyStats:
    """Best and worst month, share of positive months."""
    clean = monthly.dropna()
    if clean.empty:
        return MonthlyStats(float("nan"), float("nan"), float("nan"), 0)
    return MonthlyStats(
        best=float(clean.max()),
        worst=float(clean.min()),
        pct_positive=float((clean > 0).mean()),
        n_months=len(clean),
    )


def calendar_year_returns(prices: pd.DataFrame) -> tuple[pd.DataFrame, dict[int, bool]]:
    """Return per calendar year and a ``{year: is_partial}`` map.

    The return of a year is computed from the last price of the previous year (or the
    first available price) to the last price of the year. The first year is partial
    when data starts after 5 January; the last year when data ends before 27 December.
    """
    frame = prices if isinstance(prices, pd.DataFrame) else prices.to_frame()
    year_end = frame.groupby(frame.index.year).last()
    first = frame.iloc[[0]].copy()
    first.index = [int(year_end.index[0]) - 1]
    base = pd.concat([first, year_end])
    returns = (base / base.shift(1) - 1.0).iloc[1:]
    returns.index = returns.index.astype(int)
    start, end = frame.index[0], frame.index[-1]
    partial: dict[int, bool] = {}
    for year in returns.index:
        is_first = year == start.year and (start.month, start.day) > (1, 5)
        is_last = year == end.year and (end.month, end.day) < (12, 27)
        partial[int(year)] = bool(is_first or is_last)
    return returns, partial


def rolling_returns(
    prices: pd.DataFrame, years: int, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> pd.DataFrame:
    """Rolling returns over ``years`` (annualised when ``years > 1``)."""
    window = years * periods_per_year
    if len(prices) <= window:
        return prices.iloc[0:0]
    ratio = prices / prices.shift(window)
    out = ratio ** (1.0 / years) - 1.0 if years > 1 else ratio - 1.0
    return out.dropna(how="all")


def rolling_volatility(
    returns: pd.DataFrame, window: int, periods_per_year: int = TRADING_DAYS_PER_YEAR
) -> pd.DataFrame:
    """Rolling annualised volatility over ``window`` observations."""
    return (returns.rolling(window).std(ddof=1) * np.sqrt(periods_per_year)).dropna(how="all")


def rolling_sharpe(
    returns: pd.DataFrame,
    window: int,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """Rolling Sharpe ratio over ``window`` observations (same convention as ``sharpe_ratio``)."""
    excess = returns - periodic_risk_free(rf_annual, periods_per_year)
    mean = excess.rolling(window).mean() * periods_per_year
    std = excess.rolling(window).std(ddof=1) * np.sqrt(periods_per_year)
    return (mean / std.replace(0.0, np.nan)).dropna(how="all")


# ---------------------------------------------------------------------------
# Summary table
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MetricSpec:
    """How a metric is labelled, formatted and ranked."""

    key: str
    label: str
    kind: str  # "pct", "ratio", "date", "days"
    higher_is_better: bool | None  # None: not ranked
    help: str


METRIC_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec(
        "total_return", "Rendimento totale", "pct", True, "Variazione complessiva nel periodo."
    ),
    MetricSpec(
        "cagr", "Rendimento annualizzato (CAGR)", "pct", True, "Tasso di crescita composto annuo."
    ),
    MetricSpec(
        "volatility",
        "Volatilità annualizzata",
        "pct",
        False,
        "Deviazione standard dei rendimenti × √(periodi per anno).",
    ),
    MetricSpec(
        "sharpe",
        "Sharpe ratio",
        "ratio",
        True,
        "Extra-rendimento sul tasso privo di rischio per unità di volatilità.",
    ),
    MetricSpec(
        "sortino",
        "Sortino ratio",
        "ratio",
        True,
        "Come lo Sharpe, ma penalizza solo la volatilità negativa.",
    ),
    MetricSpec(
        "max_drawdown",
        "Massimo drawdown",
        "pct",
        True,
        "Perdita massima da un picco al minimo successivo.",
    ),
    MetricSpec("calmar", "Calmar ratio", "ratio", True, "CAGR / |massimo drawdown|."),
    MetricSpec(
        "var95", "VaR storico 95%", "pct", True, "Perdita superata solo nel 5% dei periodi."
    ),
    MetricSpec(
        "cvar95",
        "CVaR (Expected Shortfall) 95%",
        "pct",
        True,
        "Perdita media nel 5% dei periodi peggiori.",
    ),
    MetricSpec("best_month", "Miglior mese", "pct", None, "Rendimento mensile più alto."),
    MetricSpec("worst_month", "Peggior mese", "pct", True, "Rendimento mensile più basso."),
    MetricSpec(
        "pct_positive_months",
        "Mesi positivi",
        "pct",
        True,
        "Quota di mesi con rendimento positivo.",
    ),
    MetricSpec("dd_peak", "Data del picco (max DD)", "date", None, "Inizio del massimo drawdown."),
    MetricSpec(
        "dd_trough",
        "Data del minimo (max DD)",
        "date",
        None,
        "Punto più basso del massimo drawdown.",
    ),
    MetricSpec(
        "dd_recovery",
        "Data di recupero (max DD)",
        "date",
        None,
        "Ritorno al picco precedente (n.d. se non ancora avvenuto).",
    ),
    MetricSpec(
        "dd_duration",
        "Durata del drawdown",
        "days",
        None,
        "Giorni di calendario dal picco al recupero (o alla fine del periodo).",
    ),
)

SPEC_BY_KEY = {spec.key: spec for spec in METRIC_SPECS}


def compute_metrics(
    prices: pd.Series,
    returns: pd.Series,
    monthly: pd.Series,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> dict[str, object]:
    """All summary metrics of one instrument, keyed as in :data:`METRIC_SPECS`."""
    growth = cagr(prices)
    dd = max_drawdown_info(prices)
    mstats = monthly_stats(monthly)
    return {
        "total_return": total_return(prices),
        "cagr": growth,
        "volatility": annualized_volatility(returns, periods_per_year),
        "sharpe": sharpe_ratio(returns, rf_annual, periods_per_year),
        "sortino": sortino_ratio(returns, rf_annual, periods_per_year),
        "max_drawdown": dd.max_drawdown,
        "calmar": calmar_ratio(growth, dd.max_drawdown),
        "var95": historical_var(returns),
        "cvar95": historical_cvar(returns),
        "best_month": mstats.best,
        "worst_month": mstats.worst,
        "pct_positive_months": mstats.pct_positive,
        "dd_peak": dd.peak_date,
        "dd_trough": dd.trough_date,
        "dd_recovery": dd.recovery_date,
        "dd_duration": dd.duration_days,
    }


def metrics_table(
    prices: pd.DataFrame,
    returns: pd.DataFrame,
    monthly: pd.DataFrame,
    rf_annual: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> pd.DataFrame:
    """One row per instrument, one column per metric key."""
    rows = {
        col: compute_metrics(prices[col], returns[col], monthly[col], rf_annual, periods_per_year)
        for col in prices.columns
    }
    return pd.DataFrame.from_dict(rows, orient="index")


def rank_groups(
    values: pd.Series, higher_is_better: bool, decimals: int | None = None
) -> tuple[list[str], list[str]]:
    """Labels sharing the best and the worst value (ties included, sorted by label).

    ``decimals`` rounds the values first, so that instruments that look identical in a
    table (e.g. 0,68 and 0,68) are treated as tied. Returns two empty lists when fewer
    than two values are available or when all values are equal.
    """
    clean = values.dropna().astype(float)
    if len(clean) < 2:
        return [], []
    rounded = clean.round(decimals) if decimals is not None else clean
    if rounded.nunique() == 1:
        return [], []
    best_value = rounded.max() if higher_is_better else rounded.min()
    worst_value = rounded.min() if higher_is_better else rounded.max()
    best = sorted(str(k) for k, v in rounded.items() if v == best_value)
    worst = sorted(str(k) for k, v in rounded.items() if v == worst_value)
    return best, worst
