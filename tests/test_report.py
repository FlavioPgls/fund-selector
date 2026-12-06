"""The PDF sheet keeps its four-page layout in the heaviest configuration."""

from __future__ import annotations

import io
from pathlib import Path

from pypdf import PdfReader

from fundselector import config
from fundselector.analysis import InstrumentRef, Selection, analyse
from fundselector.conclusion import build_conclusion, inputs_from_analysis
from fundselector.costs import CostParams, TaxParams, compare
from fundselector.report import ReportInputs, build_report

FIVE = ("VWCE.MI", "ACWI.MI", "VWRL.MI", "SWDA.MI", "XDWD.MI")


def _report(synthetic_cache: Path, taxed: bool, notes: str) -> PdfReader:
    refs = [InstrumentRef.curated(t) for t in FIVE]
    result = analyse(Selection(config.CAT_WORLD_ALL, refs, refs[0], period="Massimo comune"))
    params = {
        label: CostParams(
            initial=10_000,
            monthly=100,
            years=20,
            gross_return=0.05,
            ter=result.infos[label].ter or 0.0,
            spread_bps=10,
            distribution_yield=0.015 if taxed else 0.0,
            tax=TaxParams() if taxed else None,
        )
        for label in result.labels
    }
    table, sims = compare(params)
    assumptions = "10.000 € iniziali, PAC 100 €/mese, orizzonte 20 anni"
    conclusion = build_conclusion(inputs_from_analysis(result, table, assumptions, taxed=taxed))
    pdf = build_report(
        ReportInputs(
            result,
            conclusion.to_text(),
            notes,
            table,
            assumptions,
            {label: sim.path for label, sim in sims.items()},
            taxed=taxed,
        )
    )
    return PdfReader(io.BytesIO(pdf))


def test_five_instruments_with_taxes_fit_four_pages(synthetic_cache: Path) -> None:
    notes = "Nota dell'analista su più righe. " * 6
    reader = _report(synthetic_cache, taxed=True, notes=notes)
    assert len(reader.pages) == 4
    last = " ".join(reader.pages[3].extract_text().split())  # justified text: extra spaces
    assert "Robustezza rispetto al periodo" in last
    assert "Fund Selector è uno strumento dimostrativo" in last  # disclaimer on page 4
    third = reader.pages[2].extract_text()
    assert "Impatto imposte" in third


def test_synthetic_data_are_labelled_on_every_page(synthetic_cache: Path) -> None:
    reader = _report(synthetic_cache, taxed=False, notes="")
    assert len(reader.pages) == 4
    for page in reader.pages:
        assert config.SYNTHETIC_LABEL in page.extract_text()
