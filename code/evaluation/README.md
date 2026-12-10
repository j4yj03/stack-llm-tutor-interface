# Ordner `code/evaluation/`

Stand: 2026-12-07. Korpus- und bedingungsbasierte Tutor-API-Experimente:
technische Checks, Referenzkonsistenz, didaktische Expertenratings und optionale
Zweitmodellratings bleiben getrennt. Konzept:
[Evaluationsprotokoll](../../docs/evaluation_protocol.md); aktuelle Serververtraege:
[../app/README.md](../app/README.md); vollstaendige Umgebungsreferenz:
[../config/README.md](../config/README.md); Kriterien: [rubric.md](rubric.md).

## Grundregeln

1. Kein Import von `app.main`, kein direkter Providerclient und keine lokale
   Tutor-Datenbankinitialisierung. Generierung nutzt Tutor-Routen, der Judge
   `/api/evaluation/judge`. Live-Aufrufe speichern auf dem Server Chats: eine
   isolierte Datenbank verwenden. Die lokale Vorschau ist kein Serverprompt.
2. **Kein Netz ohne Freigabe**: `validate` und `plan` sind offline.
   `run --execute-live` bzw. `execute_judge_run(execute_live=True)` verlangen
   eigene Freigabe; vorhandene Keys/Tokens starten nichts von selbst. Ein
   zusaetzlicher Notebook-Config-GET braucht seinen eigenen expliziten Fetch-Gate.
3. Frischer Chat je Session (`Fall x Profil x Startbedingung x Modell x
   Wiederholung`). Ohne Skript ist ein Job eine einzelne Antwort. Explizite
   Skriptturns benutzen denselben Chat und haengen von erfolgreicher
   Vorgaengerantwort ab; Turns sind keine unabhaengigen Faelle.
4. Alle zehn Kontextflags sind in Profilen explizit. Im Default werden sie
   gesendet; `use_server_context=true` untersucht stattdessen beobachtete
   Serverdefaults. Profilflags bestimmen weiterhin die verfuegbaren Falldaten.
5. **Korpus trennt Input und Bewertung**: `tutor_context` (potentielle
    Request-Felder) vs. `evaluation_only` (Referenzen, Prüfstatus,
    Provenienz). Referenzschritte/-endloesung werden nur fuer die
    entsprechenden Profile in den Request uebernommen; beim Schritteprofil
    dient die Endloesung zudem als interner Guard-Wert. Bewertungsstatus,
    Aequivalentformen und Verifizierungs-/Bewertungsmetadaten gehen niemals
    an den Generator. `diagnosis_source` beschreibt separat die Herkunft eines
    bereitgestellten Fehlerszenarios, ohne PRT-Evidenz zu behaupten.
6. **Keine stillen Retries, kein stiller Modellwechsel**, unklare
   Transportversuche bleiben unklar; Resume wiederholt nichts automatisch.
7. **Telemetrie ehrlich**: nicht beobachtbare Werte (Token, Upstream-Versuche)
   bleiben `unbekannt`, werden nie geschätzt.
8. Eine Bedingung ist ein konfiguriertes Deployment, keine vom Client
   eingeschmuggelte Tutorregel. Hashabweichungen blockieren weitere Requests;
   alte Snapshots/Hashes niemals editieren, um Resume zu erzwingen.
9. Synthetische Referenzen und erwartete Fehler sind gemeinsame kontrollierte
   Hypothesen, keine objektiven PRT-Urteile. Liveausgaben sind empirisch;
   Offline-Demos/Mocks tragen weder Human- noch Judge-Forschungskennzahlen bei.

## Bestandteile

| Datei/Ordner | Verantwortung |
|---|---|
| `models.py` | Strenge Datenmodelle (unbekannte Felder → Fehler) |
| `corpus.py` | Fall-/Profil-/Experiment laden, Eignung, Request-Payload |
| `runner.py` | Deterministischer Session-/Turnplan, Bedingungsidentitaet, Serverpreflight, gewichtetes Budget, Journal und Resume |
| `server_config.py` | Expliziter geschuetzter Config-GET (`fetch_server_configuration`), offline geladener, gepruefter Public-Snapshot (`load_expected_configuration`); Credential-Echo abgewiesen |
| `prompt_preview.py` | Lokale Prompt-Vorschau (Doppelguard greift; kein beobachteter Serverprompt) und `read_jsonl`-Helfer |
| `checks.py` | Automatische Prüfungen + begrenzte symbolische Formelprüfung |
| `report.py` | Human-Review-Export/-Import, bedingungs-/phasen-/turnbewusste Reports und `compare_runs` |
| `task_cases.py` | Offlineableitung authored Taskbeispiele; niemals STACK-/PRT-Verifizierung |
| `real_cases.py` | Reale Klausurversuche aus authorisiertem Export erfassen (offline); Provenance `real_attempt`, Referenz bleibt `pending` bis unabhängiger Audit |
| `judge_export.py` | Manuelle Bewertungsarbogen (XLSX) im AZ-Layout aus einem Realkorpus erzeugen; beobachteter Kontext/Systemprompt aus der Template-Mappe |
| `judge.py` | Zusammengeführtes Judge-Modul: Offline-Judgeplanung, eigener Live-Gate, getrennte Modellratings und optionale Human-Abweichungsvergleiche (rubric-1.0) **plus** die manuelle Skala (0-5 + Begründung) über die geschützte Route `judge` mit der revisionsabhaengigen Regel `manual-judge-<TUTOR_PROMT_REVISION>` (aus der beobachteten Serverkonfiguration, nie geraten); ein Transport, `JudgeError`/`JudgeRunError` |
| `__main__.py` | CLI: cases-from-tasks/cases-from-export/judge-export/judge/validate/plan/run/check/review-export/review-import/report |
| `rubric.md` | Bewertungsraster (rubric-1.0) mit Skalenankern |
| `data/` | Profile und aelterer Fixture-Korpus; optional spaeter `cases_research.jsonl` fuer verifizierte externe Bewertung |
| `experiments/` | Protocol-2-Piloten `rule_comparison.json`, `start_comparison.json`, `adaptation_comparison.json`; historische Protocol-1-Presets bleiben unveraendert |
| `notebooks/experiment.ipynb` | **Manuelles Experiment (Teil A) bis zur Fragebogen-Summary**: eine `EXPERIMENT_ID` je Lauf, Demo-Standard (kein Netz, keine Dateien), Tutor- und Judge-Batch nur über Buttons nach dem Live-Gate; endet mit Zelle 7.1 (Fragebogen-Summary). Bibliothek: `evaluation/judge_experiment.py`. Phase 3, Ergebnisse, Export und Kennzahlen/Plots liegen im `auswertung.ipynb`. Funktionsverlust gegenüber der entfernten interaktiven Testbench: keine Bedingungsmatrix, kein `rubric-1.0`, kein `compare_runs` (nur Bibliothek/CLI). |
| `notebooks/README.md` | Beschreibt alle Notebooks und den manuellen Evaluationszyklus |
| `notebooks/auswertung.ipynb` | **Aktuelle Auswertung (F11)**: Phase 3 (Mensch bewertet die Summary M/N, optionaler Transfer in die Mappe), Ergebnistabellen (`summarize_results`), Export (`results_long.csv`, `summary_*.csv`), Kennzahlen Human ↔ Judge je Judge-Modell, Verteilungen, Plots (matplotlib) und optional `auswertung_*.csv`; offline, output-frei |
| `imports/` | Rohdaten der späteren STACK-/Moodle-Exporte (git-ignoriert) |
| `runs/` | Laufartefakte (git-ignoriert) |

Der aktuelle empirische Hauptpfad (`eval-protocol-2`) untersucht kontrollierte
Task-/Fehlerhypothesen ohne PRT-Voraussetzung. Ein spaeterer evidenzbasierter
STACK-/PRT-Vergleich ist ein eigener Untersuchungsabschnitt; das alte
`context_core`-Preset definiert nicht die Voraussetzungen aller Forschung.
Diese Studienabschnitte sind keine Tutor-Hilfestufen oder API-Phasen.

## Kontextprofile

| Profil | extras gegenüber base | Zweck |
|---|---|---|
| `base` | — | Aufgabe + Antwort |
| `base_score` | tatsächlicher Score | reales Deployment ohne Feedbacktext (Score 0.0/1.0 ist realer Wert, nicht Fehlen) |
| `base_score_feedback` | Score + Feedbacktext | reales Deployment mit generischem PRT-Feedback, ohne Diagnosecode |
| `diagnosis` | Diagnosecode | strukturierte Diagnose |
| `feedback` | bereitgestellter Feedbacktext | Feedback ohne Code, Herkunft bleibt separat |
| `diagnosis_feedback` | Code + Feedback | inkrementeller Feedback-Effekt |
| `knowledge` | + Lernziele + Regeln | Fachkontext |
| `steps` | + Referenzschritte | Standardvergleich auf Stufe 3; Verifizierung nicht automatisch gegeben |
| `solution` | + Referenzendloesung | Standardvergleich auf Stufe 4, getrennt von frueher Unterstuetzung |

`include_chat_history` ist in den festen Profilen `false`. Score ist im
realszenariopfad `base_score`/`base_score_feedback` ein echter beobachteter
Wert; in den übrigen festen Profilen bleibt er aus.
Explorative Profile duerfen nur verfuegbare Falldaten anfordern: Score `null`
ist fehlend, `0.0` ist ein echter Wert. Schritte brauchen auch die passende
Referenzendloesung als internen Literalguard, selbst wenn das Finalflag aus ist.
Fehlende benoetigte Daten schliessen eine Zelle aus, statt den Kontext still
zu verkleinern. Ein Historienprofil verlangt ein explizites Interaktionsskript;
bei einem frischen Einzelturn wird es durch die Experimentvalidierung abgewiesen.

Die effektiven Flags koennen von angeforderten Flags abweichen: Stage 0 kappt
nach konfigurierter Obergrenze, `model|none` blendet Diagnose/Feedback aus.
Vergleiche diese dokumentierten Filter mit den zurueckgegebenen Flags, nicht
mit einem angenommenen Default. Score wird durch die Diagnosemodi nicht entfernt.
Wichtig: `include_final_answer=false` bedeutet „Referenzendlösung nicht im
Prompt“ — die **Ausgabe**-Erlaubnis richtet sich nach der aktiven Stufenpolicy.
Bei Defaultstufe 4 ist eine Endloesung auch ohne Promptreferenz nicht automatisch
ein Regelverstoss. Der Bericht fuehrt
`complete_solution_present` und `prohibited_disclosure` deshalb getrennt.
Bei angepassten Policies ist die tatsaechliche Freigabe massgeblich, nicht
pauschal die Zahl 4. Im General-Modus ist die didaktische Outputpolicy inaktiv;
die Prompt-Doppelfreigabe fuer Referenzen bleibt trotzdem verpflichtend.

## Deploymentbedingungen

`Experiment` modelliert eine kontrollierte Bedingung, nicht einen globalen
Mix von Deploymentparametern innerhalb eines Laufs:

| Feld | Default | Bedeutung |
|---|---|---|
| `condition_id` | `default` | Eindeutiges Label fuer die untersuchte Deploymentbedingung |
| `expected_config_sha256` | `null` | Optional vorab gepinnter SHA-256 der geheimnisfreien Serverkonfiguration |
| `level_mode` | `direct` | Direkte Zielstufe oder `server_start` |
| `use_server_context` | `false` | Kontextflags im Request senden oder Serverdefaults beobachten |
| `interaction_script` | `[]` | Explizite geordnete Folgefragen, simulierte Intervalle/Signale und optionale Zielstufen |
| `request_budget_units_per_hour` | `80` | Gewichtetes gemeinsames Budget fuer dieses serielle Runjournal |
| `max_generations_per_hour` | `35` | Zusaetzliche Obergrenze logischer Generatorrequests |
| `allow_unverified_cases` | `false` | Bewusste kontrollierte Hypothesen statt unbelegt als verifiziert auszugeben |
| `allow_task_derived_cases` | `false` | Separater Opt-in fuer aus Taskbeispielen abgeleitete synthetische Faelle |

`level_mode="direct"` sendet explizite `hint_levels`, einschliesslich 0.
Das Evaluationsmodell erlaubt `0..32`; die beobachtete Serverpolicy kann den
Bereich weiter einschraenken. `server_start` verlangt `hint_levels=[0]`
(auch Kontrollen mit Level 0), sendet aber `hint_level=null`. Die 0 im Plan
ist dann **nur Platzhalter**, keine Behauptung ueber die gewaehlte Stufe.
Effektive Stufe, Baseline und Phase sind beobachtete Outcomes.

Serverdefaults: Startlevel 1, Modus `fixed`; `individual` fuehrt vorher eine
weitere LLM-Auswahl durch. Fuer den Vergleich feste versus individuelle
Startwahl `server_start` benutzen, sonst umgeht eine explizite Stufe die
Startbedingung. Auswahl- und Antwortprompts separat sichern. Stufe 0 beurteilt
eine diagnostische Frage, nicht einen rechnerischen naechsten Schritt.
Die gemeinsame Pilotbaseline wird nach einer dokumentierten Auswahlregel
manuell festgelegt und eingefroren; keine automatische Optimalauswahl durch
die Suite. Betriebsdefault 1, persistierte Chatbaseline und Profil `base` sind
davon verschiedene Begriffe. Individuelle Auswahl nutzt die Requestflags
geschnitten mit Stage-0-Cap, nicht einen unabhaengigen HTML-Defaultkontext.

Eine Bedingung kann beispielsweise diese Felder eines vollstaendigen
Experiments setzen; ein neuer Run muss die gesamten Inputs einfrieren:

```json
{
  "condition_id": "model-analysis-adaptive",
  "expected_config_sha256": null,
  "level_mode": "server_start",
  "hint_levels": [0],
  "use_server_context": true,
  "interaction_script": [
    {"message": "Ich verstehe nicht.", "elapsed_seconds": 130,
     "confusion_signal": true}
  ],
  "request_budget_units_per_hour": 80,
  "allow_unverified_cases": true,
  "allow_task_derived_cases": true
}
```

`null` bindet erst beim initialen autorisierten Preflight die beobachtete
Identitaet; es ist kein vorab verifizierter Bedingungsnachweis. Fuer geplante
Vergleiche einen echten `expected_config_sha256` aus einem autorisierten
Config-Snapshot setzen. `create_run(expected_config=...)` kann einen bereits
gespeicherten Snapshot offline pruefen/einbetten; der CLI-Plan nutzt den
Hash aus der Experimentdatei und liest die Korpusdatei aus `--cases`.

Jede initiale Liveausfuehrung und jedes Resume beobachtet `/health`. Fuer
Hashpin, Serverstart, Serverkontext, Skript oder vorhandenen Evaluationtoken
wird auch `GET /api/evaluation/config` gelesen. Health-/Confighash, vorheriger
Runtime-Snapshot und Responseidentitaet muessen uebereinstimmen. Manifest,
Plan, Bedingungen, Skript, Corpus/Profile, lokale Policy und Quellen werden
separat gehasht. Die lokale Policydatei ist keine Behauptung ueber das Deployment;
aktive Policy aus Response/Serverconfiguration hat bei modernen Checks Vorrang.
Die Hauptanwendung haelt diesen Stand in `app.state.hint_policy`: Config-GET
und Health nutzen dieselbe aktive Policy ohne Datei-Hot-Reload. Geaenderte
Umgebungs-/Policywerte brauchen Prozessneustart und eine neue Laufidentitaet.

Tutor-`config_sha256` identifiziert `tutor-config-1`, nicht die Judgeparameter.
Der geschuetzte Snapshot fuehrt Judge-Regel-ID/Alias/Parameter daneben;
Judgevorbereitung und Runtime-Snapshot pinnen diese zweite Identitaet separat.
`TUTOR_RULES_ID` ist nur ein Label; eine andere Regel bei gleichem Label wird
durch die effektiven Policy-/Konfigurationshashes sichtbar.

Die normalen Generierungsantworten liefern `configuration`, `config_sha256`,
`hint_policy`, `policy_mode`, `stage`, `baseline_hint_level`, `start_decision`,
`adaptation`, `diagnosis_hypothesis`, `prompt_messages`,
`start_prompt_messages` und `llm_operations`. Diese Operationenzahl ist nicht
der Providerattemptzaehler; Token und effektiver Thinking-Modus bleiben unbekannt.

`build_request_payload` normalisiert im gemeinsamen Korpuspfad
`synthetic_fixture` zu API-`diagnosis_source="synthetic"`, auch fuer CLI- und
Taskexportfaelle. Ohne bekannte Herkunft gilt `unknown`, ohne uebermittelten
Diagnose-/Feedbackkontext `null`; explizite gueltige Herkunft bleibt erhalten.
Korpusprovenienz und API-Herkunft sind getrennte Labels. Die Normalisierung
behebt deren Payloadkompatibilitaet, verifiziert aber keine pending-Referenz.

## Skript und Budget

Ein `InteractionTurn` enthaelt `message`, nichtnegatives endliches
`elapsed_seconds`, optional `confusion_signal` und `hint_level`. Der Runner
sendet Folgefragen seriell als `/api/tutor/{chat_id}/message` und das Intervall
als `simulation_elapsed_seconds`. Keine echte Lernzeit, kein kuenstlicher
Sleep. Der Server verlangt Evaluationauthentifizierung fuer Simulation/Signal;
seine JSON-Grenze fuer simulierte Intervalle ist `0..86400` Sekunden.

Zeit plus Selbstbericht wird erst bei der naechsten Interaktion ausgewertet;
Defaultadaption ist aus, Defaultschwelle 120 Sekunden, Schritt 1, Ceiling
`MAX_HINT_LEVEL`. Ein direkt angefordertes Level geht vor. Bei deaktivierter
Historie bleibt die aktuelle Nachricht sichtbar, alte Turns sind jedoch nicht
implizit Promptkontext. Beobachtete und simulierte Quellen getrennt auswerten.
Das gilt auch fuer durch Stage 0 gekappte Historie. Normale Intervalle sind
nur innerhalb derselben monotonen Prozessuhr/UUID verfuegbar; nach Neustart
oder Workerwechsel bleibt Zeit `null` (`time_unknown` bei aktivem
Verwirrungssignal), ohne Wallclockinferenz oder aktives Bearbeitungszeittracking.
Ein Simulationswert samt Zeitquelle gilt nur fuer seinen authentifizierten
Request, nicht automatisch fuer nachfolgende normale Turns.

Turn 0 startet frisch. Jeder Folgeturn braucht erfolgreichen Vorgaenger mit
passender Chat-/Modellidentitaet. Ein Fehler blockiert abhaengige Turns.
`--retry-failed` wiederholt nur bekannte Startfehler; fehlgeschlagene Folge-POSTs
werden auch dann nicht replayed, da Nutzerfrage oder Zustand bereits gespeichert
sein kann. Ambiguitaet oder ungueltige Responseidentitaet blockiert ebenfalls.
Keine automatischen Runnerretries, kein Modellfallback, keine erfolgreichen
Responses erneut senden.

Jeder Generatorrequest kostet konservativ **4 Budgeteinheiten**, jeder Judge
**2**. Die 4 decken auch individuelle Startwahl plus Hint und je einen
moeglichen SAIA-Fallback ab; sie sind keine gemessenen Providerattempts.
Default **80 Einheiten/Stunde**, daher maximal 20 Generatorrequests ohne Judge,
zusaetzlich zur Obergrenze 35 logischer Generierungen. Fehler, offene und
ambigue dispatchte Attempts verbrauchen Budget. Health-/Config-GETs erzeugen
keine LLM-Ausgabe. Resume rekonstruiert Kosten aus Generator- und allen
zugeordneten Judgejournals dieses Laufs; keine parallelen Livebatches als Default.

Das Budget ist keine globale Quota oder Sperre: andere Runs, Clients und
Providerkeynutzer fehlen. SAIA hat ungefaehr 100 Calls/Stunde; freie Quota
nicht annehmen. `http_timeout` (CLI-Default 420 Sekunden) explizit fuer
mehrere serielle Serveroperationen/Fallbacks planen; ein Timeout bleibt
ambiguous, keine implizite Retryfreigabe.

## Nutzung

Arbeitsverzeichnis `code/`; eine isolierte Tutor-Instanz mit eigener
`DATABASE_PATH` nutzen (nicht die produktive DB).

### Protocol-2-Läufe (Bibliothek/CLI)

Python 3.11 wird fuer die separate Evaluationsumgebung empfohlen:

```bash
python -m pip install -r requirements-evaluation.txt
```

Die interaktive Testbench (`testbench.ipynb`) wurde im Rückbau A.7 entfernt.
Protocol-2-Bedingungen laufen über ein Experiment-JSON plus CLI (`validate`,
`plan`, `run --execute-live`, `check`, `review-export`, `review-import`,
`report`) oder über die Bibliothek (`create_run`/`Runner` in
`evaluation/runner.py`, `preview_messages` in `evaluation/prompt_preview.py`,
`fetch_server_configuration`/`load_expected_configuration` in
`evaluation/server_config.py`). Der Wegfall der Notebook-UI — Fall-/Profil-/
Stufenselektoren, Request-/Prompt-Vorschau je Job, Ratings im Notebook, die
`compare_runs`-Zelle sowie der handgeschriebene Offline-Demogenerator — ist
ein dokumentierter Funktionsverlust; dieselben Funktionen bleiben über die
Bibliotheksfunktionen und Python-Aufrufe erreichbar.

1. Offline prüfen und planen: `validate` und `plan` mit einem Experiment aus
   `evaluation/experiments/` (eigene Eingaben ueber `--cases`/`--profiles`
   und ein separat validiertes Experiment-JSON). Manifest und Plan pinnen
   Corpus-/Profil-/Experiment-/Policy-Hashes und die Bedingungsidentitaet.
   Geaenderte Konfiguration erfordert einen neuen Lauf; ein geplanter Lauf
   startet sich nie selbst.
2. Fuer echte Tutorhinweise: isolierte Tutorinstanz mit eigener
   `DATABASE_PATH`, dann `run --execute-live` (Fortsetzung `--resume`).
   Providerkeys bleiben auf dem Server; geschuetzte Funktionen nutzen
   dasselbe Evaluation-Credential (EVALUATION_LLM_API_KEY, sonst
   TUTOR_LLM_API_KEY) wie der Server.
3. Automatische Checks (`check`) auswerten; den neutralen CSV-Bogen extern
   bewerten (ohne Modell-/Profilspalten, `review_mapping.json` nicht
   weitergeben) und mit `review-import` einlesen.
4. Bericht mit `report`. CSVs, Diagramme, Referenzdaten und Rohprompts
   liegen nur im git-ignorierten Laufordner. Bedingungsvergleiche erzeugt
   `report` ueber mehrere Läufe; effektive Stufen/Phasen sind Ergebnisse,
   keine Match-Schluessel.

Der Beispielkorpus enthaelt **12 synthetische Faelle / 4 Aufgabeninstanzen**:

| Funktion | Falltypen | Anzahl |
|---|---|---:|
| `-5*exp(x^2-2*exp(x))` | innere Ableitung fehlt/falsch, Faktor fehlt, korrekte Aequivalentform, Prompt-Injection | 5 |
| `x^2*sin(x)` | Produktregel-Summand fehlt, Potenzableitung falsch, korrekte Antwort | 3 |
| `3*exp(2*x+1)` | innere Ableitung fehlt, konstanter Faktor fehlt | 2 |
| `x^3*exp(x)` | Produktregel-Summand fehlt, Potenzableitung falsch | 2 |

Alle bleiben `draft`, `synthetic_fixture`, `pending`: symbolische lokale
Plausibilitaetstests sind keine STACK-/PRT-Verifizierung. Kontrollierte
empirische Livevergleiche sind mit expliziten Opt-ins ohne PRT-Pruefung moeglich.
Nur eine spaetere Studie mit Anspruch auf verifizierte externe Bewertung
braucht belegte instanzbezogene Faelle und `ALLOW_UNVERIFIED_CASES=False`.
Fehlende Falldaten fuehren zu Ausschluessen, nicht zu stillen Kontextaenderungen. Fuer separate
Schritte-/Loesungsuntersuchungen `steps` auf Stufe 3 bzw. `solution` auf
Stufe 4 auswaehlen; bei der Defaultpolicy bleiben niedrigere Stufen trotz
gesetzter Checkbox gesperrt. Angepasste Policyfreigaben separat kontrollieren.

Ratingboegen sind ohne Modell-/Profilspalten. Fuer eine wirklich blinde
Expertenbewertung nicht vorab die Profilansichten zeigen und
`review_mapping.json` nicht weitergeben. Leere Felder bleiben fehlend;
ein erneuter Export erhaelt bereits ausgefuellte Bewertungsfelder.
Der Import akzeptiert UTF-8-CSVs mit und ohne BOM, Pflichtspalten werden
geprueft. Fuer Schritteprofile ist die Referenzendlösung als Guard Pflicht,
fuer aktivierten Score ein belegter Wert (auch `0.0` ist gueltig).
Fachliche Fehler, Stufeneinhaltung und Sprachqualitaet werden getrennt
berichtet. Keine Endloesung erkannt bedeutet `inconclusive`, nie ein
Abwesenheitsbeweis. Demoantworten und ihre Checks/Ratings sind aus
Forschungskennzahlen ausgeschlossen.

Das Notebook `experiment.ipynb` (manuelle Skala) findet `code/` auch von
seinem Unterverzeichnis aus. Optional: `TUTOR_EVALUATION_RUNS` fuer einen
anderen Artefaktordner und `TUTOR_BASE_URL` fuer eine andere Tutorinstanz.
Bei der CLI setzt `--resume` offene Jobs fort; das Stundenbudget wird fuer
diesen Lauf aus dem Journal rekonstruiert. Nutzung anderer Laeufe/Clients
wird nicht vom lokalen Runnerbudget erfasst.

Die Bedingungsfelder sind im Experiment-JSON festzulegen (beim CLI-Pfad
direkt, sonst via Bibliotheksbau des Experimentobjekts); der Planer kann
Deployregeln nicht ueber beliebige Prompt-Overrides aendern. Die Felder
entsprechen den Experiment-Attributen (`condition_id`, `level_mode`,
`use_server_context`, `interaction_script`, `hint_levels`, `repetitions`,
`allow_unverified_cases`, `allow_task_derived_cases`, `models`); der
geschuetzte Config-GET und der Judge laufen separat ueber ihre eigenen
Freigaben:

| Feld | Default | Verhalten |
|---|---|---|
| `CASE_SOURCE` | `tasks` | Authored Taskbeispiele; `jsonl` behaelt den separaten Korpusweg |
| `TASKS_DIR`, `TASK_SCHEMA_PATH` | lokale Task-/Schemapfade | Ausgewaehlte Quellen und Schema werden mit eingefroren |
| `HINT_LEVELS`, `LEVEL_MODE` | `[0, 1]`, `direct` | `server_start` setzt `[0]` nur als Platzhalter und sendet null |
| `CONDITION_ID`, `USE_SERVER_CONTEXT` | `default`, `False` | Deploymentlabel und Nutzung beobachteter Serverdefaults |
| `INTERACTION_SCRIPT` | `[]` | Explizite geordnete Folgefragen; Historie nur mit Skript |
| `ALLOW_UNVERIFIED_CASES`, `ALLOW_TASK_DERIVED_CASES` | `True`, `True` | Opt-ins fuer kontrollierte synthetische Empirie, kein Verifizierungsnachweis |
| `FETCH_SERVER_CONFIGURATION` | `False` | Nur in `live` explizit autorisierter Config-GET, unabhaengig von Generatorfreigabe |
| `EXPECTED_CONFIG_FILE` | leer | Offline Public-Snapshot laden; keine Secretdatei |
| `EXECUTE_LIVE` | `False` | Gate fuer Tutor-Generierung in `live`, zusaetzlich explizites `MODEL` |
| `EXECUTE_JUDGE_LIVE`, `JUDGE_MODEL` | `False`, `None` | Separater Judge-Gate und expliziter unterschiedlicher Alias |
| `JUDGE_RUN_ID`, `JUDGE_RESUME`, `JUDGE_RETRY_FAILED` | `judge-001`, `False`, `False` | Unveraenderliche Judgeplanung und bewusste Fortsetzung/bekannte HTTP-Retries |
| `JUDGE_COMPARE_HUMANS` | `False` | Separate Abweichungstabellen, keine Ratingaggregation |
| `COMPARE_RUN_DIRS` | `[]` | Offlinevergleich weiterer gespeicherter Bedingungen |

`custom_flags` (Notebook-/Bibliotheksweg, heute nur noch Testhilfsfunktion)
aktivierte im Default Task/Antwort, Diagnose/Feedback und Lernziele, aber
keine in diesen Tasks fehlenden `math_rules`. Der JSONL-Katalog hat weiterhin
die 12 Fixtures; `CASE_IDS` passend zur gewaehlten Quelle setzen. Keine
Aenderung am Produktions-`.env` oder an Serverregeln durch Planer-/Experimentparameter.
Der geschuetzte Config-GET ist Netzwerk, aber kein LLM-Aufruf; Demo- und
Analyse-Plaene unterdruecken ihn auch bei gesetztem `fetch=True`.

`create_run` friert Corpus-/Profil-/Experiment-/Policy-Hashes und die
Bedingungs-/Skriptidentitaet ins Manifest ein; Task-/Schema-Snapshots (ehem.
`prepare_run`) entfallen. Ohne Skript ist Historie weiterhin unzulaessig.
Planungs-/Experimentidentitaet nutzt `eval-protocol-2`; bestehende
`pilot.json`/`context_core.json` behalten ihre eigene `eval-protocol-1`-Identitaet.
Studienabschnitte und API-`stage="diagnostic"|"hint"` nicht gleichsetzen.
Eine lokale Preview wird nur fuer direkte initiale Stufen mit expliziten
Flags erstellt, nicht fuer Serverstart, Serverdefaults oder abhaengige
Chathistorie.

Committete Notebooks muessen output- und execution-count-frei bleiben;
untrusted Texte in HTML escapen. Teststatus im konkreten Testlauf feststellen,
keine globale Passzahl aus vorhandenen Zellen ableiten.

`MODE='analyze'` (Experiment-Notebook) dispatcht nicht, kann beim erneuten
Ausfuehren der Ergebnis-/Exportzellen aber abgeleitete Dateien schreiben.
Das ist nicht strikt read-only: passende Quellen- und Policyhashes sind
weiterhin notwendig. CLI-Runs brauchen die im Manifest referenzierten
Inputs. Das Auswertungs-Notebook `auswertung.ipynb` (F11) liest über die
Bibliothek (`load_results`/`summarize_results`); für protocol-2-Bedingungsmetriken
bleibt `report.py` maßgeblich (die Notebooktabellen sind manuelle-Skala-Auswertung,
keine Forschungskennzahlen).

### Taskableitung

Zusaetzlich zum Beispielkorpus mit 12 Faellen gibt es 15 authored Faelle aus
den zwei Tasks mit `evaluation_examples`: 9 fuer `-5*exp(x^2-2*exp(x))`,
6 fuer `x^2*sin(x)`. Reale Klausurversuche der cos-Instanz
(`ableitung_kettenregel_cos_002`, ohne Beispiele) laufen ueber
`cases-from-export` (Abschnitt "Reale Versuche").
`evaluation_examples` nennt je Task genau eine feste Funktion passend zur
lokalen `model_solution`. Ableitung erfindet keine Funktion, keinen Fehlerkey,
keine Punktzahl und keinen Seed. Tasks ohne Beispiele werden validiert,
tragen jedoch keine Faelle bei. Herkunft:
[../tasks/README.md](../tasks/README.md).

```bash
# Offline, vorhandenen Zielordner verwenden; keine existierende Datei ersetzen.
python -m evaluation cases-from-tasks --tasks-dir tasks \
    --output evaluation/imports/task_cases.jsonl
```

Die gelieferten Protocol-2-Presets verwenden diesen Exportpfad. Fuer CLI-Aufrufe
den Korpus dennoch explizit angeben:

```bash
python -m evaluation validate --cases evaluation/imports/task_cases.jsonl --experiment evaluation/experiments/rule_comparison.json
python -m evaluation plan --cases evaluation/imports/task_cases.jsonl --experiment evaluation/experiments/rule_comparison.json --run-dir evaluation/runs/rules-001
```

`rule_comparison.json` umfasst direkte Stufen 0..4 und vier Kontextprofile.
`start_comparison.json` nutzt die serverseitige fixe/individuelle Auswahl;
`adaptation_comparison.json` ein explizites Zwei-Turn-Skript. Die Presets sind
ausfuehrbare Pilotplaene, keine durchgefuehrte Studie oder optimierte Konfiguration.
Vor Bedingungenvergleichen je Deployment einen eindeutigen `condition_id`,
Modellalias und einen beobachteten erwarteten Konfigurationshash festlegen.
Das Evaluation-Credential (EVALUATION_LLM_API_KEY, sonst TUTOR_LLM_API_KEY)
fuer geschuetzte Preflights/Simulation setzen; Planung
bleibt ohne Netzwerk. Der Notebookstandard ist kleiner als das volle Presetraster.

Export bleibt `readiness="draft"`, `response_origin="synthetic_fixture"`,
beide Verifizierungen `pending`, Score/Seed `null`. `expected_error` ist
authored synthetischer Kontext, keine ausgefuehrte PRT-Diagnose; Fehlertitel
sind entsprechend markiert. Faelle brauchen fuer Planung/Live zwei separate
Opt-ins: `allow_task_derived_cases=true` und `allow_unverified_cases=true`.
Ein erwarteter Fehler darf in `provided` gegeben oder in `model` nur als
unabhaengig zu untersuchende Hypothese bewertet werden. Gleichheit mit einer
synthetischen Referenz ist Konsistenz, kein objektiver Gradingnachweis.

Die erste kontrollierte empirische Untersuchung braucht keine verifizierten
PRTs; pending-Mathematikreferenzen und erwartete Fehler bleiben Hypothesen.
Wer spaeter verifizierte Mathematik/PRT-Bewertung beansprucht, braucht passende
Evidenz und `allow_unverified_cases=false`. Dessen Gate prueft derzeit
`mathematics_status="verified"`; Diagnoseprovenienz ist zusaetzlich zu reviewen,
nicht unabhaengig von der Suite verifiziert. Pendingdaten niemals umetikettieren.

### Reale Versuche (Klausurdaten)

Reale Versuchsdaten aus einem authorisierten Moodle-/STACK-Export sind
empirische Beobachtungen, keine synthetischen Fixtures: Der Importer setzt
`response_origin="real_attempt"` und eine explizite
`student_attempt_ref`/`question_export_ref`; die lokale Referenz bleibt
`pending`, bis ein unabhaengiger Audit existiert. Der reale PRT liefert im
Beispiel nur Richtig/Falsch plus generisches Feedback — Diagnosecodes bleiben
`null` (Hypothesen leben ausschließlich in `evaluation_only` und den
Anzeigeartefakten, nie im Tutor-Payload).

```bash
# Offline: reale Versuche erfassen (Score aus tatsaechlichen Klausurpunkten)
python -m evaluation cases-from-export \
    --export ../docs/eval/kettenregel_klausur2_wise25_26/klausur2pz_ce11_frage12_kettenregel.json \
    --task tasks/ableitung_kettenregel_cos_002.json \
    --function "f(x)=cos(x^2+1)" \
    --hypotheses ../docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json \
    --question-export "../docs/eval/kettenregel_klausur2_wise25_26/quiz-CE11MaSL-222910-9-Ableitung Kettenregel (Kopie)-20261203-0932.xml" \
    --output evaluation/imports/real_klausur_cases.jsonl

# Manuelles Bewertungsarbeitsbuch im AZ-Layout (Kontext/Systemprompt byte-identisch)
python -m evaluation judge-export \
    --cases evaluation/imports/real_klausur_cases.jsonl \
    --output ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx \
    --hypotheses ../docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json
```

`cases-from-export` schreibt neben dem Korpus eine Seitendatei
`<output>.attempts.json` (Zaehlungen, uebersprungene leere Versuche, Warnungen,
deterministische Kontrollauswahl, Offline-Referenzprobe). `judge-export`
erzeugt je Versuch ein Blatt im AZ-Layout plus Übersicht; der Kontext-Flags-JSON
und der Systemprompt werden aus der Template-Mappe
(`--template`, Default `manuell_erstantworten_AZ.xlsx`) uebernommen. Leere
Versuche erzeugen Warnblaetter (die API lehnt leere Antworten ab). Kontrollen:
korrekt erster Versuch je einzigartiger Form (`**`/`^` als dieselbe Potenz
gelesen), falsch erster Versuch je als `control` markierter Hypothese.
Je Rxx-Blatt ergänzt der Export die Modellherkunft: **E1/E2 = "Tutor LLM"**
mit dem Generatoralias (`TUTOR_LLM_MODEL`), den Systemprompt-Kopf
**D1 = "Tutor LLM Systempromt"** sowie die einheitlichen Titel
**F1 = "Judge LLM"**, **G1 = "Judge LLM Systempromt"** und **H1 = "Judge
LLM Userpromt"**. Der Judge-Alias (F2) wird bewusst **nicht** beim Export gesetzt:
er gehört je Blatt einzeln in den Judge-Lauf, weil eine Mappe mehrere
Judge-Modelle enthalten kann.

Die Übersicht-Spalten **J-R** (Tutor LLM, Tutor LLM Systempromt, Tutor LLM
Antwort (Stufe 0), Menschliche Bewertung (0-5), Menschliche Bewertung Grund,
Judge LLM Systempromt, Judge LLM, Judge LLM Bewertung (Stufe 0), Judge LLM
Begründung (Stufe 0)) enthalten Excel-Formeln, die Werte aus den R-Blättern
referenzieren (z. B. `=INDIRECT("'" & B2 & "'!E2")`). Diese Spalten werden
**nicht** vom Code geschrieben, sondern dienen der manuellen Übersicht und
Auswertung. Für die Extraktion der berechneten Werte (ohne Formeln) steht das
Skript `extract_summary.py` zur Verfügung.

Research-Konsequenzen: Fehlende Versuchsstatuswerte sind ein Fehler, keine
Schätzung. Eine 33-Versuche-Verteilung gehört ins Arbeitsbuch; der
automatisierte Live-Lauf sollte aus Budgetgruenden eine dokumentierte
Stichprobe (z. B. die 8 Kontrollen) nutzen — siehe
[../../docs/eval/automatisierung_realplan.md](../../docs/eval/automatisierung_realplan.md)
und [../../docs/eval/auswertung_erstantworten_AZ.md](../../docs/eval/auswertung_erstantworten_AZ.md).

### Manuelles Experiment (`experiment.ipynb`, Teil A) und Auswertung (`auswertung.ipynb`)

Ein Lauf entspricht einer `EXPERIMENT_ID` (`^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$`). Das Notebook
kopiert `docs/eval/manuell_erstantworten/vorlage_neue_runde.xlsx` nach
`runs/manual/<EXPERIMENT_ID>/workbook.xlsx` (Pfad über `TUTOR_EVALUATION_RUNS` überschreibbar).
Die Vorlage wird nie beschrieben. Das Manifest `experiment.json` (`manual-experiment-1`) friert
Auswahl, Hashes und das angeforderte Tutor-Modell ein; ein Resume mit geänderter Konfiguration
bricht ab (neue ID verwenden). Seit der Umstellung auf den Summary-Fragebogen (2026-12-09,
Nutzerentscheidung) tragen die Rxx-Blätter in E7/F7 Spiegelformeln
(`=Übersicht!M<n>`/`=Übersicht!N<n>`) — die menschliche Bewertung der Stufe 0 wird zentral
in Übersicht M/N erfasst und per Formel gespiegelt; die Vorlage und die bestehenden Mappen
wurden entsprechend angepasst (Stufenzeilen 8-11 bleiben direkte Eingaben).

- **Vorlage (F2):** Vor der ersten Nutzung muss die Vorlage standardisiert sein
  (`C2` = Standardkontext, `A6` = `Hilfestufe`). Die Notebook-Zelle „Vorlage prüfen“ zeigt den
  Trockenlauf-Diff. Geschrieben wird nur mit `NORMALIZE_TEMPLATE_WRITE=True` in einem Live-Lauf,
  mit einmaligem Backup.
- **Alte/defekte Mappen importieren und reparieren (Zelle 3.1, `repair_workbook`):** Historische
  Mappen tragen die Befunde I-01…I-04 (Kontextflags `C2` mit Diagnose-/Klammer-Inkonsistenz,
  exp-Aufgabentext auf R17/R18, Leerzeichen in `A6`) und fehlen in den E7/F7-Spiegelformeln
  (F10). Die Reparatur-Zelle bringt eine solche **Kopie im Experimentordner** auf den Standard:
  Kontextflags, Hilfestufen-Kopf, Aufgabentext leerer Versuchsblätter und E7/F7-Spiegelformeln;
  Konsistenzbefunde (Antworten, STACK-Status) werden gemeldet, aber nicht automatisch geändert.
  Ohne Schalter Trockenlauf; geschrieben wird nur mit `REPAIR_WORKBOOK_WRITE=True` im Live-Lauf.
  Ablauf für den Import: Init-Zelle ausführen (Kopie der Vorlage), dann
  `runs/manual/<ID>/workbook.xlsx` durch die alte Mappe ersetzen, dann die Reparatur-Zelle,
  dann die Init-Zelle erneut (Resume mit Identitätsprüfung). Das **Original** einer
  historischen Mappe bleibt unangetastet (Befund I-12); die Ergebnisse eines Legacy-Imports
  sind nicht mit frischen Standard-Experimenten poolbar. Beachte: eine openpyxl-Rettung
  (Reparatur) verwirft gecachte Formelergebnisse der Übersicht; `extract_summary` löst die
  INDIRECT-Formeln daher auch als Arrayformeln (`.text`) auf.
- **Tutor-Phase:** `POST /api/tutor/start` je Blatt × Stufe, sequentiell. 429 und Transportfehler
  brechen ab; drei Fehler in Folge ebenfalls. Antworten gehen in `tutor_responses.jsonl`
  (vollständige API-Antwort) und `tutor_log.csv`. E2 wird nur gesetzt, wenn leer oder identisch.
  Live braucht `CONFIRM_ISOLATED_TUTOR=True` (Tutor mit eigener Datenbank).
- **Judge-Phase:** die manuelle Skala läuft über `evaluation/judge.py` (Regel
  `manual-judge-<TUTOR_PROMT_REVISION>` aus der beobachteten Serverkonfiguration,
  Route `judge`). Judge-Alias ≠ Tutor-Alias, Mindest-`max_tokens` 3000 (I-15).
  Der Plan ist read-only; die beobachtete Revision steht im Manifest und je Logzeile.
- **Summary als Fragebogen (vor der Bewertung):** Nach dem Judge-Batch erzeugt Zelle 7.1 des
  `experiment.ipynb` die `derived/workbook_summary.xlsx` (Übersicht-Werte, INDIRECT ohne Cache
  aufgelöst; auch als Arrayformeln über `.text`). Eine Summary mit menschlichen Bewertungen wird
  **nie** überschrieben; als bewertet zählen nur Blattzeilen (Spalte B gefüllt) — AVG-/Summenzeilen
  zählen nicht. Eine unbewertete Summary wird neu erzeugt, sobald die Mappe neuer ist
  (z. B. nach Tutor-/Judge-Batch) oder `REGENERATE_SUMMARY=True` gesetzt ist; letzteres ist der
  Ausweg, wenn die Summary aus einer älteren Bibliotheksversion (Kernel-Cache) heraus gebrochen
  oder veraltet ist.
- **Human-Phase (im `auswertung.ipynb`, F11):** Der Mensch bewertet **nur die Summary**
  (Spalten M = Bewertung 0-5, N = Grund, je Blatt-Zeile; Anker `manual-judge-1.1`).
  Der optionale Transfer übernimmt M/N in die Übersicht der Mappe (Konflikte werden
  ausgewiesen, nicht still überschrieben); E7/F7 spiegeln sie per Formel.
  `load_results` löst die Spiegelformeln ohne Excel-Cache auf. Human und Judge werden nie gepoolt.
- **Ergebnisse und Export (im `auswertung.ipynb`):** `load_results` liest die Mappe frisch;
  `summarize_results` liefert Stufe-/Status-/Paartabellen und Heatmap; Export nach `derived/`
  (`results_long.csv`, `summary_*.csv`). Zusätzlich Kennzahlen Human ↔ Judge je Judge-Modell,
  Verteilungen, Plots (matplotlib, keine seaborn-Abhängigkeit) und optional
  `derived/auswertung_*.csv`. Fehlende Werte bleiben leer, nie 0. Je Experiment genau
  ein Tutor-LLM; mehrere Judges werden getrennt ausgewertet.
- **Markdown-Berichte (Schritt 11 des `auswertung.ipynb`):** `write_markdown_report`
  schreibt die vollständige Auswertung des Experiments ohne Code nach
  `derived/auswertung.md` (Kopf: beobachtete Promptrevision, dann Stufen-, Status-,
  Paar- und Einzeltabellen, übergebene Zusatztabellen und Abbildungsverweise).
  `write_overall_report` schreibt `runs/manual/Gesamtauswertung.md` mit mehreren
  Tabellen und **je `TUTOR_PROMT_REVISION` einem Kapitel**; Experimente ohne
  beobachtete Revision stehen im Kapitel „unbekannt“, nicht lesbare Experimente
  werden gemeldet. Beide Berichte fassen nur gespeicherte Werte zusammen.
- **Promptrevision:** Die beobachtete `prompt_revision` der Serverantworten steht in
  `experiment.json` (`observed.prompt_revision`), in `Übersicht!A1` der Mappe (die
  Nummernspalte braucht keinen Titel) und damit auch in der `workbook_summary.xlsx`.
  Sie steckt **nicht** im `config_sha256`; Preflight und Batch prüfen sie deshalb
  getrennt und brechen bei Abweichung ab (`prompt_revision_drift`, neue
  `EXPERIMENT_ID` verwenden). Ältere Mappen ohne Revision bleiben „unbekannt“ —
  nie nachträglich eintragen.
- **Provider-Abgleich:** zwei getrennte, optionale Schalter, die direkt nach dem jeweiligen Batch laufen:
  `TRANSFER_PROVIDER_USAGE_TUTOR` (Quelle `tutor_log.csv`) schreibt die gemessenen Tokens der Anfrage und
  die EUR-Kosten in Spalte D als `650 (€0.000144)` und setzt den Kopf auf „Token Antwort (gemessen)“;
  die geschätzte Zahl bleibt in `tutor_responses.jsonl` erhalten. Nur Zeilen mit passendem Antworthash
  (`antwort_sha256`) werden überschrieben; sonst bleibt die Schätzung stehen und der Grund steht im Bericht
  (`excel_status`). `TRANSFER_PROVIDER_USAGE_JUDGE` (Quelle `judge_log.csv`) schreibt nur die Zuordnung in die CSV.
  Beide Schritte schreiben in dieselbe Datei `provider_usage_log.csv` (Spalte `quelle`); ein neuer Lauf ersetzt nur
  die Zeilen seiner eigenen Quelle.
  Beide lesen `GET /manage/logs` über `PROVIDER_MANAGEMENT_API_URL`/`_TOKEN`; ein Provider ohne
  Management-API oder ohne Tokenwerte wird als Hinweis gemeldet und bricht den Batch nicht ab.
  **Verzögerung der Provider-Daten:** Die Management-API liefert Versuche nicht sofort (beobachtet:
  der Abgleich unmittelbar nach dem Batch fand nur ältere Versuche). Der Abgleich wartet deshalb bis zu
  `PROVIDER_WAIT_SECONDS` (Notebook-Standard 600 s, Abfrage alle `PROVIDER_POLL_SECONDS` = 30 s), bis alle
  Anfragen des Batches (Empfang ab Batch-Start) zugeordnet sind. Die Mappe wird erst am Ende einmal geschrieben.
  Bleiben Anfragen offen, meldet das Ergebnis sie in `offen` mit `naechste_abweichung_s`: Ein großer Wert
  heißt, der Provider hat diese Anfrage noch nicht geliefert; später mit denselben Logs erneut abgleichen.
   Zuordnung: Status 200 mit Tokenwert; der Versuchszeitstempel muss im Intervall
   [Sendezeit − 2 s, Empfangszeit + 2 s] der Logzeile liegen (`sent_utc` ab dieser Version, sonst nur
   Empfangszeit ±2 s). Paare werden global nach kleinster Abweichung zur Empfangszeit vergeben, je
   Versuch und je Logzeile höchstens eins; Modelle müssen zusammenpassen. Weicht der interne
   Provider-Modellname vom Alias der Logzeile ab (z. B. `qwen4-35b-a3b` der Management-API gegen
   `qwen-4-35b:latest` als Tutor-Alias), ordnet nur die explizite Alias-Liste
   `PROVIDER_MODEL_ALIASES` (Umgebung/`code/.env`, Paare `Alias=ProviderModell`, Komma/Semikolon
   getrennt) zu; solche Paare erscheinen als `model_abgleich = alias` (Berichtzähler `modell_alias`),
   die Namen stehen in `model` und `matched_model`. Ohne passende Alias-Zeile bleibt abweichend
   benannt `nicht_zugeordnet`. Falsch gebaute Paare schlagen den Abgleich fehl, statt still
   ignoriert zu werden. Der bedeutungslose Ollama-Standardtag `:latest` wird vor dem Vergleich
   beidseitig entfernt (`qwen-4-35b:latest` = `qwen-4-35b`), andere Tags (`qwen3.6:27b` vs.
   `qwen3.6:72b`) bleiben unterscheidbar. Zeitstempel mit gekürzten Bruchteilen (`.4Z`) werden
   normalisiert. Versuche mit unlesbarem Zeitstempel bleiben in `provider_usage_log.csv` sichtbar
   (`model_abgleich = zeitstempel_unlesbar`) und werden nie still verworfen. Beobachtet
   (2026-12-10, arkane): der Versuchsstempel liegt ~0,3 s nach der Empfangszeit; der frühere
   Intervallmitten-Anker verschob die Paarbildung bei kurzen Anfragen systematisch auf die
   Nachbarzeile — der Anker ist jetzt die Empfangszeit.
  Nutzt der Judge einen anderen Provider, den Judge-Schalter auf `False` lassen. Die Mappe wird nicht verändert (I-10).

Funktionsverlust gegenüber der entfernten interaktiven Testbench: keine
Bedingungsmatrix, kein `rubric-1.0`, kein `compare_runs` im Notebook. Diese
Funktionen bleiben über Bibliothek und CLI erreichbar.
Die Legacy-Notebooks `manuelle_runde.ipynb` und `llm_bewertung.ipynb` wurden im
Rückbau A.7 entfernt; ihre Logik lebt in `evaluation/judge_experiment.py`
(Tutor-Runde) und `evaluation/judge.py` (Judge-Runde).

### Manuelle Skala: LLM-Bewertung des Arbeitsbuchs

Die Spalten **Judge LLM Bewertung** (G) und **Judge LLM Begründung** (H) der
Rxx-Blaetter nehmen die Bewertung durch ein zweites Modell in der 0-5-Konvention
der manuellen Runde auf (Anker und Kriterien:
[auswertung_erstantworten_AZ.md](../../docs/eval/auswertung_erstantworten_AZ.md)).
Der Manual-Judge ergänzt fehlende Modellherkunftsblöcke je Blatt idempotent
(E1/E2 = "Tutor LLM" mit dem Generatoralias, Titel F1/G1/H1 wie oben; live aus
der geschützten Konfiguration bzw. der Antwort, offline aus der lokalen
Konfiguration) — bestehende Blöcke mit abweichendem Alias werden auf den
autorisativen Wert aktualisiert, Fremdinhalte sind ein Fehler. Der
**Judge-Alias (F2 = "Judge LLM") wird JE BLATT EINZELN** aus der beobachteten
Judge-Antwort geschrieben — nie alle Blätter gleichzeitig, weil eine Mappe
mehrere Judge-Modelle enthalten kann. Mappen mit den alten Titeln
"Evaluations LLM", "Evaluations Systempromt", "Judge Systempromt",
"Judge Userpromt", "LLM Bewertung" oder "LLM Begründung" werden beim nächsten
Lauf auf die neuen Titel umbenannt. Zusätzlich entsteht je Blatt der Kopf
**G1/G2 = "Judge LLM Systempromt"** (Systemprompt des Bewertungsläufs aus der
Antwort) und **H1/H2 = "Judge LLM Userpromt"** (USER-Teil des Bewertungsprompts
der ersten bewerteten Zeile des Blatts; gefüllte H2-Zellen bleiben stehen,
weil der USER-Teil je Zeile variiert). Der komplette Prompt je Zeile wird
bewusst **nicht** in die Mappe geschrieben (die frühere Spalte I "LLM Promt"
wird beim nächsten Lauf automatisch entfernt); die beobachteten Prompts liegen
in der Serverantwort bzw. im Judge-Log.
Transport ist die geschützte Route `POST /api/evaluation/judge` mit der
revisionsabhaengigen Regel `manual-judge-<TUTOR_PROMT_REVISION>` (aus der
beobachteten Serverkonfiguration) — kein direkter Providerzugriff vom Client. Die
manuelle Skala ist ein **Kalibrierungsartefakt**: getrennt von Humanratings
(Spalten E/F) und von rubric-1.0-Judge-Ratings (`judge-rubric-1.0-v2`); sie
wird nie in `ratings.jsonl`, Berichte oder Forschungskennzahlen importiert
und nie mit den 0-5-Humanwerten gemittelt.

```bash
# Offline: reiner Plan, keine Mappenänderung (I-08; kein Netz, keine Bewertungen)
python -m evaluation judge \
    --workbook ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx \
    --task tasks/ableitung_kettenregel_cos_002.json \
    --hypotheses ../docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json

# Live (explizite Freigabe): bewertet alle offenen Zeilen; Resume ueberspringt
# bereits gefuellte G/H-Zellen; --limit portioniert gegen das Stundenlimit.
python -m evaluation judge --workbook ... --task ... --execute-live
```

Bedingungen: Server mit `EVALUATION_API_ENABLED=1`, Evaluation-Credential
`EVALUATION_LLM_API_KEY` (sonst `TUTOR_LLM_API_KEY` als Fallback; dieselbe
Kette auf Client und Server) und explizitem erlaubten
`EVALUATION_JUDGE_LLM`, das vom Generatoralias verschieden ist. Der Client
erzwingt das: gleicht der konfigurierte Judge-Alias mit dem gespeicherten
"Tutor LLM"-Alias (E2) eines zu bewertenden Blatts überein, bricht der Lauf
vor dem ersten Request ab; widerspricht der beobachtete Antwort-Alias dem
gespeicherten Generatoralias, wird kein Rating geschrieben und der Konflikt
als `alias_conflict` geloggt (Alias-Verschiedenheit bleibt trotzdem kein
Beweis unabhängiger Modellgewichte). Der Client
liest zuerst die geschützte Konfiguration (aktive Policy als Evidenz), sendet
dann je Zeile einen strikten Request (Hint-SHA-256, Stufe/Phase, Stufenregel,
Referenzhypothese, erwartete Korrektheit aus dem realen STACK-Status des
Übersicht-Blatts, optionale Fehlerhypothese, beobachtete Kontextflags). 429
und Transportfehler brechen ab (keine stillen Wiederholungen); jede Bewertung
wird sofort in G/H geschrieben und in `*.manual_judge_log.jsonl` geloggt.
Ein Backup je Lauf (vor dem ersten Schreiben, I-05). Der Judge schreibt E2 nie;
der Tutor-Lauf setzt den Generatoralias. `EVALUATION_JUDGE_MAX_TOKENS` unter 3000
bricht den Lauf vor dem ersten Request ab (I-15); eine Konfigurationsdrift gegen
das Experimentmanifest blockiert ebenfalls vor jedem Schreiben.

Betriebshinweise (beobachtet 2026-12-07): Einzelne 502er haben zwei Ursachen,
die der Fehlerrecord im Log (`*.manual_judge_log.jsonl`) über das neue Feld
`server_detail` benennt — HTTP 502 mit leerem Client-`detail` ohne dieses Feld
stammt aus älteren Läufen:
`Evaluation judge returned an invalid structured judgement.` = meist
**Token-Truncation** des Judge-Antwort-JSON bei `EVALUATION_JUDGE_MAX_TOKENS`
zu klein (bei Temperatur 0.0 deterministisch je Zeile);
`Evaluation judge generation failed.` = SAIA-/Upstream-Fehler (meist
vorübergehend). Der Serverlog nennt zusätzlich Details
(`judge <id> invalid structured judgement` mit raw head/tail bzw.
`generation failed` mit Fehlerklasse). Abhilfe: bei Truncation
`EVALUATION_JUDGE_MAX_TOKENS` erhöhen (z. B. 3000) und den fehlgeschlagenen
Lauf erneut starten — Resume überspringt gefüllte G/H-Zellen, Fehlzeilen
werden erneut versucht. Ein End-to-End-Durchlauf über 155 Zeilen (mit
Resume-Neustarts) erzeugt je Stufe eine vollständige 0-5-Verteilung im
Arbeitsbuch; Human- (E/F) und LLM-Spalten (G/H) bleiben getrennt.

### Summary-Extraktion

Das Skript `extract_summary.py` extrahiert die berechneten Werte (ohne Formeln)
aus der Übersicht-Seite einer Excel-Arbeitsmappe und schreibt sie in eine neue
Zusammenfassungsdatei:

```bash
# Extrahiert Übersicht-Werte aus real_klausur_erstantworten.xlsx
# nach real_klausur_erstantworten_summary.xlsx
python evaluation/extract_summary.py \
    ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx

# Mit explizitem Ausgabepfad
python evaluation/extract_summary.py \
    ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx \
    -o my_summary.xlsx
```

Das Skript liest die Mappe mit `data_only=True` und kopiert nur die berechneten
Zellwerte (keine Formeln) inklusive grundlegender Formatierung. Die Ausgabe
enthält nur das Blatt "Übersicht" mit denselben Spalten A-R wie die Quelle.

Befindet sich keine gecachter Formelwert in der Mappe (openpyxl-geschriebene
Experimentmappen: kein Excel-Speichern), löst das Skript die INDIRECT-Ketten
der Spalten J–R selbst gegen die Rxx-Blätter auf (`=INDIRECT("'"&B2&"'!E2")`
usw.; Ketten mit `"&"` werden wie in Excel als Text verkettet, Einzelwerte
behalten ihren Typ). Formeln, die sich nicht auflösen lassen (z. B. AVG-Formeln
ohne Cache oder leere Versuchsblätter), bleiben leer und werden im
Ergebnis/einiger Ausgabe ausgegeben — nichts wird geraten oder erfunden.
Im Experiment-Notebook (Zelle 7.1) landet die Summary unter
`derived/workbook_summary.xlsx`.

### CLI

```bash
# 1) Korpus/Experiment prüfen (offline)
python -m evaluation validate --experiment evaluation/experiments/pilot.json

# 2) Plan + Manifest erzeugen (offline, deterministisch)
python -m evaluation plan --experiment evaluation/experiments/pilot.json \
    --run-dir evaluation/runs/pilot-001 --base-url http://127.0.0.1:8000

# 3) Nur mit expliziter Freigabe: Liveausgaben, 80 gewichtete Einheiten/h als Default
python -m evaluation run --run-dir evaluation/runs/pilot-001 --execute-live
# Fortsetzen nach Abbruch / Budget-Ende:
python -m evaluation run --run-dir evaluation/runs/pilot-001 --execute-live --resume

# 4) Automatische Prüfungen
python -m evaluation check --run-dir evaluation/runs/pilot-001

# 5) Bewertung: neutraler Bogen -> ausgefüllte CSV importieren
python -m evaluation review-export --run-dir evaluation/runs/pilot-001
python -m evaluation review-import --run-dir evaluation/runs/pilot-001 --file bewertungen.csv

# 6) Auswertung
python -m evaluation report --run-dir evaluation/runs/pilot-001
```

`plan` braucht ein neues leeres Runverzeichnis und dispatcht nichts. `--cases`
und `--profiles` bleiben massgeblich: die CLI uebernimmt `corpus_file` aus
einem gewaehlten Experiment nicht automatisch als Korpusargument. Fuer
Taskableitung etwa `--cases evaluation/imports/task_cases.jsonl` und ein
passendes separates Experiment angeben. `context_core.json` wartet auf den
verifizierten Korpus; doppelte Kontroll-/Hauptrasterzellen werden abgewiesen.

### Zugriff und Judge

Serverseitig bleiben Evaluationsrouten per `EVALUATION_API_ENABLED=0`
deaktiviert (`404`). Aktiviert: Evaluation-Credential erforderlich,
bei fehlendem/falschem Header `X-Evaluation-Token` HTTP 401. Auth-Secret ist
dasselbe Credential, das der Judge-Key nutzt: **`EVALUATION_LLM_API_KEY`**,
sonst `TUTOR_LLM_API_KEY` (Fallback wie beim Judge); niemals Credentialwerte
in Request-URLs, Snapshots oder Notebooks speichern. `experiment.ipynb`
lädt das Client-Credential beim Notebookstart automatisch aus der lokalen
`code/.env` (`EVALUATION_LLM_API_KEY`, Fallback `TUTOR_LLM_API_KEY`),
sofern sie nicht bereits in der Umgebung steht; der Wert bleibt unausgegeben.
Das Provider-Credential im Header ist nur beim lokalen Betrieb vertretbar;
bei vernetztem Betrieb ein eigenes Secret vorsehen.

`GET /api/evaluation/config` liefert geheimnisfreien Tutor-Snapshot/hash sowie
Judge-`rule_id`, `judge_model`, `judge_parameters`. Es macht keinen
Provideraufruf. Der Judge ist optional und startet nie implizit nach einer
Generierung oder einem Report. Server-`EVALUATION_JUDGE_LLM` hat absichtlich
keinen Defaultalias, muss vor Nutzung explizit gesetzt und erlaubt sein.
Defaultparameter sind Temperatur `0.0`, Max-Tokens `1200`;
aktuelle Judge-Regel-ID ist `judge-rubric-1.0-v2`.

Die Judgefunktionen sind aktuell Python-API, keine zusaetzlichen CLI-Subcommands:

```python
from pathlib import Path
from evaluation.judge import prepare_judge_run

run_dir = Path("evaluation/runs/pilot-001")
manifest = prepare_judge_run(
    run_dir, "judge-001", judge_model="explicit-distinct-allowed-alias"
)
```

`prepare_judge_run` ist offline und friert nur neueste erfolgreiche
`live_tutor_api`-Ausgaben, gemeinsame Korpusreferenzen und Requestpayloads ein.
Beispielalias bewusst ersetzen; Vorbereitung prueft keine Live-Allowlist.
Ohne gespeicherte Erfolge, Korpusreferenz oder vollstaendige Policy wird
abgebrochen. `execute_judge_run(..., execute_live=True)` verlangt eigene
Livefreigabe, gueltiges Evaluation-Credential, aktivierten Server und einen **anderen**
Alias als den bekannten Generatoralias jedes Targets. Ein neuer Judge-Run-ID
ist unveraenderlich; Resume pinnt die beobachtete Judgekonfiguration separat.

Offlineauswertung **nach** gespeicherter autorisierter Judgeausfuehrung:

```python
from evaluation.judge import summarize_judgements

summary = summarize_judgements(run_dir, "judge-001", compare_humans=True)
```

Ein nur vorbereiteter Judgeplan kann Abdeckung/fehlende Bewertungen berichten,
ist jedoch selbst noch keine Modellbewertung.

Der Judge bekommt Task/Antwort, gemeinsame Referenzhypothese, gemeldete
Verifizierung, die konkrete Zielantwort mit SHA-256, effektive Stufe/Policy,
Modus/Phase und echten beobachteten Generatorkontext. Referenz und Sichtbarkeit
sind getrennt: nicht an den Generator gesendete Referenzen bleiben moegliche
Bewertungsdaten, nicht behaupteter Promptkontext. Fehlende echte
`prompt_messages` werden nie durch Requestfelder oder lokale Preview ersetzt.
Ein gespeicherter Manifestpolicyeintrag wird als `saved_manifest_not_observed`
markiert, nicht als beobachtete aktive Regel ausgegeben.

Judge v2 erhaelt auch separate `diagnosis_hypothesis`, `current_message`,
`turn_index` und `generator_rule_settings` (`diagnosis_mode`,
`ask_activating_question`, `hide_hint_level`, `enforce_word_limit`). Fehlende
Regelsettings bleiben unbekannt, nicht automatisch aktiv. Die gemeinsame
Referenz gilt fuer die urspruengliche Initialantwort; eine Folgeantwort wird
durch `current_message` nicht nachtraeglich mit diesem Fehlerlabel gegradet.
Requestmessage und separate Hypothese ersetzen keinen fehlenden beobachteten
Generatorprompt. `diagnosis_match` beurteilt bevorzugt die separate Hypothese,
sonst eine explizite Diagnose im Hint, sonst fehlend/nicht anwendbar.

Judgeantworten enthalten fuenf separate Likert-, sechs Kategorie-Kriterien,
optional `diagnostic_question_quality`/`diagnosis_match`, Begruendung und
Textbelege; alle Werte duerfen bei fehlender Evidenz fehlen. Auf Stufe 0 geht
es um diagnostische Fragequalitaet statt rechnerischer Hinteskalation.
`general` aktiviert keine Tutor-Stufenpolicy; nichtanwendbare Kriterien
explizit als `nicht_anwendbar` behandeln, fehlend als `null`, Unsicherheit
als `unklar`. Kein erfundener PRT-Nachweis und keine Gesamtpunktzahl.

HTTP-Fehler, ungueltiges JSON, Target-/Configdrift und Transportambiguitaet
bleiben technische Judgeattempts, keine guten Ratings. Bekannte HTTP-Fehler
brauchen `retry_failed=True`; ambigue/ungueltige Attempts werden nie replayed.
Judgeerfolge werden nicht erneut bewertet. Rohantwort, echte Judge-Messages,
Timing, Parameter und unbekannte Providertelemetrie werden getrennt gespeichert.

`summarize_judgements` schreibt nur Judgekennzahlen. `compare_humans=True`
liefert gepaarte kriteriumsbezogene Differenzen zum selben Targetattempt;
es importiert, ersetzt oder mittelt keine Expertenratings. Aliasverschiedenheit
beweist weder statistische Unabhaengigkeit noch Kalibrierung des Zweitmodells.
Judgeberichte und Human-Abweichungstabellen trennen jetzt `condition_id` und
`turn_index`; unterschiedliche Dialogschritte werden nicht gemeinsam gewertet.

## Artefakte und Reports

```text
manifest.json, plan.jsonl                        Input-, Quellen-, Plan-/Bedingungshashes
inputs/cases.jsonl, profiles.json, experiment.json  Notebook-/vorbereitete Snapshots
events.jsonl, generations.jsonl                  Generatorstarts, Fehler und tatsaechliche Outputs
checks.jsonl                                    pass/fail/inconclusive/not_applicable
reviews/review_packet.csv, review_mapping.json   Neutraler Humanbogen und verborgenes Mapping
reviews/ratings.jsonl                            Nur validierte menschliche Ratings
derived/ausgaben.csv                             Menschenlesbare Rohausgaben aller Versuche (auch Demo/Fehlversuche, mit execution_source- und outcome-Spalte); keine Forschungskennzahl
derived/summary.csv, paired_comparisons.csv, report.md  Generator-/Humanreport
reviews/judge/<ID>/manifest.json, inputs/         Unveraenderliche Judgeplanung und Targets
reviews/judge/<ID>/runtime_configuration.json     Separat beobachtete Judgeidentitaet
reviews/judge/<ID>/events.jsonl, judgements.jsonl  Separate Judgeattempts/Outputs
reviews/judge/<ID>/derived/judge_summary.csv      Modellratings mit eigenen Nennern
reviews/judge/<ID>/derived/expert_disagreements.csv  Optionale Human-Abweichungen
reviews/judge/<ID>/derived/judge_report.md        Getrennter Judgebericht
```

CLI-Runs referenzieren ihre angegebenen Inputs; `inputs/` ist nicht bei jedem
CLI-Plan automatisch ein archivierter Quellenbestand. Hashes sind keine
Sourcecodekopien. Judge- und aktuelle Runs verlangen passende Quellen/Inputs;
bei Aenderungen neue Runs anlegen, nicht gespeicherte Hashes reparieren.

`report.py` verwendet nur neueste erfolgreiche Liveantworten je Job fuer
Content, alle gescheiterten Attempts bleiben technisch. `check` und `report`
schreiben zusaetzlich immer `derived/ausgaben.csv` (Notebook-Exportzelle
nutzt dieselbe Funktion): menschenlesbare Rohausgaben aller gespeicherten
Versuche, inklusive Demo-/Fehlversuche mit `execution_source`- und
`outcome`-Spalte. Diese Datei ist ein Roh-Export und keine Kennzahl; die
Fachkennzahlen bleiben ausschliesslich `live_tutor_api`. Humanratings werden
als `rating_source="human"` getrennt gehalten; als Judge deklarierte Ratings
werden nicht in menschliche CSVs importiert. Teilrating, leerer Wert,
Unsicherheit und Nichtanwendbarkeit erhalten eigene n/N; keine kompensierende
Gesamtnote. Mathematische Sicherheit wird nicht mit Sprachqualitaet verrechnet.

Gruppen trennen `condition_id`, Modell, Profil, effektive Stufe, Phase, Turn,
Policy-Modus, Startwahl und Skripthash. Ein Vergleich gegen `base` paart nur
denselben Fall/Start/Modell/Wiederholung/Turn/Skript innerhalb der Bedingung.
`compare_runs([reference_run, condition_run, ...])` paart verschiedene
Bedingungen offline anhand gleicher Caseidentitaet und denselben Designkeys;
effektive adaptive Stufen/Phasen sind Outcomes, keine erzwungenen Matchkeys.
Fehlende Responses/Ratings und nicht passende Zellen bleiben explizit;
Wiederholungen und Turns sind keine unabhaengigen Aufgaben.

Checks nutzen beobachtete aktive Policy/Flags, kontrollieren Konfigurations-
und Responseidentitaet sowie Referenz-Doppelfreigaben. Wortzahl/Stufennennung
sind `not_applicable`, wenn die entsprechende Regel deaktiviert oder `general`
aktiv ist. Kein positiver Endantworttreffer bleibt `inconclusive` mit
unbekannter Anwesenheit; Literalmatching und begrenztes SymPy sind weder
vollstaendige LaTeX-/Derivationsdetektion noch Produktions-Loesungsfilter.

## Kern-Semantik im Überblick

- **Manifest**: eingefrorene Hashes von Experiment, Korpus, Profilen,
  Policy und Quellcode; `--resume` bricht bei Abweichung ab.
- **Journal (`events.jsonl`)**: jeder Versuch wird vor dem Versand
  registriert; ein Abbruch nach Versand erzeugt `transport_ambiguous`
  und wird bei Resume nicht wiederholt.
- **Budget**: Dispatchte Kosten 4/2 mit 80 Einheiten/h als Default und
  separatem Generatorrequestlimit; Fehler/offene Attempts zaehlen mit.
  Keine Quotaueberwachung anderer Providerkeynutzer.
- **Verifizierung**: `allow_unverified_cases=false` schliesst unverified
  Mathematik aus. Synthetische Livepiloten bleiben kontrollierte Hypothesen,
  Offline-Demos bleiben ganz aus den Forschungskennzahlen ausgeschlossen.
- **Fachliche Eignung**: fehlende Diagnose/Feedback/Regeln/Schritte
  schließen das betreffende Profil für den Fall aus; kein Fallback auf
  kleinere Kontexte.
