"""End-to-end analysis pipeline on SYNTHETIC cached series (no network)."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from fundselector import config
from fundselector.analysis import InstrumentRef, Selection, analyse
from fundselector.data import DataError, make_synthetic_series


def world_selection(**overrides: object) -> Selection:
    base = {
        "category": config.CAT_WORLD_DEV,
        "instruments": [InstrumentRef.curated(t) for t in ("SWDA.MI", "XDWD.MI", "SWRD.MI")],
        "benchmark": InstrumentRef.curated("SWDA.MI"),
        "period": "5 anni",
    }
    base.update(overrides)
    return Selection(**base)  # type: ignore[arg-type]


def test_full_analysis_on_synthetic_cache(synthetic_cache: Path) -> None:
    result = analyse(world_selection())
    assert result.labels == ["SWDA", "XDWD", "SWRD"]
    assert not result.benchmark_is_external
    assert result.uses_synthetic  # the synthetic source must be detectable for the banner
    assert result.periods_per_year == 252
    assert 4.9 < result.years <= 5.01
    assert result.bench.loc["SWDA"].isna().all()
    assert result.metrics.loc["XDWD", "volatility"] > 0
    assert set(result.correlation.columns) == {"SWDA", "XDWD", "SWRD"}
    assert result.data_updated_at is not None


def test_external_benchmark_and_csv_fund(synthetic_cache: Path) -> None:
    fund = make_synthetic_series("2019-01-01", pd.Timestamp.today(), 0.04, 0.12, seed=11)
    selection = world_selection(
        instruments=[InstrumentRef.curated("XDWD.MI"), InstrumentRef.csv("Fondo Alfa")],
        benchmark=InstrumentRef.curated("SWDA.MI"),
        csv_series={"Fondo Alfa": fund},
        period="Massimo comune",
    )
    result = analyse(selection)
    assert result.benchmark_is_external
    assert result.all_columns == ["XDWD", "Fondo Alfa", "SWDA"]
    assert result.infos["Fondo Alfa"].is_user_data
    assert result.uses_user_data
    assert result.infos["Fondo Alfa"].source_label == config.USER_DATA_LABEL
    assert not result.bench.loc["Fondo Alfa"].isna().any()


def test_short_custom_period_warns(synthetic_cache: Path) -> None:
    end = pd.Timestamp.today().normalize() - pd.Timedelta(days=10)
    selection = world_selection(
        period="Personalizzato",
        custom_start=(end - pd.Timedelta(days=150)).date(),
        custom_end=end.date(),
    )
    result = analyse(selection)
    assert any("inferiore a 12 mesi" in w for w in result.warnings)


def test_custom_start_before_common_period_is_reported(synthetic_cache: Path) -> None:
    result = analyse(world_selection(period="Personalizzato", custom_start=date(2000, 1, 1)))
    assert any("precede il periodo comune" in w for w in result.warnings)


def test_monthly_csv_switches_frequency(synthetic_cache: Path) -> None:
    dates = pd.date_range("2020-01-31", pd.Timestamp.today(), freq="BME")
    fund = pd.Series(range(100, 100 + len(dates)), index=dates, dtype=float)
    selection = world_selection(
        instruments=[InstrumentRef.curated("SWDA.MI"), InstrumentRef.csv("Mensile")],
        csv_series={"Mensile": fund},
        period="Massimo comune",
    )
    result = analyse(selection)
    assert result.periods_per_year == 12
    assert any("frequenza mensile" in w for w in result.warnings)


def test_missing_csv_series_raises_user_error(synthetic_cache: Path) -> None:
    selection = world_selection(instruments=[InstrumentRef.csv("Sparito")], csv_series={})
    with pytest.raises(DataError, match="ricarica il CSV"):
        analyse(selection)


def test_cache_key_changes_with_inputs() -> None:
    a = world_selection()
    b = world_selection(risk_free=0.03)
    assert a.cache_key() != b.cache_key()
    assert a.cache_key() == world_selection().cache_key()
