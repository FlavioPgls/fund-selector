"""The conclusion must be deterministic, numeric, conditional and never a recommendation."""

import pandas as pd
import pytest

from fundselector.conclusion import CRITERIA, ConclusionInputs, build_conclusion

FORBIDDEN = ("compra", "acquista", "consigliamo", "raccomandiamo", "il migliore in assoluto")


def make_inputs(**overrides: object) -> ConclusionInputs:
    metrics = pd.DataFrame(
        {
            "cagr": [0.072, 0.065, 0.051],
            "volatility": [0.168, 0.142, 0.150],
            "sharpe": [0.61, 0.85, 0.40],
            "max_drawdown": [-0.241, -0.184, -0.200],
            "dd_trough": pd.to_datetime(["2022-09-30", "2022-10-12", "2022-09-29"]),
        },
        index=["AAA", "BBB", "CCC"],
    )
    bench = pd.DataFrame(
        {
            "tracking_error": [float("nan"), 0.0035, 0.0120],
            "tracking_difference": [float("nan"), -0.0010, 0.0005],
        },
        index=["AAA", "BBB", "CCC"],
    )
    costs = pd.DataFrame({"final_net": [26_000.0, 25_400.0, 24_100.0]}, index=["BBB", "AAA", "CCC"])
    base = {
        "labels": ["AAA", "BBB", "CCC"],
        "names": {"AAA": "Fondo A", "BBB": "Fondo B", "CCC": "Fondo C"},
        "metrics": metrics,
        "bench": bench,
        "benchmark": "AAA",
        "ters": {"AAA": 0.0020, "BBB": 0.0012, "CCC": 0.0045},
        "start": pd.Timestamp("2021-12-03"),
        "end": pd.Timestamp("2026-12-03"),
        "years": 5.0,
        "risk_free": 0.02,
        "category": "Azionario Mondo",
        "cost_table": costs,
        "cost_assumptions": "10.000 € iniziali, 20 anni, rendimento lordo ipotizzato 5,0%",
    }
    base.update(overrides)
    return ConclusionInputs(**base)  # type: ignore[arg-type]


def test_same_input_same_output() -> None:
    first = build_conclusion(make_inputs()).to_text()
    second = build_conclusion(make_inputs()).to_text()
    assert first == second


def test_sentences_carry_numbers_in_italian_format() -> None:
    text = build_conclusion(make_inputs()).to_text()
    assert "AAA ha registrato il rendimento annualizzato più alto (7,2%)" in text
    assert "ma anche il drawdown massimo più profondo (-24,1%)" in text
    assert "volatilità annualizzata più contenuta è quella di BBB (14,2%)" in text
    assert "(0,85)" in text
    assert "tracking error più basso è quello di BBB (0,35%)" in text
    assert "1.900 €" in text  # 26,000 - 24,100
    assert "TER indicativo più basso è quello di BBB (0,12%)" in text


def test_conditional_language_and_limits() -> None:
    conclusion = build_conclusion(make_inputs())
    text = conclusion.to_text()
    assert text.startswith("Sulla base dei criteri selezionati")
    assert "non sono indicativi di quelli futuri" in text
    assert "di media lunghezza (5 anni)" in text or "(5,0 anni)" in text
    lowered = text.lower()
    for word in FORBIDDEN:
        assert word not in lowered
    assert "Nessuno strumento è indicato come scelta migliore in assoluto" in text


def test_profiles_list_where_each_instrument_emerges() -> None:
    profiles = build_conclusion(make_inputs()).profiles
    assert profiles[0] == "AAA emerge per: rendimento storico più alto."
    assert profiles[1].startswith("BBB emerge per: minimo rischio")
    assert "minimo costo" in profiles[1]
    assert profiles[2] == "CCC non risulta in testa su nessuno dei criteri considerati."


def test_subset_of_criteria_and_missing_costs() -> None:
    inputs = make_inputs(criteria=("Rischio",), cost_table=None, ters={"AAA": None})
    conclusion = build_conclusion(inputs)
    assert len(conclusion.criteria) == 1
    assert "rendimento annualizzato" not in " ".join(conclusion.criteria)


def test_short_period_is_flagged() -> None:
    text = build_conclusion(make_inputs(years=1.5)).to_text()
    assert "breve" in text


@pytest.mark.parametrize("criterion", CRITERIA)
def test_each_criterion_alone_is_stable(criterion: str) -> None:
    a = build_conclusion(make_inputs(criteria=(criterion,))).to_text()
    b = build_conclusion(make_inputs(criteria=(criterion,))).to_text()
    assert a == b


def test_ties_are_reported_for_all_instruments() -> None:
    # BBB and CCC share the lowest TER: both must be named, and both "emerge" on costs
    inputs = make_inputs(ters={"AAA": 0.0020, "BBB": 0.0012, "CCC": 0.0012})
    conclusion = build_conclusion(inputs)
    text = conclusion.to_text()
    assert "TER indicativo più basso è quello di BBB e CCC (0,12%)" in text
    assert "minimo costo" in conclusion.profiles[2]


def test_values_equal_at_display_precision_are_ties() -> None:
    metrics = make_inputs().metrics.copy()
    metrics["sharpe"] = [0.6839, 0.6831, 0.40]  # both shown as 0,68
    text = build_conclusion(make_inputs(metrics=metrics)).to_text()
    assert "il valore più alto è di AAA e BBB (0,68)" in text
