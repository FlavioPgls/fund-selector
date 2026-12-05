"""Assisted reading of a PRIIPs KID (Key Information Document) uploaded by the user.

The KID is the official pre-contractual document of a fund or ETF (Reg. UE 1286/2014 and
Reg. delegato UE 2017/653). Its layout varies by issuer, but some sentences are
prescribed by the regulation and are almost identical everywhere, in Italian and in
English. This module extracts the text with ``pypdf`` and looks for those sentences:

* ISIN (validated with its check digit);
* summary risk indicator (SRI, 1-7);
* entry and exit costs, management fees and other administrative or operating costs,
  transaction costs, performance fees (percentages);
* recommended holding period.

Every value comes with the text excerpt it was read from, so that the user can check
it: the extraction is an aid, not a substitute for reading the document.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from fundselector.data import DataError

MAX_PAGES = 6  # a KID has at most three A4 pages; anything longer is not a KID
WINDOW = 260  # characters after a label in which its value is searched
CONTEXT = 110  # characters of context shown to the user


class KidError(DataError):
    """The uploaded file cannot be read as a KID."""


@dataclass(frozen=True)
class Extracted:
    """One value read from the KID, with the excerpt that supports it."""

    value: float | int | str
    excerpt: str


@dataclass
class KidData:
    """Values found in a KID (``None`` when not found)."""

    language: str
    isin: Extracted | None = None
    sri: Extracted | None = None
    entry_cost: Extracted | None = None
    exit_cost: Extracted | None = None
    management_fee: Extracted | None = None
    transaction_cost: Extracted | None = None
    performance_fee: Extracted | None = None
    holding_period: Extracted | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def ongoing_total(self) -> float | None:
        """Management fees plus transaction costs (yearly), when the first is available."""
        if self.management_fee is None:
            return None
        extra = float(self.transaction_cost.value) if self.transaction_cost else 0.0
        return float(self.management_fee.value) + extra

    @property
    def found(self) -> int:
        return sum(
            v is not None
            for v in (
                self.isin,
                self.sri,
                self.entry_cost,
                self.exit_cost,
                self.management_fee,
                self.transaction_cost,
                self.performance_fee,
                self.holding_period,
            )
        )


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------
def pdf_text(content: bytes) -> str:
    """Extract and normalise the text of a PDF (whitespace collapsed, hyphens joined)."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise KidError("Il PDF è protetto da password: carica una versione non protetta.")
        if len(reader.pages) > MAX_PAGES:
            raise KidError(
                f"Il file ha {len(reader.pages)} pagine: un KID ne ha al massimo tre. Verifica di "
                "aver caricato il KID e non il prospetto o la relazione annuale."
            )
        raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    except KidError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError) as exc:
        raise KidError("Il file non è un PDF leggibile.") from exc
    text = normalise(raw)
    if len(text) < 200:
        raise KidError(
            "Il PDF non contiene testo selezionabile (probabilmente è una scansione): non è "
            "possibile leggerlo in modo automatico."
        )
    return text


def normalise(raw: str) -> str:
    """Join hyphenated line breaks, unify apostrophes and collapse whitespace."""
    text = raw.replace("\u00ad", "").replace("\u2019", "'").replace("\u00a0", " ")
    text = text.replace("\u2212", "-").replace("\u2013", "-")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------
_ISIN = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b")
_PERCENT = re.compile(r"(?<![\d.,])(-?\s?\d{1,2}(?:[.,]\d{1,4})?)\s?%")


def isin_is_valid(isin: str) -> bool:
    """Check the ISIN check digit (Luhn algorithm on the letters converted to numbers)."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return False
    digits = "".join(str(int(c, 36)) for c in isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return (10 - total % 10) % 10 == int(isin[-1])


def _excerpt(text: str, start: int, end: int) -> str:
    left = max(0, start - 20)
    right = min(len(text), max(end, start + CONTEXT))
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return prefix + text[left:right].strip() + suffix


def _to_float(token: str) -> float:
    return float(token.replace(" ", "").replace(",", "."))


def _cost_after(
    text: str, labels: tuple[str, ...], zero_markers: tuple[str, ...], limit: float
) -> Extracted | None:
    """First percentage within ``WINDOW`` characters after one of ``labels``.

    When no percentage follows but the excerpt says the cost is not charged, returns 0.
    Values outside ``[-limit, limit]`` are rejected as implausible.
    """
    lowered = text.lower()
    for label in labels:
        for match in re.finditer(re.escape(label.lower()), lowered):
            window_end = min(len(text), match.end() + WINDOW)
            window = text[match.end() : window_end]
            # stop at the next cost label, so that a value is never borrowed from another row
            cut = len(window)
            for other in _ALL_COST_LABELS:
                if other.lower() == label.lower():
                    continue
                pos = window.lower().find(other.lower())
                if 0 <= pos < cut:
                    cut = pos
            window = window[:cut]
            pct = _PERCENT.search(window)
            if pct:
                value = _to_float(pct.group(1))
                if abs(value) <= limit:
                    return Extracted(
                        value / 100.0, _excerpt(text, match.start(), match.end() + pct.end())
                    )
            lowered_window = window.lower()
            if any(marker in lowered_window for marker in zero_markers):
                return Extracted(0.0, _excerpt(text, match.start(), match.end() + len(window)))
    return None


ENTRY_LABELS = ("Costi di ingresso", "Entry costs")
EXIT_LABELS = ("Costi di uscita", "Exit costs")
MANAGEMENT_LABELS = (
    "Commissioni di gestione e altri costi amministrativi o di esercizio",
    "Management fees and other administrative or operating costs",
    "Spese correnti",  # UCITS KIID used until 2022
    "Ongoing charges",
)
TRANSACTION_LABELS = ("Costi di transazione", "Transaction costs")
PERFORMANCE_LABELS = ("Commissioni di performance", "Commissioni di rendimento", "Performance fees")
_ALL_COST_LABELS = (
    *ENTRY_LABELS,
    *EXIT_LABELS,
    *MANAGEMENT_LABELS,
    *TRANSACTION_LABELS,
    *PERFORMANCE_LABELS,
)
ZERO_MARKERS = (
    "non addebitiamo",
    "non si applica",
    "nessuna commissione",
    "non è prevista",
    "non sono previste",
    "we do not charge",
    "no performance fee",
    "there is no",
    "not applicable",
)


def parse_kid(text: str) -> KidData:
    """Extract the regulated fields from the normalised text of a KID."""
    lowered = text.lower()
    italian = sum(lowered.count(w) for w in (" che ", " della ", " costi ", " prodotto "))
    english = sum(lowered.count(w) for w in (" the ", " this ", " costs ", " product "))
    data = KidData(language="italiano" if italian >= english else "inglese")
    if "documento contenente le informazioni chiave" not in lowered and (
        "key information document" not in lowered
    ):
        data.warnings.append(
            "Il documento non si presenta come «Documento contenente le informazioni chiave» "
            "(KID): verifica di aver caricato il file corretto."
        )

    for match in _ISIN.finditer(text):
        if isin_is_valid(match.group(1)):
            data.isin = Extracted(match.group(1), _excerpt(text, match.start(), match.end()))
            break

    sri = re.search(
        r"(?:livello|classe(?: di rischio)?|as|class)\s+([1-7])\s+(?:su|out of|di)\s+7",
        text,
        flags=re.IGNORECASE,
    )
    if sri:
        data.sri = Extracted(int(sri.group(1)), _excerpt(text, sri.start(), sri.end()))

    data.entry_cost = _cost_after(text, ENTRY_LABELS, ZERO_MARKERS, 10.0)
    data.exit_cost = _cost_after(text, EXIT_LABELS, ZERO_MARKERS, 10.0)
    data.management_fee = _cost_after(text, MANAGEMENT_LABELS, (), 5.0)
    data.transaction_cost = _cost_after(text, TRANSACTION_LABELS, ZERO_MARKERS, 3.0)
    data.performance_fee = _cost_after(text, PERFORMANCE_LABELS, ZERO_MARKERS, 5.0)

    period = re.search(
        r"(?:periodo di detenzione raccomandato|recommended holding period)\D{0,40}?(\d{1,2})\s*"
        r"(anni|anno|years|year)",
        text,
        flags=re.IGNORECASE,
    )
    if period:
        data.holding_period = Extracted(
            int(period.group(1)), _excerpt(text, period.start(), period.end())
        )

    if data.management_fee is None:
        data.warnings.append(
            "Commissioni di gestione non trovate: il layout del documento potrebbe non essere "
            "standard. Inserisci il valore a mano leggendo la sezione «Quali sono i costi?»."
        )
    if data.management_fee is not None and "Spese correnti" in data.management_fee.excerpt:
        data.warnings.append(
            "Il documento sembra un KIID UCITS precedente al 2023 («spese correnti»): verifica "
            "che sia la versione più recente."
        )
    return data


def read_kid(content: bytes) -> KidData:
    """Read a KID from the bytes of an uploaded PDF."""
    return parse_kid(pdf_text(content))
