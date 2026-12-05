# Piano di lavoro — Fund Selector

Ogni fase si chiude con test verdi e un commit (Conventional Commits).

## Fase 0 — Verifica ambiente e piano
- [x] Python 3.12 (via uv), pip/uv, git disponibili
- [x] Connettività verso Yahoo Finance e PyPI verificata
- [x] `PLAN.md`, `DECISIONS.md`, ambiente virtuale `.venv`, repository git

## Fase 1 — Scaffold
- [x] Struttura cartelle (`pages/`, `src/fundselector/`, `scripts/`, `tests/`, `data/`, `docs/`)
- [x] `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` (ruff, pytest)
- [x] `.gitignore`, `.streamlit/config.toml`, CI GitHub Actions, `LICENSE` (MIT)
- [x] Moduli con docstring

## Fase 2 — Dati
- [x] `config.py`: universo verificato, TER indicativi, parametri
- [x] `data.py`: download, cache con manifest, validazione, import CSV, allineamento
- [x] `scripts/refresh_data.py` e verifica dei ticker (storia ≥ 3 anni)
- [x] `data/sample/esempio_fondo.csv` (sintetico, dichiarato)

## Fase 3 — Calcolo (core) con test
- [x] `formatting.py` + test
- [x] `metrics.py` + test con valori calcolati a mano
- [x] `benchmark.py` + test
- [x] `costs.py` + test (formula chiusa, solo TER, break-even)
- [x] `conclusion.py` + test di determinismo
- [x] `test_data.py` (parsing CSV, validazione)

## Fase 4 — UI
- [x] Tema, home, stato condiviso e gestione errori
- [x] Pagine 1–6, grafici Plotly in `charts.py`

## Fase 5 — Scheda PDF
- [x] `report.py` (fpdf2 + grafici matplotlib)
- [x] Pagina 5 con testo modificabile e download
- [x] `scripts/make_sample_report.py` → `docs/sample_report.pdf`

## Fase 6 — QA end-to-end
- [x] Test AppTest sul flusso completo
- [x] Avvio headless e controllo log
- [x] Casi limite (1 strumento, periodo breve, buchi, CSV malformato, benchmark = strumento, costi a zero, orizzonte 1 anno, ticker inesistente)
- [x] Screenshot desktop e mobile in `docs/screenshots/`

## Fase 7 — STRETCH
- [ ] Scorecard con pesi personalizzabili e sensibilità
- [ ] Metriche rolling (Sharpe, volatilità, tracking error 12 mesi)
- [ ] Analisi per regimi di mercato
- [ ] Esportazione Excel
- [ ] Salvataggio/caricamento configurazione JSON
- [ ] Confronto "fondo attivo vs ETF"

## Fase 8 — Documentazione finale
- [ ] README, DEPLOY, `docs/linkedin_post.md`
- [ ] Revisione `DECISIONS.md`, pulizia, ruff + test, tag `v1.0`
