"""Assisted KID reading on PDF documents generated here (fictitious product, regulated wording)."""

from __future__ import annotations

import pytest
from fpdf import FPDF

from fundselector import config
from fundselector.kid import KidError, isin_is_valid, parse_kid, read_kid
from fundselector.report import FONT_DIR

ITALIAN_KID = [
    "Documento contenente le informazioni chiave",
    "Scopo: il presente documento fornisce le informazioni chiave relative a questo prodotto "
    "d'investimento. Non si tratta di un documento promozionale.",
    "Prodotto: ETF dimostrativo azionario USA (prodotto fittizio per i test) - ISIN: IE00B5BMR087",
    "Quali sono i rischi e qual è il potenziale rendimento?",
    "Abbiamo classificato questo prodotto al livello 4 su 7, che corrisponde alla classe di "
    "rischio media.",
    "Periodo di detenzione raccomandato: 5 anni",
    "Quali sono i costi?",
    "Composizione dei costi",
]
ITALIAN_COSTS = [
    ("Costi di ingresso", "Non addebitiamo una commissione di ingresso.", "0 EUR"),
    ("Costi di uscita", "Non addebitiamo una commissione di uscita per questo prodotto.", "0 EUR"),
    (
        "Commissioni di gestione e altri costi amministrativi o di esercizio",
        "0,07% del valore dell'investimento all'anno. Si tratta di una stima basata sui costi "
        "effettivi dell'ultimo anno.",
        "7 EUR",
    ),
    (
        "Costi di transazione",
        "0,02% del valore dell'investimento all'anno. Stima dei costi sostenuti per acquistare e "
        "vendere gli investimenti sottostanti.",
        "2 EUR",
    ),
    (
        "Commissioni di performance",
        "Non si applica alcuna commissione di performance a questo prodotto.",
        "0 EUR",
    ),
]

ENGLISH_KID = [
    "Key Information Document",
    "Purpose: this document provides you with key information about this investment product.",
    "Product: Demonstration Global Equity Fund (fictitious) ISIN: LU1829220216",
    "We have classified this product as 6 out of 7, which is the second-highest risk class.",
    "Recommended holding period: 6 years",
    "Composition of costs",
]
ENGLISH_COSTS = [
    ("Entry costs", "1.50% of the amount you pay in when entering this investment.", "150 EUR"),
    ("Exit costs", "We do not charge an exit fee for this product.", "0 EUR"),
    (
        "Management fees and other administrative or operating costs",
        "1.85% of the value of your investment per year.",
        "185 EUR",
    ),
    ("Transaction costs", "-0.03% of the value of your investment per year.", "-3 EUR"),
    ("Performance fees", "0.20% of the value of your investment per year.", "20 EUR"),
]


def make_pdf(paragraphs: list[str], costs: list[tuple[str, str, str]], pages: int = 1) -> bytes:
    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.set_font("DejaVu", size=9)
    for _ in range(pages):
        pdf.add_page()
        for text in paragraphs:
            pdf.multi_cell(0, 5, text, new_x="LMARGIN", new_y="NEXT")
        with pdf.table(col_widths=(60, 90, 30), first_row_as_headings=False) as table:
            for row in costs:
                cells = table.row()
                for value in row:
                    cells.cell(value)
    return bytes(pdf.output())


def test_italian_kid_is_read() -> None:
    data = read_kid(make_pdf(ITALIAN_KID, ITALIAN_COSTS))
    assert data.language == "italiano"
    assert data.isin is not None and data.isin.value == "IE00B5BMR087"
    assert data.sri is not None and data.sri.value == 4
    assert data.entry_cost is not None and data.entry_cost.value == 0.0
    assert data.exit_cost is not None and data.exit_cost.value == 0.0
    assert data.management_fee is not None
    assert data.management_fee.value == pytest.approx(0.0007)
    assert "0,07%" in data.management_fee.excerpt
    assert data.transaction_cost is not None
    assert data.transaction_cost.value == pytest.approx(0.0002)
    assert data.performance_fee is not None and data.performance_fee.value == 0.0
    assert data.holding_period is not None and data.holding_period.value == 5
    assert data.ongoing_total == pytest.approx(0.0009)
    assert data.found == 8 and not data.warnings


def test_english_kid_with_negative_transaction_costs() -> None:
    data = read_kid(make_pdf(ENGLISH_KID, ENGLISH_COSTS))
    assert data.language == "inglese"
    assert data.isin is not None and data.isin.value == "LU1829220216"
    assert data.sri is not None and data.sri.value == 6
    assert data.entry_cost is not None and data.entry_cost.value == pytest.approx(0.015)
    assert data.exit_cost is not None and data.exit_cost.value == 0.0
    assert data.management_fee is not None
    assert data.management_fee.value == pytest.approx(0.0185)
    assert data.transaction_cost is not None
    assert data.transaction_cost.value == pytest.approx(-0.0003)
    assert data.performance_fee is not None
    assert data.performance_fee.value == pytest.approx(0.002)
    assert data.holding_period is not None and data.holding_period.value == 6


def test_missing_values_and_wrong_document_are_reported() -> None:
    text = "Relazione annuale del fondo. " * 20
    data = parse_kid(text)
    assert data.isin is None and data.management_fee is None
    assert any("non si presenta" in w for w in data.warnings)
    assert any("non trovate" in w for w in data.warnings)


def test_unreadable_files_raise_clear_errors() -> None:
    with pytest.raises(KidError, match="PDF leggibile"):
        read_kid(b"not a pdf at all")
    with pytest.raises(KidError, match="pagine"):
        read_kid(make_pdf(ITALIAN_KID, ITALIAN_COSTS, pages=7))
    blank = FPDF()
    blank.add_page()
    with pytest.raises(KidError, match="testo selezionabile"):
        read_kid(bytes(blank.output()))


def test_isin_check_digit() -> None:
    assert all(isin_is_valid(inst.isin) for inst in config.UNIVERSE)
    assert not isin_is_valid("IE00B5BMR088")  # wrong check digit
    assert not isin_is_valid("IE00B5BMR08")  # too short
