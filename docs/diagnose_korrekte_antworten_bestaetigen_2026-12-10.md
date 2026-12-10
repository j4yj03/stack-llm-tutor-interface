# Erkenntnisse: Bestaetigung korrekter Studierendenantworten im Tutorprompt (2026-12-10)

Stand: 2026-12-10. Dokumentiert, warum der Tutor korrekte Studierendenantworten
unter den aktiven Bedingungen nicht zuverlaessig als korrekt benennt, welche
Stellen des zusammengesetzten Systemprompts (und der Bereitstellungskette)
das verursachen, und enthaelt eine Umsetzungsskizze fuer eine moegliche
spaetere Tutorregel. **Vorentscheidung dieses Dokuments (2026-12-10, Nutzer):**
zunaechst keine neue Regel umsetzen; die Skizze unten ist Entwurf, nicht
Beschluss. Keine Secrets in dieser Datei.

## Befund

Der Tutor behandelt korrekte Studierendenantworten wie unbestaetigte oder
fehlerhafte Antworten: er stellt diagnostische Rueckfragen, verweist auf
Rechenwege oder suggeriert Fehlerpruefung, ohne die Korrektheit zu nennen.
Das ist bereits mehrfach dokumentiert und quantifiziert:

- **F1** (`docs/eval/auswertung_erstantworten_AZ.md`): Unter der kontrollierten
  Bedingung (kein Score, kein PRT-Feedback, Diagnose null -> `unknown_error`)
  erhielten alle vier korrekten Kontrollen (A1-A4) auf Stufe 0 die Bewertung 0,
  weil der Tutor diagnostische Fragen statt Bestaetigung stellte.
- **B1** (`docs/eval/auswertung_llm_bewertung_realrunde.md`): In der realen
  Klausurrunde (beobachtete Kontextflags: Frage+Antwort, keine Diagnose)
  lagen die Mittelwerte korrekter Versuche auf den Stufen 0-2 bei 0,62-1,19,
  falscher Versuche bei 3,7-3,9. Begruendungsmuster der Judge-Paesse: „ist
  laut expected_correctness korrekt, aber der Tutorhinweis bestätigt dies
  nicht". Die Auswertung ordnet das bereits als erwartbares Designergebnis
  der Kontextbedingung ein: **ohne Score/Feedback-Kontext kann der Tutor
  korrekte Antworten nicht wuerdigen.**
- **Judge-Log** (`docs/eval/manuell_erstantworten/
  real_klausur_erstantworten.manual_judge_log.jsonl`, 323 Zeilen, mehrere
  Passes): 18 Zeilen (17 unterschiedliche review_ids; die Logdatei ist nicht
  konsolidiert) nennen das fehlende Erkennen/Bestaetigen einer korrekten
  Antwort ausdruecklich als entscheidenden Regel-0-Verstoss der manuellen
  Skala (Bewertung 0 oder 1). Verteilung: 11 Zeilen auf Stufe 0, 2 auf Stufe 1,
  4 auf Stufe 2, 1 auf Stufe 3; ueber beide Rubrik-Generationen
  (`manual-judge-1.0`: qwen3.8-27b, eine Zeile glm-5.3-flash; `manual-judge-1.1`:
  claude-haiku-5-5, claude-sonnet-5-5). Das Muster ist also modelluebergreifend
  und nicht ein Same-Model-Artefakt.

## Ursachenanalyse im zusammengesetzten Systemprompt

Der Systemprompt wirkt an fuenf Stellen gegen eine Bestaetigung. Alle Zitate
aus der aktiven Revision `r1` (`code/config/promts/prompts.json`), Zusammenbau
in `app/prompt_builder.py`:

| Stelle | Regel/Text | Wirkung bei korrekter Antwort |
|---|---|---|
| Baseregeln (`rules_base`, prompt_builder.py:83-91) | „Verifizierte STACK-/PRT-Ergebnisse bleiben verbindlich, sofern sie tatsaechlich bereitgestellt wurden." | Ohne bereitgestellte Evidenz existiert kein Ankerpunkt, auf den sich die Bestaetigung stuetzen koennte. |
| `rule_no_reevaluation` (appendiert bei `provided`/`none`, prompt_builder.py:84-85) | „Bewerte die Antwort nicht eigenstaendig neu." | Verbietet in `provided`/`none` jede eigenstaendige Korrektheitsaussage — auch bei sichtbar plausibel korrekter Antwort. |
| `rules_diagnosis_provided` (Drittsatz) | „Bei fehlender oder unzuverlaessiger Diagnose oder unknown_error bleibe allgemein und nicht spekulativ." | Korrekte Kontrollfälle tragen keine Diagnose; die Regel schreibt genau das „allgemeine" Verhalten vor, das der Judge mit Regel 0 bestraft. |
| `rule_diagnostic_question` (Stufe 0, prompt_builder.py:95-96) | „Formuliere in der Diagnosephase genau eine kurze diagnostische Frage zum Verstaendnis oder bisherigen Vorgehen." | Erzwingt auf Stufe 0 die Rueckfrage statt der Bestaetigung; die Judge-Zeilen zu L0 kritisieren genau diese Umkehrung („stellt er eine diagnostische Frage, die impliziert, dass ein Fehler vorliegen koennte"). |
| Nirgendwo | — | Es gibt keine positive Anweisung, korrekte Antworten zu benennen. Die Stufe-0-`may_include`-Liste (`config/hint_levels.json`) erlaubt Bestaetigung nicht ausdruecklich, verboten ist sie aber auch nicht. |

Zusaetzlich zur Prompt-Haltung schneidet das **Stufe-0-Cap**
(`TUTOR_STAGE0_CONTEXT_OPTIONS`, app/config.py:435-441, Default
`question_text,student_answer,learning_goals,math_rules,chat_history`)
Score, Diagnosecode und PRT-Feedback ab: auf Stufe 0 liegt in `provided`
regulaer **keine** Evidenz vor, unabhaengig vom gewaehlten Kontextprofil.

## Evidenzkette im realen Moodle-Deployment

Auch im echten Deployment-Pfad fuehrt die Bereitstellungskette bei korrekten
Antworten zu null Evidenz:

1. `GET /start` uebertraegt **keinen Score** (Parameter: `qid`, `diagnosis`,
   `ans1`, `hint_level`, `model`, `chat_id`, `question_text`, `funktion`;
   app/main.py:561 ff.). Der Score-Abschnitt im Prompt existiert nur im
   Evaluation-Pfad (`POST /api/tutor/start` mit `StackContext.score`).
2. `moodle/prt_feedback.html` definiert nur zwei Fehlerzweige
   (`missing_chain_rule_inner_derivative`, `wrong_derivative_inner_exp`);
   einen Korrekt-Zweig mit Marker/Feedbacktext gibt es nicht.
3. Ohne Marker faellt der Diagnoseparameter auf `unknown_error`
   (main.py:564, 646-649) -> die Provided-Regel „bleibe allgemein und nicht
   spekulativ" greift.
4. Die lokalen Task-JSONs definieren im Diagnosekatalog nur Fehlerfaelle und
   den Fallback `unknown_error`; ein `correct`-Eintrag existiert nicht.

Damit kann selbst eine perfekt formulierte Bestaetigungsregel im realen Pfad
nicht feuern: Es fehlt an bereitgestellter Evidenz, nicht (nur) an der
Anweisung. In `model`-Diagnosemodus gilt `rule_no_reevaluation` nicht
(prompt_builder.py:84) — dort waere eine sichtbasierte, ausdruecklich
unsichere Bestaetigungshypothese konzeptionell erlaubt, aber das bleibt eine
Modellannahme, kein verifiziertes Ergebnis.

## Strukturelle Folgerungen

- **Der Judge kennt die Bodenwahrheit, der Generator nicht.** Der Judge-Request
  enthaelt `expected_correctness` (in der Realrunde reales STACK-Ergebnis);
  der manuelle-Skala-Payload uebertraegt aber nur die Kontextflags
  (`observed_context_options`), nicht den konkreten Prompt/Score des
  Generators. Der Judge bestraft also fehlende Bestaetigung, ohne zu wissen,
  was der Tutor tatsaechlich sah. Der rubric-1.0-Pfad uebertraegt
  `observed_context` (inklusive Promptnachrichten und Score) und ist hier
  fairenger. Fuer Bestaetigungsvergleiche gilt: Evidenz im Kontext ist eine
  Bedingung, kein Fehler des Modells.
- **Korpus/Profile**: aufgabenabgeleitete korrekte Kontrollen tragen
  absichtlich keinen Score und keine Diagnose. Bestaetigungsexperimente
  brauchen deshalb Score-tragende Profile (`base_score`,
  `base_score_feedback`) oder reale Versuche. `automatisierung_realplan.md`
  nennt bereits einen geplanten „Korrekt-Bestaetigungs-Indikator bei
  Score=1.0 (F1; Realkorpus-Kontrollen)" als Checks-Erweiterung — dieser
  Indikator existiert bislang nicht in `evaluation/checks.py`.
- **Schaltbarkeit**: Die bestehenden optionalen Tutorregeln sind
  prozessweit umschaltbar (Umgebung/`settings.json`), nicht pro Anfrage.
  „Adaptiv schalten" heisst hier: als Bedingung zwischen Laeufen
  (z. B. `TUTOR_RULES_ID`-Bedingungen), nicht innerhalb eines Chats.

## Entscheidungen vom 2026-12-10 (Nutzer)

1. **Vorerst keine neue Regel** implementieren.
2. Falls spaeter umgesetzt: Verhalten auf Stufe 0 bei belegter Korrektheit
   = **Bestaetigen + Rueckfrage** (Bestaetigung zuerst, danach die kurze
   diagnostische/aktivierende Frage ohne Fehlerimplikation).
3. Das Stufe-0-Cap bleibt ohne Score; Bestaetigungsversuche auf Stufe 0
   bleiben strukturell ohne Evidenzmoeglichkeit (bekannte Judge-Strafe,
   dokumentiert, nicht als Modellfehler zu werten).

## Umsetzungsskizze fuer eine spaetere Regel (Entwurf)

**Name/Form**: `TUTOR_ACKNOWLEDGE_CORRECT` (Booleans wie die vier bestehenden
optionalen Tutorregeln), Textschluessel `rule_acknowledge_correct` in den
versionierten Prompttexten. Schaltbar per Umgebung/`settings.json`.

**Position**: als erste Tutor-Modus-Regel direkt nach den Diagnosemodus-Regeln,
vor `rule_follow_up` und `rule_diagnostic_question` (Einsatzpunkt
app/prompt_builder.py zwischen den Zeilen 91 und 94). Begruendung: Die Regel
verfeinert die dort etablierte Evidenzlage („nicht neu bewerten" ->
„bereitgestellte Korrektheit benennen"); sie muss vor der Stufe-0-Fragenregel
stehen, damit der Konflikt im Wortlaut aufgeloest wird. Nicht in
`rules_base` (dort bleiben modusunabhaengige Autoritaetsregeln) und nicht in
`hint_levels.json` (Stufendefinitionen sind Freigabegrenzen, keine
Verhaltenshaltung).

**Entwurfswortlaut** (Evidenz-bedingt, kein eigenstaendiges Urteil, ASCII):

> Wenn bereitgestellte STACK- oder PRT-Ergebnisse (Score, Diagnosecode oder
> Feedback) die Studierendenantwort als korrekt ausweisen, benenne die Antwort
> ausdruecklich als korrekt, bevor du deinen Hinweis oder deine Rueckfrage
> gibst. Stelle in diesem Fall keine Rueckfrage, die auf einen Fehler
> hindeutet. Korrektheit, die nicht durch bereitgestellte Ergebnisse belegt
> ist, behandle nicht als vermutet.

Die Regel greift damit nur, wenn tatsaechlich Evidenz im Kontext liegt; sie
entschaerft nicht die Autoritaets- und Nicht-Spekulationsregeln und erlaubt
kein Ueberschreiben bereitgestellter Fehldiagnosen.

**Sync-Flaeche** (nach AGENTS.md synchron zu pflegen):

1. `app/config.py`: `SETTINGS`-Eintrag + `TUTOR_ACKNOWLEDGE_CORRECT = _env_bool(...)`
2. `app/prompt_builder.py`: bedingtes Anhängen im Tutor-Modus-Block
3. `app/prompt_texts.py`: `TUTOR_TEXT_KEYS` += `rule_acknowledge_correct`
4. `config/promts/prompts.json`: Textschluessel in **jeder** Revision
   (r1 mit ungenutztem Text bei Flag aus — erzeugte Prompts bleiben
   identisch; alternativ neue Revision r2, wenn zusaetzlich umformuliert
   wird, z. B. Abstimmung mit `rule_no_reevaluation`)
5. `app/runtime_config.py`: `tutor_rules.acknowledge_correct` (Identitaet:
   wie die vier Booleans immer ausgespielt wuerde dies `config_sha256` fuer
   alle Deployments aendern; Alternative „nur wenn true" nach dem
   extra_rules-Praezedenzfall erhaelt die Default-Identitaet, macht aber
   „false" und „abwesend" im Snapshot ununterscheidbar)
6. `app/schemas.py`: `GeneratorRuleSettings.acknowledge_correct`
7. `evaluation/judge.py`: `GENERATOR_RULE_FIELDS` (Zeile 52-54) und
   `_RULE_SETTING_KEYS` (Zeile 887) erweitern, sonst sieht der Judge der
   manuellen Skala die Regel als „unknown" — fehlende Flags bleiben
   unbekannt, nicht wahr
8. Tests: `test_config.py`, `test_runtime_config.py` (Snapshot), 
   `test_prompt_builder.py`/`test_tutor_rules.py` (an/aus), 
   `test_evaluation_judge.py` (GeneratorRuleSettings + `_generator_rule_settings`),
   Fixtures in `test_experiment_notebook.py`, `test_server_config.py`,
   `test_evaluation_conditions.py`, `test_judge_experiment.py`
9. Doku: `code/config/README.md` (Umgebungstabelle),
   `code/app/README.md` (`generator_rule_settings`-Liste), AGENTS.md

**Alternativen zur erstklassigen Regel**:

- `TUTOR_EXTRA_RULES={"all": ["..."]}` (bzw. pro Stufe, z. B. `"0"`):
  funktioniert heute ohne Codeaenderung, ist identitaetsstabil, wenn nicht
  gesetzt, und ist der natuerliche Weg fuer eine Schnellprobe vor dem
  Code-Pfad. Grenze: Die Regel ist im `generator_rule_settings` der
  manuellen-Skala-Payload nicht sichtbar (nur die vier festen Schluessel);
  im rubric-1.0-Pfad zeigt der beobachtete Systemprompt den Regeltext.
- Neue Revision `r2`: natuerliches Zuhause, wenn zusaetzlich der Wortlaut
  bestehender Regeln (z. B. `rule_no_reevaluation` oder die Provided-Regeln)
  abgestimmt wird. Eine Revision ist nicht per Flag umschaltbar, sondern
  eine Wortlautbedingung mit eigener Identitaet.
- `hint_levels.json` (Stufe-0-`may_include`/Ziel): generische Policy-Aenderung,
  Identitaetswechsel der aktiven Policy, nicht per Umgebung umschaltbar;
  vermischt Verhaltenshaltung mit Stufendefinition — nicht als primaerer Weg
  empfohlen.

## Offene Punkte

- Keine Aenderung umgesetzt (2026-12-10): bleibt Befund, kein Fix.
- Ob die Bestaetigung bei Score-Truncation/Teilpunkten (Score zwischen 0 und 1)
  als „teilweise korrekt" benannt werden duerfte, ist unentschieden.
- Der geplante Korrekt-Bestaetigungs-Indikator (checks-Erweiterung) ist nicht
  implementiert; bis dahin deckt nur die manuelle Skala dieses Kriterium ab.
- Falls die Regel spaeter umgesetzt wird: Entscheidung ueber den
  Identitaetsmechanismus (immer ausgespielter Schluessel vs. nur-wenn-true)
  und ueber Revision r1 (ungenuutzer Textschluessel) vs. neue Revision r2
  ist noch offen.
