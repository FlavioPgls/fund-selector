"""Market data: download, file cache, validation, user CSV import and alignment.

Design notes
------------
* Prices are *adjusted* closes (dividends reinvested), i.e. total-return series
  (DECISIONS D-05). They are already net of the instrument's TER.
* Each series is cached in ``data/cache/<ticker>.csv``; ``manifest.json`` records when
  and from which source it was obtained (``yahoo`` / ``synthetic``).
* Every user-facing error is raised as :class:`DataError` with an Italian message;
  the UI shows the message and never a traceback.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from fundselector import config
from fundselector.formatting import fmt_date, fmt_pct

logger = logging.getLogger(__name__)

MANIFEST_NAME = "manifest.json"


class DataError(Exception):
    """Error with a message that can be shown to the end user (in Italian)."""


class CsvImportError(DataError):
    """The uploaded CSV cannot be turned into a valid NAV series."""


# ---------------------------------------------------------------------------
# Metadata and validation report
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SeriesMeta:
    """Provenance of a price series."""

    ticker: str
    name: str
    currency: str
    source: str
    updated_at: str  # ISO timestamp of the download / generation
    # Trailing 12-month cash distributions / last close (None when not measurable)
    distribution_yield: float | None = None
    distributions_12m: int = 0
    # Profile from Yahoo Finance, read only for tickers added by the user (unverified)
    issuer: str = ""
    ter: float | None = None  # decimal fraction (0.0035 = 0.35%)
    exchange: str = ""  # Yahoo exchange code, e.g. MIL, GER, NGM
    quote_type: str = ""  # Yahoo instrument type, e.g. ETF, EQUITY, CRYPTOCURRENCY

    @property
    def updated_date(self) -> date:
        return datetime.fromisoformat(self.updated_at).date()

    @property
    def us_listed_fund(self) -> bool:
        """A fund (or unknown type) listed on a US exchange: generally no PRIIPs KID."""
        return self.quote_type in ("", *config.FUND_QUOTE_TYPES) and config.is_us_listed(
            self.ticker, self.exchange, self.currency
        )


@dataclass
class ValidationReport:
    """Outcome of :func:`clean_series`: what was found and what was done."""

    label: str
    n_raw: int = 0
    n_clean: int = 0
    dropped_missing: int = 0
    dropped_nonpositive: int = 0
    duplicates: int = 0
    was_unsorted: bool = False
    truncated_before: date | None = None
    anomalies: list[tuple[pd.Timestamp, float]] = field(default_factory=list)
    gaps: list[tuple[pd.Timestamp, int]] = field(default_factory=list)

    def messages(self) -> list[str]:
        """Italian, user-facing description of every issue found."""
        out: list[str] = []
        if self.truncated_before is not None:
            out.append(
                f"{self.label}: dati anteriori al {fmt_date(self.truncated_before)} esclusi "
                "per errori noti nella fonte (vedi Metodologia)."
            )
        if self.dropped_missing:
            out.append(f"{self.label}: {self.dropped_missing} valori mancanti eliminati.")
        if self.dropped_nonpositive:
            out.append(
                f"{self.label}: {self.dropped_nonpositive} prezzi nulli o negativi eliminati."
            )
        if self.duplicates:
            out.append(f"{self.label}: {self.duplicates} date duplicate (tenuto l'ultimo valore).")
        if self.was_unsorted:
            out.append(f"{self.label}: date non in ordine cronologico, riordinate.")
        if self.anomalies:
            sample = ", ".join(
                f"{fmt_date(d)} ({fmt_pct(r, 1, sign=True)})" for d, r in self.anomalies[:3]
            )
            more = f" e altre {len(self.anomalies) - 3}" if len(self.anomalies) > 3 else ""
            out.append(
                f"{self.label}: {len(self.anomalies)} variazioni giornaliere superiori al "
                f"{fmt_pct(config.ANOMALY_THRESHOLD, 0)} ({sample}{more}). Verifica la qualità "
                "dei dati o restringi il periodo di analisi."
            )
        if self.gaps:
            worst = max(self.gaps, key=lambda g: g[1])
            out.append(
                f"{self.label}: {len(self.gaps)} interruzioni della serie superiori a "
                f"{config.MAX_GAP_DAYS} giorni (la più lunga: {worst[1]} giorni fino al "
                f"{fmt_date(worst[0])})."
            )
        return out


def _to_naive_daily_index(index: pd.Index) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return idx.normalize()


def median_spacing_days(index: pd.DatetimeIndex) -> float:
    """Median number of calendar days between consecutive observations."""
    if len(index) < 2:
        return float("nan")
    return float(np.median(np.diff(index.values).astype("timedelta64[D]").astype(float)))


def clean_series(
    series: pd.Series,
    label: str,
    reliable_from: date | None = None,
    anomaly_threshold: float = config.ANOMALY_THRESHOLD,
    max_gap_days: int = config.MAX_GAP_DAYS,
) -> tuple[pd.Series, ValidationReport]:
    """Validate and clean a price series.

    Removes missing and non-positive values, sorts dates, removes duplicate dates
    (keeping the last value) and optionally truncates the series before
    ``reliable_from``. Flags (without changing) daily moves above ``anomaly_threshold``
    and holes longer than ``max_gap_days`` (relative to the series' own frequency).
    """
    report = ValidationReport(label=label, n_raw=len(series))
    s = pd.Series(series, dtype="float64").copy()
    s.index = _to_naive_daily_index(s.index)

    if not s.index.is_monotonic_increasing:
        report.was_unsorted = True
        s = s.sort_index(kind="mergesort")
    dup_mask = s.index.duplicated(keep="last")
    report.duplicates = int(dup_mask.sum())
    s = s[~dup_mask]

    missing = s.isna() | ~np.isfinite(s.to_numpy())
    report.dropped_missing = int(missing.sum())
    s = s[~missing]
    nonpositive = s <= 0
    report.dropped_nonpositive = int(nonpositive.sum())
    s = s[~nonpositive]

    if reliable_from is not None and len(s) and s.index[0] < pd.Timestamp(reliable_from):
        report.truncated_before = reliable_from
        s = s[s.index >= pd.Timestamp(reliable_from)]

    if len(s) > 1:
        returns = s.pct_change().dropna()
        big = returns[returns.abs() > anomaly_threshold]
        report.anomalies = [(pd.Timestamp(d), float(r)) for d, r in big.items()]
        spacing = median_spacing_days(pd.DatetimeIndex(s.index))
        threshold = max(float(max_gap_days), 3.0 * spacing)
        deltas = pd.Series(s.index[1:] - s.index[:-1], index=s.index[1:]).dt.days
        report.gaps = [(pd.Timestamp(d), int(v)) for d, v in deltas[deltas > threshold].items()]

    s.name = label
    report.n_clean = len(s)
    return s, report


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def _safe_name(ticker: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", ticker)


def cache_path(ticker: str, custom: bool = False, root: Path | None = None) -> Path:
    """Path of the cache file of a ticker (custom tickers live in ``custom/``)."""
    base = root or config.cache_dir()
    if custom:
        base = base / "custom"
    return base / f"{_safe_name(ticker)}.csv"


def read_manifest(root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Read ``manifest.json`` (empty dict if missing or unreadable)."""
    path = (root or config.cache_dir()) / MANIFEST_NAME
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("Manifest unreadable: %s", path)
        return {}
    return data if isinstance(data, dict) else {}


def _write_manifest(manifest: dict[str, dict[str, Any]], root: Path | None = None) -> None:
    base = root or config.cache_dir()
    base.mkdir(parents=True, exist_ok=True)
    (base / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )


def save_to_cache(
    series: pd.Series, meta: SeriesMeta, custom: bool = False, root: Path | None = None
) -> Path:
    """Write a series to its CSV cache file and update the manifest."""
    path = cache_path(meta.ticker, custom=custom, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame({"date": series.index.strftime("%Y-%m-%d"), "adj_close": series.values})
    frame.to_csv(path, index=False, float_format="%.6f")
    manifest = read_manifest(root)
    manifest[meta.ticker] = {
        "name": meta.name,
        "currency": meta.currency,
        "source": meta.source,
        "updated_at": meta.updated_at,
        "custom": custom,
        "first_date": series.index.min().strftime("%Y-%m-%d"),
        "last_date": series.index.max().strftime("%Y-%m-%d"),
        "observations": len(series),
        "distribution_yield_12m": meta.distribution_yield,
        "distributions_12m": meta.distributions_12m,
        "issuer": meta.issuer,
        "ter": meta.ter,
        "exchange": meta.exchange,
        "quote_type": meta.quote_type,
    }
    _write_manifest(manifest, root)
    return path


def _optional_float(value: Any) -> float | None:
    return float(value) if value is not None else None


def _meta_from_entry(ticker: str, entry: dict[str, Any]) -> SeriesMeta:
    return SeriesMeta(
        ticker=ticker,
        name=str(entry.get("name", ticker)),
        currency=str(entry.get("currency", "")),
        source=str(entry.get("source", config.SOURCE_YAHOO)),
        updated_at=str(entry.get("updated_at", "1970-01-01T00:00:00")),
        distribution_yield=_optional_float(entry.get("distribution_yield_12m")),
        distributions_12m=int(entry.get("distributions_12m") or 0),
        issuer=str(entry.get("issuer") or ""),
        ter=_optional_float(entry.get("ter")),
        exchange=str(entry.get("exchange") or ""),
        quote_type=str(entry.get("quote_type") or ""),
    )


def cached_meta(ticker: str, root: Path | None = None) -> SeriesMeta | None:
    """Metadata of a cached series from the manifest (the prices are not read)."""
    entry = read_manifest(root).get(ticker)
    return _meta_from_entry(ticker, entry) if entry is not None else None


def load_from_cache(ticker: str, root: Path | None = None) -> tuple[pd.Series, SeriesMeta] | None:
    """Load a cached series and its metadata, or ``None`` if not cached."""
    manifest = read_manifest(root)
    entry = manifest.get(ticker)
    if entry is None:
        return None
    path = cache_path(ticker, custom=bool(entry.get("custom")), root=root)
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    series = pd.Series(
        frame["adj_close"].to_numpy(dtype=float), index=pd.DatetimeIndex(frame["date"])
    )
    series.name = ticker
    return series, _meta_from_entry(ticker, entry)


def cache_status(tickers: list[str] | None = None, root: Path | None = None) -> dict[str, Any]:
    """Summary of the cache: last update, sources in use, latest quote date."""
    manifest = read_manifest(root)
    entries = {t: e for t, e in manifest.items() if tickers is None or t in tickers}
    if not entries:
        return {"updated_at": None, "last_date": None, "sources": set(), "count": 0}
    return {
        "updated_at": max(datetime.fromisoformat(e["updated_at"]) for e in entries.values()),
        "last_date": max(pd.Timestamp(e["last_date"]) for e in entries.values()),
        "sources": {e.get("source", config.SOURCE_YAHOO) for e in entries.values()},
        "count": len(entries),
    }


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def trailing_distribution_yield(
    dividends: pd.Series, last_close: float, last_date: pd.Timestamp
) -> tuple[float | None, int]:
    """Cash distributions paid in the 365 days up to ``last_date`` divided by the last close.

    Returns ``(yield, number of payments)``; the yield is ``None`` when the price is not
    positive. Yahoo reports distributions per share in the quotation currency, the same
    unit as the (unadjusted) last close.
    """
    paid = dividends[(dividends > 0) & (dividends.index > last_date - pd.Timedelta(days=365))]
    paid = paid[paid.index <= last_date]
    if not np.isfinite(last_close) or last_close <= 0:
        return None, len(paid)
    return float(paid.sum() / last_close), len(paid)


def fund_profile(info: dict[str, Any]) -> tuple[str, float | None]:
    """Issuer and TER from Yahoo's ``Ticker.info`` (unverified, used for custom tickers).

    Yahoo reports ``netExpenseRatio`` in percent (0.35 = 0.35%); values outside 0–5% are
    treated as unreliable and discarded.
    """
    issuer = str(info.get("fundFamily") or "").strip()
    ter: float | None = None
    raw = info.get("netExpenseRatio")
    numeric = isinstance(raw, (int, float)) and not isinstance(raw, bool)
    if numeric and np.isfinite(raw) and 0 < float(raw) <= 5:
        ter = round(float(raw) / 100.0, 6)  # avoid 0.0034999… in tables and manifest
    return issuer, ter


def download_yahoo(
    ticker: str, timeout: int = 20, profile: bool = False
) -> tuple[pd.Series, SeriesMeta]:
    """Download the full adjusted-close history of a Yahoo Finance symbol.

    With ``profile`` the issuer and the TER are also read from Yahoo (one more request,
    used only for tickers added by the user). Raises :class:`DataError` with an Italian
    message if the symbol does not exist, returns no data, or the network is unavailable.
    """
    import yfinance as yf  # imported lazily: tests and cached runs never touch the network

    symbol = ticker.strip().upper()
    if not symbol or not re.fullmatch(r"[A-Z0-9^=._-]{1,20}", symbol):
        raise DataError(
            f"«{ticker}» non è un simbolo valido. Usa il formato di Yahoo Finance, "
            "ad esempio SWDA.MI per un ETF quotato su Borsa Italiana."
        )
    try:
        handle = yf.Ticker(symbol)
        history = handle.history(period="max", auto_adjust=True, timeout=timeout)
    except Exception as exc:  # network errors, rate limits, parsing errors
        logger.exception("Download failed for %s", symbol)
        raise DataError(
            f"Impossibile scaricare i dati di «{symbol}» da Yahoo Finance in questo momento "
            "(rete non disponibile o servizio temporaneamente limitato). Riprova più tardi."
        ) from exc
    if history is None or history.empty or "Close" not in history:
        raise DataError(
            f"Il simbolo «{symbol}» non restituisce dati su Yahoo Finance. Verifica che esista "
            "(per Borsa Italiana aggiungi il suffisso .MI, es. SWDA.MI)."
        )
    metadata: dict[str, Any] = {}
    try:  # names and currency are optional: missing metadata must not hide valid prices
        metadata = dict(getattr(handle, "history_metadata", None) or {})
    except Exception:
        logger.warning("No metadata for %s", symbol)
    series = history["Close"].astype(float)
    series.index = _to_naive_daily_index(series.index)
    series = series[np.isfinite(series.to_numpy())]
    series = series[~series.index.duplicated(keep="last")].sort_index()
    if len(series) < 2:
        raise DataError(f"Il simbolo «{symbol}» ha meno di due quotazioni disponibili.")
    series.name = symbol
    yield_12m: float | None = None
    payments = 0
    if "Dividends" in history:
        dividends = history["Dividends"].astype(float).fillna(0.0)
        dividends.index = _to_naive_daily_index(dividends.index)
        yield_12m, payments = trailing_distribution_yield(
            dividends, float(series.iloc[-1]), pd.Timestamp(series.index[-1])
        )
    issuer, ter = "", None
    if profile:
        try:  # optional: a missing profile must not hide valid prices
            issuer, ter = fund_profile(dict(handle.info or {}))
        except Exception:
            logger.warning("No profile for %s", symbol)
    meta = SeriesMeta(
        ticker=symbol,
        name=str(metadata.get("longName") or metadata.get("shortName") or symbol),
        currency=str(metadata.get("currency") or ""),
        source=config.SOURCE_YAHOO,
        updated_at=datetime.now().replace(microsecond=0).isoformat(),
        distribution_yield=yield_12m,
        distributions_12m=payments,
        issuer=issuer,
        ter=ter,
        exchange=str(metadata.get("exchangeName") or ""),
        quote_type=str(metadata.get("instrumentType") or ""),
    )
    logger.info("Downloaded %s: %d rows (%s)", symbol, len(series), meta.currency)
    return series, meta


def get_series(
    ticker: str, refresh: bool = False, custom: bool = False, root: Path | None = None
) -> tuple[pd.Series, SeriesMeta]:
    """Return a series from the cache, downloading it if missing or if ``refresh``."""
    if not refresh:
        cached = load_from_cache(ticker, root)
        if cached is not None:
            return cached
    series, meta = download_yahoo(ticker, profile=custom)
    save_to_cache(series, meta, custom=custom, root=root)
    return series, meta


def convert_to_eur(series: pd.Series, fx: pd.Series) -> pd.Series:
    """Convert a series quoted in a foreign currency into euro.

    ``fx`` is the Yahoo ``EURxxx=X`` series, i.e. units of the foreign currency per 1 EUR,
    so the value in euro is ``value / rate``. On each date the last rate available on or
    before that date is used; dates preceding the first rate are dropped.
    """
    rates = pd.Series(fx, dtype="float64").sort_index()
    rates = rates[~rates.index.duplicated(keep="last")]
    rates = rates[np.isfinite(rates.to_numpy()) & (rates.to_numpy() > 0)]
    on_dates = rates.reindex(rates.index.union(series.index)).ffill().reindex(series.index)
    converted = (series / on_dates).dropna()
    converted.name = series.name
    return converted


def fx_series(currency: str, root: Path | None = None) -> tuple[pd.Series, SeriesMeta] | None:
    """Exchange-rate series (units of ``currency`` per EUR) or ``None`` if not supported."""
    symbol = config.FX_TICKERS.get(config.normalise_currency(currency))
    if symbol is None:
        return None
    return get_series(symbol, root=root)


def history_years(series: pd.Series) -> float:
    """Length of a series in years (calendar days / 365.25)."""
    if len(series) < 2:
        return 0.0
    return (series.index.max() - series.index.min()).days / 365.25


# ---------------------------------------------------------------------------
# User CSV import
# ---------------------------------------------------------------------------
_DATE_FORMATS: tuple[str, ...] = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d")
_VALUE_HEADERS = ("nav", "valore", "quota", "prezzo", "price", "close", "value")


def _decode(content: bytes | str) -> str:
    if isinstance(content, str):
        return content
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CsvImportError("Il file non è un file di testo leggibile (codifica non riconosciuta).")


def _detect_separator(lines: list[str]) -> str:
    sample = lines[: min(len(lines), 20)]
    if any(";" in line for line in sample):
        return ";"
    if any("\t" in line for line in sample):
        return "\t"
    return ","


def parse_number(text: str) -> float:
    """Parse ``'1.234,56'``, ``'1234.56'``, ``'1234,56'`` or ``'10,5 €'`` into a float.

    Returns NaN for empty cells; raises ``ValueError`` for anything else unparsable.
    """
    cleaned = text.strip().replace("€", "").replace(" ", "").replace(" ", "").replace("'", "")
    if cleaned in {"", "-", "n.d.", "nd", "NA", "N/A", "null", "NaN", "nan"}:
        return float("nan")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):  # 1.234,56 (Italian)
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:  # 1,234.56 (English)
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        if cleaned.count(",") > 1:
            raise ValueError(text)
        cleaned = cleaned.replace(",", ".")
    return float(cleaned)


def _parse_dates(values: list[str]) -> pd.DatetimeIndex:
    non_empty = [v.strip() for v in values]
    for fmt in _DATE_FORMATS:
        try:
            parsed = [datetime.strptime(v, fmt) for v in non_empty]
        except ValueError:
            continue
        return pd.DatetimeIndex(parsed)
    examples = ", ".join(f"«{v}»" for v in non_empty[:3])
    raise CsvImportError(
        f"Formato delle date non riconosciuto (esempi: {examples}). Usa gg/mm/aaaa "
        "(es. 31/12/2024) oppure aaaa-mm-gg (es. 2024-12-31), uguale per tutte le righe."
    )


def csv_declares_synthetic(content: bytes | str) -> bool:
    """True when a CSV declares itself as synthetic (like ``data/sample/esempio_fondo.csv``)."""
    return "DATI SINTETICI" in _decode(content).upper()


def parse_nav_csv(content: bytes | str, label: str = "Fondo CSV") -> tuple[pd.Series, list[str]]:
    """Parse a user CSV with a date column and a NAV column.

    Accepts ``,``, ``;`` or tab separators, decimal comma or point, dates in
    ``gg/mm/aaaa`` or ISO format, comment lines starting with ``#`` and an optional
    header row. Returns the cleaned series and a list of Italian warnings.
    Raises :class:`CsvImportError` with an explanation when the file is unusable.
    """
    text = _decode(content)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise CsvImportError(
            "Il file è vuoto: servono almeno una colonna data e una colonna valore quota."
        )

    sep = _detect_separator(lines)
    rows = [
        [cell.strip() for cell in row]
        for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=sep)
    ]
    rows = [r for r in rows if any(r)]
    if any(len(r) < 2 for r in rows):
        raise CsvImportError(
            "Ogni riga deve contenere almeno due colonne (data e valore quota) separate da "
            "virgola o punto e virgola."
        )

    header: list[str] | None = None
    try:
        _parse_dates([rows[0][0]])
    except CsvImportError:
        header = [h.lower() for h in rows[0]]
        rows = rows[1:]
    if not rows:
        raise CsvImportError("Il file contiene solo l'intestazione, nessun dato.")

    widths = {len(r) for r in rows}
    if sep == "," and header is not None and len(header) == 2 and max(widths) > 2:
        raise CsvImportError(
            "Alcune righe hanno più colonne dell'intestazione: probabilmente i decimali usano la "
            "virgola, che è anche il separatore. Usa il punto e virgola come separatore "
            "(es. 31/12/2024;10,52) oppure il punto come decimale (31/12/2024,10.52)."
        )

    value_col = 1
    if header is not None:
        for i, name in enumerate(header[1:], start=1):
            if any(key in name for key in _VALUE_HEADERS):
                value_col = i
                break

    dates = _parse_dates([r[0] for r in rows])
    values: list[float] = []
    bad: list[str] = []
    for r in rows:
        cell = r[value_col] if value_col < len(r) else ""
        try:
            values.append(parse_number(cell))
        except ValueError:
            values.append(float("nan"))
            bad.append(cell)
    if bad:
        raise CsvImportError(
            "Valori non numerici nella colonna del valore quota (es. "
            + ", ".join(f"«{b}»" for b in bad[:3])
            + "). Usa numeri come 10,52 oppure 10.52."
        )

    raw = pd.Series(values, index=dates, dtype="float64")
    nonpositive = raw[raw <= 0]
    if len(nonpositive):
        dates_txt = ", ".join(fmt_date(d) for d in nonpositive.index[:3])
        raise CsvImportError(
            f"Trovati {len(nonpositive)} valori quota nulli o negativi (es. alle date "
            f"{dates_txt}): un valore quota deve essere positivo. Correggi il file e ricaricalo."
        )

    series, report = clean_series(raw, label)
    if len(series) < 3:
        raise CsvImportError("Servono almeno 3 valori quota validi per calcolare dei rendimenti.")
    warnings = report.messages()
    spacing = median_spacing_days(pd.DatetimeIndex(series.index))
    if spacing > 4:
        warnings.append(
            f"{label}: la serie non è giornaliera (intervallo tipico {spacing:.0f} giorni). "
            "Il confronto verrà fatto alla stessa frequenza e le metriche annualizzate "
            "useranno la frequenza effettiva."
        )
    return series, warnings


# ---------------------------------------------------------------------------
# Alignment, period and returns
# ---------------------------------------------------------------------------
def align_prices(series: dict[str, pd.Series]) -> pd.DataFrame:
    """Align series on the intersection of their dates (common trading calendar)."""
    if not series:
        return pd.DataFrame()
    frame = pd.concat(series, axis=1, join="inner").sort_index()
    return frame.dropna(how="any")


def resolve_period(
    common_start: pd.Timestamp,
    common_end: pd.Timestamp,
    choice: str,
    custom_start: date | None = None,
    custom_end: date | None = None,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Translate a period choice into concrete start/end dates within the common range."""
    end = common_end
    if choice == "Personalizzato":
        start = pd.Timestamp(custom_start) if custom_start else common_start
        end = pd.Timestamp(custom_end) if custom_end else common_end
    elif choice == "Massimo comune":
        start = common_start
    else:
        years = int(choice.split()[0])
        start = common_end - pd.DateOffset(years=years)
    start = max(start, common_start)
    end = min(end, common_end)
    if start >= end:
        raise DataError("Il periodo selezionato non contiene dati comuni a tutti gli strumenti.")
    return start, end


def infer_periods_per_year(index: pd.DatetimeIndex) -> int:
    """Observations per year implied by the median spacing (daily/weekly/monthly/quarterly)."""
    spacing = median_spacing_days(index)
    if np.isnan(spacing) or spacing <= 4:
        return config.TRADING_DAYS_PER_YEAR
    if spacing <= 10:
        return 52
    if spacing <= 40:
        return 12
    return 4


def frequency_label(periods_per_year: int) -> str:
    """Italian adjective for the observation frequency."""
    return {252: "giornaliero", 52: "settimanale", 12: "mensile", 4: "trimestrale"}.get(
        periods_per_year, "per periodo"
    )


def frequency_plural(periods_per_year: int) -> str:
    """Italian plural adjective for the observation frequency (``rendimenti giornalieri``)."""
    return {252: "giornalieri", 52: "settimanali", 12: "mensili", 4: "trimestrali"}.get(
        periods_per_year, "per periodo"
    )


def period_returns(prices: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Simple returns between consecutive observations (daily for daily data)."""
    return prices.pct_change().iloc[1:]


def monthly_returns(prices: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    """Monthly simple returns from month-end prices.

    The first month (no previous month-end) is excluded; the last month is excluded
    when the series ends more than three days before the last business day of the month.
    """
    month_end = prices.resample("ME").last()
    returns = month_end.pct_change().iloc[1:]
    if len(prices) and len(returns):
        last = pd.Timestamp(prices.index[-1])
        last_bday = last + pd.offsets.BMonthEnd(0)
        if (last_bday - last).days > 3:
            returns = returns.iloc[:-1]
    return returns


# ---------------------------------------------------------------------------
# Synthetic data (tests and offline fallback only; always labelled as synthetic)
# ---------------------------------------------------------------------------
def make_synthetic_series(
    start: str | date,
    end: str | date,
    annual_return: float,
    annual_vol: float,
    seed: int,
    start_price: float = 100.0,
    label: str = "SYN",
) -> pd.Series:
    """Deterministic geometric random walk on business days. **Synthetic data.**"""
    index = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    dt = 1.0 / config.TRADING_DAYS_PER_YEAR
    shocks = rng.normal(
        (annual_return - 0.5 * annual_vol**2) * dt, annual_vol * np.sqrt(dt), len(index)
    )
    shocks[0] = 0.0
    values = start_price * np.exp(np.cumsum(shocks))
    return pd.Series(values, index=index, name=label)


def write_synthetic_cache(tickers: list[str], root: Path | None = None, seed: int = 7) -> None:
    """Fill the cache with clearly labelled synthetic series (offline development only)."""
    end = pd.Timestamp.today().normalize()
    start = end - pd.DateOffset(years=8)
    now = datetime.now().replace(microsecond=0).isoformat()
    fx_currency = {symbol: code for code, symbol in config.FX_TICKERS.items()}
    for i, ticker in enumerate(tickers):
        inst = config.get_instrument(ticker)
        index = config.get_index(ticker)
        is_bond = inst is not None and inst.category in (config.CAT_GOV, config.CAT_CORP)
        category = inst.category if inst else (index.categories[0] if index else None)
        if ticker in fx_currency:
            series = make_synthetic_series(start, end, 0.0, 0.07, seed + i, start_price=1.1)
        elif category is None:
            series = make_synthetic_series(start, end, 0.07, 0.16, seed + i)
        else:
            # Instruments of one category share a market factor, as real ones do; a small
            # instrument-specific walk keeps their returns distinct (tracking error ~1-2%).
            market = make_synthetic_series(
                start,
                end,
                0.02 if is_bond else 0.07,
                0.05 if is_bond else 0.16,
                seed + 1000 + config.CATEGORIES.index(category),
            )
            own = make_synthetic_series(
                start, end, 0.002 * (i % 3 - 1), 0.005 if is_bond else 0.015, seed + i
            )
            series = market * own / 100.0
        name = inst.name if inst else (index.name if index else ticker)
        meta = SeriesMeta(
            ticker=ticker,
            name=f"{name} — {config.SYNTHETIC_LABEL}",
            currency=fx_currency.get(ticker) or (index.currency if index else "EUR"),
            source=config.SOURCE_SYNTHETIC,
            updated_at=now,
        )
        save_to_cache(series, meta, root=root)
