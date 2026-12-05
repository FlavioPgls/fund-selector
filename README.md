# Fund Selector

**Confronto sistematico di fondi ed ETF della stessa categoria.**
Fund Selector mette a confronto da 2 a 5 strumenti su rendimento, rischio, fedeltà al benchmark e
impatto dei costi, con metriche calcolate in modo trasparente su dati di mercato reali. Il risultato
è una scheda PDF di quattro pagine con una conclusione motivata, scritta in forma condizionale e mai come raccomandazione.

> Progetto dimostrativo a scopo didattico di [Flavio Francesco Pugliese](https://www.linkedin.com/in/flaviopugliese).
> Non costituisce consulenza in materia di investimenti (vedi [Disclaimer](#limiti-e-disclaimer)).

![Home di Fund Selector](docs/screenshots/01_home.png)

| Performance e rischio | Impatto dei costi | Vista mobile |
|---|---|---|
| ![Grafici di performance](docs/screenshots/03_performance_grafici.png) | ![Simulatore dei costi](docs/screenshots/05_costi.png) | ![Vista mobile](docs/screenshots/09_mobile_performance.png) |

Esempio di output: [scheda PDF](docs/sample_report.pdf) e [tabelle Excel](docs/sample_tables.xlsx)
generate da `scripts/make_sample_report.py` sui dati reali in cache (VWCE, ACWI, VWRL, ultimi 5 anni).

---

## Funzionalità

**Selezione**
- 7 categorie con 20 ETF/ETC quotati su Borsa Italiana, tutti verificati con almeno 3 anni di storia
  (azionario Mondo sviluppati, Mondo con emergenti, USA, Emergenti; obbligazionario governativo e
  corporate euro; oro fisico).
- Qualsiasi simbolo di Yahoo Finance aggiunto a mano, oppure un **fondo comune importato da CSV** di
  valori quota (NAV) scaricati dal sito della SGR.
- Benchmark di riferimento scelto dall'utente e dichiarato come proxy; periodo di 1, 3 o 5 anni,
  massimo comune o date personalizzate; tasso privo di rischio modificabile.

**Analisi**
- **Performance e rischio:** rendimento totale, CAGR, volatilità, Sharpe, Sortino, massimo drawdown con
  date di picco, minimo e recupero, Calmar, VaR e CVaR storici al 95%, miglior e peggior mese, quota
  di mesi positivi, con ▲/▼ sul valore migliore e peggiore. Grafici di performance cumulata
  (lineare o logaritmica), drawdown, rischio/rendimento, correlazioni, anni solari, rendimenti e
  metriche rolling.
- **Confronto con il benchmark:** tracking difference ed error, beta, alpha di Jensen, R²,
  information ratio, up/down capture; frequenza giornaliera, settimanale o mensile; regressione
  sui rendimenti mensili; comportamento nei mesi di rialzo e di ribasso.
- **Impatto dei costi:** simulatore prospettico a parità di rendimento lordo (TER, commissioni di
  sottoscrizione/rimborso e di negoziazione, spread), valore finale, costo totale, break-even e un
  confronto «fondo attivo vs ETF».

**Risultati**
- **Conclusione deterministica** e modificabile, generata con regole trasparenti a partire dai criteri
  scelti (nessun modello linguistico: stessi dati, stesso testo).
- **Scheda PDF** di 4 pagine ed **esportazione Excel** delle tabelle.
- **Scorecard illustrativa** con pesi personalizzabili e analisi di sensibilità ai pesi.
- Salvataggio e caricamento della configurazione in JSON.

## Come funziona

```mermaid
flowchart LR
    A[Yahoo Finance<br/>prezzi rettificati] --> C[(Cache CSV<br/>+ manifest)]
    B[CSV NAV<br/>caricato dall'utente] --> D
    C --> D[Validazione e<br/>allineamento sulle<br/>date comuni]
    D --> E[Metriche di<br/>rendimento e rischio]
    D --> F[Metriche relative<br/>al benchmark]
    G[Ipotesi di costo] --> H[Simulatore<br/>prospettico]
    E & F & H --> I[Conclusione<br/>a regole]
    E & F & H & I --> J[App Streamlit<br/>· PDF · Excel]
```

1. **Dati.** I prezzi rettificati per i dividendi (rendimento totale) sono scaricati da Yahoo Finance
   e salvati in `data/cache/` con un `manifest.json` (fonte, data di aggiornamento, valuta). L'app
   legge la cache e non dipende dalla rete per funzionare.
2. **Validazione.** Ogni serie è controllata: valori mancanti o non positivi, date duplicate o non
   ordinate, variazioni giornaliere superiori al 20%, interruzioni oltre 7 giorni. Le anomalie sono
   segnalate e le correzioni note sono documentate in [DECISIONS.md](DECISIONS.md).
3. **Calcolo.** Le serie sono allineate sull'intersezione delle date e i rendimenti sono calcolati una
   sola volta. Le funzioni di calcolo (`src/fundselector/`) sono pure, tipizzate e testate con
   valori calcolati a mano.
4. **Presentazione.** Interfaccia Streamlit con grafici Plotly e numeri in formato italiano; PDF con
   fpdf2 e grafici matplotlib.

## Esecuzione in locale

Requisiti: Python 3.11 o superiore (sviluppato e testato con 3.12).

```bash
git clone https://github.com/<utente>/fund-selector.git
cd fund-selector
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

L'app si apre su <http://localhost:8501>. Il pulsante **«Carica un confronto di esempio»** della
home precompila una categoria con strumenti verificati.

Per sviluppo e test:

```bash
pip install -r requirements-dev.txt
pytest            # test offline su dati sintetici etichettati
ruff check . && ruff format --check .
```

## Aggiornare i dati

La cache dell'universo curato è inclusa nel repository (aggiornata al **05/12/2026**, ultima quotazione
03/12/2026). Per scaricare i prezzi più recenti:

```bash
python scripts/refresh_data.py              # tutti gli strumenti
python scripts/refresh_data.py SWDA.MI      # solo alcuni
python scripts/make_sample_report.py        # rigenera docs/sample_report.pdf e docs/sample_tables.xlsx
```

Lo script verifica che ogni serie abbia almeno 3 anni di storia utilizzabile e sostituisce un file in
cache solo se il download riesce. Dalla pagina «Selezione e periodo» è possibile aggiornare i dati
anche dall'interfaccia.

> **Dati sintetici.** `python scripts/refresh_data.py --synthetic` genera serie artificiali per lavorare
> senza rete. In quel caso l'app mostra in ogni pagina il banner «DATI SINTETICI DI ESEMPIO» e lo
> riporta su ogni pagina del PDF. I dati inclusi nel repository sono **reali** (fonte Yahoo Finance).

## Importare un fondo da CSV

Molti fondi comuni italiani non sono su Yahoo Finance. Dalla pagina «Selezione e periodo», scheda
**«Fondo da file CSV»**, si può caricare un file di valori quota scaricato dal sito della SGR:

- due colonne: **data** e **valore quota** (eventuali altre colonne sono ignorate se l'intestazione
  permette di riconoscere quella del valore);
- separatore `;`, `,` o tabulazione; decimali con virgola o punto; date `gg/mm/aaaa` o `aaaa-mm-gg`;
- righe di commento che iniziano con `#` e riga di intestazione facoltative.

Un esempio del formato è in [`data/sample/esempio_fondo.csv`](data/sample/esempio_fondo.csv)
(**dati sintetici**, solo per mostrare il formato). I fondi importati sono indicati come «Dati forniti
dall'utente» e non sono verificati dall'app; con valori settimanali o mensili il confronto avviene a
quella frequenza.

## Struttura del repository

```
├── app.py                      # punto d'ingresso: home e navigazione
├── pages/                      # 1 Selezione · 2 Performance · 3 Benchmark · 4 Costi · 5 PDF
│                               # 6 Metodologia · 7 Scorecard (illustrativa)
├── src/fundselector/
│   ├── config.py               # universo verificato, parametri, testi fissi
│   ├── data.py                 # download, cache, validazione, import CSV, allineamento
│   ├── analysis.py             # orchestrazione: selezione -> risultati
│   ├── metrics.py              # rendimento, rischio, drawdown, VaR/CVaR, rolling
│   ├── benchmark.py            # tracking difference/error, beta, alpha, IR, capture
│   ├── costs.py                # simulatore dei costi e break-even
│   ├── conclusion.py           # conclusione deterministica
│   ├── scorecard.py            # scorecard illustrativa e sensibilità
│   ├── regimes.py              # mesi di rialzo e ribasso
│   ├── charts.py               # grafici Plotly
│   ├── report.py               # scheda PDF (fpdf2 + matplotlib)
│   ├── export.py               # esportazione Excel
│   ├── persistence.py          # configurazione JSON
│   ├── formatting.py           # numeri, percentuali, euro e date in formato italiano
│   └── ui.py                   # componenti e stato condivisi dell'interfaccia
├── scripts/                    # refresh_data.py · make_sample_report.py · take_screenshots.py
├── tests/                      # pytest (unitari, integrazione AppTest)
├── data/cache/                 # prezzi in cache + manifest.json
├── data/sample/                # CSV di esempio (sintetico)
├── docs/                       # PDF ed Excel di esempio, screenshot, testi LinkedIn
├── DECISIONS.md · PLAN.md · DEPLOY.md · LICENSE
└── requirements.txt · requirements-dev.txt · pyproject.toml
```

## Metodologia in sintesi

| Grandezza | Definizione |
|---|---|
| Rendimenti | semplici, dai prezzi rettificati (dividendi reinvestiti); mensili dai prezzi di fine mese |
| CAGR | `(P_fine / P_inizio)^(365,25 / giorni) − 1` |
| Volatilità | deviazione standard campionaria dei rendimenti × √252 (√52, √12 per dati settimanali/mensili) |
| Sharpe / Sortino | media degli extra-rendimenti rispetto al tasso privo di rischio, annualizzata, divisa per volatilità / downside deviation |
| Massimo drawdown | minimo di `P_t / max(P_s, s ≤ t) − 1`, con date di picco, minimo e recupero |
| VaR / CVaR 95% | quantile storico al 5% e media dei rendimenti oltre tale soglia |
| Tracking difference | differenza di CAGR tra strumento e benchmark |
| Tracking error | deviazione standard dei rendimenti attivi × √252 |
| Beta, alpha, R² | regressione OLS degli extra-rendimenti; alpha annualizzata |
| Up / down capture | rapporto tra medie geometriche mensili nei mesi di rialzo / ribasso del benchmark |
| Costi | simulazione mensile: TER pro rata, commissioni su ogni versamento e sul rimborso, metà spread in acquisto e in vendita |

Le formule complete, le convenzioni e le scelte di progetto sono nella pagina **«Metodologia e
limiti»** dell'app e in [DECISIONS.md](DECISIONS.md). Alcuni principi:

- **Prezzi rettificati.** Il confronto tra ETF ad accumulazione e a distribuzione è omogeneo perché
  i dividendi sono considerati reinvestiti.
- **Benchmark come proxy.** Le serie total return degli indici ufficiali non sono disponibili
  gratuitamente: il riferimento è un ETF quotato, quindi include i suoi costi e i suoi errori di replica.
- **Nessun doppio conteggio del TER.** I prezzi storici sono già al netto del TER: il simulatore dei
  costi è prospettico e confronta gli strumenti a parità di rendimento lordo ipotizzato.
- **Pari merito.** Migliore e peggiore sono determinati alla precisione mostrata; in caso di parità
  sono citati tutti gli strumenti coinvolti.

## Limiti e disclaimer

- Analisi **storica**, non previsione: i risultati dipendono dal periodo scelto.
- **Storia breve** per alcuni strumenti: il periodo comune è limitato dallo strumento più recente.
- **Distorsione da sopravvivenza:** fondi chiusi o fusi non compaiono nei dati.
- **Nessuna analisi qualitativa:** gestore, processo d'investimento, liquidità, replica fisica o
  sintetica, prestito titoli, rischio emittente e di controparte, criteri ESG.
- **Imposte non modellate** (capital gain, imposta di bollo, fiscalità dei proventi).
- **Dati gratuiti** che possono contenere errori o ritardi; ISIN, TER e indici sono indicativi
  (verificati su justETF il 05/12/2026) e vanno controllati sul KID dell'emittente.
- Il tasso privo di rischio predefinito (2,0%) è un'ipotesi segnaposto, modificabile.

> **Disclaimer.** Fund Selector è uno strumento dimostrativo a scopo didattico. Non costituisce
> consulenza in materia di investimenti, né raccomandazione personalizzata, né offerta di strumenti
> finanziari. Le analisi si basano su dati storici provenienti da fonti pubbliche, che possono
> contenere errori o ritardi; i rendimenti passati non sono indicativi di quelli futuri. Il benchmark
> utilizzato è un proxy e non l'indice ufficiale. Le simulazioni dei costi sono basate su ipotesi
> illustrative. TER e altri dati anagrafici sono indicativi e vanno verificati sui documenti
> ufficiali (KID/prospetto).

## Stack

Python 3.12 · Streamlit · pandas · NumPy · SciPy · Plotly · yfinance · fpdf2 · matplotlib ·
openpyxl · pytest (152 test, copertura 96%) · ruff · GitHub Actions.

## Roadmap

- Serie total return degli indici ufficiali come benchmark, ove disponibili con licenza adeguata.
- Lettura assistita del KID (TER, costi di transazione, indicatore di rischio).
- Modellazione delle imposte italiane su plusvalenze e proventi.
- Analisi su finestre multiple (rolling) per la conclusione, oltre al periodo selezionato.
- Universo più ampio con aggiornamento automatico programmato della cache.

## Licenza

[MIT](LICENSE).

## Autore

**Flavio Francesco Pugliese** — [linkedin.com/in/flaviopugliese](https://www.linkedin.com/in/flaviopugliese)
