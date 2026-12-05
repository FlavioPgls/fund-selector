"""Forward-looking, deterministic simulator of the impact of costs over time.

The simulator compares instruments **at the same assumed gross return**. It is not a
backtest: historical ETF/fund prices are already net of the TER, so applying the TER
to historical returns would count it twice. Taxes are not modelled.

Mechanics (monthly steps, ``N = 12 * years``):

* Month 0: the initial amount is invested after the purchase costs.
* Every month: the position grows at ``g_m = (1 + g) ** (1/12) - 1``; the TER is
  withdrawn pro rata, ``1 - (1 - TER) ** (1/12)`` of the assets; then the monthly
  contribution (if any) is invested after the purchase costs (ordinary annuity).
* Purchase costs on each investment: subscription fee (% of the amount), fixed trading
  fee (EUR per transaction) and half of the bid-ask spread.
* At the horizon the position is sold: redemption fee (%), half spread, fixed fee.

With every cost at zero the final value equals the closed-form compound formula
``C (1+g)^Y + PMT ((1+g_m)^N - 1) / g_m``; with the TER only (no contributions) it
equals ``C ((1+g)(1-TER))^Y``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd
from scipy.optimize import brentq


@dataclass(frozen=True)
class CostParams:
    """Inputs of one simulation. Percentages are decimal fractions (0.002 = 0.2%)."""

    initial: float
    monthly: float
    years: int
    gross_return: float
    ter: float = 0.0
    entry_fee: float = 0.0
    exit_fee: float = 0.0
    trade_fee: float = 0.0
    spread_bps: float = 0.0

    @property
    def half_spread(self) -> float:
        return self.spread_bps / 10_000.0 / 2.0


@dataclass(frozen=True)
class SimulationResult:
    path: pd.DataFrame
    final_net: float
    final_gross: float
    contributed: float
    costs_paid: float

    @property
    def cost_impact(self) -> float:
        """Gross minus net final value: costs paid plus the growth they would have earned."""
        return self.final_gross - self.final_net

    @property
    def cost_impact_pct(self) -> float:
        """Cost impact as a share of the gross final value."""
        return self.cost_impact / self.final_gross if self.final_gross else float("nan")


def _buy(amount: float, params: CostParams) -> tuple[float, float]:
    """Return (amount actually invested, costs paid) for a purchase of ``amount`` EUR."""
    if amount <= 0:
        return 0.0, 0.0
    entry = amount * params.entry_fee
    after_entry = amount - entry
    trade = min(params.trade_fee, after_entry)
    after_trade = after_entry - trade
    spread = after_trade * params.half_spread
    invested = after_trade - spread
    return invested, amount - invested


def _sell(value: float, params: CostParams) -> tuple[float, float]:
    """Return (net proceeds, costs paid) for the sale of a position worth ``value``."""
    if value <= 0:
        return 0.0, 0.0
    exit_fee = value * params.exit_fee
    after_exit = value - exit_fee
    spread = after_exit * params.half_spread
    after_spread = after_exit - spread
    trade = min(params.trade_fee, after_spread)
    proceeds = after_spread - trade
    return proceeds, value - proceeds


def simulate(params: CostParams) -> SimulationResult:
    """Run the monthly simulation and return the path and the final figures."""
    if params.years < 1:
        raise ValueError("L'orizzonte deve essere di almeno 1 anno.")
    months = 12 * int(params.years)
    g_m = (1.0 + params.gross_return) ** (1.0 / 12.0) - 1.0
    ter_m = 1.0 - (1.0 - params.ter) ** (1.0 / 12.0)

    net, paid = _buy(params.initial, params)
    gross = params.initial
    contributed = params.initial
    rows = [(0, contributed, gross, net, paid)]
    for month in range(1, months + 1):
        gross *= 1.0 + g_m
        net *= 1.0 + g_m
        ter_cost = net * ter_m
        net -= ter_cost
        paid += ter_cost
        if params.monthly > 0:
            invested, cost = _buy(params.monthly, params)
            net += invested
            paid += cost
            gross += params.monthly
            contributed += params.monthly
        rows.append((month, contributed, gross, net, paid))

    proceeds, sell_cost = _sell(net, params)
    paid += sell_cost
    path = pd.DataFrame(
        rows, columns=["month", "contributed", "value_gross", "value_net", "costs_paid"]
    )
    path["years"] = path["month"] / 12.0
    path.loc[path.index[-1], ["value_net", "costs_paid"]] = [proceeds, paid]
    path["cost_impact"] = path["value_gross"] - path["value_net"]
    return SimulationResult(
        path=path,
        final_net=proceeds,
        final_gross=gross,
        contributed=contributed,
        costs_paid=paid,
    )


def closed_form_value(initial: float, monthly: float, years: int, gross_return: float) -> float:
    """Final value without costs (compound interest, end-of-month contributions)."""
    months = 12 * years
    g_m = (1.0 + gross_return) ** (1.0 / 12.0) - 1.0
    growth = (1.0 + g_m) ** months
    annuity = monthly * months if g_m == 0 else monthly * (growth - 1.0) / g_m
    return initial * growth + annuity


def breakeven_extra_return(cheaper: CostParams, costlier: CostParams) -> float:
    """Extra gross annual return the costlier instrument needs to match the cheaper one.

    Solves ``final_net(costlier, g + d) = final_net(cheaper, g)`` for ``d``.
    """
    target = simulate(cheaper).final_net

    def gap(extra: float) -> float:
        bumped = replace(costlier, gross_return=costlier.gross_return + extra)
        return simulate(bumped).final_net - target

    if abs(gap(0.0)) < 1e-9:
        return 0.0
    return float(brentq(gap, -0.5, 0.5, xtol=1e-10))


def compare(
    params_by_label: dict[str, CostParams],
) -> tuple[pd.DataFrame, dict[str, SimulationResult]]:
    """Simulate every instrument; summary table sorted by final net value (best first).

    ``breakeven`` is the extra gross annual return each instrument would need to match
    the one with the highest final value (0 for that instrument).
    """
    results = {label: simulate(p) for label, p in params_by_label.items()}
    best = max(results, key=lambda k: (results[k].final_net, k))
    rows = {}
    for label, res in results.items():
        params = params_by_label[label]
        rows[label] = {
            "ter": params.ter,
            "contributed": res.contributed,
            "final_gross": res.final_gross,
            "final_net": res.final_net,
            "costs_paid": res.costs_paid,
            "cost_impact": res.cost_impact,
            "cost_impact_pct": res.cost_impact_pct,
            "gap_vs_best": res.final_net - results[best].final_net,
            "breakeven": 0.0
            if label == best
            else breakeven_extra_return(params_by_label[best], params),
        }
    table = pd.DataFrame.from_dict(rows, orient="index").sort_values("final_net", ascending=False)
    return table, results
