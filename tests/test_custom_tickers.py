"""Tickers added by the user: Yahoo profile, US listing, weak benchmark fit, short history.

Everything runs on SYNTHETIC series (no network); Yahoo responses are faked.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
import pytest

from fundselector import config
from fundselector.analysis import InstrumentRef, Selection, analyse, weak_benchmark_fit
from fundselector.conclusion import build_conclusion, inputs_from_analysis
from fundselector.data import (
    SeriesMeta,
    cached_meta,
    download_yahoo,
    fund_profile,
    load_from_cache,
    make_synthetic_series,
    save_to_cache,
)
from tests.test_app import assert_clean, run_page, world_state
from tests.test_conclusion import make_inputs

UNRELATED = "UNREL"  # a fake US-listed ETF, unrelated to the world equity benchmark


def _profile_meta(**overrides: object) -> SeriesMeta:
    base: dict[str, object] = {
        "ticker": UNRELATED,
        "name": "Unrelated Sector ETF",
        "currency": "EUR",  # EUR keeps the test free of exchange-rate series
        "source": config.SOURCE_YAHOO,
        "updated_at": "2026-12-06T10:00:00",
        "issuer": "Acme Funds",
        "ter": 0.0035,
        "exchange": "NGM",
        "quote_type": "ETF",
    }
    base.update(overrides)
    return SeriesMeta(**base)  # type: ignore[arg-type]


@pytest.fixture
def custom_cache(synthetic_cache: Path) -> Path:
    """Synthetic cache plus an unrelated custom ticker whose history starts in mid-2023."""
    end = pd.Timestamp.today().normalize()
    series = make_synthetic_series("2023-06-01", end, 0.10, 0.30, seed=99, label=UNRELATED)
    save_to_cache(series, _profile_meta(), custom=True, root=synthetic_cache)
    return synthetic_cache


def _selection(**overrides: object) -> Selection:
    base: dict[str, object] = {
        "category": config.CAT_WORLD_DEV,
        "instruments": [InstrumentRef.curated("XDWD.MI"), InstrumentRef.yahoo(UNRELATED)],
        "benchmark": InstrumentRef.curated("SWDA.MI"),
        "period": "5 anni",
    }
    base.update(overrides)
    return Selection(**base)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Yahoo profile and cache
# ---------------------------------------------------------------------------
def test_fund_profile_reads_issuer_and_ter_in_percent() -> None:
    assert fund_profile({"fundFamily": "VanEck", "netExpenseRatio": 0.35}) == ("VanEck", 0.0035)
    assert fund_profile({}) == ("", None)
    for bad in (0, -0.1, 12.0, float("nan"), True, "0.35"):
        assert fund_profile({"netExpenseRatio": bad})[1] is None


def test_download_reads_profile_only_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    calls: list[str] = []
    idx = pd.DatetimeIndex(["2024-01-02", "2024-01-03", "2024-01-04"])

    class EtfTicker:
        history_metadata: ClassVar[dict[str, str]] = {
            "currency": "USD",
            "longName": "VanEck Semiconductor ETF",
            "exchangeName": "NGM",
            "instrumentType": "ETF",
        }

        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame({"Close": [10.0, 10.1, 10.2]}, index=idx)

        @property
        def info(self) -> dict[str, object]:
            calls.append(self.symbol)
            return {"fundFamily": "VanEck", "netExpenseRatio": 0.35}

    monkeypatch.setattr(yfinance, "Ticker", EtfTicker)
    _, plain = download_yahoo("SMH")
    assert calls == [] and plain.issuer == "" and plain.ter is None
    assert plain.exchange == "NGM" and plain.quote_type == "ETF" and plain.us_listed_fund
    _, meta = download_yahoo("SMH", profile=True)
    assert calls == ["SMH"] and meta.issuer == "VanEck" and meta.ter == pytest.approx(0.0035)


def test_failing_profile_keeps_the_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    import yfinance

    class NoInfoTicker:
        history_metadata: ClassVar[dict[str, str]] = {"currency": "EUR"}

        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **_: object) -> pd.DataFrame:
            index = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
            return pd.DataFrame({"Close": [10.0, 10.1]}, index=index)

        @property
        def info(self) -> dict[str, object]:
            raise ValueError("quoteSummary unavailable")

    monkeypatch.setattr(yfinance, "Ticker", NoInfoTicker)
    series, meta = download_yahoo("ABC.DE", profile=True)
    assert len(series) == 2 and meta.issuer == "" and meta.ter is None


def test_cache_keeps_the_profile(tmp_path: Path) -> None:
    series = make_synthetic_series("2024-01-01", "2024-03-01", 0.05, 0.1, seed=1)
    save_to_cache(series, _profile_meta(), custom=True, root=tmp_path)
    loaded = load_from_cache(UNRELATED, root=tmp_path)
    assert loaded is not None and loaded[1] == _profile_meta()
    assert cached_meta(UNRELATED, root=tmp_path) == _profile_meta()
    assert cached_meta("MISSING", root=tmp_path) is None


# ---------------------------------------------------------------------------
# US listing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("ticker", "exchange", "currency", "expected"),
    [
        ("SMH", "NGM", "USD", True),
        ("SPY", "PCX", "USD", True),
        ("SWDA.MI", "MIL", "EUR", False),
        ("VWCE.DE", "GER", "EUR", False),
        ("SMH", "", "USD", True),  # exchange unknown (older cache): symbol and currency
        ("SMH", "", "EUR", False),
        ("BTC-USD", "", "USD", False),
        ("^GSPC", "", "USD", False),
        ("EURUSD=X", "", "USD", False),
    ],
)
def test_us_listing(ticker: str, exchange: str, currency: str, expected: bool) -> None:
    assert config.is_us_listed(ticker, exchange, currency) is expected


def test_us_listing_note_only_for_funds() -> None:
    assert _profile_meta().us_listed_fund
    assert not _profile_meta(quote_type="EQUITY").us_listed_fund
    assert not _profile_meta(exchange="MIL").us_listed_fund


# ---------------------------------------------------------------------------
# Weak benchmark fit and short history
# ---------------------------------------------------------------------------
def test_weak_benchmark_fit_uses_monthly_r_squared() -> None:
    rng = np.random.default_rng(3)
    bench = rng.normal(0.01, 0.04, 36)
    monthly = pd.DataFrame(
        {
            "B": bench,
            "CLOSE": bench + rng.normal(0, 0.005, 36),
            "OTHER": rng.normal(0.01, 0.04, 36),
        },
        index=pd.date_range("2023-01-31", periods=36, freq="ME"),
    )
    weak = weak_benchmark_fit(monthly, "B", ["B", "CLOSE", "OTHER"])
    assert list(weak) == ["OTHER"] and weak["OTHER"] < config.LOW_FIT_R2
    assert weak_benchmark_fit(monthly.iloc[:5], "B", ["OTHER"]) == {}  # too few months


def test_unrelated_ticker_is_flagged_first(custom_cache: Path) -> None:
    result = analyse(_selection())
    assert list(result.low_fit) == [UNRELATED]
    assert result.warnings[0].startswith(f"{UNRELATED} ha un legame debole con il benchmark SWDA")
    assert "Il periodo richiesto (5 anni) è più lungo della storia comune" in result.warnings[1]
    assert f"data di inizio della serie di {UNRELATED}" in result.warnings[1]
    assert any(
        w.startswith(f"{UNRELATED} è quotato su una borsa statunitense") for w in result.warnings
    )
    assert result.bench_rank_labels == ["XDWD"]
    assert UNRELATED in result.low_fit_note
    info = result.infos[UNRELATED]
    assert info.is_custom_ticker and info.us_listed and info.issuer == "Acme Funds"
    assert info.ter == pytest.approx(0.0035) and info.ter_from_yahoo
    assert not result.infos["XDWD"].ter_from_yahoo and not result.infos["XDWD"].us_listed


def test_conclusion_leaves_weak_fits_out_of_fidelity(custom_cache: Path) -> None:
    conclusion = build_conclusion(inputs_from_analysis(analyse(_selection())))
    text = conclusion.to_text()
    assert f"{UNRELATED} ha un legame debole con il benchmark SWDA" in text
    assert f"il TER di {UNRELATED} proviene da Yahoo Finance e non è verificato" in text
    profile = next(p for p in conclusion.profiles if p.startswith(UNRELATED))
    assert "fedeltà" not in profile
    assert any(p.startswith("XDWD emerge per") and "fedeltà" in p for p in conclusion.profiles)


def test_period_notes_name_the_limiting_series(custom_cache: Path) -> None:
    maximum = analyse(_selection(period="Massimo comune"))
    assert not any("Il periodo richiesto" in w for w in maximum.warnings)
    custom = analyse(_selection(period="Personalizzato", custom_start=date(2000, 1, 1)))
    note = next(w for w in custom.warnings if "precede il periodo comune" in w)
    assert UNRELATED in note
    related = analyse(_selection(instruments=[InstrumentRef.curated("XDWD.MI")]))
    assert related.low_fit == {}
    assert not any("Il periodo richiesto" in w for w in related.warnings)


def test_all_weak_fits_give_no_fidelity_ranking() -> None:
    text = build_conclusion(make_inputs(low_fit={"BBB": 0.12, "CCC": 0.03})).to_text()
    assert "BBB e CCC hanno un legame debole con il benchmark AAA" in text
    assert "(R² dei rendimenti mensili: BBB 0,12, CCC 0,03)" in text
    assert "tracking error più basso" not in text
    assert "maggiore fedeltà al benchmark" not in text


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def test_selection_caption_follows_the_selection(custom_cache: Path) -> None:
    at = run_page("pages/1_Selezione_e_Periodo.py", world_state(selection=None))
    assert_clean(at)
    caption = next(c.value for c in at.caption if c.value.startswith("Anagrafica"))
    assert "justETF" in caption and "ETC" not in caption and "indicativi: indicativo" not in caption

    state = world_state(
        selection=None,
        p_labels=["VWCE", UNRELATED],
        p_custom={UNRELATED: InstrumentRef.yahoo(UNRELATED)},
        p_custom_names={UNRELATED: "Unrelated Sector ETF"},
    )
    at = run_page("pages/1_Selezione_e_Periodo.py", state)
    assert_clean(at)
    captions = " ".join(c.value for c in at.caption)
    assert f"Per {UNRELATED} nome, emittente e TER provengono da Yahoo Finance" in captions
    table = at.dataframe[0].value
    row = table[table["Strumento"] == UNRELATED].iloc[0]
    assert row["Emittente"] == "Acme Funds"
    assert row["TER"] == "0,35% (Yahoo)"
    warnings = " ".join(w.value for w in at.warning)
    assert "legame debole" in warnings and "borsa statunitense" in warnings


def test_gold_caption_mentions_etc(synthetic_cache: Path) -> None:
    from fundselector.data import write_synthetic_cache

    write_synthetic_cache(["SGLD.MI", "PHAU.MI"], root=synthetic_cache)
    state = world_state(selection=None, p_category=config.CAT_GOLD, p_labels=["SGLD", "PHAU"])
    at = run_page("pages/1_Selezione_e_Periodo.py", state)
    assert_clean(at)
    caption = next(c.value for c in at.caption if c.value.startswith("Anagrafica"))
    assert "Gli ETC sull'oro non sono fondi UCITS." in caption


def test_benchmark_page_warns_and_drops_markers(custom_cache: Path) -> None:
    selection = _selection()
    at = run_page("pages/3_Confronto_vs_Benchmark.py", world_state(selection=selection))
    assert_clean(at)
    assert any("legame debole" in w.value and "▲/▼" in w.value for w in at.warning)


def test_costs_page_prefills_yahoo_ter(custom_cache: Path) -> None:
    at = run_page("pages/4_Impatto_dei_Costi.py", world_state(selection=_selection()))
    assert_clean(at)
    assert any(
        f"Il TER di {UNRELATED} è quello pubblicato da Yahoo Finance" in c.value for c in at.caption
    )


def test_excel_reference_sheet_shows_yahoo_profile(custom_cache: Path) -> None:
    import io

    from openpyxl import load_workbook

    from fundselector.export import build_workbook

    workbook = load_workbook(io.BytesIO(build_workbook(analyse(_selection()))))
    rows = list(workbook["Anagrafica"].iter_rows(values_only=True))
    header = rows[0]
    row = next(r for r in rows if r[0] == UNRELATED)
    assert row[header.index("Emittente")] == "Acme Funds"
    assert row[header.index("TER indicativo")] == pytest.approx(0.0035)
    assert row[header.index("Fonte anagrafica")] == "Yahoo Finance (non verificata)"
