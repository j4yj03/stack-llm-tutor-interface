# Ordner `code/evaluation/notebooks/`

Stand: 2026-12-09. Die Notebooks decken zwei getrennte Arbeitszweige ab:
die **kontrollierte Forschungs-Testbench** (protocol-2) und den **manuellen
Evaluationszyklus** (Arbeitsbuch-basiert). Committete Notebooks sind
output- und execution-count-frei; alle starten offline in `MODE='demo'`.

## Manueller Evaluationszyklus (Arbeitsbuch)

**Einstieg: `experiment.ipynb`** (Teil A, konsolidiert). Eine `EXPERIMENT_ID` = ein Experimentordner
`runs/manual/<ID>/` mit Kopie der Vorlage `vorlage_neue_runde.xlsx`; die Vorlage wird nie beschrieben.

```mermaid
flowchart LR
    V["vorlage_neue_runde.xlsx<br/>(unveraendert)"] -->|Kopie| W["workbook.xlsx je EXPERIMENT_ID"]
    W -->|Phase 1: Tutor, POST /api/tutor/start| W
    W -->|Phase 2: Judge, manual-judge: Spalten G/H| W
    W -->|Phase 3: Mensch in Spalten E/F| W
    W -->|Ergebnis| R["derived/*.csv"]
```

Legacy-Ablauf (bis zum Smoke-Test des Nutzers, danach Rückbau laut Plan A.7):

```mermaid
flowchart LR
    A["real_klausur_erstantworten.xlsx<br/>(manual-export)"] --> B["manuelle_runde.ipynb<br/>Studierendenantwort → Tutor → Spalte C"]
    B --> C["llm_bewertung.ipynb<br/>Tutorantworten → Judge → Spalten G/H"]
    C --> D["Menschliche Bewertung<br/>Spalten E/F in Excel"]
    D --> E["llm_bewertung.ipynb<br/>Vergleich Human ↔ LLM"]
    E --> F["extract_summary.py<br/>Übersicht → Summary-Datei"]
```

| Notebook | Aufgabe | Modi |
|---|---|---|
| [`experiment.ipynb`](experiment.ipynb) | **Konsolidiertes Experiment (Teil A):** `EXPERIMENT_ID` steuert Vorlagenkopie, Tutor-Runde (`POST /api/tutor/start`, sequentiell, 429/Transportfehler brechen ab), Judge-Runde (`manual-judge`, Judge-Alias ≠ Tutor-Alias), Human-Hinweis (E/F), Ergebnistabellen (Human und Judge getrennt) und CSV-Export. Optionaler Provider-Abgleich direkt nach dem Tutor-Batch (`TRANSFER_PROVIDER_USAGE_TUTOR`) bzw. Judge-Batch (`TRANSFER_PROVIDER_USAGE_JUDGE`), je separat abschaltbar. Standard `MODE='demo'`: kein Netz, keine Dateien. Live nur mit `MODE='live'`, `EXECUTE_LIVE=True` und `CONFIRM_ISOLATED_TUTOR=True`. Keine Bedingungsmatrix, kein `rubric-1.0`, kein `compare_runs` (dafür Testbench/CLI). |
| [`manuelle_runde.ipynb`](manuelle_runde.ipynb) | **Legacy, Zyklus Teil 1 (Rückbau nach Smoke-Test):** liest die Studierendenantworten der Rxx-Blätter, sendet sie interaktiv je Hilfestufe an `POST /api/tutor/start` (Kontextflags aus Spalte C2) und überträgt die Tutorantwort in die Stufenzeile (A=Stufe, B=stufenspezifischer Systemprompt-Teil aus `prompt_messages`, C=Antwort, D=grobe Token-Schätzung der Antwort; D2 erhält den stufenunabhängigen Basis-Systemprompt unter "Tutor LLM Systempromt"; E2 den genutzten Tutor-Modellalias). Bewertung/Grund (E/F) werden nie angetastet; Backup vor dem ersten Schreiben; Log `tutor_log.csv`. Optionaler Provider-Abgleich über die Management-API (`GET {PROVIDER_MANAGEMENT_API_URL}/manage/logs`, Bearer-Token aus Umgebung oder `code/.env`, Rückblick max. 24 h; nur Status-200-Versuche werden ±2 s gegen das Tutor-Log gematcht, mit Modellabgleich gegen `model_returned` — abweichende Paare (z. B. anderer Verkehr auf dem Key) werden als Modellabweichung gemeldet und nie übertragen) schreibt gemessene Werte als `tokens (€cost)` in Spalte D — nur in Zeilen mit vorhandener Tutorantwort (Spalte C); Zeilen ohne Tutorantwort bleiben unberührt. | `demo` (Trockenlauf) / `live` + `EXECUTE_LIVE` |
| [`llm_bewertung.ipynb`](llm_bewertung.ipynb) | **Legacy, Zyklus Teil 2 (Rückbau nach Smoke-Test):** bewertet die Tutorantworten mit einem zweiten Modell über die geschützte Route `POST /api/evaluation/manual-judge` (`manual-judge-1.1`, 0-5-Regelskala + Begründung nach den Ankern der [Auswertung der Erstantworten](../../../docs/eval/auswertung_erstantworten_AZ.md)) und schreibt die Spalten "Judge LLM Bewertung" (G) und "Judge LLM Begründung" (H). Der Judge-Alias (F2 "Judge LLM") wird je Blatt einzeln aus der beobachteten Antwort gesetzt; G1/G2 "Judge LLM Systempromt" und H1/H2 "Judge LLM Userpromt" halten den beobachteten Prompt (der komplette Prompt je Zeile wird nicht mehr in die Mappe geschrieben; die frühere Spalte I "LLM Promt" wird beim nächsten Lauf entfernt). Zeigt Stufenverteilungen und — sobald die menschliche Bewertung (E/F) eingetragen ist — den Kalibrierungsvergleich Human ↔ LLM. | `demo` / `live` + `EXECUTE_LIVE` |

Gemeinsame Regeln der Legacy-Notebooks: Die Arbeitsmappe ist die einzige Quelle
für Kontextflags (C2) und Systemprompt (D2); gefüllte Zellen werden ohne
explizites Flag nicht überschrieben; Fehlzeilen werden per erneuten Lauf
(Resume) versucht; Logs (`tutor_log.csv`, `judge_log.csv` im Experimentordner; Legacy-Notebooks: `*.manual_judge_log.jsonl`)
dokumentieren jeden Live-Call. Judge-LLM-Bewertungen (G/H) sind
Kalibrierungsartefakte — getrennt von Human (E/F) und `judge-rubric-1.0-v2`,
nie in Forschungskennzahlen.

Geschützte Anfragen (Teil 2): `llm_bewertung.ipynb` lädt das Client-Credential
`EVALUATION_LLM_API_KEY` (Fallback `TUTOR_LLM_API_KEY`, dieselbe Kette wie
beim Server-Judge) beim Notebookstart automatisch aus der lokalen `code/.env`,
sofern die Umgebungsvariablen nicht bereits gesetzt sind; der Wert wird nie
angezeigt oder gespeichert.

Ergebnisdokumentation der realen Runde:
[auswertung_llm_bewertung_realrunde.md](../../../docs/eval/auswertung_llm_bewertung_realrunde.md).

Nach Abschluss der Bewertung kann die Übersicht-Seite (Spalten A-R, inklusive
der Formeln, die Werte aus den R-Blättern referenzieren) mit dem Skript
`extract_summary.py` in eine Summary-Datei mit berechneten Werten (ohne
Formeln) extrahiert werden:

```bash
python evaluation/extract_summary.py \
    ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx
```

Das Skript erzeugt `real_klausur_erstantworten_summary.xlsx` mit nur der
Übersicht und den berechneten Werten.

## Forschungs-Testbench

| Notebook | Aufgabe |
|---|---|
| [`testbench.ipynb`](testbench.ipynb) | **Interaktive Testbench** für protocol-2-Experimente: Fall-/Profil-/Stufenwahl, Kontext-Checkboxen, Request-/Prompt-Vorschau, `demo`/`live`/`analyze`, automatische Checks, Ratings im Notebook, Tabellen/Diagramme und Export. Friert Inputs unter `runs/<RUN_ID>/inputs/` ein; geänderte Bedingungen brauchen eine neue `RUN_ID`. |
| [`auswertung.ipynb`](auswertung.ipynb) | **Historischer** Offline-Artefaktleser (CWD-relativ, eigene Aggregationen). Für belastbare Bedingungs-/Modellmetriken die Testbench `MODE='analyze'` oder `report.py` verwenden. |

## Betrieb

- Umgebung: `python -m pip install -r requirements-evaluation.txt`
  (pandas, ipywidgets, openpyxl); Start aus `code/`:
  `python -m jupyterlab evaluation/notebooks/<notebook>.ipynb`.
- Offline-Tests: `tests/test_manual_roundtrip_notebook.py` (manueller Zyklus,
  mit gemocktem Transport), `tests/test_evaluation_notebook.py` (Testbench).
- Live-Aufrufe speichern serverseitig Chats bzw. verbrauchen Provider-Budget
  (SAIA ~100 Anfragen/h); für Bulk-Läufe die CLI-Alternative
  (`python -m evaluation manual-judge … --execute-live`) nutzen.
