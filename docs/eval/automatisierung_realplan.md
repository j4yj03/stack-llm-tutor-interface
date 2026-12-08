# Automatisierungsplan für die realen Klausurversuche

Bezug: `docs/eval/auswertung_erstantworten_AZ.md` (Befunde F1–F6 der
manuellen Erstantworten), `docs/eval/manual_zu_automatisch.md`
(Grundidee Manuell → Automatisch), Klausurmaterial
`docs/eval/kettenregel_klausur2_wise25_26/`.

Grundsätze (AGENTS.md) bleiben verbindlich: keine Live-Calls ohne explizite
Freigabe, reale Daten halten ehrliche Provenance (`real_attempt`, `pending`
bis Audit), Human- und Judge-Ratings bleiben getrennt, der 0–5-Gesamtwert
wird nie in Kriterienaggregate zurückgerechnet, keine zweite unabhängige
Eval-Route — alles Erweiterung der bestehenden `evaluation/`-Werkzeuge.

## Stand nach Umsetzung (2026-12-06)

Bereits umgesetzt (Phase 1, offline):

| Artefakt | Ort |
|---|---|
| Lokaler Task für die reale Instanz (cos-Instanz, Wording-Template identisch zur exp-Instanz; reales XML-Wording als Referenz dokumentiert) | `tasks/ableitung_kettenregel_cos_002.json` |
| Importer für reale Versuche + CLI `cases-from-export` | `evaluation/real_cases.py`, `evaluation/__main__.py` |
| Bewertungsarbogen-Generator + CLI `manual-export` | `evaluation/manual_export.py` |
| Hypothesen-Datei (Anzeige/Referenz, nie Payload) | `docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json` |
| Realkorpus (31 Fälle: 16 korrekt, 15 falsch; 2 leere übersprungen) + Sidecar | `evaluation/imports/real_klausur_cases.jsonl` + `...attempts.json` (git-ignored, regenerierbar) |
| Manuelles Arbeitsbuch (34 Blätter, 8 Kontrollen) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx` |
| Realistische Deployment-Profile | `base_score`, `base_score_feedback` in `evaluation/data/context_profiles.json` |
| Manuelle-Runde-Notebook (Excel → Tutor → Excel) | `evaluation/notebooks/manuelle_runde.ipynb`; liest die Versuchsblätter, sendet je Hilfestufe `POST /api/tutor/start` mit den Kontextflags aus Spalte C2 und überträgt die Tutorantwort in die Stufenzeile (A=Stufe, C=Antwort). Bewertung/Grund (D/E) werden nie angetastet, bereits gefüllte Antworten nicht überschrieben, Backup-Kopie vor dem ersten Schreiben, `tutor_log.csv` dokumentiert jeden Live-Call. `MODE='demo'` (Standard) ist ein Trockenlauf ohne Netz/Schreibzugriff. |
| Manuelle-Skala-Judge (LLM-Spalten G/H im Arbeitsbuch) | Serverroute `POST /api/evaluation/manual-judge` (`manual-judge-1.1`, 0-5-Regelskala + Begründung; die `manual-judge-1.0`-Logs decken die Zwischenrubrik vom 08.12. Vormittag ab) + Client `evaluation/manual_judge.py` (CLI `manual-judge`): offline Spaltenköpfe/Plan, live geschützte Anfragen je Zeile, Resume überspringt gefüllte G/H-Zellen, Log `*.manual_judge_log.jsonl`; der Client erzwingt einen Judge-Alias verschieden vom gespeicherten "Tutor LLM"-Alias (E2, fail-fast + `alias_conflict`). Kalibrierungsartefakt — getrennt von Human (E/F) und rubric-1.0-Judge, nie in Forschungskennzahlen. **Stand 2026-12-07:** Alle 155 sendbaren Zeilen (31 Blätter × 5 Stufen) bewertet mit `glm-5.3-flash` als zweitem Modell; Stufenmittel 2.19/2.13/2.52/3.42/4.77. Sporadische 502er waren Token-Truncation (Lösung: `EVALUATION_JUDGE_MAX_TOKENS` erhöhen, Fehlzeilen per Resume erneut versuchen); die Route loggt 502-Ursachen jetzt serverseitig. |

Datenbefunde des Imports: 33 Versuche → 31 Fälle (Score 1.0/0.0 aus
tatsächlichen Klausurpunkten), Statuswerte nur Richtig/Falsch/
Nicht beantwortet, **alle nichtleeren Antworten sind STACK-syntaktisch
valid** (keine „Ungültig“-Fälle). SymPy-Offlineprobe (nur Hinweis,
`mathematics_status` bleibt `pending`): Klausurreferenz
`-(2*x*sin(x^2+1))` ≙ lokale Referenz `-2*x*sin(x^2+1)`; alle 5 einzigartigen
korrekten Formen (inkl. `x**2`-Variante) äquivalent, alle 13 falschen
Formen nicht äquivalent.

## Phase 2 — Werkzeug (jeweils mit Offline-Tests, keine Live-Calls)

1. **xlsx → Review-CSV-Konverter** (aus `manual_zu_automatisch.md` §3.1):
   - Eingabe: ausgefülltes Arbeitsbuch (AZ-Layout), Ausgabe: CSV im Format
     des `review-import` (Semikolon, BOM-erlaubt, Header
     `review_id;rater_id;...;begruendung`).
   - 0–5-Gesamtwert → separates `reviews/manual_calibration.jsonl`
     (Ankerartefakt), **nie** in `ratings.jsonl`-Aggregate.
   - Aus dem „Grund“ nur explizit belegte rubric-Felder ableiten (F2/F4-
     Muster), Rest bleibt leer (Teilratings erlaubt).
   - Umsetzung als `evaluation/manual_import.py` + CLI `manual-import`;
     `openpyxl` (in `requirements-evaluation.txt`) als Reader.
2. **Checks-Erweiterungen** (Heuristiken mit `pass/fail/inconclusive`,
   keine Produktfilter):
   - `diagnose_verraten`-Indikator: Stufe 0/1 nennt die konkrete Fehlerstelle
     (A7-Anker = positiv bewertet, A10/A15-Anker = negativ).
   - Syntax-Normalisierungs-Indikator: Tutor behandelt einen Notations-/Eingabefehler
     rein als Mathematik (A11–A13-Anker).
   - Korrekt-Bestätigungs-Indikator bei Score=1.0 (F1; Realkorpus-Kontrollen).
   - Testanker: die genannten AZ-Blätter als Fixtures.
3. **Rubrik-1.1 + `judge-rubric-1.0-v3`** mit Ankern erst bei n≥10 bewerteten
   Beispielen über Stufen (AZ-Runde: Stufe 0, 16 Blätter; Realrunde erweitert;
   Blätter 1–4: Stufe 1, 4 Blätter).

## Phase 3 — Bedingung und Lauf (nur bei expliziter Freigabe)

4. **Experiment-Bedingung** (protocol-2, eigener `condition_id`, eigener
   RUN_ID; Vorlage):

```json
{
  "schema_version": "1.0",
  "experiment_id": "real-klausur-pilot-v1",
  "protocol_version": "eval-protocol-2",
  "condition_id": "real-klausur-<konfigurierte-identitaet>",
  "description": "Kontrollierter Pilot auf realen Klausurversuchen (Kettenregel cos). Reales Deployment: Score + generisches PRT-Feedback; angereicherte Bedingung nur als Kontrast.",
  "corpus_file": "evaluation/imports/real_klausur_cases.jsonl",
  "profiles": ["base_score", "base_score_feedback", "diagnosis_feedback"],
  "hint_levels": [0, 1],
  "repetitions": 1,
  "models": [],
  "max_generations_per_hour": 35,
  "request_budget_units_per_hour": 80,
  "order_seed": 20261206,
  "allow_unverified_cases": true,
  "allow_task_derived_cases": false
}
```

   - `base_score`/`base_score_feedback` = realistisches Moodle-Deployment
     (der reale PRT liefert nur Score + „Falsche Antwort.“).
   - `diagnosis_feedback` nur als Kontrast: reale Cases haben
     `diagnosis_code=null` → dieses Profil schließt alle 31 Fälle aus
     (Ehrlichkeit statt erfundener Diagnosen). Falls eine angereicherte
     Bedingung gewünscht ist, braucht sie eine bewusst autorisierte
     Hypothesen-Supplikation — **empfohlen: nicht tun**; statt dessen die
     Hypothesen-Hilfsmittel im Arbeitsbuch belassen.
   - `interaction_script` ist bei `include_chat_history=false` nicht
     erforderlich; Erstantworten sind Turn 0.

5. **Live-Budget:** alle 31 Fälle × 2 Profile × 2 Stufen = 124 Jobs > 80
   Budget-Einheiten/h → Live-Stichprobe statt Vollmatrix, z. B.:
   - 8 Kontrollfälle (R01, R03, R04, R14, R20, R21, R23, R29) × 2 Profile
     × 2 Stufen = 32 Jobs (~25 min bei 80/h), oder
   - 8 Kontrollen + alle 13 falschen Formen (nur `base_score_feedback`,
     Stufe 0) = 32 Jobs.
   Die **volle Verteilung bleibt im manuellen Arbeitsbuch**; der automatisierte
   Lauf misst die Kontroll- und Stufenkontraste.

6. **Ablauf je Lauf:** `validate` → `plan` (neues, leeres RUN_DIR) →
   `run --execute-live` (nur autorisiert; keine automatischen Retries) →
   `check` → `review-export` → manuelle Ratings (Arbeitsbuch der nächsten
   Runde) → optional getrennter Judge (`judge-rubric-1.0-v3` nach Phase-2-
   Kalibrierung) → `report`. Konfigurationsdrift blockt den Lauf; identische
   Hashes vor Resume prüfen.

7. **Auswertung nach der Realrunde:**
   - Manual-Arbeitsbuch → Konverter (Phase 2) → Kalibrierungsanker für den
     Judge (Paar R01–R16-ähnliche Kontrollen: „korrekt anerkannt?“).
   - F1 (Korrekt-Erkennung) wird erstmals unter realistischem Kontext
     messbar: Expectation je korrekter Kontrolle „Bestätigung anbahnen“.
   - F2: Paarvergleich identischer Frage über Fehlerfamilien →
     `compare_runs`-Paarungen je Fall/Bedingung/Stufe.

## Verifikation und Abhängigkeiten

- `openpyxl>=3.1,<4` in `requirements-evaluation.txt` (XLSX-Reader/-Writer).
- Neue Offline-Tests: `tests/test_evaluation_real_cases.py`,
  `tests/test_evaluation_manual_export.py` (importiert die Fixture-Helfer
  aus dem Realtest).
- Task-Datei muss Schema + `task_loader`-Tests bestehen; `cases-from-tasks`
  liefert unverändert 15 Fälle (cos-Task ohne `evaluation_examples`).
- Änderung der Task-/Profil-/Experiment-Dateien ändert Source-/Konditions-
  Hashes → neue RUN_IDs; keine nachträgliche Bearbeitung alter Runs.

## Offene Punkte (bewusst nicht stillschweigend entschieden)

- **Option C (`correct`-Diagnose-Zweig)** verlangt eine Schema-Enum-Erweiterung
  (`severity` kennt „correct“ nicht) — separater Change mit Schema/Task/
  Loader/Tests/Doku-Sync; nicht Teil dieser Umsetzung. Korrekt-Erkennung
  läuft über Score + PRT-Feedback (`base_score_feedback`).
- **Wording:** Reale Frage lautet „Bestimmen Sie die Ableitung der Funktion
  f(x) = cos(x^2+1).“ (Moodle-XML); für Komparabilität mit der AZ-Runde nutzt
  Task/Arbeitsbuch das identische Template-Wording der exp-Instanz. Ein
  Wording-Wechsel wäre eine eigene Bedingung (neue Task-/Korpusversion).
- **Judge-Kalibrierung** startet erst nach ausreichend bewerteten Ankern
  (n≥10 über Stufen; AZ 16 + Blätter 1–4 4 + Realrunde-Kontrollen).
- **Status der Hypothesen:** nicht verifiziert; vor Forschungspublication
  unabhaengiger Audit (STACK-Sandbox/Referenzprobe) erforderlich.
