# Testi per LinkedIn e CV

Testi pronti da copiare. Prima di pubblicare sostituisci il segnaposto `<link app>` con l'indirizzo dell'app su Streamlit
Community Cloud (vedi `DEPLOY.md`).

---

## (a) Descrizione per la sezione «In evidenza»

**Fund Selector — confronto sistematico di fondi ed ETF**

Applicazione web in Python che confronta da 2 a 5 fondi o ETF della stessa categoria su rendimento,
rischio, fedeltà al benchmark e impatto dei costi, con dati di mercato reali e formule dichiarate.
Confronta gli ETF anche con l'indice ufficiale, include la fiscalità italiana e legge i costi dal KID.
Produce una scheda PDF di quattro pagine con una conclusione motivata e i limiti dell'analisi.
Progetto dimostrativo a scopo didattico. <link app>

---

## (b) Bozza di post (1.041 caratteri senza i link; limite 1.200)

Ho pubblicato Fund Selector, un progetto personale per confrontare in modo sistematico fondi ed ETF
della stessa categoria.

Cosa fa: si scelgono da 2 a 5 strumenti e un benchmark (un ETF proxy o, per l'S&P 500, l'indice
ufficiale convertito in euro) e l'app calcola rendimento e rischio, fedeltà al benchmark e impatto
dei costi, anche al netto delle imposte italiane. Verifica se la classifica regge su periodi diversi
e legge i costi direttamente dal KID. Il risultato è una scheda PDF con una conclusione generata da
regole trasparenti, sempre accompagnata dai numeri.

Dati: prezzi rettificati di ETF quotati su Borsa Italiana (Yahoo Finance), aggiornati ogni settimana
in automatico, più i valori quota di un fondo comune da CSV.

Limiti, dichiarati anche nell'app: è un'analisi storica e non una previsione, la fiscalità è
semplificata e mancano gli aspetti qualitativi (gestore, processo, rischio di controparte).

Stack: Python, pandas, Streamlit, Plotly, pytest, GitHub Actions.

Strumento dimostrativo, non costituisce consulenza.
App: <link app> · Codice: https://github.com/FlavioPgls/fund-selector

---

## (c) Due righe per il CV (sezione Progetti)

**Fund Selector** (Python, pandas, Streamlit) — App web per il confronto di fondi ed ETF su
rendimento, rischio, benchmark, costi e imposte, con dati di mercato reali aggiornati in automatico
e scheda PDF generata dall'app. Metriche validate con test automatici (pytest, CI su GitHub Actions);
metodologia e limiti documentati.
