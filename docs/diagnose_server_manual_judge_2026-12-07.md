# Diagnose: Manuelle-Skala-Judge / Server-Erreichbarkeit (2026-12-07)

Stand vor dem PC-Neustart. Keine Secrets in dieser Datei; Tokenwerte bleiben
in `code/.env` (Server) — niemals drucken, committen oder in URLs/Logs.

## Verifizierte Befunde

1. **Zwei Serverprozesse liefen gleichzeitig** (Port 8000 in getrennten
   Netzwerk-Namespaces):
   - **WSL** (PID 218267, gestartet 14:22, `--host 127.0.0.1`): antwortete
     schnell auf `/health` (200, 13 ms), lieferte aber für
     `/api/evaluation/config` mit dem aktuellen `code/.env`-Token **HTTP 401**
     → der Prozess hatte einen **anderen/stale Token** geladen
     (Serverstart vor `.env`-Änderung oder Env-Override der Start-Shell;
     `load_dotenv` überschreibt bestehende Umgebungsvariablen nicht).
     → von mir gestoppt; nach Neustart überflüssig.
   - **Windows PowerShell** (PID 21776, `python.exe`, Listener auf
     `127.0.0.1:8000` laut `Get-NetTCPConnection`): das ist der Server, den das
     Notebook (Windows-Jupyter) erreicht. **Er antwortete nicht einmal auf
     `/health`** (Timeout nach 15/20 s), nur 2 Threads → der Prozess hing
     komplett. → von mir beendet und aus PowerShell ein neuer Server gestartet
     (`--host 0.0.0.0 --port 8000`, sichtbares Fenster).

2. **Nach dem Neustart- Versuch antwortete auch der neue Prozess nicht innerhalb
   von 20 s** auf `/health` (Windows 127.0.0.1). Ursache ungeklärt — das
   PowerShell-Fenster zeigt beim Neustart den Start-/Fehlerzustand.
   Nach dem PC-Neustart sind alle Zustände frisch.

3. **WSL → Windows-Host-IP (172.25.192.1:8000) timeoutet** (8 s) — vermutlich
   Windows-Firewall blockt eingehend auf der WSL-vEthernet-Schnittstelle.
   Mein Diagnosezugriff von WSL auf den Windows-Server ist deshalb nicht
   verlässlich; die verbindlichen Tests müssen auf Windows laufen.

4. **Konfiguration in `code/.env`** (nichtgeheime Werte):
   - `LLM_BASE_URL=https://api.cortecs.ai/v1`, `LLM_MODEL=qwen3.8-27b`
   - `LLM_ALLOWED_MODELS` enthält `claude-haiku-5-5` ✓
   - `EVALUATION_API_ENABLED=1`, `EVALUATION_JUDGE_MODEL=claude-haiku-5-5` ✓
   - `LLM_TIMEOUT=180` (Judge wartet serverseitig max. ~180 s; bei
     Verbindungsfehlern einmaliger Retry ohne `chat_template_kwargs`
     → ~360 s bis HTTP 502)
   - `EVALUATION_JUDGE_MAX_TOKENS`/`EVALUATION_JUDGE_TEMPERATURE` nicht gesetzt
     → Defaults 1200 / 0.0
   - `EVALUATION_API_TOKEN` vorhanden (106 Zeichen, nie ausgeben)
   - Windows User-/Machine-Env enthält den Token **nicht** → kein Override auf
     der Windows-Seite.

5. **Erklärung der Symptome:**
   - „Geschuetzte Konfiguration nicht lesbar (HTTP None): Transport-Timeout":
     Notebook → Windows-Server hing komplett → 420-s-Timeout des
     ManualJudge-Transports, bevor überhaupt ein Judge-Aufruf stattfand.
   - „Judge antwortet nach 300 s nicht (Limit=1)": Config-GET ging durch, der
     einzelne Judge-POST hing serverseitig am SAIA-Aufruf
     (`claude-haiku-5-5` + `response_format: json_object` +
     `chat_template_kwargs.enable_thinking=false`). Bekanntes SAIA-Problem
     (AGENTS.md Known Issue 8): Gateways können auf das Thinking-Feld mit
     HTTP 500 (leerem Body) reagieren; Fallback-Retry existiert. Bei echtem
     Hänger des Gateways: 180 s Timeout (+Retry) → ~6 min bis 502.

## Hypothesen (ungeklärt)

- Warum der Windows-Server hing (auch nach Neustart): hängende SAIA-Aufrufe im
  Threadpool, Startproblem des neuen Prozesses (Fenster-Inhalt prüfen) oder
  geisterhafter Portbelegung nach Kill. PC-Neustart räumt das ab.
- Ob `claude-haiku-5-5` über cortecs mit `json_object` + Thinking-Feld
  sauber antwortet — erst nach einem stabilen Server prüfbar.

## Checkliste nach dem PC-Neustart

1. **Genau EINEN Server starten** (PowerShell im Verzeichnis `code`):
   ```powershell
   cd D:\Documents\Uni\Master\Thesis\stack-llm-tutor-interface\code
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   Fenster muss `Uvicorn running on http://127.0.0.1:8000` zeigen und keine
   Tracebacks. In WSL darf kein `uvicorn` laufen (`ps aux | grep uvicorn`).

2. **Windows-Kurztests** (PowerShell, ~1 s erwartet):
   ```powershell
   Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 http://127.0.0.1:8000/health
   ```
   ```powershell
   $t = ((Get-Content .\.env) | Where-Object { $_ -match '^EVALUATION_API_TOKEN=' }) -replace '^EVALUATION_API_TOKEN=', ''
   $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Headers @{ 'X-Evaluation-Token' = $t } http://127.0.0.1:8000/api/evaluation/config
   ($r.Content | ConvertFrom-Json).judge_model
   ```
   Erwartung: `/health` 200; config 200 mit `judge_model=claude-haiku-5-5` und
   `manual_judge_rule_id=manual-judge-1.0`. Bei 401: Server aus `code/`
   starten (falsches cwd) oder Port 8000 doppelt belegt
   (`Get-NetTCPConnection -LocalPort 8000 -State Listen`).

3. **Notebook**: Kernel neu starten → alle Zellen → `Limit`-Feld auf `1`,
   „LLM-Bewertung starten". Mit der neuen Implementierung läuft der Judge im
   Hintergrund-Thread; es erscheinen Fortschrittszeilen je abgeschlossener
   Zeile (Rahmen + Zell-Output) und spätestens nach 60 s ein Zeit-Stand.
   - Endet mit `502` → Serverfenster zeigt
     `manual-judge <id> generation failed: <Klasse>: <Text>` → SAIA-Ursache.
   - Hängt es trotzdem → Serverfenster prüfen; ggf. `LLM_DISABLE_THINKING=0`
     in `.env` (sendet kein Thinking-Feld) und Server neu starten.

4. **SAIA-Seite**: Dashboard (Rate-Limit ~100 Anfragen/h; abgebrochene
   earlier Attempts haben Budget verbraucht). Schlüssel altert (6 Monate,
   Rotation im Dashboard).
