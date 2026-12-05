"""Shared fixtures. Tests never touch the network: they use SYNTHETIC series only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest

from fundselector import config
from fundselector.data import write_synthetic_cache

SYNTHETIC_TICKERS = ["SWDA.MI", "XDWD.MI", "SWRD.MI", "VWCE.MI", "ACWI.MI", "VWRL.MI"]


@pytest.fixture
def synthetic_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point the cache to a temporary folder filled with synthetic (labelled) series."""
    monkeypatch.setenv("FUNDSELECTOR_CACHE_DIR", str(tmp_path))
    write_synthetic_cache(SYNTHETIC_TICKERS, root=tmp_path)
    yield tmp_path


def daily_index(n: int, start: str = "2024-01-01") -> pd.DatetimeIndex:
    """Consecutive calendar days (used where hand calculations need simple dates)."""
    return pd.date_range(start, periods=n, freq="D")


@pytest.fixture
def universe_sanity() -> None:
    """Fail early if the configured universe is inconsistent."""
    assert len({i.ticker for i in config.UNIVERSE}) == len(config.UNIVERSE)
