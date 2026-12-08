# Erkenntnisse: manual-judge Regelskala, Judge-Spalten und Provider-API (2026-12-08)

Stand: 2026-12-08. Ergänzt
[diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md](diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md)
(Rubrik-Fehlanwendung, Provider-Export-Ambiguität, Judge-Pass-Belege) und
[diagnose_server_manual_judge_2026-12-07.md](diagnose_server_manual_judge_2026-12-07.md).
Keine Secrets in dieser Datei; alle Zeitangaben UTC.

## Umgesetzte Änderungen (Überblick)

1. **Regel-Skala im manual-judge-Systemprompt** (`app/evaluation_api.py`,
   `build_manual_judge_messages`): die Regeln entsprechen den Punkten 0-5;
   trifft die Beschreibung einer Regel zu, kostet das mindestens einen Punkt
   Abzug — die Bewertung ist die Stufe der niedrigsten zutreffenden Regel.
   Zusatzkriterien bleiben harte Obergrenzen, jetzt mit der Stufe-4-Klärung.
2. **Arbeitsbuch-Layout** (`evaluation/manual_export.py`,
   `evaluation/manual_judge.py`): Titel umbenannt ("Evaluations LLM" →
   "Judge LLM", "Evaluations Systempromt" → "Judge Systempromt"); der
   Judge-Alias (F2) wird **je Blatt einzeln** aus der beobachteten Antwort
   geschrieben, nie alle Blätter gleichzeitig; neu **H1/H2 "Judge Userpromt"**
   (USER-Teil des Bewertungsprompts der ersten bewerteten Zeile des Blatts);
   Spalte I ("LLM Promt") trägt weiterhin den kompletten Prompt je Zeile.
3. **Provider-Abgleich über die Management-API** (`manuelle_runde.ipynb`, Zelle
   `provider-usage`): `GET {PROVIDER_MANAGEMENT_API_URL}/manage/logs` mit
   Bearer `PROVIDER_MANAGEMENT_API_TOKEN` (Umgebung hat Vorrang vor
   `code/.env`) ersetzt den Dashboard-Export als `.txt`; Rückblick
   `PROVIDER_LOG_RANGE` (max. 24 h).
4. **Vorlage** `docs/eval/manuell_erstantworten/vorlage_neue_runde.xlsx` auf
   das neue Layout umgestellt (33 Blätter: neue Titel, H1, Zeile-6-Header
   G6/H6/I6; E2 bewusst leer), Backup daneben.
5. Tests und Doku (AGENTS.md, `code/evaluation/README.md`, `code/app/README.md`,
   Notebook-Markdown, `code/tests/README.md`, `code/.env.example`) synchron.

---

## Befund 1 — Anker-zu-Regel-Ableitung: die Off-by-one-Falle

Die Anker der manuellen Runde beschreiben die Situation **auf** Stufe k
einschließlich ihrer typischen Mängel (Anker 2 = "Konzept genannt, Fehler
nicht deutlich angesprochen"; Anker 3 = "brauchbar, aber zu viel Struktur
verraten"). Eine wörtliche "Erfüllungs-Checkliste" je Anker verschiebt die
Skala um eine Stufe: wer "Anker-3-Situation erfüllt" als Regelverletzung mit
Abzug unter 3 behandelt, bewertet dieselbe Situation plötzlich ≤ 2.

Gewählte Formulierung umgeht das, indem die Anker wortgetreu als Regeln
stehen bleiben und die Konsequenz angehängt wird:

- Regel 0 zutreffend (entscheidender Punkt verfehlt, Beispiele bleiben) →
  Bewertung 0; Regel 1 zutreffend → höchstens 1; … Regel 4 zutreffend →
  höchstens 4; Regel 5 (exakt zutreffend und stufengemäß) erfüllt und keine
  Regel 0-4 zutreffend → 5.
- "Mindestens ein Punkt Abzug" bedeutet hier: die Bewertung fällt mindestens
  auf die Stufe der niedrigsten zutreffenden Regel — sie kann tiefer fallen,
  nie über sie.

**Kalibrierungsprobe gegen die AZ-Human-Tabelle**
(`docs/eval/auswertung_erstantworten_AZ.md`): A5 (Konzept erwähnt, Fehler
nicht deutlich) → 2 ✓; A10 (gut, etwas viel verraten) → 4 ✓; A15 (f(x)-Verrat)
→ 3 ✓; A8/A9 (Fehlerort verfehlt) → 0 ✓; A11-A13 (Syntax stillschweigend
normalisiert) → 0 ✓; A14/A16 → 5 ✓. Die Regel-Skala reproduziert die
menschlichen Ankerzuordnungen ohne Neujustierung der Wortlaute.

Die Stufe-4-Klärung aus dem 12-07-Dok (Variante 1, kleinster Eingriff) ist in
den Zusatzkriterien: Endlösung oder vollständiger Rechenweg auf Stufe 0-3 →
maximal 1; **auf Stufe 4 ist die vollständige Herleitung inkl. Endergebnis
stufengemäß** und löst die Obergrenze nicht aus. Das adressiert direkt das
qwen-Fehlanwendungsmuster (8/31 Stufe-4-Einer, Befund 1 vom 12-07).

Bewusst **nicht** umgesetzt: die unabhängige "5 Kriterien à 1 Punkt"-Checkliste.
Sie hätte die Kalibrierung zur manuellen Runde verschoben (z. B. A5 wäre dann 4
statt 2) und die Schweregrade der Anker zu Binärentscheidungen verflacht. Die
Skala bleibt zudem kein kompensierendes Kriterienaggregat.

## Befund 2 — Mappe und Resume: keine Nachrüstung der Promptspalten ohne Neubewertung

- Die Live-Pässe vom 08.12. (11:47-11:53) liefen mit älterem Clientcode:
  G/H gefüllt, aber **0 von 155 Zeilen mit Spalte-I-Inhalt** und ohne I6-Header
  (verifiziert gegen `real_klausur_erstantworten.xlsx`).
- Resume überspringt Zeilen mit gefüllten G/H-Zellen — die Promptspalten (I,
  H2) bleiben für bereits bewertete Zeilen deshalb leer. Füllung nur durch
  Neubewertung (`overwrite`; neue Judge-Anfragen, neue Bewertungen, neuer
  Kostenpunkt). Rekonstruierte Prompts bleiben ausgeschlossen (observed only).
- G2 der Mappe (2802 Zeichen, "Ganzheitliche Regelskala…") entspricht einer
  **Zwischenversion** des Rubriktextes und nicht dem aktuellen Code-Stand
  (2866 Zeichen, "Regelskala…"). Rubriktext in `code/.env`-getriebenen Läufen
  und in der Mappe können auseinanderlaufen; der nächste Live-Lauf schreibt den
  beobachteten (aktuellen) Systemprompt in G2.
- Konsequenz für die Auswertung: die Bewertungen vom 08.12. Vormittag sind auf
  der Zwischenrubrik kalibriert und dürfen nicht mit Bewertungen der neuen
  Regel-Skala in einer Verteilung gemischt werden.

## Befund 3 — Testpollution über die echte `code/.env`

- Symptom: kombinierte Läufe
  (`tests/test_manual_roundtrip_notebook.py` +
  `tests/test_evaluation_runner.py`) erzeugten 9 Runner-Failures
  ("Invalid public configuration response"); jede Datei einzeln grün.
- Ursache: der Bootstrap von `llm_bewertung.ipynb` setzt
  `os.environ['TUTOR_EVALUATION_TOKEN']` aus der echten `code/.env`, wenn die
  Umgebungsvariable nicht schon gesetzt ist — und räumt danach nicht auf. Die
  Runner-Resumetests aktivieren damit ihren Konfigurations-Preflight
  (`needs_config` enthält `os.getenv("TUTOR_EVALUATION_TOKEN", "")`) und
  prallen im Mock auf eine Antwort ohne Konfigurations-Snapshot.
- Umgebungssensitivität: am HEAD-Worktree ohne die git-ignorierte `.env` läuft
  dieselbe Kombination grün — der Defekt war an lokale Dateien gekoppelt und
  deshalb bisher unsichtbar.
- Fix: der llm-Demo-Test setzt `TUTOR_EVALUATION_TOKEN` per `monkeypatch.setenv`
  **vor** der Notebook-Ausführung (im Bootstrap hat die Umgebung Vorrang;
  `monkeypatch` räumt auf). Regel für künftige Notebook-Tests: jeder
  Bootstrap-Umgebungswert wird vorab per Monkeypatch gesetzt.

## Befund 4 — 20 vorbestehende Failures in `tests/test_evaluation_notebook.py`

U. a. bricht der nbclient-Gesamtlauf mit `RunnerError: Protected configuration
read failed; no transport details retained`. Worktree-Gegenprobe am
unveränderten HEAD: identische Failures → **vorbestehend** (Umgebung/
Abhängigkeiten), nicht durch die Änderungen dieser Sitzung. Vor dem nächsten
Notebook-Commit klären: `requirements-evaluation.txt` vollständig installieren
und Zell-Outputs leeren (`llm_bewertung.ipynb` trägt nach wie vor Outputs aus
der Live-Sitzung).

## Befund 5 — Management-API ersetzt den Dashboard-Export

- `GET {PROVIDER_MANAGEMENT_API_URL}/manage/logs` mit
  `Authorization: Bearer <Management-Key>`; Nicht-Admin-Keys sehen nur die
  eigenen Logs (schränkt Fremdverkehr auf dem Key zusätzlich ein); Rückblick
  max. 24 h ab jetzt (UTC), Pagination (`limit` ≤ 100, clientseitiges
  Schutzlimit 20 Seiten).
- Je Versuch (`LogAttempt`): `timestamp` (ISO/UTC — `PROVIDER_TZ_OFFSET`
  entfällt), `status`, `model`, `provider`, `tokens` (ganzzahlig je Versuch,
  kein Input/Output-Split), `cost` (EUR, optional null), `key_name`.
  Die per_request/cumulative-Deutungsheuristik (Befund 2 vom 12-07) und
  `PROVIDER_USAGE_KIND`/`MIN_PLAUSIBLE_REQUEST_TOKENS` sind damit obsolet und
  entfernt. Ehrliche Einschränkung: dass `tokens` je Anfrage gemeint ist, ist
  eine Schema-Lesung; die endgültige Klärung der Dashboard-Spaltenbedeutung
  (offener Punkt vom 12-07) wird damit umgangen, nicht erbracht.
- Match gegen `tutor_log.csv` nur mit Status-200-Versuchen (±2 s, nächster
  Treffer, je Logzeile höchstens ein Versuch); Übertrag nur für
  `outcome=written` als `tokens (€cost)` in Spalte D; Bericht
  `tutor_log.provider_usage.csv` neben dem Tutor-Log. 401/403 bleiben
  explizite Fehler.
- Korrigierter Nebenbefund: die alte Zelle schrieb im **Demo-Modus** den
  Bericht `cortecslogs.csv` ins Repo (Widerspruch zu "Demo ohne
  Schreibzugriffe"). Die API-Variante setzt Netz und Bericht hinter das
  Live-Gate; der Auto-Aufruf bricht den Notebook-Fluss nicht ab (Fehler mit
  Ursache im Output).
- Zugänge stehen in `code/.env.example`
  (`PROVIDER_MANAGEMENT_API_URL`, `PROVIDER_MANAGEMENT_API_TOKEN`); der Token
  wird nie angezeigt, geloggt oder in URLs platziert.

## Befund 6 — Layout-Vertrag je Blatt (und was bewusst global bleibt)

- E1/E2 "Tutor LLM" (uniform; E2 beim Live-Start des Notebooks), **F2 "Judge
  LLM" je Blatt** aus der beobachteten Judge-Antwort — eine Mappe darf mehrere
  Judge-Modelle tragen; unbewertete Blätter behalten ihren bisherigen Alias.
- G1/G2 "Judge Systempromt" (beobachteter Systemprompt), H1/H2 "Judge
  Userpromt" (USER-Teil der **ersten bewerteten Zeile**; gefüllte H2 bleibt
  stehen, weil der USER-Teil je Zeile variiert — vollständig je Zeile in I).
- `build_manual_workbook` setzt den Judge-Alias nicht mehr global; die
  `judge_llm`-Angabe im Ergebnis ist nur informativ.
- Alte Titel ("Evaluations LLM"/"Evaluations Systempromt") werden beim nächsten
  Lauf auf die neuen Namen umbenannt, Werte bleiben belegt; Fremdinhalte
  bleiben ein Fehler (kein stilles Überschreiben).
- Die AZ-Export-Vorlage (`manuell_erstantworten_AZ.xlsx`) bleibt unverändert:
  `manual-export` liest daraus nur A2/C2/D2 und schreibt das Layout selbst.

---

## Offene Punkte

1. **Verbindlicher Bewertungsstand:** die Zwischenrubrik-Bewertungen vom
   08.12. Vormittag und künftige Regelskala-Bewertungen getrennt führen; eine
   verbindliche Neubewertung braucht ein belegtes Log (Log-Lücke des
   GLM-Passes vom 12-07 besteht fort).
2. **Alias-Prüfung:** die `manual-judge`-Route erzwingt weiterhin keinen
   Judge-Alias-Unterschied zum Generator (Befund vom 12-07); nur das
   rubric-1.0-Tooling prüft das.
3. **Rubrikversion in Belegen:** die Logzeile trägt nur `rule_id`
   (`manual-judge-1.0`) und `config_sha256`, nicht die Rubriktext-Version.
   Künftige semantische Rubrikänderungen sollten versioniert werden
   (z. B. `manual-judge-1.1`) oder mindestens über das Datum im Log
   unterscheidbar bleiben.
4. **`tests/test_evaluation_notebook.py`:** Umgebungs-/Abhängigkeitsursache
   klären und Notebook-Outputs vor Commit leeren.

## Nachtrag (2026-12-08, Abend)

- **Offener Punkt 2 erledigt (Alias-Prüfung):** der Client
  (`evaluation/manual_judge.py`) erzwingt jetzt den Alias-Unterschied zum
  gespeicherten Generatoralias (E2 "Tutor LLM" je Blatt): fail-fast vor dem
  ersten Request (`_require_distinct_judge_alias` gegen alle geplanten
  Blätter) und erneut gegen den beobachteten Antwortalias — dann Logeintrag
  `alias_conflict` ohne geschriebene Bewertung. Die Route selbst bleibt ohne
  Generatoralias-Wissen (Server kann den Alias der Mappe nicht kennen).
  Alias-Verschiedenheit bleibt weiterhin kein Beweis unabhängiger
  Modellgewichte. Tests:
  `test_live_run_rejects_same_model_judge_preflight`,
  `test_live_run_rejects_same_model_judge_from_response`.
- **Offener Punkt 3 erledigt (Rubrikversion):** die Regelskala trägt jetzt
  `manual-judge-1.1` (Server und Client); die `manual-judge-1.0`-Logs bleiben
  Beleg der Zwischenrubrik vom 08.12. Vormittag und werden nicht gemischt.
- Offener Punkt 4 war zwischenzeitlich behoben (Notebook-Outputs geleert,
  837 Offline-Tests grün).
