# Registro delle decisioni

Ogni voce riporta data, scelta, motivo e alternative scartate.

---

### D-01 — Versione di Python: 3.12
- **Data:** 05/12/2026
- **Scelta:** Python 3.12 in un ambiente virtuale `.venv` creato con `uv`.
- **Motivo:** il Python di sistema è 3.9 (troppo vecchio); 3.12 è già installato tramite `uv`, è stabile e supportato da Streamlit Community Cloud.
- **Alternative scartate:** 3.13 (meno collaudato con alcune dipendenze scientifiche), 3.11 (richiedeva un download aggiuntivo senza benefici).

### D-02 — Dati di mercato reali disponibili
- **Data:** 05/12/2026
- **Scelta:** i dati vengono scaricati da Yahoo Finance tramite `yfinance` (verificato il 05/12/2026). Non è necessario il dataset sintetico per l'app; i dati sintetici sono usati **solo nei test automatici** (che non devono richiedere rete).
- **Motivo:** la rete è raggiungibile e tutti i ticker dell'universo finale restituiscono almeno 3 anni di storia.

### D-03 — Sostituzioni nell'universo dei ticker
- **Data:** 05/12/2026
- **Verifica:** ogni ticker candidato è stato interrogato su Yahoo Finance (storia minima 3 anni). Anagrafica (ISIN, TER, indice, politica dei proventi, replica, domicilio) verificata sulle schede justETF (`justetf.com/it/etf-profile.html?isin=…`) il 05/12/2026.

| Categoria | Candidato | Esito | Sostituto | Motivo |
|---|---|---|---|---|
| Azionario Mondo Sviluppati | HMWO.MI | nessun dato su Yahoo ("quote not found") | **SWRD.MI** (SPDR MSCI World, Acc) | stesso indice MSCI World, storia dal 2019 |
| Azionario Mondo (incl. Emergenti) | SPYY.MI | nessun dato su Yahoo | **ACWI.MI** (Amundi MSCI ACWI Swap, Acc) | stesso indice di SPYY (MSCI ACWI); replica sintetica, utile per mostrare la differenza di costi |
| Azionario Mondo (incl. Emergenti) | — | aggiunto | **VWRL.MI** (Vanguard FTSE All-World, Dist) | stesso indice di VWCE ma a distribuzione: mostra perché servono i rendimenti totali |
| Oro fisico | 4GLD.MI | nessun dato su Yahoo (4GLD è quotato su Xetra) | **PHAU.MI** (WisdomTree Physical Gold) | ETC su oro fisico, storia dal 2009 |
| Obbligazionario Corporate Euro | SEUC.MI | dati presenti, ma lo strumento è "SPDR Bloomberg **0-3 Year** Euro Corporate Bond" | **XBLC.MI** (Xtrackers EUR Corporate Bond 1C) | un indice a breve scadenza (duration molto più bassa) non è omogeneo con un indice corporate su tutte le scadenze: il confronto sarebbe fuorviante |
| Obbligazionario Corporate Euro | — | aggiunto | **VECP.MI** (Vanguard EUR Corporate Bond, Dist) | terzo strumento sullo stesso indice Bloomberg Euro Corporate |
| Obbligazionario Governativo Euro | — | aggiunto | **VGEA.MI** (Vanguard EUR Eurozone Government Bond, Acc) | terzo strumento della categoria. Scartato VETY.MI (classe a distribuzione): l'ISIN ipotizzato corrispondeva in realtà alla classe ad accumulazione (VGEA), quindi si è preferito lo strumento con ISIN verificato |

Tutti gli altri candidati (SWDA, XDWD, VWCE, CSSPX, VUAA, SPXS, EIMI, VFEM, XMME, SEGA, XGLE, IEAC, SGLD) sono stati verificati.

### D-04 — Inizio "affidabile" delle serie con anomalie note
- **Data:** 05/12/2026
- **Scelta:** in `config.py` alcuni strumenti hanno un campo `reliable_from`; i dati precedenti vengono esclusi e l'esclusione è dichiarata nell'app.
  - **SPXS.MI**: tra il 29/09/2014 e il 07/08/2017 la serie Yahoo contiene 311 variazioni giornaliere > 20% (prezzi che oscillano di un fattore ~125, chiaramente errori di unità di quotazione). Serie usata dal 01/09/2017.
  - **SEGA.MI, XGLE.MI**: buchi di più di 7 giorni fino a inizio 2013. Serie usate dal 01/02/2013.
  - **XBLC.MI**: buchi di più di 7 giorni fino a febbraio 2016. Serie usata dal 01/03/2016.
- **Motivo:** dati palesemente errati renderebbero inutilizzabili volatilità, drawdown e VaR sul periodo "massimo comune".
- **Alternative scartate:** correzione automatica dei prezzi (fattore 125) — non verificabile senza una seconda fonte; eliminazione degli strumenti — perdita di confronti utili.
- Per i ticker personalizzati e i CSV la validazione segnala comunque salti > 20% e buchi > 7 giorni, senza correggerli.

### D-05 — Prezzi rettificati per i rendimenti totali
- **Data:** 05/12/2026
- **Scelta:** si usa la serie `Close` di `yfinance` con `auto_adjust=True` (prezzo rettificato per dividendi e frazionamenti).
- **Motivo:** per un ETF a distribuzione il prezzo "grezzo" scende allo stacco della cedola; senza rettifica il rendimento sarebbe sottostimato e il confronto con un ETF ad accumulazione sarebbe distorto.
- **Limite:** la rettifica di Yahoo presuppone il reinvestimento del dividendo lordo alla data di stacco; le imposte non sono considerate.

### D-06 — Cache dei dati in CSV con manifest, versionata per l'universo curato
- **Data:** 05/12/2026
- **Scelta:** una serie per file in `data/cache/<ticker>.csv` e un `manifest.json` con data/ora di aggiornamento, fonte (`yahoo`/`synthetic`), valuta e nome. La cache dell'universo curato **è versionata** nel repository; i ticker personalizzati finiscono in `data/cache/custom/`, ignorata da git.
- **Motivo:** l'app pubblicata su Streamlit Community Cloud deve funzionare anche se Yahoo limita le richieste dai server cloud. CSV è leggibile e verificabile (il "campione" versionato citato nel brief).
- **Alternative scartate:** parquet (meno trasparente da ispezionare), nessuna cache versionata (app vuota se Yahoo non risponde).

### D-07 — Tasso privo di rischio di default: 2,0%
- **Data:** 05/12/2026
- **Scelta:** 2,0% annuo, modificabile, presentato come **ipotesi segnaposto** e non come tasso di mercato corrente.
- **Motivo:** è richiesto dal brief; un valore fisso e dichiarato rende i risultati riproducibili. L'utente è invitato ad aggiornarlo (es. rendimento dei BOT a 12 mesi o €STR).

### D-08 — Grafici del PDF con matplotlib (non kaleido)
- **Data:** 05/12/2026
- **Scelta:** i grafici dell'app sono Plotly; quelli del PDF sono generati con matplotlib (stessi colori e stili).
- **Motivo:** Plotly ≥ 6 richiede kaleido ≥ 1, che a sua volta richiede un browser Chrome installato: fragile in locale e su Streamlit Community Cloud. Matplotlib è puramente Python, headless e fornisce anche il font DejaVu Sans (Unicode, simbolo €) usato da fpdf2.

### D-09 — Libreria PDF: fpdf2
- **Data:** 05/12/2026
- **Scelta:** `fpdf2`.
- **Motivo:** API semplice, tabelle native, nessuna dipendenza di sistema. ReportLab è più potente ma più verboso per un documento di 4 pagine.

### D-10 — Versione di Python per il deploy: `.python-version`
- **Data:** 05/12/2026
- **Scelta:** file `.python-version` con `3.12` invece di `runtime.txt`.
- **Motivo:** Streamlit Community Cloud fa scegliere la versione di Python nelle impostazioni avanzate dell'app e non legge `runtime.txt` (che appartiene ad altre piattaforme); `.python-version` è letto da `uv`/`pyenv` in locale. La versione va comunque selezionata al primo deploy (vedi `DEPLOY.md`).

### D-11 — Lunghezza delle righe: E501 ignorata in ruff
- **Data:** 05/12/2026
- **Scelta:** `ruff format` (line-length 100) impone la lunghezza del codice; la regola E501 è disattivata.
- **Motivo:** molte stringhe sono testi in italiano per l'interfaccia e il PDF: spezzarle a forza le renderebbe meno leggibili da rivedere senza alcun beneficio.

### D-12 — Pari merito alla precisione mostrata
- **Data:** 05/12/2026
- **Scelta:** migliore/peggiore (▲/▼ nelle tabelle, frasi della conclusione) sono determinati **dopo l'arrotondamento al numero di decimali mostrato**; in caso di pari merito tutti gli strumenti in parità sono evidenziati e citati («VWCE e VWRL»). Se tutti i valori coincidono non si evidenzia nulla.
- **Motivo:** con dati reali capitano valori praticamente identici (es. Sharpe 0,6839 e 0,6831, oppure due ETF con lo stesso TER): indicare un solo «migliore» sulla base di cifre non mostrate sarebbe fuorviante per il lettore.

### D-13 — Navigazione con `st.navigation`
- **Data:** 05/12/2026
- **Scelta:** `app.py` definisce le pagine con `st.navigation`/`st.Page` (sezioni Analisi, Risultati, Informazioni); i file restano in `pages/` con i nomi del brief.
- **Motivo:** consente la home come funzione, titoli e icone in italiano e un ordine esplicito; lo stato persistente usa chiavi `p_*` perché le chiavi dei widget vengono rimosse quando si cambia pagina.

### D-14 — Pagina aggiuntiva per la scorecard (STRETCH)
- **Data:** 05/12/2026
- **Scelta:** la scorecard illustrativa è una pagina a sé (`pages/7_Scorecard_Illustrativa.py`) invece di una sezione della pagina 5.
- **Motivo:** la pagina 5 resta dedicata alla scheda PDF; la scorecard ha molti controlli (pesi, metodo, sensibilità) e un avviso esplicito che non si tratta di una raccomandazione.

### D-15 — Frequenza dei rendimenti per il tracking error
- **Data:** 05/12/2026
- **Scelta:** la pagina del benchmark consente di calcolare le metriche relative su rendimenti giornalieri (default), settimanali o mensili.
- **Motivo:** su prezzi di chiusura di borsa il tracking error giornaliero include rumore di mercato (spread, prezzi non sincronizzati) e risulta più alto di quello pubblicato sul NAV; le frequenze più basse lo attenuano. Il PDF usa la frequenza giornaliera e lo dichiara.

### D-16 — Fonte dei dati anagrafici
- **Data:** 05/12/2026
- **Scelta:** ISIN, TER, indice, politica dei proventi e replica sono stati verificati sulle schede justETF il 05/12/2026 e sono sempre etichettati come «indicativi, da verificare sul KID».
- **Motivo:** il TER può cambiare nel tempo e il KID è il documento ufficiale; l'app non scarica i KID.

### D-17 — Impaginazione della scheda PDF
- **Data:** 05/12/2026
- **Scelta:** figure matplotlib a dimensione fissa (`layout="constrained"`, nessun ritaglio `bbox_inches`), titoli dei grafici scritti nel font del documento e legende fuori dall'area dei dati; break-even mostrato come «riferimento» per lo strumento (o gli strumenti) con il valore finale più alto.
- **Motivo:** il ritaglio automatico cambiava le proporzioni e provocava sovrapposizioni; le legende interne coprivano parte delle serie e le etichette nel grafico rischio/rendimento si sovrapponevano quando due strumenti erano molto vicini.

### D-18 — Screenshot con Playwright, dipendenza facoltativa
- **Data:** 05/12/2026
- **Scelta:** `scripts/take_screenshots.py` usa Playwright con il Chrome installato nel sistema (`channel="chrome"`); Playwright **non** è in `requirements.txt` né in `requirements-dev.txt` (va installato a parte solo per rigenerare gli screenshot).
- **Motivo:** è uno strumento di documentazione, non serve né all'app né ai test; evita di scaricare un browser in CI e su Streamlit Cloud.

### D-19 — Titolo e legenda dei grafici Plotly in un unico blocco
- **Data:** 05/12/2026
- **Scelta:** nei grafici con più serie il titolo è il titolo della legenda (sopra le voci), invece di un titolo separato.
- **Motivo:** su schermi stretti la legenda va a capo su più righe; con titolo e legenda separati si sovrapponevano. Così il blocco spinge in basso l'area del grafico e resta leggibile anche da mobile.

### D-20 — Pari merito nella scorecard
- **Data:** 05/12/2026
- **Scelta:** posizioni a pari merito con lo stesso numero (1°, 1°, 3°); nella frequenza del primo posto un primo posto condiviso è diviso in parti uguali.
- **Motivo:** coerenza con D-12: due ETF con lo stesso TER non devono risultare 1° e 2° sul criterio «Costi».
