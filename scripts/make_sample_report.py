"""Generate the example PDF sheets and Excel export in ``docs/``.

* ``sample_report.pdf`` and ``sample_tables.xlsx``: the example comparison of the home
  page (World incl. emerging markets, ETF proxy benchmark, default assumptions);
* ``sample_report_sp500_index.pdf``: three S&P 500 ETFs against the official S&P 500
  Total Return index converted to euro, with Italian taxation in the cost simulator.

Usage::

    python scripts/make_sample_report.py

Uses the local cache (run ``scripts/refresh_data.py`` first). If the cache contains
synthetic data, the PDF carries the "DATI SINTETICI DI ESEMPIO" banner on every page
and the script says so.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fundselector import config
from fundselector.analysis import AnalysisResult, InstrumentRef, Selection, analyse
from fundselector.conclusion import build_conclusion, inputs_from_analysis
from fundselector.costs import CostParams, TaxParams, compare
from fundselector.export import build_workbook
from fundselector.formatting import fmt_eur, fmt_pct
from fundselector.report import ReportInputs, build_report


def build_sample(
    selection: Selection, taxed: bool, notes: str
) -> tuple[bytes, bytes, AnalysisResult]:
    """PDF and Excel bytes for one comparison with the default cost assumptions."""
    result = analyse(selection)
    params = {
        label: CostParams(
            initial=config.DEFAULT_INITIAL_INVESTMENT,
            monthly=config.DEFAULT_MONTHLY_CONTRIBUTION,
            years=config.DEFAULT_HORIZON_YEARS,
            gross_return=config.DEFAULT_GROSS_RETURN,
            ter=result.infos[label].ter or 0.0,
            trade_fee=config.DEFAULT_TRADE_FEE_EUR,
            spread_bps=config.DEFAULT_SPREAD_BPS,
            distribution_yield=(result.infos[label].distribution_yield or 0.0) if taxed else 0.0,
            tax=TaxParams() if taxed else None,
        )
        for label in result.labels
    }
    cost_table, sims = compare(params)
    assumptions = (
        f"{fmt_eur(config.DEFAULT_INITIAL_INVESTMENT, 0)} iniziali, orizzonte "
        f"{config.DEFAULT_HORIZON_YEARS} anni, rendimento lordo ipotizzato "
        f"{fmt_pct(config.DEFAULT_GROSS_RETURN)}"
    )
    if taxed:
        assumptions += ", fiscalità italiana inclusa (persona fisica, regime amministrato)"
    conclusion = build_conclusion(
        inputs_from_analysis(result, cost_table, assumptions, taxed=taxed)
    )
    pdf = build_report(
        ReportInputs(
            result=result,
            conclusion_text=conclusion.to_text(),
            notes=notes,
            cost_table=cost_table,
            cost_assumptions=assumptions,
            cost_paths={label: sims[label].path for label in result.labels},
            generated_at=datetime.now(),
            taxed=taxed,
        )
    )
    return pdf, build_workbook(result, cost_table, assumptions, taxed=taxed), result


def main() -> int:
    refs = [InstrumentRef.curated(i.ticker) for i in config.instruments_in(config.EXAMPLE_CATEGORY)]
    world = Selection(
        category=config.EXAMPLE_CATEGORY,
        instruments=refs,
        benchmark=refs[0],
        period=config.EXAMPLE_PERIOD,
        risk_free=config.DEFAULT_RISK_FREE,
    )
    usa = Selection(
        category=config.CAT_USA,
        instruments=[
            InstrumentRef.curated(i.ticker) for i in config.instruments_in(config.CAT_USA)
        ],
        benchmark=InstrumentRef.index(config.INDICES[0].ticker),
        period=config.EXAMPLE_PERIOD,
        risk_free=config.DEFAULT_RISK_FREE,
    )
    samples = (
        (
            "sample_report.pdf",
            "sample_tables.xlsx",
            world,
            False,
            "Scheda di esempio generata automaticamente da scripts/make_sample_report.py con le "
            "impostazioni predefinite dell'applicazione.",
        ),
        (
            "sample_report_sp500_index.pdf",
            None,
            usa,
            True,
            "Scheda di esempio generata automaticamente da scripts/make_sample_report.py: tre ETF "
            "sull'S&P 500 confrontati con l'indice ufficiale S&P 500 Total Return convertito in "
            "euro, con la fiscalità italiana inclusa nel simulatore.",
        ),
    )
    config.DOCS_DIR.mkdir(parents=True, exist_ok=True)
    synthetic = False
    for pdf_name, xlsx_name, selection, taxed, notes in samples:
        pdf, xlsx, result = build_sample(selection, taxed, notes)
        out = config.DOCS_DIR / pdf_name
        out.write_bytes(pdf)
        print(f"Scritto {out} ({len(pdf) / 1024:.0f} KB)")
        if xlsx_name:
            (config.DOCS_DIR / xlsx_name).write_bytes(xlsx)
            print(f"Scritto {config.DOCS_DIR / xlsx_name}")
        print(f"  periodo {result.period_text()}, strumenti {', '.join(result.labels)}")
        synthetic = synthetic or result.uses_synthetic
    if synthetic:
        print(
            f"ATTENZIONE: {config.SYNTHETIC_LABEL}. Il PDF riporta l'avviso su ogni pagina. "
            "Eseguire scripts/refresh_data.py e rigenerare prima di pubblicare."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
