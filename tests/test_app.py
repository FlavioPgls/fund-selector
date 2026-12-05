"""Integration: run every page with streamlit.testing (synthetic cache, no network)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from fundselector import config
from fundselector.analysis import InstrumentRef, Selection
from fundselector.data import make_synthetic_series

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    "pages/1_Selezione_e_Periodo.py",
    "pages/2_Performance_e_Rischio.py",
    "pages/3_Confronto_vs_Benchmark.py",
    "pages/4_Impatto_dei_Costi.py",
    "pages/5_Scheda_PDF.py",
    "pages/6_Metodologia_e_Limiti.py",
    "pages/7_Scorecard_Illustrativa.py",
]
TIMEOUT = 60


def world_state(**overrides: object) -> dict[str, object]:
    labels = ["VWCE", "ACWI", "VWRL"]
    state: dict[str, object] = {
        "p_category": config.CAT_WORLD_ALL,
        "p_labels": labels,
        "p_custom": {},
        "p_custom_names": {},
        "p_csv_series": {},
        "p_csv_synthetic": [],
        "p_bench_mode": "categoria",
        "p_bench_label": "",
        "p_period": "5 anni",
        "p_custom_start": None,
        "p_custom_end": None,
        "p_rf_pct": 2.0,
        "selection": Selection(
            config.CAT_WORLD_ALL,
            [InstrumentRef.curated(f"{lab}.MI") for lab in labels],
            InstrumentRef.curated("VWCE.MI"),
            period="5 anni",
        ),
    }
    state.update(overrides)
    return state


def run_page(path: str, state: dict[str, object] | None = None) -> AppTest:
    """Run a page through the real router (app.py), as Streamlit does in production."""
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT)
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.switch_page(path)
    at.run()
    return at


def assert_clean(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def test_home_renders(synthetic_cache: Path) -> None:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT)
    at.run()
    assert not at.exception
    assert at.title[0].value == "Fund Selector"
    texts = " ".join(m.value for m in at.markdown)
    assert "Confronta" in texts and "Misura" in texts and "Spiega" in texts
    assert "DATI SINTETICI DI ESEMPIO" in texts  # the synthetic cache must be flagged
    assert "Non costituisce consulenza" in texts


@pytest.mark.parametrize("page", PAGES)
def test_pages_without_selection_show_guidance(synthetic_cache: Path, page: str) -> None:
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]


def test_full_flow_selection_to_pdf(synthetic_cache: Path) -> None:
    state = world_state()
    for page in PAGES:
        at = run_page(page, state)
        assert_clean(at)
    at = run_page("pages/5_Scheda_PDF.py", state)
    generate = next(b for b in at.button if b.label == "Genera la scheda PDF")
    generate.click().run()
    assert_clean(at)
    pdf = at.session_state["pdf_bytes"]
    assert pdf[:4] == b"%PDF"
    conclusion = next(t for t in at.text_area if t.label.startswith("Conclusione"))
    assert conclusion.value.startswith("Sulla base dei criteri selezionati")


def test_selection_page_builds_selection(synthetic_cache: Path) -> None:
    at = run_page("pages/1_Selezione_e_Periodo.py", world_state(selection=None))
    assert_clean(at)
    selection = at.session_state["selection"]
    assert selection is not None
    assert [r.label for r in selection.instruments] == ["VWCE", "ACWI", "VWRL"]


def test_single_instrument_is_rejected(synthetic_cache: Path) -> None:
    at = run_page("pages/1_Selezione_e_Periodo.py", world_state(p_labels=["VWCE"], selection=None))
    assert not at.exception
    assert at.session_state["selection"] is None
    assert any("almeno 2" in w.value for w in at.warning)


def test_benchmark_equal_to_instrument_shows_nd(synthetic_cache: Path) -> None:
    at = run_page("pages/3_Confronto_vs_Benchmark.py", world_state())
    assert_clean(at)
    assert any("n.d." in c.value for c in at.caption)


def test_short_period_and_csv_fund(synthetic_cache: Path) -> None:
    end = pd.Timestamp.today().normalize()
    fund = make_synthetic_series(end - pd.DateOffset(months=8), end, 0.03, 0.1, seed=5)
    selection = Selection(
        config.CAT_WORLD_ALL,
        [InstrumentRef.curated("VWCE.MI"), InstrumentRef.csv("Fondo Beta")],
        InstrumentRef.curated("VWCE.MI"),
        period="Massimo comune",
        csv_series={"Fondo Beta": fund},
    )
    for page in PAGES[1:5]:
        at = run_page(page, world_state(selection=selection))
        assert_clean(at)
    at = run_page("pages/2_Performance_e_Rischio.py", world_state(selection=selection))
    notes = " ".join(e.value for e in at.markdown)
    assert "inferiore a 12 mesi" in notes


def test_costs_page_with_zero_costs_and_one_year(synthetic_cache: Path) -> None:
    zero_rows = {
        lab: {
            "TER (%)": 0.0,
            "Sottoscrizione (%)": 0.0,
            "Rimborso (%)": 0.0,
            "Negoziazione (€/operazione)": 0.0,
            "Spread denaro-lettera (pb)": 0.0,
        }
        for lab in ("VWCE", "ACWI", "VWRL")
    }
    state = world_state(
        p_cost_common={"initial": 10_000.0, "monthly": 0.0, "years": 1.0, "gross_pct": 5.0},
        p_cost_rows=zero_rows,
    )
    at = run_page("pages/4_Impatto_dei_Costi.py", state)
    assert_clean(at)
    values = [m.value for m in at.metric]
    assert "10.500 €" in values  # 10,000 * 1.05 with no costs


def test_scorecard_rejects_weights_not_summing_to_100(synthetic_cache: Path) -> None:
    weights = {
        "Rendimento": 50,
        "Rischio": 0,
        "Sharpe": 0,
        "Drawdown": 0,
        "Tracking error": 0,
        "Costi": 0,
    }
    at = run_page("pages/7_Scorecard_Illustrativa.py", world_state(p_weights=weights))
    assert not at.exception
    assert any("100%" in e.value for e in at.error)
