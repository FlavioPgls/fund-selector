"""Market regimes (hand-computed) and the Excel export (structure, formats, synthetic flag)."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from fundselector import config
from fundselector.analysis import InstrumentRef, Selection, analyse
from fundselector.costs import CostParams, compare
from fundselector.export import build_workbook
from fundselector.regimes import regime_summary, worst_benchmark_months


def monthly_frame() -> pd.DataFrame:
    index = pd.period_range("2024-01", periods=4, freq="M").to_timestamp("M")
    return pd.DataFrame(
        {"BMK": [0.02, -0.03, 0.04, -0.01], "A": [0.03, -0.02, 0.05, -0.02]}, index=index
    )


def test_regime_summary_by_hand() -> None:
    table = regime_summary(monthly_frame(), "BMK", ["A"])
    row = table.loc["A"]
    assert row["Mesi di rialzo"] == 2 and row["Mesi di ribasso"] == 2
    assert row["Media nei rialzi"] == pytest.approx((0.03 + 0.05) / 2)
    assert row["Scarto medio nei rialzi"] == pytest.approx(0.01)
    assert row["Media nei ribassi"] == pytest.approx((-0.02 - 0.02) / 2)
    assert row["Scarto medio nei ribassi"] == pytest.approx((0.01 - 0.01) / 2)


def test_regime_summary_without_down_months() -> None:
    frame = monthly_frame().clip(lower=0.001)
    row = regime_summary(frame, "BMK", ["A"]).loc["A"]
    assert row["Mesi di ribasso"] == 0 and pd.isna(row["Media nei ribassi"])


def test_worst_benchmark_months_order_and_columns() -> None:
    worst = worst_benchmark_months(monthly_frame(), "BMK", ["BMK", "A"], n=2)
    assert list(worst.columns) == ["BMK", "A"]
    assert worst["BMK"].tolist() == pytest.approx([-0.03, -0.01])


@pytest.fixture
def world_result(synthetic_cache: Path):  # type: ignore[no-untyped-def]
    refs = [InstrumentRef.curated(t) for t in ("VWCE.MI", "ACWI.MI", "VWRL.MI")]
    return analyse(Selection(config.CAT_WORLD_ALL, refs, refs[0], period="3 anni"))


def test_workbook_sheets_values_and_formats(world_result) -> None:  # type: ignore[no-untyped-def]
    params = {
        label: CostParams(initial=10_000, monthly=0, years=10, gross_return=0.05, ter=0.002)
        for label in world_result.labels
    }
    table, _ = compare(params)
    data = build_workbook(world_result, table, "ipotesi di prova")
    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == [
        "Info",
        "Anagrafica",
        "Metriche",
        "Benchmark",
        "Anni solari",
        "Costi",
        "Performance base 100",
    ]
    info_text = " ".join(str(c.value) for row in wb["Info"].iter_rows() for c in row if c.value)
    assert config.SYNTHETIC_LABEL in info_text  # the synthetic cache must be declared
    metrics = wb["Metriche"]
    header = [c.value for c in metrics[1]]
    cagr_col = header.index("Rendimento annualizzato (CAGR)") + 1
    cell = metrics.cell(row=2, column=cagr_col)
    assert cell.value == pytest.approx(world_result.metrics.iloc[0]["cagr"])
    assert "%" in cell.number_format  # stored as a number, displayed as a percentage
    prices = wb["Performance base 100"]
    assert prices.cell(row=2, column=2).value == pytest.approx(100.0)


def test_workbook_without_costs(world_result) -> None:  # type: ignore[no-untyped-def]
    wb = load_workbook(io.BytesIO(build_workbook(world_result)))
    assert "Costi" not in wb.sheetnames
