# Einstieg in die Evaluation

Stand: 2026-12-09. Zwei getrennte Wege: das **manuelle Experiment** (Excel-Arbeitsbuch,
manuelle Skala 0–5) und die **protocol-2-Bedingungsläufe** über Experiment-JSON und CLI.
Beide starten offline und rufen keine echten Modellaufrufe, solange die jeweiligen
Live-Gates ausgeschaltet sind.

## 1. Umgebung

Python 3.11 ist die Referenzumgebung. Aus dem Repository-Stamm:

```bash
cd code
python -m pip install -r requirements.txt -r requirements-evaluation.txt
```

## 2. Manuelles Experiment (Notebook)

```bash
python -m jupyterlab evaluation/notebooks/experiment.ipynb
```

- `EXPERIMENT_ID` wählt den Experimentordner `runs/manual/<ID>/` (Kopie der
  Vorlage `vorlage_neue_runde.xlsx`; die Vorlage wird nie beschrieben).
- Standard `MODE='demo'`: Run All ohne Netz, ohne LLM, ohne Dateien.
- Live nur mit `MODE='live'`, `EXECUTE_LIVE=True` **und**
  `CONFIRM_ISOLATED_TUTOR=True` (isolierte Tutor-Datenbank, Befund I-17).
- Phasen in `experiment.ipynb`: Tutor-Batch (`POST /api/tutor/start`), optional
  Provider-Abgleich (`TRANSFER_PROVIDER_USAGE_TUTOR`/`TRANSFER_PROVIDER_USAGE_JUDGE`),
  Judge-Batch (`POST /api/evaluation/judge` mit `rubric="manual-judge-1.1"`,
  Judge-Alias ≠ Tutor-Alias) und Zelle 7.1: die Fragebogen-Summary
  (`derived/workbook_summary.xlsx`).
- Menschliche Bewertung in `auswertung.ipynb`: der Mensch bewertet **nur die
  Summary** (Spalten M = Bewertung 0-5, N = Grund); der optionale Transfer
  (`TRANSFER_SUMMARY_RATINGS=True`) übernimmt M/N in die Mappe (Spiegel E7/F7).
  Danach Ergebnistabelle (Human und Judge getrennt), Kennzahlen und Plots.
- Logs und vollständige API-Antworten liegen im Experimentordner
  (`tutor_log.csv`, `tutor_responses.jsonl`, `judge_log.csv`).
- Bewertungsraster der manuellen Skala: `manual-judge-1.1`; Anker in
  `docs/eval/auswertung_erstantworten_AZ.md`.

Details: [evaluation/README.md](code/evaluation/README.md) (Abschnitt
„Konsolidiertes manuelles Experiment“) und
[evaluation/notebooks/README.md](code/evaluation/notebooks/README.md).

## 3. Protocol-2-Bedingungsläufe (CLI)

Bedingungs-/Skriptmatrizen, `rubric-1.0`-Judge und `compare_runs` laufen über
die CLI (die interaktive Testbench wurde im Rückbau A.7 entfernt):

```bash
python -m evaluation validate --experiment evaluation/experiments/<preset>.json
python -m evaluation plan --experiment evaluation/experiments/<preset>.json --run-dir evaluation/runs/<RUN_ID>
python -m evaluation run --run-dir evaluation/runs/<RUN_ID> --execute-live
python -m evaluation check --run-dir evaluation/runs/<RUN_ID>
python -m evaluation review-export --run-dir evaluation/runs/<RUN_ID>
python -m evaluation review-import --run-dir evaluation/runs/<RUN_ID> --file bewertungen.csv
python -m evaluation report --run-dir evaluation/runs/<RUN_ID>
```

- Ein geplanter Lauf startet sich nie selbst; `--execute-live` ist die
  explizite Freigabe. Resume: `--resume`.
- Task-abgeleitete Fälle: `cases-from-tasks --tasks-dir tasks --output <jsonl>`
  (nur Hypothesen; die JSONL-Datei wird mit `--cases` explizit übergeben).
- Direkte Zielstufen und serverseitige Startwahl sind verschiedene Experimente;
  Skriptzeiten sind Simulation, keine gemessene Lernzeit.
- Das gemeinsame empirische Pilotbaseline-Level wird manuell aus dokumentierten
  Pilotbelegen ausgewählt und eingefroren, nicht automatisch empfohlen.

Forschungsdesign: [docs/evaluation_protocol.md](docs/evaluation_protocol.md).

## 4. Isolierten Tutor für Livevergleiche konfigurieren

Vorlage: [code/.env.example](code/.env.example), Referenz:
[code/config/README.md](code/config/README.md). Evaluation runs über eine
isolierte Instanz mit eigener `DATABASE_PATH` (nicht die produktive DB).

```dotenv
DATABASE_PATH=data/tutor-evaluation.db
TUTOR_LLM_MODEL=qwen3.8-27b
TUTOR_RULES_ID=<bedingungs-id>
TUTOR_START_MODE=fixed
TUTOR_START_LEVEL=0
TUTOR_DIAGNOSIS_MODE=provided
EVALUATION_API_ENABLED=1
EVALUATION_LLM_API_KEY=<lokal-erzeugtes-secret>
```

Server starten und Regeln während eines Vergleichslaufs nicht ändern
(Config-Drift blockiert den Lauf; Änderungen brauchen Neustart + neue Bedingung):

```bash
python -m uvicorn app.main:app --port 8000
```

Keys und Secrets niemals in Notebookzellen, URLs oder Laufartefakte eintragen.
Das geschützte Evaluation-Credential (`EVALUATION_LLM_API_KEY`, sonst
`TUTOR_LLM_API_KEY`) wird als `X-Evaluation-Token` gesendet.

## 5. Bewertung und Grenzen

- Automatische Checks sind `pass|fail|inconclusive|not_applicable`; ein fehlender
  Endloesungstreffer ist `inconclusive`, nie ein Abwesenheitsbeweis.
- Human- und Judge-Ratings werden nie gepoolt oder ineinander importiert.
  Judge-Werte der manuellen Skala sind Kalibrierungsartefakte, keine
  Forschungskennzahlen. Keine kompensierende Gesamtnote aus Mathematik- und
  Sprachmaßen.
- Demoausgaben (`offline_demo`) tragen nie zu Metriken bei. Authored Fälle sind
  kontrollierte Hypothesen (`pending`), keine STACK-/PRT-Verifizierung.
- Offline-Tests: `python -m pytest -m "not integration" -v` (aus `code/`).

Weiterfuehrend: [Evaluationssuite](code/evaluation/README.md),
[Umgebungsparameter](code/config/README.md),
[API-Vertraege](code/app/README.md).
