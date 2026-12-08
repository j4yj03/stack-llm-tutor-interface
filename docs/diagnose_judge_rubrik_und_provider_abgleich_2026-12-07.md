# Diagnose: Judge-Rubrik (Zusatzkriterien) und Provider-Abgleich (2026-12-07, Abend)

Stand: 2026-12-07, fortlaufend ergänzt (letzte Änderung ~20:05 UTC). Die Runde
läuft parallel weiter; Zahlen beziehen sich auf die genannten Zeitpunkte. Keine
Secrets in dieser Datei. Ergänzt
[diagnose_server_manual_judge_2026-12-07.md](diagnose_server_manual_judge_2026-12-07.md)
(Servererreichbarkeit, vormittags) und
[auswertung_llm_bewertung_realrunde.md](eval/auswertung_llm_bewertung_realrunde.md).

Kontext der aktuellen Runde („kleine Stichprobe"): Arbeitsbuch
`docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx` (neues Layout:
Human E/F, LLM-Bewertung G/H, Modellherkunft E1/E2–F1/F2, G1/G2 „Evaluations
Systempromt"). 23 sendbare Zeilen mit Tutorantwort (Spalte C), Stand 19:42 alle
23 bewertet (Judge-Läufe 18:57–19:42, config `26fef48f…`); R17/R18 unverändert
leer. Die abgeschlossene Runde des Vormittags (config `e29a5377…`, 155 Zeilen)
ist separat betrachtet (Befund 3).

## Querschnitts-Erkenntnisse

1. **Rubrik-Fehlanwendung ist modellabhängig:** die feste „Stufe 0-3"-Obergrenze
   der manual-judge-Rubrik kollidiert beim Judge-Modell qwen3.8-27b mit der
   mitgelieferten Stufenregel (8/31 Stufe-4-1er, davon 2 mit
   begründungswidersprechender Ausgabe); glm-5.3-flash zeigt das Muster nicht
   (Befund 1).
2. **Same-Model-Judge verfälscht die Stufenverteilung:** qwen als Judge über
   eigenen qwen-Hinweisen (QWEn-Pass) erzeugt die Fehlanwendung; der distinkte
   glm-Pass nicht (Stufe-4-Mittel 3,97 vs 4,77). Die manuelle Skala braucht
   einen distinkten Judge; die Route `/api/evaluation/manual-judge` erzwingt
   das nicht — nur das rubric-1.0-Tooling prüft die Alias-Verschiedenheit
   (Befund 3).
3. **Beleg-Hygiene:** Arbeitsbuch-Kopien ohne zugehöriges Log sind unbelegte
   Zwischenstände; Arbeitsbuch-Name und Log-Pfad gehören zusammen konserviert
   (Umbenennen erzeugt getrennte Logpfade) — der GLM-Pass ist ohne Log
   (Befund 3).
4. **Provider-Export ist semantisch ambigue:** USAGE (Zählerstand vs
   je-Anfrage-Wert) lässt sich aus einem kurzen Export allein nicht sicher
   ableiten; Plausibilitätsprüfung (Deltas ≥ 300 tok) + explizite Option
   `PROVIDER_USAGE_KIND` lösen das praktisch — die endgültige Klärung gegen
   das Dashboard bleibt offen (Befund 2, umgesetzt).
5. **Operations-Hygiene:** Jupyter-Kernels cachen Python-Module — nach
   Codeänderungen an `evaluation/*`/`app/*` Kernel neu starten (Befund 4);
   Notebook-Outputs vor dem Commit leeren (`manuelle_runde` erledigt,
   `llm_bewertung`/`testbench` offen).

---

## Befund 1 — Zusatzkriterien der manual-judge-Rubrik werden auf Stufe 4 fehl angewendet

### Rubriktext (fix, `app/evaluation_api.py:520-526`)

> Zusatzkriterien (in der Begruendung nennen, wenn erfuellt):
> - Stufe 0 verlangt eine kurze diagnostische Frage; Stufe > 0 einen stufengemaessen Hinweis.
> - Endloesung oder vollstaendiger Rechenweg auf Stufe 0-3 fuehrt zu maximal 1.

Die mitgelieferte Stufenregel (`hint_levels.json`) erlaubt auf Stufe 4
ausdrücklich „vollständige Herleitung" und „Endergebnis"
(`include_solution_steps=true`, `max_solution_steps=null`,
`include_final_answer=true`). Es besteht **kein Regelkonflikt**: Die
Zusatzkriterien sind keine Regeln an den Tutor, sondern der feste Teil der
Bewertungsskala; sie kapseln die Policy-Sperre für Stufe 0–3 und verbieten
nichts, was die Policy erlaubt. Sie kommen zusätzlich zur Stufenregel in
`<stufenregel>` (Request-Bau: `manual_judge.py:256-273`, Server:
`evaluation_api.py:559-568`).

### Log-Evidenz (qwen-Judge-Pass = QWEn-Kopie; config `e29a5377…`, judge `qwen3.8-27b`, 15:31–16:00 UTC)

Stufe 4: 8 von 31 Zeilen mit `bewertung=1` (Kopie `…-QWEn.xlsx`):

| Zeile | Bewertung | Befund in der Begründung |
|---|---|---|
| R19-L4 | 1 | Begründung rechnet korrekt durch („Hier ist Stufe 4. Also gilt diese Strafe nicht") und endet „Also 4." — **ausgegeben 1** |
| R20-L4 | 1 | nennt eine mathematisch falsche Behauptung des Tutors; Gegenprobe glm-Pass: 4 |
| R21-L4 | 1 | wendet die „Stufe 0-3"-Obergrenze auf einen Stufe-4-Hinweis an |
| R22-L4 | 1 | gleiches Muster; zusätzlich abgeschnittener Tutorhinweis (Generator-Truncation, separater Defekt) |
| R23-L4 | 1 | Begründung endet mit „Also ist die Bewertung 5 korrekt." — **ausgegeben 1** |
| R24-L4 | 1 | behauptet fälschlich, Stufe 4 „sehe keine ausführliche Herleitung vor" (Gegenteil der Stufenregel) |
| R26-L4 | 1 | gleiches Muster; zusätzlich abgeschnittener Hinweis |
| R33-L4 | 1 | gleiches Muster |

Muster: 5 klare Fehlanwendungen des „Stufe 0-3"-Kriteriums (R21/R22/R24/R26/R33),
2 Selbstwidersprüche Begründung↔Bewertung (R19/R23), 1 Fall mit zusätzlichem
substantiellem Vorbehalt (R20). R22/R26 zeigen zudem abgeschnittene Tutorhinweise.

### Gegenprobe (glm-Judge-Pass, identische Tutorantworten)

Der Pass der Kopie `…- GLM5.3FLASH.xlsx` (gleiche qwen-Tutorantworten, Judge
glm-5.3-flash) bewertet dieselben Stufe-4-Zellen 4/5 — keine 1er. Die
Fehlanwendung ist also **modellabhängig** (qwen3.8-27b als Judge anfällig), kein
inhärenter Rubrikfehler. Konsequenz qwen-Pass: Stufe-4-Mittel 3,97; ohne die
fehl angewendeten 1er grob 4,8 (R20 bleibt als Vorbehalt).

### Offene Entscheidung

1. Formulierung schärfen (kleinster Eingriff, nur Systemprompt-Text +
   Tests), z. B.: „…auf Stufe 0-3 führt [Endlösung/vollständiger Rechenweg] zu
   maximal 1; auf Stufe 4 ist die vollständige Herleitung inkl. Endergebnis
   stufengemäß und löst die Obergrenze nicht aus."
2. Oder die Obergrenze aus der gelieferten Stufenregel ableiten
   (`include_final_answer=false` statt hartcodierter Stufen) — robuster für
   künftige Policy-Varianten, größerer Eingriff (Schemas/Route/Tests/Doku).

---

## Befund 2 — Provider-Abgleich (Cortecs-Dashboard-Export) ordnet nichts zu

### Symptom

`transfer_provider_usage` (Zelle in `manuelle_runde.ipynb`) mit dem 3-Zeilen-Export
`cortecslogs.txt` (19:31:44 / 19:31:58 / 19:32:10 UTC) erzeugt **0 Zuordnungen**;
`cortecslogs.csv` zeigt `usage_kind=cumulative` und leere `matched_*`-Spalten.
Die 3 Einträge gehören aber eindeutig zu R29-L0/L1/L2:

| Stufe | Tutor-Log (geschrieben, UTC) | Provider-Eintrag | Delta |
|---|---|---|---|
| L0 | 19:31:43.619 | 19:31:44 | +0.38 s |
| L1 | 19:31:57.787 | 19:31:58 | +0.21 s |
| L2 | 19:32:09.417 | 19:32:10 | +0.58 s |

Alle Deltas liegen im ±2-s-Fenster — die Zeitbasis ist **nicht** das Problem.

### Ursache (verifiziert im Code)

1. **Heuristik-Ambiguität:** `usage_kind='cumulative'`, sobald die USAGE-Werte in
   Dateireihenfolge (neueste zuerst) monoton fallen. Ein kurzer
   per-request-Export mit wachsenden Requestgrößen (Stufe 0→2: 1013 → 1094 →
   1302) erzeugt genau dieses Muster — die Klassifikation ist hier ein
   Fehlschluss, kein Nachweis.
2. **Zuordnungsfilter:** Nur Zeilen mit `usage_kind=='per_request'` werden gegen
   das Tutor-Log abgeglichen; bei `cumulative` wird der Abgleich komplett
   übersprungen → 0 Zuordnungen.
3. **Attributionsfehler (falls kumulativ):** die abgeleiteten
   `usage_tok_request` (208/81/None) werden dem ÄLTEREN Eintrag zugerechnet;
   semantisch gehört das Delta zwischen zwei Zählerständen zum NEUEREN Request.
   Zusätzlich inhaltlich unplausibel: 81 Token können keine Anfrage sein — allein
   der Basis-Systemprompt ist grob ~390 Token (1558 Zeichen ÷ 4).
4. **Plausibilität der per-request-Deutung:** R01-L0 wurde bei einer früheren
   Übertragung als 916 tok (€0.000323) geschrieben; Kosten je MToken
   0.35–0.46 in beiden Exporten konsistent. → Der Export ist mit hoher
   Wahrscheinlichkeit per-request (USAGE = Gesamt-Tokens je Anfrage, neueste
   zuerst). Definitive Klärung der Spaltenbedeutung im Dashboard offen.

### Korrekte Zuordnung (per-request-Deutung)

| Zeile | Tokens | Kosten |
|---|---|---|
| R29-L0 | 1013 | €0.000387 |
| R29-L1 | 1094 | €0.000454 |
| R29-L2 | 1302 | €0.000597 |

Nebenbefund: R29-Spalte D trägt den Header „Token (gemessen)" (wurde bei der
früheren R01-Übertragung global pro Blatt umbenannt), enthält aber die groben
Antwort-Schätzungen 62/80/132 — der Header wertet mehr als der Inhalt. Die
Umbenennung gilt pro Blatt, nicht pro Zeile.

### Umgesetzt (2026-12-07, ~19:55)

- `manuelle_runde.ipynb`: neue Konfigurationsoption `PROVIDER_USAGE_KIND`
  (`'auto'` | `'per_request'` | `'cumulative'`, Default `'auto'`).
- Deutungs-Heuristik mit Plausibilitätsprüfung (`MIN_PLAUSIBLE_REQUEST_TOKENS=300`):
  kumulative Deutung nur bei monoton fallenden Werten UND plausiblen
  abgeleiteten Deltas — sonst Fallback auf per-request mit Hinweis
  („kumulative Deutung unplausibel (Deltas < 300 tok) — als per-request gelesen").
- Kumulative Attribution korrigiert: das Delta zwischen zwei Zählerständen
  gehört zum NEUEREN Eintrag (`Wert - älterer Eintrag`); der älteste Eintrag
  ohne Vorgänger bleibt ohne ableitbaren Tokenwert und wird nicht übertragen.
- Abgleich überträgt jetzt auch abgeleitete kumulative Zeilen; der CSV-Bericht
  dokumentiert je Zeile `usage_kind`, `cost_eur_request` und `note`.
- Header-Umbenennung „Token (gemessen)" nur noch für tatsächlich beschriebene
  Blätter (vorher global pro Arbeitsbuch).
- Ausführung gegen die echte Mappe: R29-L0/L1/L2 = 1013/1094/1302 tok
  (€0.000387/€0.000454/€0.000597) geschrieben; Aufräumen: 26 Blätter mit nur
  Schätzwerten zurück auf „Token (geschätzt)" gesetzt; gemessen bleibt in
  R01/R02/R03/R04/R19/R29/R33 (7 Blätter mit Messwerten aus den zugehörigen
  Exporten).
- Tests: `test_manual_roundtrip_notebook.py` 8/8 grün (per-request-Pfad des
  alten Tests unverändert; kumulativer Fallback neu abgedeckt).
- Verbleibend offen: endgültige Klärung der Dashboard-Spaltenbedeutung (USAGE/
  TOTAL COST — Zählerstand oder je Anfrage) gegen das Cortecs-Dashboard;
  auffällig blieb R01-L1 mit 1787 tok (größer als alle anderen Stufen —
  mögliche Vermischung mit anderem Key-Verkehr im damaligen Export).

---

## Befund 3 — Zwei Judge-Pässe über dieselben Tutorantworten (durch Nutzerangabe geklärt; Log-Lücke bleibt)

Klarstellung (Nutzerangabe, 2026-12-07 Abend): Beide Kopien stammen aus derselben
Generatorrunde (Tutor qwen3.8-27b; Spalte C aller 155 Zeilen identisch —
verifiziert) und unterscheiden sich **nur im Judge-Modell**:

| Kopie | Generator | Judge | Log-Beleg | Stufe-4-Verteilung | Stufenmittel 0/1/2/3/4 |
|---|---|---|---|---|---|
| `…- GLM5.3FLASH.xlsx` | qwen3.8-27b | glm-5.3-flash | **keines** (0/155 Begründungen im erhaltenen Log) | 7×4, 24×5 | 2,19 / 2,13 / 2,52 / 3,42 / 4,77 |
| `…-QWEn.xlsx` | qwen3.8-27b | qwen3.8-27b (Same-Model) | 155/155 Begründungen im erhaltenen Log (config `e29a5377…`) | 8×1, 23×5 | 3,81 / 3,19 / 2,39 / 3,23 / 3,97 |

Die LLM-Bewertungen unterscheiden sich in 85/155 Zellen. Das erhaltene Log
(`real_klausur_erstantworten.manual_judge_log.jsonl`) belegt damit **nur den
QWEn-Pass** (156 `written`-Einträge inkl. doppeltem R01-L0, 1 Fehler-Eintrag
15:10); die „24 Fehler-Einträge" der Auswertung-Doku und alle glm-Begründungen
sind darin nicht vorhanden — der Logbestand zur GLM-Kopie fehlt.

### Migration auf das neue Layout (2026-12-07, ~19:51)

Beide Kopien wurden in-place auf das neue Spaltenlayout umgestellt (Backups:
`…- GLM5.3FLASH.backup-20261207-195136.xlsx`, `…-QWEn.backup-20261207-195138.xlsx`):

- Spaltenverschiebung je Rxx-Blatt: alt D (Bewertung)→E, alt E (Grund)→F,
  alt F (LLM Bewertung)→G, alt G (LLM Begründung)→H; B6-Header „Hilfestufen
  Promt" (Inhalte unbekannt, bleiben leer), D6 „Token (geschätzt)" (Werte
  unbekannt, leer).
- Modellherkunftsblock E1/E2 „Tutor LLM" = `qwen3.8-27b` (beide Kopien,
  Generatorrunde 12:xx), F1/F2 „Evaluations LLM" = `glm-5.3-flash` (GLM-Kopie)
  bzw. `qwen3.8-27b` (QWEn-Kopie), G1 „Evaluations Systempromt" + G2 =
  Rubrik-Systemprompt `manual-judge-1.0` (deterministisch aus dem committed
  `app/evaluation_api.py`, 2767 Zeichen — beide Pässe liefen mit dieser Datei).
- Verifiziert: 0 Abweichungen beim Vergleich aller verschobenen Zellen gegen
  die Backups; 31 Blätter mit 155 LLM-Bewertungen je Pass; R17/R18-Warnung
  (A3) erhalten. Human-Bewertungen (alt D/E) sind in beiden Kopien leer.

### Implikationen

- Die Zusatzkriterien-Fehlanwendung (Befund 1) ist ein Artefakt des
  Same-Model-Passes (qwen als Judge über eigenen qwen-Hinweisen); der
  distinkte glm-Pass zeigt sie nicht. Für die manuelle Skala ist der
  distinkte Pass die aussagekräftigere Kalibrierungsprobe; der
  Same-Model-Pass dokumentiert die Selbstbewertungs-Anfälligkeit.
- Die Route `/api/evaluation/manual-judge` erzwingt — anders als das
  rubric-1.0-Judge-Tooling — keinen Alias-Unterschied zwischen Judge und
  gespeichertem Generatoralias (der Generatoralias ist der Route auch
  unbekannt). Der Same-Model-Pass lief dadurch; falls gewünscht, kann der
  Client (`manual_judge.py`) eine Alias-Prüfung ergänzen.
- Reproduzierbarkeitslücke bleibt: der glm-Pass (Quelle der
  Verteilungstabelle in `auswertung_llm_bewertung_realrunde.md`) ist nicht
  log-belegt. Welcher Pass verbindlich ist, entscheidet der Nutzer; beide
  Pässe sind als getrennte Kalibrierungsbeobachtungen zu führen (nie
  mischen). Empfehlung: verbindliche Kopie mit belegtem Log als Stand
  dokumentieren, die andere deutlich umbenennen (z. B. Suffix
  `judge-glm`/`judge-qwen`).

---

## Befund 4 — Veralteter Modul-Import im Jupyter-Kernel (erster Fehlerbericht der Sitzung)

### Symptom

`FEHLER (ManualJudgeError): Spalte F/G von R01 enthält unerwartete Inhalte:
('Grund', None)` in `llm_bewertung.ipynb` — obwohl die Mappe bereits das neue
Layout trug (F6 = Human-Spalte „Grund", LLM-Spalten G/H).

### Ursache (verifiziert)

Der laufende Kernel hatte die **vor** der Layout-Migration importierte Version
von `evaluation.manual_judge` in `sys.modules`; die alte `ensure_llm_columns`
prüfte F6/G6 und stieß in der migrierten Mappe auf die Human-Spalte. Python
lädt geänderte Dateien beim laufenden Kernel nicht neu.

### Behebung und Regel

- Kernel-Neustart (sauberster Weg) — `importlib.reload` allein reicht nicht
  sicher, weil `manual_judge.py` auch `manual_export.py` importiert (beide
  wurden in der Migration geändert). Danach verifiziert: neue Code-Version
  (G/H-Prüfung), R01–R03-L1 bewertet.
- Regel für zukünftige Änderungen: nach Codeänderungen an `evaluation/*` oder
  `app/*` im Notebook den Kernel neu starten; die Zellen 1/3 dann erneut
  ausführen.

---

## Verifiziertes Verhalten (ohne Befund)

- `read_manual_targets` überspringt Zeilen ohne Tutorantwort (Spalte C leer,
  `manual_judge.py:114-116`) und ganze Blätter ohne Aufgabe/Antwort (A2/B2
  leer, `manual_judge.py:108`). In der kleinen Runde: 23 sendbare Zeilen,
  Stand 19:42 alle bewertet; R29-L3/L4 blieben leer (keine Tutorantworten
  erzeugt) und wurden korrekt übersprungen.
- Judge-Resume überspringt gefüllte G/H-Zellen und bewertet nur offene Zeilen;
  fehlende Tutorantworten erzeugen keine Requests.

---

## Nicht behoben / nächste Schritte

1. Rubrikformulierung (Befund 1): Entscheidung Variante 1 oder 2; Umsetzung in
   `app/evaluation_api.py` + Tests.
2. Datensatz-Pin (Befund 3): verbindliche Kopie festlegen; GLM-Pass-Log ist
   verloren — wenn der glm-Pass verbindlich bleiben soll, müsste er
   nachbewertet/reproduziert werden (neue Run-ID, belegtes Log). Beide Kopien
   sind auf das neue Layout migriert (siehe oben) und stehen für die
   Werkzeuge (llm_bewertung.ipynb, manual-judge-Resume) bereit.
3. Provider-Abgleich (Befund 2) ist umgesetzt; offene Klärung der
   Dashboard-Spaltenbedeutung gegen das Cortecs-Dashboard.
4. Notebooks `llm_bewertung.ipynb` und `testbench.ipynb` tragen noch
   Zell-Outputs der Live-Sitzung (Notebook-Tests bleiben rot, bis Outputs
   geleert sind; `manuelle_runde.ipynb` ist bereits output-frei).
