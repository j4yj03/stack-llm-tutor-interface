# Paket `code/app/llm/`

Stand: 2026-10-02. Providerabstraktion, nicht die Quelle didaktischer Regeln.
Serversteuerung: [../README.md](../README.md); vollstaendige Parameter:
[../../config/README.md](../../config/README.md); kontrollierter Clientpfad:
[../../evaluation/README.md](../../evaluation/README.md).

Backend-Abstraktion für alle LLM-Zugriffe. Die Tutorlogik weiß nichts
über konkrete Anbieterdetails; das Backend wird per Konfiguration gewählt.

## Aufbau

```text
__init__.py   Exporte: LLMClient, Fehlerklassen, create_llm_client
base.py       abstraktes Interface + Fehlhierarchie + Nachrichtenvalidierung
_http.py      gemeinsames requests-POST (TLS verify=True) mit Fehlerzuordnung
saia.py       OpenAI-kompatibler Client für die GWDG SAIA-Plattform
ollama.py     nativer Ollama-Client (/api/chat) als Dev-Fallback
anthropic.py  nativer Anthropic-Client (Messages API, POST /v1/messages)
factory.py    Backend-Wahl nach TUTOR_LLM_API_MODE
```

## Konfiguration (über `app.config`, gefüllt aus `.env`)

| Variable | Bedeutung | Standard |
|---|---|---|
| `TUTOR_LLM_API_MODE` | `saia`, Alias `litellm`/`openai`, `ollama` oder `anthropic` (Alias `anthropic_messages`) | `saia` |
| `TUTOR_LLM_BASE_URL` | Basis-URL; SAIA inklusive `/v1` | `https://chat-ai.academiccloud.de/v1` |
| `TUTOR_LLM_API_KEY` | Bearer-Token (nur lokal in `.env`) | leer |
| `TUTOR_LLM_MODEL` | Default-Modell | `qwen3.8-27b` |
| `TUTOR_LLM_TIMEOUT` | Timeout in Sekunden | `180` |
| `TUTOR_LLM_DISABLE_THINKING` | SAIA `chat_template_kwargs` bzw. Ollama `think=not TUTOR_LLM_DISABLE_THINKING` | `1` |
| `TUTOR_LLM_TEMPERATURE` | Tutor-Temperatur, endlich `0..2` | `0.2` |
| `TUTOR_LLM_MAX_TOKENS` | Tutor-Tokenlimit, Ganzzahl `1..32768` | `400` |
| `TUTOR_LLM_RETRY_DELAY` | Nichtnegative endliche Wartezeit vor SAIA-Fallback | `2` |
| `EVALUATION_LLM_API_MODE` | Eigener API-Modus des Judges; leer = `TUTOR_LLM_API_MODE` | leer |

Das Clientinterface hat weiterhin Defaultargumente `temperature=0.2`,
`max_tokens=400`, `json_output=False`; die Tutororchestrierung uebergibt
explizit die aktuellen Konfigurationswerte. Individuelle Startwahl nutzt
dieselben Generatorparameter und verlangt JSON. Der optionale Judge
uebergibt separat `EVALUATION_JUDGE_TEMPERATURE=0.0` und
`EVALUATION_JUDGE_MAX_TOKENS=1200`, ebenfalls JSON, sowie einen expliziten
Judgealias. Diese Werte sind Requestparameter, keine gemessenen Providerinternas.

URL-Zusammensetzung:

- SAIA: `TUTOR_LLM_BASE_URL + "/chat/completions"` → `https://chat-ai.academiccloud.de/v1/chat/completions`
- Ollama: `TUTOR_LLM_BASE_URL + "/api/chat"` (Basis-URL **ohne** `/v1`, z. B. `http://127.0.0.1:11434`)
- Anthropic: `Basis-URL + ("/v1" fehlt) + "/messages"` → `https://api.anthropic.com/v1/messages`
  (Basis-URL mit oder ohne `/v1` erlaubt; Auth via `x-api-key` plus
  `anthropic-version: 2023-06-01`, kein Bearer-Header)

Der native Ollamaclient uebertraegt `think=not TUTOR_LLM_DISABLE_THINKING` statt
eines fest verdrahteten `false`. Bei `json_output=True` setzt er
`format="json"`; andernfalls fehlt dieses Feld. Temperatur/Tokenlimit gehen
als `options.temperature`/`options.num_predict` an Ollama. Strukturierte
Start-/Tutor-/Judgeantworten nutzen damit auch im lokalen Backend JSONmodus;
die serverseitige Validierung bleibt erforderlich.

## Fehlhierarchie

```text
LLMError
├── LLMConnectionError   # Netzwerk, TLS, Timeout, sonstige HTTP-Fehler
├── LLMAuthError         # kein Key gesetzt, HTTP 401/403
├── LLMRateLimitError    # HTTP 429, liest Retry-After (SAIA: ~100 Calls/h)
└── LLMResponseError     # leere/ungültige Antwort, ungültiges JSON
```

`main.py` mappt: `LLMRateLimitError` → HTTP 429, alle anderen `LLMError` → HTTP 502.

## Verwendung

```python
from app import config
from app.llm import create_llm_client

client = create_llm_client()          # nach TUTOR_LLM_API_MODE
answer = client.chat(
    messages=[{"role": "user", "content": "..."}],
    model=config.TUTOR_LLM_MODEL,
    temperature=config.TUTOR_LLM_TEMPERATURE,
    max_tokens=config.TUTOR_LLM_MAX_TOKENS,
    json_output=config.TUTOR_RESPONSE_FORMAT == "structured",
)
```

`create_llm_client(mode=None, base_url=None, api_key=None)` akzeptiert
optionale Overrides: leer/None bedeutet die konfigurierten Tutor-Werte
(`TUTOR_LLM_BASE_URL`, `TUTOR_LLM_API_KEY`). Der optionale Judge nutzt dies
im Server (`app/evaluation_api.py`), um bei `EVALUATION_LLM_BASE_URL`/
`EVALUATION_LLM_API_KEY` einen separaten Evaluation-Endpoint anzusprechen
(Kostenverteilung); der API-Modus folgt `EVALUATION_LLM_API_MODE` (leer =
`TUTOR_LLM_API_MODE`) und die
Judge-Aliasse muessen weiterhin in der Allowlist (`ALLOWED_MODELS`) erlaubt
sein. Der geschuetzte Konfigurations-Snapshot zeigt nur das
`judge_base_url_configured`-Flag und den effektiven `judge_api_mode`, nie
die URL oder den Key.

Funktionale Einschränkungen: alle Clients validieren Nachrichtenrollen
(`system`, `developer`, `user`, `assistant`, `tool`), kürzen Fehlerausgaben
auf 1000 Zeichen, loggen niemals den API-Key und senden mit `verify=True`.

Das obige Beispiel macht bei Ausfuehrung einen echten Provideraufruf und ist
kein Offlinecheck. Evaluation importiert keinen Providerclient; sie nutzt
Tutor-/Judge-API mit eigenem Live-Gate. Providerkeys bleiben auf dem Server;
`X-Evaluation-Token` traegt dasselbe Evaluation-Credential, das der
Judge-Key nutzt (EVALUATION_LLM_API_KEY, sonst TUTOR_LLM_API_KEY);
lokal vertretbar, bei vernetztem Betrieb eigenes Secret vorsehen.

## Operationsvertrag

Ein fester oder expliziter Start braucht eine Hintoperation; individuelle
Startwahl zuerst eine Auswahloperation und dann den Hint. Stage 0 ist eine
diagnostische Antwort desselben Promptpfads, kein separater Providerbackend.
Adaption entscheidet erst bei einer Folgeinteraktion; sie startet keinen Timer
und erzeugt allein keine neue LLM-Operation.

Der SAIA-Client kann nach `LLMConnectionError` einmal ohne
`chat_template_kwargs` versuchen, sofern das Feld enthalten war.
`TUTOR_LLM_RETRY_DELAY` gilt auch in dieser Auswahl-/Judgeoperation. Mit
`TUTOR_LLM_DISABLE_THINKING=0` fehlt das Feld und der Fallback entfaellt.
Nennt die Providerfehlermeldung `response_format` (z. B. Anthropics
OpenAI-kompatibler Endpoint akzeptiert nur `json_schema`) oder `temperature`
(z. B. Anthropic lehnt `temperature` fuer manche Modelle als deprecated ab),
entfaellt im selben einzigen Wiederholungsversuch auch das genannte Feld; die
Generation nutzt dann den Provider-Default dieses Parameters. Im JSON-Modus entfernt
der Client genau einen umschliessenden Markdown-Codeblock; die strikte
JSON-Validierung bleibt beim Aufrufer. `json_schema` impliziert den
JSON-Modus; SAIA sendet es als `response_format`
`{"type": "json_schema", "json_schema": {name, strict: true, schema}}`
(innerhalb der Anthropic-Schemateilmenge: keine
minimum/maximum/minLength/maxLength/maxItems, additionalProperties:false
auf jedem Objekt, Nullables als Typ-Arrays oder Enum mit null). Die
Judge-Routen uebergeben dafuer handgeschriebene, kompatible Ausgabeschemata
(`JUDGE_OUTPUT_SCHEMA`, `MANUAL_JUDGE_OUTPUT_SCHEMA` in
`app/evaluation_api.py`), die mit ihren Pydantic-Modellen synchron bleiben
muessen; die Provider-Pruefung ersetzt die strikte Pydantic-Validierung
nicht. Ollama ignoriert das Schema und schaltet nur auf `format="json"`.
Requested Thinking-Unterdrueckung ist kein Nachweis effektiven Thinkingmodus.

Der native Anthropic-Client (`anthropic.py`, Modus `anthropic`) umgeht den
OpenAI-kompatiblen `/v1/chat/completions`-Shim und spricht direkt
`POST /v1/messages` an (Referenz: `docs/anthropic.api_messages.md`): der
Systemprompt ist der top-level `system`-Parameter (`system`/`developer`-
Rollen werden dorthin zusammengefasst, `tool` wird abgelehnt), es gibt
**keinen temperature-Parameter** — die angeforderte Temperatur bleibt
Metadaten, das wirksame Verhalten ist der Provider-Default — und
`chat_template_kwargs`/`response_format` entfallen. Ein JSON-Schema geht als
`output_config.format {"type": "json_schema", "schema": ...}`; reiner
JSON-Modus ohne Schema bleibt Prompt-, Fence- und Aufruferpruefung. Die
Antwort wird aus den `type:"text"`-Inhaltsbloecken zusammengesetzt
(Thinking-Bloecke gehen nicht in den Inhalt); leere Inhalte sind
`LLMResponseError` inklusive `stop_reason`. Lehnt der Endpoint
`output_config` ab, entfaellt es im einzigen Wiederholungsversuch. Ein
Judge-Call gegen Anthropic kostet damit einen Request statt vorher
400er-Anlauf plus Wiederholung plus `TUTOR_LLM_RETRY_DELAY`.

Deshalb reserviert das Evaluationsbudget konservativ 4 Einheiten fuer einen
Generatorrequest und 2 fuer einen Judge, nicht exakt beobachtete Calls.
Logische `llm_operations` in der Tutorantwort ist keine Tokenusage oder
Upstreamattemptzahl. Der Public-Snapshot enthaelt angeforderte Parameter,
Timeout und Retrydelay, aber keine Providerkeys, Upstream-URL oder Allowlist.
Providerrequest-/Modell-IDs, Modelldigest, Finishreason, Token und wirksame
Thinkingkonfiguration werden vom aktuellen API-Vertrag nicht beobachtet.

Strukturiertes Tutor-/Judge-JSON wird nach Providerantwort serverseitig
validiert; ein gesetztes `json_output` garantiert keine semantisch korrekten
Diagnosen oder mathematische Verifizierung. Tests mocken `_http.SESSION`;
Integrationstests nur nach expliziter Freigabe ausfuehren.

## Eigene Backends ergänzen

1. Neue Datei im Paket mit Klasse `...(LLMClient)` und Implementierung von `chat()`.
2. Modus-Alias in `factory.py` registrieren.
3. Unit-Tests mit gemocktem `app.llm._http.SESSION` ergänzen (Happy Path + Fehlerklassen).
4. `ALLOWED_MODELS` bzw. `TUTOR_LLM_ALLOWED_MODELS` für die Zielplattform pflegen.
