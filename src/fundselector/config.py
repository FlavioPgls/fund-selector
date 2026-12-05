"""Static configuration: investable universe, default parameters, palette and legal texts.

Reference data (ISIN, TER, index, distribution policy, replication, domicile) was checked
on the justETF profile pages on 05/12/2026 (see DECISIONS.md, D-03). TER values are
*indicative* assumptions: they must be verified on the issuer's KID before any use.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
SAMPLE_DIR = DATA_DIR / "sample"
DOCS_DIR = ROOT_DIR / "docs"


def cache_dir() -> Path:
    """Return the cache directory (overridable via ``FUNDSELECTOR_CACHE_DIR`` for tests)."""
    override = os.environ.get("FUNDSELECTOR_CACHE_DIR")
    return Path(override) if override else DATA_DIR / "cache"


# ---------------------------------------------------------------------------
# Analysis conventions
# ---------------------------------------------------------------------------
TRADING_DAYS_PER_YEAR = 252
MIN_HISTORY_YEARS = 3.0
ANOMALY_THRESHOLD = 0.20  # flag daily moves larger than 20%
MAX_GAP_DAYS = 7  # flag holes longer than 7 calendar days in daily series
MIN_RELIABLE_MONTHS = 12  # below this, annualised metrics are flagged as unreliable
VAR_CONFIDENCE = 0.95

DEFAULT_RISK_FREE = 0.02  # placeholder assumption, NOT a current market rate (DECISIONS D-07)
DEFAULT_GROSS_RETURN = 0.05  # illustrative assumption for the cost simulator, NOT a forecast
DEFAULT_INITIAL_INVESTMENT = 10_000.0
DEFAULT_MONTHLY_CONTRIBUTION = 0.0
DEFAULT_HORIZON_YEARS = 20
DEFAULT_TRADE_FEE_EUR = 0.0
DEFAULT_SPREAD_BPS = 10.0

PERIOD_OPTIONS: tuple[str, ...] = (
    "1 anno",
    "3 anni",
    "5 anni",
    "Massimo comune",
    "Personalizzato",
)
DEFAULT_PERIOD = "5 anni"
MIN_INSTRUMENTS = 2
MAX_INSTRUMENTS = 5

SOURCE_YAHOO = "yahoo"
SOURCE_USER_CSV = "user_csv"
SOURCE_SYNTHETIC = "synthetic"

USER_DATA_LABEL = "Dati forniti dall'utente"
SYNTHETIC_LABEL = "DATI SINTETICI DI ESEMPIO"
TER_LABEL = "indicativo, da verificare sul KID dell'emittente"


# ---------------------------------------------------------------------------
# Universe
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Instrument:
    """Reference data for one listed instrument.

    ``ter`` is a decimal fraction (0.0020 = 0.20%) and is an indicative assumption.
    ``reliable_from`` truncates histories that contain known data errors (DECISIONS D-04).
    """

    ticker: str
    name: str
    issuer: str
    category: str
    isin: str
    ter: float
    distribution: str
    index: str
    replication: str
    domicile: str
    inception: str
    vehicle: str = "ETF UCITS"
    reliable_from: date | None = None
    notes: str = ""

    @property
    def short(self) -> str:
        """Short display label (ticker without exchange suffix)."""
        return self.ticker.split(".")[0]


ACC = "Accumulazione"
DIST_Q = "Distribuzione (trimestrale)"
DIST_S = "Distribuzione (semestrale)"
DIST_M = "Distribuzione (mensile)"
PHYS_FULL = "Fisica (replica totale)"
PHYS_SAMPLING = "Fisica (campionamento)"
SYNTHETIC_SWAP = "Sintetica (swap)"
PHYS_GOLD = "Fisica (oro allocato)"

CAT_WORLD_DEV = "Azionario Mondo Sviluppati"
CAT_WORLD_ALL = "Azionario Mondo (incl. Emergenti)"
CAT_USA = "Azionario USA (S&P 500)"
CAT_EM = "Azionario Mercati Emergenti"
CAT_GOV = "Obbligazionario Governativo Euro"
CAT_CORP = "Obbligazionario Corporate Euro"
CAT_GOLD = "Oro fisico"

UNIVERSE: tuple[Instrument, ...] = (
    # --- Azionario Mondo Sviluppati --------------------------------------------
    Instrument(
        ticker="SWDA.MI",
        name="iShares Core MSCI World UCITS ETF USD (Acc)",
        issuer="iShares (BlackRock)",
        category=CAT_WORLD_DEV,
        isin="IE00B4L5Y983",
        ter=0.0020,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI World",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="25/09/2009",
    ),
    Instrument(
        ticker="XDWD.MI",
        name="Xtrackers MSCI World UCITS ETF 1C",
        issuer="Xtrackers (DWS)",
        category=CAT_WORLD_DEV,
        isin="IE00BJ0KDQ92",
        ter=0.0012,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI World",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="22/07/2014",
    ),
    Instrument(
        ticker="SWRD.MI",
        name="SPDR MSCI World UCITS ETF (Acc)",
        issuer="SPDR (State Street GA)",
        category=CAT_WORLD_DEV,
        isin="IE00BFY0GT14",
        ter=0.0012,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI World",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="28/02/2019",
    ),
    # --- Azionario Mondo (incl. Emergenti) -------------------------------------
    Instrument(
        ticker="VWCE.MI",
        name="Vanguard FTSE All-World UCITS ETF (USD) Accumulating",
        issuer="Vanguard",
        category=CAT_WORLD_ALL,
        isin="IE00BK5BQT80",
        ter=0.0014,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="FTSE All-World",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="23/07/2019",
    ),
    Instrument(
        ticker="ACWI.MI",
        name="Amundi MSCI All Country World Swap UCITS ETF EUR Acc",
        issuer="Amundi",
        category=CAT_WORLD_ALL,
        isin="LU1829220216",
        ter=0.0045,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI All Country World (ACWI)",
        replication=SYNTHETIC_SWAP,
        domicile="Lussemburgo",
        inception="05/09/2011",
    ),
    Instrument(
        ticker="VWRL.MI",
        name="Vanguard FTSE All-World UCITS ETF (USD) Distributing",
        issuer="Vanguard",
        category=CAT_WORLD_ALL,
        isin="IE00B3RBWM25",
        ter=0.0014,  # indicativo, da verificare sul KID dell'emittente
        distribution=DIST_Q,
        index="FTSE All-World",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="22/05/2012",
    ),
    # --- Azionario USA (S&P 500) -----------------------------------------------
    Instrument(
        ticker="CSSPX.MI",
        name="iShares Core S&P 500 UCITS ETF USD (Acc)",
        issuer="iShares (BlackRock)",
        category=CAT_USA,
        isin="IE00B5BMR087",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="S&P 500",
        replication=PHYS_FULL,
        domicile="Irlanda",
        inception="19/05/2010",
    ),
    Instrument(
        ticker="VUAA.MI",
        name="Vanguard S&P 500 UCITS ETF (USD) Accumulating",
        issuer="Vanguard",
        category=CAT_USA,
        isin="IE00BFMXXD54",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="S&P 500",
        replication=PHYS_FULL,
        domicile="Irlanda",
        inception="14/05/2019",
    ),
    Instrument(
        ticker="SPXS.MI",
        name="Invesco S&P 500 UCITS ETF Acc",
        issuer="Invesco",
        category=CAT_USA,
        isin="IE00B3YCGJ38",
        ter=0.0005,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="S&P 500",
        replication=SYNTHETIC_SWAP,
        domicile="Irlanda",
        inception="20/05/2010",
        reliable_from=date(2017, 9, 1),
        notes=("Serie Yahoo con errori di quotazione fino ad agosto 2017: usata dal 01/09/2017."),
    ),
    # --- Azionario Mercati Emergenti -------------------------------------------
    Instrument(
        ticker="EIMI.MI",
        name="iShares Core MSCI EM IMI UCITS ETF USD (Acc)",
        issuer="iShares (BlackRock)",
        category=CAT_EM,
        isin="IE00BKM4GZ66",
        ter=0.0018,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI Emerging Markets IMI",
        replication=PHYS_FULL,
        domicile="Irlanda",
        inception="30/05/2014",
    ),
    Instrument(
        ticker="VFEM.MI",
        name="Vanguard FTSE Emerging Markets UCITS ETF (USD) Distributing",
        issuer="Vanguard",
        category=CAT_EM,
        isin="IE00B3VVMM84",
        ter=0.0017,  # indicativo, da verificare sul KID dell'emittente
        distribution=DIST_Q,
        index="FTSE Emerging",
        replication=PHYS_FULL,
        domicile="Irlanda",
        inception="22/05/2012",
    ),
    Instrument(
        ticker="XMME.MI",
        name="Xtrackers MSCI Emerging Markets UCITS ETF 1C",
        issuer="Xtrackers (DWS)",
        category=CAT_EM,
        isin="IE00BTJRMP35",
        ter=0.0018,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="MSCI Emerging Markets",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="21/06/2017",
    ),
    # --- Obbligazionario Governativo Euro --------------------------------------
    Instrument(
        ticker="SEGA.MI",
        name="iShares Core € Govt Bond UCITS ETF EUR (Dist)",
        issuer="iShares (BlackRock)",
        category=CAT_GOV,
        isin="IE00B4WXJJ64",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=DIST_S,
        index="Bloomberg Euro Treasury Bond",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="17/04/2009",
        reliable_from=date(2013, 2, 1),
        notes=("Serie Yahoo con buchi di oltre 7 giorni fino al 2012: usata dal 01/02/2013."),
    ),
    Instrument(
        ticker="XGLE.MI",
        name="Xtrackers II Eurozone Government Bond UCITS ETF 1C",
        issuer="Xtrackers (DWS)",
        category=CAT_GOV,
        isin="LU0290355717",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="iBoxx EUR Sovereigns Eurozone",
        replication=PHYS_SAMPLING,
        domicile="Lussemburgo",
        inception="22/05/2007",
        reliable_from=date(2013, 2, 1),
        notes=("Serie Yahoo con buchi di oltre 7 giorni fino a inizio 2013: usata dal 01/02/2013."),
    ),
    Instrument(
        ticker="VGEA.MI",
        name="Vanguard EUR Eurozone Government Bond UCITS ETF Accumulating",
        issuer="Vanguard",
        category=CAT_GOV,
        isin="IE00BH04GL39",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="Bloomberg Euro Aggregate Treasury",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="19/02/2019",
    ),
    # --- Obbligazionario Corporate Euro ----------------------------------------
    Instrument(
        ticker="IEAC.MI",
        name="iShares Core € Corp Bond UCITS ETF EUR (Dist)",
        issuer="iShares (BlackRock)",
        category=CAT_CORP,
        isin="IE00B3F81R35",
        ter=0.0009,  # indicativo, da verificare sul KID dell'emittente
        distribution=DIST_S,
        index="Bloomberg Euro Corporate Bond",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="06/03/2009",
    ),
    Instrument(
        ticker="XBLC.MI",
        name="Xtrackers II EUR Corporate Bond UCITS ETF 1C",
        issuer="Xtrackers (DWS)",
        category=CAT_CORP,
        isin="LU0478205379",
        ter=0.0009,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="Bloomberg Euro Corporate Bond",
        replication=PHYS_SAMPLING,
        domicile="Lussemburgo",
        inception="23/02/2010",
        reliable_from=date(2016, 3, 1),
        notes=(
            "Serie Yahoo con buchi di oltre 7 giorni fino a febbraio 2016: usata dal 01/03/2016."
        ),
    ),
    Instrument(
        ticker="VECP.MI",
        name="Vanguard EUR Corporate Bond UCITS ETF Distributing",
        issuer="Vanguard",
        category=CAT_CORP,
        isin="IE00BZ163G84",
        ter=0.0007,  # indicativo, da verificare sul KID dell'emittente
        distribution=DIST_M,
        index="Bloomberg Euro Corporate Bond",
        replication=PHYS_SAMPLING,
        domicile="Irlanda",
        inception="24/02/2016",
    ),
    # --- Oro fisico ------------------------------------------------------------
    Instrument(
        ticker="SGLD.MI",
        name="Invesco Physical Gold ETC",
        issuer="Invesco",
        category=CAT_GOLD,
        isin="IE00B579F325",
        ter=0.0012,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="Prezzo spot dell'oro (USD)",
        replication=PHYS_GOLD,
        domicile="Irlanda",
        inception="25/06/2009",
        vehicle="ETC (non UCITS)",
    ),
    Instrument(
        ticker="PHAU.MI",
        name="WisdomTree Physical Gold",
        issuer="WisdomTree",
        category=CAT_GOLD,
        isin="JE00B1VS3770",
        ter=0.0039,  # indicativo, da verificare sul KID dell'emittente
        distribution=ACC,
        index="Prezzo dell'oro",
        replication=PHYS_GOLD,
        domicile="Jersey",
        inception="24/04/2007",
        vehicle="ETC (non UCITS)",
    ),
)

CATEGORIES: tuple[str, ...] = (
    CAT_WORLD_DEV,
    CAT_WORLD_ALL,
    CAT_USA,
    CAT_EM,
    CAT_GOV,
    CAT_CORP,
    CAT_GOLD,
)

_BY_TICKER = {inst.ticker: inst for inst in UNIVERSE}


def instruments_in(category: str) -> list[Instrument]:
    """Return the curated instruments of a category, in configuration order."""
    return [inst for inst in UNIVERSE if inst.category == category]


def get_instrument(ticker: str) -> Instrument | None:
    """Return the curated instrument for a Yahoo ticker, if any."""
    return _BY_TICKER.get(ticker)


def default_benchmark(category: str) -> str:
    """The reference instrument of a category is its first verified ticker."""
    return instruments_in(category)[0].ticker


EXAMPLE_CATEGORY = CAT_WORLD_ALL
EXAMPLE_PERIOD = "5 anni"

# ---------------------------------------------------------------------------
# Visual identity
# ---------------------------------------------------------------------------
NAVY = "#1F3A5F"
POSITIVE = "#2E7D4F"
NEGATIVE = "#B5524B"
GRID = "#E3E7ED"
MUTED = "#5B6675"
BENCHMARK_COLOR = "#4D4D4D"

# Okabe-Ito palette: distinguishable for the most common forms of colour blindness.
SERIES_COLORS: tuple[str, ...] = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7")
SERIES_SYMBOLS: tuple[str, ...] = ("circle", "square", "diamond", "triangle-up", "cross")
SERIES_DASHES: tuple[str, ...] = ("solid", "dot", "dashdot", "longdash", "longdashdot")

# ---------------------------------------------------------------------------
# Legal texts
# ---------------------------------------------------------------------------
DISCLAIMER = (
    "Fund Selector è uno strumento dimostrativo a scopo didattico. Non costituisce consulenza "
    "in materia di investimenti, né raccomandazione personalizzata, né offerta di strumenti "
    "finanziari. Le analisi si basano su dati storici provenienti da fonti pubbliche, che "
    "possono contenere errori o ritardi; i rendimenti passati non sono indicativi di quelli "
    "futuri. Il benchmark utilizzato è un proxy e non l'indice ufficiale. Le simulazioni dei "
    "costi sono basate su ipotesi illustrative. TER e altri dati anagrafici sono indicativi e "
    "vanno verificati sui documenti ufficiali (KID/prospetto)."
)

BENCHMARK_PROXY_NOTE = (
    "Il benchmark è un proxy: per gli ETF si usa un ETF di riferimento quotato, non l'indice "
    "ufficiale. Le serie total return degli indici ufficiali non sono disponibili gratuitamente; "
    "il proxy include quindi i costi e gli errori di replica dello strumento di riferimento."
)

DATA_SOURCE = "Yahoo Finance (prezzi rettificati per i dividendi)"
DATA_SOURCE_NOTE = f"Fonte: {DATA_SOURCE}"

AUTHOR = "Flavio Francesco Pugliese"
AUTHOR_LINKEDIN = "https://www.linkedin.com/in/flaviopugliese"
