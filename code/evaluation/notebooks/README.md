# Ordner `code/evaluation/notebooks/`

Stand: 2026-12-07. Die Notebooks decken zwei getrennte Arbeitszweige ab:
die **kontrollierte Forschungs-Testbench** (protocol-2) und den **manuellen
Evaluationszyklus** (Arbeitsbuch-basiert). Committete Notebooks sind
output- und execution-count-frei; alle starten offline in `MODE='demo'`.

## Manueller Evaluationszyklus (Arbeitsbuch)

```mermaid
flowchart LR
    A["real_klausur_erstantworten.xlsx<br/>(manual-export)"] --> B["manuelle_runde.ipynb<br/>Studierendenantwort → Tutor → Spalte C"]
    B --> C["llm_bewertung.ipynb<br/>Tutorantworten → Judge → Spalten F/G"]
    C --> D["Menschliche Bewertung<br/>Spalten D/E in Excel"]
    D --> E["llm_bewertung.ipynb<br/>Vergleich Human ↔ LLM"]
```

| Notebook | Aufgabe | Modi |
|---|---|---|
| [`manuelle_runde.ipynb`](manuelle_runde.ipynb) | **Zyklus Teil 1:** liest die Studierendenantworten der Rxx-Blätter, sendet sie interaktiv je Hilfestufe an `POST /api/tutor/start` (Kontextflags aus Spalte C2) und überträgt die Tutorantwort in die Stufenzeile (A=Stufe, C=Antwort). Bewertung/Grund (D/E) werden nie angetastet; Backup vor dem ersten Schreiben; Log `tutor_log.csv`. | `demo` (Trockenlauf) / `live` + `EXECUTE_LIVE` |
| [`llm_bewertung.ipynb`](llm_bewertung.ipynb) | **Zyklus Teil 2:** bewertet die Tutorantworten mit einem zweiten Modell über die geschützte Route `POST /api/evaluation/manual-judge` (`manual-judge-1.0`, 0-5 + Begründung nach den Ankern der [Auswertung der Erstantworten](../../../docs/eval/auswertung_erstantworten_AZ.md)) und schreibt Spalten F/G. Zeigt Stufenverteilungen und — sobald die menschliche Bewertung (D/E) eingetragen ist — den Kalibrierungsvergleich Human ↔ LLM. | `demo` / `live` + `EXECUTE_LIVE` |

Gemeinsame Regeln beider Notebooks: Die Arbeitsmappe ist die einzige Quelle
für Kontextflags (C2) und Systemprompt (D2); gefüllte Zellen werden ohne
explizites Flag nicht überschrieben; Fehlzeilen werden per erneuten Lauf
(Resume) versucht; Logs (`tutor_log.csv`, `*.manual_judge_log.jsonl`)
dokumentieren jeden Live-Call. LLM-Bewertungen (F/G) sind Kalibrierungsartefakte —
getrennt von Human (D/E) und `judge-rubric-1.0-v2`, nie in
Forschungskennzahlen.

Ergebnisdokumentation der realen Runde:
[auswertung_llm_bewertung_realrunde.md](../../../docs/eval/auswertung_llm_bewertung_realrunde.md).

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
