# Erkenntnisse: Evaluation-Credential-Konsolidierung und Anthropic-kompatibles JSON-Schema (2026-12-08)

Stand: 2026-12-08. Ergänzt
[diagnose_provider_abgleich_und_evaluation_endpoint_2026-12-08.md](diagnose_provider_abgleich_und_evaluation_endpoint_2026-12-08.md)
(dort wurde die separate Evaluation-API eingeführt) und
[diagnose_manual_judge_regeln_provider_api_2026-12-08.md](diagnose_manual_judge_regeln_provider_api_2026-12-08.md).
Keine Secrets in dieser Datei; alle Zeitangaben UTC. Live-Verifikation gegen
Anthropic steht noch aus (Befund 1, offene Punkte).

## Umgesetzte Änderungen (Überblick)

1. **Auth-Secret der Evaluation-API konsolidiert**: die beiden bisherigen
   Geheimnisse `EVALUATION_API_TOKEN` (Server) und `TUTOR_EVALUATION_TOKEN`
   (Client) entfallen. Die geschützten Routen
   (`/api/evaluation/config`, `/judge`, `/manual-judge`, Simulationsfelder)
   authentifizieren jetzt mit derselben Credential-Kette, die der Judge-Key
   bereits nutzt: **`EVALUATION_LLM_API_KEY`, sonst `TUTOR_LLM_API_KEY`**
   (gleicher Fallback wie die Judge-Backend-Auswahl). Der Header
   `X-Evaluation-Token` bleibt unverändert. Serverseitig leitet
   `app/config.py` das abgeleitete `EVALUATION_API_SECRET` her und failt beim
   Start, wenn bei aktivierter API kein Credential gesetzt ist; clientseitig
   zentralisiert `evaluation/credentials.py` die Kette für Runner, Judge,
   Manual-Judge, Korpus- und Notebook-Leak-Prüfungen. Notebooks laden das
   Credential beim Start automatisch aus `code/.env`.
2. **SAIA-Client robust gegen abgelehntes `response_format`**
   (`app/llm/saia.py`): nennt die Providerfehlermeldung `response_format`,
   entfällt dieses Feld im einzigen Wiederholungsversuch (zusätzlich zum
   bestehenden `chat_template_kwargs`-Fallback). Im JSON-Modus entfernt der
   Client genau einen umschließenden Markdown-Codeblock; die strikte
   JSON-Validierung bleibt beim Aufrufer.
3. **`json_schema`-Unterstützung im LLM-Backend**: `LLMClient.chat` nimmt
   optional ein JSON-Schema an (impliziert JSON-Modus). SAIA sendet es als
   `response_format {"type": "json_schema", "json_schema": {name, strict:
   true, schema}}` (Name aus dem Schema-`title`). Ollama ignoriert das Schema
   und schaltet nur auf `format="json"`. Beide Judge-Routen übergeben
   handgeschriebene, strikte Ausgabeschemata `JUDGE_OUTPUT_SCHEMA` /
   `MANUAL_JUDGE_OUTPUT_SCHEMA` aus `app/evaluation_api.py`.
4. **Testbench-Demo-Defaults restauriert**: die committete
   Konfigurationszelle trug Live-Werte aus der Judge-Diagnose
   (`MODE='live'`, `EXECUTE_LIVE=True`, `FETCH_SERVER_CONFIGURATION=True`,
   `JUDGE_RUN_ID='judge-live-002'`); `llm_bewertung.ipynb` enthielt
   Zell-Outputs. Restauriert sind die dokumentierten Demo-Defaults
   (`MODE='demo'`, Live-Freigaben `False`, `RUN_ID='testbench-demo-001'`,
   `JUDGE_RUN_ID='judge-001'`), alle Notebook-Outputs geleert.
5. **Task-Hash-Test an den Quellenvertrag angepasst**: das
   Vorbereitungsmanifest pinnt nur die referenzierten Aufgabendateien
   ("relevant source"); der Test vergleicht jetzt die referenzierte Untermenge
   statt aller Tasks im Verzeichnis.
6. Tests und Doku synchron: `tests/test_llm_saia.py`,
   `tests/test_llm_ollama.py`, `tests/test_evaluation_judge.py`,
   `tests/test_evaluation_manual_judge.py`, `tests/test_config.py`,
   `tests/test_runtime_config.py`, `tests/conftest.py` u. a.; Doku
   (`.env.example`, `code/config/README.md`, `code/app/README.md`,
   `code/app/llm/README.md`, `code/evaluation/README.md`,
   `code/evaluation/notebooks/README.md`, `code/tests/scripts/README.md`,
   `code/README.md`, `docs/evaluation_protocol.md`,
   `docs/auswertung_wissenschaftlich.md`, `AGENTS.md`).

Gesamter Offlinestand: 837 Tests grün (`pytest -m "not integration"`).

---

## Befund 1 — Anthropic (OpenAI-kompatibel) akzeptiert nur `json_schema` mit `strict: true`

**Beobachtung:** Der `manual-judge`-Aufruf gegen
`https://api.anthropic.com/v1/chat/completions` antwortete mit HTTP 400
`{"error":{"code":"invalid_request_error","message":"response_format.type:
Input should be 'json_schema'","type":"invalid_request_error","param":null}}`;
der bestehende Wiederholungsversuch entfernt nur `chat_template_kwargs`, traf
also denselben Fehler, und die Route lieferte 502
(`manual-judge R06-L0 generation failed: LLMConnectionError ...`).

**Ursache:** Der SAIA-Client sendet im JSON-Modus
`response_format {"type": "json_object"}`. Die OpenAI-Kompatibilitätsschicht
von Anthropic akzeptiert laut Dokumentation ausschließlich
`{"type": "json_schema", "json_schema": {name, strict: true, schema}}`;
`json_object` und `text` ergeben grundsätzlich HTTP 400.

**Schema-Teilmenge (Anthropic structured outputs):** keine
`minimum`/`maximum`/`multipleOf`/`minLength`/`maxLength`/`maxItems`
(Array-`minItems` nur 0/1), `additionalProperties: false` auf jedem
Objekt, keine `oneOf`/`not`/rekursiven Schemata, `anyOf` nicht gemeinsam mit
`type`/`properties` im selben Objekt, `$ref`/`$defs` erlaubt, Nullables als
Typ-Arrays (`"type": ["integer", "null"]`) oder Enum mit `null`-Wert, maximal
16 uniontypisierte Parameter und 24 optionale Parameter je Request; `enum`
wird per Grammar erzwungen, Groß-/Kleinschreibung aber nicht garantiert.

**Umsetzung:** Die beiden Judge-Ausgaben sind kleine, stabile Modelle, daher
handgeschriebene Schemata innerhalb dieser Teilmenge statt einer generischen
Transformation: Ratings als `"type": ["integer", "null"]` (6 Unionfelder,
Limit 16), `ja/nein/unklar/nicht_anwendbar` als Enum inkl. `null`-Wert, alle
Objekte mit `additionalProperties: false`, alle Felder in `required` (damit
keine optionalen Parameter). Synchronisation mit den Pydantic-Modellen ist
getestet (`test_judge_output_schemas_stay_in_sync_with_models`,
`test_judge_output_schemas_use_only_supported_json_schema_features`); die
Provider-Grammatik ersetzt die serverseitige strikte Pydantic-Prüfung nicht,
sonst wäre `stufe_angemessen: "nein"` bei abweichender Groß-/Kleinschreibung
fälschlich akzeptiert.

**Degradation:** Lehnt ein Endpunkt das `response_format` ab (Fehlermeldung
nennt `response_format`), entfällt es im einzigen Wiederholungsversuch —
Prompt-JSON plus Codeblock-Stripping plus strenge Pydantic-Prüfung, also das
Verhalten vor dieser Änderung. Unverifizierte Schemadetails können so nie zu
harten Fehlern führen.

**Kostenbild:** Vor der Fix-Version coste jeder Judge-Call gegen Anthropic 2
Requests (400er-Anlauf plus Wiederholung) plus `TUTOR_LLM_RETRY_DELAY`
(Standard 2 s). Mit akzeptiertem Schema ist es 1 Request. Für SAIA/GWDG ist
`json_object` weiterhin gültig; ob SAIA `json_schema` akzeptiert, ist nicht
live geprüft (offener Punkt 2).

---

## Befund 2 — Credential-Kette Server/Client ohne separates Token

**Beobachtung:** Der Serverstart schlug fehl
(`EVALUATION_API_TOKEN ist bei EVALUATION_API_ENABLED=1 erforderlich`), obwohl
`EVALUATION_API_ENABLED=1` und der Judge-Key gesetzt waren; `code/.env`
enthielt keine der beiden Token-Variablen. Der Verdacht einer
Namensinkonsistenz durch die vorige Umbenennungswelle (`LLM_*` →
`TUTOR_LLM_*`, `EVALUATION_JUDGE_MODEL` → `EVALUATION_JUDGE_LLM`) bestätigte
sich im Code nicht — die Aufteilung Server-`EVALUATION_API_TOKEN` /
Client-`TUTOR_EVALUATION_TOKEN` war konsistent, aber nicht konfiguriert.

**Entscheidung (Benutzervorgabe „Ersetzen mit Fallback"):** Das
Auth-Secret ist jetzt dasselbe Credential, das der Judge tatsächlich nutzt.
Das entfernt die dritte Geheimnis-Verwaltung und macht
`EVALUATION_API_ENABLED=1` mit bereits gesetztem Judge-Key sofort lauffähig.
Umgesetzt auf beiden Seiten; die alten Variablen sind vollständig entfernt
(kein Alias, sauberer Bruch). Die Leak-Prüfungen (Korpus-, Notebook-,
Runner-Snapshots, Runtime-Metadaten, Redaction) prüfen beide
Kandidaten der Kette; `configuration_hash` schließt
`evaluation_api_secret` aus; der Public-Snapshot enthält weiterhin nur das
Boolesche `judge_base_url_configured`, nie URL oder Key.

**Sicherheitsabwägung (bewusst dokumentiert):** Ein Provider-API-Key als
Auth-Secret im Header ist nur beim lokalen Betrieb vertretbar (der
Serverprozess hält den Key ohnehin). Bei vernetztem Deployment muss ein
dediziertes Secret her; der Wert darf nie in URLs, Notebooks, Prompts,
Snapshots oder Logs erscheinen. `AGENTS.md` (Sicherheitssektion und
Konfigurationstabelle) ist entsprechend synchron.

---

## Befund 3 — Committete Live-Zustände brachen 19 Offline-Notebooktests

**Beobachtung:** `test_evaluation_notebook.py` lief mit 19 Fehlern
(demo-erzwingende Tests wie
`test_full_notebook_server_start_demo_stays_offline_and_unexecuted`,
`test_real_nbclient_run_all_from_notebook_directory_is_offline` u. a.).
Baselinerprüfung per `git stash` bestätigte: die Fehler existieren bereits an
HEAD, unabhängig von den hier beschriebenen Änderungen.

**Ursachenkette:**

1. Die Konfigurationszelle des Testbenchs trug in HEAD Live-Werte aus der
   manuellen Judge-Diagnose (`MODE='live'`, `EXECUTE_LIVE=True`,
   `FETCH_SERVER_CONFIGURATION=True`, `EXECUTE_JUDGE_LIVE=True`,
   `JUDGE_RUN_ID='judge-live-002'`) statt der laut AGENTS.md committeten
   Demo-Defaults; `llm_bewertung.ipynb` enthielt außerdem Zell-Outputs und
   Execution-Counts der Live-Diagnose.
2. Demo-Tests lesen die committete Konfiguration; Live-Werte führen dort zu
   echten Netzwerkversuchen bzw. falschen Lauf-IDs
   (`testbench-live-001` statt `testbench-demo-001`,
   `judge-live-002` statt `judge-001`).

**Behebung:** Demo-Defaults restauriert, Outputs/Execution-Counts geleert
(projektkonvention: committete Notebooks sind output-frei; die Diagnose-Funde
leben in `docs/`, nicht in Notebook-Outputs). Danach verblieben 3 Fehler.

**Lektion:** Notebook-Konfigurationszellen sind Laufzeitzustand. Vor jedem
Commit: Demo-Defaults prüfen, Outputs leeren; die Offline-Tests erzwingen das
und scheitern sonst bereits bei der Suite.

---

## Befund 4 — Task-Hash-Test erwartete alle statt nur referenzierte Aufgaben

**Beobachtung:**
`test_task_preparation_freezes_selected_tasks_schema_and_all_conditions`
scheiterte, weil `manifest["source_task_hashes"]` gegenüber
`task_source_hashes(tasks_dir, ...)` den Eintrag
`tasks/ableitung_kettenregel_cos_002.json` fehlte.

**Ursache:** Seit der Realrunde liegt mit `ableitung_kettenregel_cos_002`
eine dritte Aufgabedatei im `tasks/`-Ordner. Das Manifest pinnt bewusst nur
die referenzierten Quellen (AGENTS.md: „relevant source"), damit das Editieren
eines nicht genutzten Tasks keinen Lauf invalide macht; der Test verglich
noch gegen alle Tasks (Schreibzeit: nur zwei Tasks im Verzeichnis).

**Behebung:** Der Test vergleicht jetzt die referenzierte Untermenge
(abgeleitet aus den eingefrorenen Cases) und erwartet, dass nicht
referenzierte Tasks ungepinnt bleiben; der Vertrag „nur ausgewählte
Quellen" ist zusätzlich durch
`test_task_preparation_snapshots_only_selected_task_sources` abgedeckt.

---

## Auswirkungen auf Betrieb und Auswertung

- **Anthropic als Judge:** 1 Request je Bewertung (statt 2 inkl. 400er) und
  kein `RETRY_DELAY`-Anlauf; Antwort ist per Grammar schema-konform, die
  Pydantic-Validierung bleibt zusätzlich aktiv.
- **SAIA/GWDG als Judge:** `json_object` bleibt gültig; jetzt wird aber
  `json_schema` gesendet. Falls SAIA das Schemadetail ablehnt, greift der
  Fallback (2 Requests). Live zu prüfen (offener Punkt 2).
- **Kein Einfluss auf den Tutorbetrieb:** Tutor- und
  individuelle Startauswahl nutzen weiterhin `json_output` ohne Schema;
  `TUTOR_RESPONSE_FORMAT=structured` ist unverändert. Die Änderungen
  betreffen ausschließlich die optionalen Judge-Routen und die
  Credential-Verwaltung.
- **Kein Einfluss auf Metriken:** Judge-Ausgaben sind separate
  Kalibrierungsartefakte; technisch ändert sich nur der Request-Envelope und
  die Credential-Herkunft, nicht die Ratings-Logik, das Budget
  (Judge-Versuch bleibt 2 Einheiten) oder die Trennung von Human-/Judge-Ratings.

## Offene Punkte

1. **Live-Verifikation des Schemapfads gegen Anthropic steht aus** (Server
   neu starten, `llm_bewertung.ipynb` erneut ausführen). Die
   Fallback-Kette ist getestet, aber nicht live gegen Anthropic beobachtet.
2. **SAIA-Akzeptanz von `json_schema`** live prüfen; falls abgelehnt, kostet
   jeder Judge-Call weiterhin 2 Requests. Bei Bedarf könnte die
   Schema-Übermittlung konfigurierbar werden — derzeit bewusst nicht
   implementiert.
3. **Enum-Casing-Risiko (Anthropic-Doku):** Grammar garantiert die
   Schreibweise der Enum-Werte nicht vollständig; ein abweichender Wert (z. B.
   `"Ja"`) endet in 502 und wird vom Notebook-Retry abgedeckt. Beobachten, ob
   das in der Realrunde vorkommt.
4. **Key-Rotation:** Der Anthropic-Key (`EVALUATION_LLM_API_KEY`) ist im
   Verlauf der Arbeitssitzung extern sichtbar geworden und sollte im
   Anthropic-Console rotiert werden (Wert steht in keinem Dokument).
5. **Vernetztes Deployment:** vor jedem nicht-lokalen Betrieb dediziertes
   Auth-Secret statt des Provider-Keys vorsehen (Befund 2).
6. **Judge-Alias-Prüfung im manual-judge** (Alias ≠ gespeicherter
   Generatoralias) ist weiterhin nicht erzwungen — siehe Known Issue 16 in
   `AGENTS.md` und
   [diagnose_manual_judge_regeln_provider_api_2026-12-08.md](diagnose_manual_judge_regeln_provider_api_2026-12-08.md).

## Tests und Dokumentation

- Neu: SAIA-Envelope-/Retry-/Fence-Tests
  (`tests/test_llm_saia.py`), Ollama-`json_schema`→`format="json"`-Test,
  Schema-Sync-/Limits-Tests (`tests/test_evaluation_judge.py`),
  Credential-Fallback-Tests (`tests/test_config.py`), aktualisierte
  Judge-/Manual-Judge- und Notebook-Tests.
- Gesamter Offlinestand: 837 grün; Moodle-Smoketest (`node --test`) in der
  WSL-Umgebung ohne Node nicht ausführbar, von den Änderungen nicht berührt.
- Doku synchron: `.env.example`, `code/config/README.md`,
  `code/app/README.md`, `code/app/llm/README.md`,
  `code/evaluation/README.md`, `code/evaluation/notebooks/README.md`,
  `code/tests/scripts/README.md`, `code/README.md`,
  `docs/evaluation_protocol.md`, `docs/auswertung_wissenschaftlich.md`,
  `AGENTS.md`.

---

## Nachtrag (2026-12-08, Abend)

**Befund 5 — Anthropic lehnt `temperature` für das Judge-Modell ab (live
beobachtet).** Der `manual-judge`-Aufruf antwortete mit HTTP 400
`` `temperature` is deprecated for this model. ``; der bestehende
Wiederholungsversuch entfernte nur `chat_template_kwargs` und traf denselben
Fehler → 502. Der eine Fallback-Versuch entfernt jetzt zusätzlich jedes im
Providerfehler genannte optionale Feld (`response_format`, `temperature`);
die Generation nutzt dann den Provider-Default. Offener Punkt 1 (Live-
Verifikation des Schemapfads) bleibt durch diesen Fehler unbeobachtet: die
400er-Reaktion betraf `temperature`, das `json_schema`-Envelope-Verhalten
selbst ist damit weiterhin nicht live bestätigt. Tests:
`test_saia_retries_without_rejected_temperature`,
`test_saia_retries_drops_every_named_rejected_field`,
`test_saia_keeps_temperature_for_unrelated_errors`.

**Offener Punkt 6 erledigt (Alias-Prüfung):** der manual-judge-Client
(`evaluation/manual_judge.py`) erzwingt jetzt einen Judge-Alias verschieden
vom gespeicherten "Tutor LLM"-Alias (E2) je Blatt — fail-fast vor dem
ersten Request und erneut gegen den beobachteten Antwortalias
(`alias_conflict`-Logeintrag, keine geschriebene Bewertung). Die Route selbst
bleibt ohne Generatoralias-Wissen. Details in
[diagnose_manual_judge_regeln_provider_api_2026-12-08.md](diagnose_manual_judge_regeln_provider_api_2026-12-08.md).

**Befund 6 — Nativer Anthropic-Messages-Client statt des
OpenAI-kompatiblen Shims.** Die live beobachteten 200er nach dem
Fallback-Retry belegen: jeder Judge-Call gegen Anthropic kostet weiterhin
zwei Requests (400 wegen `temperature` + Wiederholung) plus
`TUTOR_LLM_RETRY_DELAY`. Ursache ist der Umweg über den
OpenAI-kompatiblen `/v1/chat/completions`-Shim; die native Messages API
(`POST /v1/messages`, Referenz: `docs/anthropic.api_messages.md`) hat
dagegen keinen `temperature`-Parameter, keinen `chat_template_kwargs`-
Ersatz und einen eigenen Strukturpfad. Umgesetzt:

- Neuer Backend-Client `app/llm/anthropic.py` (Modus `anthropic`, Alias
  `anthropic_messages`): `POST {Basis-URL}/v1/messages` (Basis-URL mit oder
  ohne `/v1`), Header `x-api-key` + `anthropic-version: 2023-06-01`,
  Systemprompt als top-level `system` (system/developer-Rollen werden
  dorthin zusammengefasst, `tool` abgelehnt), **kein** `temperature`,
  JSON-Schema als `output_config.format`; Antwort = `type:"text"`-Blöcke
  (Thinking-Blöcke gehen nicht in den Inhalt), leere Antwort ist
  `LLMResponseError` inkl. `stop_reason`; einmaliger Fallback ohne
  provider-abgelehntes `output_config`.
- Judge-Protokoll entkoppelt: `EVALUATION_LLM_API_MODE` (leer =
  `TUTOR_LLM_API_MODE`) wählt den Judge-Modus; Tutor bleibt auf `saia`,
  Judge kann nativ `anthropic` laufen. Snapshot meldet `judge_api_mode`
  zusätzlich zum `judge_base_url_configured`-Flag; die Antwortfelder
  `generation.llm_backend` beider Judge-Routen nennen den effektiven
  Judge-Modus.
- Offener Punkt 1 (Live-Verifikation des Schemapfads) verschiebt sich
  damit: der native Pfad mit `output_config` ist offline getestet, aber
  nicht live gegen Anthropic beobachtet; der Shim-Fallback bleibt als
  Rückfallebene bestehen.
