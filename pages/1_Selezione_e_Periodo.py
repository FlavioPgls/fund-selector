"""Page 1 — category, instruments, custom tickers / CSV funds, benchmark, period, risk-free rate."""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import config, ui
from fundselector.analysis import KIND_CSV, InstrumentRef
from fundselector.data import (
    DataError,
    clean_series,
    csv_declares_synthetic,
    get_series,
    history_years,
    parse_nav_csv,
)
from fundselector.formatting import fmt_date, fmt_pct, fmt_ter
from fundselector.persistence import config_from_json, config_to_json

logger = logging.getLogger(__name__)

ui.page_header(
    "Selezione e periodo",
    "Scegli la categoria, da 2 a 5 strumenti, il benchmark di riferimento e il periodo di analisi.",
)
ui.init_state()
ui.synthetic_banner()
state = st.session_state


def seed(widget_key: str, persisted_key: str) -> None:
    """Restore a widget value from its persisted copy (widget keys vanish across pages)."""
    if widget_key not in state:
        state[widget_key] = state[persisted_key]


def on_category_change() -> None:
    category = state["w_category"]
    state["p_category"] = category
    state["p_labels"] = [i.short for i in config.instruments_in(category)]
    state["p_bench_mode"] = "categoria"
    state["p_bench_label"] = ""
    for key in ("w_labels", "w_bench_mode", "w_bench_label"):
        state.pop(key, None)


def add_to_selection(label: str) -> None:
    labels = list(state["p_labels"])
    if label not in labels and len(labels) < config.MAX_INSTRUMENTS:
        labels.append(label)
    state["p_labels"] = labels
    state.pop("w_labels", None)


def describe(label: str) -> str:
    inst = next((i for i in config.UNIVERSE if i.short == label), None)
    if inst is not None:
        return f"{label} · {inst.name}"
    name = state["p_custom_names"].get(label, label)
    ref = state["p_custom"].get(label)
    if ref is not None and ref.kind == KIND_CSV:
        return f"{label} · {config.USER_DATA_LABEL} (CSV)"
    return f"{label} · {name} (ticker personalizzato)"


# ---------------------------------------------------------------------------
# Data status and refresh
# ---------------------------------------------------------------------------
with st.expander("Stato e aggiornamento dei dati", icon=":material/database:"):
    st.caption(ui.data_status_text())
    st.markdown(
        "I prezzi sono letti dalla cache locale (`data/cache/`). L'aggiornamento scarica da Yahoo "
        "Finance l'intera storia dei 20 strumenti dell'universo; richiede circa un minuto."
    )
    if st.button("Aggiorna i dati da Yahoo Finance", icon=":material/refresh:"):
        progress = st.progress(0.0, text="Download in corso…")
        failures: list[str] = []
        for n, inst in enumerate(config.UNIVERSE, start=1):
            try:
                get_series(inst.ticker, refresh=True)
            except DataError as exc:
                failures.append(f"{inst.ticker}: {exc}")
            progress.progress(n / len(config.UNIVERSE), text=f"Scaricato {inst.ticker}")
        progress.empty()
        st.cache_data.clear()
        if failures:
            st.warning(
                "Alcuni strumenti non sono stati aggiornati (resta valida la cache precedente):\n\n"
                + "\n".join(f"- {f}" for f in failures)
            )
        else:
            st.success("Dati aggiornati.")

# ---------------------------------------------------------------------------
# 1. Category and instruments
# ---------------------------------------------------------------------------
st.subheader("1. Categoria e strumenti")
seed("w_category", "p_category")
st.selectbox("Categoria", config.CATEGORIES, key="w_category", on_change=on_category_change)
category: str = state["w_category"]
state["p_category"] = category

curated = [i.short for i in config.instruments_in(category)]
options = curated + [label for label in state["p_custom"] if label not in curated]
state["p_labels"] = [label for label in state["p_labels"] if label in options]
if "w_labels" in state:
    state["w_labels"] = [label for label in state["w_labels"] if label in options]
seed("w_labels", "p_labels")
st.multiselect(
    f"Strumenti da confrontare (da {config.MIN_INSTRUMENTS} a {config.MAX_INSTRUMENTS})",
    options,
    key="w_labels",
    format_func=describe,
    max_selections=config.MAX_INSTRUMENTS,
    placeholder="Scegli gli strumenti",
)
state["p_labels"] = list(state["w_labels"])
labels: list[str] = state["p_labels"]

if len(labels) < config.MIN_INSTRUMENTS:
    st.warning(
        f"Seleziona almeno {config.MIN_INSTRUMENTS} strumenti per avviare il confronto "
        f"(attualmente: {len(labels)})."
    )


def reference_rows(selected: list[str]) -> pd.DataFrame:
    rows = []
    for label in selected:
        inst = next((i for i in config.UNIVERSE if i.short == label), None)
        if inst is not None:
            rows.append(
                {
                    "Strumento": label,
                    "Nome": inst.name,
                    "Emittente": inst.issuer,
                    "ISIN": inst.isin or "n.d. (da verificare)",
                    "TER": fmt_ter(inst.ter),
                    "Proventi": inst.distribution,
                    "Replica": inst.replication,
                    "Indice": inst.index,
                    "Veicolo": inst.vehicle,
                }
            )
        else:
            ref = state["p_custom"].get(label)
            is_csv = ref is not None and ref.kind == KIND_CSV
            rows.append(
                {
                    "Strumento": label,
                    "Nome": state["p_custom_names"].get(label, label),
                    "Emittente": "n.d.",
                    "ISIN": "n.d. (da verificare)",
                    "TER": "n.d. (inseriscilo nella pagina Costi)",
                    "Proventi": "n.d.",
                    "Replica": "n.d.",
                    "Indice": "n.d.",
                    "Veicolo": config.USER_DATA_LABEL if is_csv else "Ticker Yahoo Finance",
                }
            )
    return pd.DataFrame(rows)


if labels:
    st.dataframe(reference_rows(labels), hide_index=True, height="content")
    st.caption(
        "Anagrafica verificata sulle schede justETF il 05/12/2026. TER, ISIN e indice sono "
        f"indicativi: {config.TER_LABEL}. Gli ETC sull'oro non sono fondi UCITS."
    )

# ---------------------------------------------------------------------------
# 2. Instruments not in the list
# ---------------------------------------------------------------------------
st.subheader("2. Aggiungi strumenti non in elenco")
tab_ticker, tab_csv = st.tabs(["Ticker Yahoo Finance", "Fondo da file CSV"])

with tab_ticker:
    with st.form("add_ticker", clear_on_submit=False):
        symbol = st.text_input(
            "Simbolo Yahoo Finance",
            placeholder="es. IWDA.AS, EUNL.DE, CSNDX.MI",
            help="Per Borsa Italiana usa il suffisso .MI. Il simbolo viene verificato scaricandone la storia.",
        )
        submitted = st.form_submit_button("Verifica e aggiungi", icon=":material/add:")
    if submitted:
        ref = InstrumentRef.yahoo(symbol)
        known = config.get_instrument(ref.ticker)
        if not symbol.strip():
            st.warning("Inserisci un simbolo.")
        elif known is not None:
            st.info(
                f"{known.short} è già nell'universo verificato (categoria «{known.category}»): "
                "selezionalo dalla categoria per avere anche l'anagrafica."
            )
        else:
            try:
                with st.spinner(f"Verifica di {ref.ticker} su Yahoo Finance…"):
                    series, meta = get_series(ref.ticker, refresh=True, custom=True)
                cleaned, report = clean_series(series, ref.label)
            except DataError as exc:
                st.error(str(exc))
            else:
                state["p_custom"][ref.label] = ref
                state["p_custom_names"][ref.label] = meta.name
                add_to_selection(ref.label)
                st.success(
                    f"Aggiunto {ref.label} · {meta.name} · valuta {meta.currency or 'n.d.'} · "
                    f"storia dal {fmt_date(cleaned.index[0])} ({history_years(cleaned):.1f} anni)."
                )
                if meta.currency and meta.currency.upper() != "EUR":
                    st.warning(
                        f"Lo strumento è quotato in {meta.currency}: il confronto con strumenti "
                        "in euro include l'effetto del cambio."
                    )
                if history_years(cleaned) < config.MIN_HISTORY_YEARS:
                    st.warning(
                        "La storia disponibile è inferiore a 3 anni: il periodo comune sarà breve."
                    )
                for message in report.messages():
                    st.warning(message)
                st.rerun()

with tab_csv:
    st.markdown(
        "Per fondi comuni non quotati su Yahoo Finance: file con una colonna **data** e una colonna "
        "**valore quota (NAV)**. Separatore `,` o `;`, decimali con virgola o punto, date "
        "`gg/mm/aaaa` o `aaaa-mm-gg`. Lo strumento sarà indicato come *Dati forniti dall'utente*."
    )
    sample_path = config.SAMPLE_DIR / "esempio_fondo.csv"
    if sample_path.exists():
        st.download_button(
            "Scarica il file di esempio (dati sintetici, solo formato)",
            sample_path.read_bytes(),
            file_name="esempio_fondo.csv",
            mime="text/csv",
            icon=":material/download:",
        )
    with st.form("add_csv", clear_on_submit=True):
        fund_name = st.text_input(
            "Nome breve del fondo", max_chars=24, placeholder="es. Fondo Azionario A"
        )
        upload = st.file_uploader("File CSV", type=["csv", "txt"])
        submitted_csv = st.form_submit_button("Importa il fondo", icon=":material/upload:")
    if submitted_csv:
        name = (fund_name or "").strip()
        reserved = {i.short for i in config.UNIVERSE}
        if not name:
            st.warning("Indica un nome breve per il fondo.")
        elif name in reserved or (
            name in state["p_custom"] and state["p_custom"][name].kind != KIND_CSV
        ):
            st.warning("Questo nome è già usato da un altro strumento: scegline uno diverso.")
        elif upload is None:
            st.warning("Carica un file CSV.")
        else:
            content = upload.getvalue()
            try:
                series, warnings = parse_nav_csv(content, label=name)
            except DataError as exc:
                st.error(str(exc))
            else:
                ref = InstrumentRef.csv(name)
                state["p_custom"][ref.label] = ref
                state["p_custom_names"][ref.label] = f"{name} ({config.USER_DATA_LABEL})"
                state["p_csv_series"][ref.label] = series
                synthetic = set(state["p_csv_synthetic"])
                if csv_declares_synthetic(content):
                    synthetic.add(ref.label)
                else:
                    synthetic.discard(ref.label)
                state["p_csv_synthetic"] = sorted(synthetic)
                add_to_selection(ref.label)
                st.success(
                    f"Importato «{name}»: {len(series)} valori quota dal {fmt_date(series.index[0])} "
                    f"al {fmt_date(series.index[-1])}."
                )
                for warning in warnings:
                    st.warning(warning)
                if ref.label in synthetic:
                    st.warning(
                        f"Il file dichiara {config.SYNTHETIC_LABEL}: i risultati saranno etichettati come tali."
                    )

if state["p_custom"] and st.button("Rimuovi gli strumenti aggiunti", icon=":material/delete:"):
    removed = set(state["p_custom"])
    state["p_custom"] = {}
    state["p_custom_names"] = {}
    state["p_csv_series"] = {}
    state["p_csv_synthetic"] = []
    state["p_labels"] = [lab for lab in state["p_labels"] if lab not in removed]
    if state["p_bench_label"] in removed:
        state["p_bench_mode"], state["p_bench_label"] = "categoria", ""
    for key in ("w_labels", "w_bench_mode", "w_bench_label"):
        state.pop(key, None)
    st.rerun()

# ---------------------------------------------------------------------------
# 3. Benchmark
# ---------------------------------------------------------------------------
st.subheader("3. Benchmark di riferimento")
default_bench = config.get_instrument(config.default_benchmark(category))
assert default_bench is not None
modes = {
    "categoria": f"Riferimento della categoria: {default_bench.short} ({default_bench.index})",
    "selezionato": "Uno degli strumenti selezionati",
    "personalizzato": "Altro strumento (universo, ticker o CSV aggiunti)",
}
seed("w_bench_mode", "p_bench_mode")
st.radio("Benchmark", list(modes), key="w_bench_mode", format_func=modes.__getitem__)
mode = state["w_bench_mode"]
state["p_bench_mode"] = mode
bench_options: list[str] = []
if mode == "selezionato":
    bench_options = labels
elif mode == "personalizzato":
    bench_options = [i.short for i in config.UNIVERSE] + [
        lab for lab in state["p_custom"] if lab not in labels
    ]
if bench_options:
    if state.get("w_bench_label") not in bench_options:
        state["w_bench_label"] = (
            state["p_bench_label"] if state["p_bench_label"] in bench_options else bench_options[0]
        )
    st.selectbox(
        "Strumento usato come benchmark", bench_options, key="w_bench_label", format_func=describe
    )
    state["p_bench_label"] = state["w_bench_label"]
else:
    state["p_bench_label"] = ""
st.info(config.BENCHMARK_PROXY_NOTE, icon=":material/info:")

# ---------------------------------------------------------------------------
# 4. Period and parameters
# ---------------------------------------------------------------------------
st.subheader("4. Periodo e parametri")
seed("w_period", "p_period")
st.segmented_control("Periodo di analisi", config.PERIOD_OPTIONS, key="w_period", required=True)
state["p_period"] = state["w_period"] or config.DEFAULT_PERIOD
if state["p_period"] == "Personalizzato":
    today = date.today()
    if not isinstance(state["p_custom_start"], date):
        state["p_custom_start"] = date(today.year - 5, today.month, 1)
    if not isinstance(state["p_custom_end"], date):
        state["p_custom_end"] = today
    seed("w_custom_start", "p_custom_start")
    seed("w_custom_end", "p_custom_end")
    c1, c2 = st.columns(2)
    c1.date_input(
        "Data di inizio", key="w_custom_start", format="DD/MM/YYYY", min_value=date(2000, 1, 1)
    )
    c2.date_input(
        "Data di fine", key="w_custom_end", format="DD/MM/YYYY", min_value=date(2000, 1, 1)
    )
    state["p_custom_start"], state["p_custom_end"] = state["w_custom_start"], state["w_custom_end"]
    if state["p_custom_start"] >= state["p_custom_end"]:
        st.warning("La data di inizio deve precedere la data di fine.")

seed("w_rf", "p_rf_pct")
st.number_input(
    "Tasso privo di rischio annuo (%)",
    min_value=-1.0,
    max_value=15.0,
    step=0.1,
    format="%.2f",
    key="w_rf",
    help=(
        "Ipotesi segnaposto (default 2,0%), non un tasso di mercato corrente: aggiornala ad esempio "
        "con il rendimento dei BOT a 12 mesi o con l'€STR. Usata per Sharpe, Sortino e alpha."
    ),
)
state["p_rf_pct"] = float(state["w_rf"])

# ---------------------------------------------------------------------------
# 5. Summary of the common period
# ---------------------------------------------------------------------------
selection = ui.build_selection_from_state()
custom_invalid = (
    state["p_period"] == "Personalizzato" and state["p_custom_start"] >= state["p_custom_end"]
)
state["selection"] = None if custom_invalid else selection

st.subheader("5. Riepilogo")
if state["selection"] is None:
    st.info("Completa la selezione per vedere il periodo comune di analisi.")
else:
    try:
        with st.spinner("Allineamento delle serie…"):
            result = ui.run_cached_analysis(state["selection"])
    except DataError as exc:
        st.error(str(exc))
        state["selection"] = None
    except Exception:
        logger.exception("Unexpected error while building the summary")
        st.error("Impossibile completare l'analisi con questa selezione: prova a modificarla.")
        state["selection"] = None
    else:
        rows = [
            {
                "Strumento": label + (" (benchmark)" if label == result.benchmark else ""),
                "Fonte": result.infos[label].source_label,
                "Inizio storia utilizzabile": fmt_date(result.first_dates[label]),
            }
            for label in result.all_columns
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True, height="content")
        c1, c2, c3 = st.columns(3)
        c1.metric("Inizio periodo comune", fmt_date(result.common_start))
        c2.metric("Periodo analizzato", result.period_text())
        c3.metric("Tasso privo di rischio (ipotesi)", fmt_pct(result.selection.risk_free))
        for warning in result.warnings:
            st.warning(warning)
        st.page_link(
            ui.PAGE_PERFORMANCE,
            label="Prosegui: Performance e rischio",
            icon=":material/arrow_forward:",
        )

# ---------------------------------------------------------------------------
# Save / load configuration (JSON)
# ---------------------------------------------------------------------------
with st.expander("Salva o carica la configurazione", icon=":material/save:"):
    st.download_button(
        "Scarica la configurazione (JSON)",
        config_to_json(dict(state)),
        file_name="fund_selector_config.json",
        mime="application/json",
        icon=":material/download:",
    )
    uploaded = st.file_uploader(
        "Carica una configurazione salvata", type=["json"], key="w_config_upload"
    )
    if uploaded is not None and st.button("Applica la configurazione", icon=":material/upload:"):
        try:
            restored = config_from_json(uploaded.getvalue())
        except (ValueError, KeyError, TypeError) as exc:
            st.error(f"Configurazione non valida: {exc}")
        else:
            for key, value in restored.items():
                state[key] = value
            for key in [
                k for k in list(state) if str(k).startswith("w_") and k != "w_config_upload"
            ]:
                del state[key]
            st.success("Configurazione caricata.")
            st.rerun()
