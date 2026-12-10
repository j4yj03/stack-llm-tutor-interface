# Ordner `code/evaluation/notebooks/`

Stand: 2026-12-09. Committed Notebooks sind output- und execution-count-frei;
`experiment.ipynb` und `auswertung.ipynb` starten offline (kein Netz; Dateien
nur in `live`/`analyze` bzw. mit ausdrücklichen Schaltern).

## Manuelle Skala (Arbeitsbuch)

**Ablauf über zwei Notebooks:** `experiment.ipynb` (Tutor, Judge, Provider-Abgleich,
Fragebogen-Summary) → menschliche Bewertung in der Summary → `auswertung.ipynb`
(Transfer der Bewertungen, Ergebnisse, Export, Kennzahlen Human ↔ Judge, Plots).
Eine `EXPERIMENT_ID` = ein Experimentordner
`runs/manual/<ID>/` mit Kopie der Vorlage `vorlage_neue_runde.xlsx`; die Vorlage wird nie beschrieben.

```mermaid
flowchart LR
    V["vorlage_neue_runde.xlsx<br/>(unveraendert)"] -->|Kopie| W["workbook.xlsx je EXPERIMENT_ID"]
    W -->|Phase 1: Tutor, POST /api/tutor/start| W
    W -->|Phase 2: Judge, /api/evaluation/judge (manual-judge-<REVISION>): Spalten G/H| W
    W -->|experiment.ipynb Zelle 7.1| S["workbook_summary.xlsx<br/>(Fragebogen)"]
    S -->|auswertung.ipynb: Mensch bewertet M/N| S
    S -->|Transfer: M/N in Übersicht (Spiegel E7/F7)| W
    W -->|auswertung.ipynb: Ergebnisse, Export, Kennzahlen, Plots| R["derived/*.csv"]
    R -->|auswertung.ipynb Schritt 11| M["derived/auswertung.md"]
    R -->|auswertung.ipynb Schritt 11| G["../Gesamtauswertung.md<br/>(runs/manual/, Kapitel je TUTOR_PROMT_REVISION)"]
```

Schritt 11 der `auswertung.ipynb` schreibt zusaetzlich zu den CSV zwei
Markdown-Berichte ohne Code: `derived/auswertung.md` (vollstaendige Auswertung
des Experiments, beginnend mit der beobachteten Promptrevision) und
`runs/manual/Gesamtauswertung.md` (Zusammenfassung aller Experimente, mehrere
Tabellen, je `TUTOR_PROMT_REVISION` ein Kapitel). Beide fassen nur gespeicherte
Werte zusammen; Experimente ohne beobachtete Revision stehen im Kapitel
„unbekannt“, fehlende Werte bleiben „–“. Die Revision steht ausserdem in
`Uebersicht!A1` der Mappe (die Nummernspalte braucht keinen Titel) und wird
beim Erzeugen der `workbook_summary.xlsx` mitkopiert.

| Notebook | Aufgabe | Modi |
|---|---|---|
| [`experiment.ipynb`](experiment.ipynb) | **Konsolidiertes Experiment (Teil A):** `EXPERIMENT_ID` steuert Vorlagenkopie, Reparatur-Zelle für importierte alte/defekte Mappen (`REPAIR_WORKBOOK_WRITE`, Trockenlauf im Standard), Tutor-Runde (`POST /api/tutor/start`, sequentiell, 429/Transportfehler brechen ab), Judge-Runde (`judge` mit der revisionsabhaengigen Regel `manual-judge-<TUTOR_PROMT_REVISION>`, Judge-Alias ≠ Tutor-Alias), Summary als Fragebogen (M/N) mit Import in die Übersicht (Spiegel E7/F7; Regenerierung unbewerteter Summaries bei neuerer Mappe oder `REGENERATE_SUMMARY=True`), Ergebnistabellen (Human und Judge getrennt) und CSV-Export. Optionaler Provider-Abgleich direkt nach dem Tutor-Batch (`TRANSFER_PROVIDER_USAGE_TUTOR`) bzw. Judge-Batch (`TRANSFER_PROVIDER_USAGE_JUDGE`), je separat abschaltbar. Standard `MODE='demo'`: kein Netz, keine Dateien. Live nur mit `MODE='live'`, `EXECUTE_LIVE=True` und `CONFIRM_ISOLATED_TUTOR=True`. Keine Bedingungsmatrix, kein `rubric-1.0`, kein `compare_runs` (dafür Bibliothek/CLI). |
| [`auswertung.ipynb`](auswertung.ipynb) | **Historischer** Offline-Artefaktleser (CWD-relativ, eigene Aggregationen). Für belastbare Bedingungs-/Modellmetriken die CLI `report.py` verwenden (Known Issue 13). E6 (2026-12-09, Nutzerentscheidung): bewusst **behalten**; geplant ist der Einbau einer Auswertung der `derived/*.csv` mit seaborn/matplotlib — bis dahin sind seine Tabellen keine aktuellen Bedingungsreports. |

Die Tutor-/Judge-Logik liegt in `evaluation/judge_experiment.py`
(Tutor-Runde, Provider-Abgleich, Ergebnistabellen) und
`evaluation/judge.py` (Judge-Runde); das Notebook ruft nur auf.

Regeln: Die Arbeitsmappe ist die einzige Quelle für Kontextflags (C2) und
Systemprompt (D2) im Workbook-Pfad; gefüllte Zellen werden ohne explizites
Flag nicht überschrieben; Fehlzeilen werden per erneutem Lauf (Resume)
versucht; Logs (`tutor_log.csv`, `judge_log.csv` im Experimentordner)
dokumentieren jeden Live-Call. Judge-LLM-Bewertungen (G/H) sind
Kalibrierungsartefakte — getrennt von Human (E/F) und `judge-rubric-1.0-v2`,
nie in Forschungskennzahlen.

Geschützte Anfragen: das Notebook lädt das Client-Credential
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

## Rückbau (Plan A.7, 2026-12-09)

Die interaktive protocol-2-Testbench (`testbench.ipynb`) und die Legacy-
Notebooks des manuellen Zyklus (`manuelle_runde.ipynb`, `llm_bewertung.ipynb`)
wurden entfernt; anschliessend entfiel auch das Bibliotheksmodul
`evaluation/notebook.py` (Planung, Demo-Generator, Input-Snapshots) — seine
Config-Fetch- und Vorschau-Funktionen leben in `evaluation/server_config.py`
und `evaluation/prompt_preview.py`. Funktionsverluste der Testbench-UI
(Fall-/Profil-/Stufenwahl, Request-Vorschau je Job, Ratings im Notebook,
`compare_runs`-Zelle, handgeschriebener Offline-Demogenerator): dieselben
Funktionen bleiben über die Bibliothek (`runner.py`, `checks.py`, `report.py`,
`judge.py`) und die CLI (`validate`, `plan`, `run`, `check`, `review-export`,
`review-import`, `report`) verfügbar — siehe [../README.md](../README.md).

## Betrieb

- Umgebung: `python -m pip install -r requirements-evaluation.txt`
  (pandas, ipywidgets, openpyxl); Start aus `code/`:
  `python -m jupyterlab evaluation/notebooks/experiment.ipynb`.
- Offline-Tests: `tests/test_judge_experiment.py` (Bibliothek der manuellen
  Runde), `tests/test_experiment_notebook.py` und `tests/test_auswertung_notebook.py`
  (Notebook-Zellen mit gemocktem Transport), `tests/test_judge_manual_scale.py`
  und `tests/test_judge_export.py`.
- Live-Aufrufe speichern serverseitig Chats bzw. verbrauchen Provider-Budget
  (SAIA ~100 Anfragen/h); für Bulk-Läufe die CLI-Alternative
  (`python -m evaluation judge … --execute-live`) nutzen.
