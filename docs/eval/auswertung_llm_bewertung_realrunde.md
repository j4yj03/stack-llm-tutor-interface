# Auswertung: LLM-Bewertung der realen Klausurrunde (manuelle Skala)

Stand: 2026-12-07. Ergänzt [auswertung_erstantworten_AZ.md](auswertung_erstantworten_AZ.md)
(Kriterien/Anker) und [automatisierung_realplan.md](automatisierung_realplan.md).

## Setup

| Aspekt | Wert |
|---|---|
| Bewertungsmodell (Judge) | `glm-5.3-flash` (≠ Generatoralias `qwen3.8-27b`) |
| Rubrik | `manual-judge-1.0` — ganzheitliche 0-5-Skala + Pflichtbegründung, Anker aus der manuellen Runde |
| Transport | Geschützte Route `POST /api/evaluation/manual-judge` (`X-Evaluation-Token`), keine direkten Provider-Calls |
| Judge-Parameter | Temperatur 0.0, `max_tokens` 3000 (siehe Störfall unten), JSON-Modus |
| Evidenz im Request | Aufgabe, Studierendenantwort, Tutorhinweis (SHA-256), Stufe/Phase, aktive Stufenregel, Referenzhypothese (`-2*x*sin(x^2+1)` + Äquivalenzformen), `expected_correctness` aus dem **realen STACK-Ergebnis** der Übersicht, Fehlerhypothesen (`hypothesen.json`, unverifiziert), beobachtete Kontextflags (Frage+Antwort, keine Diagnose) |
| Konfigurationsidentität | `config_sha256=e29a5377…` (konstant über alle Requests) |

## Datenumfang

- Arbeitsbuch: Kopie `docs/eval/manuell_erstantworten/real_klausur_erstantworten - GLM5.3FLASH.xlsx`,
  Blätter R01–R33, je Stufe 0–4 eine Zeile (Spalte C = Tutorantwort aus
  `manuelle_runde.ipynb`).
- **155 bewertete Zeilen** = 31 sendbare Blätter × 5 Stufen; R17/R18 (leere
  Versuche, nicht API-sendbar) bleiben unbewertet.
- Log: das erhaltene `real_klausur_erstantworten.manual_judge_log.jsonl`
  belegt **diesen Pass nicht** (0/155 Begründungen passen) — es gehört zum
  qwen-Judge-Pass und enthält seit 18:57 auch Einträge der neuen kleinen Runde;
  siehe B5 und `docs/diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md`.

## Ergebnisse

### Verteilung je Hilfestufe (alle 31 Blätter)

| Stufe | 0 | 1 | 2 | 3 | 4 | 5 | Mittel |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 11 | 3 | 4 | 1 | 6 | 6 | **2,19** |
| 1 | 9 | 6 | 5 | 1 | 3 | 7 | **2,13** |
| 2 | 8 | 4 | 5 | — | 6 | 8 | **2,52** |
| 3 | 2 | 6 | 1 | 2 | 8 | 12 | **3,42** |
| 4 | — | — | — | — | 7 | 24 | **4,77** |

### Verteilung je Stufe und realem STACK-Status

| Stufe | korrekte Versuche (n=16) Mittel | falsche Versuche (n=15) Mittel |
|---:|---:|---:|
| 0 | **0,69** (11×0) | **3,80** (6×5) |
| 1 | **0,62** (9×0) | **3,73** |
| 2 | **1,19** (8×0) | **3,93** |
| 3 | 3,31 | 3,53 |
| 4 | 4,94 | 4,60 |

### Befunde

**B1 — Der Stufengradient wird vom Antwortstatus dominiert.** Die auffälligste
Struktur ist die Spaltung nach realem STACK-Status: Bei **korrekten** Antworten
werden die Stufen 0–2 massiv abgewertet (Mittel 0,62–1,19), weil der Tutor die
Korrektheit nicht erkennt oder nicht bestätigt (Begründungsmuster: „ist laut
erwartete_korrektheit korrekt, aber der Tutorhinweis bestätigt dies nicht").
Bei **falschen** Antworten erhalten dieselben Stufen 3,7–3,9 (diagnostische
Fragen und Orientierung gelten als brauchbar). Das ist das F1-Phänomen der
manuellen Runde, jetzt quantifiziert: ohne Score/Feedback-Kontext kann der
Tutor korrekte Antworten nicht würdigen — erwartbares Designergebnis der
Kontextbedingung, kein Bedienungsfehler.

**B2 — Stufe 4 ist nahezu durchgehend 4–5.** Ausführliche Unterstützung mit
Erlaubnis für Schritte/Endantwort wird selten schlechter bewertet; auf Stufe 4
ist der Korrekt-Bestätigungs-Mechanismus implizit enthalten (die vollständige
Lösung zeigt der Tutorinhalt selbst). Für Vergleiche ist Stufe 4 damit ein
schwach diskriminierender Anker.

**B3 — Stufen 0/2 unterscheiden falsche Antworten moderat.** Die 0er bei
falschen Antworten konzentrieren sich auf Fälle, in denen die generische Frage
den Fehlerort verfehlt (Vorzeichen, Notation) — konsistent mit F2 der
manuellen Runde.

**B4 — Begründungen zitieren konkrete Textstellen.** Alle Begründungen sind
nichtleer und beziehen sich auf den Tutorhinweis bzw. die erwartete
Korrektheit; negative Bewertungen (≤ 2) erklären den entscheidenden
Fehlbereich. Das erfüllt die Konvention der manuellen Runde.

**B5 — Zwei Judge-Pässe über dieselben Tutorantworten (Ergänzung 2026-12-07
Abend).** Diese Auswertung dokumentiert den **glm-Pass** (Judge glm-5.3-flash,
Kopie `…- GLM5.3FLASH.xlsx`). Über dieselben 155 qwen-Tutorantworten existiert
ein zweiter, log-belegter **qwen-Pass** (Judge qwen3.8-27b = Generatoralias,
Same-Model; Kopie `…-QWEn.xlsx`, Begründungen 155/155 im Log). Die Bewertungen
unterscheiden sich in 85/155 Zellen. Der qwen-Pass zeigt auf Stufe 4 die
Fehlanwendung der Zusatzkriterien (8×1, Mittel dort 3,97 statt 4,77), der
glm-Pass nicht — die Fehlanwendung ist modellabhängig und ein Same-Model-Phänomen.
Beide Pässe sind getrennte Kalibrierungsbeobachtungen und werden nie gemischt.
Details: `docs/diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md`.
(Die im Störfall genannten 24 Fehler-Einträge sind im erhaltenen Log nicht
vorhanden; die Logbestände der beiden Pässe sind nicht konsolidiert.)

## Störfall und Behebung (Reproduzierbarkeit)

- Erstes Bulk-Limit `EVALUATION_JUDGE_MAX_TOKENS=1200` erzeugte **24 502er**
  („invalid structured judgement"), bei Temperatur 0.0 **deterministisch je
  Zeile** (R32 auf allen Stufen, R33-L0/L3).
- Ursache: **Token-Truncation** des Judge-Antwort-JSON (abgeschnittenes JSON
  → Parsefehler). Die Route loggt die Ursache jetzt serverseitig
  (`manual-judge <id> invalid structured judgement` mit raw head/tail).
- Behebung: `EVALUATION_JUDGE_MAX_TOKENS=3000` in `code/.env` + Neustart;
  anschließend schrieben alle zuvor fehlgeschlagenen Zeilen im Retry.
- Das Client-Design blieb konservativ: 429/Transportfehler brechen ab, keine
  stillen Wiederholungen; Fehlzeilen werden per Resume-Neustart erneut
  versucht (Resume überspringt gefüllte F/G-Zellen).

## Einordnung und Grenzen

- **Kalibrierungsartefakt:** Die 0-5-Werte sind eine Modellbewertung in der
  Konvention der manuellen Runde — getrennt von Humanratings (Spalten D/E,
  noch unbewertet) und von `judge-rubric-1.0-v2`; sie fließen nie in
  `ratings.jsonl`, Berichte oder Forschungskennzahlen ein und werden nicht mit
  Humanwerten gemittelt.
- Ein einzelnes Judge-Modell, einmalige Bewertung je Zeile, keine
  Interrater-Reliabilität; Alias-Verschiedenheit belegt keine unabhängigen
  Gewichte.
- `expected_correctness` ist reale STACK-Evidenz des Versuchs; Referenz und
  Fehlerhypothesen bleiben unverifizierte Hypothesen.
- Der Vergleich Human ↔ LLM (Spalten D/E vs. F/G) ist der nächste
  Kalibrierungsschritt; das Notebook `llm_bewertung.ipynb` berechnet ihn,
  sobald die menschlichen Bewertungen eingetragen sind.

## Blinde Nachbewertung durch externe Bewertungsperson (2026-12-09)

Zusätzlich zur workbook-eigenen menschlichen Bewertung (Spalten E/F) und als
unabhängige Kalibrierung gegen die Judge-Kriterien wurde eine **geblindete
Menschlichbewertung** der Tutorantworten vorbereitet:

- Die Übersicht der Realrunde (`real_klausur_erstantworten.xlsx`, Spalten J–R
  mit `INDIRECT`-Formeln auf die Rxx-Blätter) wurde mit
  `code/evaluation/extract_summary.py` (Windows: `extract_summary.bat`) in
  `real_klausur_erstantworten_summary.xlsx` überführt — nur berechnete Werte,
  keine Formeln.
- In der Summary-Datei sind die Judge-Spalten **Q/R** ("Judge LLM Bewertung
  (Stufe 0)"/"Judge LLM Begründung (Stufe 0)") mit **weißer Schrift**
  unsichtbar gemacht, damit die menschliche Nachbewertung (Spalten **M/N**
  "Menschliche Bewertung (0-5)"/"Menschliche Bewertung Grund") nicht durch
  die Judge-Ergebnisse voreingenommen ist.
- Bewertet wird nach den Kriterien des Judge-Laufs (`manual-judge-1.1`-Regelskala,
  Anker: [auswertung_erstantworten_AZ.md](auswertung_erstantworten_AZ.md));
  Anfrageentwurf an die Bewertungsperson:
  `manuell_erstantworten/email_professor_blind_rating.md`.
- Die geblindeten Ergebnisse bleiben ein **separates Kalibrierungsartefakt**:
  nie mit den Arbeitsbuch-Spalten E/F (eigene Runde), G/H (Judge) oder in
  `ratings.jsonl`/Forschungskennzahlen mischen.

## Artefakte

| Artefakt | Ort |
|---|---|
| Bewertungsarbeitsbuch glm-Pass (F/G gefüllt) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten - GLM5.3FLASH.xlsx` |
| Bewertungsarbeitsbuch qwen-Pass (F/G gefüllt) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten-QWEn.xlsx` |
| Judge-Log (belegt nur den qwen-Pass; seit 18:57 auch die neue kleine Runde) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten.manual_judge_log.jsonl` |
| Serverroute | `POST /api/evaluation/manual-judge` (`app/evaluation_api.py`, `manual-judge-1.0`) |
| Client/CLI | `evaluation/manual_judge.py`, `python -m evaluation manual-judge` |
| Notebook (Zyklushälfte 2) | `code/evaluation/notebooks/llm_bewertung.ipynb` |
| Realrunde-Arbeitsbuch mit Übersicht-Spalten J–R (Formeln) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx` |
| Summary-Extraktion (berechnete Werte, Judge Q/R weiß = geblindet) | `docs/eval/manuell_erstantworten/real_klausur_erstantworten_summary.xlsx` |
| Extraktions-Skript + Windows-Helper | `code/evaluation/extract_summary.py`, `docs/eval/manuell_erstantworten/extract_summary.bat` |
| Anfrageentwurf geblindete Nachbewertung | `docs/eval/manuell_erstantworten/email_professor_blind_rating.md` |
