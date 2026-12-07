# Ordner `code/tasks/`

Stand: 2026-12-07. Lokale Aufgaben-Definitionen fuer den KI-Tutor. Jede Datei ist eine
JSON-Aufgabe und wird beim Serverstart durch `app/task_loader.py`
gegen `schemas/stack_ai_tutor_task.schema.json` validiert.
Formatvertrag: [../schemas/README.md](../schemas/README.md); generische
Laufzeitpolicy: [../config/README.md](../config/README.md).

## Enthaltene Aufgaben

| Datei | `question_id` | Thema | Regeln |
|---|---|---|---|
| `ableitung_kettenregel_exp_001.json` | `ableitung_kettenregel_exp_001` | Ableitungen / Kettenregel bei Exponentialfunktionen | Kettenregel, Potenzregel, Konstantenfaktor |
| `ableitung_kettenregel_cos_002.json` | `ableitung_kettenregel_cos_002` | Ableitungen / Kettenregel bei trigonometrischen Funktionen | Kettenregel, Potenzregel, trigonometrische Ableitung, Konstantenfaktor |
| `ableitung_produktregel_001.json` | `ableitung_produktregel_001` | Ableitungen / Produktregel | Produktregel, innere Ableitung |

`ableitung_kettenregel_cos_002` spiegelt die in einer realen Klausur
(CE11 Mathematik 1 (SL), WiSe 2025/26) eingesetzte Moodle/STACK-Frage
`cos(x^2+1)` wider: identisches `question_text_template`-Wording wie die
exp-Instanz, `model_solution` der Klausurreferenz `-2*x*sin(x^2+1)` mit den
im Export beobachteten Aequivalentformen und erweiterter generischer
Diagnosekatalog (fehlender Ketten-Faktor, aeussere Funktion nicht abgeleitet,
innere Ableitung eingesetzt, Vorzeichen, Produktregel-Konfusion, Syntax,
unknown). Der reale
PRT ist ein einzelner AlgEquiv-Knoten mit generischem Feedback — die Aufgabe
enthaelt deshalb **keine** `evaluation_examples`; die realen Versuche kommen
ueber den Realkorpus-Importer (siehe unten).

## Aufbau (Kurzfassung)

- Identität & Einordnung: `question_id`, `status`, `language`, `topic`, `subtopic`, `difficulty`
- Inhalt: `question_text` (generische Anweisung ohne konkrete Funktion), `question_text_template` (Satzbaustein mit `{funktion}`-Platzhalter), `question_latex`, `given_data` (generisch, z. B. nur `variable`), `learning_goals`, `prerequisites`
- STACK-Bindung: `student_inputs` (z. B. `ans1` als `algebraic_expression`); die konkret instanziierte Funktion kommt aus Moodle/STACK (`funktion`-Parameter)
- Musterlösung: `model_solution.final_answer` + `solution_steps` mit `step_id`, `description`, `formula` — **lokale Beispieldaten eines festen Beispiels**, werden bei Moodle-Varianten nie verwendet
- Diagnosen: `diagnoses` als Katalog erlaubter Fehlercodes und Titel, mit
  `unknown_error` als Laufzeitfallback. Ein Katalogeintrag ist keine ausgefuehrte
  PRT-Pruefung; seine Verwendung als synthetischer Fehlerkontext muss erkennbar sein.
- Legacyfelder `tutor_policy`, `hint_levels`, `prompt_context_policy` bleiben
  schemapflichtig, sind aber weder aktive generische Runtimepolicy noch
  zusaetzliche task-spezifische Eskalationsregeln. `HintPolicy` ist massgeblich.
- Optional `evaluation_examples`: explizite feste Funktion und authored
  Antwortvarianten passend zur lokalen `model_solution`; nur fuer Offlineableitung.

Die Aufgaben gelten als `published` im lokalen Taskformat. Das ist nicht
gleichbedeutend mit `readiness="released"` oder mathematischer/diagnostischer
Verifizierung eines Evaluationsfalls. `math_rules` ist aktuell kein erlaubtes
Top-Level-Taskfeld; nicht ohne synchronisierte Schemamigration hinzufuegen.

## Evaluationsbeispiele

`evaluation_examples` enthaelt genau eine explizite feste Aufgabeninstanz
pro Task mit `instance_id`, `function` und `answers`. Die Funktion wird im
`question_text_template` eingesetzt, nicht aus Studentantworten oder der
Endloesung erraten. Referenzendloesung, Aequivalentformen und geordnete Schritte
stammen aus der **zu genau dieser Funktion passenden** `model_solution`.
Schema-Gueltigkeit beweist diese mathematische Passung nicht; ohne belegte
Pruefung bleibt sie pending. Weitere Funktionen brauchen eigene instanzspezifische Referenzen,
nicht die Wiederverwendung der festen Beispielendloesung.

| Task | Explizite Funktion | Antworten |
|---|---|---:|
| `ableitung_kettenregel_exp_001` | `f(x)=-5*exp(x^2-2*exp(x))` | 9 |
| `ableitung_produktregel_001` | `f(x)=x^2*sin(x)` | 6 |

`ableitung_kettenregel_cos_002` trägt keine Beispiele bei. Die 15 Faelle umfassen
Fehler-, Syntax-, Unknown- und korrekte Kontrollen.
Jede authored Antwort enthaelt `case_id`, `student_answer`,
`expected_input_validity` und `expected_correctness`; optional `expected_error`
als vorhandener Diagnosekey. `null` oder Weglassen bedeutet keine
bereitgestellte Diagnose, nicht automatisch `unknown_error` und nicht eine
nachtraeglich aus der Formel berechnete Diagnose.

Offlineexport aus `code/`, in einen vorhandenen Ausgabeordner:

```bash
python -m evaluation cases-from-tasks --tasks-dir tasks \
    --output evaluation/imports/task_cases.jsonl
```

Eine vorhandene Datei wird nur mit explizitem `--overwrite` ersetzt. Das
Werkzeug validiert alle Tasks, verwirft doppelte Task-/Instanz-/Case-IDs und
unbekannte Fehlerkeys; Tasks ohne diesen optionalen Block tragen keine Faelle
bei. Kein Appimport, keine Datenbank, kein STACK/PRT, kein Provideraufruf.

Ausgaben bleiben `draft`, `response_origin="synthetic_fixture"`,
`mathematics_status="pending"`, `diagnosis_status="pending"`, `score=null`,
`seed=null`. Fehlertitel werden als synthetischer Kontext ohne STACK/PRT-Pruefung
markiert. Referenzen bleiben `evaluation_only`, bis ein Kontextprofil
ausdruecklich Schritte/Endloesung anfordert. Kontrollierte Live-Vergleiche
brauchen beide Opt-ins `allow_unverified_cases=true` und
`allow_task_derived_cases=true`; diese verleihen keine Verifizierung.
Solche Livevergleiche sind gueltige kontrollierte empirische Untersuchungen
ohne PRT-Voraussetzung, nicht Nachweise verifizierten Gradings. Der gemeinsame
Korpuspayload normalisiert synthetische Herkunft auch fuer CLI-Faelle zu
API-`diagnosis_source="synthetic"`.
Vergleich und getrennte Ratings: [../evaluation/README.md](../evaluation/README.md).

## Reale Klausurversuche (`ableitung_kettenregel_cos_002`)

Reale Versuchsdaten sind keine synthetischen Fixtures: Der Importer
`evaluation/real_cases.py` (CLI `cases-from-export`) liest eine authorisierte
Moodle-/STACK-Klausurexportdatei, validiert sie gegen die lokale cos-Aufgabe
und erzeugt Cases mit Provenance `response_origin="real_attempt"`,
tatsaechlichen STACK-Scores (0.0/1.0 aus den Klausurpunkten) und
`diagnosis_code=null` — der reale PRT liefert nur Richtig/Falsch plus
generisches Feedback, keine Fehlerklasse. Die lokale Referenz bleibt
`pending`, bis ein unabhaengiger Audit existiert.

```bash
python -m evaluation cases-from-export \
    --export ../docs/eval/kettenregel_klausur2_wise25_26/klausur2pz_ce11_frage12_kettenregel.json \
    --task tasks/ableitung_kettenregel_cos_002.json \
    --function "f(x)=cos(x^2+1)" \
    --hypotheses ../docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json \
    --question-export "../docs/eval/kettenregel_klausur2_wise25_26/quiz-CE11MaSL-222910-9-Ableitung Kettenregel (Kopie)-20261203-0932.xml" \
    --output evaluation/imports/real_klausur_cases.jsonl
```

Fehlerzuordnungen der realen Antworten leben in der Hypothesen-Datei
(`docs/eval/kettenregel_klausur2_wise25_26/hypothesen.json`, Status
`hypothesis`) und in `evaluation_only.reference.expected_diagnosis` —
**niemals** als bereitgestellte Diagnose im Tutor-Payload. Der generierte
manuelle Bewertungsarbogen (CLI `manual-export`) und der aktuelle
Automatisierungsplan: [../evaluation/README.md](../evaluation/README.md)
und [../../docs/eval/automatisierung_realplan.md](../../docs/eval/automatisierung_realplan.md).

## Neue Aufgabe hinzufügen

1. Neue `*.json`-Datei anlegen (Name = `question_id` gewünscht-kanonisch).
2. `question_id` muss einmalig sein (Duplikate → Startfehler).
3. `unknown_error`-Diagnose **zwingend** definieren (Fallback in `main.py`).
4. Diagnosekeys fuer eine echte Moodleintegration mit deren PRT-Codes
   abstimmen, ohne authored Beispiele als PRT-Evidenz zu deklarieren.
5. Offlinevalidierung mit Taskloader-/Taskcase-Tests pruefen. Serverstart und
   `GET /tasks` sind zusaetzliche Deploymentchecks, keine mathematische Abnahme.
6. Stage 0 und weitere generische Stufen in der zentralen Policy konfigurieren,
   nicht in Legacy-Taskstufen duplizieren. Referenzen einer Moodle-Zufallsvariante
   werden durch den normalen `/start`-Pfad weiterhin nicht angehaengt.
