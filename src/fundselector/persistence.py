"""Save and load the user configuration as JSON (selection, benchmark, period, cost inputs).

User CSV series are embedded (date, value) so that a saved configuration is
self-contained. Loading validates every field and raises ``ValueError`` with an
Italian message when the file is not a valid Fund Selector configuration.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pandas as pd

from fundselector import config

FORMAT = "fund-selector-config"
VERSION = 1

BENCH_MODES = ("categoria", "indice", "selezionato", "personalizzato")

PERSISTED_KEYS = (
    "p_category",
    "p_labels",
    "p_bench_mode",
    "p_bench_label",
    "p_period",
    "p_custom_start",
    "p_custom_end",
    "p_rf_pct",
    "p_cost_common",
    "p_cost_rows",
    "p_cost_tax",
)


def _encode(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    return value


def config_to_json(state: dict[str, Any]) -> str:
    """Serialise the persisted state (``p_*`` keys) into a JSON document."""
    payload: dict[str, Any] = {"format": FORMAT, "version": VERSION}
    payload["state"] = {k: _encode(state.get(k)) for k in PERSISTED_KEYS if k in state}
    payload["custom"] = [
        {
            "label": ref.label,
            "kind": ref.kind,
            "ticker": ref.ticker,
            "name": state.get("p_custom_names", {}).get(ref.label, ref.label),
        }
        for ref in state.get("p_custom", {}).values()
    ]
    payload["csv"] = {
        label: [[d.strftime("%Y-%m-%d"), float(v)] for d, v in series.items()]
        for label, series in state.get("p_csv_series", {}).items()
    }
    payload["csv_synthetic"] = list(state.get("p_csv_synthetic", []))
    payload["csv_meta"] = {
        label: dict(meta) for label, meta in (state.get("p_csv_meta") or {}).items()
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def config_from_json(text: str | bytes) -> dict[str, Any]:
    """Parse and validate a configuration; return the ``p_*`` keys to restore."""
    from fundselector.analysis import CSV_SERIES_TYPES, SERIES_FUND, InstrumentRef

    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("Il file non è un JSON valido.") from exc
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("Il file non è una configurazione di Fund Selector.")
    if payload.get("version") != VERSION:
        raise ValueError("Versione della configurazione non supportata.")
    state = dict(payload.get("state") or {})
    if state.get("p_category") not in config.CATEGORIES:
        raise ValueError("Categoria non riconosciuta nella configurazione.")
    if state.get("p_period") not in config.PERIOD_OPTIONS:
        raise ValueError("Periodo non riconosciuto nella configurazione.")
    labels = state.get("p_labels")
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        raise ValueError("Elenco degli strumenti non valido.")
    for key in ("p_custom_start", "p_custom_end"):
        if state.get(key):
            state[key] = date.fromisoformat(state[key])
    state["p_rf_pct"] = float(state.get("p_rf_pct", config.DEFAULT_RISK_FREE * 100))

    custom: dict[str, InstrumentRef] = {}
    names: dict[str, str] = {}
    for item in payload.get("custom") or []:
        ref = InstrumentRef(str(item["label"]), str(item["kind"]), str(item.get("ticker", "")))
        if ref.kind not in ("yahoo", "csv"):
            raise ValueError(f"Tipo di strumento non valido: {ref.kind}.")
        custom[ref.label] = ref
        names[ref.label] = str(item.get("name", ref.label))
    csv_series = {}
    for label, rows in (payload.get("csv") or {}).items():
        index = pd.DatetimeIndex([r[0] for r in rows])
        csv_series[label] = pd.Series([float(r[1]) for r in rows], index=index, name=label)
    state["p_custom"] = custom
    state["p_custom_names"] = names
    state["p_csv_series"] = csv_series
    state["p_csv_synthetic"] = [str(x) for x in payload.get("csv_synthetic") or []]
    csv_meta: dict[str, dict[str, str]] = {}
    for label, meta in (payload.get("csv_meta") or {}).items():
        currency = str(meta.get("currency", "EUR"))
        series_type = str(meta.get("series_type", SERIES_FUND))
        if currency not in config.SUPPORTED_CURRENCIES:
            raise ValueError(f"Valuta non supportata per «{label}»: {currency}.")
        if series_type not in CSV_SERIES_TYPES:
            raise ValueError(f"Tipo di serie non valido per «{label}».")
        csv_meta[str(label)] = {"currency": currency, "series_type": series_type}
    state["p_csv_meta"] = csv_meta
    if state.get("p_bench_mode", "categoria") not in BENCH_MODES:
        raise ValueError("Modalità del benchmark non riconosciuta nella configurazione.")
    return state
