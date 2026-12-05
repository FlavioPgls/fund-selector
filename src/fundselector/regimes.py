"""Behaviour of the instruments in rising and falling markets (benchmark regimes)."""

from __future__ import annotations

import pandas as pd


def regime_summary(monthly: pd.DataFrame, benchmark: str, labels: list[str]) -> pd.DataFrame:
    """Average monthly return and average gap versus the benchmark in up and down months."""
    up = monthly[benchmark] > 0
    down = monthly[benchmark] < 0
    rows = {}
    for label in labels:
        gap = monthly[label] - monthly[benchmark]
        rows[label] = {
            "Mesi di rialzo": float(up.sum()),
            "Media nei rialzi": float(monthly.loc[up, label].mean()) if up.any() else float("nan"),
            "Scarto medio nei rialzi": float(gap[up].mean()) if up.any() else float("nan"),
            "Mesi di ribasso": float(down.sum()),
            "Media nei ribassi": float(monthly.loc[down, label].mean())
            if down.any()
            else float("nan"),
            "Scarto medio nei ribassi": float(gap[down].mean()) if down.any() else float("nan"),
        }
    return pd.DataFrame.from_dict(rows, orient="index")


def worst_benchmark_months(
    monthly: pd.DataFrame, benchmark: str, labels: list[str], n: int = 5
) -> pd.DataFrame:
    """The ``n`` worst benchmark months and the return of each instrument in those months."""
    worst_idx = monthly[benchmark].nsmallest(n).index
    columns = [benchmark] + [label for label in labels if label != benchmark]
    return monthly.loc[worst_idx, columns]
