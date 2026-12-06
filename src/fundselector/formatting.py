"""Italian-style number, currency, percentage and date formatting.

Examples: ``1.234,56 €``, ``12,3%``, ``05/12/2026``. Missing values render as ``n.d.``.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import pandas as pd

if TYPE_CHECKING:
    from fundselector.metrics import MetricSpec

NA = "n.d."


def is_missing(value: Any) -> bool:
    """True for ``None``, NaN, NaT and infinities."""
    if value is None:
        return True
    if value is pd.NaT:
        return True
    try:
        return bool(math.isnan(value) or math.isinf(value))
    except TypeError:
        return False


def fmt_number(value: float | None, decimals: int = 2, sign: bool = False) -> str:
    """Format a number with ``.`` as thousands separator and ``,`` as decimal separator."""
    if is_missing(value):
        return NA
    assert value is not None
    rounded = round(float(value), decimals)
    if rounded == 0:
        rounded = 0.0  # avoid "-0,0"
    text = f"{abs(rounded):,.{decimals}f}"
    text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    if rounded < 0:
        return "-" + text
    if sign and rounded > 0:
        return "+" + text
    return text


def fmt_pct(value: float | None, decimals: int = 1, sign: bool = False) -> str:
    """Format a decimal fraction as a percentage: ``0.1234 -> '12,3%'``."""
    if is_missing(value):
        return NA
    assert value is not None
    return fmt_number(float(value) * 100.0, decimals, sign=sign) + "%"


def fmt_eur(value: float | None, decimals: int = 2) -> str:
    """Format an amount in euro: ``1234.56 -> '1.234,56 €'``."""
    if is_missing(value):
        return NA
    return fmt_number(value, decimals) + " €"


def fmt_ratio(value: float | None, decimals: int = 2) -> str:
    """Format a ratio (e.g. Sharpe, beta) with Italian decimals."""
    return fmt_number(value, decimals)


def fmt_bps(value: float | None, decimals: int = 0) -> str:
    """Format basis points: ``12.0 -> '12 pb'``."""
    if is_missing(value):
        return NA
    return fmt_number(value, decimals) + " pb"


def fmt_date(value: date | datetime | pd.Timestamp | None) -> str:
    """Format a date as ``gg/mm/aaaa``."""
    if value is None or is_missing(value):
        return NA
    return pd.Timestamp(value).strftime("%d/%m/%Y")


def fmt_datetime(value: datetime | pd.Timestamp | None) -> str:
    """Format a timestamp as ``gg/mm/aaaa hh:mm``."""
    if value is None or is_missing(value):
        return NA
    return pd.Timestamp(value).strftime("%d/%m/%Y %H:%M")


def fmt_years(value: float | None) -> str:
    """Human readable duration in years: ``1 anno``, ``4,9 anni``."""
    if is_missing(value):
        return NA
    assert value is not None
    if abs(value - 1.0) < 0.05:
        return "1 anno"
    return f"{fmt_number(value, 1)} anni"


def fmt_days(value: int | None) -> str:
    """Duration in calendar days: ``1 giorno``, ``245 giorni``."""
    if value is None or is_missing(value):
        return NA
    return "1 giorno" if int(value) == 1 else f"{fmt_number(int(value), 0)} giorni"


def join_labels(labels: list[str]) -> str:
    """Italian enumeration: ``A``, ``A e B``, ``A, B e C``."""
    if len(labels) <= 1:
        return "".join(labels)
    return ", ".join(labels[:-1]) + " e " + labels[-1]


def fmt_ter(value: float | None) -> str:
    """TER with two decimals and the mandatory 'indicativo' qualifier."""
    if is_missing(value):
        return NA
    return f"{fmt_pct(value, 2)} (indicativo)"


METRIC_DECIMALS: dict[str, int] = {
    "var95": 2,
    "cvar95": 2,
    "tracking_difference": 2,
    "tracking_error": 2,
    "tracking_difference_reg": 2,
    "alpha": 2,
}


def format_metric(value: Any, spec: MetricSpec) -> str:
    """Format a table value according to the metric kind (pct, ratio, date, days)."""
    if value is None or (not isinstance(value, pd.Timestamp) and is_missing(value)):
        return NA
    if isinstance(value, pd.Timestamp) and value is pd.NaT:
        return NA
    if spec.kind == "pct":
        return fmt_pct(float(value), METRIC_DECIMALS.get(spec.key, 1))
    if spec.kind == "ratio":
        return fmt_ratio(float(value), 2)
    if spec.kind == "date":
        return fmt_date(value)
    if spec.kind == "days":
        return fmt_days(int(value))
    return str(value)


def display_decimals(spec: MetricSpec) -> int | None:
    """Decimals (in value units) at which a metric is displayed: used to detect visual ties."""
    if spec.kind == "pct":
        return METRIC_DECIMALS.get(spec.key, 1) + 2
    if spec.kind == "ratio":
        return 2
    return None
