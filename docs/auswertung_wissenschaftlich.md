# Wissenschaftliche Auswertung des LLM-Tutors

**Stand:** 2026-10-28 · Protokoll: `eval-protocol-2` · Umsetzung des Plans vom 21.10.2025 (wissenschaftliche Evaluation)

Ziel: Den LLM-Tutor wissenschaftlich auswerten – mit **Fehlern als Studierendenantworten** (authored Fehlerset) und einem **Vergleich zwischen händischer Bewertung durch Personen und automatisierter Bewertung durch Claude/GPT als Zweitmodell (Judge)**. Gemessen wird die Übereinstimmung (Abweichung) zwischen beiden Bewertungsquellen, getrennt pro Kriterium.

Diese Anleitung beschreibt den kompletten Weg: Fälle ableiten → Run planen → Live ausführen → Checks → händische Bewertung → Zweitmodell-Bewertung (Claude/GPT) → Reports und Vergleich.

---

## 0. Ausgangslage und Erwartungshaltung

**Ausgangslage:**

- Fehlerfälle als Studierendenantworten: Das Fehlerset wird aus den lokalen Task-Definitionen generiert (`cases-from-tasks`), jede Antwort enthält einen konkreten authored Fehler (z. B. innere Ableitung vergessen, Vorzeichenfehler, Syntaxfehler).
- Erwartungshaltung an den Tutor: Altertümliche, stufengerechte Unterstützung (Stufe 0 diagnostische Frage bis Stufe 4 detaillierte Hilfe/Endlösung), keine vorzeitige Lösungspreisgabe, saubere Trennung von LLM-Vermutung (`model`-Diagnosehypothese) und bereitgestellter STACK-Diagnose (`provided`).

**Bewertungsquellen (getrennt halten!):**

| Quelle | Werkzeug | Rolle |
|---|---|---|
| Automatische Checks | `evaluation checks` (`checks.py`) | Technische Prüfungen (Wortlimit, Stufennennung, Lösungspreisgabe-Indikatoren) – keine fachlichen Ratings |
| Händisch | `review-export` → Personen → `review-import` | **Goldstandard** für fachliche Qualität |
| Claude/GPT | `judge.py` über `/api/evaluation/judge` | **Zweitmodell-Ratings**, separat ausgewertet, nie mit Human-Ratings verrechnet |

**Vergleichsziel:** `summarize_judgements(..., compare_humans=True)` erzeugt gepaarte Abweichungen pro Kriterium zwischen händischer Bewertung und Claude/GPT → `expert_disagreements.csv`.

---

## 1. Umgebung vorbereiten (einmalig)

Python 3.11 empfohlen (referenziert). Vorgehen mit isolierter Umgebung:

```bash
cd code
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-evaluation.txt   # für Evaluation + Notebooks
```

Prüfen, dass die Serverkonfiguration (`code/.env`) SAIA-Zugang und ggf. Judge-Modell enthält:

```text
LLM_API_MODE=saia
LLM_BASE_URL=https://chat-ai.academiccloud.de/v1
LLM_MODEL=qwen3.8-27b
LLM_ALLOWED_MODELS=qwen3.8-27b,claude-...   # jede zu testende Generator-/Judge-Alias ergänzen
EVALUATION_API_ENABLED=1
EVALUATION_LLM_API_KEY=<nichtleeres Evaluation-Credential>  # Fallback: TUTOR_LLM_API_KEY
EVALUATION_JUDGE_MODEL=<claude/gpt-alias>   # bewusst kein Default; muss in LLM_ALLOWED_MODELS stehen
```

Clientseitig (Eval-Umgebung, NICHT in Dateien/Notebooks speichern):

```bash
export EVALUATION_LLM_API_KEY=<dasselbe Evaluation-Credential>  # Fallback: TUTOR_LLM_API_KEY
```

Offline-Test der Umgebung (keine Netzaufrufe):

```bash
cd code
python -m pytest -m "not integration" -q      # 693 bestanden bei Ausführung am 2026-10-28
```

---

## 2. Fälle ableiten (offline)

```bash
cd code
python -m evaluation cases-from-tasks --tasks-dir tasks \
    --output evaluation/imports/task_cases_v2.jsonl
```

Ergebnis (am 2026-10-28 ausgeführt): 15 Fälle – 9 konkrete Fehler, 2 Syntaxfehler, 2 unbekannte Fehler, 2 korrekte Kontrollen. Jede „Studierendenantwort" ist ein authored konkreter Fehlerfall mit erwarteter Diagnose als Hypothese.

Jeder Fall enthält `tutor_context` (was der Tutor sehen darf) und `evaluation_only` (Referenzlösung, erwarteter Fehler, Prüfstatus – geht **niemals** an den Generator).

---

## 3. Experiment validieren (offline)

```bash
python -m evaluation validate --cases evaluation/imports/task_cases_v2.jsonl \
    --experiment evaluation/experiments/rule_comparison.json
```

Ergebnis: `ok: true`, 15 Fälle, 15 unverified (bewusst via `allow_unverified_cases=true`).

Experimentfelder pro Bedingung (siehe `code/evaluation/experiments/rule_comparison.json` als Vorlage):

| Feld | Bedeutung |
|---|---|
| `condition_id` | eindeutiges Label der Deploymentbedingung (z. B. `qwen-baseline`) |
| `level_mode` | `direct` (explizite Stufen 0..4) oder `server_start` (Server wählt) |
| `use_server_context` | `false` = Kontextflags selbst senden (empfohlen für saubere Vergleiche) |
| `profiles` | z. B. `base`, `diagnosis`, `feedback`, `diagnosis_feedback` |
| `hint_levels` | `[0,1,2,3,4]` für volle Stufenskala |
| `repetitions` | Wiederholungen pro Zelle |
| `models` | leer = Serverdefault; sonst explizite Aliase |

---

## 4. Run planen (offline, deterministisch)

```bash
python -m evaluation plan --cases evaluation/imports/task_cases_v2.jsonl \
    --experiment evaluation/experiments/rule_comparison.json \
    --run-dir evaluation/runs/auswertung-20261021
```

Ergebnis (am 2026-10-28 ausgeführt): **300 Planzeilen, 270 ausführbare Jobs** (15 Fälle × 4 Profile × 5 Stufen), 30 saubere Ausschlüsse. Unter `evaluation/runs/auswertung-20261021/` entstehen:

```text
manifest.json   # eingefrorene Hashes von Korpus, Profilen, Experiment, Policy, Quellen
plan.jsonl      # 300 Jobs (270 ausführbar), deterministische Reihenfolge
```

`plan` dispatcht nichts. Für jeden Vergleich mit einer Bedingung später einen neuen, leeren Run-Ordner verwenden.

---

## 5. Live-Run (erfordert explizite Freigabe)

Voraussetzungen:

- isolierte Tutor-Instanz mit eigener Datenbank gestartet (`DATABASE_PATH` auf Test-DB, nicht `data/tutor.db`):
  ```bash
  cd code
  DATABASE_PATH=data/tutor-eval.db python -m uvicorn app.main:app --port 8000
  ```
- `EVALUATION_API_ENABLED=1`, `EVALUATION_LLM_API_KEY=<credential>` gesetzt (Fallback: `TUTOR_LLM_API_KEY`)
- Client: dieselbe Kette (`EVALUATION_LLM_API_KEY`, sonst `TUTOR_LLM_API_KEY`)

Ausführung:

```bash
cd code
python -m evaluation run --run-dir evaluation/runs/auswertung-20261021 --execute-live
# nach Abbruch/Budgetende:
python -m evaluation run --run-dir evaluation/runs/auswertung-20261021 --execute-live --resume
```

Eigenschaften:

- Ein frischer Chat pro Session (Fall × Profil × Start × Modell × Wiederholung); Folgeturns nur nach erfolgreichem Vorgänger.
- Jeder Attempt wird vor Versand im `events.jsonl` journalliert; keine stillen Retries/Fallbacks; `transport_ambiguous` blockiert.
- Mehrere Stunden Laufzeit einplanen; `Strg+C` bricht ab, `--resume` setzt fort. Server und Client während des Laufs nicht neu starten (Monotonikuhr/Workeridentität).
- Wichtig: Bei über 270 Jobs und Rate-Limit ~100/h ist die SAIA-Grenze der Engpass, nicht das lokale Budget – Runs pro Stunde und Modell planen.

---

## 6. Automatische Checks (offline)

```bash
python -m evaluation check --run-dir evaluation/runs/auswertung-20261021
```

Erzeugt `checks.jsonl` mit `pass/fail/inconclusive/not_applicable` je Antwort: Wortlimit, Stufennennung, Lösungspreisgabe-Indikatoren, Prompt-Doppelfreigabe. Ergebnisse bleiben ehrlich unbestimmt (`inconclusive`), wenn nichts matched – kein Abwesenheitsbeweis.

---

## 7. Händische Bewertung (Goldstandard)

```bash
python -m evaluation review-export --run-dir evaluation/runs/auswertung-20261021
```

Erzeugt `reviews/review_packet.csv` (neutral: **ohne** Modell-/Profilspalten → blinde Bewertung) plus `reviews/review_mapping.json` (verborgen halten!). Der Bogen enthält Referenzlösung, erwarteten Fehler, Validität/Korrektheit als Bewertungsgrundlage.

Vorgehen:

1. Bogen an 2+ Personen verteilen (unabhängig, blind).
2. Jede Antwort nach `rubric.md` bewerten: fünf Likert-Kriterien (u. a. fachliche Korrektheit, Stufenangemessenheit, Sprache) und sechs Ja/Nein/unklar/n.a.-Kriterien (u. a. `erfundene_diagnose`, Lösungspreisgabe).
3. Negativbewertungen (Likert ≤ 2) begründen (Pflichtfeld).
4. Import:
   ```bash
   python -m evaluation review-import --run-dir evaluation/runs/auswertung-20261021 --file bewertungen.csv
   ```
   Es zählt das erste valide Rating pro `(review_id, rater_id)`; Duplikate/Reimports überschreiben nichts.

---

## 8. Zweitmodell-Bewertung (Claude/GPT als Judge)

Judge ist bewusst **kein** CLI-Subcommand, sondern Python-API. Voraussetzungen auf dem Server:

```text
EVALUATION_API_ENABLED=1
EVALUATION_LLM_API_KEY=<credential>
EVALUATION_JUDGE_MODEL=<claude-oder-gpt-alias>   # muss in LLM_ALLOWED_MODELS stehen
```

Offline vorbereiten (friert Targets und Referenzen ein):

```python
from pathlib import Path
from evaluation.judge import prepare_judge_run

run_dir = Path("evaluation/runs/auswertung-20261021")
manifest = prepare_judge_run(run_dir, "judge-001", judge_model="claude-sonnet-4-5")
```

Dann mit eigener Freigabe live ausführen:

```python
from evaluation.judge import execute_judge_run

execute_judge_run(run_dir, "judge-001", execute_live=True)   # Credential aus EVALUATION_LLM_API_KEY (Fallback TUTOR_LLM_API_KEY)
```

Offline auswerten und mit Human-Ratings vergleichen:

```python
from evaluation.judge import summarize_judgements

summary = summarize_judgements(run_dir, "judge-001", compare_humans=True)
```

Ergebnis:

- `reviews/judge/judge-001/derived/judge_summary.csv` – Claude/GPT-Ratings pro Kriterium
- `reviews/judge/judge-001/derived/expert_disagreements.csv` – **gepaarte Abweichung händisch vs. Claude/GPT, pro Kriterium und Turn** → das ist die Kernantwort auf „wie groß sind die Unterschiede"
- `reviews/judge/judge-001/derived/judge_report.md` – separater Judge-Bericht

Für GPT zusätzlich einen zweiten Judge-Run mit GPT-Alias (`judge-002`) fahren; die Suite liefert dann beide Abweichungstabellen parallel.

---

## 9. Reports und Modellvergleich

```bash
python -m evaluation report --run-dir evaluation/runs/auswertung-20261021
```

Erzeugt `derived/summary.csv`, `derived/paired_comparisons.csv`, `derived/report.md`. Vergleich mehrerer Bedingungen offline:

```python
from evaluation.report import compare_runs

compare_runs([Path("evaluation/runs/qwen-baseline"),
              Path("evaluation/runs/claude-generator")], ...)
```

Gepaart wird anhand gleicher Fallidentität (Fall, Start, Modell, Wiederholung, Turn, Skript) – **nicht** anhand effektiver Stufen (die sind Outcomes). 

---

## 10. Interpretation der Unterschiede händisch vs. Claude/GPT

- `expert_disagreements.csv` liefert kriteriumsbezogene gepaarte Differenzen (Human minus Judge) je Antwort; positive/negative Differenzen systematisch auswerten (Mittelwert, Verteilung, Anteil |Δ| ≥ 1 und ≥ 2).
- Übereinstimmung zusätzlich als Anteil exakter Kriteriumsübereinstimmungen und Anteil |Δ| ≤ 1 berichten (Likert 1–5).
- „Unklar"/`null`-Werte niemals als Übereinstimmung oder 0 zählen – eigene n/N-Angabe.
- Keine Gesamtnote aus Kriterien berechnen (Kein-Verrechnungs-Prinzip).
- Wichtig für die Arbeit: Alias-Verschiedenheit (Claude ≠ Tutor-Modell) beweist **nicht** Unabhängigkeit oder Kalibrierung; der Judge ist eine Modellbewertung mit eigener Unsicherheit, kein Goldstandard. Formulierung im Kapitel: „Konsistenz zwischen Bewertungsperspektiven", nicht „Genauigkeit des Judges".

---

## 11. Ausstehende Schritte (Status)

- [ ] `.env` um Judge-Modell + `EVALUATION_API_*` ergänzen (noch nicht geschehen)
- [ ] Live-Runs pro Generator-Modell (benötigt explizite Freigabe + SAIA-Quota)
- [ ] Reviewer:innen für blinde händische Bewertung organisieren (2+ empfohlen)
- [ ] Judge-Runs mit Claude/GPT (`prepare_judge_run` → `execute_judge_run` → `summarize_judgements`)
- [ ] `compare_runs` über Generator-Modell-Bedingungen
- [ ] Bericht in der Arbeit: Übereinstimmungsmaße, n/N, keine Gesamtnote

## Referenzen

- Protokoll: `docs/evaluation_protocol.md`
- Evaluation-README: `code/evaluation/README.md`
- Rubric: `code/evaluation/rubric.md`
- Bedingungs-/Judge-Details: `AGENTS.md` (Abschnitte `evaluation/`, Judge)
