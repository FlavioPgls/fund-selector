"""Forward-looking, deterministic simulator of the impact of costs over time.

The simulator compares instruments **at the same assumed gross return**. It is not a
backtest: historical ETF/fund prices are already net of the TER, so applying the TER
to historical returns would count it twice. Italian taxation is optional (``TaxParams``).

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

Italian taxation (individual investor, *regime amministrato*), when ``params.tax`` is set:

* Effective rate ``t = 26% * (1 - w) + 12.5% * w``, where ``w`` is the share of assets in
  government bonds of white-list states (art. 3 D.L. 66/2014): it applies to distributions
  and to the final capital gain.
* Distributions (``params.distribution_yield`` = ``d``, part of the gross return ``g``):
  every month ``d/12`` of the position is paid out, taxed at ``t`` and the net amount is
  reinvested paying half of the spread (no fixed fee); the reinvested amount is added to
  the tax cost basis. Without taxation the distribution is reinvested in full (spread only).
* Stamp duty (imposta di bollo, 0.20% a year on the market value): accrued monthly,
  ``0.20%/12`` of the position, and modelled as a proportional withdrawal from the
  position (in practice it is debited on the cash account); the cost basis shrinks in
  the same proportion and the tiny gain implicitly realised is not taxed.
* At the horizon: tax ``t * max(proceeds - basis, 0)`` on the gain, where the basis is the
  amount spent on purchases (fees included) plus the reinvested net distributions.
  Losses are not offset against other income (for ETF units gains are *redditi di
  capitale*, losses *redditi diversi*).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import pandas as pd
from scipy.optimize import brentq

CAPITAL_GAIN_RATE = 0.26
WHITELIST_RATE = 0.125
STAMP_DUTY_RATE = 0.002


@dataclass(frozen=True)
class TaxParams:
    """Italian taxation of an individual investor (regime amministrato). Decimal fractions."""

    whitelist_share: float = 0.0
    capital_gain_rate: float = CAPITAL_GAIN_RATE
    whitelist_rate: float = WHITELIST_RATE
    stamp_duty: float = STAMP_DUTY_RATE

    @property
    def effective_rate(self) -> float:
        """Rate on distributions and gains, reduced for the white-list government bond share."""
        w = min(max(self.whitelist_share, 0.0), 1.0)
        return self.capital_gain_rate * (1.0 - w) + self.whitelist_rate * w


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
    distribution_yield: float = 0.0
    tax: TaxParams | None = None

    @property
    def half_spread(self) -> float:
        return self.spread_bps / 10_000.0 / 2.0


@dataclass(frozen=True)
class SimulationResult:
    """Final figures of one simulation.

    ``final_gross``: no costs and no taxes; ``final_pre_tax``: after costs, before taxes;
    ``final_net``: after costs and (when modelled) taxes.
    """

    path: pd.DataFrame
    final_net: float
    final_gross: float
    contributed: float
    costs_paid: float
    final_pre_tax: float
    taxes_paid: float = 0.0

    @property
    def cost_impact(self) -> float:
        """Gross minus pre-tax final value: costs paid plus the growth they would have earned."""
        return self.final_gross - self.final_pre_tax

    @property
    def cost_impact_pct(self) -> float:
        """Cost impact as a share of the gross final value."""
        return self.cost_impact / self.final_gross if self.final_gross else float("nan")

    @property
    def tax_impact(self) -> float:
        """Pre-tax minus after-tax final value (0 when taxes are not modelled)."""
        return self.final_pre_tax - self.final_net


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
    tax = params.tax
    rate = tax.effective_rate if tax else 0.0
    dist_m = max(params.distribution_yield, 0.0) / 12.0
    stamp_m = max(tax.stamp_duty, 0.0) / 12.0 if tax else 0.0

    net, paid = _buy(params.initial, params)
    gross = params.initial
    contributed = params.initial
    basis = params.initial if net > 0 else 0.0
    taxes = 0.0
    rows = [(0, contributed, gross, net, paid, taxes)]
    for month in range(1, months + 1):
        gross *= 1.0 + g_m
        net *= 1.0 + g_m
        ter_cost = net * ter_m
        net -= ter_cost
        paid += ter_cost
        if dist_m > 0:
            distribution = net * dist_m
            withholding = distribution * rate
            reinvested = distribution - withholding
            spread = reinvested * params.half_spread
            net += -distribution + reinvested - spread
            paid += spread
            taxes += withholding
            basis += reinvested
        if tax is not None:
            stamp = net * stamp_m
            net -= stamp
            taxes += stamp
            basis *= 1.0 - stamp_m  # the units used to pay carry their share of the basis
        if params.monthly > 0:
            invested, cost = _buy(params.monthly, params)
            net += invested
            paid += cost
            gross += params.monthly
            contributed += params.monthly
            basis += params.monthly
        rows.append((month, contributed, gross, net, paid, taxes))

    proceeds, sell_cost = _sell(net, params)
    paid += sell_cost
    if tax is not None:
        gain_tax = rate * max(proceeds - basis, 0.0)
        proceeds -= gain_tax
        taxes += gain_tax
    path = pd.DataFrame(
        rows,
        columns=["month", "contributed", "value_gross", "value_net", "costs_paid", "taxes_paid"],
    )
    path["years"] = path["month"] / 12.0
    path.loc[path.index[-1], ["value_net", "costs_paid", "taxes_paid"]] = [proceeds, paid, taxes]
    path["cost_impact"] = path["value_gross"] - path["value_net"]
    pre_tax = proceeds if tax is None else simulate(replace(params, tax=None)).final_net
    return SimulationResult(
        path=path,
        final_net=proceeds,
        final_gross=gross,
        contributed=contributed,
        costs_paid=paid,
        final_pre_tax=pre_tax,
        taxes_paid=taxes,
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

    ``final_net`` is after taxes when they are modelled. ``breakeven`` is the extra gross
    annual return each instrument would need to match the one with the highest final
    value (0 for that instrument).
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
            "final_pre_tax": res.final_pre_tax,
            "taxes_paid": res.taxes_paid,
            "tax_impact": res.tax_impact,
            "gap_vs_best": res.final_net - results[best].final_net,
            "breakeven": 0.0
            if label == best
            else breakeven_extra_return(params_by_label[best], params),
        }
    table = pd.DataFrame.from_dict(rows, orient="index").sort_values("final_net", ascending=False)
    return table, results
