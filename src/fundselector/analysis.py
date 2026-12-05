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
from fundselector.formatting import fmt_date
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

    @property
    def is_user_data(self) -> bool:
        return self.source == config.SOURCE_USER_CSV

    @property
    def is_index(self) -> bool:
        return self.index_type is not None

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
        return self.instrument.ter if self.instrument else None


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


def _join_labels(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " e " + labels[-1]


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
            )
        if len(cleaned) < 3:
            raise DataError(f"«{ref.label}» non ha abbastanza dati validi per l'analisi.")
        series[ref.label] = cleaned
        warnings.extend(report.messages())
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
    if selection.period == "Personalizzato" and selection.custom_start:
        requested = pd.Timestamp(selection.custom_start)
        if requested < common_start:
            warnings.append(
                f"La data di inizio richiesta precede il periodo comune: l'analisi parte dal "
                f"{fmt_date(common_start)}."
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
            f"{_join_labels(asynchronous)} e il benchmark {bench} chiudono in orari diversi "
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
        warnings=list(dict.fromkeys(warnings)),
        data_updated_at=status["updated_at"],
        last_quote=prices.index[-1],
        asynchronous=asynchronous,
        robustness=robustness,
    )


def analyse(selection: Selection) -> AnalysisResult:
    """Convenience wrapper: load the series and run the analysis."""
    series, infos, warnings = load_series(selection)
    return run_analysis(selection, series, infos, warnings)
