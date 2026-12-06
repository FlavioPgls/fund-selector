"""PDF comparison sheet (fpdf2) with matplotlib charts.

Layout (A4 portrait):
1. Summary and compared instruments (reference data with indicative TER).
2. Metrics table, cumulative performance, drawdown, risk/return.
3. Benchmark comparison and impact of costs.
4. Conclusion, personal notes, methodology in brief, limits and disclaimer.

No bank or asset-manager logos are used: the header only reads "Fund Selector".
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import matplotlib
import pandas as pd
from fpdf import FPDF, FontFace
from fpdf.enums import TableBordersLayout, XPos, YPos
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from fundselector import config
from fundselector.analysis import AnalysisResult
from fundselector.benchmark import benchmark_specs
from fundselector.charts import SeriesStyle, build_styles
from fundselector.conclusion import SECTION_HEADINGS
from fundselector.formatting import (
    display_decimals,
    fmt_date,
    fmt_datetime,
    fmt_eur,
    fmt_number,
    fmt_pct,
    fmt_ter,
    format_metric,
)
from fundselector.metrics import METRIC_SPECS, drawdown_series, rank_groups

NAVY_RGB = (31, 58, 95)
TEXT_RGB = (27, 36, 48)
MUTED_RGB = (91, 102, 117)
LIGHT_RGB = (242, 244, 247)
RED_RGB = (181, 82, 75)
FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
logging.getLogger("fontTools").setLevel(logging.WARNING)  # silence font subsetting

_MPL_RC = {
    "font.family": "DejaVu Sans",
    "font.size": 7.5,
    "axes.titlesize": 8.5,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.titlecolor": "#1F3A5F",
    "axes.edgecolor": "#9AA4B2",
    "axes.grid": True,
    "grid.color": "#E3E7ED",
    "grid.linewidth": 0.6,
    "legend.fontsize": 6.5,
    "legend.frameon": False,
}
_DASHES = {
    "solid": "-",
    "dot": ":",
    "dash": "--",
    "dashdot": "-.",
    "longdash": (0, (8, 3)),
    "longdashdot": (0, (8, 3, 2, 3)),
}
_MARKERS = {
    "circle": "o",
    "square": "s",
    "diamond": "D",
    "triangle-up": "^",
    "cross": "P",
    "x": "X",
}


MAX_PDF_WARNINGS = 5
PAGE_BOTTOM = 281.0  # mm: last usable line above the footer
MIN_CHART_H = 34.0
READING_GUIDE_MAX_Y = 238.0  # mm: below this the four-bullet guide still fits on page 1


@dataclass
class ReportInputs:
    """Everything the PDF needs beyond the analysis itself."""

    result: AnalysisResult
    conclusion_text: str
    notes: str = ""
    cost_table: pd.DataFrame | None = None
    cost_assumptions: str | None = None
    cost_paths: dict[str, pd.DataFrame] | None = None
    generated_at: datetime | None = None
    taxed: bool = False


# ---------------------------------------------------------------------------
# Matplotlib charts (PNG in memory)
# ---------------------------------------------------------------------------
def _pct_axis(decimals: int = 0) -> FuncFormatter:
    return FuncFormatter(lambda v, _: fmt_pct(v, decimals))


def _num_axis(decimals: int = 0) -> FuncFormatter:
    return FuncFormatter(lambda v, _: fmt_number(v, decimals))


def _date_axis(ax: object) -> None:
    import matplotlib.dates as mdates

    # explicit locators (AutoDateLocator warns on some spans): about 4-8 ticks per chart
    low, high = ax.get_xlim()  # type: ignore[attr-defined]
    years = (high - low) / 365.25
    if years <= 1.5:
        locator: mdates.DateLocator = mdates.MonthLocator(bymonth=(1, 4, 7, 10))
    elif years <= 4:
        locator = mdates.MonthLocator(bymonth=(1, 7))
    else:
        locator = mdates.YearLocator(max(1, round(years / 7)))
    ax.xaxis.set_major_locator(locator)  # type: ignore[attr-defined]
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))  # type: ignore[attr-defined]


def _render(fig: Figure) -> io.BytesIO:
    buffer = io.BytesIO()
    FigureCanvasAgg(fig)
    fig.savefig(buffer, format="png", dpi=220)
    buffer.seek(0)
    return buffer


def _new_figure(width_mm: float, height_mm: float) -> tuple[Figure, object]:
    with matplotlib.rc_context(_MPL_RC):
        fig = Figure(figsize=(width_mm / 25.4, height_mm / 25.4), layout="constrained")
        ax = fig.add_subplot(111)
    return fig, ax


def _outside_legend(fig: Figure, ax: object, ncols: int) -> None:
    """Place the legend above the plot area (never on top of the data)."""
    handles, labels = ax.get_legend_handles_labels()  # type: ignore[attr-defined]
    fig.legend(handles, labels, loc="outside upper center", ncols=ncols)


def _plot_lines(ax: object, frame: pd.DataFrame, styles: dict[str, SeriesStyle]) -> None:
    for column in frame.columns:
        style = styles[column]
        ax.plot(  # type: ignore[attr-defined]
            frame.index,
            frame[column].to_numpy(),
            color=style.color,
            linestyle=_DASHES.get(style.dash, "-"),
            linewidth=1.1,
            label=style.name,
        )


def chart_performance(
    result: AnalysisResult, styles: dict[str, SeriesStyle], w: float, h: float
) -> io.BytesIO:
    with matplotlib.rc_context(_MPL_RC):
        fig, ax = _new_figure(w, h)
        rebased = result.prices / result.prices.iloc[0] * 100
        _plot_lines(ax, rebased, styles)
        ax.yaxis.set_major_formatter(_num_axis(0))  # type: ignore[attr-defined]
        _date_axis(ax)
        _outside_legend(fig, ax, len(rebased.columns))
        return _render(fig)


def chart_drawdown(
    result: AnalysisResult, styles: dict[str, SeriesStyle], w: float, h: float
) -> io.BytesIO:
    with matplotlib.rc_context(_MPL_RC):
        fig, ax = _new_figure(w, h)
        _plot_lines(ax, drawdown_series(result.prices), styles)
        ax.yaxis.set_major_formatter(_pct_axis())  # type: ignore[attr-defined]
        _date_axis(ax)
        _outside_legend(fig, ax, len(result.prices.columns))
        return _render(fig)


def chart_risk_return(
    result: AnalysisResult, styles: dict[str, SeriesStyle], w: float, h: float
) -> io.BytesIO:
    with matplotlib.rc_context(_MPL_RC):
        fig, ax = _new_figure(w, h)
        for label in result.metrics.index:
            style = styles[label]
            x, y = result.metrics.loc[label, "volatility"], result.metrics.loc[label, "cagr"]
            ax.scatter(  # type: ignore[attr-defined]
                [x],
                [y],
                s=45,
                color=style.color,
                marker=_MARKERS.get(style.symbol, "o"),
                zorder=3,
                label=label,
            )
        ax.set_xlabel("Volatilità annualizzata")  # type: ignore[attr-defined]
        ax.set_ylabel("CAGR")  # type: ignore[attr-defined]
        ax.xaxis.set_major_formatter(_pct_axis(2))  # type: ignore[attr-defined]
        ax.yaxis.set_major_formatter(_pct_axis(2))  # type: ignore[attr-defined]
        ax.xaxis.set_major_locator(MaxNLocator(4))  # type: ignore[attr-defined]
        ax.yaxis.set_major_locator(MaxNLocator(5))  # type: ignore[attr-defined]
        ax.margins(0.25)  # type: ignore[attr-defined]
        _outside_legend(fig, ax, min(3, len(result.metrics.index)))
        return _render(fig)


def chart_relative(
    result: AnalysisResult, styles: dict[str, SeriesStyle], w: float, h: float
) -> io.BytesIO:
    with matplotlib.rc_context(_MPL_RC):
        fig, ax = _new_figure(w, h)
        frame, _ = result.relative_frame()
        _plot_lines(ax, frame, styles)
        ax.axhline(100, color="#9AA4B2", linewidth=0.8, label=f"{result.benchmark} (= 100)")  # type: ignore[attr-defined]
        ax.yaxis.set_major_formatter(_num_axis(1))  # type: ignore[attr-defined]
        _date_axis(ax)
        _outside_legend(fig, ax, len(frame.columns) + 1)
        return _render(fig)


def chart_costs(
    paths: dict[str, pd.DataFrame],
    styles: dict[str, SeriesStyle],
    w: float,
    h: float,
    taxed: bool = False,
) -> io.BytesIO:
    with matplotlib.rc_context(_MPL_RC):
        fig, ax = _new_figure(w, h)
        first = next(iter(paths.values()))
        ax.plot(
            first["years"],
            first["value_gross"],
            color="#9AA4B2",
            linestyle="--",
            linewidth=1.1,
            label="Senza costi né imposte" if taxed else "Senza costi",
        )  # type: ignore[attr-defined]
        for label, path in paths.items():
            style = styles[label]
            ax.plot(
                path["years"],
                path["value_net"],
                color=style.color,
                linestyle=_DASHES.get(style.dash, "-"),
                linewidth=1.1,
                label=style.name,
            )  # type: ignore[attr-defined]
        ax.set_xlabel("Anni")  # type: ignore[attr-defined]
        ax.xaxis.set_major_locator(MaxNLocator(nbins=10, integer=True))  # type: ignore[attr-defined]
        ax.xaxis.set_major_formatter(_num_axis(0))  # type: ignore[attr-defined]
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_eur(v, 0)))  # type: ignore[attr-defined]
        _outside_legend(fig, ax, len(paths) + 1)
        return _render(fig)


# ---------------------------------------------------------------------------
# PDF document
# ---------------------------------------------------------------------------
class _SheetPDF(FPDF):
    def __init__(self, generated: str, synthetic: bool) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.generated = generated
        self.synthetic = synthetic
        self.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
        self.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
        self.add_font("DejaVu", "I", str(FONT_DIR / "DejaVuSans-Oblique.ttf"))
        self.set_margins(15, 16, 15)
        self.set_auto_page_break(auto=True, margin=16)
        self.set_title("Fund Selector - Scheda di confronto")
        self.set_author("Fund Selector")
        self.set_creator("Fund Selector (fpdf2)")

    def header(self) -> None:
        self.set_font("DejaVu", "B", 9)
        self.set_text_color(*NAVY_RGB)
        self.set_xy(15, 8)
        self.cell(90, 5, "Fund Selector · Scheda di confronto")
        self.set_font("DejaVu", "", 8)
        self.set_text_color(*MUTED_RGB)
        self.cell(0, 5, f"Generata il {self.generated}", align="R")
        self.set_draw_color(*NAVY_RGB)
        self.set_line_width(0.4)
        self.line(15, 14, 195, 14)
        self.set_y(18)

    def footer(self) -> None:
        self.set_y(-11)
        self.set_font("DejaVu", "", 7)
        if self.synthetic:
            self.set_text_color(*RED_RGB)
            text = f"{config.SYNTHETIC_LABEL} · non utilizzare come analisi reale"
        else:
            self.set_text_color(*MUTED_RGB)
            text = "Strumento dimostrativo a scopo didattico · non costituisce consulenza né raccomandazione"
        self.cell(150, 4, text)
        self.set_text_color(*MUTED_RGB)
        self.cell(0, 4, f"Pagina {self.page_no()} di {{nb}}", align="R")

    # -- building blocks ----------------------------------------------------
    def section(self, title: str) -> None:
        self.ln(1.5)
        self.set_font("DejaVu", "B", 11)
        self.set_text_color(*NAVY_RGB)
        self.cell(0, 7, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(*TEXT_RGB)

    def paragraph(
        self, text: str, size: float = 8.5, style: str = "", color: tuple[int, int, int] = TEXT_RGB
    ) -> None:
        self.set_font("DejaVu", style, size)
        self.set_text_color(*color)
        self.multi_cell(0, size * 0.52, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(*TEXT_RGB)

    def bullet(self, text: str, size: float = 8.3) -> None:
        self.set_font("DejaVu", "", size)
        x = self.get_x()
        self.cell(4, size * 0.52, "•")
        self.set_x(x + 4)
        self.multi_cell(0, size * 0.52, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def chart(self, image: io.BytesIO, title: str, x: float, y: float, w: float, h: float) -> None:
        """Draw a chart title in the document font, then the chart image below it."""
        self.set_xy(x, y)
        self.set_font("DejaVu", "B", 8.5)
        self.set_text_color(*NAVY_RGB)
        self.cell(w, 4.5, title)
        self.set_text_color(*TEXT_RGB)
        self.image(image, x=x, y=y + 5, w=w, h=h)

    def banner(self, text: str) -> None:
        self.set_fill_color(251, 237, 236)
        self.set_draw_color(*RED_RGB)
        self.set_text_color(*RED_RGB)
        self.set_font("DejaVu", "B", 9)
        self.multi_cell(
            0, 5.5, text, border=1, fill=True, padding=2, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
        self.set_text_color(*TEXT_RGB)
        self.ln(2)

    def grid(
        self,
        rows: list[list[str]],
        widths: tuple[float, ...],
        size: float = 7.3,
        bold_cells: set[tuple[int, int]] | None = None,
        align: str = "LEFT",
    ) -> None:
        """Table with a navy heading row and light zebra rows."""
        self.set_font("DejaVu", "", size)
        self.set_draw_color(220, 224, 230)
        heading = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=NAVY_RGB)
        with self.table(
            col_widths=widths,
            width=sum(widths),
            align="LEFT",
            text_align=align,
            line_height=size * 0.55,
            padding=(0.9, 1.2),
            headings_style=heading,
            borders_layout=TableBordersLayout.HORIZONTAL_LINES,
            cell_fill_color=LIGHT_RGB,
            cell_fill_mode="ROWS",
        ) as table:
            for r, values in enumerate(rows):
                row = table.row()
                for c, value in enumerate(values):
                    style = (
                        FontFace(emphasis="BOLD") if bold_cells and (r, c) in bold_cells else None
                    )
                    row.cell(value, style=style)
        self.ln(1.5)


def _metric_rows(
    result: AnalysisResult, specs: tuple, frame: pd.DataFrame, rank: list[str], columns: list[str]
) -> tuple[list[list[str]], set[tuple[int, int]]]:
    rows = [["Metrica", *columns]]
    bold: set[tuple[int, int]] = set()
    for r, spec in enumerate(specs, start=1):
        best: list[str] = []
        worst: list[str] = []
        if spec.higher_is_better is not None:
            ranked = frame.loc[[c for c in rank if c in frame.index], spec.key]
            best, worst = rank_groups(ranked, spec.higher_is_better, display_decimals(spec))
        line = [spec.label]
        for c, label in enumerate(columns, start=1):
            text = format_metric(frame.loc[label, spec.key], spec)
            if label in best:
                text += " ▲"
                bold.add((r, c))
            elif label in worst:
                text += " ▼"
            line.append(text)
        rows.append(line)
    return rows, bold


def build_report(inputs: ReportInputs) -> bytes:
    """Render the PDF and return its bytes."""
    result = inputs.result
    styles = build_styles(result.all_columns, result.benchmark, result.labels)
    generated = fmt_datetime(inputs.generated_at or datetime.now())
    pdf = _SheetPDF(generated, result.uses_synthetic)
    columns = result.all_columns
    full_width = 180.0

    # ---------------------------------------------------------------- page 1
    pdf.add_page()
    if result.uses_synthetic:
        pdf.banner(
            f"{config.SYNTHETIC_LABEL}: i risultati non derivano da prezzi di mercato reali. "
            "Eseguire scripts/refresh_data.py per usare i dati reali."
        )
    pdf.set_font("DejaVu", "B", 18)
    pdf.set_text_color(*NAVY_RGB)
    pdf.cell(0, 10, "Scheda di confronto", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.paragraph(result.selection.category, size=11, color=MUTED_RGB)
    pdf.ln(2)

    if result.benchmark_is_index:
        bench_role, bench_label = "Benchmark (indice ufficiale)", result.benchmark
    else:
        bench_role = "Benchmark (proxy)"
        bench_label = result.benchmark + (
            " (strumento esterno)" if result.benchmark_is_external else ""
        )
    pdf.section("Sintesi")
    data_date = fmt_date(result.data_updated_at) if result.data_updated_at else "n.d."
    summary = [
        ["Voce", "Valore"],
        ["Strumenti confrontati", ", ".join(result.labels)],
        [bench_role, f"{bench_label} · {result.infos[result.benchmark].name}"],
        [
            "Periodo analizzato",
            f"{result.period_text()} ({fmt_number(result.years, 1)} anni, dati {result.frequency_plural})",
        ],
        ["Tasso privo di rischio", f"{fmt_pct(result.selection.risk_free)} (ipotesi segnaposto)"],
        ["Dati aggiornati al", f"{data_date} · ultima quotazione {fmt_date(result.last_quote)}"],
        ["Fonte dei dati", _source_text(result)],
    ]
    pdf.grid(summary, (48, 132), size=8)

    pdf.section("Strumenti confrontati")
    ref_rows = [["Strumento", "Nome", "Emittente", "ISIN", "TER", "Proventi"]]
    for label in columns:
        info = result.infos[label]
        inst = info.instrument
        role = " (benchmark)" if label == result.benchmark else ""
        if inst is not None:
            ref_rows.append(
                [
                    label + role,
                    inst.name,
                    inst.issuer,
                    inst.isin or "n.d.",
                    fmt_ter(inst.ter),
                    inst.distribution,
                ]
            )
        elif info.is_index:
            ref_rows.append(
                [
                    label + role,
                    info.name,
                    info.provider or "n.d.",
                    "–",
                    "–",
                    f"Indice, {info.index_type.lower()}",
                ]
            )
        else:
            ter = f"{fmt_pct(info.ter, 2)} (Yahoo)" if info.ter_from_yahoo else "n.d."
            ref_rows.append(
                [label + role, info.name, info.issuer or "n.d.", "n.d.", ter, info.source_label]
            )
    pdf.grid(ref_rows, (24, 58, 24, 25, 21, 28), size=7)
    ref_note = "TER, ISIN e dati anagrafici sono indicativi: da verificare sul KID dell'emittente."
    if any(result.infos[lab].is_custom_ticker for lab in columns):
        ref_note += (
            " Per i ticker aggiunti dall'utente nome, emittente e TER provengono da Yahoo Finance "
            "e non sono stati verificati."
        )
    if result.uses_user_data:
        ref_note += (
            " Gli strumenti indicati come «Dati forniti dall'utente» derivano da file CSV "
            "caricati dall'utente e non sono stati verificati."
        )
    pdf.paragraph(ref_note, size=7, style="I", color=MUTED_RGB)

    pdf.section("Metriche principali")
    key_specs = tuple(
        s for s in METRIC_SPECS if s.key in ("cagr", "volatility", "sharpe", "max_drawdown")
    )
    rows, bold = _metric_rows(result, key_specs, result.metrics, result.labels, columns)
    widths = (52, *([128 / len(columns)] * len(columns)))
    pdf.grid(rows, widths, size=7.5, bold_cells=bold)
    pdf.paragraph(
        "▲ valore migliore · ▼ valore peggiore per la singola metrica tra gli strumenti selezionati. "
        "Descrizione del passato, non una raccomandazione.",
        size=7,
        style="I",
        color=MUTED_RGB,
    )

    pdf.section("Qualità e copertura dei dati")
    coverage = ", ".join(f"{lab} dal {fmt_date(result.first_dates[lab])}" for lab in columns)
    pdf.paragraph(
        f"Storia disponibile: {coverage}; storia comune a tutti gli strumenti dal "
        f"{fmt_date(result.common_start)}. Il periodo analizzato comprende "
        f"{fmt_number(len(result.prices), 0)} date di quotazione comuni (dati {result.frequency_plural}).",
        size=7.6,
    )
    if result.warnings:
        shown = result.warnings[:MAX_PDF_WARNINGS]
        for warning in shown:
            pdf.bullet(warning, size=7.4)
        if len(result.warnings) > len(shown):
            pdf.paragraph(
                f"Altre {len(result.warnings) - len(shown)} note sui dati sono riportate "
                "nell'applicazione.",
                size=7.2,
                style="I",
                color=MUTED_RGB,
            )
    else:
        pdf.paragraph(
            "Nessuna anomalia rilevata nelle serie del periodo (valori mancanti, prezzi non "
            "positivi, date duplicate, variazioni giornaliere superiori al 20%, interruzioni).",
            size=7.4,
            color=MUTED_RGB,
        )

    # Reading guide only when it fits: page 1 must never spill over (the sheet has 4 pages).
    if pdf.get_y() < READING_GUIDE_MAX_Y:
        pdf.section("Come leggere la scheda")
        for line in (
            "Pagina 2 – performance e rischio: metriche di rendimento, volatilità, drawdown e "
            "rischio di coda, con i grafici di performance cumulata, drawdown e rischio/rendimento.",
            "Pagina 3 – benchmark e costi: fedeltà al benchmark (tracking difference, tracking "
            "error, beta, capture ratio) e simulazione prospettica di costi e imposte.",
            "Pagina 4 – conclusione: sintesi per criterio con regole deterministiche, robustezza "
            "rispetto al periodo, note dell'analista, metodologia, limiti e avvertenze.",
            "I valori descrivono il passato nel periodo indicato: non sono previsioni né "
            "raccomandazioni.",
        ):
            pdf.bullet(line, size=7.8)

    # ---------------------------------------------------------------- page 2
    pdf.add_page()
    pdf.section("Performance e rischio")
    rows, bold = _metric_rows(result, METRIC_SPECS, result.metrics, result.labels, columns)
    pdf.grid(rows, widths, size=6.8, bold_cells=bold)
    y = pdf.get_y() + 2
    pdf.chart(
        chart_performance(result, styles, full_width, 60),
        "Performance cumulata (base 100)",
        15,
        y,
        full_width,
        60,
    )
    y += 68
    pdf.chart(
        chart_drawdown(result, styles, 110, 56), "Drawdown dal massimo precedente", 15, y, 110, 56
    )
    pdf.chart(chart_risk_return(result, styles, 66, 56), "Rischio e rendimento", 129, y, 66, 56)
    pdf.set_y(y + 63)
    pdf.paragraph(
        f"{_source_text(result)} · periodo {result.period_text()}. VaR/CVaR storici al 95% su "
        f"rendimenti {result.frequency_plural}. Volatilità annualizzata con √{result.periods_per_year}.",
        size=6.8,
        style="I",
        color=MUTED_RGB,
    )

    # ---------------------------------------------------------------- page 3
    pdf.add_page()
    pdf.section(f"Confronto rispetto al benchmark ({result.benchmark})")
    others = [lab for lab in result.labels if lab != result.benchmark]
    if others:
        bench_cols = result.labels
        specs = benchmark_specs(result.show_estimated_td)
        rows, bold = _metric_rows(result, specs, result.bench, result.bench_rank_labels, bench_cols)
        b_widths = (52, *([128 / len(bench_cols)] * len(bench_cols)))
        pdf.grid(rows, b_widths, size=7, bold_cells=bold)
        pdf.paragraph(
            "Rendimenti giornalieri allineati; capture ratio su rendimenti mensili. n.d. = non "
            "applicabile o non stimabile. "
            + " ".join(filter(None, (result.bench_note_short, result.low_fit_note))),
            size=6.8,
            style="I",
            color=MUTED_RGB,
        )
        y = pdf.get_y() + 1
        rel_h = 54 if len(result.labels) <= 3 else 46
        pdf.chart(
            chart_relative(result, styles, full_width, rel_h),
            f"Performance relativa rispetto a {result.benchmark} (base 100"
            + (", media mobile di un mese)" if result.asynchronous else ")"),
            15,
            y,
            full_width,
            rel_h,
        )
        pdf.set_y(y + rel_h + 7)
    else:
        pdf.paragraph(
            "Tutti gli strumenti coincidono con il benchmark: metriche relative non applicabili."
        )

    pdf.section("Impatto dei costi (simulazione prospettica)")
    if inputs.cost_table is not None and inputs.cost_paths:
        table = inputs.cost_table
        taxed = inputs.taxed and "tax_impact" in table
        third = ("Impatto imposte", "tax_impact") if taxed else ("% su lordo", "cost_impact_pct")
        cost_rows = [
            [
                "Strumento",
                "TER",
                "Netto costi e imposte" if taxed else "Valore finale netto",
                "Impatto costi",
                third[0],
                "Break-even",
            ]
        ]
        for label in table.index:
            third_value = table.loc[label, third[1]]
            cost_rows.append(
                [
                    label,
                    fmt_pct(table.loc[label, "ter"], 2),
                    fmt_eur(table.loc[label, "final_net"], 0),
                    fmt_eur(table.loc[label, "cost_impact"], 0),
                    fmt_eur(third_value, 0) if taxed else fmt_pct(third_value, 1),
                    "riferimento"
                    if table.loc[label, "gap_vs_best"] >= -0.5
                    else fmt_pct(table.loc[label, "breakeven"], 2),
                ]
            )
        pdf.grid(cost_rows, (30, 22, 36, 32, 26, 34), size=7.2)
        tax_text = (
            "Fiscalità italiana stimata (persona fisica, regime amministrato): 26% su proventi e "
            "plusvalenze, 12,5% sulla quota in titoli di Stato white list, bollo 0,20% annuo; "
            "minusvalenze non compensate; l'ultimo punto della curva include l'imposta sulla "
            "plusvalenza."
            if taxed
            else "Imposte non modellate."
        )
        pdf.paragraph(
            f"Ipotesi: {inputs.cost_assumptions}. A parità di rendimento lordo; il TER non è applicato "
            f"ai rendimenti storici (i prezzi sono già al netto). {tax_text} Break-even = extra "
            "rendimento lordo annuo necessario per pareggiare lo strumento con il valore finale "
            "più alto.",
            size=6.8,
            style="I",
            color=MUTED_RGB,
        )
        y = pdf.get_y() + 1
        cost_h = min(54.0, PAGE_BOTTOM - y - 7)  # shrink the chart rather than add a page
        if cost_h < MIN_CHART_H:
            pdf.add_page()
            y, cost_h = pdf.get_y(), 54.0
        pdf.chart(
            chart_costs(inputs.cost_paths, styles, full_width, cost_h, taxed),
            "Montante al netto di costi e imposte (simulazione)"
            if taxed
            else "Montante al netto dei costi (simulazione)",
            15,
            y,
            full_width,
            cost_h,
        )
        pdf.set_y(y + cost_h + 7)
    else:
        pdf.paragraph("Simulazione dei costi non disponibile.")

    # ---------------------------------------------------------------- page 4
    # The conclusion is editable: pick the largest type size that keeps it on one page.
    level = next(
        (lvl for lvl in range(len(PAGE4_LEVELS)) if _page4_fits(inputs, lvl)),
        len(PAGE4_LEVELS) - 1,
    )
    pdf.add_page()
    _write_page4(pdf, inputs, level)
    return bytes(pdf.output())


# (paragraph, bullet, heading, methodology, blank line, disclaimer) sizes, from the most to
# the least airy
PAGE4_LEVELS: tuple[tuple[float, float, float, float, float, float], ...] = (
    (8.5, 8.3, 8.8, 7.6, 1.2, 7.4),
    (8.1, 7.9, 8.6, 7.3, 0.9, 7.4),
    (7.7, 7.5, 8.3, 7.0, 0.6, 7.2),
    (7.3, 7.1, 8.0, 6.7, 0.4, 7.0),
    (7.0, 6.9, 7.8, 6.5, 0.3, 6.8),
    (6.8, 6.7, 7.6, 6.3, 0.2, 6.6),
)


def _write_page4(pdf: _SheetPDF, inputs: ReportInputs, level: int) -> None:
    para, bullet, heading, small, gap, legal = PAGE4_LEVELS[level]
    pdf.section("Conclusione")
    for block in inputs.conclusion_text.strip().split("\n"):
        line = block.strip()
        if not line:
            pdf.ln(gap)
        elif line.startswith("•"):
            pdf.bullet(line.lstrip("• ").strip(), size=bullet)
        elif line in SECTION_HEADINGS:
            pdf.paragraph(line, size=heading, style="B", color=NAVY_RGB)
        else:
            pdf.paragraph(line, size=para)
    if inputs.notes.strip():
        pdf.section("Note dell'analista")
        pdf.paragraph(inputs.notes.strip(), size=para)

    pdf.section("Metodologia in sintesi")
    for item in _method_summary(inputs):
        pdf.bullet(item, size=small)
    pdf.section("Avvertenze")
    for item in _warnings_summary(inputs):
        pdf.bullet(item, size=small)
    pdf.ln(1)
    pdf.set_fill_color(*LIGHT_RGB)
    pdf.set_font("DejaVu", "", legal)
    pdf.multi_cell(
        0,
        legal * 0.527,
        config.DISCLAIMER,
        fill=True,
        padding=2.5,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )


def _page4_fits(inputs: ReportInputs, level: int) -> bool:
    """Lay page 4 out on a scratch document and check that it stays on one page."""
    scratch = _SheetPDF("", inputs.result.uses_synthetic)
    scratch.add_page()
    _write_page4(scratch, inputs, level)
    return scratch.page_no() == 1


def _source_text(result: AnalysisResult) -> str:
    if result.uses_synthetic:
        return config.SYNTHETIC_LABEL
    text = config.DATA_SOURCE
    if result.uses_user_data:
        text += f"; {config.USER_DATA_LABEL.lower()} (CSV)"
    return text


def _method_summary(inputs: ReportInputs) -> list[str]:
    result = inputs.result
    items = [
        "Prezzi di chiusura rettificati per dividendi (rendimento totale), allineati sulle date "
        "comuni a tutti gli strumenti; serie in valuta estera convertite in euro.",
        "CAGR su tempo di calendario; volatilità = deviazione standard × √252; Sharpe e Sortino "
        "su media aritmetica degli extra-rendimenti; drawdown con date; VaR e CVaR storici al 95%.",
        "Tracking difference = differenza di CAGR (e stima per regressione del rapporto di "
        "prezzo); tracking error = dev. standard dei rendimenti attivi × √252; beta, alpha e R² "
        "da regressione OLS; up/down capture su medie geometriche mensili.",
        "Robustezza: le misure sono ripetute su finestre di 1, 3, 5 e 10 anni, sugli anni solari "
        "completi e su finestre mobili di 3 anni dell'intera storia comune.",
        "Simulatore dei costi prospettico e deterministico a parità di rendimento lordo: TER pro "
        "rata mensile, commissioni di ingresso e uscita, negoziazione fissa e metà spread"
        + (
            "; fiscalità italiana semplificata (26% / 12,5%, bollo 0,20%)." if inputs.taxed else "."
        ),
        "Conclusione generata con regole deterministiche (stessi dati, stesso testo), modificabile.",
    ]
    if result.asynchronous:
        items.insert(
            3,
            "Con orari di chiusura diversi tra strumento e benchmark (correlazione con il giorno "
            "precedente > 0,15) tracking error e information ratio non sono stimati.",
        )
    return items


def _warnings_summary(inputs: ReportInputs) -> list[str]:
    result = inputs.result
    bench = (
        "Benchmark: indice ufficiale, con orari di chiusura e trattamento dei dividendi propri "
        "(il disclaimer qui sotto descrive la configurazione predefinita, con benchmark proxy)."
        if result.benchmark_is_index
        else "Il benchmark è un ETF di riferimento (proxy), non l'indice ufficiale."
    )
    taxes = (
        "Fiscalità stimata con regole semplificate: non sostituisce la verifica con "
        "l'intermediario."
        if inputs.taxed
        else "Imposte non considerate."
    )
    return [
        "Analisi storica, non previsione: i rendimenti passati non sono indicativi di quelli "
        "futuri. Storia breve per alcuni strumenti; possibile distorsione da sopravvivenza (fondi "
        "chiusi o fusi non presenti).",
        f"{bench} {taxes}",
        "Nessuna analisi qualitativa: gestore, processo, liquidità, replica fisica o sintetica, "
        "rischio emittente/controparte, ESG.",
    ]
