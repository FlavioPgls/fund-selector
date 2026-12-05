"""Cost simulator against closed-form results (hand calculations in comments)."""

import pytest

from fundselector.costs import (
    CostParams,
    breakeven_extra_return,
    closed_form_value,
    compare,
    simulate,
)

BASE = CostParams(initial=10_000.0, monthly=0.0, years=10, gross_return=0.05)


def test_zero_costs_matches_compound_interest() -> None:
    # 10,000 * 1.05^10 = 16,288.946...
    res = simulate(BASE)
    assert res.final_net == pytest.approx(10_000 * 1.05**10)
    assert res.final_gross == pytest.approx(res.final_net)
    assert res.cost_impact == pytest.approx(0.0, abs=1e-9)
    assert res.costs_paid == pytest.approx(0.0, abs=1e-9)


def test_zero_costs_with_monthly_contributions_matches_closed_form() -> None:
    # C (1+g)^Y + PMT ((1+g_m)^N - 1) / g_m with g_m = 1.05^(1/12) - 1, N = 120
    params = CostParams(initial=10_000.0, monthly=200.0, years=10, gross_return=0.05)
    res = simulate(params)
    assert res.final_net == pytest.approx(closed_form_value(10_000.0, 200.0, 10, 0.05))
    assert res.contributed == pytest.approx(10_000 + 200 * 120)


def test_closed_form_with_zero_return() -> None:
    assert closed_form_value(1_000.0, 100.0, 2, 0.0) == pytest.approx(1_000 + 2_400)


def test_ter_only_equals_net_return() -> None:
    # TER withdrawn pro rata monthly: value = C * ((1 + g) * (1 - TER))^Y
    params = CostParams(initial=10_000.0, monthly=0.0, years=10, gross_return=0.05, ter=0.002)
    assert simulate(params).final_net == pytest.approx(10_000 * (1.05 * 0.998) ** 10)


def test_entry_and_exit_fees() -> None:
    entry = CostParams(10_000.0, 0.0, 10, 0.05, entry_fee=0.01)
    assert simulate(entry).final_net == pytest.approx(9_900 * 1.05**10)
    exit_ = CostParams(10_000.0, 0.0, 10, 0.05, exit_fee=0.01)
    assert simulate(exit_).final_net == pytest.approx(10_000 * 1.05**10 * 0.99)


def test_fixed_trading_fee_and_spread() -> None:
    # 5 EUR to buy and 5 EUR to sell: (10,000 - 5) * 1.05^10 - 5
    fee = CostParams(10_000.0, 0.0, 10, 0.05, trade_fee=5.0)
    assert simulate(fee).final_net == pytest.approx(9_995 * 1.05**10 - 5)
    # 20 bp spread -> half spread 0.1% paid on purchase and on sale
    spread = CostParams(10_000.0, 0.0, 10, 0.05, spread_bps=20.0)
    assert simulate(spread).final_net == pytest.approx(10_000 * 0.999 * 1.05**10 * 0.999)


def test_cost_impact_includes_lost_growth() -> None:
    params = CostParams(10_000.0, 100.0, 20, 0.05, ter=0.005, trade_fee=2.0, spread_bps=10)
    res = simulate(params)
    assert res.cost_impact > 0
    assert res.cost_impact == pytest.approx(res.final_gross - res.final_net)
    assert 0 < res.cost_impact_pct < 1
    # the impact exceeds the costs paid because paid costs no longer compound
    assert res.cost_impact > res.costs_paid
    assert len(res.path) == 20 * 12 + 1


def test_one_year_horizon_and_invalid_horizon() -> None:
    res = simulate(CostParams(1_000.0, 0.0, 1, 0.05))
    assert res.final_net == pytest.approx(1_050.0)
    with pytest.raises(ValueError):
        simulate(CostParams(1_000.0, 0.0, 0, 0.05))


def test_breakeven_matches_closed_form() -> None:
    # TER 0.10% vs 0.40%, no other costs: (1 + g + d)(1 - 0.004) = (1 + g)(1 - 0.001)
    # d = 1.05 * 0.999 / 0.996 - 1.05 = 0.0031627
    cheap = CostParams(10_000.0, 0.0, 10, 0.05, ter=0.001)
    costly = CostParams(10_000.0, 0.0, 10, 0.05, ter=0.004)
    expected = 1.05 * 0.999 / 0.996 - 1.05
    assert breakeven_extra_return(cheap, costly) == pytest.approx(expected, abs=1e-8)
    assert breakeven_extra_return(cheap, cheap) == 0.0


def test_breakeven_is_coherent_with_simulation() -> None:
    cheap = CostParams(10_000.0, 150.0, 15, 0.05, ter=0.0012, trade_fee=1.0, spread_bps=5)
    costly = CostParams(10_000.0, 150.0, 15, 0.05, ter=0.0045, entry_fee=0.01, spread_bps=20)
    extra = breakeven_extra_return(cheap, costly)
    bumped = CostParams(
        10_000.0, 150.0, 15, 0.05 + extra, ter=0.0045, entry_fee=0.01, spread_bps=20
    )
    assert simulate(bumped).final_net == pytest.approx(simulate(cheap).final_net, rel=1e-8)
    assert extra > 0


def test_compare_orders_by_final_value() -> None:
    table, results = compare(
        {
            "CHEAP": CostParams(10_000.0, 0.0, 10, 0.05, ter=0.001),
            "COSTLY": CostParams(10_000.0, 0.0, 10, 0.05, ter=0.004),
        }
    )
    assert list(table.index) == ["CHEAP", "COSTLY"]
    assert table.loc["CHEAP", "breakeven"] == 0.0
    assert table.loc["CHEAP", "gap_vs_best"] == 0.0
    assert table.loc["COSTLY", "gap_vs_best"] < 0
    assert table.loc["COSTLY", "breakeven"] == pytest.approx(1.05 * 0.999 / 0.996 - 1.05, abs=1e-8)
    assert set(results) == {"CHEAP", "COSTLY"}
