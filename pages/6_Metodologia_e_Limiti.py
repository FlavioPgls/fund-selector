"""Page 6 — data sources, formulas, conventions, limits and legal disclaimer."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import bootstrap  # noqa: F401
from fundselector import config, ui
from fundselector.formatting import fmt_date, fmt_ter

ui.page_header(
    "Metodologia e limiti",
    "Da dove vengono i dati, come sono calcolate le metriche e che cosa l'analisi non può dire.",
)

st.header("1. Fonti dei dati")
st.markdown(
    f"""
- **Prezzi di mercato**: Yahoo Finance, tramite la libreria open source `yfinance`, per gli ETF/ETC
  quotati su Borsa Italiana (suffisso `.MI`). {ui.data_status_text()}.
- **Fondi comuni**: molti fondi italiani non sono su Yahoo Finance; possono essere importati da un
  file CSV di valori quota (NAV) scaricato dal sito della SGR. Questi strumenti sono indicati come
  *{config.USER_DATA_LABEL}* e non sono verificati dall'applicazione.
- **Anagrafica** (ISIN, TER, indice, politica dei proventi, replica): verificata sulle schede
  justETF il 05/12/2026; resta **indicativa** e va controllata sul KID/prospetto dell'emittente.
- **Limiti delle fonti gratuite**: possibili errori, ritardi, buchi nelle serie, prezzi di chiusura
  non sincronizzati tra strumenti. L'app valida ogni serie (valori mancanti, prezzi non positivi,
  date duplicate o non ordinate, variazioni giornaliere superiori al 20%, interruzioni oltre 7
  giorni) e segnala ciò che trova.
"""
)

with st.expander("Universo verificato e correzioni documentate", icon=":material/fact_check:"):
    rows = [
        {
            "Categoria": i.category,
            "Ticker": i.ticker,
            "Nome": i.name,
            "ISIN": i.isin,
            "TER": fmt_ter(i.ter),
            "Proventi": i.distribution,
            "Replica": i.replication,
            "Dati usati dal": fmt_date(i.reliable_from) if i.reliable_from else "inizio storia",
        }
        for i in config.UNIVERSE
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, height="content")
    st.markdown(
        """
Sostituzioni rispetto ai ticker candidati (dettagli in `DECISIONS.md`): HMWO.MI, SPYY.MI e 4GLD.MI
non restituiscono dati su Yahoo Finance e sono stati sostituiti da SWRD.MI, ACWI.MI e PHAU.MI;
SEUC.MI è un ETF corporate a **0-3 anni**, non omogeneo con un indice su tutte le scadenze, ed è
stato sostituito da XBLC.MI. Per SPXS.MI la serie Yahoo contiene errori di quotazione fino ad
agosto 2017 (prezzi che oscillano di un fattore ~125): è usata dal 01/09/2017. Per SEGA, XGLE e
XBLC i primi anni contengono buchi di oltre una settimana e sono esclusi.
"""
    )

st.header("2. Prezzi rettificati, accumulazione e distribuzione")
st.markdown(
    """
Un ETF **ad accumulazione** reinveste i dividendi nel patrimonio: il prezzo li incorpora. Un ETF **a
distribuzione** li paga ai sottoscrittori: allo stacco il prezzo scende dell'importo distribuito.
Confrontare i prezzi «grezzi» penalizzerebbe quindi gli strumenti a distribuzione. Per questo
l'app usa i **prezzi rettificati** (rendimento totale), che ipotizzano il reinvestimento dei
proventi alla data di stacco: il confronto tra le due politiche diventa omogeneo. La rettifica non
tiene conto delle imposte sui proventi.
"""
)

st.header("3. Periodo comune e rendimenti")
st.markdown(
    """
Le serie sono allineate sull'**intersezione delle date di negoziazione** (calendario comune) e il
periodo scelto (1, 3, 5 anni, massimo comune o date personalizzate) è applicato a questo calendario.
I rendimenti semplici sono calcolati una sola volta e riutilizzati: giornalieri tra osservazioni
consecutive e mensili dai prezzi di fine mese (sono esclusi il primo mese, che fa da base, e
l'ultimo se incompleto). Se un fondo da CSV ha valori settimanali o mensili, il confronto avviene a
quella frequenza e le annualizzazioni usano il numero effettivo di osservazioni per anno.
Con un periodo comune inferiore a 12 mesi le metriche annualizzate sono segnalate come poco affidabili.
"""
)

st.header("4. Formule")
st.markdown(
    "Notazione: $P_t$ prezzo, $r_t$ rendimento del periodo, $m$ periodi per anno (252 per dati giornalieri), $r_f$ tasso privo di rischio annuo ipotizzato e $r_{f,p} = (1+r_f)^{1/m} - 1$ la sua quota per periodo."
)
formulas = [
    ("Rendimento totale", r"R = \frac{P_T}{P_0} - 1"),
    (
        "CAGR (tempo di calendario)",
        r"\text{CAGR} = \left(\frac{P_T}{P_0}\right)^{365{,}25 / \text{giorni}} - 1",
    ),
    ("Volatilità annualizzata", r"\sigma = \text{dev.std}(r_t)\,\sqrt{m}"),
    (
        "Sharpe ratio",
        r"S = \frac{\overline{(r_t - r_{f,p})}\; m}{\text{dev.std}(r_t - r_{f,p})\,\sqrt{m}}",
    ),
    (
        "Sortino ratio",
        r"\text{Sortino} = \frac{\overline{(r_t - r_{f,p})}\; m}{\sqrt{\tfrac{1}{N}\sum \min(r_t - r_{f,p}, 0)^2}\,\sqrt{m}}",
    ),
    (
        "Drawdown e massimo drawdown",
        r"DD_t = \frac{P_t}{\max_{s \le t} P_s} - 1, \qquad MDD = \min_t DD_t",
    ),
    ("Calmar ratio", r"\text{Calmar} = \frac{\text{CAGR}}{|MDD|}"),
    (
        "VaR e CVaR storici al 95%",
        r"\text{VaR} = q_{5\%}(r_t), \qquad \text{CVaR} = \mathbb{E}[\,r_t \mid r_t \le \text{VaR}\,]",
    ),
    (
        "Tracking difference (annua)",
        r"TD = \text{CAGR}_{\text{strumento}} - \text{CAGR}_{\text{benchmark}}",
    ),
    ("Tracking error (annuo)", r"TE = \text{dev.std}(r_t - b_t)\,\sqrt{m}"),
    (
        "Beta, alpha di Jensen, R²",
        r"r_t - r_{f,p} = \alpha + \beta\,(b_t - r_{f,p}) + \varepsilon_t, \qquad \alpha_{\text{annuo}} = \alpha\, m",
    ),
    ("Information ratio", r"IR = \frac{\overline{(r_t - b_t)}\; m}{TE}"),
    (
        "Up / down capture (mensili)",
        r"UC = \frac{\bar g_{\text{str}}(b>0)}{\bar g_{\text{bmk}}(b>0)}, \quad DC = \frac{\bar g_{\text{str}}(b<0)}{\bar g_{\text{bmk}}(b<0)}, \quad \bar g = \Big(\prod (1+r)\Big)^{1/n} - 1",
    ),
]
for name, latex in formulas:
    left, right = st.columns([1, 2.4])
    left.markdown(f"**{name}**")
    right.latex(latex)
st.caption(
    "Deviazione standard campionaria (n−1). VaR con interpolazione lineare tra le osservazioni ordinate; "
    "VaR e CVaR sono riportati come rendimenti (negativi) del periodo di osservazione."
)

st.header("5. Il benchmark è un proxy")
st.markdown(
    f"""
{config.BENCHMARK_PROXY_NOTE} Di conseguenza la tracking difference misura lo scarto **rispetto a
un altro ETF**, non rispetto all'indice: due ETF ottimi sullo stesso indice mostreranno scarti
piccoli tra loro, ma entrambi possono avere una tracking difference negativa verso l'indice.
Il tracking error calcolato sui **prezzi di chiusura giornalieri** di borsa include anche il
«rumore» di mercato (spread, orario dell'ultimo scambio, prezzi non sincronizzati) e risulta più
alto di quello pubblicato dagli emittenti, calcolato sul NAV: per questo la pagina del benchmark
permette di usare rendimenti settimanali o mensili.
"""
)

st.header("6. Simulatore dei costi: nessun doppio conteggio")
st.markdown(
    """
I prezzi storici di ETF e fondi sono **già al netto del TER**, prelevato giorno per giorno dal
patrimonio. Applicare di nuovo il TER ai rendimenti storici significherebbe contarlo due volte.
Il simulatore è quindi **prospettico e deterministico**: tutti gli strumenti partono dallo stesso
rendimento lordo ipotizzato (default 5% annuo, ipotesi illustrativa e non previsione) e si
differenziano solo per i costi:

- TER prelevato pro rata ogni mese: $1-(1-\\text{TER})^{1/12}$ del patrimonio;
- commissione di sottoscrizione su ogni versamento e di rimborso sul valore finale;
- commissione fissa di negoziazione per ogni acquisto (iniziale e mensile) e per la vendita finale;
- metà dello spread denaro-lettera pagata in acquisto e metà in vendita.

Con tutti i costi a zero il risultato coincide con la formula dell'interesse composto (verificato
dai test automatici). Il **costo totale** è la differenza tra il valore finale senza costi e quello
netto: include le commissioni pagate e il rendimento che avrebbero generato. Il **break-even** è il
rendimento lordo annuo aggiuntivo necessario a uno strumento più caro per pareggiare il valore finale
del più conveniente. **Le imposte non sono modellate** (capital gain, imposta di bollo, regime
fiscale dei proventi).
"""
)

st.header("7. Conclusione e scorecard")
st.markdown(
    """
La conclusione è generata con **regole deterministiche** (nessun modello linguistico): per ogni
criterio individua il valore migliore e il peggiore e li riporta con i numeri, in forma condizionale.
Stessi dati, stesso testo: ogni frase è verificabile. Non viene mai indicato un «vincitore assoluto»
né una raccomandazione di acquisto. La scorecard con pesi personalizzabili è un **esercizio
illustrativo** che mostra quanto il risultato dipenda dai pesi scelti.
"""
)

st.header("8. Limiti dell'analisi")
st.markdown(
    """
- **Analisi storica, non previsione**: i risultati dipendono dal periodo; un altro periodo può dare
  conclusioni diverse. I rendimenti passati non sono indicativi di quelli futuri.
- **Storia breve** per alcuni strumenti: il periodo comune è limitato dallo strumento più recente.
- **Distorsione da sopravvivenza**: i fondi chiusi o fusi non compaiono, quindi l'universo
  disponibile appare migliore della media storica.
- **Nessuna analisi qualitativa**: gestore e team, processo d'investimento, liquidità e dimensione
  del fondo, replica fisica o sintetica, prestito titoli, rischio emittente e di controparte
  (rilevante per ETF swap ed ETC), criteri ESG, fiscalità.
- **Valuta**: gli strumenti sono quotati in euro, ma l'esposizione valutaria sottostante (es. dollaro
  per l'azionario USA e l'oro) resta e incide su rendimento e rischio.
- **Dati gratuiti**: possibili errori o ritardi; le anomalie note sono documentate e gestite.
"""
)

st.header("9. Avvertenze legali")
ui.disclaimer_box()
st.caption(
    f"Progetto di {config.AUTHOR} · codice sorgente con licenza MIT · "
    f"[LinkedIn]({config.AUTHOR_LINKEDIN})"
)
