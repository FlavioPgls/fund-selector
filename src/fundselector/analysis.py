"""Analysis pipeline: from a user selection to every table and series the pages need.

Keeping the orchestration here (and not in the Streamlit pages) makes the whole flow
testable without a browser and guarantees that returns are computed once and reused.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from fundselector import config
from fundselector.benchmark import (
    MIN_MONTHS_FOR_REGRESSION,
    asynchronous_labels,
    benchmark_table,
    relative_performance,
    smoothed_relative_performance,
)
from fundselector.data import (
    DataError,
    align_prices,
    cache_status,
    clean_series,
    convert_to_eur,
    frequency_label,
    frequency_plural,
    fx_series,
    get_series,
    infer_periods_per_year,
    monthly_returns,
    period_returns,
    resolve_period,
)
from fundselector.formatting import fmt_date, fmt_number, fmt_years, join_labels
from fundselector.metrics import (
    calendar_year_returns,
    metrics_table,
    rolling_returns,
    years_between,
)
from fundselector.robustness import Robustness, analyse_robustness

KIND_CURATED = "curated"
KIND_YAHOO = "yahoo"
KIND_CSV = "csv"
KIND_INDEX = "index"

# A preset period shorter than requested by more than this is reported to the user.
SHORTFALL_TOLERANCE_DAYS = 31

# What a user CSV contains: a fund's NAV or one of the official index variants.
SERIES_FUND = "Fondo o ETF (valore quota)"
CSV_SERIES_TYPES: tuple[str, ...] = (SERIES_FUND, *config.INDEX_RETURN_TYPES)


@dataclass(frozen=True)
class InstrumentRef:
    """An instrument chosen by the user. ``label`` is unique and used as column name."""

    label: str
    kind: str  # curated / yahoo / csv
    ticker: str = ""

    @staticmethod
    def curated(ticker: str) -> InstrumentRef:
        inst = config.get_instrument(ticker)
        return InstrumentRef(inst.short if inst else ticker, KIND_CURATED, ticker)

    @staticmethod
    def yahoo(ticker: str) -> InstrumentRef:
        return InstrumentRef(ticker.strip().upper(), KIND_YAHOO, ticker.strip().upper())

    @staticmethod
    def csv(label: str) -> InstrumentRef:
        return InstrumentRef(label.strip(), KIND_CSV, "")

    @staticmethod
    def index(ticker: str) -> InstrumentRef:
        index = config.get_index(ticker)
        return InstrumentRef(index.short if index else ticker, KIND_INDEX, ticker)


@dataclass
class Selection:
    """Everything the user chose on the selection page."""

    category: str
    instruments: list[InstrumentRef]
    benchmark: InstrumentRef
    period: str = config.DEFAULT_PERIOD
    custom_start: date | None = None
    custom_end: date | None = None
    risk_free: float = config.DEFAULT_RISK_FREE
    csv_series: dict[str, pd.Series] = field(default_factory=dict)
    synthetic_csv: tuple[str, ...] = ()  # CSV files that declare themselves synthetic
    # Per CSV label: {"currency": "EUR", "series_type": SERIES_FUND or an index type}
    csv_meta: dict[str, dict[str, str]] = field(default_factory=dict)

    def all_refs(self) -> list[InstrumentRef]:
        """Selected instruments followed by the benchmark when it is not among them."""
        refs = list(self.instruments)
        if self.benchmark.label not in {r.label for r in refs}:
            refs.append(self.benchmark)
        return refs

    def cache_key(self) -> str:
        """Stable key of the selection content (used for Streamlit caching)."""
        parts = [
            self.category,
            "|".join(f"{r.kind}:{r.label}:{r.ticker}" for r in self.instruments),
            f"{self.benchmark.kind}:{self.benchmark.label}:{self.benchmark.ticker}",
            self.period,
            str(self.custom_start),
            str(self.custom_end),
            f"{self.risk_free:.6f}",
            ",".join(sorted(self.synthetic_csv)),
            ";".join(
                f"{k}={v.get('currency', 'EUR')}/{v.get('series_type', SERIES_FUND)}"
                for k, v in sorted(self.csv_meta.items())
            ),
        ]
        for label in sorted(self.csv_series):
            series = self.csv_series[label]
            digest = hashlib.sha1(
                pd.util.hash_pandas_object(series, index=True).to_numpy().tobytes()
            ).hexdigest()
            parts.append(f"{label}:{digest}")
        return hashlib.sha1("#".join(parts).encode()).hexdigest()


@dataclass(frozen=True)
class InstrumentInfo:
    """Display and provenance information for one analysed series."""

    label: str
    ticker: str
    name: str
    source: str
    currency: str
    instrument: config.Instrument | None = None
    index_type: str | None = None  # set for official indices (built-in or from CSV)
    converted_from: str | None = None  # original currency when converted into euro
    provider: str = ""
    distribution_yield: float | None = None  # trailing 12 months, from the data source
    # Unverified profile read from Yahoo Finance for tickers added by the user
    issuer: str = ""
    yahoo_ter: float | None = None
    us_listed: bool = False  # fund listed on a US exchange (generally no PRIIPs KID)

    @property
    def is_user_data(self) -> bool:
        return self.source == config.SOURCE_USER_CSV

    @property
    def is_index(self) -> bool:
        return self.index_type is not None

    @property
    def is_custom_ticker(self) -> bool:
        """A Yahoo Finance symbol added by the user (no verified reference data)."""
        return self.instrument is None and not self.is_index and self.ticker != "CSV"

    @property
    def kind_label(self) -> str:
        """Short description of what the series is (used in tables and in the PDF)."""
        if self.is_index:
            text = f"Indice ufficiale ({self.index_type.lower()})"
        elif self.instrument is not None:
            text = self.instrument.vehicle
        elif self.ticker == "CSV":
            text = "Fondo (valore quota)"
        else:
            text = "Ticker Yahoo Finance"
        if self.converted_from:
            text += f", convertito da {self.converted_from} in EUR"
        return text

    @property
    def source_label(self) -> str:
        if self.source == config.SOURCE_USER_CSV:
            return config.USER_DATA_LABEL
        if self.source == config.SOURCE_SYNTHETIC:
            return config.SYNTHETIC_LABEL
        return "Yahoo Finance"

    @property
    def ter(self) -> float | None:
        """Indicative TER: verified reference data, or Yahoo's figure for custom tickers."""
        return self.instrument.ter if self.instrument else self.yahoo_ter

    @property
    def ter_from_yahoo(self) -> bool:
        return self.instrument is None and self.yahoo_ter is not None


@dataclass
class AnalysisResult:
    """All outputs of the analysis, shared by the pages and the PDF report."""

    selection: Selection
    labels: list[str]
    benchmark: str
    infos: dict[str, InstrumentInfo]
    prices: pd.DataFrame
    returns: pd.DataFrame
    monthly: pd.DataFrame
    periods_per_year: int
    start: pd.Timestamp
    end: pd.Timestamp
    common_start: pd.Timestamp
    first_dates: dict[str, pd.Timestamp]
    metrics: pd.DataFrame
    bench: pd.DataFrame
    calendar: pd.DataFrame
    partial_years: dict[int, bool]
    rolling_1y: pd.DataFrame
    rolling_3y: pd.DataFrame
    correlation: pd.DataFrame
    warnings: list[str]
    data_updated_at: datetime | None
    last_quote: pd.Timestamp
    asynchronous: list[str] = field(default_factory=list)
    robustness: Robustness | None = None  # checks on the whole common history
    # Instruments weakly related to the benchmark: label -> R² of monthly returns
    low_fit: dict[str, float] = field(default_factory=dict)

    @property
    def years(self) -> float:
        return years_between(self.start, self.end)

    @property
    def frequency(self) -> str:
        return frequency_label(self.periods_per_year)

    @property
    def frequency_plural(self) -> str:
        return frequency_plural(self.periods_per_year)

    @property
    def benchmark_is_external(self) -> bool:
        return self.benchmark not in self.labels

    @property
    def benchmark_is_index(self) -> bool:
        return self.infos[self.benchmark].is_index

    @property
    def bench_notes(self) -> list[str]:
        """Notes on what the benchmark measures (proxy ETF or official index)."""
        return benchmark_notes(self.infos[self.benchmark])

    @property
    def bench_note_short(self) -> str:
        """One-paragraph version of :attr:`bench_notes` for the PDF."""
        info = self.infos[self.benchmark]
        if not info.is_index:
            return config.BENCHMARK_PROXY_NOTE
        converted = f", convertito da {info.converted_from} in euro" if info.converted_from else ""
        text = (
            f"Benchmark: indice ufficiale ({info.index_type.lower()}{converted}); la tracking "
            "difference include TER, costi di transazione e ritenute sui dividendi."
        )
        if info.index_type == config.INDEX_PRICE:
            text += " Indice di prezzo senza dividendi: confronto non omogeneo."
        if self.asynchronous:
            text += (
                " Strumenti e indice chiudono in orari diversi: tracking error e information "
                "ratio non stimabili, beta, alpha e R² su rendimenti mensili."
            )
        return text

    @property
    def bench_rank_labels(self) -> list[str]:
        """Instruments ranked on the relative metrics (benchmark and weak fits excluded)."""
        return [lab for lab in self.labels if lab != self.benchmark and lab not in self.low_fit]

    @property
    def low_fit_note(self) -> str:
        """Short PDF note on instruments weakly related to the benchmark ('' when none)."""
        if not self.low_fit:
            return ""
        weak = list(self.low_fit)
        return (
            f"R² mensile sotto {fmt_number(config.LOW_FIT_R2, 1)} per {join_labels(weak)}: "
            "le metriche relative confrontano mercati diversi e non misurano la fedeltà al "
            "benchmark."
        )

    def relative_frame(self) -> tuple[pd.DataFrame, bool]:
        """Relative performance (base 100) of each instrument versus the benchmark.

        For instruments closing at different times from the benchmark the series is a
        moving average over about one month; the flag says whether this happened.
        """
        window = max(1, round(self.periods_per_year / 12))
        frame = {}
        smoothed = False
        for label in self.labels:
            if label == self.benchmark:
                continue
            if label in self.asynchronous and window > 1:
                frame[label] = smoothed_relative_performance(
                    self.prices[label], self.prices[self.benchmark], window
                )
                smoothed = True
            else:
                frame[label] = relative_performance(self.prices[label], self.prices[self.benchmark])
        return pd.DataFrame(frame), smoothed

    @property
    def show_estimated_td(self) -> bool:
        """The regression tracking difference is shown for indices and asynchronous series."""
        return self.benchmark_is_index or bool(self.asynchronous)

    @property
    def uses_synthetic(self) -> bool:
        return any(i.source == config.SOURCE_SYNTHETIC for i in self.infos.values())

    @property
    def uses_user_data(self) -> bool:
        return any(i.is_user_data for i in self.infos.values())

    @property
    def all_columns(self) -> list[str]:
        return list(self.prices.columns)

    def name(self, label: str) -> str:
        return self.infos[label].name

    def period_text(self) -> str:
        return f"{fmt_date(self.start)} – {fmt_date(self.end)}"


def _plural(labels: list[str], singular: str, plural: str) -> str:
    return singular if len(labels) == 1 else plural


def us_listing_message(labels: list[str]) -> str:
    """Note for funds listed on a US exchange (generally without a PRIIPs KID)."""
    return (
        f"{join_labels(labels)} {_plural(labels, 'è quotato', 'sono quotati')} su una borsa "
        f"statunitense. {config.US_LISTING_NOTE}"
    )


def low_fit_message(low_fit: dict[str, float], benchmark: str) -> str:
    """Warning for instruments whose monthly returns are weakly related to the benchmark."""
    weak = list(low_fit)
    values = ", ".join(f"{label} {fmt_number(r2, 2)}" for label, r2 in low_fit.items())
    return (
        f"{join_labels(weak)} {_plural(weak, 'ha', 'hanno')} un legame debole con il benchmark "
        f"{benchmark}: l'R² dei rendimenti mensili è inferiore a "
        f"{fmt_number(config.LOW_FIT_R2, 1)} ({values}). Tracking difference, tracking error, "
        "beta, alpha e capture ratio confrontano quindi mercati diversi e non misurano la "
        "fedeltà a un indice comune: verifica che categoria e benchmark siano coerenti con gli "
        "strumenti."
    )


def weak_benchmark_fit(
    monthly: pd.DataFrame, benchmark: str, labels: list[str], threshold: float = config.LOW_FIT_R2
) -> dict[str, float]:
    """Instruments whose monthly returns have R² below ``threshold`` against the benchmark.

    R² of a one-factor regression equals the squared correlation; monthly returns are used
    because they are not distorted by different closing times. Needs at least six months.
    """
    out: dict[str, float] = {}
    for label in labels:
        if label == benchmark:
            continue
        pair = monthly[[label, benchmark]].dropna()
        if len(pair) < MIN_MONTHS_FOR_REGRESSION:
            continue
        corr = pair[label].corr(pair[benchmark])
        r2 = float(corr**2) if pd.notna(corr) else 0.0
        if r2 < threshold:
            out[label] = r2
    return out


def limiting_labels(series: dict[str, pd.Series], columns: list[str]) -> list[str]:
    """Series whose history starts last, i.e. the ones that set the common start."""
    starts = {c: series[c].index[0] for c in columns}
    latest = max(starts.values())
    return [c for c in columns if starts[c] == latest]


def _to_euro(
    label: str, series: pd.Series, currency: str, warnings: list[str]
) -> tuple[pd.Series, str | None]:
    """Convert a foreign-currency series into euro when the currency is supported."""
    code = config.normalise_currency(currency)
    if not code or code == "EUR":
        return series, None
    loaded = fx_series(code)
    if loaded is None:
        warnings.append(
            f"{label} è espresso in {currency}, valuta per cui non è disponibile la conversione: "
            "il confronto con strumenti in euro include l'effetto del cambio."
        )
        return series, None
    fx, fx_meta = loaded
    rates, _ = clean_series(fx, fx_meta.ticker)
    converted = convert_to_eur(series, rates)
    if len(converted) < len(series):
        # Reported by run_analysis only when it shortens the common period.
        converted.attrs["fx_truncated_before"] = pd.Timestamp(rates.index[0])
    warnings.append(
        f"{label} è espresso in {code}: la serie è convertita in euro con il cambio "
        f"{fx_meta.ticker} di Yahoo Finance (ultimo cambio disponibile a ogni data)."
    )
    return converted, code


def load_series(
    selection: Selection,
) -> tuple[dict[str, pd.Series], dict[str, InstrumentInfo], list[str]]:
    """Load (from cache or Yahoo) and clean every series of the selection.

    Series in a foreign currency (official indices, custom tickers, CSV files declared in
    another currency) are converted into euro, the currency of the investor.
    """
    series: dict[str, pd.Series] = {}
    infos: dict[str, InstrumentInfo] = {}
    warnings: list[str] = []
    for ref in selection.all_refs():
        if ref.kind == KIND_CSV:
            if ref.label not in selection.csv_series:
                raise DataError(
                    f"I dati del fondo «{ref.label}» non sono più disponibili: ricarica il CSV."
                )
            raw = selection.csv_series[ref.label]
            meta_csv = selection.csv_meta.get(ref.label, {})
            series_type = meta_csv.get("series_type", SERIES_FUND)
            currency = meta_csv.get("currency", "EUR")
            cleaned, report = clean_series(raw, ref.label)
            cleaned, converted = _to_euro(ref.label, cleaned, currency, warnings)
            synthetic = ref.label in selection.synthetic_csv
            infos[ref.label] = InstrumentInfo(
                ref.label,
                "CSV",
                f"{ref.label} ({config.SYNTHETIC_LABEL})" if synthetic else ref.label,
                config.SOURCE_SYNTHETIC if synthetic else config.SOURCE_USER_CSV,
                f"EUR (convertita da {converted})" if converted else f"{currency} (dichiarata)",
                index_type=series_type if series_type != SERIES_FUND else None,
                converted_from=converted,
                provider=config.USER_DATA_LABEL,
            )
        else:
            inst = config.get_instrument(ref.ticker)
            index = config.get_index(ref.ticker)
            raw, meta = get_series(ref.ticker, custom=not config.is_curated(ref.ticker))
            cleaned, report = clean_series(raw, ref.label, inst.reliable_from if inst else None)
            currency = meta.currency or (index.currency if index else "")
            cleaned, converted = _to_euro(ref.label, cleaned, currency, warnings)
            custom = inst is None and index is None
            infos[ref.label] = InstrumentInfo(
                ref.label,
                ref.ticker,
                inst.name if inst else (index.name if index else meta.name),
                meta.source,
                f"EUR (convertita da {converted})" if converted else (currency or "n.d."),
                inst,
                index_type=index.return_type if index else None,
                converted_from=converted,
                provider=index.provider if index else "",
                distribution_yield=meta.distribution_yield,
                issuer=meta.issuer if custom else "",
                yahoo_ter=meta.ter if custom else None,
                us_listed=custom and meta.us_listed_fund,
            )
        if len(cleaned) < 3:
            raise DataError(f"«{ref.label}» non ha abbastanza dati validi per l'analisi.")
        series[ref.label] = cleaned
        warnings.extend(report.messages())
    us_listed = [r.label for r in selection.instruments if infos[r.label].us_listed]
    if us_listed:
        warnings.append(us_listing_message(us_listed))
    return series, infos, warnings


def benchmark_notes(info: InstrumentInfo) -> list[str]:
    """Italian notes explaining what the chosen benchmark measures and its caveats."""
    if not info.is_index:
        return [config.BENCHMARK_PROXY_NOTE]
    notes = [config.INDEX_BENCHMARK_NOTE]
    if info.index_type == config.INDEX_GROSS_TR:
        notes.append(
            "Indice total return lordo: reinveste i dividendi senza ritenute. Un ETF azionario "
            "UCITS subisce ritenute alla fonte sui dividendi (per le azioni USA detenute da un "
            "fondo irlandese, di norma il 15%): una tracking difference leggermente negativa, "
            "nell'ordine del 15% del rendimento da dividendi dell'indice, è quindi attesa anche "
            "a costi nulli."
        )
    elif info.index_type == config.INDEX_NET_TR:
        notes.append(
            "Indice total return netto: reinveste i dividendi al netto delle ritenute standard "
            "del fornitore dell'indice. È il riferimento usato di norma dagli ETF azionari UCITS."
        )
    elif info.index_type == config.INDEX_PRICE:
        notes.append(
            "Attenzione: l'indice di prezzo non include i dividendi, mentre le serie degli "
            "strumenti sono rettificate per i dividendi. Il confronto non è omogeneo: la tracking "
            "difference risulta sovrastimata di circa il rendimento da dividendi dell'indice."
        )
    notes.append(
        "Indice e strumenti chiudono in orari diversi (ad esempio New York e Milano): sui "
        "rendimenti giornalieri lo sfasamento gonfia il tracking error e abbassa beta ed R². "
        "Il tracking error su dati mensili e la tracking difference sul periodo sono più "
        "affidabili."
    )
    return notes


def run_analysis(
    selection: Selection,
    series: dict[str, pd.Series],
    infos: dict[str, InstrumentInfo],
    load_warnings: list[str] | None = None,
) -> AnalysisResult:
    """Align, slice and compute every metric for an already loaded selection."""
    warnings = list(load_warnings or [])
    priority: list[str] = []  # shown first (the PDF lists only the first few notes)
    labels = [r.label for r in selection.instruments]
    bench = selection.benchmark.label
    columns = labels + ([bench] if bench not in labels else [])

    aligned = align_prices({c: series[c] for c in columns})
    if len(aligned) < 3:
        raise DataError(
            "Gli strumenti selezionati non hanno un periodo di quotazione comune sufficiente. "
            "Controlla le date di inizio di ciascuna serie."
        )
    common_start, common_end = aligned.index[0], aligned.index[-1]
    for label in columns:
        cut = series[label].attrs.get("fx_truncated_before")
        if cut is not None and series[label].index[0] >= common_start:
            warnings.append(
                f"{label}: dati anteriori al {fmt_date(cut)} esclusi perché manca il cambio in "
                "euro; il periodo comune parte da quella data."
            )
    start, end = resolve_period(
        common_start, common_end, selection.period, selection.custom_start, selection.custom_end
    )
    limiting = limiting_labels(series, columns)
    since = (
        f"data di inizio {_plural(limiting, 'della serie', 'delle serie')} di "
        f"{join_labels(limiting)}"
    )
    if selection.period == "Personalizzato" and selection.custom_start:
        requested = pd.Timestamp(selection.custom_start)
        if requested < common_start:
            priority.append(
                f"La data di inizio richiesta precede il periodo comune: l'analisi parte dal "
                f"{fmt_date(common_start)}, {since}."
            )
    elif selection.period not in ("Personalizzato", "Massimo comune"):
        requested = common_end - pd.DateOffset(years=int(selection.period.split()[0]))
        if common_start - requested > pd.Timedelta(days=SHORTFALL_TOLERANCE_DAYS):
            priority.append(
                f"Il periodo richiesto ({selection.period}) è più lungo della storia comune "
                f"degli strumenti: l'analisi copre {fmt_years(years_between(start, end))} dal "
                f"{fmt_date(common_start)}, {since}."
            )
    prices = aligned.loc[start:end]
    if len(prices) < 3:
        raise DataError("Il periodo selezionato contiene meno di tre osservazioni comuni.")
    start, end = prices.index[0], prices.index[-1]

    ppy = infer_periods_per_year(pd.DatetimeIndex(prices.index))
    returns = period_returns(prices)
    monthly = monthly_returns(prices)
    years = years_between(start, end)
    if years * 12 < config.MIN_RELIABLE_MONTHS:
        warnings.append(
            f"Il periodo analizzato è inferiore a {config.MIN_RELIABLE_MONTHS} mesi: le metriche "
            "annualizzate (CAGR, volatilità, Sharpe, tracking error) sono poco affidabili."
        )
    if ppy != config.TRADING_DAYS_PER_YEAR:
        warnings.append(
            f"Le serie sono confrontate a frequenza {frequency_label(ppy)} ({ppy} osservazioni "
            "per anno): VaR e CVaR si riferiscono a questo intervallo."
        )

    table = metrics_table(prices, returns, monthly, selection.risk_free, ppy)
    asynchronous = asynchronous_labels(returns, bench, labels)
    if asynchronous:
        warnings.append(
            f"{join_labels(asynchronous)} e il benchmark {bench} chiudono in orari diversi "
            "(rilevato dalla correlazione dei rendimenti con il giorno precedente): tracking "
            "error e information ratio non sono stimabili in modo affidabile; beta, alpha e R² "
            "sono calcolati su rendimenti mensili."
        )
    bench_table = benchmark_table(
        prices,
        returns,
        monthly,
        bench,
        selection.risk_free,
        ppy,
        instruments=labels,
        asynchronous=asynchronous,
    )
    low_fit = weak_benchmark_fit(monthly, bench, labels)
    if low_fit:
        priority.insert(0, low_fit_message(low_fit, bench))
    calendar, partial = calendar_year_returns(prices)
    history = align_prices({c: series[c] for c in labels})
    robustness = (
        analyse_robustness(
            history,
            labels,
            selection.risk_free,
            infer_periods_per_year(pd.DatetimeIndex(history.index)),
        )
        if len(history) >= 3
        else None
    )
    status = cache_status([i.ticker for i in infos.values() if i.ticker != "CSV"])

    return AnalysisResult(
        selection=selection,
        labels=labels,
        benchmark=bench,
        infos={c: infos[c] for c in columns},
        prices=prices,
        returns=returns,
        monthly=monthly,
        periods_per_year=ppy,
        start=start,
        end=end,
        common_start=common_start,
        first_dates={c: series[c].index[0] for c in columns},
        metrics=table,
        bench=bench_table,
        calendar=calendar,
        partial_years=partial,
        rolling_1y=rolling_returns(prices, 1, ppy),
        rolling_3y=rolling_returns(prices, 3, ppy),
        correlation=returns.corr(),
        warnings=list(dict.fromkeys(priority + warnings)),
        data_updated_at=status["updated_at"],
        last_quote=prices.index[-1],
        asynchronous=asynchronous,
        robustness=robustness,
        low_fit=low_fit,
    )


def analyse(selection: Selection) -> AnalysisResult:
    """Convenience wrapper: load the series and run the analysis."""
    series, infos, warnings = load_series(selection)
    return run_analysis(selection, series, infos, warnings)
