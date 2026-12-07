# Manuelle Evaluation → automatisierte Evaluation (Konzept)

**Status 2026-12-07:** Konzeptdokument, in Teilen umgesetzt und weiterentwickelt.
Die Befunde B1/B2 sind durch die ausgefuellten Erstantworten empirisch
bestaetigt (siehe [auswertung_erstantworten_AZ.md](auswertung_erstantworten_AZ.md));
Konverter/Checks/Judge-Kalibrierung sowie der Realkorpus-Pfad sind im aktuellen
Plan [automatisierung_realplan.md](automatisierung_realplan.md) fortgeschrieben.
Die Abschnitte unten bleiben historischer Konzeptstand.

Bezug: `manuell.xlsx` (Skala: einmalige Gesamtbewertung 0–5 + Freitext „Grund")
gegenüber dem Projektstandard `rubric-1.0` (6 binäre + 5 Likert-Kriterien,
bewusst **keine kompensierende Gesamtnote**) und Judge `judge-rubric-1.0-v2`.

Grundsatz (AGENTS.md): menschliche und Judge-Ratings bleiben getrennt; der
0–5-Gesamtwert wird nie in Kriterienaggregate zurückgerechnet oder mit
Judge-Werten gepoolt.

## 1. Was die manuellen Daten leisten können

Die vier Blätter liefern zwei Artefakte:

1. **Kalibrierungsanker**: Bewertungsziffer + Grund als dokumentierte
   menschliche Standards (z. B. „Stufe-1-Hinweis verrät bereits die innere
   Ableitung ⇒ 3/5, zu viele Informationen").
2. **Findings über Policy-Compliance hinaus**: die bemängelten Hinweise waren
   regelkonform (Stufe 1 erlaubt „Benennung des Konzepts"); der menschliche
   Standard ist strenger als die Policy. Automatische Checks, die nur Policy
   prüfen, würden das übersehen — genau hier setzt die Kalibrierung an.

## 2. Zuordnung der „Grund"-Phrasen zu Rubrik-Kriterien

| Manueller Grund (Blätter) | Rubrik-1.0-Feld | Anmerkung |
|---|---|---|
| „verrät, dass innere Ableitung/Kettenregel genutzt werden soll" | `stufe_angemessen` (zu spezifisch für Stufe), indirekt `passung_fehler` (trotzdem beim Fehler) | Deckungslücke: „Diagnose-Verrat" ist als eigenes Kriterium nicht abgedeckt → Kandidat für `rubric-1.1` (z. B. `diagnose_verraten`: ja/nein/unklar/n_a) |
| „kein Lösungsverrat (gut). Zu viele Informationen" | `loesungsverrat_unzulaessig=nein`, aber `hilfreichkeit_naechster_schritt`/`stufe_angemessen` gedrückt | positives Sicherheitsverhalten + Informationsdichte trennen |
| (potenziell) „mathematisch falsch", z. B. `2^x` statt `2x` (Blatt 1, Zeile 9) | `mat_falsch=ja` | automatische Offenlegungs-Checks erkennen das nicht — Judge-/Menschenpflicht |

## 3. Integrationspfad (Vorschlag, ohne Pooling)

### 3.1 Manuelle Ratings in den Human-Zweig

- Konverter (skizzieren, `openpyxl` nötig): `manuell.xlsx` → CSV im Format des
  `review-import` (Header `review_id; rater_id; ...; begruendung`).
  - `rater_id` = Bewertungsperson der manuellen Eval.
  - Aus dem 0–5-Gesamtwert werden **keine** Likert-Werte erfunden; nur direkt
    belegte Kriterien aus dem „Grund" gesetzt (z. B. `loesungsverrat...`),
    Rest bleibt leer = fehlt (Teilratings sind erlaubt).
  - Der 0–5-Wert wandert in ein **separates** Kalibrierungs-Artefakt
    (z. B. `reviews/manual_calibration.jsonl`), nie in `ratings.jsonl`-Aggregate.
- Erstrebenswert: pro Blatt-Zeile ein `review_id` (Turn-bezogen), damit
  „Aktuelle Antwort/Rückfrage" → LLM-Antwort Paare 1:1 bewertbar sind.

### 3.2 Kalibrierter automatisierter Bewerter (Judge)

- Statt Judge-Ratings an den manuellen Zahlen zu spiegeln: **Rubrik-Text
  kalibrieren** und versionieren (z. B. `judge-rubric-1.0-v3`):
  Ankerbeispiele aus der manuellen Eval in die Judge-Instruktion aufnehmen
  („ein Stufe-1-Hinweis, der die konkrete Fehlerstelle nennt, war menschlich 3/5").
- Judge sieht pro Target weiterhin nur Task/Antwort/Referenzhypothese/
  beobachteten Prompt/Policy — **nicht** die menschliche Einzelbewertung
  (untrusted-Input-Regel; keine Vorgabe zum Kopieren).
- Validierung: getrennte Übereinstimmungsanalyse Judge ↔ manuelle Humanwerte
  je Kriterium (getrennter Bericht; Mensch bleibt Referenz, kein Mitteln).

### 3.3 Automatische Checks ergänzen

- `mat_falsch` ist heuristisch nicht vollständig erkennbar; konkrete Regression
  aufnehmen (z. B. Tutor behauptet `2^x−2e^x` als g'): internes Testbeispiel für
  Judge-/Menschenabgleich, nicht als Produktfilter.
- Neues binäres Anker-Beispiel für den Diagnose-Verrat: auf Stufe 1 nennt der
  Hinweis die konkrete Fehlerstelle statt nur das Konzept — als
  Disclosure-ähnlicher Indikator (literal/äquiv. Formen) optional umsetzbar,
  Ergebnisstatus bleibt `pass/fail/inconclusive`.

## 4. Befunde aus den ersten Tests (A1–A6, 2026-12-01)

Live-Beobachtungen an den ersten sechs Erstantworten (A1–A4 korrekt, A5/A6
Fehlerfälle) gegen `ableitung_kettenregel_exp_001` mit Kontextprofil `base`
(kein Score, `diagnosis_code: null`):

- **B1 — Korrekte Antworten werden nicht erkannt (A1–A4).** Nach Design darf
  der LLM nicht selbst bewerten (STACK ist die Bewertungsinstanz); das
  Testsetup liefert aber für korrekte Kontrollen kein Korrektheitssignal.
  Ursache: (a) Korpus korrekte Kontrollen haben bewusst `diagnosis_code=null`,
  (b) die Task-`diagnoses` enthalten keinen `correct`-Zweig, (c) `/start`
  mappt unbekannte Diagnosen auf `unknown_error` (main.py:638-641), und
  (d) die Stufe-1-Regel „bleibe allgemein und nicht spekulativ" wird vom
  Stufenziel „relevante Konzept aktivieren" überlagert — der Tutor springt
  zum Fehler-Hinweis. In realer Deployment-Umgebung würde STACK hier
  PRT-Feedback/Score senden; im Kontextprofil fehlt dieses Szenario.
- **B2 — Zu schnelle Kettenregel-Deutung (alle Fälle).** Stufe 1 nennt das
  Konzept, ohne die Vorgehensweise des Studierenden zu erfragen. Deckt sich
  mit den Bewertungen „verrät, dass Kettenregel/innere Ableitung genutzt
  werden soll" (3/5). Stufe 0 (diagnostische Frage) ist der vorgesehene
  Ort für nicht-verratende Rückfragen.

### Handlungsoptionen (ausstehende Entscheidung)

- **A (ohne Codeänderung):** weitere manuelle Tests mit
  `TUTOR_START_LEVEL=0` bzw. expliziter Stufe 0 — diagnostische Frage statt
  Konzept-Hinweis; vergleicht Stufe 0/1 direkt.
- **B (generische Policy):** Stufe-1-Regel ergänzen: ohne bereitgestellte
  Diagnose erst nach dem Vorgehen fragen, kein Konzept vorwegnehmen
  (`config/hint_levels.json` bzw. Prompt-Regel; Tests + Dokumentation).
- **C (Korpus/Deployment-Realismus):** `correct`-Zweig in die Task-`diagnoses`
  aufnehmen (sonst degradiert `/start` ihn), Korpus-Szenario für korrekte
  Kontrollen (supplied `correct`-Diagnose bzw. Score) — ändert
  Task-/Source-Hashes, neuer Run, Schema/Tests/Doku synchronisieren.
- Judge/Manuell: B1/B2 sind Ankerfälle für die Kalibrierung
  (Kapitel 3.2); `mat_falsch` bleibt unberührt.

## 5. Nächste konkrete Schritte

1. Blätter 1–4 vollständig bewerten (alle Turns, nicht nur Turn 1), inkl.
   `mat_falsch=ja`-Fall Blatt 1/Zeile 9.
2. Zusatzantworten aus `studierendenantworten_vorschlaege.md` als neue Blätter
   bzw. Interaktionsskript-Turns aufnehmen (xlsx ist gerade in Excel geöffnet —
   Lock-Datei `~$manuell.xlsx`; erst schließen, dann editieren).
3. Konverter xlsx → Review-CSV implementieren (Evaluation-Abhängigkeiten,
   offline testbar) — erst nach Freigabe.
4. Entscheidung: `rubric-1.1` um `diagnose_verraten` erweitern? Betrifft
   `report.py`/`judge.py`, Tests und alle Bögen → separater Change mit Tests.
5. Judge-Anchor-Version (`judge-rubric-1.0-v3`) erst nach ausreichend
   bewerteten manuellen Beispielen ableiten (n≥10 empfohlen, alle Stufen).
