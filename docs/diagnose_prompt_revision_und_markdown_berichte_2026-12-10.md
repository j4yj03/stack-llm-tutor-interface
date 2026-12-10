# Erkenntnisse: Promptrevision, Rubrik-ID und Markdown-Berichte (2026-12-10)

Stand: 2026-12-10. Dokumentiert die Umstellung der Prompttexte auf die
versionierte Datei `code/config/promts/prompts.json` (`TUTOR_PROMT_REVISION`),
die Aenderung der Rubrik-ID der manuellen Skala auf
`manual-judge-<REVISION>` und die Markdown-Berichte der manuellen
Auswertung. Keine Secrets in dieser Datei; alle Zeitangaben UTC. Empirische
Vergleiche zwischen Revisionen sind noch nicht durchgefuehrt (offene Punkte).

## Umgesetzte Aenderungen (Ueberblick)

1. **Prompttexte als Daten** (`code/config/promts/prompts.json`): eine Datei,
   oberster Schluessel ist die Revision (`TUTOR_PROMT_REVISION`, Default
   `r1`). Eine Revision liefert alle Tutorbausteine (Rolle, Regellisten,
   Ausgaberegeln, zwolf Abschnittstitel) und beide Judge-Rubriktexte. Die
   Ausgangsrevision `r1` ist **wortgleich** mit den bisherigen Literalen in
   `app/prompt_builder.py` (erzeugt per Skript aus den Modulkonstanten und
   per Assertion gegen die alten Strings geprueft; alle bestehenden
   Prompt-Tests blieben unveraendert gruen).
2. **Fail-fast-Loader** (`app/prompt_texts.py`): fehlende/leere/doppelte oder
   unbekannte Schluessel, falsche Typen, unbekannte Platzhalter und unbekannte
   Revisionen verhindern den Start. Platzhalter werden per reinem
   `str.replace` ersetzt (kein `format`/`eval`): nur `{hint_level}`,
   `{level_name}`, `{level_goal}`, `{level_may_include}`,
   `{level_must_not_include}` (Rolle) und `{max_words}` (Wortlimitregel).
   Literale JSON-Klammern wie `{"hint": ...}` in der Structured-Output-Regel
   sind Daten, keine Platzhalter. Pfad (`TUTOR_PROMPTS_PATH`) und Revision
   sind env-konfigurierbar; ungueltige Werte failen beim Start.
3. **Revision als Metadatum, nicht im Hash**: `config_sha256` bleibt
   unveraendert (Golden-Hash-Test unangetastet). `prompt_revision` ist
   beobachtbar in `/health`, jeder Tutor-JSON-Antwort,
   `/api/evaluation/config` und jeder Judge-Antwort, im Experimentmanifest
   (`observed.prompt_revision`), in `Uebersicht!A1` der Mappen (die Summary
   erbt die Zelle), in `load_results`, in den Judge-Logs, in
   `summary.csv`/`report.md`/Paarvergleichen/`ausgaben.csv`, in der
   `response_identity`-Evidence der Checks, im HTML-Debugbereich und in den
   Markdown-Berichten.
4. **Rubrik-ID der manuellen Skala revisionsabhaengig**: die ID ist jetzt
   `manual-judge-<TUTOR_PROMT_REVISION>` (Default `manual-judge-r1`) statt
   `manual-judge-1.1`. Damit belegt die ID, welcher Rubriktext galt.
   `judge-rubric-1.0-v2` bleibt stabile protocol-2-Identitaet. Historische
   Logs mit `manual-judge-1.1` (und der Zwischenrubrik der 1.0-Logs) bleiben
   historisch und werden nie umetikettiert; sie sind nicht mit neuen Laeufen
   poolbar. Der Judge-Client kennt nur das Praefix `manual-judge-` und liest
   die konkrete ID aus der beobachteten Serverkonfiguration
   (`manual_judge_rule_id`) — er raet nichts; der Server der Revision r1
   bleibt mit alten Mappen-Workflows kompatibel, und aeltere Server antworten
   weiterhin mit `manual-judge-1.1`.
5. **Runner pinnt die Revision** (`evaluation/runner.py`): Health-Preflight
   beobachtet `prompt_revision`, vergleicht gegen die gepinnte Bedingung
   (Manifest, aus dem erwarteten Konfigurationssnapshot) und den vorherigen
   Lauf (Resume bei Wechsel untersagt). Je Antwort zaehlt ein
   Revisionswechsel als `configuration_mismatch` (Laufabbruch, keine
   Folgedispatchs). Fehlende Angaben bleiben unbekannt; aeltere Server ohne
   Revisionsfeld bleiben nutzbar, es wird nie geraten.
   `validate_public_configuration` gibt das additive Feld durch (String,
   1..100 Zeichen, sonst Fehler).
6. **Berichte und Logs**: `report.py` fuehrt die Revision in `summary.csv`
   (Gruppenschluessel), `report.md` (Spalte „Revision“), den Paarvergleichen
   (`reference_prompt_revision`/`prompt_revision`) und `ausgaben.csv`.
   Judge-Log der manuellen Skala und `judgements.jsonl` (rubric-1.0) tragen
   die beobachtete Revision je Zeile. Der neutrale Bewertungsbogen bleibt
   blind: `review_packet.csv` enthaelt die Revision **nicht**, nur
   `review_mapping.json` fuehrt sie.
7. **Manuelles Experiment**: `judge_experiment.py` beobachtet die Revision
   aus `/health` und jeder Antwort, schreibt sie ins Manifest und nach
   `Uebersicht!A1` (idempotent; eine zweite abweichende Revision in derselben
   Mappe ist ein Fehler). Tutor- und Judge-Runde brechen bei Drift ab
   (`prompt_revision_drift` bzw. `Promptrevisionsdrift`) — **vor** jedem
   Schreibvorgang. `extract_summary.py` kopiert A1 und meldet die Revision.
8. **Markdown-Berichte** (Schritt 11 der `auswertung.ipynb`):
   `write_markdown_report` schreibt die vollstaendige Auswertung eines
   Experiments ohne Code nach `derived/auswertung.md`;
   `write_overall_report` schreibt `runs/manual/Gesamtauswertung.md` mit
   mehreren Tabellen und je Promptrevision einem eigenen Kapitel. Beide
   fassen nur gespeicherte Werte zusammen; fehlende Werte stehen als „–“,
   nicht lesbare Experimente werden gemeldet, Experimente ohne beobachtete
   Revision stehen im Kapitel „unbekannt“.
9. **Sichtbarkeit im Notebook**: das Experiment-Notebook zeigt die Revision
   im Preflight („Promptrevision:“) und in der Judge-Zusammenfassung; der
   HTML-Debugbereich der Tutorseite zeigt sie neben Modell/Chat/Stufe (nur
   bei `DEBUG_MODE=1`).
10. Tests und Doku synchron: neue `tests/test_prompt_texts.py`, Erweiterungen
    in `test_judge_experiment.py`, `test_evaluation_runner.py`,
    `test_evaluation_report.py`, `test_evaluation_checks.py`,
    `test_tutor_rules.py`, `test_config.py`, `test_evaluation_judge.py`,
    `test_api.py`, `test_auswertung_notebook.py`; Doku (AGENTS.md,
    `code/config/README.md`, `code/evaluation/README.md`,
    `code/evaluation/notebooks/README.md`, `code/.env.example`,
    `docs/evaluation_protocol.md`, `docs/prompt_datenquellen.md`).

Gesamter Offlinestand: 988 Tests gruen (`pytest -m "not integration"`);
zwei bereits vor dieser Aenderung bestehende Fehler in
`tests/test_experiment_notebook.py` (Uebersicht!J2, Summary-Regenerierung,
per Stash als vorbestehend verifiziert) sind unabhaengig und offen.

---

## Befund 1 — Revision bewusst outside `config_sha256`: Konsequenz ist doppelte Driftpruefung

**Entscheidung (Nutzer):** die Revision geht nicht in
`public_configuration`/`config_sha256` ein. Konsequenz: zwei Laeufe mit
identischem Hash koennen unterschiedlichen Promptwortlaut nutzen. Der
Konfigurationshash allein ist daher **kein** Beleg fuer den Wortlaut; jeder
Vergleich muss `prompt_revision` separat pruefen.

**Umsetzung der Konsequenz:** jede Schicht, die Identitaet pinnt, prueft die
Revision jetzt getrennt und mit eigenen Fehlerpfaden:

- protocol-2-Runner: Health-Preflight und je Antwort
  (`configuration_mismatch`), Resume-Verbot bei Wechsel;
- manuelles Experiment: Preflight (`Promptrevisionsdrift`) und je Antwort
  (`prompt_revision_drift`), Tutor- und Judge-Runde;
- Judge rubric-1.0: die beobachtete Konfiguration traegt das Feld; Resume
  gegen alte Snapshots (ohne Feld) wird ueber `_comparable_snapshot`
  toleriert, solange der erwartete Snapshot die Revision nicht gepinnt hat —
  sobald er sie traegt, ist sie Teil des Vergleichs.

**Grenze:** innerhalb eines Revisionskeys ist eine In-place-Aenderung des
Dateiinhalts technisch nicht durch Identitaetschecks erkennbar (der Key
bleibt gleich). Revisionskeys sind deshalb nach erstmaliger Nutzung als
unveraenderlich zu behandeln; inhaltliche Aenderungen brauchen einen neuen
Key. Das gilt insbesondere fuer die Rubrik-ID, die nur den Key, nicht den
Inhalt belegt.

## Befund 2 — Evaluation-Paket bleibt frei von App-Importen

Erster Implementierungsansatz leitete die Rubrik-ID in
`evaluation/judge.py` aus `app.prompt_texts`/`app.schemas` ab; der
Bestandstest `test_converter_and_cli_do_not_import_server_or_use_network_or_database`
(Import-Guard gegen `app.*`) schlug sofort fehl, weil
`evaluation.__main__` → `evaluation.judge` beim CLI-Start `app` gezogen
haette.

**Loesung:** `evaluation/judge.py` definiert nur noch das Praefix
`MANUAL_SCALE_RULE_ID_PREFIX = "manual-judge-"` lokal. Die konkrete ID kommt
live ausschliesslich aus der beobachteten Serverkonfiguration;
`build_judge_payload` verlangt `rubric` jetzt explizit (der bisherige
Regression-Default mit fest codierter ID entfaellt). Serverseitig bleibt die
Ableitung in `app/prompt_texts.py` (`PromptTexts.manual_scale_rule_id`), und
`app/schemas.MANUAL_SCALE_RULE_ID` ist der Importzeit-Default der
ausgelieferten Revision. `JudgeRequest.rubric` ist kein `Literal` mehr,
sondern ein validierter String (unbekannte IDs -> Validierungsfehler), damit
neue Revisionen ohne Schemadatum funktionieren.

## Befund 3 — Driftpruefung des Judges muss vor dem ersten Schreiben greifen

Die erste Variante pruefte die Revisionsdrift des Judge-Laufs **nach** der
Rueckgabe von `run_judge` — zu spaet: die Bewertungen waren bereits in die
Mappe geschrieben (G/H). Die Pruefung wanderte in den Preflight von
`run_judge` (`expected_prompt_revision`, Fail-fast mit „kein Schreibvorgang“),
und `run_judge_round` uebergibt die im Manifest gepinnte Revision. Dies
spiegelt das bestehende Muster der Konfigurationsdrift
(`expected_config_sha256`) und verhindert Mischmappen, in denen Zeilen
unterschiedlicher Rubriktexte stünden.

## Befund 4 — Uebersicht!A1 als Revisionszelle: vertraeglich mit allen Lesepfaden

Die Nummernspalte der Uebersicht braucht keinen Titel; A1 trug bisher `"#"`.
Gewaehlt wurde A1 als Revisionszelle, weil

- `import_summary_ratings` Zeilen ueber Spalte B (Blattname) zuordnet und
  einen Zeilenversatz toleriert,
- `read_stack_status`, `consistency_problems` und
  `apply_human_mirror_formulas` erst ab Zeile 2 lesen,
- `extract_summary` zellgetreu kopiert und die Summary A1 damit erbt,
- und die INDIRECT-Formeln der Spalten J-R zeilenbezogen sind.

`read_prompt_revision`/`set_prompt_revision` behandeln `"#"`, leer und
`None` als „unbekannt“; eine zweite abweichende Revision in derselben Mappe
ist ein harter Fehler (ein Experiment = genau eine Promptrevision). Alte
Mappen ohne Revision bleiben „unbekannt“ und werden nie nachgetragen.

## Befund 5 — Runner: nur vergleichen, wenn beide Seiten etwas sagen

Die Antwortpruefung vergleicht die Revision nur, wenn der Lauf eine gepinnte
Revision **und** die Antwort eine Angabe traegt. Ein fehlendes Feld in der
Antwort wird so nicht als Drift fehlinterpretiert, sondern bleibt
explizit unbekannt; im Health-Preflight gilt die strengere Regel (gepinnt
und health ohne Angabe = Resume-Verbot), weil dort die Bedingungsauswahl
bewusst erfolgte. Aeltere Server ohne Revisionsfeld bleiben vollstaendig
nutzbar — der Lauf dokumentiert dann einfach keine Revision. Das entspricht
dem Prinzip „fehlende Evidenz bleibt fehlend, nie gut“.

## Befund 6 — Markdown-Berichte: nur Ergebnisse, Revisionskapitel, keine Rueckrechnung

- `write_markdown_report(EXP_DIR, df, summaries, tables=..., plots=...)`
  erzeugt je Experiment `derived/auswertung.md`: Kopf mit Promptrevision,
  Stufen-/Status-/Paartabellen, Heatmap, uebergebene Zusatztabellen
  (Kennzahlen, Verteilung, Status, Kosten), Abbildungsverweise und
  Einzelwerte. Kein Code, keine Codezellen; Tabellenrenderer ohne
  Fremdabhaengigkeit (`markdown_table`), fehlende Werte als „–“, Pipes
  escaped, Floats mit `%.6g` (damit Kosten wie `0.000153` nicht zu „0“
  kollabieren).
- `write_overall_report()` gruppiert alle Experimente eines Wurzelordners
  nach beobachteter Revision: Ueberblickstabelle (Mittelwert der
  Experimentmittel, nicht gewichtet), je Revision ein Kapitel mit
  Experiment- und Identitaetstabelle, nicht lesbare Experimente werden
  gemeldet. Laeufe ohne Revision stehen im Kapitel `unbekannt`.
- Beide Berichte sind deskriptiv: sie rechnen keine Ratings zusammen, keine
  kompensierende Gesamtnote, und sie unterscheiden nicht zwischen Human-
  und Judge-Herkunft in einer Kennzahl.

## Befund 7 — ID-Semantik der manuellen Skala nach der Aenderung

- `manual-judge-r1` (Default) identifiziert die Rubriktexte der Revision r1;
  `manual-judge-1.1` und `manual-judge-1.0` bleiben historische
  Bewertungsgenerationen und werden nie relabelt.
- Der Server-Nachweis der Rubrik ist die Kombination aus Rubrik-ID
  (revisionsabhaengig) und `prompt_revision` (Metadatum); die ID allein
  belegt den Wortlaut nur unter der Immutabilitaetsannahme aus Befund 1.
- Alias-Differenz (Judge ≠ Tutor) bleibt eine Kalibrierungsmassnahme und
  beweist weiterhin keine unabhaengigen Modellgewichte.

## Offene Punkte

1. **Keine empirischen Revisionsvergleiche**: die Werkzeuge (Runner-Pinning,
   Berichtsspalten, Gesamtauswertung) unterstuetzen Vergleiche zwischen
   Revisionen; durchgefuehrt wurde keiner. Ein Revisionsvergleich braucht
   je Revision eine eigene `condition_id`/`EXPERIMENT_ID`, gleiche Aufgaben,
   Modelle, Stufen und Stichproben — und eine manuell eingefrorene Baseline.
2. **Historische Luecke**: die bestehenden Mappen und Logs
   (`real_klausur_erstantworten.xlsx`, `qwen3_8-27b_multi_judge_1`,
   `exp-demo-001`) tragen keine Revision; sie bleiben im Kapitel
   „unbekannt“ und sind nicht mit revidierten Laeufen poolbar.
3. **Vorbestehende Testfehler**: `test_mocked_live_roundtrip_through_notebook_cells`
   und `test_summary_rated_check_ignores_avg_rows_and_honors_regenerate_switch`
   (Uebersicht!J2 bzw. Summary-Regenerierung) schlugen bereits vor dieser
   Aenderung fehl (per Stash verifiziert) und sind hier nicht verursacht;
   Reparatur steht aus.
4. **Inhaltliche Revisionsdisziplin**: kein Mechanismus verhindert das
   spaetere Ueberschreiben eines bereits genutzten Revisionskeys; der
   Schutz ist prozessual (Key als unveraenderlich behandeln). Ein
   Content-Hash der Promptdatei im Manifest waere die naechste Stufe,
   wurde aber nicht eingefuehrt, weil er die Revisions-Metadaten-Entscheidung
   (nicht im `config_sha256`) nicht umaussen soll.
5. **Live-Verifikation der Revisionskette** (Server r1 → Workbook A1 →
   Summary → Gesamtauswertung) steht gegen eine real laufende
   Tutorinstanz aus; alle Pfade sind offline getestet.

## Forschungsrahmen (unveraendert)

Die Revision ist eine konfigurierte Bedingung, kein Qualitaetsnachweis. Ob
ein Prompttext die Qualitaet der Tutorrueckfragen verbessert, ist eine
offene empirische Frage und nur ueber kontrollierte Vergleiche mit
getrennten Human-/Judge-Bewertungen, ausgewiesener Abdeckung (n/N) und
ohne Pools ueber Revisionen, Aufgabenvarianten oder Modelle beantwortbar.
Judge-Werte bleiben Kalibrierungsartefakte und werden nie mit Humanwerten
gepoolt oder in `ratings.jsonl` importiert.
