"""Page 1 — category, instruments, custom tickers / CSV funds, benchmark, period, risk-free rate."""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import config, ui
from fundselector.analysis import (
    CSV_SERIES_TYPES,
    KIND_CSV,
    SERIES_FUND,
    InstrumentRef,
    us_listing_message,
)
from fundselector.data import (
    DataError,
    cached_meta,
    clean_series,
    csv_declares_synthetic,
    get_series,
    history_years,
    parse_nav_csv,
)
from fundselector.formatting import fmt_date, fmt_number, fmt_pct, fmt_ter, join_labels
from fundselector.persistence import config_from_json, config_to_json

logger = logging.getLogger(__name__)

ui.page_header(
    "Selezione e periodo",
    "Scegli la categoria, da 2 a 5 strumenti, il benchmark di riferimento e il periodo di analisi.",
)
ui.init_state()
ui.synthetic_banner()
state = st.session_state
# Messages of the ticker form, kept across the rerun that refreshes the instrument list.
FLASH_KEY = "flash_add_ticker"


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


def csv_index_labels() -> list[str]:
    """CSV series declared as official indices (usable only as benchmark)."""
    return [
        label
        for label, meta in state["p_csv_meta"].items()
        if meta.get("series_type", SERIES_FUND) != SERIES_FUND and label in state["p_custom"]
    ]


def describe(label: str) -> str:
    inst = next((i for i in config.UNIVERSE if i.short == label), None)
    if inst is not None:
        return f"{label} · {inst.name}"
    index = next((i for i in config.INDICES if i.short == label), None)
    if index is not None:
        return f"{label} · {index.name}, in {index.currency} convertito in EUR"
    name = state["p_custom_names"].get(label, label)
    ref = state["p_custom"].get(label)
    if ref is not None and ref.kind == KIND_CSV:
        meta = state["p_csv_meta"].get(label, {})
        series_type = meta.get("series_type", SERIES_FUND)
        if series_type != SERIES_FUND:
            return f"{label} · indice da CSV ({series_type.lower()}, {meta.get('currency', 'EUR')})"
        return f"{label} · {config.USER_DATA_LABEL} (CSV)"
    return f"{label} · {name} (ticker personalizzato)"


# ---------------------------------------------------------------------------
# Data status and refresh
# ---------------------------------------------------------------------------
with st.expander("Stato e aggiornamento dei dati", icon=":material/database:"):
    st.caption(ui.data_status_text())
    st.markdown(
        "I prezzi sono letti dalla cache locale (`data/cache/`), aggiornata ogni settimana da un "
        "processo automatico. L'aggiornamento manuale scarica da Yahoo Finance l'intera storia "
        f"dei {len(config.UNIVERSE)} strumenti dell'universo, degli indici ufficiali e dei cambi "
        "usati per la conversione in euro; richiede circa un minuto."
    )
    if st.button("Aggiorna i dati da Yahoo Finance", icon=":material/refresh:"):
        progress = st.progress(0.0, text="Download in corso…")
        failures: list[str] = []
        tickers = config.curated_tickers()
        for n, ticker in enumerate(tickers, start=1):
            try:
                get_series(ticker, refresh=True)
            except DataError as exc:
                failures.append(f"{ticker}: {exc}")
            progress.progress(n / len(tickers), text=f"Scaricato {ticker}")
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
index_csv = set(csv_index_labels())
options = curated + [
    label for label in state["p_custom"] if label not in curated and label not in index_csv
]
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


def universe_entry(label: str) -> config.Instrument | None:
    return next((i for i in config.UNIVERSE if i.short == label), None)


def is_custom_ticker(label: str) -> bool:
    ref = state["p_custom"].get(label)
    return universe_entry(label) is None and ref is not None and ref.kind != KIND_CSV


def reference_rows(selected: list[str]) -> pd.DataFrame:
    rows = []
    for label in selected:
        inst = universe_entry(label)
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
            ticker = is_custom_ticker(label)
            meta = cached_meta(state["p_custom"][label].ticker) if ticker else None
            rows.append(
                {
                    "Strumento": label,
                    "Nome": state["p_custom_names"].get(label, label),
                    "Emittente": (meta.issuer if meta and meta.issuer else "n.d."),
                    "ISIN": "n.d. (da verificare)",
                    "TER": (
                        f"{fmt_pct(meta.ter, 2)} (Yahoo)"
                        if meta and meta.ter is not None
                        else "n.d. (inseriscilo nella pagina Costi)"
                    ),
                    "Proventi": "n.d.",
                    "Replica": "n.d.",
                    "Indice": "n.d.",
                    "Veicolo": "Ticker Yahoo Finance" if ticker else config.USER_DATA_LABEL,
                }
            )
    return pd.DataFrame(rows)


def reference_caption(selected: list[str]) -> str:
    """Provenance of the reference data actually shown in the table."""
    listed = [inst for inst in map(universe_entry, selected) if inst is not None]
    tickers = [label for label in selected if is_custom_ticker(label)]
    files = [label for label in selected if universe_entry(label) is None and label not in tickers]
    parts = []
    if listed:
        parts.append(
            "Anagrafica degli strumenti in elenco verificata sulle schede justETF il 05/12/2026."
        )
    if tickers:
        parts.append(
            f"Per {join_labels(tickers)} nome, emittente e TER provengono da Yahoo Finance e non "
            "sono verificati; ISIN, replica e indice non sono disponibili."
        )
    if files:
        parts.append(
            f"Per {join_labels(files)} (file CSV) l'anagrafica non è disponibile: il TER va "
            "inserito nella pagina Costi."
        )
    parts.append("TER e dati anagrafici sono indicativi, da verificare sul KID dell'emittente.")
    if any(inst.vehicle.startswith("ETC") for inst in listed):
        parts.append("Gli ETC sull'oro non sono fondi UCITS.")
    return " ".join(parts)


if labels:
    st.dataframe(reference_rows(labels), hide_index=True, height="content")
    st.caption(reference_caption(labels))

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
    for level, text, icon in state.pop(FLASH_KEY, []):
        getattr(st, level)(text, icon=icon)
    if submitted:
        ref = InstrumentRef.yahoo(symbol)
        known = config.get_instrument(ref.ticker)
        if not symbol.strip():
            st.warning("Inserisci un simbolo.")
        elif config.get_index(ref.ticker) is not None or ref.ticker in config.FX_TICKERS.values():
            st.info(
                f"{ref.ticker} è un indice o un cambio già gestito dall'app: gli indici ufficiali "
                "si scelgono come benchmark nella sezione 3."
            )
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
                years = history_years(cleaned)
                flash: list[tuple[str, str, str | None]] = [
                    (
                        "success",
                        f"Aggiunto {ref.label} · {meta.name} · valuta {meta.currency or 'n.d.'} · "
                        f"storia dal {fmt_date(cleaned.index[0])} "
                        f"({fmt_number(years, 1)} anni).",
                        ":material/check_circle:",
                    )
                ]
                profile = [f"emittente {meta.issuer}"] if meta.issuer else []
                if meta.ter is not None:
                    profile.append(f"TER {fmt_pct(meta.ter, 2)}")
                if profile:
                    flash.append(
                        (
                            "info",
                            f"Dati di Yahoo Finance, non verificati: {', '.join(profile)}. "
                            "Controllali sul KID; il TER è il valore iniziale nella pagina Costi.",
                            ":material/info:",
                        )
                    )
                code = config.normalise_currency(meta.currency)
                if code and code != "EUR":
                    if code in config.FX_TICKERS:
                        flash.append(
                            (
                                "info",
                                f"Lo strumento è quotato in {meta.currency}: nell'analisi la serie "
                                f"è convertita in euro con il cambio {config.FX_TICKERS[code]}.",
                                ":material/currency_exchange:",
                            )
                        )
                    else:
                        flash.append(
                            (
                                "warning",
                                f"Lo strumento è quotato in {meta.currency}, valuta non "
                                "convertibile dall'app: il confronto con strumenti in euro include "
                                "l'effetto del cambio.",
                                None,
                            )
                        )
                if meta.us_listed_fund:
                    flash.append(("warning", us_listing_message([ref.label]), ":material/flag:"))
                if years < config.MIN_HISTORY_YEARS:
                    flash.append(
                        (
                            "warning",
                            "La storia disponibile è inferiore a 3 anni: il periodo comune sarà "
                            "breve.",
                            None,
                        )
                    )
                flash += [("warning", message, None) for message in report.messages()]
                state[FLASH_KEY] = flash
                st.rerun()

with tab_csv:
    st.markdown(
        "Per fondi comuni non quotati su Yahoo Finance, oppure per un **indice ufficiale** da usare "
        "come benchmark (ad esempio l'export dei valori di fine giornata dal sito del fornitore "
        "dell'indice): file con una colonna **data** e una colonna **valore**. Separatore `,` o "
        "`;`, decimali con virgola o punto, date `gg/mm/aaaa` o `aaaa-mm-gg`. La serie sarà "
        "indicata come *Dati forniti dall'utente*."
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
            "Nome breve", max_chars=24, placeholder="es. Fondo Azionario A, MSCI World NR"
        )
        f1, f2 = st.columns([2, 1])
        series_type = f1.selectbox(
            "Contenuto del file",
            CSV_SERIES_TYPES,
            help=(
                "Un indice ufficiale viene usato solo come benchmark. Per gli ETF azionari UCITS "
                "il riferimento corretto è di norma la versione total return netta (NR)."
            ),
        )
        csv_currency = f2.selectbox(
            "Valuta della serie",
            config.SUPPORTED_CURRENCIES,
            help="Le serie in valuta estera sono convertite in euro con il cambio di Yahoo Finance.",
        )
        upload = st.file_uploader("File CSV", type=["csv", "txt"])
        submitted_csv = st.form_submit_button("Importa la serie", icon=":material/upload:")
    if submitted_csv:
        name = (fund_name or "").strip()
        reserved = {i.short for i in config.UNIVERSE}
        reserved |= {i.short for i in config.INDICES}
        if not name:
            st.warning("Indica un nome breve per la serie.")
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
                is_index = series_type != SERIES_FUND
                state["p_custom"][ref.label] = ref
                state["p_custom_names"][ref.label] = f"{name} ({config.USER_DATA_LABEL})"
                state["p_csv_series"][ref.label] = series
                state["p_csv_meta"][ref.label] = {
                    "currency": csv_currency,
                    "series_type": series_type,
                }
                synthetic = set(state["p_csv_synthetic"])
                if csv_declares_synthetic(content):
                    synthetic.add(ref.label)
                else:
                    synthetic.discard(ref.label)
                state["p_csv_synthetic"] = sorted(synthetic)
                if is_index:
                    state["p_labels"] = [lab for lab in state["p_labels"] if lab != ref.label]
                    state["p_bench_mode"], state["p_bench_label"] = "indice", ref.label
                    for key in ("w_labels", "w_bench_mode", "w_bench_label"):
                        state.pop(key, None)
                else:
                    add_to_selection(ref.label)
                kind = "valori dell'indice" if is_index else "valori quota"
                st.success(
                    f"Importato «{name}»: {len(series)} {kind} dal {fmt_date(series.index[0])} "
                    f"al {fmt_date(series.index[-1])}"
                    + (", impostato come benchmark (sezione 3)." if is_index else ".")
                )
                if series_type == config.INDEX_PRICE:
                    st.warning(
                        "Un indice di prezzo non include i dividendi: il confronto con serie "
                        "rettificate per i dividendi non è omogeneo. Se disponibile, usa la "
                        "versione total return."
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
    state["p_csv_meta"] = {}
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
index_options = [i.short for i in config.indices_for(category)] + csv_index_labels()
modes = {
    "categoria": f"ETF di riferimento della categoria: {default_bench.short} ({default_bench.index})",
    "indice": "Indice ufficiale (total return, convertito in euro)",
    "selezionato": "Uno degli strumenti selezionati",
    "personalizzato": "Altro strumento (universo, ticker o CSV aggiunti)",
}
if not index_options:
    modes.pop("indice")
    if state["p_bench_mode"] == "indice":
        state["p_bench_mode"], state["p_bench_label"] = "categoria", ""
        state.pop("w_bench_mode", None)
if state.get("w_bench_mode") not in modes:
    state.pop("w_bench_mode", None)
seed("w_bench_mode", "p_bench_mode")
st.radio("Benchmark", list(modes), key="w_bench_mode", format_func=modes.__getitem__)
mode = state["w_bench_mode"]
state["p_bench_mode"] = mode
bench_options: list[str] = []
if mode == "indice":
    bench_options = index_options
elif mode == "selezionato":
    bench_options = labels
elif mode == "personalizzato":
    bench_options = [i.short for i in config.UNIVERSE] + [
        lab for lab in state["p_custom"] if lab not in labels and lab not in index_csv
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
if mode == "indice":
    st.info(config.INDEX_BENCHMARK_NOTE, icon=":material/info:")
else:
    st.info(config.BENCHMARK_PROXY_NOTE, icon=":material/info:")
if not index_options:
    st.caption(
        "Per questa categoria non è disponibile gratuitamente su Yahoo Finance una serie total "
        "return dell'indice ufficiale: puoi importarla da CSV nella sezione 2, ad esempio "
        "dall'export dei valori di fine giornata pubblicato dal fornitore dell'indice."
    )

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
