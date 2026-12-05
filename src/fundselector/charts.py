"""Reusable Plotly charts with a consistent, sober style.

Every chart has a title, axis titles with units, a legend and a source note.
Each instrument keeps the same colour, line dash and marker symbol everywhere, so
that information is never conveyed by colour alone.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from fundselector import config
from fundselector.formatting import fmt_number

FONT = "Source Sans Pro, Helvetica Neue, Arial, sans-serif"


@dataclass(frozen=True)
class SeriesStyle:
    color: str
    dash: str
    symbol: str
    name: str


def build_styles(columns: list[str], benchmark: str, selected: list[str]) -> dict[str, SeriesStyle]:
    """Fixed style per label: selected instruments in palette order, external benchmark grey."""
    styles: dict[str, SeriesStyle] = {}
    for i, label in enumerate(selected):
        name = f"{label} (benchmark)" if label == benchmark else label
        styles[label] = SeriesStyle(
            config.SERIES_COLORS[i % len(config.SERIES_COLORS)],
            config.SERIES_DASHES[i % len(config.SERIES_DASHES)],
            config.SERIES_SYMBOLS[i % len(config.SERIES_SYMBOLS)],
            name,
        )
    for label in columns:
        if label not in styles:
            styles[label] = SeriesStyle(config.BENCHMARK_COLOR, "dash", "x", f"{label} (benchmark)")
    return styles


def _wrap_note(note: str, width: int = 58) -> str:
    """Break the source note onto several lines at its ' · ' separators (Plotly does not wrap)."""
    lines: list[str] = []
    for part in note.split(" · "):
        if lines and len(lines[-1]) + len(part) + 3 <= width:
            lines[-1] += " · " + part
        else:
            lines.append(part)
    return "<br>".join(lines)


def _base_layout(
    fig: go.Figure, title: str, y_title: str, note: str, x_title: str = ""
) -> go.Figure:
    wrapped = _wrap_note(note)
    note_lines = wrapped.count("<br>") + 1
    axis_space = 80 if x_title else 44  # tick labels (+ axis title) below the plot area
    bottom = axis_space + 15 * note_lines
    fig.update_layout(
        title={
            "text": title,
            "x": 0.0,
            "xanchor": "left",
            "font": {"size": 17, "color": config.NAVY},
        },
        font={"family": FONT, "size": 13, "color": "#1B2430"},
        separators=",.",
        paper_bgcolor="white",
        plot_bgcolor="white",
        margin={"l": 10, "r": 10, "t": 88, "b": bottom},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.03,
            "xanchor": "left",
            "x": 0.0,
            "font": {"size": 12},
        },
        hoverlabel={"font": {"family": FONT, "size": 12}},
        height=430,
    )
    fig.update_xaxes(
        title_text=x_title,
        showgrid=False,
        linecolor="#9AA4B2",
        ticks="outside",
        tickcolor="#9AA4B2",
        automargin=True,
    )
    fig.update_yaxes(
        title_text=y_title,
        gridcolor=config.GRID,
        zerolinecolor="#9AA4B2",
        linecolor="#9AA4B2",
        automargin=True,
        title_standoff=8,
    )
    legend_entries = sum(1 for trace in fig.data if trace.showlegend is not False)
    if legend_entries >= 2:
        # Title and legend as one block: on narrow screens the legend wraps onto several rows
        # and pushes the plot down instead of overlapping a separately placed title.
        fig.update_layout(
            title={"text": ""},
            margin={"t": 16},
            legend={
                "title": {
                    "text": title,
                    "side": "top",
                    "font": {"size": 17, "color": config.NAVY},
                }
            },
        )
    fig.add_annotation(
        text=wrapped,
        align="left",
        xref="paper",
        yref="paper",
        x=0,
        y=0,
        yshift=-(axis_space - 8),
        xanchor="left",
        yanchor="top",
        showarrow=False,
        font={"size": 11, "color": config.MUTED},
    )
    return fig


def _time_axis(fig: go.Figure) -> None:
    fig.update_xaxes(tickformat="%m/%Y", hoverformat="%d/%m/%Y")


def _line(series: pd.Series, style: SeriesStyle, hover_fmt: str) -> go.Scatter:
    return go.Scatter(
        x=series.index,
        y=series.values,
        name=style.name,
        mode="lines",
        line={"color": style.color, "dash": style.dash, "width": 2},
        hovertemplate=f"%{{x|%d/%m/%Y}}<br>{style.name}: %{{y:{hover_fmt}}}<extra></extra>",
    )


def performance_chart(
    prices: pd.DataFrame, styles: dict[str, SeriesStyle], note: str, log_scale: bool = False
) -> go.Figure:
    """Cumulative performance rebased to 100 (linear or logarithmic scale)."""
    rebased = prices / prices.iloc[0] * 100.0
    fig = go.Figure([_line(rebased[c], styles[c], ",.1f") for c in rebased.columns])
    scale = " (scala logaritmica)" if log_scale else ""
    _base_layout(
        fig, "Performance cumulata, base 100" + scale, "Valore (inizio periodo = 100)", note
    )
    fig.update_yaxes(type="log" if log_scale else "linear")
    fig.update_layout(hovermode="x unified")
    _time_axis(fig)
    return fig


def drawdown_chart(drawdowns: pd.DataFrame, styles: dict[str, SeriesStyle], note: str) -> go.Figure:
    """Underwater chart: distance from the previous peak."""
    fig = go.Figure([_line(drawdowns[c], styles[c], ".1%") for c in drawdowns.columns])
    _base_layout(fig, "Drawdown: distanza dal massimo precedente", "Drawdown (%)", note)
    fig.update_yaxes(tickformat=".0%", rangemode="tozero")
    fig.update_layout(hovermode="x unified")
    _time_axis(fig)
    return fig


def _padded_range(values: pd.Series, side: float = 0.15, top: float | None = None) -> list[float]:
    """Axis range with room around the markers (and above them for the text labels)."""
    clean = values.dropna().astype(float)
    if clean.empty:
        return [0.0, 1.0]
    low, high = float(clean.min()), float(clean.max())
    span = max(high - low, abs(high) * 0.02, 1e-4)
    return [low - span * side, high + span * (top if top is not None else side)]


def risk_return_scatter(
    metrics: pd.DataFrame, styles: dict[str, SeriesStyle], note: str
) -> go.Figure:
    """Volatility (x) versus CAGR (y), one labelled marker per instrument."""
    fig = go.Figure()
    for label in metrics.index:
        style = styles[label]
        vol, ret = metrics.loc[label, "volatility"], metrics.loc[label, "cagr"]
        fig.add_trace(
            go.Scatter(
                x=[vol],
                y=[ret],
                name=style.name,
                mode="markers+text",
                text=[label],
                textposition="top center",
                marker={
                    "size": 18,
                    "color": style.color,
                    "symbol": style.symbol,
                    "line": {"width": 1, "color": "white"},
                },
                hovertemplate=(
                    f"{style.name}<br>Volatilità: %{{x:.1%}}<br>CAGR: %{{y:.1%}}<extra></extra>"
                ),
            )
        )
    _base_layout(
        fig,
        "Rischio e rendimento",
        "CAGR annuo (%)",
        note,
        x_title="Volatilità annua (%)",
    )
    fig.update_xaxes(
        tickformat=".2%",
        showgrid=True,
        gridcolor=config.GRID,
        nticks=6,
        range=_padded_range(metrics["volatility"]),
    )
    fig.update_yaxes(tickformat=".2%", nticks=6, range=_padded_range(metrics["cagr"], top=0.3))
    return fig


def correlation_heatmap(corr: pd.DataFrame, note: str) -> go.Figure:
    """Correlation matrix of returns, annotated with Italian-formatted values."""
    labels = list(corr.columns)
    text = [[fmt_number(v, 2) for v in row] for row in corr.to_numpy()]
    fig = go.Figure(
        go.Heatmap(
            z=corr.to_numpy(),
            x=labels,
            y=labels,
            zmin=-1,
            zmax=1,
            colorscale=[[0.0, "#B5524B"], [0.5, "#F7F7F7"], [1.0, config.NAVY]],
            text=text,
            texttemplate="%{text}",
            hovertemplate="%{y} / %{x}: %{text}<extra></extra>",
            colorbar={"title": {"text": "ρ"}, "thickness": 12},
        )
    )
    _base_layout(fig, "Correlazione dei rendimenti", "", note)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_layout(height=380)
    return fig


def calendar_chart(
    calendar: pd.DataFrame, partial: dict[int, bool], styles: dict[str, SeriesStyle], note: str
) -> go.Figure:
    """Grouped bars of calendar-year returns; partial years are marked with an asterisk."""
    years = [f"{y}*" if partial.get(int(y)) else str(y) for y in calendar.index]
    fig = go.Figure()
    for label in calendar.columns:
        style = styles[label]
        fig.add_trace(
            go.Bar(
                x=years,
                y=calendar[label].values,
                name=style.name,
                marker={
                    "color": style.color,
                    "pattern": {"shape": "/" if style.color == config.BENCHMARK_COLOR else ""},
                },
                hovertemplate=f"{style.name} %{{x}}: %{{y:.1%}}<extra></extra>",
            )
        )
    suffix = " · * anno parziale" if any(partial.values()) else ""
    _base_layout(fig, "Rendimenti per anno solare", "Rendimento (%)", note + suffix)
    fig.update_yaxes(tickformat=".0%")
    fig.update_xaxes(type="category")  # "2021*" must not be dropped from a numeric axis
    fig.update_layout(barmode="group", bargap=0.25)
    return fig


def lines_chart(
    frame: pd.DataFrame,
    styles: dict[str, SeriesStyle],
    title: str,
    y_title: str,
    note: str,
    percent: bool = True,
    reference: float | None = None,
) -> go.Figure:
    """Generic time-series lines (rolling returns, rolling metrics, relative performance)."""
    fmt = ".1%" if percent else ",.2f"
    fig = go.Figure([_line(frame[c], styles[c], fmt) for c in frame.columns])
    _base_layout(fig, title, y_title, note)
    values = frame.to_numpy(dtype=float)
    span = float(np.nanmax(values) - np.nanmin(values)) if np.isfinite(values).any() else 0.0
    if percent:
        # small ranges (tracking difference/error) need a decimal to avoid repeated tick labels
        fig.update_yaxes(tickformat=".1%" if span < 0.06 else ".0%")
    else:
        fig.update_yaxes(tickformat=",.1f")
    if reference is not None:
        fig.add_hline(y=reference, line={"color": "#9AA4B2", "width": 1})
    fig.update_layout(hovermode="x unified")
    _time_axis(fig)
    return fig


def regression_scatter(
    x: pd.Series,
    y: pd.Series,
    beta: float,
    intercept: float,
    style: SeriesStyle,
    bench_label: str,
    note: str,
) -> go.Figure:
    """Monthly returns of an instrument against the benchmark, with the OLS line."""
    fig = go.Figure(
        go.Scatter(
            x=x,
            y=y,
            mode="markers",
            name=f"Mesi ({style.name})",
            marker={"color": style.color, "symbol": style.symbol, "size": 9, "opacity": 0.8},
            customdata=np.array([d.strftime("%m/%Y") for d in x.index]),
            hovertemplate=(
                "%{customdata}<br>Benchmark: %{x:.1%}<br>Strumento: %{y:.1%}<extra></extra>"
            ),
        )
    )
    grid = np.linspace(float(x.min()), float(x.max()), 50)
    fig.add_trace(
        go.Scatter(
            x=grid,
            y=intercept + beta * grid,
            mode="lines",
            name=f"Retta di regressione (beta {fmt_number(beta, 2)})",
            line={"color": config.NAVY, "width": 2},
            hoverinfo="skip",
        )
    )
    _base_layout(
        fig,
        f"Rendimenti mensili: {style.name.split(' ')[0]} vs {bench_label}",
        "Rendimento mensile dello strumento (%)",
        note,
        x_title=f"Rendimento mensile del benchmark {bench_label} (%)",
    )
    fig.update_xaxes(tickformat=".0%", showgrid=True, gridcolor=config.GRID, zeroline=True)
    fig.update_yaxes(tickformat=".0%")
    return fig


def cost_paths_chart(
    paths: dict[str, pd.DataFrame], styles: dict[str, SeriesStyle], note: str, taxed: bool = False
) -> go.Figure:
    """Projected value net of costs (and taxes) per instrument, plus the cost-free reference."""
    free = "Senza costi né imposte" if taxed else "Senza costi"
    fig = go.Figure()
    first = next(iter(paths.values()))
    fig.add_trace(
        go.Scatter(
            x=first["years"],
            y=first["value_gross"],
            name=f"{free} (riferimento)",
            mode="lines",
            line={"color": "#9AA4B2", "dash": "dash", "width": 2},
            hovertemplate=f"Anno %{{x:.1f}}<br>{free}: %{{y:,.0f}} €<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=first["years"],
            y=first["contributed"],
            name="Capitale versato",
            mode="lines",
            line={"color": "#C9CFD8", "width": 1.5},
            hovertemplate="Anno %{x:.1f}<br>Versato: %{y:,.0f} €<extra></extra>",
        )
    )
    for label, path in paths.items():
        style = styles[label]
        fig.add_trace(
            go.Scatter(
                x=path["years"],
                y=path["value_net"],
                name=style.name,
                mode="lines",
                line={"color": style.color, "dash": style.dash, "width": 2},
                hovertemplate=f"Anno %{{x:.1f}}<br>{style.name}: %{{y:,.0f}} €<extra></extra>",
            )
        )
    title = (
        "Evoluzione del montante al netto di costi e imposte"
        if taxed
        else ("Evoluzione del montante al netto dei costi")
    )
    _base_layout(fig, title, "Valore (€)", note, "Anni")
    fig.update_yaxes(tickformat=",.0f", ticksuffix=" €")
    fig.update_layout(hovermode="x unified")
    return fig


def cost_area_chart(
    paths: dict[str, pd.DataFrame], styles: dict[str, SeriesStyle], note: str, taxed: bool = False
) -> go.Figure:
    """Cumulative cost impact (lost value versus the cost-free path) over time."""
    fig = go.Figure()
    for label, path in paths.items():
        style = styles[label]
        fig.add_trace(
            go.Scatter(
                x=path["years"],
                y=path["cost_impact"],
                name=style.name,
                mode="lines",
                line={"color": style.color, "dash": style.dash, "width": 2},
                fill="tozeroy",
                fillcolor=_with_alpha(style.color, 0.12),
                hovertemplate=f"Anno %{{x:.1f}}<br>{style.name}: %{{y:,.0f}} €<extra></extra>",
            )
        )
    _base_layout(
        fig,
        "Costi e imposte cumulati (valore perso rispetto al percorso senza costi né imposte)"
        if taxed
        else "Costo cumulato (valore perso rispetto al percorso senza costi)",
        "Costi e imposte cumulati (€)" if taxed else "Costo cumulato (€)",
        note,
        "Anni",
    )
    fig.update_yaxes(tickformat=",.0f", ticksuffix=" €", rangemode="tozero")
    fig.update_layout(hovermode="x unified")
    return fig


def scorecard_chart(scores: pd.Series, styles: dict[str, SeriesStyle], note: str) -> go.Figure:
    """Horizontal bars of the illustrative weighted score (0-100)."""
    ordered = scores.sort_values()
    fig = go.Figure(
        go.Bar(
            x=ordered.values,
            y=[styles[label].name for label in ordered.index],
            orientation="h",
            marker={"color": [styles[label].color for label in ordered.index]},
            text=[fmt_number(v, 1) for v in ordered.values],
            textposition="outside",
            hovertemplate="%{y}: %{x:.1f}<extra></extra>",
        )
    )
    _base_layout(fig, "Punteggio illustrativo (0–100)", "", note, "Punteggio")
    fig.update_xaxes(range=[0, 110], showgrid=True, gridcolor=config.GRID)
    fig.update_layout(height=320, showlegend=False)
    return fig


def _with_alpha(hex_color: str, alpha: float) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"
