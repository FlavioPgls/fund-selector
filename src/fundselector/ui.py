"""Streamlit helpers shared by the home page and the analysis pages.

State model: the canonical user choices live in ``st.session_state`` under ``p_*`` keys
(they survive page changes, unlike widget keys). Page 1 turns them into a
:class:`~fundselector.analysis.Selection` stored under ``selection``; every other page
reads that object and the cached :class:`~fundselector.analysis.AnalysisResult`.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from fundselector import config
from fundselector.analysis import AnalysisResult, InstrumentRef, Selection, analyse
from fundselector.charts import SeriesStyle, build_styles
from fundselector.costs import CostParams, TaxParams
from fundselector.data import DataError, cache_status
from fundselector.formatting import fmt_date, fmt_number, fmt_pct, format_metric
from fundselector.kid import KidData, read_kid
from fundselector.metrics import MetricSpec

logger = logging.getLogger(__name__)

PAGE_SELECTION = "pages/1_Selezione_e_Periodo.py"
PAGE_PERFORMANCE = "pages/2_Performance_e_Rischio.py"
PAGE_BENCHMARK = "pages/3_Confronto_vs_Benchmark.py"
PAGE_COSTS = "pages/4_Impatto_dei_Costi.py"
PAGE_REPORT = "pages/5_Scheda_PDF.py"
PAGE_METHOD = "pages/6_Metodologia_e_Limiti.py"
PAGE_SCORECARD = "pages/7_Scorecard_Illustrativa.py"

BEST_MARK = " ▲"
WORST_MARK = " ▼"

CSS = """
<style>
  .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1200px;}
  @media (max-width: 640px) {.block-container {padding-top: 4rem !important;}}
  h1, h2, h3 {color: #1F3A5F; letter-spacing: -0.01em;}
  h1 {font-weight: 700;}
  .fs-subtitle {color: #5B6675; font-size: 1.08rem; margin-top: -0.6rem; margin-bottom: 1.2rem;}
  .fs-card {border: 1px solid #E3E7ED; border-radius: 10px; padding: 1.1rem 1.2rem;
            background: #FFFFFF; height: 100%;}
  .fs-card h4 {margin: 0 0 0.35rem 0; color: #1F3A5F; font-size: 1.05rem;}
  .fs-card p {margin: 0; color: #3A4553; font-size: 0.95rem; line-height: 1.45;}
  .fs-grid {display: grid; gap: 1rem; margin-bottom: 0.5rem;
            grid-template-columns: repeat(auto-fit, minmax(var(--fs-min, 220px), 1fr));}
  .fs-kicker {text-transform: uppercase; font-size: 0.72rem; letter-spacing: 0.08em;
              color: #5B6675; font-weight: 600;}
  .fs-disclaimer {border-left: 3px solid #1F3A5F; background: #F2F4F7; padding: 0.8rem 1rem;
                  font-size: 0.86rem; color: #3A4553; border-radius: 4px; line-height: 1.45;}
  .fs-synthetic {border: 2px solid #B5524B; background: #FBEDEC; color: #7A2E28;
                 padding: 0.7rem 1rem; border-radius: 6px; font-weight: 600;}
  .fs-note {color: #5B6675; font-size: 0.85rem;}
  .fs-kpi {border: 1px solid #E3E7ED; border-radius: 10px; padding: 0.8rem 1rem;}
  .fs-kpi .v {font-size: 1.45rem; font-weight: 700; color: #1F3A5F;}
  .fs-kpi .l {font-size: 0.8rem; color: #5B6675;}
  [data-testid="stSidebarNav"] {padding-top: 0.5rem;}
</style>
"""


# ---------------------------------------------------------------------------
# Page chrome
# ---------------------------------------------------------------------------
def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str) -> None:
    inject_css()
    st.title(title)
    st.markdown(f"<div class='fs-subtitle'>{subtitle}</div>", unsafe_allow_html=True)


def data_status_text() -> str:
    """'Dati aggiornati al …' line based on the cache manifest of the curated universe."""
    status = cache_status([i.ticker for i in config.UNIVERSE])
    if status["updated_at"] is None:
        return "Dati non ancora scaricati: usa «Aggiorna dati» nella pagina di selezione."
    return (
        f"Dati aggiornati al {fmt_date(status['updated_at'])} · ultima quotazione disponibile "
        f"{fmt_date(status['last_date'])} · fonte: {config.DATA_SOURCE}"
    )


def universe_is_synthetic() -> bool:
    status = cache_status([i.ticker for i in config.UNIVERSE])
    return config.SOURCE_SYNTHETIC in status["sources"]


def synthetic_banner(result: AnalysisResult | None = None) -> None:
    """Prominent warning whenever synthetic data are in use."""
    synthetic = universe_is_synthetic() if result is None else result.uses_synthetic
    if synthetic:
        st.markdown(
            f"<div class='fs-synthetic'>⚠ {config.SYNTHETIC_LABEL}: i risultati mostrati non "
            "derivano da prezzi di mercato reali e servono solo a scopo di sviluppo o di esempio. "
            "Eseguire <code>python scripts/refresh_data.py</code> per scaricare i dati reali.</div>",
            unsafe_allow_html=True,
        )
        st.write("")


def disclaimer_box(short: bool = False) -> None:
    text = (
        "Strumento dimostrativo a scopo didattico: non costituisce consulenza né "
        "raccomandazione. I rendimenti passati non sono indicativi di quelli futuri."
        if short
        else config.DISCLAIMER
    )
    st.markdown(f"<div class='fs-disclaimer'>{text}</div>", unsafe_allow_html=True)


def sidebar_footer() -> None:
    with st.sidebar:
        st.caption(data_status_text())
        st.caption(
            "Strumento dimostrativo, non costituisce consulenza. "
            f"Progetto di [{config.AUTHOR}]({config.AUTHOR_LINKEDIN})."
        )


def chart_note(result: AnalysisResult) -> str:
    """Source note appended to every chart."""
    origin = (
        config.SYNTHETIC_LABEL
        if result.uses_synthetic
        else config.DATA_SOURCE_NOTE
        + ("; dati forniti dall'utente" if result.uses_user_data else "")
    )
    return f"{origin} · periodo {result.period_text()} · elaborazione Fund Selector"


def show_plot(fig: Any) -> None:
    st.plotly_chart(fig, theme=None, config={"displaylogo": False, "responsive": True})


# ---------------------------------------------------------------------------
# Selection state
# ---------------------------------------------------------------------------
def init_state() -> None:
    """Create the persisted keys with their defaults (idempotent)."""
    defaults: dict[str, Any] = {
        "p_category": config.CATEGORIES[0],
        "p_labels": [i.short for i in config.instruments_in(config.CATEGORIES[0])],
        "p_custom": {},
        "p_custom_names": {},
        "p_csv_series": {},
        "p_csv_synthetic": [],
        "p_csv_meta": {},
        "p_bench_mode": "categoria",
        "p_bench_label": "",
        "p_period": config.DEFAULT_PERIOD,
        "p_custom_start": None,
        "p_custom_end": None,
        "p_rf_pct": config.DEFAULT_RISK_FREE * 100,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def label_to_ref(label: str) -> InstrumentRef:
    """Resolve a display label (curated short ticker, custom ticker or CSV name)."""
    custom: dict[str, InstrumentRef] = st.session_state.get("p_custom", {})
    if label in custom:
        return custom[label]
    for inst in config.UNIVERSE:
        if inst.short == label:
            return InstrumentRef.curated(inst.ticker)
    for index in config.INDICES:
        if index.short == label:
            return InstrumentRef.index(index.ticker)
    return InstrumentRef.yahoo(label)


def build_selection_from_state() -> Selection | None:
    """Turn the persisted choices into a Selection (``None`` when fewer than 2 instruments)."""
    init_state()
    labels: list[str] = list(st.session_state["p_labels"])
    if len(labels) < config.MIN_INSTRUMENTS:
        return None
    category: str = st.session_state["p_category"]
    mode = st.session_state["p_bench_mode"]
    bench_label = st.session_state["p_bench_label"]
    if mode == "categoria" or not bench_label:
        bench = InstrumentRef.curated(config.default_benchmark(category))
    else:
        bench = label_to_ref(bench_label)
    refs = [label_to_ref(lab) for lab in labels]
    needed_csv = {r.label for r in [*refs, bench] if r.kind == "csv"}
    csv_series = {k: v for k, v in st.session_state["p_csv_series"].items() if k in needed_csv}
    csv_meta = {k: v for k, v in st.session_state["p_csv_meta"].items() if k in needed_csv}
    start = st.session_state["p_custom_start"]
    end = st.session_state["p_custom_end"]
    return Selection(
        category=category,
        instruments=refs,
        benchmark=bench,
        period=st.session_state["p_period"],
        custom_start=start if isinstance(start, date) else None,
        custom_end=end if isinstance(end, date) else None,
        risk_free=float(st.session_state["p_rf_pct"]) / 100.0,
        csv_series=csv_series,
        synthetic_csv=tuple(sorted(set(st.session_state["p_csv_synthetic"]) & needed_csv)),
        csv_meta=csv_meta,
    )


def load_example() -> None:
    """Prefill the example comparison (verified instruments of the example category)."""
    init_state()
    st.session_state["p_category"] = config.EXAMPLE_CATEGORY
    st.session_state["p_labels"] = [i.short for i in config.instruments_in(config.EXAMPLE_CATEGORY)]
    st.session_state["p_bench_mode"] = "categoria"
    st.session_state["p_bench_label"] = ""
    st.session_state["p_period"] = config.EXAMPLE_PERIOD
    st.session_state["p_rf_pct"] = config.DEFAULT_RISK_FREE * 100
    for key in [k for k in st.session_state if str(k).startswith("w_")]:
        del st.session_state[key]
    st.session_state["selection"] = build_selection_from_state()


@st.cache_data(show_spinner=False, max_entries=32)
def _cached_analysis(key: str, data_version: str, _selection: Selection) -> AnalysisResult:
    """Analysis cached by selection content and data version (``_selection`` is not hashed)."""
    return analyse(_selection)


def _data_version() -> str:
    status = cache_status()
    return str(status["updated_at"])


def run_cached_analysis(selection: Selection) -> AnalysisResult:
    return _cached_analysis(selection.cache_key(), _data_version(), selection)


def require_analysis() -> AnalysisResult:
    """Return the analysis of the current selection or stop the page with guidance."""
    selection: Selection | None = st.session_state.get("selection")
    if selection is None:
        st.info(
            "Per vedere questa pagina scegli prima una categoria e da 2 a 5 strumenti, "
            "oppure carica il confronto di esempio dalla Home."
        )
        st.page_link(
            PAGE_SELECTION, label="Vai a Selezione e periodo", icon=":material/arrow_forward:"
        )
        st.stop()
    try:
        with st.spinner("Calcolo delle metriche in corso…"):
            result = run_cached_analysis(selection)
    except DataError as exc:
        st.error(str(exc))
        st.page_link(PAGE_SELECTION, label="Modifica la selezione", icon=":material/tune:")
        st.stop()
    except Exception:  # never show a traceback to the user
        logger.exception("Unexpected analysis error")
        st.error(
            "Si è verificato un errore inatteso durante l'analisi. Prova a modificare la "
            "selezione o il periodo; se il problema persiste, aggiorna i dati."
        )
        st.stop()
    return result


def styles_for(result: AnalysisResult) -> dict[str, SeriesStyle]:
    return build_styles(result.all_columns, result.benchmark, result.labels)


def analysis_context(result: AnalysisResult) -> None:
    """One-line recap of what is being analysed, plus data warnings."""
    synthetic_banner(result)
    if result.benchmark_is_index:
        bench_txt = f"{result.benchmark} (indice ufficiale)"
    elif result.benchmark_is_external:
        bench_txt = f"{result.benchmark} (proxy esterno)"
    else:
        bench_txt = result.benchmark
    st.caption(
        f"**{result.selection.category}** · strumenti: {', '.join(result.labels)} · benchmark: "
        f"{bench_txt} · periodo {result.period_text()} ({fmt_number(result.years, 1)} anni) · "
        f"tasso privo di rischio {fmt_pct(result.selection.risk_free)} (ipotesi)"
    )
    if result.uses_user_data:
        users = [i.label for i in result.infos.values() if i.is_user_data]
        st.caption(f"{config.USER_DATA_LABEL}: {', '.join(users)}.")
    if result.warnings:
        with st.expander(f"Note sui dati ({len(result.warnings)})", icon=":material/info:"):
            for warning in result.warnings:
                st.markdown(f"- {warning}")


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def format_value(value: Any, spec: MetricSpec) -> str:
    return format_metric(value, spec)


def comparison_table(
    table: pd.DataFrame,
    specs: tuple[MetricSpec, ...],
    rank_labels: list[str],
    styles: dict[str, SeriesStyle],
    columns: list[str] | None = None,
) -> pd.DataFrame:
    """Metrics as rows and instruments as columns, Italian formatting and ▲/▼ markers.

    Best/worst markers are computed only among ``rank_labels`` and only for ranked metrics.
    """
    from fundselector.formatting import display_decimals
    from fundselector.metrics import rank_groups

    cols = columns or list(table.index)
    out: dict[str, list[str]] = {styles[c].name: [] for c in cols}
    index: list[str] = []
    for spec in specs:
        index.append(spec.label)
        best: list[str] = []
        worst: list[str] = []
        if spec.higher_is_better is not None:
            ranked = table.loc[[c for c in rank_labels if c in table.index], spec.key]
            best, worst = rank_groups(ranked, spec.higher_is_better, display_decimals(spec))
        for c in cols:
            text = format_value(table.loc[c, spec.key], spec)
            if c in best:
                text += BEST_MARK
            elif c in worst:
                text += WORST_MARK
            out[styles[c].name].append(text)
    return pd.DataFrame(out, index=pd.Index(index, name="Metrica"))


def show_table(frame: pd.DataFrame, column_help: dict[str, str] | None = None) -> None:
    """Render a formatted table with bold best values (symbols carry the meaning too)."""

    def emphasise(value: str) -> str:
        return "font-weight: 700" if isinstance(value, str) and value.endswith(BEST_MARK) else ""

    styler = frame.style.map(emphasise)
    column_config = {
        name: st.column_config.TextColumn(name, help=text)
        for name, text in (column_help or {}).items()
    }
    st.dataframe(styler, column_config=column_config or None, height="content")


def table_legend() -> None:
    st.caption(
        "▲ valore migliore · ▼ valore peggiore per la singola metrica tra gli strumenti "
        "selezionati (il benchmark esterno non è classificato). Il confronto è descrittivo e "
        "non costituisce una raccomandazione."
    )


# ---------------------------------------------------------------------------
# Cost simulator inputs (shared by the Costs page and the PDF page)
# ---------------------------------------------------------------------------
DIST_COLUMN = "Proventi distribuiti (% annuo)"
WHITELIST_COLUMN = "Titoli di Stato white list (%)"
TAX_COLUMNS = (DIST_COLUMN, WHITELIST_COLUMN)
COST_COLUMNS = (
    "TER (%)",
    "Sottoscrizione (%)",
    "Rimborso (%)",
    "Negoziazione (€/operazione)",
    "Spread denaro-lettera (pb)",
    *TAX_COLUMNS,
)


@st.cache_data(show_spinner=False, max_entries=20)
def read_kid_cached(content: bytes) -> KidData:
    """Read a KID once per uploaded file (the bytes are the cache key)."""
    return read_kid(content)


def cost_tax_from_state() -> bool:
    """Whether the user asked to include Italian taxation in the cost simulator."""
    return bool(st.session_state.get("p_cost_tax", False))


def cost_common_from_state() -> dict[str, float]:
    """Common simulator inputs (initial amount, monthly plan, horizon, gross return in %)."""
    defaults = {
        "initial": config.DEFAULT_INITIAL_INVESTMENT,
        "monthly": config.DEFAULT_MONTHLY_CONTRIBUTION,
        "years": float(config.DEFAULT_HORIZON_YEARS),
        "gross_pct": config.DEFAULT_GROSS_RETURN * 100,
    }
    saved = st.session_state.get("p_cost_common") or {}
    return {k: float(saved.get(k, v)) for k, v in defaults.items()}


def _default_cost_row(label: str, result: AnalysisResult) -> dict[str, float]:
    info = result.infos.get(label)
    is_fund = info is not None and info.ticker == "CSV"
    ter = info.ter if info is not None else None
    inst = info.instrument if info is not None else None
    distributing = inst is not None and inst.distribution != config.ACC
    dist_yield = info.distribution_yield if info is not None else None
    return {
        "TER (%)": float("nan") if ter is None else round(ter * 100, 4),
        "Sottoscrizione (%)": 0.0,
        "Rimborso (%)": 0.0,
        "Negoziazione (€/operazione)": 0.0 if is_fund else config.DEFAULT_TRADE_FEE_EUR,
        "Spread denaro-lettera (pb)": 0.0 if is_fund else config.DEFAULT_SPREAD_BPS,
        DIST_COLUMN: round(dist_yield * 100, 2) if distributing and dist_yield else 0.0,
        WHITELIST_COLUMN: 100.0 if inst is not None and inst.category == config.CAT_GOV else 0.0,
    }


def cost_rows_from_state(result: AnalysisResult) -> pd.DataFrame:
    """Per-instrument cost inputs: saved edits when available, otherwise defaults."""
    saved: dict[str, dict[str, float]] = st.session_state.get("p_cost_rows") or {}
    rows = {
        label: {**_default_cost_row(label, result), **saved.get(label, {})}
        for label in result.labels
    }
    frame = pd.DataFrame.from_dict(rows, orient="index")[list(COST_COLUMNS)]
    frame.index.name = "Strumento"
    return frame


def _number(row: pd.Series, column: str) -> float:
    value = row.get(column, 0.0)
    return 0.0 if value is None or pd.isna(value) else float(value)


def build_cost_params(
    common: dict[str, float], rows: pd.DataFrame, taxed: bool = False
) -> tuple[dict[str, CostParams], list[str]]:
    """Simulator inputs for every row of the cost editor, plus the labels without a TER."""
    params: dict[str, CostParams] = {}
    missing_ter: list[str] = []
    for label, row in rows.iterrows():
        if pd.isna(row["TER (%)"]):
            missing_ter.append(str(label))
        params[str(label)] = CostParams(
            initial=common["initial"],
            monthly=common["monthly"],
            years=int(common["years"]),
            gross_return=common["gross_pct"] / 100.0,
            ter=_number(row, "TER (%)") / 100.0,
            entry_fee=_number(row, "Sottoscrizione (%)") / 100.0,
            exit_fee=_number(row, "Rimborso (%)") / 100.0,
            trade_fee=_number(row, "Negoziazione (€/operazione)"),
            spread_bps=_number(row, "Spread denaro-lettera (pb)"),
            distribution_yield=_number(row, DIST_COLUMN) / 100.0 if taxed else 0.0,
            tax=TaxParams(whitelist_share=_number(row, WHITELIST_COLUMN) / 100.0)
            if taxed
            else None,
        )
    return params, missing_ter


def compute_costs(
    result: AnalysisResult, common: dict[str, float], rows: pd.DataFrame, taxed: bool = False
) -> tuple[pd.DataFrame, dict[str, Any], str, list[str]]:
    """Run the simulator for every instrument.

    Returns the summary table, the simulation results, a one-line description of the
    assumptions and the labels whose TER is missing (treated as 0 and flagged).
    """
    from fundselector.costs import compare

    params, missing_ter = build_cost_params(common, rows, taxed)
    table, sims = compare(params)
    from fundselector.formatting import fmt_eur

    pac = f", PAC {fmt_eur(common['monthly'], 0)}/mese" if common["monthly"] > 0 else ""
    assumptions = (
        f"{fmt_eur(common['initial'], 0)} iniziali{pac}, orizzonte {int(common['years'])} anni, "
        f"rendimento lordo ipotizzato {fmt_pct(common['gross_pct'] / 100.0)}"
    )
    if taxed:
        assumptions += ", fiscalità italiana inclusa (persona fisica, regime amministrato)"
    return table, sims, assumptions, missing_ter
