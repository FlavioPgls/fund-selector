"""Download real market data for the curated universe and refresh the local cache.

The curated set is the instrument universe, the official indices offered as benchmark
and the exchange rates used to convert foreign-currency series into euro
(``config.curated_tickers()``). The scheduled GitHub Actions workflow
``.github/workflows/refresh-data.yml`` runs this script every week.

Usage::

    python scripts/refresh_data.py              # all curated tickers
    python scripts/refresh_data.py SWDA.MI      # selected tickers only
    python scripts/refresh_data.py --synthetic  # offline: write SYNTHETIC data (labelled)

For every ticker the script checks that at least three years of usable history are
available (after the ``reliable_from`` truncation documented in DECISIONS.md D-04)
and prints the validation issues found. Existing cache files are only replaced by
successful downloads.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fundselector import config
from fundselector.data import (
    DataError,
    clean_series,
    download_yahoo,
    history_years,
    save_to_cache,
    write_synthetic_cache,
)


def refresh(tickers: list[str], pause: float = 0.5) -> int:
    """Download and cache every ticker; return the number of failures."""
    failures = 0
    for ticker in tickers:
        inst = config.get_instrument(ticker)
        try:
            series, meta = download_yahoo(ticker)
        except DataError as exc:
            failures += 1
            print(f"  ✗ {ticker:10s} {exc}")
            continue
        cleaned, report = clean_series(series, ticker, inst.reliable_from if inst else None)
        years = history_years(cleaned)
        status = "✓" if years >= config.MIN_HISTORY_YEARS else "!"
        save_to_cache(series, meta)
        income = ""
        if meta.distributions_12m:
            income = (
                f"  distribuzioni 12m: {meta.distributions_12m} ({meta.distribution_yield:.2%})"
            )
        print(
            f"  {status} {ticker:10s} {len(series):5d} righe  "
            f"{series.index.min():%d/%m/%Y} → {series.index.max():%d/%m/%Y}  "
            f"storia utilizzabile {years:4.1f} anni  [{meta.currency}] {meta.name}{income}"
        )
        if years < config.MIN_HISTORY_YEARS:
            print(f"      storia inferiore a {config.MIN_HISTORY_YEARS:.0f} anni: verificare.")
        for message in report.messages():
            print(f"      nota: {message}")
        time.sleep(pause)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "tickers", nargs="*", help="Ticker da aggiornare (default: tutto l'universo)"
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Scrive dati SINTETICI etichettati come tali (solo sviluppo offline).",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    tickers = args.tickers or config.curated_tickers()
    if args.synthetic:
        write_synthetic_cache(tickers)
        print(
            f"ATTENZIONE: scritti {len(tickers)} ticker con {config.SYNTHETIC_LABEL}. "
            "L'app mostrerà un banner di avviso. Esegui di nuovo lo script senza --synthetic "
            "per scaricare i dati reali prima di pubblicare."
        )
        return 0

    print(f"Aggiornamento di {len(tickers)} ticker da Yahoo Finance → {config.cache_dir()}")
    failures = refresh(tickers)
    if failures:
        print(f"\n{failures} ticker non aggiornati: la cache precedente (se presente) è invariata.")
        return 1
    print("\nAggiornamento completato.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
