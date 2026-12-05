"""Official index benchmark, currency conversion, asynchronous closes and Italian taxation.

Every expected value is computed by hand in the comments; series are SYNTHETIC.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd
import pytest

from fundselector import config
from fundselector.analysis import (
    SERIES_FUND,
    InstrumentRef,
    Selection,
    analyse,
)
from fundselector.benchmark import (
    asynchronous_labels,
    benchmark_specs,
    benchmark_table,
    lagged_correlation,
    tracking_difference,
    tracking_difference_regression,
)
from fundselector.conclusion import build_conclusion, inputs_from_analysis
from fundselector.costs import CostParams, TaxParams, compare, simulate
from fundselector.data import (
    convert_to_eur,
    download_yahoo,
    load_from_cache,
    make_synthetic_series,
    save_to_cache,
    trailing_distribution_yield,
    write_synthetic_cache,
)
from fundselector.persistence import config_from_json, config_to_json


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def test_curated_set_covers_universe_indices_and_fx() -> None:
    tickers = config.curated_tickers()
    assert "^SP500TR" in tickers and "EURUSD=X" in tickers and "SWDA.MI" in tickers
    assert config.is_curated("^SP500TR") and config.is_curated("EURGBP=X")
    assert not config.is_curated("IWDA.AS")
    assert [i.short for i in config.indices_for(config.CAT_USA)] == ["S&P 500 TR"]
    assert config.indices_for(config.CAT_GOV) == []
    assert config.normalise_currency("GBp") == "GBP"


# ---------------------------------------------------------------------------
# Currency conversion and distributions
# ---------------------------------------------------------------------------
def test_convert_to_eur_uses_last_available_rate() -> None:
    dates = pd.DatetimeIndex(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
    usd = pd.Series([110.0, 121.0, 99.0, 100.0], index=dates, name="IDX")
    # EURUSD = dollars per euro; no quote on 01/01 and on 03/01 (holiday on the FX market)
    fx = pd.Series([1.10, 1.25], index=pd.DatetimeIndex(["2024-01-02", "2024-01-04"]))
    eur = convert_to_eur(usd, fx)
    # 01/01 dropped (no rate yet); 02/01: 121/1.10 = 110; 03/01 uses 1.10: 90; 04/01: 100/1.25 = 80
    assert eur.index.tolist() == list(dates[1:])
    assert eur.tolist() == pytest.approx([110.0, 90.0, 80.0])
    assert eur.name == "IDX"


def test_trailing_distribution_yield_by_hand() -> None:
    dividends = pd.Series(
        [0.0, 0.40, 0.0, 0.35, 0.25],
        index=pd.DatetimeIndex(
            ["2023-06-01", "2023-11-30", "2024-03-01", "2024-06-15", "2024-11-20"]
        ),
    )
    # window (30/11/2023, 30/11/2024]: 0.35 + 0.25 = 0.60 over a 40.0 close -> 1.5%
    value, count = trailing_distribution_yield(dividends, 40.0, pd.Timestamp("2024-11-30"))
    assert value == pytest.approx(0.015) and count == 2
    assert trailing_distribution_yield(dividends, 0.0, pd.Timestamp("2024-11-30"))[0] is None


def test_download_stores_distribution_yield(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import yfinance

    idx = pd.bdate_range("2024-01-01", "2024-12-31").tz_localize("Europe/Rome")
    dividends = np.zeros(len(idx))
    dividends[[60, 180]] = [0.5, 0.5]

    class DistTicker:
        history_metadata: ClassVar[dict[str, str]] = {"currency": "EUR", "longName": "Dist ETF"}

        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **_: object) -> pd.DataFrame:
            return pd.DataFrame({"Close": np.full(len(idx), 50.0), "Dividends": dividends}, idx)

    monkeypatch.setattr(yfinance, "Ticker", DistTicker)
    series, meta = download_yahoo("DIST.MI")
    assert meta.distribution_yield == pytest.approx(1.0 / 50.0)  # (0.5 + 0.5) / 50
    assert meta.distributions_12m == 2
    save_to_cache(series, meta, root=tmp_path)
    _, restored = load_from_cache("DIST.MI", root=tmp_path)  # type: ignore[misc]
    assert restored.distribution_yield == pytest.approx(0.02) and restored.distributions_12m == 2
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["DIST.MI"]["distribution_yield_12m"] == pytest.approx(0.02)


# ---------------------------------------------------------------------------
# Estimated tracking difference and asynchronous closes
# ---------------------------------------------------------------------------
def test_regression_tracking_difference_equals_cagr_gap_for_constant_drift() -> None:
    index = pd.bdate_range("2020-01-01", "2024-12-31")
    years = (index - index[0]).days.to_numpy() / 365.25
    bench = pd.Series(100 * np.exp(0.08 * years), index=index)
    etf = bench * np.exp(-0.003 * years)  # ratio drifts by -0.3% a year in log terms
    expected = (1 + (np.exp(0.08) - 1)) * np.expm1(-0.003)
    assert tracking_difference_regression(etf, bench) == pytest.approx(expected, abs=1e-9)
    assert tracking_difference(etf, bench) == pytest.approx(expected, abs=1e-9)


def test_regression_tracking_difference_ignores_endpoint_noise() -> None:
    index = pd.bdate_range("2020-01-01", "2024-12-31")
    years = (index - index[0]).days.to_numpy() / 365.25
    bench = pd.Series(100 * np.exp(0.08 * years), index=index)
    etf = bench * np.exp(-0.003 * years)
    etf.iloc[-1] *= 1.02  # last price off by 2% (e.g. different closing time)
    clean = (np.exp(0.08)) * np.expm1(-0.003)
    # the CAGR gap moves by about 0.4 points a year, the regression by far less
    assert abs(tracking_difference(etf, bench) - clean) > 0.003
    assert abs(tracking_difference_regression(etf, bench) - clean) < 0.0002


def asynchronous_returns(n: int = 600, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    bench = pd.Series(rng.normal(0.0004, 0.01, n), index=pd.bdate_range("2022-01-03", periods=n))
    synced = bench + rng.normal(0, 0.0005, n)
    # an ETF closing earlier sees part of today's move and the rest of yesterday's
    lagged = 0.4 * bench + 0.6 * bench.shift(1).fillna(0.0) + rng.normal(0, 0.0005, n)
    return pd.DataFrame({"SYNC": synced, "LATE": lagged, "IDX": bench})


def test_lagged_correlation_detects_different_closing_times() -> None:
    returns = asynchronous_returns()
    assert lagged_correlation(returns["SYNC"], returns["IDX"]) < 0.1
    assert lagged_correlation(returns["LATE"], returns["IDX"]) > 0.4
    assert asynchronous_labels(returns, "IDX", ["SYNC", "LATE"]) == ["LATE"]


def test_benchmark_table_hides_te_for_asynchronous_instruments() -> None:
    returns = asynchronous_returns()
    prices = (1 + returns).cumprod() * 100
    monthly = prices.resample("ME").last().pct_change().dropna()
    table = benchmark_table(prices, returns, monthly, "IDX", 0.0, 252, ["SYNC", "LATE"])
    assert np.isnan(table.loc["LATE", "tracking_error"])
    assert np.isnan(table.loc["LATE", "information_ratio"])
    assert table.loc["SYNC", "tracking_error"] > 0
    # monthly regression: the 40/60 split between two days averages out to a beta close to 1
    assert table.loc["LATE", "beta"] == pytest.approx(1.0, abs=0.1)
    assert "tracking_difference_reg" in [s.key for s in benchmark_specs(True)]
    assert "tracking_difference_reg" not in [s.key for s in benchmark_specs(False)]


# ---------------------------------------------------------------------------
# End-to-end: official index and CSV index in foreign currency
# ---------------------------------------------------------------------------
@pytest.fixture
def usa_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FUNDSELECTOR_CACHE_DIR", str(tmp_path))
    write_synthetic_cache(["CSSPX.MI", "VUAA.MI", "^SP500TR", "EURUSD=X"], root=tmp_path)
    return tmp_path


def test_analysis_with_official_index_benchmark(usa_cache: Path) -> None:
    selection = Selection(
        category=config.CAT_USA,
        instruments=[InstrumentRef.curated("CSSPX.MI"), InstrumentRef.curated("VUAA.MI")],
        benchmark=InstrumentRef.index("^SP500TR"),
        period="3 anni",
    )
    result = analyse(selection)
    info = result.infos["S&P 500 TR"]
    assert result.benchmark_is_index and info.is_index
    assert info.converted_from == "USD" and info.index_type == config.INDEX_GROSS_TR
    assert any("convertita in euro" in w for w in result.warnings)
    assert result.bench_notes[0] == config.INDEX_BENCHMARK_NOTE
    assert any("total return lordo" in n for n in result.bench_notes)
    assert "indice ufficiale" in result.bench_note_short
    assert result.show_estimated_td
    assert not result.bench[["tracking_difference_reg"]].isna().all().all()
    text = build_conclusion(inputs_from_analysis(result)).to_text()
    assert "indice ufficiale S&P 500 TR" in text


def test_csv_index_declared_in_dollars_is_converted(usa_cache: Path) -> None:
    index_usd = make_synthetic_series("2018-01-01", pd.Timestamp.today(), 0.08, 0.15, seed=5)
    selection = Selection(
        category=config.CAT_USA,
        instruments=[InstrumentRef.curated("CSSPX.MI"), InstrumentRef.curated("VUAA.MI")],
        benchmark=InstrumentRef.csv("MSCI USA NR"),
        csv_series={"MSCI USA NR": index_usd},
        csv_meta={"MSCI USA NR": {"currency": "USD", "series_type": config.INDEX_NET_TR}},
    )
    result = analyse(selection)
    info = result.infos["MSCI USA NR"]
    assert info.is_user_data and info.is_index and info.converted_from == "USD"
    assert info.currency == "EUR (convertita da USD)"
    assert any("total return netto" in n for n in result.bench_notes)
    other = Selection(**{**selection.__dict__, "csv_meta": {}})
    assert other.cache_key() != selection.cache_key()


def test_price_index_note_warns_about_dividends(usa_cache: Path) -> None:
    price_index = make_synthetic_series("2018-01-01", pd.Timestamp.today(), 0.06, 0.15, seed=6)
    selection = Selection(
        category=config.CAT_USA,
        instruments=[InstrumentRef.curated("CSSPX.MI"), InstrumentRef.curated("VUAA.MI")],
        benchmark=InstrumentRef.csv("S&P 500 prezzo"),
        csv_series={"S&P 500 prezzo": price_index},
        csv_meta={"S&P 500 prezzo": {"currency": "EUR", "series_type": config.INDEX_PRICE}},
    )
    result = analyse(selection)
    assert result.infos["S&P 500 prezzo"].converted_from is None
    assert any("non include i dividendi" in n for n in result.bench_notes)


def test_persistence_keeps_csv_metadata_and_index_mode() -> None:
    fund = pd.Series(
        [100.0, 101.0, 102.0], index=pd.DatetimeIndex(["2024-01-31", "2024-02-29", "2024-03-29"])
    )
    state = {
        "p_category": config.CAT_USA,
        "p_labels": ["CSSPX", "VUAA"],
        "p_bench_mode": "indice",
        "p_bench_label": "MSCI USA NR",
        "p_period": "5 anni",
        "p_custom": {"MSCI USA NR": InstrumentRef.csv("MSCI USA NR")},
        "p_csv_series": {"MSCI USA NR": fund},
        "p_csv_meta": {"MSCI USA NR": {"currency": "USD", "series_type": config.INDEX_NET_TR}},
    }
    restored = config_from_json(config_to_json(state))
    assert restored["p_bench_mode"] == "indice"
    assert restored["p_csv_meta"]["MSCI USA NR"]["currency"] == "USD"
    payload = json.loads(config_to_json(state))
    payload["csv_meta"]["MSCI USA NR"]["currency"] = "BTC"
    with pytest.raises(ValueError, match="Valuta non supportata"):
        config_from_json(json.dumps(payload))
    payload["csv_meta"]["MSCI USA NR"] = {"currency": "EUR", "series_type": "Altro"}
    with pytest.raises(ValueError, match="Tipo di serie"):
        config_from_json(json.dumps(payload))
    payload["csv_meta"] = {}
    payload["state"]["p_bench_mode"] = "magico"
    with pytest.raises(ValueError, match="Modalità del benchmark"):
        config_from_json(json.dumps(payload))
    assert SERIES_FUND in ("Fondo o ETF (valore quota)",)


# ---------------------------------------------------------------------------
# Italian taxation in the cost simulator
# ---------------------------------------------------------------------------
NO_STAMP = TaxParams(stamp_duty=0.0)


def test_effective_rate_with_white_list_share() -> None:
    assert TaxParams().effective_rate == pytest.approx(0.26)
    assert TaxParams(whitelist_share=1.0).effective_rate == pytest.approx(0.125)
    # half in white-list government bonds: 0.26 * 0.5 + 0.125 * 0.5 = 0.1925
    assert TaxParams(whitelist_share=0.5).effective_rate == pytest.approx(0.1925)


def test_capital_gain_tax_on_final_sale() -> None:
    params = CostParams(10_000.0, 0.0, 10, 0.05, tax=NO_STAMP)
    res = simulate(params)
    gross = 10_000 * 1.05**10  # 16,288.95
    assert res.final_pre_tax == pytest.approx(gross)
    # tax = 26% of the gain: 0.26 * 6,288.95 = 1,635.12
    assert res.final_net == pytest.approx(gross - 0.26 * (gross - 10_000))
    assert res.tax_impact == pytest.approx(0.26 * (gross - 10_000))


def test_stamp_duty_alone_and_no_tax_on_losses() -> None:
    res = simulate(CostParams(10_000.0, 0.0, 1, 0.0, tax=TaxParams()))
    # 0.2% a year withdrawn monthly: 10,000 * (1 - 0.002/12)^12; no gain, so no capital gain tax
    expected = 10_000 * (1 - 0.002 / 12) ** 12
    assert res.final_net == pytest.approx(expected)
    assert res.taxes_paid == pytest.approx(10_000 - expected)
    loss = simulate(CostParams(10_000.0, 0.0, 3, -0.05, tax=NO_STAMP))
    assert loss.final_net == pytest.approx(10_000 * 0.95**3)  # losses are not taxed (nor credited)


def test_untaxed_distributions_equal_accumulation() -> None:
    acc = simulate(CostParams(10_000.0, 100.0, 15, 0.06))
    dist = simulate(CostParams(10_000.0, 100.0, 15, 0.06, distribution_yield=0.03))
    assert dist.final_net == pytest.approx(acc.final_net)


def test_taxed_distributions_with_zero_growth() -> None:
    # g = 0: each month the position shrinks by the tax on d/12 of it: C (1 - t d / 12)^12
    res = simulate(CostParams(10_000.0, 0.0, 1, 0.0, distribution_yield=0.04, tax=NO_STAMP))
    assert res.final_net == pytest.approx(10_000 * (1 - 0.26 * 0.04 / 12) ** 12)


def test_distributing_share_class_pays_tax_earlier() -> None:
    base = CostParams(10_000.0, 0.0, 20, 0.05, ter=0.002, spread_bps=10, tax=TaxParams())
    table, _ = compare(
        {"ACC": base, "DIST": CostParams(**{**base.__dict__, "distribution_yield": 0.02})}
    )
    assert table.index.tolist() == ["ACC", "DIST"]
    assert table.loc["DIST", "breakeven"] > 0
    for label in table.index:
        row = table.loc[label]
        assert row["final_gross"] - row["final_pre_tax"] == pytest.approx(row["cost_impact"])
        assert row["final_pre_tax"] - row["final_net"] == pytest.approx(row["tax_impact"])


def test_no_taxation_keeps_previous_results() -> None:
    res = simulate(CostParams(10_000.0, 0.0, 10, 0.05, ter=0.002))
    assert res.tax_impact == 0.0 and res.taxes_paid == 0.0
    assert res.final_net == pytest.approx(10_000 * (1.05 * 0.998) ** 10)
