"""Robustness of the ranking with respect to the period analysed.

A comparison over one period can be decided by a few months. This module repeats the
key measures on the whole common history of the selected instruments:

* fixed windows ending on the last common date (1, 3, 5, 10 years and the maximum);
* complete calendar years (who had the highest return in each year);
* rolling 3-year windows on month-end prices, one per month (share of windows in which
  each instrument had the highest annualised return).

Ties are decided at the precision shown in the tables (CAGR to 0.1 points, Sharpe to
0.01) and shared windows are split equally, as in the scorecard.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from fundselector.data import period_returns
from fundselector.metrics import (
    annualized_volatility,
    cagr,
    calendar_year_returns,
    rank_groups,
    sharpe_ratio,
)

WINDOWS: tuple[tuple[str, int], ...] = (
    ("1 anno", 1),
    ("3 anni", 3),
    ("5 anni", 5),
    ("10 anni", 10),
)
FULL_WINDOW = "Massimo comune"
ROLLING_YEARS = 3
TOLERANCE_DAYS = 7  # a window is available when the history covers it up to a week
CAGR_DECIMALS = 3
SHARPE_DECIMALS = 2


@dataclass
class Robustness:
    """Results of the robustness checks (all on the common history of the instruments)."""

    labels: list[str]
    history_start: pd.Timestamp
    history_end: pd.Timestamp
    window_cagr: pd.DataFrame  # index: window name, columns: labels
    window_volatility: pd.DataFrame
    window_sharpe: pd.DataFrame
    leaders_return: dict[str, list[str]] = field(default_factory=dict)
    leaders_sharpe: dict[str, list[str]] = field(default_factory=dict)
    calendar_years: list[int] = field(default_factory=list)
    calendar_wins: pd.Series | None = None  # number of complete years with the top return
    rolling_windows: int = 0
    rolling_first_end: pd.Timestamp | None = None
    rolling_last_end: pd.Timestamp | None = None
    rolling_share: pd.Series | None = None  # share of rolling windows with the top return

    @property
    def stable_return_leader(self) -> list[str] | None:
        """The return leaders when they are the same on every window, otherwise ``None``."""
        groups = {tuple(v) for v in self.leaders_return.values() if v}
        if len(groups) == 1 and len(self.leaders_return) > 1:
            return list(next(iter(groups)))
        return None


def _leaders(values: pd.Series, higher_is_better: bool, decimals: int) -> list[str]:
    """Top group; when every value is equal (at the shown precision) nobody leads."""
    best, _ = rank_groups(values, higher_is_better, decimals)
    return best


def _window_starts(start: pd.Timestamp, end: pd.Timestamp) -> list[tuple[str, pd.Timestamp]]:
    windows: list[tuple[str, pd.Timestamp]] = []
    for name, years in WINDOWS:
        window_start = end - pd.DateOffset(years=years)
        if window_start >= start - pd.Timedelta(days=TOLERANCE_DAYS):
            windows.append((name, max(window_start, start)))
    longest = windows[-1][1] if windows else end
    if (longest - start).days > 182:  # the full history adds at least six months
        windows.append((FULL_WINDOW, start))
    return windows


def _shares(winners: list[list[str]], labels: list[str]) -> pd.Series:
    """Share of cases each label led (a tie for first place is split equally)."""
    wins = pd.Series(0.0, index=labels)
    counted = 0
    for group in winners:
        if not group:
            continue
        counted += 1
        for label in group:
            wins[label] += 1.0 / len(group)
    return wins / counted if counted else wins


def analyse_robustness(
    prices: pd.DataFrame, labels: list[str], rf_annual: float, periods_per_year: int
) -> Robustness | None:
    """Run every robustness check on the aligned common history ``prices``.

    Returns ``None`` when fewer than two instruments or less than a year of history are
    available (no alternative window to compare with).
    """
    frame = prices[labels].dropna()
    if len(labels) < 2 or len(frame) < 3:
        return None
    start, end = frame.index[0], frame.index[-1]
    windows = _window_starts(start, end)
    if not windows:
        return None

    cagr_rows, vol_rows, sharpe_rows = {}, {}, {}
    for name, window_start in windows:
        sliced = frame.loc[window_start:end]
        rets = period_returns(sliced)
        cagr_rows[name] = {lab: cagr(sliced[lab]) for lab in labels}
        vol_rows[name] = {lab: annualized_volatility(rets[lab], periods_per_year) for lab in labels}
        sharpe_rows[name] = {
            lab: sharpe_ratio(rets[lab], rf_annual, periods_per_year) for lab in labels
        }
    window_cagr = pd.DataFrame.from_dict(cagr_rows, orient="index")[labels]
    window_vol = pd.DataFrame.from_dict(vol_rows, orient="index")[labels]
    window_sharpe = pd.DataFrame.from_dict(sharpe_rows, orient="index")[labels]
    result = Robustness(
        labels=list(labels),
        history_start=start,
        history_end=end,
        window_cagr=window_cagr,
        window_volatility=window_vol,
        window_sharpe=window_sharpe,
        leaders_return={
            name: _leaders(window_cagr.loc[name], True, CAGR_DECIMALS) for name in window_cagr.index
        },
        leaders_sharpe={
            name: _leaders(window_sharpe.loc[name], True, SHARPE_DECIMALS)
            for name in window_sharpe.index
        },
    )

    calendar, partial = calendar_year_returns(frame)
    complete = [int(y) for y in calendar.index if not partial.get(int(y), True)]
    if complete:
        winners = [_leaders(calendar.loc[y], True, CAGR_DECIMALS) for y in complete]
        result.calendar_years = complete
        result.calendar_wins = _shares(winners, labels) * sum(1 for w in winners if w)

    month_end = frame.resample("ME").last().dropna()
    span = 12 * ROLLING_YEARS
    if len(month_end) > span:
        values = month_end.to_numpy(dtype=float)
        growth = values[span:] / values[:-span]
        annualised = pd.DataFrame(
            np.power(growth, 1.0 / ROLLING_YEARS) - 1.0,
            index=month_end.index[span:],
            columns=labels,
        )
        winners = [_leaders(row, True, CAGR_DECIMALS) for _, row in annualised.iterrows()]
        result.rolling_windows = len(annualised)
        result.rolling_first_end = annualised.index[0]
        result.rolling_last_end = annualised.index[-1]
        result.rolling_share = _shares(winners, labels)
    return result
