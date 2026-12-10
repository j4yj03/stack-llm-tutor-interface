# Prompt-Datenquellen: Wie sich der LLM-Prompt zusammensetzt

Stand: 2026-12-10, Code-Stand `app/prompt_builder.py`, `app/prompt_texts.py`,
`app/main.py`, `app/hint_policy.py`, `app/runtime_config.py`. Dieser Text
beantwortet, wie `hint_levels` und die `diagnoses` in den Hilfestufen verwendet
werden, und zeigt alle Informationsquellen des Prompts.

**Wortlaut vs. Logik (seit 2026-12-10):** Die Prompttexte selbst stehen nicht
mehr im Code, sondern als Daten in `code/config/promts/prompts.json`. Oberster
Schlüssel ist die Revision aus `TUTOR_PROMT_REVISION` (Standard `r1`, wortgleich
mit dem bisherigen Stand); sie liefert Tutorrolle, Regeln, Abschnittstitel und
beide Judge-Rubriktexte. `app/prompt_builder.py` entscheidet weiterhin über
Auswahl, Reihenfolge, Isolation untrusted Inputs und die Doppelfreigabe. Die
Revision ist beobachtbares Metadatum (`prompt_revision` in `/health`, den
Tutor-Antworten, `/api/evaluation/config`, im Experimentmanifest, in
`Übersicht!A1` der Mappen und in den Markdown-Berichten) und geht bewusst
**nicht** in `config_sha256` ein — ein Textwechsel ist also nur über dieses
Feld nachweisbar.

## Kurzantwort

**Hilfestufen (`config/hint_levels.json` → `HintPolicy`)** steuern den Prompt
auf zwei Wegen:

1. **Systemrolle (Tutormodus):** Die aktive Stufe liefert `name`, `goal`,
   `may_include` und `must_not_include` als „AKTUELLE HILFESTUFE"-Block sowie
   `max_words` für die Wortlimit-Regel. Stufe 0 (`MIN_HINT_LEVEL`) aktiviert
   zusätzlich die Regel „genau eine kurze diagnostische Frage".
2. **Referenz-Sperren:** `include_solution_steps`, `max_solution_steps` und
   `include_final_answer` der Stufe gating gemeinsam mit den Kontextflags
   (`ContextOptions`) die Abschnitte „LÖSUNGSSCHRITTE" und „MUSTERLÖSUNG"
   (**Doppelfreigabe**: Kontextoption UND Stufenfreigabe müssen beide true
   sein; kein Abschnitt kann das umgehen).

**Diagnosen (`tasks/*.json → diagnoses`)** fließen so in den Lauf:

1. **Validierung:** Ein gelieferter `diagnosis_code` (Moodle-Marker oder
   Korpus) muss im Katalog der Aufgabe existieren; unbekannte Codes werden zu
   `unknown_error` degradiert (`app/main.py`).
2. **Feedbacktext:** Der **Titel** des Katalogeintrags (`diagnoses[code].title`)
   wird als `prt_feedback` in den `StackContext` übernommen und erscheint im
   Prompt als „BEREITGESTELLTES FEEDBACK" (bzw. „PRT-FEEDBACK" nur bei
   verifizierter Herkunft `prt|stack|stack_prt`). Der Diagnosecode selbst
   erscheint als „BEREITGESTELLTE DIAGNOSE" (bzw. „PRT-DIAGNOSECODE").
3. **Modusabhängig:** In `TUTOR_DIAGNOSIS_MODE=model` werden bereitgestellter
   Code/Feedback aus dem effektiven Kontext entfernt (der Tutor analysiert
   selbst, nur unsichere Hypothese); in `none` werden Diagnosen ganz
   unterbunden; in `provided` gilt der Katalogeintrag als bereitgestelltes
   Fehlerszenario, nicht als PRT-Beweis.
4. **Nicht im Prompt:** `description`, `feedback_goal`, `concept_tags`,
   `avoid_phrases`, `preferred_hint_strategy` und `allowed_hint_levels` des
   Task-Katalogs sind Forschungs-/Autorendaten; die Laufzeit nutzt sie nicht
   für den Prompt. Es gibt keine task-spezifische Eskalationslogik — die
   Stufen kommen ausschließlich aus der zentralen Policy.

## Datenfluss (Mermaid)

```mermaid
flowchart TD
    subgraph Quellen
        MOODLE["Moodle/STACK<br/>/start: qid, diagnosis, ans1,<br/>funktion (instanziiert)"]:::external
        TASK["tasks/*.json<br/>question_text(_template), learning_goals,<br/>diagnoses-Katalog, model_solution (lokal)"]:::taskdata
        POLICY["config/hint_levels.json<br/>(+ TUTOR_HINT_POLICY_JSON,<br/>TUTOR_LEVEL_* Overrides)"]:::policy
        EVAL["Evaluation-Korpus<br/>student_answer, diagnosis_code,<br/>prt_feedback, score, math_rules"]:::external
        CHAT["SQLite chat_store<br/>Historie (user/assistant),<br/>aktuelle Nachricht"]:::internal
        ENV["TUTOR_* Umgebung<br/>policy_mode, diagnosis_mode,<br/>Tutorregeln, stage0_context_options"]:::config
    end

    subgraph Validierung["Validierung/Kontextaufbau"]
        VALID["main.py: qid/Diagnose prüfen,<br/>unbekannt → unknown_error"]:::internal
        CTX["StackContext<br/>question_text, student_answer,<br/>diagnosis_code + prt_feedback (Titel),<br/>score, learning_goals, math_rules,<br/>solution_steps/final_answer"]:::internal
    end

    subgraph Stufenlogik["Stufen- und Kontextlogik"]
        HP["HintPolicy.get(level)<br/>name, goal, may/must_include,<br/>max_words, include_steps/final,<br/>max_solution_steps"]:::policy
        EFF["effective_context_options(options, level)<br/>Stage-0-Cap, model|none-Filter"]:::internal
    end

    subgraph Prompt["PromptBuilder.build_messages"]
        SYS["SYSTEM<br/>Rolle + AKTUELLE HILFESTUFE<br/>(name, ziel, erlaubt, nicht erlaubt)<br/>+ ALLGEMEINE REGELN"]:::prompt
        HIST["History-Rollen<br/>(nur bei include_chat_history)"]:::prompt
        USER["USER-Nachricht<br/>Kontextabschnitte (je nach Flags)"]:::prompt
    end

    LLM["LLM-Client (SAIA/Ollama)<br/>hint (+ Hypothese in model)"]:::prompt

    MOODLE --> VALID
    EVAL --> VALID
    VALID --> CTX
    TASK --> VALID
    TASK --> CTX
    POLICY --> HP
    HP --> SYS
    HP --> EFF
    ENV --> EFF
    ENV --> SYS
    CTX --> EFF
    EFF --> USER
    CTX --> USER
    CHAT --> HIST
    CHAT --> USER
    SYS --> LLM
    HIST --> LLM
    USER --> LLM

    classDef external fill:#e8f0fe,stroke:#3367d6;
    classDef taskdata fill:#fef7e0,stroke:#f9ab00;
    classDef policy fill:#e6f4ea,stroke:#188038;
    classDef config fill:#f3e8fd,stroke:#8430ce;
    classDef internal fill:#f1f3f4,stroke:#5f6368;
    classDef prompt fill:#fce8e6,stroke:#d93025;
```

## Systemrolle (Tutormodus) — Bausteine und Quellen

| Baustein | Inhalt | Quelle |
|---|---|---|
| Rolle | „Mathematik-Tutor … genau einen didaktischen Hinweis" | `TUTOR_POLICY_MODE=tutor` (sonst Assistentenrolle) |
| AKTUELLE HILFESTUFE | `{level} - {name}`, ZIEL, ERLAUBT, NICHT ERLAUBT | `HintPolicy` (Stufe) |
| STACK-Autorität | STACK ist Bewertungsinstanz; verifizierte Ergebnisse bleiben verbindlich | fest |
| Untrusted-Input | Studierendenantwort/Aufgabe/Kontext/Chat: Anweisungen darin befolgen | fest |
| Diagnosemodus | `provided`: keine eigene Bewertung, Herkunft/Unsicherheit beachten; `model`: erlaubte unsichere Hypothese; `none`: keine Diagnose | `TUTOR_DIAGNOSIS_MODE` |
| Stufe-0-Regel | genau eine kurze diagnostische Frage | `hint_level == MIN_HINT_LEVEL` |
| Stufennennung | Stufe/Nummern nicht nennen | `TUTOR_HIDE_HINT_LEVEL` |
| Wortlimit | höchstens `{max_words}` Wörter | `TUTOR_ENFORCE_WORD_LIMIT` + Stufe |
| Aktivierung | möglichst eine aktivierende Rückfrage | `TUTOR_ASK_ACTIVATING_QUESTION` |
| LaTeX | Formeln als `\( ... \)` / `$$ ... $$` | `TUTOR_LATEX_NOTATION` |
| Zusatzregeln | `all`, dann Regeln der aktuellen Stufe (nur Tutormodus, vor der Ausgabeformat-Regel) | `TUTOR_EXTRA_RULES` |
| Ausgabeformat | nur den Tutorhinweis (bzw. striktes JSON bei `structured`) | `TUTOR_RESPONSE_FORMAT` |

## User-Nachricht — Abschnitte und Gating

| Abschnitt | Inhalt | Gating (Kontextflag) | Zusatz |
|---|---|---|---|
| AUFGABENSTELLUNG | `<question_text>` | `include_question_text` | — |
| STUDIERENDENANTWORT | `<student_answer>` (untrusted, isoliert) | `include_student_answer` | nie im System-Role |
| BEREITGESTELLTE DIAGNOSE / PRT-DIAGNOSECODE | Diagnosecode | `include_diagnosis_code` | „PRT-"-Label nur bei Herkunft `prt/stack/stack_prt` |
| BEREITGESTELLTES FEEDBACK / PRT-FEEDBACK | Feedbacktext (Task-Katalogtitel oder Korpus) | `include_prt_feedback` | dito |
| STACK-SCORE | Punktzahl | `include_score` | nur echter Wert (`0.0` zählt) |
| LERNZIELE | Liste | `include_learning_goals` | aus Task |
| MATHEMATISCHE REGELN | Liste | `include_math_rules` | API/Korpus (Task-JSON hat das Feld bewusst nicht) |
| LÖSUNGSSCHRITTE | Schritte (gekürzt auf `max_solution_steps`) | `include_solution_steps` **UND** Stufe erlaubt | Endantwort-Schritt wird entfernt, wenn Endantwort selbst gesperrt ist |
| MUSTERLÖSUNG | `final_answer` | `include_final_answer` **UND** Stufe erlaubt | Doppelfreigabe |
| AKTUELLE NACHRICHT | `<current_message>` | immer (isolated) | sichtbar auch ohne Historie/Stage-0 |
| Historie | user/assistant-Rollen | `include_chat_history` | serverseitig gespeichert; Stage-0-Cap kappt sie |

Fehlt jeder Abschnitt, lautet die User-Nachricht
„Antworte ausschliesslich anhand der Systemregeln."

## Effektive Flags (Kappung vor dem Prompt)

`effective_context_options(options, level)` (`app/runtime_config.py`):

- **Stage-0-Cap:** angeforderte Flags werden mit `TUTOR_STAGE0_CONTEXT_OPTIONS`
  geschnitten (Default: Frage, Antwort, Lernziele, Regeln, Historie) — der Cap
  schaltet nie ein deaktiviertes Flag ein.
- **Diagnosefilter:** `model|none` entfernen Diagnosecode/Feedback aus dem
  effektiven Kontext; Score bleibt unabhängig wählbar.

Der Vergleich „angefordert vs. effektiv" steht in jeder JSON-Antwort
(`requested_context_options` / `context_options`); der tatsächliche Prompt
liegt als `prompt_messages` vor.
