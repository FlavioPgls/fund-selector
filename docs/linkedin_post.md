# Testi per LinkedIn e CV

Testi pronti da copiare. Prima di pubblicare sostituisci i segnaposto `<link app>` e `<link GitHub>`
con gli indirizzi reali (vedi `DEPLOY.md`).

---

## (a) Descrizione per la sezione «In evidenza»

**Fund Selector — confronto sistematico di fondi ed ETF**

Applicazione web in Python che confronta da 2 a 5 fondi o ETF della stessa categoria su rendimento,
rischio, fedeltà al benchmark e impatto dei costi, con dati di mercato reali e formule dichiarate.
Produce una scheda PDF di quattro pagine con una conclusione motivata e i limiti dell'analisi.
Progetto dimostrativo a scopo didattico. <link app>

---

## (b) Bozza di post (1.074 caratteri senza i link; limite 1.200)

Ho pubblicato Fund Selector, un progetto personale per confrontare in modo sistematico fondi ed ETF
della stessa categoria.

Cosa fa: si scelgono da 2 a 5 strumenti e un benchmark, e l'app calcola metriche di rendimento e
rischio (CAGR, volatilità, Sharpe, drawdown, VaR), metriche relative al benchmark (tracking error,
beta, capture ratio) e l'impatto dei costi nel tempo con un simulatore prospettico. Il risultato è
una scheda PDF con una conclusione generata da regole trasparenti, sempre accompagnata dai numeri.

Dati: prezzi rettificati per i dividendi di ETF quotati su Borsa Italiana (fonte Yahoo Finance), più
la possibilità di importare i valori quota di un fondo comune da CSV.

Limiti, dichiarati anche nell'app: è un'analisi storica e non una previsione, il benchmark è un ETF
usato come proxy dell'indice, le imposte non sono modellate e mancano gli aspetti qualitativi
(gestore, processo, rischio di controparte).

Stack: Python, pandas, Streamlit, Plotly, pytest.

Strumento dimostrativo, non costituisce consulenza.
App: <link app> · Codice: <link GitHub>

---

## (c) Due righe per il CV (sezione Progetti)

**Fund Selector** (Python, pandas, Streamlit) — App web per il confronto di fondi ed ETF su
rendimento, rischio, benchmark e costi, con dati di mercato reali e scheda PDF generata automaticamente.
Metriche validate con test automatici (pytest, CI su GitHub Actions); metodologia e limiti documentati.
