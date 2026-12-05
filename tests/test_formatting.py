from datetime import date, datetime

import pandas as pd

from fundselector.formatting import (
    NA,
    fmt_bps,
    fmt_date,
    fmt_datetime,
    fmt_days,
    fmt_eur,
    fmt_number,
    fmt_pct,
    fmt_ratio,
    fmt_ter,
    fmt_years,
    is_missing,
)


def test_number_uses_italian_separators() -> None:
    assert fmt_number(1234.56) == "1.234,56"
    assert fmt_number(1234567.891) == "1.234.567,89"
    assert fmt_number(-0.5, 1) == "-0,5"
    assert fmt_number(3, 0) == "3"


def test_number_sign_and_negative_zero() -> None:
    assert fmt_number(2.5, 1, sign=True) == "+2,5"
    assert fmt_number(-0.0001, 2) == "0,00"  # no "-0,00"
    assert fmt_number(0.0, 1, sign=True) == "0,0"


def test_currency() -> None:
    assert fmt_eur(1234.56) == "1.234,56 €"
    assert fmt_eur(1000, 0) == "1.000 €"
    assert fmt_eur(-12.3) == "-12,30 €"


def test_percentages() -> None:
    assert fmt_pct(0.1234) == "12,3%"
    assert fmt_pct(0.05, sign=True) == "+5,0%"
    assert fmt_pct(-0.241) == "-24,1%"
    assert fmt_pct(0.0012, 2) == "0,12%"
    assert fmt_pct(-0.0004, 1) == "0,0%"


def test_ratios_bps_ter() -> None:
    assert fmt_ratio(0.8512) == "0,85"
    assert fmt_bps(12.0) == "12 pb"
    assert fmt_ter(0.002) == "0,20% (indicativo)"


def test_dates() -> None:
    assert fmt_date(date(2026, 12, 5)) == "05/12/2026"
    assert fmt_date(pd.Timestamp("2024-01-31")) == "31/01/2024"
    assert fmt_datetime(datetime(2026, 12, 5, 9, 7)) == "05/12/2026 09:07"


def test_durations() -> None:
    assert fmt_years(1.0) == "1 anno"
    assert fmt_years(4.94) == "4,9 anni"
    assert fmt_days(1) == "1 giorno"
    assert fmt_days(1245) == "1.245 giorni"


def test_missing_values_render_as_nd() -> None:
    for formatter in (fmt_number, fmt_pct, fmt_eur, fmt_ratio, fmt_bps, fmt_ter, fmt_years):
        assert formatter(None) == NA
        assert formatter(float("nan")) == NA
    assert fmt_date(None) == NA
    assert fmt_date(pd.NaT) == NA
    assert fmt_days(None) == NA
    assert fmt_number(float("inf")) == NA
    assert is_missing("text") is False
