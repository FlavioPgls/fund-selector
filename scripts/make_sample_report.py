"""Generate ``docs/sample_report.pdf`` (and the Excel export) for the example comparison.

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
from fundselector.analysis import InstrumentRef, Selection, analyse
from fundselector.conclusion import build_conclusion, inputs_from_analysis
from fundselector.costs import CostParams, compare
from fundselector.export import build_workbook
from fundselector.formatting import fmt_eur, fmt_pct
from fundselector.report import ReportInputs, build_report


def main() -> int:
    refs = [InstrumentRef.curated(i.ticker) for i in config.instruments_in(config.EXAMPLE_CATEGORY)]
    selection = Selection(
        category=config.EXAMPLE_CATEGORY,
        instruments=refs,
        benchmark=refs[0],
        period=config.EXAMPLE_PERIOD,
        risk_free=config.DEFAULT_RISK_FREE,
    )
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
        )
        for label in result.labels
    }
    cost_table, sims = compare(params)
    assumptions = (
        f"{fmt_eur(config.DEFAULT_INITIAL_INVESTMENT, 0)} iniziali, orizzonte "
        f"{config.DEFAULT_HORIZON_YEARS} anni, rendimento lordo ipotizzato "
        f"{fmt_pct(config.DEFAULT_GROSS_RETURN)}"
    )
    conclusion = build_conclusion(inputs_from_analysis(result, cost_table, assumptions))
    pdf = build_report(
        ReportInputs(
            result=result,
            conclusion_text=conclusion.to_text(),
            notes=(
                "Scheda di esempio generata automaticamente da scripts/make_sample_report.py "
                "con le impostazioni predefinite dell'applicazione."
            ),
            cost_table=cost_table,
            cost_assumptions=assumptions,
            cost_paths={label: sims[label].path for label in result.labels},
            generated_at=datetime.now(),
        )
    )
    out = config.DOCS_DIR / "sample_report.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pdf)
    xlsx = config.DOCS_DIR / "sample_tables.xlsx"
    xlsx.write_bytes(build_workbook(result, cost_table, assumptions))
    print(f"Scritto {out} ({len(pdf) / 1024:.0f} KB) e {xlsx}")
    print(f"Periodo {result.period_text()}, strumenti {', '.join(result.labels)}")
    if result.uses_synthetic:
        print(
            f"ATTENZIONE: {config.SYNTHETIC_LABEL}. Il PDF riporta l'avviso su ogni pagina. "
            "Eseguire scripts/refresh_data.py e rigenerare prima di pubblicare."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
