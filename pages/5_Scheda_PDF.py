"""Page 5 — deterministic conclusion (editable), PDF sheet and Excel export."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime

import streamlit as st

import bootstrap  # noqa: F401
from fundselector import config, ui
from fundselector.conclusion import CRITERIA, build_conclusion, inputs_from_analysis
from fundselector.export import build_workbook
from fundselector.report import ReportInputs, build_report

logger = logging.getLogger(__name__)

ui.page_header(
    "Scheda PDF",
    "Una conclusione motivata, generata con regole trasparenti e modificabile prima del download.",
)
result = ui.require_analysis()
ui.analysis_context(result)
state = st.session_state

common = ui.cost_common_from_state()
rows = ui.cost_rows_from_state(result)
taxed = ui.cost_tax_from_state()
cost_table, sims, assumptions, missing_ter = ui.compute_costs(result, common, rows, taxed)
cost_paths = {label: sims[label].path for label in result.labels}

st.subheader("1. Criteri e conclusione")
criteria = st.multiselect(
    "Criteri da considerare nella conclusione",
    CRITERIA,
    default=list(CRITERIA),
    help="La conclusione descrive, per ciascun criterio, lo strumento migliore e il peggiore con i numeri.",
)
if not criteria:
    st.warning("Seleziona almeno un criterio.")
    st.stop()
ordered = tuple(c for c in CRITERIA if c in criteria)
conclusion = build_conclusion(
    inputs_from_analysis(result, cost_table, assumptions, ordered, taxed=taxed)
)
auto_text = conclusion.to_text()
text_key = "w_conclusion_" + hashlib.sha1(auto_text.encode()).hexdigest()[:12]
if text_key not in state:
    state[text_key] = auto_text


def reset_text() -> None:
    state[text_key] = auto_text


st.caption(
    "Testo generato in modo deterministico dai numeri delle pagine precedenti (stessi dati → stesso "
    "testo). Puoi modificarlo e integrarlo: il PDF userà la versione qui sotto."
)
st.text_area("Conclusione (modificabile)", key=text_key, height=420)
st.button("Ripristina il testo generato", on_click=reset_text, icon=":material/restart_alt:")
if missing_ter:
    st.warning(
        f"TER non disponibile per {', '.join(missing_ter)}: nei costi è considerato pari a 0. "
        "Inseriscilo nella pagina Costi per un confronto corretto."
    )
if "p_cost_common" not in state:
    st.caption(
        f"Costi calcolati con le ipotesi predefinite ({assumptions}); modificabili nella pagina Costi."
    )

state.setdefault("p_notes", "")
notes = st.text_area(
    "Note personali (facoltative)",
    value=state["p_notes"],
    height=110,
    placeholder="Es. contesto del cliente, verifiche qualitative da svolgere, fonti consultate…",
)
state["p_notes"] = notes

# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
st.subheader("2. Scheda PDF")
st.markdown(
    "Quattro pagine: **(1)** sintesi e strumenti confrontati · **(2)** metriche e grafici di "
    "performance, drawdown e rischio/rendimento · **(3)** confronto con il benchmark e impatto dei "
    "costi · **(4)** conclusione, metodologia in sintesi, limiti e disclaimer."
)
if result.uses_synthetic:
    st.warning(f"La scheda riporterà in modo visibile la dicitura «{config.SYNTHETIC_LABEL}».")

signature = hashlib.sha1(
    (result.selection.cache_key() + state[text_key] + notes + assumptions).encode()
).hexdigest()
if st.button("Genera la scheda PDF", type="primary", icon=":material/picture_as_pdf:"):
    try:
        with st.spinner("Impaginazione della scheda…"):
            pdf_bytes = build_report(
                ReportInputs(
                    result=result,
                    conclusion_text=state[text_key],
                    notes=notes,
                    cost_table=cost_table,
                    cost_assumptions=assumptions,
                    cost_paths=cost_paths,
                    generated_at=datetime.now(),
                    taxed=taxed,
                )
            )
    except Exception:
        logger.exception("PDF generation failed")
        st.error(
            "Non è stato possibile generare il PDF. Riprova; se il problema persiste, riduci il testo."
        )
    else:
        state["pdf_bytes"], state["pdf_signature"] = pdf_bytes, signature

if state.get("pdf_signature") == signature and state.get("pdf_bytes"):
    file_name = f"fund_selector_{datetime.now():%Y%m%d}.pdf"
    st.download_button(
        "Scarica la scheda PDF",
        state["pdf_bytes"],
        file_name=file_name,
        mime="application/pdf",
        icon=":material/download:",
    )
    st.caption(f"PDF pronto ({len(state['pdf_bytes']) / 1024:.0f} KB).")
elif state.get("pdf_bytes"):
    st.caption("La selezione o il testo sono cambiati: genera di nuovo la scheda per aggiornarla.")

# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
st.subheader("3. Esportazione in Excel")
st.caption(
    "Anagrafica, metriche, benchmark, rendimenti per anno, costi e serie base 100 in un file "
    ".xlsx con formati numerici (le percentuali restano numeri, utilizzabili nei calcoli)."
)
st.download_button(
    "Scarica le tabelle in Excel",
    build_workbook(result, cost_table, assumptions, taxed=taxed),
    file_name=f"fund_selector_{datetime.now():%Y%m%d}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    icon=":material/table_view:",
)

st.divider()
ui.disclaimer_box()
