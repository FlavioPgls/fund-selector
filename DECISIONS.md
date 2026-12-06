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

---

## Versione 1.1

### D-21 — Indice ufficiale come benchmark: S&P 500 Total Return in euro
- **Data:** 05/12/2026
- **Scelta:** oltre all'ETF proxy, l'utente può scegliere come benchmark un indice ufficiale. Su Yahoo Finance l'unica serie total return utilizzabile è `^SP500TR` (S&P 500, dividendi **lordi** reinvestiti, in dollari, dal 1988): è convertita in euro con `EURUSD=X` (valore in euro = valore in dollari / cambio; nei giorni senza cambio vale l'ultimo disponibile). È possibile anche importare un indice da CSV dichiarandone tipo (total return netto, lordo, di prezzo) e valuta (EUR, USD, GBP, CHF, JPY).
- **Verifica (05/12/2026):** `^SP500NTR` (S&P 500 Net TR) restituisce una sola quotazione; gli indici MSCI disponibili (`^990100-USD-STRD`) sono di prezzo, senza dividendi; altri indici total return provati non restituiscono dati.
- **Motivo:** con l'indice la tracking difference misura l'effetto complessivo di TER, costi di transazione, ritenute sui dividendi e prestito titoli, che il proxy non può mostrare. Risultato sui dati reali (5 anni): CSSPX −0,28%, VUAA −0,27%, SPXS −0,06% annuo.
- **Avvertenze dichiarate:** con un indice lordo la tracking difference include la ritenuta del 15% sui dividendi USA (il 15% del rendimento da dividendi: circa 0,2 punti l'anno con dividendi all'1,3%); un indice di prezzo non è omogeneo con i prezzi rettificati e l'app lo segnala.
- **Alternative scartate:** indici MSCI di prezzo (escludono i dividendi: lo scarto conterrebbe l'intero rendimento da dividendi); dati a pagamento o con licenza non compatibile con un repository pubblico.

### D-22 — Chiusure non sincrone: rilevamento e tracking difference per regressione
- **Data:** 05/12/2026
- **Problema:** l'S&P 500 chiude alle 22:00 italiane, gli ETF di Milano alle 17:30. Sui rendimenti giornalieri (5 anni) il tracking error risultava intorno al 18% e il beta intorno a 0,4 per tutti e tre gli ETF sull'S&P 500: misuravano lo sfasamento degli orari, non la replica. Anche su rendimenti mensili il tracking error resta dominato dai prezzi del primo e dell'ultimo giorno.
- **Scelta:** uno strumento è considerato non sincrono quando la correlazione tra il suo rendimento e quello del giorno precedente del benchmark (o viceversa) supera 0,15 (sui dati reali: 0,27–0,28 tra gli ETF e l'indice, 0,01 tra CSSPX e SPXS). In quel caso: tracking error e information ratio «n.d.»; beta, alpha e R² su rendimenti mensili (beta 0,98, R² 0,92); accanto alla tracking difference una **stima per regressione** della pendenza di `ln(P_str/P_bmk)` sul tempo, riportata come `(1 + CAGR_bmk)(e^k − 1)`, che usa tutte le osservazioni (CSSPX −0,31%, VUAA −0,32%, SPXS −0,11%); performance relativa mostrata come media mobile di circa un mese.
- **Alternative scartate:** spostare di un giorno la serie dell'indice (introduce l'errore opposto nei giorni di forte movimento); mostrare comunque il tracking error giornaliero (numero fuorviante).

### D-23 — VUAA.MI: dati usati dal 01/02/2020
- **Data:** 05/12/2026
- **Scelta:** `reliable_from = 01/02/2020` per VUAA.MI.
- **Motivo:** confrontando le variazioni giornaliere con la mediana degli altri ETF della stessa categoria (scarti superiori al 4%), la serie Yahoo mostra un salto del −9,8% il 16/01/2020 senza riscontro negli altri ETF sull'S&P 500 e, nel 2019, prezzi spesso fermi. Lo stesso controllo sugli altri strumenti ha trovato solo due picchi rientrati il giorno dopo su SWRD.MI (marzo 2020), lasciati invariati perché non alterano rendimenti e rischio in modo apprezzabile.

### D-24 — Fiscalità italiana semplificata nel simulatore dei costi
- **Data:** 05/12/2026
- **Scelta:** opzione (disattivata per default) che applica le regole per una persona fisica residente in regime amministrato: aliquota effettiva `26% × (1 − w) + 12,5% × w`, con `w` quota in titoli di Stato white list (default 100% per gli ETF governativi euro, 0% per gli altri, modificabile); proventi pagati mensilmente, tassati e reinvestiti al netto pagando metà spread; plusvalenza tassata alla vendita finale sul controvalore meno il costo fiscale (versamenti con commissioni più proventi reinvestiti), minusvalenze non compensate; imposta di bollo 0,20% annuo calcolata mensilmente come prelievo dalla posizione, con riduzione proporzionale del costo fiscale. L'impatto dei costi e quello delle imposte sono riportati separatamente.
- **Motivo:** per un investitore italiano la differenza tra accumulazione e distribuzione, e tra ETF azionari e governativi, dipende in buona parte dalle imposte. Esempio (10.000 € senza versamenti, 20 anni, 5% lordo, TER 0,14% per entrambi): con proventi dell'1,3% annuo (VWRL negli ultimi 12 mesi) lo strumento a distribuzione arriva a 20.395 € contro 20.823 € e richiede 0,13 punti di rendimento lordo annuo in più per pareggiare quello ad accumulazione; con proventi del 2% ne servono 0,20.
- **Limiti dichiarati:** nessun regime dichiarativo o gestito, nessun credito d'imposta né compensazione di minusvalenze pregresse; il bollo è in realtà addebitato sul conto. Le stime non sostituiscono la verifica con l'intermediario.

### D-25 — Rendimento da proventi degli ultimi 12 mesi
- **Data:** 05/12/2026
- **Scelta:** `refresh_data.py` salva nel manifest la somma delle distribuzioni per quota degli ultimi 365 giorni (`history["Dividends"]` di yfinance) divisa per l'ultimo prezzo di chiusura, e il numero di distribuzioni. Il valore precompila la colonna «Proventi» solo per gli strumenti a distribuzione ed è presentato come dato storico.
- **Motivo:** è un dato osservabile e verificabile; un rendimento atteso dei proventi sarebbe una previsione.

### D-26 — Lettura assistita del KID
- **Data:** 05/12/2026
- **Scelta:** l'utente carica il PDF del KID; il testo è estratto con `pypdf` (nuova dipendenza, puro Python) e analizzato con espressioni regolari sulle diciture previste dal Regolamento delegato UE 2017/653, in italiano e in inglese. L'ISIN è validato con la cifra di controllo e confrontato con l'anagrafica; ogni valore è mostrato con il passaggio da cui è letto; i valori fuori da intervalli plausibili sono scartati; la ricerca di ogni voce si ferma all'etichetta successiva per non prendere il valore di un'altra riga. Il file è elaborato in memoria, non salvato.
- **Motivo:** il KID è la fonte ufficiale dei costi; una lettura assistita e verificabile riduce gli errori di trascrizione senza nascondere il documento all'utente.
- **Alternative scartate:** download automatico dei KID dai siti degli emittenti (URL instabili, termini d'uso diversi per emittente); OCR per i documenti scansionati (dipendenze di sistema non disponibili su Streamlit Cloud).

### D-27 — Robustezza rispetto al periodo
- **Data:** 05/12/2026
- **Scelta:** indipendentemente dal periodo scelto, le misure principali sono ripetute sull'intera storia comune: finestre di 1, 3, 5 e 10 anni che terminano all'ultima data (più il massimo comune se aggiunge almeno sei mesi; una finestra è disponibile se la storia la copre a meno di 7 giorni), anni solari completi, finestre mobili di 36 mesi sui prezzi di fine mese. Primati alla precisione mostrata (coerente con D-12), primi posti condivisi divisi in parti uguali (coerente con D-20). La conclusione ha una sezione dedicata e, se il primato cambia tra le finestre, invita alla cautela.
- **Motivo:** un confronto su un solo periodo può essere deciso da pochi mesi; mostrare se la classifica regge su orizzonti diversi è il controllo più semplice contro conclusioni dipendenti dalla data di inizio.

### D-28 — Aggiornamento automatico della cache con GitHub Actions
- **Data:** 05/12/2026
- **Scelta:** workflow pianificato ogni sabato alle 06:00 UTC (avviabile anche a mano) che scarica i dati, blocca la pubblicazione se il manifest contiene serie non provenienti da Yahoo Finance, esegue i test e fa commit di `data/cache/` solo se è cambiata.
- **Motivo:** la cache versionata (D-06) resta la fonte dell'app, ma non invecchia; i controlli impediscono di pubblicare dati sintetici o un'app con test rotti.
- **Limiti:** GitHub disattiva i workflow pianificati dopo 60 giorni senza attività; Yahoo può limitare le richieste dai server di GitHub (in quel caso resta la cache precedente).

### D-29 — Scheda PDF sempre di quattro pagine
- **Data:** 05/12/2026
- **Scelta:** la pagina 4 (conclusione modificabile, note, metodologia, avvertenze, disclaimer) è composta prima su un documento di prova e usa la dimensione del testo più grande, fra sei livelli predefiniti, che la mantiene su una pagina; il grafico dei costi a pagina 3 si riduce in altezza invece di aggiungere una pagina; a pagina 1 la guida alla lettura compare solo se c'è spazio e le note sui dati sono al massimo cinque. Un test verifica le quattro pagine nel caso più pesante (cinque strumenti con fiscalità).
- **Motivo:** con la sezione di robustezza e le note sull'indice il testo può superare lo spazio disponibile; il brief richiede una scheda di quattro pagine.

### D-30 — Disclaimer invariato con il benchmark su indice
- **Data:** 05/12/2026
- **Scelta:** il testo del disclaimer resta quello richiesto dal brief, parola per parola, compresa la frase sul benchmark proxy. Quando l'utente sceglie l'indice ufficiale, l'app e la scheda PDF lo indicano esplicitamente e precisano che il disclaimer descrive la configurazione predefinita.
- **Motivo:** il disclaimer è un testo obbligatorio e non va modificato; la precisazione evita che il lettore riceva informazioni contraddittorie.

## Versione 1.2

### D-31 — Coerenza tra strumenti e benchmark (R² mensile)
- **Data:** 06/12/2026
- **Scelta:** per ogni strumento l'app calcola l'R² dei rendimenti mensili rispetto al benchmark (il quadrato della correlazione, almeno sei mesi di dati). Sotto 0,5 lo segnala nelle note sui dati (per prime, quindi anche nella scheda PDF), nella pagina del benchmark e sotto la tabella delle metriche relative del PDF; lo esclude dai segni ▲/▼ delle metriche relative e dal criterio «Fedeltà al benchmark» della conclusione.
- **Motivo:** con strumenti di mercati diversi (prova con SMH e IBIT nella categoria «Oro fisico», benchmark SGLD: R² mensile 0,00 e 0,01) tracking error, beta e capture ratio venivano mostrati e classificati come se misurassero la fedeltà a un indice comune. Gli strumenti dell'universo verificato hanno un R² mensile di almeno 0,88 rispetto al benchmark della categoria (06/12/2026), quindi la soglia non li tocca.
- **Alternative scartate:** bloccare l'analisi (il confronto tra mercati diversi resta legittimo per rendimento e rischio); R² sui rendimenti giornalieri (falsato dagli orari di chiusura diversi, D-22).

### D-32 — Periodo più lungo della storia comune
- **Data:** 06/12/2026
- **Scelta:** se un periodo predefinito (1, 3 o 5 anni) supera di oltre 31 giorni la storia comune, l'app lo segnala indicando la durata effettiva e lo strumento la cui serie inizia per ultima; la nota sulla data di inizio personalizzata indica lo stesso strumento.
- **Motivo:** l'analisi «5 anni» con IBIT copriva 2,9 anni senza avviso.

### D-33 — Ticker aggiunti dall'utente: profilo Yahoo e quotazione USA
- **Data:** 06/12/2026
- **Scelta:** per i ticker aggiunti a mano l'app legge da Yahoo Finance emittente (`fundFamily`) e TER (`netExpenseRatio`, in percentuale: scartato se fuori da 0–5%) e li mostra come «Yahoo Finance, non verificato»; il TER precompila il simulatore dei costi ed entra nel criterio dei costi con questa indicazione. Borsa e tipo di strumento (`exchangeName`, `instrumentType`) arrivano con i prezzi, senza richieste in più. Gli ETF quotati su una borsa statunitense sono segnalati: di norma sono domiciliati negli USA e privi del KID PRIIPs. La nota sotto l'anagrafica descrive solo le fonti effettivamente presenti (justETF, Yahoo Finance, CSV) e cita gli ETC solo se ne è selezionato uno.
- **Motivo:** emittente e TER erano «n.d.» anche quando la fonte li pubblica, e la nota attribuiva a justETF dati non verificati. La lettura del profilo richiede una seconda richiesta a Yahoo, fatta solo per i ticker dell'utente; se fallisce restano i prezzi.

### D-34 — Dati sintetici con un fattore comune per categoria
- **Data:** 06/12/2026
- **Scelta:** nei dati sintetici di test (sempre etichettati «DATI SINTETICI DI ESEMPIO») gli strumenti della stessa categoria condividono un fattore di mercato e differiscono per una componente propria di piccola volatilità.
- **Motivo:** con serie indipendenti il controllo D-31 avrebbe segnalato come incoerenti anche strumenti della stessa categoria; i dati sintetici devono comportarsi come quelli reali nei tratti che l'app verifica.
