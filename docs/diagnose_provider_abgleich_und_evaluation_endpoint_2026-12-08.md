# Erkenntnisse: Provider-Abgleich ohne Tutorantwort, Arbeitsmappen-Titel und separater Evaluation-Endpoint (2026-12-08)

Stand: 2026-12-08. Ergänzt
[diagnose_manual_judge_regeln_provider_api_2026-12-08.md](diagnose_manual_judge_regeln_provider_api_2026-12-08.md)
und
[diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md](diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md);
die dortige Aussage „Spalte I trägt weiterhin den kompletten Prompt je Zeile"
ist damit überholt (Spalte I ist entfernt, siehe Befund 3). Keine Secrets in
dieser Datei; alle Zeitangaben UTC.

## Umgesetzte Änderungen (Überblick)

1. **Provider-Transfer nur mit vorhandener Tutorantwort**
   (`manuelle_runde.ipynb`, Zelle `provider-usage`): gemessene Tokenwerte
   (Spalte D) werden nur geschrieben, wenn die Zielzeile eine Tutorantwort in
   Spalte C hält; Zeilen ohne Antwort bleiben unberührt und erscheinen im
   Ergebnis als `skipped_no_answer`.
2. **Bereinigung der Realrunden-Mappe**
   `docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx`:
   27 gemessene Werte in Zeilen **ohne** Tutorantwort entfernt (Backup
   `real_klausur_erstantworten.backup-20261208-155547.xlsx` daneben); 10 Zeilen
   mit Antwort inkl. Judge-Bewertungen unangetastet.
3. **Titel-Disambiguierung Tutor vs. Judge** (`manual_export.py`,
   `manual_judge.py`, beide Notebooks, Vorlagen): D1
   "LLM Systempromt" → "Tutor LLM Systempromt", G6/H6
   "LLM Bewertung"/"LLM Begründung" → "Judge LLM Bewertung"/
   "Judge LLM Begründung", G1/H1 → "Judge LLM Systempromt"/
   "Judge LLM Userpromt". Die frühere Prompt-Spalte I ("LLM Promt") entfällt;
   Alt-Mappen werden beim nächsten Lauf automatisch umbenannt bzw. bereinigt.
   Alte Titel bleiben als Legacy-Werte akzeptiert (kein stilles Überschreiben
   fremder Inhalte).
4. **Umbenennung der Tutor-Provider-Konfiguration**: alle `LLM_*`-Umgebungs-
   variablen des Tutors heißen `TUTOR_LLM_*`
   (`TUTOR_LLM_API_MODE/BASE_URL/API_KEY/MODEL/TEMPERATURE/MAX_TOKENS/TIMEOUT/
   RETRY_DELAY/DISABLE_THINKING/ALLOWED_MODELS`); die Python-Konstante
   `ALLOWED_MODELS` und die Antwortfelder (z. B. `judge_model`) bleiben
   unverändert. `EVALUATION_JUDGE_MODEL` → `EVALUATION_JUDGE_LLM`.
5. **Optionale separate Evaluation-API** (`app/config.py`,
   `app/evaluation_api.py`, `app/llm/factory.py`): `EVALUATION_LLM_BASE_URL`
   und `EVALUATION_LLM_API_KEY` verteilen die Judge-Kosten auf eine zweite
   API; leer bedeutet die konfigurierten Tutor-Werte.
6. Tests, `code/.env` (mechanische Namensumbenennung, keine Wertänderung)
   und Doku (`.env.example`, `code/config/README.md`, `code/app/README.md`,
   `code/app/llm/README.md`, `code/evaluation/README.md`,
   `code/evaluation/notebooks/README.md`, `code/tests/README.md`, `AGENTS.md`,
   `README.md`, `Einstieg.md`, `docs/evaluation_protocol.md`) synchron.

---

## Befund 1 — 27 gemessene Werte ohne Tutorantwort: Log ≠ Mappenstand

**Beobachtung:** In `real_klausur_erstantworten.xlsx` trugen 27 Stufenzeilen
eine gemessene Token-/Kostenangabe in Spalte D, obwohl keine Tutorantwort in
Spalte C stand (R01 L1-L4; R02-R04 L1-L2; R07/R08/R10/R14/R15/R25/R26/R32
L0; R19/R29/R33 L0-L2). Zeilen mit Antwort (10) waren korrekt belegt.

**Ursachenkette:**

1. `transfer_provider_usage()` matcht Provider-Versuche nur gegen das
   Tutor-Log (±2 s, nächster Treffer, je Logzeile ein Versuch) und schrieb bei
   `outcome='written'` blind in die Zeile. `written` belegt aber nur, dass
   die Antwort **im Schreibmoment** gesetzt wurde — nicht, dass sie im
   **aktuellen** Mappenstand noch steht.
2. Der Mappenstand war älter als das Log: Antworten vom 2026-12-07/08 wurden
   nach Rückkopie/Backup-Überschreiben wieder entfernt (Backups der Mappe vom
   2026-12-08 15:35-15:39 belegen mehrfache Zustandswechsel), das Log blieb
   bestehen.
3. Damit enthielt D Werte für Zeilen, die im aktuellen Blatt nie bewertet
   werden konnten — Anzeige-und-Bewertungsinkonsistenz, keine Datenkorruption
   im Log.

**Fix:** Notebook-Guard (Antwortzelle prüfen vor dem Schreiben,
`skipped_no_answer`-Zählung; Header-Rename nur bei tatsächlichem Schreiben)
und einmalige Bereinigung der Realrunden-Mappe. Neu getestet:
`test_provider_usage_skips_rows_without_tutor_answer`.

## Befund 2 — R14-L0: 308 055 Token ist ein Cross-Match, kein Tutorverbrauch

Der Bereinigungsdiff zeigte auf R14-L0 `308055 (€0.006328)` — für eine
Hinweisgenerierung (~600-1900 Token in dieser Runde) unplausibel. Beleg im
Matchbericht (`tutor_log.provider_usage.csv`):

- Provider-Versuch: `2026-12-08T14:51:54.975000+00:00`, Modell
  **glm-5.3-flash**, Provider `entrim`, Key `TestAPIKey`, 308 055 Token.
- Tutor-Logzeile R14-L0 `written`: `2026-12-08T14:51:53.972644+00:00`,
  Modell **qwen3.8-27b** — 1,0 s Abstand, innerhalb des ±2-s-Fensters.

Der Tutorrequest (qwen3.8-27b) kann nicht die glm-5.3-flash-Antwort erzeugt
haben: Der Versuch gehört zu **anderem Verkehr auf demselben Key** und wurde
trotzdem zugeordnet. Der ±2-s-Zeitstempel-Match ist eine Heuristik ohne
Inhaltsgleichheit. In den 50 gematchten Versuchen war R14 der einzige
Fall mit Modellabweichung und der einzige Ausreißer (> 5000 Token); die
übrigen 49 liegen zwischen 647 und 1634 Token und wirken plausibel.

**Konsequenz:** Mit der Antwort-Sperre (Befund 1) fällt der fehlerhafte Wert
jetzt ohnehin weg (R14-L0 ist ohne Antwort). Zusätzlich sinnvoll und noch
offen: den Transfer um einen **Modellabgleich** erweitern
(`attempt.model` gegen `tutor_log.model_returned`) und abweichende Paare als
unzugeordnet zu melden, statt sie still zu übertragen.

---

## Befund 3 — Titel-Disambiguierung und entfernte Prompt-Spalte

Vorher trugen drei verschiedene Dinge das Kürzel „LLM": der Tutor-Generator
(D1/E2), die Judge-Bewertung (G6/H6) und der komplette Judge-Prompt (I).
Neu: **Tutor LLM** (D1 „Tutor LLM Systempromt", E2 „Tutor LLM") gegen
**Judge LLM** (F2 „Judge LLM", G6 „Judge LLM Bewertung", H6
„Judge LLM Begründung", G1/G2 „Judge LLM Systempromt", H1/H2
„Judge LLM Userpromt"). Die Spalte I („LLM Promt", kompletter Prompt je
Zeile) ist entfallen: der USER-Teil je Blatt steht in H2, der vollständige
Prompt bleibt in der Serverantwort bzw. dem Judge-Log
(`*.manual_judge_log.jsonl`); die Duplizierung in der Mappe brachte keinen
Mehrwert. `ensure_llm_columns` entfernt die Legacy-Spalte I beim nächsten
Lauf und persistiert die Bereinigung auch dann, wenn keine neue Bewertung
geschrieben wird.

Umbenannt wurden: `real_klausur_erstantworten.xlsx` (33 Rxx-Blätter),
`vorlage_neue_runde.xlsx` (33 Blätter) und die AZ-Vorlage
`manuell_erstantworten_AZ.xlsx` (16 Blätter, dort nur D1 — die A-Sheets
haben kein Judge-Modellblock); je Mappe ein Backup daneben.

---

## Befund 4 — `TUTOR_LLM_*` und der separate Evaluation-Endpoint

**Namensschema:** Mit der Trennung Tutor vs. Evaluation wurde der bisherige
Kern `LLM_*` mehrdeutig. Neu: `TUTOR_LLM_*` für den Generator (Startauswahl
und Hinweise) und `EVALUATION_*` für die Bewertung. `EVALUATION_JUDGE_MODEL`
heißt `EVALUATION_JUDGE_LLM`.

**Designentscheidungen:**

- `EVALUATION_LLM_BASE_URL` allein wäre nutzlos oder gefährlich: eine zweite
  API braucht typischerweise einen eigenen Key. Deshalb begleitet
  `EVALUATION_LLM_API_KEY` sie; leer = `TUTOR_LLM_API_KEY`. Ohne den Key-
  Fallback würde der Tutorkey unbesehen an einen fremden Endpoint gesendet —
  ein Credential-Leak-Risiko, das so explizit ausgeschlossen ist.
- API-Modus (`TUTOR_LLM_API_MODE`) und Modellallowlist (`ALLOWED_MODELS`)
  bleiben gemeinsam konfiguriert. Ein anderer Endpoint ist damit ein
  OpenAI-kompatibler (`saia`/`openai`-Client) bzw. ein anderer Ollama; die
  Judge-Aliasse müssen weiterhin in der Allowlist stehen (kein beliebiger
  Requestalias).
- `create_llm_client(mode, base_url, api_key)` akzeptiert Overrides;
  `SAIClient`/`OllamaNativeClient` halten Basis-URL/Key je Instanz. Der
  Tutor-Pfad bleibt ein parameterloser `create_llm_client()`-Aufruf.
- Snapshot-Hygiene: Der geschützte Konfigurations-Snapshot erhält nur das
  Boolesche `judge_base_url_configured` — URL und Key gehen nie in
  Snapshots, Logs oder Artefakte. `configuration_hash` ist dadurch unverändert
  (keine neuen Felder im `configuration`-Objekt).
- Authentifizierung: Der Judge läuft weiterhin **nur** über die geschützten
  Serverrouten; der Client ruft den Provider nie direkt an. Die Kosten-
  verteilung ist reine Serverseite (`code/.env`).

**Aktives Setup in `code/.env` (Nutzerstand):** Tutor-Generator
`qwen3.8-27b` auf SAIA; Judge `glm-5.3-flash` (Alias in der Allowlist
enthalten) über `EVALUATION_LLM_BASE_URL=https://api.cortecs.ai/v1` mit
eigenem Key. Der Provider-Abgleich der Management-API (`PROVIDER_MANAGEMENT_API_URL`)
misst weiterhin pro Request Token/Kosten — auch der Evaluation-Endpoint taucht
dort auf und wird wie bisher nur Status-200-Versuchen ±2 s zugeordnet; gemäß
Befund 2 gilt die Modell-Heuristik als offener Verbesserungspunkt.

**Vorsicht bei der Deutung:** Alias-Verschiedenheit (qwen3.8-27b vs.
glm-5.3-flash) beweist keine unabhängigen Modellgewichte; der Judge bleibt
ein Kalibrierungsartefakt der manuellen Runde, getrennt von Humanratings und
`judge-rubric-1.0-v2` (Bewertungen in G/H fließen nie in
Forschungskennzahlen).

---

## Test- und Verifikationsstand

- 801 Offline-Tests grün (`pytest -m "not integration"`), darunter neue Tests
  für: Judge-Endpoint/Key-Weitergabe, Fallback ohne Overrides, Snapshot-Flag
  ohne URL, Factory-Overrides, Legacy-Renames der Titel, Entfernung der
  Spalte I und der Provider-Transfer-Guard.
- Die 19 Fehlschläge in `tests/test_evaluation_notebook.py` bestehen identisch
  am HEAD-Baseline (Git-Worktree-Vergleich) — umgebungs-/snapshotbedingt,
  nicht durch diese Änderung; die bis dahin zusätzliche Outputs-Prüfung wurde
  durch Leeren der Zell-Outputs in `testbench.ipynb` behoben.
- Beide manuellen Notebooks sind nbformat-valid und behalten den
  Live-Gate-Vertrag (`MODE='demo'`-Verhalten offline unverändert).
- `code/.env` wurde ausschließlich im Variablen-Namen umbenannt; Werte wurden
  nicht angezeigt, nicht geloggt und nicht geändert.

## Offene Punkte

1. Provider-Transfer: Modellabgleich ergänzen (s. o.) und ggf. das Match-
   Fenster dokumentieren; der Bericht CSV bleibt Diagnosematerial, keine Metrik.
2. Judge-Alias-Differenz ist die einzige Werkzeugschranke; unabhängige
   Gewichte/Verlässlichkeit bleiben unbelegt (Befund 4).
3. Die Realrunden-Mappe enthält aktuell 10 Antworten mit Judge-Bewertung und
   gemessenen Werten; der Rest der Runde ist offen und folgt dem bereits
   dokumentierten Plan (`docs/eval/automatisierung_realplan.md`).

## Nachtrag (2026-12-08, Abend)

- **Offener Punkt 1 erledigt (Modellabgleich):** `transfer_provider_usage`
  in `manuelle_runde.ipynb` ordnet einen Status-200-Versuch nur noch zu,
  wenn sein Modell zum `model_returned` der Tutor-Logzeile passt (exakter
  Vergleich nach Strip; fehlt eine Seite, bleibt die Zuordnung mit
  `model_abgleich='unbekannt'` bestehen, aber der Bericht nennt es).
  Abweichende Paare (z. B. der Cross-Match aus Befund 2) werden als
  **Modellabweichung** gemeldet (`model_mismatch` im Ergebnis, eigene
  Spalten `mismatch_sheet`/`mismatch_level`/`mismatch_model` und
  `model_abgleich='abweichend'` im CSV-Bericht) und nie übertragen; die
  Logzeile bleibt frei, damit ein passender Versuch sie noch belegen kann.
  Tests: `test_provider_usage_reports_model_mismatch_without_transfer`,
  `test_provider_usage_transfers_unknown_model_match`.
- Match-Fenster: ±2 s, nächster Treffer, je Logzeile höchstens ein Versuch —
  im Notebook-Kommentar und README dokumentiert.
