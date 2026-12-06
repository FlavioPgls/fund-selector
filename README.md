# Fund Selector

[![Test](https://github.com/FlavioPgls/fund-selector/actions/workflows/ci.yml/badge.svg)](https://github.com/FlavioPgls/fund-selector/actions/workflows/ci.yml)
[![Aggiornamento dati](https://github.com/FlavioPgls/fund-selector/actions/workflows/refresh-data.yml/badge.svg)](https://github.com/FlavioPgls/fund-selector/actions/workflows/refresh-data.yml)
[![Apri l'app](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://fund-selector.streamlit.app)

**Confronto sistematico di fondi ed ETF della stessa categoria.**
Fund Selector mette a confronto da 2 a 5 strumenti su rendimento, rischio, fedeltà al benchmark e
impatto dei costi, con metriche calcolate in modo trasparente su dati di mercato reali. Il risultato
è una scheda PDF di quattro pagine con una conclusione motivata, scritta in forma condizionale e mai come raccomandazione.

**Prova l'app online:** <https://fund-selector.streamlit.app>

> Progetto dimostrativo a scopo didattico di [Flavio Francesco Pugliese](https://www.linkedin.com/in/flaviopugliese).
> Non costituisce consulenza in materia di investimenti (vedi [Disclaimer](#limiti-e-disclaimer)).

![Home di Fund Selector](docs/screenshots/01_home.png)

| Performance e rischio | Impatto dei costi | Vista mobile |
|---|---|---|
| ![Grafici di performance](docs/screenshots/03_performance_grafici.png) | ![Simulatore dei costi](docs/screenshots/05_costi.png) | ![Vista mobile](docs/screenshots/09_mobile_performance.png) |

| Robustezza rispetto al periodo | Confronto con l'indice S&P 500 TR | Costi con fiscalità italiana |
|---|---|---|
| ![Robustezza su più finestre](docs/screenshots/10_robustezza.png) | ![Metriche rispetto all'indice ufficiale](docs/screenshots/11_benchmark_indice.png) | ![Simulatore con imposte](docs/screenshots/12_costi_fiscalita.png) |

Esempi di output generati da `scripts/make_sample_report.py` sui dati reali in cache (ultimi 5 anni):
- [scheda PDF](docs/sample_report.pdf) e [tabelle Excel](docs/sample_tables.xlsx): VWCE, ACWI e VWRL
  con benchmark proxy e impostazioni predefinite;
- [scheda PDF](docs/sample_report_sp500_index.pdf): CSSPX, VUAA e SPXS rispetto all'indice
  ufficiale S&P 500 Total Return convertito in euro, con la fiscalità italiana nel simulatore.

---

## Funzionalità

**Selezione**
- 7 categorie con 20 ETF/ETC quotati su Borsa Italiana, tutti verificati con almeno 3 anni di storia
  (azionario Mondo sviluppati, Mondo con emergenti, USA, Emergenti; obbligazionario governativo e
  corporate euro; oro fisico).
- Qualsiasi simbolo di Yahoo Finance aggiunto a mano, oppure un **fondo comune importato da CSV** di
  valori quota (NAV) scaricati dal sito della SGR. Per i simboli aggiunti a mano l'app legge da
  Yahoo emittente e TER (indicati come non verificati) e segnala gli ETF quotati negli USA, di norma
  privi del KID PRIIPs.
- **Benchmark** a scelta: ETF di riferimento della categoria (proxy dichiarato), **indice ufficiale**
  total return convertito in euro (S&P 500 TR) oppure un indice importato da CSV con la sua valuta;
  periodo di 1, 3 o 5 anni, massimo comune o date personalizzate; tasso privo di rischio modificabile.

**Analisi**
- **Performance e rischio:** rendimento totale, CAGR, volatilità, Sharpe, Sortino, massimo drawdown con
  date di picco, minimo e recupero, Calmar, VaR e CVaR storici al 95%, miglior e peggior mese, quota
  di mesi positivi, con ▲/▼ sul valore migliore e peggiore. Grafici di performance cumulata
  (lineare o logaritmica), drawdown, rischio/rendimento, correlazioni, anni solari, rendimenti e
  metriche rolling.
- **Robustezza rispetto al periodo:** CAGR, volatilità e Sharpe su finestre di 1, 3, 5 e 10 anni,
  primati negli anni solari completi e quota di finestre mobili di 3 anni in cui ciascuno strumento
  è in testa: la conclusione dichiara se il primato dipende dal periodo scelto.
- **Confronto con il benchmark:** tracking difference ed error, beta, alpha di Jensen, R²,
  information ratio, up/down capture; frequenza giornaliera, settimanale o mensile; regressione
  sui rendimenti mensili; comportamento nei mesi di rialzo e di ribasso. Con l'indice ufficiale,
  che chiude a New York, l'app rileva le **chiusure non sincrone**, stima la tracking difference per
  regressione e non mostra metriche giornaliere dominate dallo sfasamento degli orari. Se il
  benchmark spiega meno di metà della variabilità di uno strumento (**R² mensile sotto 0,5**), l'app
  lo segnala e non usa quello strumento per giudicare la fedeltà al benchmark.
- **Impatto dei costi:** simulatore prospettico a parità di rendimento lordo (TER, commissioni di
  sottoscrizione/rimborso e di negoziazione, spread), valore finale, costo totale, break-even e un
  confronto «fondo attivo vs ETF».
- **Fiscalità italiana (opzionale):** 26% o 12,5% sulla quota in titoli di Stato white list,
  tassazione dei proventi distribuiti, plusvalenza alla vendita, imposta di bollo dello 0,20%;
  impatto dei costi e impatto delle imposte separati.
- **Lettura assistita del KID:** caricando il PDF del KID l'app estrae ISIN (verificato), indicatore
  di rischio, costi di ingresso/uscita, commissioni di gestione, costi di transazione e di
  performance, ciascuno con il passaggio del documento da cui è stato letto, e li applica al
  simulatore.

**Risultati**
- **Conclusione deterministica** e modificabile, generata con regole trasparenti a partire dai criteri
  scelti (nessun modello linguistico: stessi dati, stesso testo).
- **Scheda PDF** di 4 pagine ed **esportazione Excel** delle tabelle.
- **Scorecard illustrativa** con pesi personalizzabili e analisi di sensibilità ai pesi.
- Salvataggio e caricamento della configurazione in JSON.
- **Dati aggiornati ogni settimana** da un workflow GitHub Actions, con verifica della fonte e test
  prima della pubblicazione.

## Come funziona

```mermaid
flowchart LR
    W[GitHub Actions<br/>ogni sabato] --> A
    A[Yahoo Finance<br/>ETF · indici · cambi] --> C[(Cache CSV<br/>+ manifest)]
    B[CSV NAV o indice<br/>caricato dall'utente] --> D
    C --> D[Validazione,<br/>conversione in euro,<br/>date comuni]
    D --> E[Metriche di<br/>rendimento e rischio]
    D --> F[Metriche relative<br/>al benchmark]
    D --> R[Robustezza<br/>su più finestre]
    K[KID in PDF] --> G
    G[Ipotesi di costo<br/>e fiscalità] --> H[Simulatore<br/>prospettico]
    E & F & R & H --> I[Conclusione<br/>a regole]
    E & F & R & H & I --> J[App Streamlit<br/>· PDF · Excel]
```

1. **Dati.** I prezzi rettificati per i dividendi (rendimento totale) sono scaricati da Yahoo Finance
   e salvati in `data/cache/` con un `manifest.json` (fonte, data di aggiornamento, valuta, proventi
   degli ultimi 12 mesi). Indici e serie in valuta estera sono convertiti in euro con i cambi di
   Yahoo Finance. L'app legge la cache e non dipende dalla rete per funzionare.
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
git clone https://github.com/FlavioPgls/fund-selector.git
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

La cache dell'universo curato (20 ETF/ETC, l'indice S&P 500 TR e quattro tassi di cambio) è inclusa
nel repository (aggiornata al **05/12/2026**, ultima quotazione 04/12/2026). Il workflow
[`refresh-data.yml`](.github/workflows/refresh-data.yml) la aggiorna ogni sabato mattina: scarica i
dati, verifica che provengano tutti da Yahoo Finance, esegue i test e fa commit solo se qualcosa è
cambiato. Si può avviare anche a mano da **Actions → Aggiornamento dati → Run workflow**. Per
aggiornare in locale:

```bash
python scripts/refresh_data.py              # tutti gli strumenti
python scripts/refresh_data.py SWDA.MI      # solo alcuni
python scripts/make_sample_report.py        # rigenera i PDF e l'Excel di esempio in docs/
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

Lo stesso modulo accetta anche la serie di un **indice** (total return netto, lordo o di prezzo)
da usare come benchmark, con la sua valuta: se non è in euro viene convertita con il cambio di
Yahoo Finance.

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
│   ├── benchmark.py            # tracking difference/error, beta, alpha, IR, capture, asincronia
│   ├── robustness.py           # finestre 1-10 anni, anni solari, rolling 3 anni
│   ├── costs.py                # simulatore dei costi, fiscalità italiana e break-even
│   ├── kid.py                  # lettura assistita del KID (PRIIPs)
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
├── .github/workflows/          # ci.yml (lint e test) · refresh-data.yml (dati settimanali)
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
| Tracking difference stimata | pendenza della regressione di `ln(P_str / P_bmk)` sul tempo, riportata in termini annui (indice o chiusure non sincrone) |
| Tracking error | deviazione standard dei rendimenti attivi × √252 (non stimato con chiusure non sincrone) |
| Beta, alpha, R² | regressione OLS degli extra-rendimenti; alpha annualizzata |
| Up / down capture | rapporto tra medie geometriche mensili nei mesi di rialzo / ribasso del benchmark |
| Costi | simulazione mensile: TER pro rata, commissioni su ogni versamento e sul rimborso, metà spread in acquisto e in vendita |
| Imposte (opzionali) | 26% × (1 − w) + 12,5% × w su proventi e plusvalenza finale; bollo 0,20% annuo; minusvalenze non compensate |
| Robustezza | primato per CAGR e Sharpe su ogni finestra; anni solari completi; finestre mobili di 36 mesi |

Le formule complete, le convenzioni e le scelte di progetto sono nella pagina **«Metodologia e
limiti»** dell'app e in [DECISIONS.md](DECISIONS.md). Alcuni principi:

- **Prezzi rettificati.** Il confronto tra ETF ad accumulazione e a distribuzione è omogeneo perché
  i dividendi sono considerati reinvestiti.
- **Benchmark: proxy o indice.** Per la maggior parte delle categorie la serie total return
  dell'indice non è disponibile gratuitamente: il riferimento predefinito è un ETF quotato, quindi
  include i suoi costi e i suoi errori di replica. Per l'azionario USA è disponibile l'S&P 500 TR
  (dividendi lordi): la tracking difference include allora anche la ritenuta sui dividendi.
- **Nessun doppio conteggio del TER.** I prezzi storici sono già al netto del TER: il simulatore dei
  costi è prospettico e confronta gli strumenti a parità di rendimento lordo ipotizzato.
- **Pari merito.** Migliore e peggiore sono determinati alla precisione mostrata; in caso di parità
  sono citati tutti gli strumenti coinvolti.

## Limiti e disclaimer

- Analisi **storica**, non previsione: i risultati dipendono dal periodo scelto.
- **Storia breve** per alcuni strumenti: il periodo comune è limitato dallo strumento più recente
  (l'app indica quale, se il periodo scelto non è coperto per intero).
- **Distorsione da sopravvivenza:** fondi chiusi o fusi non compaiono nei dati.
- **Nessuna analisi qualitativa:** gestore, processo d'investimento, liquidità, replica fisica o
  sintetica, prestito titoli, rischio emittente e di controparte, criteri ESG.
- **Fiscalità semplificata** (persona fisica, regime amministrato): non considera regime
  dichiarativo, crediti d'imposta, compensazione delle minusvalenze; non sostituisce la verifica con
  l'intermediario.
- **Lettura del KID automatica:** può sbagliare con layout non standard; ogni valore va controllato
  sul passaggio citato.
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
openpyxl · pypdf · pytest (206 test, copertura 96%) · ruff · GitHub Actions.

## Roadmap

Realizzati nella versione 1.1: indice ufficiale come benchmark, lettura assistita del KID,
fiscalità italiana, robustezza su più finestre, aggiornamento automatico della cache. Nella
versione 1.2: controllo di coerenza tra strumenti e benchmark, avviso sul periodo più lungo della
storia disponibile, emittente e TER da Yahoo per i simboli aggiunti a mano, segnalazione degli ETF
quotati negli USA.

- Indici total return netti per le altre categorie (MSCI, Bloomberg), con una fonte dati che ne
  consenta l'uso.
- Regime dichiarativo e compensazione delle minusvalenze nel simulatore fiscale.
- Tracking error calcolato sul NAV ufficiale degli ETF invece che sui prezzi di borsa.
- Universo più ampio (azionario Europa, small cap, obbligazionario globale coperto).

## Licenza

[MIT](LICENSE).

## Autore

**Flavio Francesco Pugliese** — [linkedin.com/in/flaviopugliese](https://www.linkedin.com/in/flaviopugliese)
