"""Saving and loading the configuration as JSON: round trip and validation errors."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest

from fundselector import config
from fundselector.analysis import InstrumentRef
from fundselector.persistence import config_from_json, config_to_json


def full_state() -> dict[str, object]:
    fund = pd.Series(
        [100.0, 101.5, 99.8], index=pd.DatetimeIndex(["2024-01-31", "2024-02-29", "2024-03-29"])
    )
    return {
        "p_category": config.CAT_WORLD_ALL,
        "p_labels": ["VWCE", "ACWI", "IWDA.AS", "Fondo Alfa"],
        "p_bench_mode": "personalizzato",
        "p_bench_label": "IWDA.AS",
        "p_period": "Personalizzato",
        "p_custom_start": date(2022, 1, 3),
        "p_custom_end": date(2025, 6, 30),
        "p_rf_pct": 2.5,
        "p_cost_common": {"initial": 5000.0, "monthly": 100.0, "years": 10.0, "gross_pct": 4.0},
        "p_cost_rows": {"VWCE": {"TER (%)": 0.22}},
        "p_custom": {
            "IWDA.AS": InstrumentRef.yahoo("iwda.as"),
            "Fondo Alfa": InstrumentRef.csv("Fondo Alfa"),
        },
        "p_custom_names": {"IWDA.AS": "iShares Core MSCI World"},
        "p_csv_series": {"Fondo Alfa": fund},
        "p_csv_synthetic": ["Fondo Alfa"],
        "unrelated_widget_key": "not saved",
    }


def test_round_trip_restores_every_persisted_value() -> None:
    state = full_state()
    restored = config_from_json(config_to_json(state))
    for key in ("p_category", "p_labels", "p_bench_mode", "p_bench_label", "p_period"):
        assert restored[key] == state[key]
    assert restored["p_custom_start"] == date(2022, 1, 3)
    assert restored["p_custom_end"] == date(2025, 6, 30)
    assert restored["p_rf_pct"] == pytest.approx(2.5)
    assert restored["p_cost_common"]["monthly"] == pytest.approx(100.0)
    assert restored["p_custom"]["IWDA.AS"] == InstrumentRef("IWDA.AS", "yahoo", "IWDA.AS")
    assert restored["p_custom"]["Fondo Alfa"].kind == "csv"
    assert restored["p_custom_names"]["IWDA.AS"] == "iShares Core MSCI World"
    pd.testing.assert_series_equal(
        restored["p_csv_series"]["Fondo Alfa"],
        state["p_csv_series"]["Fondo Alfa"],
        check_names=False,
        check_freq=False,
    )
    assert restored["p_csv_synthetic"] == ["Fondo Alfa"]
    assert "unrelated_widget_key" not in restored


def test_saved_file_is_readable_json_with_format_marker() -> None:
    payload = json.loads(config_to_json(full_state()))
    assert payload["format"] == "fund-selector-config" and payload["version"] == 1
    assert payload["csv"]["Fondo Alfa"][0] == ["2024-01-31", 100.0]


def test_minimal_state_gets_defaults() -> None:
    text = config_to_json(
        {"p_category": config.CAT_WORLD_DEV, "p_labels": [], "p_period": "5 anni"}
    )
    restored = config_from_json(text)
    assert restored["p_rf_pct"] == pytest.approx(config.DEFAULT_RISK_FREE * 100)
    assert restored["p_custom"] == {} and restored["p_csv_series"] == {}


def mutate(**changes: object) -> str:
    payload = json.loads(config_to_json(full_state()))
    for key, value in changes.items():
        if key in ("format", "version", "custom"):
            payload[key] = value
        else:
            payload["state"][key] = value
    return json.dumps(payload)


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("{not json", "non è un JSON valido"),
        ("[1, 2]", "non è una configurazione"),
        (mutate(format="altro"), "non è una configurazione"),
        (mutate(version=99), "Versione"),
        (mutate(p_category="Criptovalute"), "Categoria"),
        (mutate(p_period="7 anni"), "Periodo"),
        (mutate(p_labels="VWCE"), "strumenti"),
        (mutate(custom=[{"label": "X", "kind": "curated", "ticker": "X"}]), "Tipo di strumento"),
    ],
)
def test_invalid_files_are_rejected_with_clear_messages(text: str, fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        config_from_json(text)
