"""Excel export of the analysis tables (openpyxl), with tidy formatting."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from fundselector import config
from fundselector.analysis import AnalysisResult
from fundselector.benchmark import benchmark_specs
from fundselector.metrics import METRIC_SPECS

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
PCT = "0.00%"
RATIO = "0.00"
EUR = '#,##0 "€"'
DATE = "DD/MM/YYYY"


def _write(ws: Worksheet, frame: pd.DataFrame, formats: dict[str, str] | None = None) -> None:
    """Write a frame with the index as first column, styled header and number formats."""
    headers = [frame.index.name or "", *[str(c) for c in frame.columns]]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for idx, row in frame.iterrows():
        values = [idx.to_pydatetime() if isinstance(idx, pd.Timestamp) else idx]
        for v in row.tolist():
            if isinstance(v, pd.Timestamp):
                values.append(v.to_pydatetime())
            elif v is None or (isinstance(v, float) and pd.isna(v)):
                values.append(None)
            else:
                values.append(v)
        ws.append(values)
    for col_idx, column in enumerate(frame.columns, start=2):
        fmt = (formats or {}).get(str(column))
        if fmt:
            for (cell,) in ws.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx):
                cell.number_format = fmt
    for col_idx in range(1, len(headers) + 1):
        width = max(len(str(c.value or "")) for c in ws[get_column_letter(col_idx)])
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(12, width + 2), 60)
    ws.freeze_panes = "B2"


def _spec_formats(specs: tuple) -> dict[str, str]:
    mapping = {"pct": PCT, "ratio": RATIO, "date": DATE, "days": "0"}
    return {spec.label: mapping[spec.kind] for spec in specs}


def build_workbook(
    result: AnalysisResult,
    cost_table: pd.DataFrame | None = None,
    cost_assumptions: str | None = None,
    taxed: bool = False,
) -> bytes:
    """Return an .xlsx file with reference data, metrics, benchmark, calendar, costs, prices."""
    wb = Workbook()
    info = wb.active
    assert info is not None
    info.title = "Info"
    rows = [
        ("Fund Selector", "Esportazione delle tabelle di analisi"),
        ("Generato il", datetime.now().strftime("%d/%m/%Y %H:%M")),
        ("Categoria", result.selection.category),
        ("Periodo", result.period_text()),
        (
            "Benchmark (indice ufficiale)" if result.benchmark_is_index else "Benchmark (proxy)",
            result.benchmark,
        ),
        ("Tasso privo di rischio (ipotesi)", result.selection.risk_free),
        ("Fonte", config.SYNTHETIC_LABEL if result.uses_synthetic else config.DATA_SOURCE),
        ("Avvertenza", config.DISCLAIMER),
    ]
    for row in rows:
        info.append(row)
    info["B6"].number_format = PCT
    info.column_dimensions["A"].width = 32
    info.column_dimensions["B"].width = 110
    for cell in info["B"]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    info["A1"].font = Font(bold=True, size=14, color="1F3A5F")

    reference = pd.DataFrame(
        {
            label: {
                "Nome": i.name,
                "Fonte dati": i.source_label,
                "Emittente": i.instrument.issuer if i.instrument else (i.issuer or i.provider),
                "ISIN (da verificare)": i.instrument.isin if i.instrument else "",
                "TER indicativo": i.ter,
                "Fonte anagrafica": (
                    "justETF (05/12/2026)"
                    if i.instrument
                    else "Yahoo Finance (non verificata)"
                    if i.is_custom_ticker
                    else ""
                ),
                "Proventi": i.instrument.distribution if i.instrument else "",
                "Indice": i.instrument.index if i.instrument else i.kind_label,
                "Valuta": i.currency,
                "Replica": i.instrument.replication if i.instrument else "",
                "Inizio storia": result.first_dates[label],
            }
            for label, i in result.infos.items()
        }
    ).T
    reference.index.name = "Strumento"
    _write(wb.create_sheet("Anagrafica"), reference, {"TER indicativo": PCT, "Inizio storia": DATE})

    metrics = result.metrics[[s.key for s in METRIC_SPECS]].copy()
    metrics.columns = [s.label for s in METRIC_SPECS]
    metrics.index.name = "Strumento"
    _write(wb.create_sheet("Metriche"), metrics, _spec_formats(METRIC_SPECS))

    specs = benchmark_specs(result.show_estimated_td)
    bench = result.bench[[s.key for s in specs]].copy()
    bench.columns = [s.label for s in specs]
    bench.index.name = "Strumento"
    _write(wb.create_sheet("Benchmark"), bench, _spec_formats(specs))

    calendar = result.calendar.copy()
    calendar.index = [
        f"{y}{' (parziale)' if result.partial_years.get(int(y)) else ''}" for y in calendar.index
    ]
    calendar.index.name = "Anno"
    _write(wb.create_sheet("Anni solari"), calendar, dict.fromkeys(map(str, calendar.columns), PCT))

    if cost_table is not None:
        costs = cost_table.rename(
            columns={
                "ter": "TER",
                "contributed": "Capitale versato",
                "final_gross": "Valore senza costi",
                "final_net": "Valore finale netto",
                "costs_paid": "Costi pagati",
                "cost_impact": "Impatto totale costi",
                "cost_impact_pct": "Impatto % su lordo",
                "gap_vs_best": "Differenza vs migliore",
                "breakeven": "Break-even annuo",
                "final_pre_tax": "Valore prima delle imposte",
                "taxes_paid": "Imposte pagate",
                "tax_impact": "Impatto imposte",
            }
        )
        if not taxed:
            costs = costs.drop(
                columns=["Valore prima delle imposte", "Imposte pagate", "Impatto imposte"]
            )
        costs.index.name = "Strumento"
        ws = wb.create_sheet("Costi")
        _write(
            ws,
            costs,
            {
                "TER": PCT,
                "Impatto % su lordo": PCT,
                "Break-even annuo": PCT,
                **dict.fromkeys(
                    ["Capitale versato", "Valore senza costi", "Valore finale netto", "Costi pagati",
                     "Impatto totale costi", "Differenza vs migliore", "Valore prima delle imposte",
                     "Imposte pagate", "Impatto imposte"],
                    EUR,
                ),
            },
        )  # fmt: skip
        ws.append([])
        ws.append(["Ipotesi", cost_assumptions or ""])

    prices = result.prices / result.prices.iloc[0] * 100
    prices.index.name = "Data"
    _write(
        wb.create_sheet("Performance base 100"),
        prices,
        dict.fromkeys(map(str, prices.columns), "0.00"),
    )
    sheet = wb["Performance base 100"]
    for (cell,) in sheet.iter_rows(min_row=2, min_col=1, max_col=1):
        cell.number_format = DATE

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
