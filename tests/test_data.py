"""Data layer: CSV import variants, validation, cache, alignment and periods (offline)."""

from datetime import date
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
import pytest

from fundselector import config
from fundselector.data import (
    CsvImportError,
    DataError,
    SeriesMeta,
    align_prices,
    cache_status,
    clean_series,
    csv_declares_synthetic,
    download_yahoo,
    frequency_label,
    get_series,
    history_years,
    infer_periods_per_year,
    load_from_cache,
    make_synthetic_series,
    monthly_returns,
    parse_nav_csv,
    parse_number,
    period_returns,
    read_manifest,
    resolve_period,
    save_to_cache,
)


# ---------------------------------------------------------------------------
# CSV import
# ---------------------------------------------------------------------------
def test_csv_comma_iso_dates_decimal_point() -> None:
    text = "date,nav\n2024-01-02,10.50\n2024-01-03,10.60\n2024-01-04,10.55\n"
    series, warnings = parse_nav_csv(text)
    assert series.tolist() == pytest.approx([10.50, 10.60, 10.55])
    assert series.index[0] == pd.Timestamp("2024-01-02")
    assert warnings == []


def test_csv_semicolon_italian_dates_decimal_comma() -> None:
    text = "data;valore quota\n02/01/2024;10,50\n03/01/2024;10,60\n04/01/2024;1.010,55\n"
    series, _ = parse_nav_csv(text)
    assert series.tolist() == pytest.approx([10.50, 10.60, 1010.55])
    assert series.index[-1] == pd.Timestamp("2024-01-04")


def test_csv_without_header_with_comments_bom_and_tabs() -> None:
    content = "﻿# commento\n2024-01-02\t10.5\n2024-01-03\t10.6\n2024-01-04\t10.7\n".encode()
    series, _ = parse_nav_csv(content)
    assert len(series) == 3


def test_csv_picks_value_column_by_header() -> None:
    text = "data;codice;nav\n02/01/2024;X;10,5\n03/01/2024;X;10,6\n04/01/2024;X;10,7\n"
    series, _ = parse_nav_csv(text)
    assert series.tolist() == pytest.approx([10.5, 10.6, 10.7])


def test_csv_unsorted_duplicates_and_missing_are_fixed_with_warnings() -> None:
    text = (
        "data;nav\n04/01/2024;10,7\n02/01/2024;10,5\n03/01/2024;10,6\n"
        "03/01/2024;10,65\n05/01/2024;\n08/01/2024;10,8\n"
    )
    series, warnings = parse_nav_csv(text, label="Fondo")
    assert list(series.index.strftime("%d/%m")) == ["02/01", "03/01", "04/01", "08/01"]
    assert series.loc["2024-01-03"] == pytest.approx(10.65)  # last duplicate kept
    joined = " ".join(warnings)
    assert "mancanti" in joined
    assert "duplicate" in joined
    assert "riordinate" in joined


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("", "vuoto"),
        ("data;nav\n", "solo l'intestazione"),
        ("data;nav\n02/01/2024;10,5\n03/01/2024;0\n04/01/2024;10,6\n", "nulli o negativi"),
        ("data;nav\n02/01/2024;10,5\n03/01/2024;-1\n04/01/2024;10,6\n", "nulli o negativi"),
        ("data;nav\n2024.13.45;10\n2024.13.46;11\n", "date"),
        ("data;nav\n02/01/2024;abc\n03/01/2024;10\n04/01/2024;11\n", "non numerici"),
        ("data,nav\n02/01/2024,10,5\n03/01/2024,10,6\n", "punto e virgola"),
        ("solo una colonna\n02/01/2024\n", "due colonne"),
        ("data;nav\n02/01/2024;10\n03/01/2024;11\n", "almeno 3"),
    ],
)
def test_csv_invalid_inputs_raise_clear_errors(text: str, fragment: str) -> None:
    with pytest.raises(CsvImportError) as err:
        parse_nav_csv(text)
    assert fragment in str(err.value)


def test_csv_monthly_series_warns_about_frequency() -> None:
    dates = pd.date_range("2022-01-31", periods=12, freq="ME")
    text = "data;nav\n" + "\n".join(f"{d:%d/%m/%Y};{10 + i}" for i, d in enumerate(dates))
    series, warnings = parse_nav_csv(text, label="Mensile")
    assert len(series) == 12
    assert any("non è giornaliera" in w for w in warnings)


def test_sample_file_is_parsable_and_declared_synthetic() -> None:
    path = config.SAMPLE_DIR / "esempio_fondo.csv"
    content = path.read_bytes()
    assert csv_declares_synthetic(content)
    series, _ = parse_nav_csv(content)
    assert history_years(series) > 3
    assert not csv_declares_synthetic("data;nav\n02/01/2024;10\n")


@pytest.mark.parametrize(
    ("text", "value"),
    [("10,5", 10.5), ("10.5", 10.5), ("1.234,56", 1234.56), ("1,234.56", 1234.56), ("12 €", 12.0)],
)
def test_parse_number(text: str, value: float) -> None:
    assert parse_number(text) == pytest.approx(value)


def test_parse_number_missing_and_invalid() -> None:
    assert np.isnan(parse_number(""))
    assert np.isnan(parse_number("n.d."))
    with pytest.raises(ValueError):
        parse_number("1,2,3")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def test_clean_series_reports_every_issue() -> None:
    idx = pd.to_datetime(
        ["2024-01-03", "2024-01-02", "2024-01-04", "2024-01-04", "2024-01-05", "2024-01-08",
         "2024-01-09", "2024-01-30"]
    )  # fmt: skip
    raw = pd.Series([10.0, 10.0, np.nan, 10.2, -1.0, 10.3, 13.0, 13.1], index=idx)
    series, report = clean_series(raw, "X")
    assert series.index.is_monotonic_increasing
    assert report.was_unsorted
    assert report.duplicates == 1
    assert report.dropped_nonpositive == 1
    assert report.dropped_missing == 0  # the NaN was a duplicate date, removed first
    assert len(report.anomalies) == 1  # 10.3 -> 13.0 = +26%
    assert report.gaps and report.gaps[0][1] == 21
    messages = " ".join(report.messages())
    assert "20%" in messages
    assert "interruzioni" in messages


def test_clean_series_truncates_before_reliable_date() -> None:
    raw = pd.Series([1.0, 100.0, 101.0, 102.0], index=pd.bdate_range("2017-08-30", periods=4))
    series, report = clean_series(raw, "SPXS", reliable_from=date(2017, 9, 1))
    assert series.index[0] == pd.Timestamp("2017-09-01")
    assert report.truncated_before == date(2017, 9, 1)
    assert not report.anomalies
    assert "esclusi" in report.messages()[0]


# ---------------------------------------------------------------------------
# Cache and download
# ---------------------------------------------------------------------------
def test_cache_roundtrip(tmp_path: Path) -> None:
    series = make_synthetic_series("2020-01-01", "2020-03-31", 0.05, 0.1, seed=1)
    meta = SeriesMeta("TEST.MI", "Test", "EUR", config.SOURCE_SYNTHETIC, "2026-12-05T10:00:00")
    save_to_cache(series, meta, root=tmp_path)
    loaded, loaded_meta = load_from_cache("TEST.MI", root=tmp_path)  # type: ignore[misc]
    pd.testing.assert_series_equal(loaded, series, check_names=False, check_freq=False, atol=1e-6)
    assert loaded_meta == meta
    assert read_manifest(tmp_path)["TEST.MI"]["source"] == config.SOURCE_SYNTHETIC
    status = cache_status(root=tmp_path)
    assert status["count"] == 1 and config.SOURCE_SYNTHETIC in status["sources"]
    assert load_from_cache("MISSING", root=tmp_path) is None
    assert cache_status(["MISSING"], root=tmp_path)["count"] == 0


def test_get_series_uses_cache_without_network(tmp_path: Path) -> None:
    series = make_synthetic_series("2020-01-01", "2020-02-28", 0.0, 0.1, seed=2)
    meta = SeriesMeta("C.MI", "C", "EUR", config.SOURCE_SYNTHETIC, "2026-12-05T10:00:00")
    save_to_cache(series, meta, root=tmp_path)
    got, _ = get_series("C.MI", root=tmp_path)
    assert len(got) == len(series)


def test_corrupt_manifest_is_ignored(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{not json")
    assert read_manifest(tmp_path) == {}


def test_download_rejects_invalid_symbol_without_network() -> None:
    with pytest.raises(DataError, match="non è un simbolo valido"):
        download_yahoo("not a ticker!")


def test_download_reports_missing_symbol(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    class EmptyTicker:
        history_metadata: ClassVar[dict[str, str]] = {}

        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame()

    monkeypatch.setattr(yfinance, "Ticker", EmptyTicker)
    with pytest.raises(DataError, match="non restituisce dati"):
        download_yahoo("ZZZZ.MI")


def test_download_missing_symbol_with_broken_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    """Real yfinance raises KeyError on metadata for unknown symbols: still 'no data', not 'offline'."""
    import yfinance

    class UnknownTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        @property
        def history_metadata(self) -> dict[str, str]:
            raise KeyError("tradingPeriods")

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame()

    monkeypatch.setattr(yfinance, "Ticker", UnknownTicker)
    with pytest.raises(DataError, match="non restituisce dati"):
        download_yahoo("ZZZNOTREAL.MI")


def test_download_keeps_prices_when_metadata_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])

    class NoMetaTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        @property
        def history_metadata(self) -> dict[str, str]:
            raise KeyError("tradingPeriods")

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame({"Close": [10.0, 10.2]}, index=idx)

    monkeypatch.setattr(yfinance, "Ticker", NoMetaTicker)
    series, meta = download_yahoo("NOMETA.MI")
    assert len(series) == 2 and meta.name == "NOMETA.MI" and meta.currency == ""


def test_download_wraps_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    class BrokenTicker:
        def __init__(self, symbol: str) -> None:
            raise ConnectionError("offline")

    monkeypatch.setattr(yfinance, "Ticker", BrokenTicker)
    with pytest.raises(DataError, match="Impossibile scaricare"):
        download_yahoo("SWDA.MI")


def test_download_success_path(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-01-04"]).tz_localize("Europe/Rome")

    class GoodTicker:
        history_metadata: ClassVar[dict[str, str]] = {"currency": "EUR", "longName": "Good ETF"}

        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame({"Close": [10.0, 10.1, np.nan]}, index=idx)

    monkeypatch.setattr(yfinance, "Ticker", GoodTicker)
    series, meta = download_yahoo("good.mi")
    assert meta.ticker == "GOOD.MI" and meta.currency == "EUR" and meta.name == "Good ETF"
    assert series.index.tz is None and len(series) == 2


# ---------------------------------------------------------------------------
# Alignment, periods, returns
# ---------------------------------------------------------------------------
def test_align_prices_uses_intersection_of_dates() -> None:
    a = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]))
    b = pd.Series([5.0, 6.0], index=pd.to_datetime(["2024-01-02", "2024-01-03"]))
    aligned = align_prices({"A": a, "B": b})
    assert list(aligned.index.strftime("%d")) == ["02", "03"]
    assert list(aligned.columns) == ["A", "B"]
    assert align_prices({}).empty


def test_resolve_period_variants() -> None:
    start, end = pd.Timestamp("2015-01-01"), pd.Timestamp("2024-12-31")
    assert resolve_period(start, end, "3 anni") == (pd.Timestamp("2021-12-31"), end)
    assert resolve_period(start, end, "Massimo comune") == (start, end)
    s, e = resolve_period(start, end, "Personalizzato", date(2010, 1, 1), date(2020, 6, 30))
    assert s == start and e == pd.Timestamp("2020-06-30")
    with pytest.raises(DataError):
        resolve_period(start, end, "Personalizzato", date(2024, 1, 1), date(2023, 1, 1))


def test_frequency_inference() -> None:
    assert infer_periods_per_year(pd.bdate_range("2024-01-01", periods=30)) == 252
    assert infer_periods_per_year(pd.date_range("2024-01-05", periods=30, freq="W")) == 52
    assert infer_periods_per_year(pd.date_range("2024-01-31", periods=30, freq="ME")) == 12
    assert infer_periods_per_year(pd.date_range("2020-03-31", periods=12, freq="QE")) == 4
    assert frequency_label(12) == "mensile"


def test_monthly_returns_drop_incomplete_last_month() -> None:
    idx = pd.bdate_range("2024-01-01", "2024-04-10")
    prices = pd.Series(np.linspace(100, 110, len(idx)), index=idx)
    monthly = monthly_returns(prices)
    # Jan is the base month; Feb and Mar complete; April (ends 10/04) is partial -> dropped
    assert list(monthly.index.month) == [2, 3]
    full = monthly_returns(prices.loc[:"2024-03-29"])
    assert list(full.index.month) == [2, 3]


def test_period_returns() -> None:
    prices = pd.Series([100.0, 110.0, 99.0], index=pd.bdate_range("2024-01-01", periods=3))
    assert period_returns(prices).tolist() == pytest.approx([0.10, -0.10])


def test_synthetic_series_is_deterministic() -> None:
    a = make_synthetic_series("2020-01-01", "2020-12-31", 0.05, 0.15, seed=3)
    b = make_synthetic_series("2020-01-01", "2020-12-31", 0.05, 0.15, seed=3)
    pd.testing.assert_series_equal(a, b)
    assert a.iloc[0] == pytest.approx(100.0)
