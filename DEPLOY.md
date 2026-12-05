# Pubblicazione su Streamlit Community Cloud

Guida passo passo per mettere online Fund Selector gratuitamente su
[Streamlit Community Cloud](https://streamlit.io/cloud).

## 1. Prerequisiti

- Un account GitHub e un account Streamlit Community Cloud (accesso con GitHub).
- Il repository **pubblico** su GitHub con il contenuto di questa cartella, inclusa la cache dei dati
  in `data/cache/` (i CSV e `manifest.json` sono versionati di proposito: vedi sotto).

```bash
git remote add origin https://github.com/<utente>/fund-selector.git
git push -u origin main
git push origin v1.0          # facoltativo: pubblica anche il tag di rilascio
```

## 2. Prima di pubblicare: dati aggiornati

```bash
python scripts/refresh_data.py          # scarica i prezzi più recenti da Yahoo Finance
python scripts/make_sample_report.py    # rigenera PDF ed Excel di esempio in docs/
pytest                                  # opzionale: verifica che tutto sia verde
git add data/cache docs && git commit -m "chore(data): refresh market data cache" && git push
```

Controlla che l'output di `refresh_data.py` non riporti errori e che l'app **non** mostri il banner
«DATI SINTETICI DI ESEMPIO».

## 3. Creazione dell'app

1. Su <https://share.streamlit.io> scegli **Create app → Deploy a public app from GitHub**.
2. Compila:
   - **Repository:** `<utente>/fund-selector`
   - **Branch:** `main`
   - **Main file path:** `app.py`
   - **App URL:** ad esempio `fund-selector` (diventa `https://fund-selector.streamlit.app`)
3. Apri **Advanced settings** e seleziona **Python 3.12** (la versione non si può cambiare dopo il
   deploy senza ricreare l'app). Non servono *secrets*.
4. Premi **Deploy**. Il primo avvio installa `requirements.txt` e richiede qualche minuto.

Il tema (colori, font) è letto da `.streamlit/config.toml`, già incluso.

## 4. Gestione della cache dei dati

- L'app legge i prezzi da `data/cache/` e **non ha bisogno della rete** per funzionare: per questo la
  cache è versionata. I server cloud condivisi vengono spesso limitati da Yahoo Finance, quindi è
  meglio non dipendere dal download a ogni avvio.
- Il pulsante «Aggiorna i dati da Yahoo Finance» della pagina di selezione funziona anche nel cloud,
  ma i file scaricati vivono solo finché il container resta attivo (il file system di Community Cloud
  non è persistente): al riavvio l'app torna alla cache del repository.
- Per aggiornare in modo permanente i dati pubblicati: esegui `refresh_data.py` in locale, fai commit
  e push. Streamlit Cloud ridistribuisce l'app automaticamente a ogni push sul branch.
- I ticker personalizzati scaricati dagli utenti finiscono in `data/cache/custom/` (ignorata da git).

## 5. Problemi comuni

| Sintomo | Causa probabile | Soluzione |
|---|---|---|
| `ModuleNotFoundError` all'avvio | dipendenza mancante o versione di Python diversa | verifica che `requirements.txt` sia nella radice del repo e che l'app usi Python 3.12; poi **Reboot app** |
| Pagine vuote o errore «file non trovato» | *Main file path* sbagliato | deve essere esattamente `app.py` |
| «Impossibile scaricare i dati… servizio temporaneamente limitato» | Yahoo Finance limita le richieste dal cloud | usa la cache versionata; aggiorna i dati in locale e fai push |
| Banner «DATI SINTETICI DI ESEMPIO» online | in cache ci sono serie sintetiche (`--synthetic`) | esegui `python scripts/refresh_data.py` in locale, commit e push |
| Date dei dati vecchie | cache non aggiornata da tempo | vedi punto 2 |
| L'app va in sospensione | le app gratuite inattive vengono messe in pausa | basta aprirla e premere il pulsante di riattivazione |
| PDF senza caratteri accentati o simbolo € | font non trovato | i font DejaVu sono inclusi in matplotlib: reinstalla le dipendenze con **Reboot app** |
| Memoria esaurita | molti utenti contemporanei sul piano gratuito | riduci gli strumenti confrontati o riavvia l'app |

I log completi sono disponibili dal menu **Manage app** in basso a destra nell'app pubblicata.

## 6. Esecuzione locale equivalente

```bash
pip install -r requirements.txt
streamlit run app.py
```
