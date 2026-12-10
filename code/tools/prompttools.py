"""Lokaler Editor und JSON-Import fuer versionierte Prompttexte (kein Server)."""

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional

# Direkter Aufruf vom Projektstamm: App-Paket liegt im benachbarten code/.
CODE_DIR = Path(__file__).resolve().parent.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from app import config
from app.prompt_texts import (
    JUDGE_KEYS, PLACEHOLDERS, PromptTextError, SECTION_KEYS, TUTOR_LIST_KEYS,
    TUTOR_TEXT_KEYS, parse_prompt_texts,
)


class AdminError(ValueError):
    """Ungueltige Eingabe oder konkurrierende Dateiaenderung."""


REVISION_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,32}\Z")

HELP = {
    "description": "Kurze Beschreibung der Revision (max. 1000 Zeichen). Dokumentiere hier die Aenderung gegenueber der Vorlage. Geht nicht in den Prompt ein.",
    "role_tutor": "Systemrolle im Tutormodus: Stufe, Ziel, erlaubte und verbotene Inhalte. Erlaubte Platzhalter: {hint_level}, {level_name}, {level_goal}, {level_may_include}, {level_must_not_include}.",
    "role_general": "Systemrolle im allgemeinen Modus ohne didaktische Stufenregeln.",
    "rules_heading": "Ueberschrift vor den allgemeinen Systemregeln.",
    "empty_list": "Text fuer eine leere Liste von Stufenerlaubnissen oder -verboten.",
    "user_message_empty": "User-Nachricht, wenn keine Kontextabschnitte uebermittelt werden.",
    "rule_no_reevaluation": "Verhindert eigenstaendige Neubewertung in entsprechenden Diagnosemodi.",
    "rule_diagnosis_none": "Regel im Diagnosemodus 'none': keine Diagnosehypothese ausgeben.",
    "rule_follow_up": "Regel fuer die Antwort auf eine aktuelle Chatnachricht.",
    "rule_diagnostic_question": "Regel fuer die diagnostische Frage auf Stufe 0.",
    "rule_hide_hint_level": "Optionale Regel: interne Stufennummer nicht in der Antwort nennen.",
    "rule_word_limit": "Optionale Wortgrenze der Stufe. Nur hier ist {max_words} als Platzhalter erlaubt.",
    "rule_activating_question": "Optionale Regel fuer aktivierende Rueckfragen.",
    "rule_latex_notation": "Optionale Regel zur LaTeX-Notation in der Tutorantwort.",
    "rule_structured_output": "Ausgabevorgabe fuer strukturierte Tutorantworten. Literale JSON-Klammern sind erlaubt; nur benannte {platzhalter} werden geprueft.",
    "rule_structured_hypothesis_model": "Ausgabevorgabe fuer eine unsichere Hypothese im Modell-Diagnosemodus.",
    "rule_structured_hypothesis_null": "Ausgabevorgabe ohne Modell-Diagnose: Hypothese muss null sein.",
    "rule_output_tutor": "Abschlussregel: nur einen Tutorhinweis ausgeben.",
    "rule_output_general": "Abschlussregel des allgemeinen Modus.",
    "rules_base": "Immer geltende Systemregeln. JSON-Liste nichtleerer, unterschiedlicher Strings; insbesondere STACK-Autoritaet und Schutz vor Anweisungen in Studierendendaten bewahren.",
    "rules_diagnosis_provided": "Regeln bei bereitgestellter Diagnose: Herkunft und Unsicherheit respektieren, keine PRT-Evidenz erfinden. JSON-Liste.",
    "rules_diagnosis_model": "Regeln fuer eigenstaendige, ausdruecklich unsichere Modellhypothesen. JSON-Liste.",
    "question_text": "Titel des Aufgabenstellung-Abschnitts im User-Kontext; der Inhalt kommt separat aus der Aufgabe.",
    "student_answer": "Titel des isolierten Abschnitts fuer untrusted Studierendenantworten.",
    "diagnosis_prt": "Titel eines explizit als PRT gekennzeichneten Diagnosecodes.",
    "diagnosis_provided": "Titel eines bereitgestellten, nicht zwingend verifizierten Diagnosecodes.",
    "feedback_prt": "Titel von explizit als PRT gekennzeichnetem Feedback.",
    "feedback_provided": "Titel von bereitgestelltem, nicht zwingend verifiziertem Feedback.",
    "score": "Titel des numerischen STACK-Scores, sofern im Kontext freigegeben.",
    "learning_goals": "Titel der Lernziele im User-Kontext.",
    "math_rules": "Titel der mathematischen Regeln im User-Kontext.",
    "solution_steps": "Titel der Referenzschritte; Uebermittlung bleibt durch Kontextoption UND Stufenfreigabe geschuetzt.",
    "final_answer": "Titel der Referenzendloesung; Uebermittlung bleibt durch Kontextoption UND Stufenfreigabe geschuetzt.",
    "current_message": "Titel der aktuellen Chatnachricht, auch wenn der bisherige Verlauf ausgeschaltet ist.",
    "rubric_system": "Systemtext des optionalen protocol-2-Judges (judge-rubric-1.0-v2). Bewertung bleibt getrennt vom Tutor und von menschlichen Ratings.",
    "manual_scale_system": "Systemtext des manuellen 0-5-Judges. Rubrik-ID ist manual-judge-<Revision>; eine neue Revision erhaelt eine neue ID.",
}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AdminError(f"Doppelter JSON-Schluessel: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> Dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise AdminError(f"JSON nicht lesbar ({path}): {error}") from error
    if not isinstance(data, dict):
        raise AdminError("JSON-Wurzel muss ein Objekt sein")
    return data


def read_prompts(path: Path) -> Dict:
    data = read_json(path)
    if not data:
        raise AdminError("Promptdatei darf nicht leer sein")
    for revision in data:
        check_revision(revision, data[revision])
    return data


def check_revision(revision: str, entry: Dict) -> None:
    if not isinstance(revision, str) or not REVISION_PATTERN.fullmatch(revision):
        raise AdminError("Revision: 1-32 Zeichen, nur A-Z, a-z, 0-9, _, . oder -")
    try:
        parse_prompt_texts({revision: entry}, revision)
    except PromptTextError as error:
        raise AdminError(str(error)) from error


def blank_revision() -> Dict:
    """Explizit unvollstaendiger Entwurf: Speichern erst nach Validierung."""
    return {
        "description": "",
        "tutor": {
            **{key: "" for key in TUTOR_TEXT_KEYS},
            **{key: [] for key in TUTOR_LIST_KEYS},
            "sections": {key: "" for key in SECTION_KEYS},
        },
        "judge": {key: "" for key in JUDGE_KEYS},
    }


def _digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise AdminError(f"Promptdatei nicht lesbar: {path}") from error


def add_revision(path: Path, revision: str, entry: Dict, expected_digest: Optional[str] = None) -> str:
    """Validiert alle Revisionen und schreibt atomar; bestehende bleiben erhalten."""
    check_revision(revision, entry)
    before = _digest(path)
    if expected_digest is not None and before != expected_digest:
        raise AdminError("Promptdatei wurde extern geaendert; bitte neu laden")
    data = read_prompts(path)
    if revision in data:
        raise AdminError(f"Revision {revision!r} existiert bereits; kein Ueberschreiben")
    data[revision] = copy.deepcopy(entry)
    # Auch die Gesamtheit validieren, bevor irgendeine Datei geschrieben wird.
    for name in data:
        check_revision(name, data[name])
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=".prompts-", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        if _digest(path) != before:
            raise AdminError("Promptdatei wurde waehrend des Speicherns geaendert; bitte neu laden")
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return _digest(path)


def import_entry(path: Path, revision: str) -> Dict:
    """Akzeptiert ein Revisionsobjekt oder genau ein {revision: objekt}."""
    data = read_json(path)
    if set(data) == {revision}:
        data = data[revision]
    check_revision(revision, data)
    return data


def launch_gui(path: Path) -> None:
    # CLI-Import braucht kein tkinter und funktioniert auch ohne Desktop.
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError as error:
        raise AdminError("Tkinter fehlt; fuer die GUI Python mit Tk-Unterstuetzung installieren") from error

    class Editor:
        def __init__(self):
            try:
                self.root = tk.Tk()
            except tk.TclError as error:
                raise AdminError(f"Grafische Sitzung nicht verfuegbar: {error}") from error
            self.root.title("Promptrevisionen – lokales Admin-Tool")
            self.root.geometry("1050x740")
            self.path = path
            self.document = read_prompts(path)
            self.digest = _digest(path)
            self.draft = None
            self.current = None
            self.field = None
            self.revision = tk.StringVar()
            self.name = tk.StringVar()
            self.status = tk.StringVar(value=f"Datei: {path} | Ansicht bestehender Revisionen ist schreibgeschuetzt")
            top = ttk.Frame(self.root, padding=10)
            top.pack(fill="x")
            ttk.Label(top, text="Revision ansehen:").pack(side="left")
            self.selector = ttk.Combobox(top, textvariable=self.revision, values=sorted(self.document), state="readonly", width=22)
            self.selector.pack(side="left", padx=5)
            self.selector.bind("<<ComboboxSelected>>", lambda _: self.select_revision())
            ttk.Button(top, text="Neue leere Revision", command=lambda: self.new(False)).pack(side="left", padx=3)
            ttk.Button(top, text="Kopie als neue Revision", command=lambda: self.new(True)).pack(side="left", padx=3)
            ttk.Button(top, text="JSON importieren", command=self.import_file).pack(side="left", padx=3)
            ttk.Button(top, text="Neu laden", command=self.reload).pack(side="left", padx=3)

            bar = ttk.Frame(self.root, padding=(10, 0, 10, 8))
            bar.pack(fill="x")
            ttk.Label(bar, text="Neue Revisions-ID:").pack(side="left")
            ttk.Entry(bar, textvariable=self.name, width=25).pack(side="left", padx=5)
            ttk.Button(bar, text="Revision speichern", command=self.save).pack(side="left", padx=5)
            ttk.Label(bar, text="Bestehende Revisionen bleiben unveraendert.").pack(side="left", padx=10)

            body = ttk.Panedwindow(self.root, orient="horizontal")
            body.pack(fill="both", expand=True, padx=10)
            left = ttk.Frame(body)
            right = ttk.Frame(body)
            body.add(left, weight=1)
            body.add(right, weight=3)
            self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
            self.tree.pack(fill="both", expand=True)
            self.tree.bind("<<TreeviewSelect>>", self.select_field)
            self.tree.insert("", "end", iid="description", text="Beschreibung")
            tutor = self.tree.insert("", "end", iid="tutor", text="Tutor – Systemtexte und Regeln", open=True)
            for key in TUTOR_TEXT_KEYS + TUTOR_LIST_KEYS:
                self.tree.insert(tutor, "end", iid="tutor." + key, text=key)
            sections = self.tree.insert(tutor, "end", iid="tutor.sections", text="Kontext-Abschnittstitel", open=True)
            for key in SECTION_KEYS:
                self.tree.insert(sections, "end", iid="tutor.sections." + key, text=key)
            judge = self.tree.insert("", "end", iid="judge", text="Judge – Rubriken", open=True)
            for key in JUDGE_KEYS:
                self.tree.insert(judge, "end", iid="judge." + key, text=key)
            self.title = ttk.Label(right, text="Feld waehlen", font=("TkDefaultFont", 12, "bold"))
            self.title.pack(anchor="w", pady=5)
            self.help = ttk.Label(right, wraplength=640, justify="left")
            self.help.pack(fill="x", pady=5)
            self.text = tk.Text(right, wrap="word", undo=True)
            self.text.pack(fill="both", expand=True)
            self.text.bind("<<Modified>>", self.changed)
            ttk.Label(self.root, textvariable=self.status, padding=10, wraplength=1000).pack(fill="x")
            self.revision.set(sorted(self.document)[0])
            self.select_revision()
            self.root.protocol("WM_DELETE_WINDOW", self.close)
            self.root.mainloop()

        def changed(self, _):
            if self.text.edit_modified():
                if self.draft is not None and self.field:
                    self.status.set("Ungespeicherte Aenderungen im Entwurf – zum Uebernehmen Feld wechseln oder speichern.")
                self.text.edit_modified(False)

        def flush(self):
            if self.draft is None or not self.field:
                return
            value = self.text.get("1.0", "end-1c")
            parts = self.field.split(".")
            if parts[-1] in TUTOR_LIST_KEYS:
                try:
                    value = json.loads(value, object_pairs_hook=_unique_pairs)
                except (json.JSONDecodeError, AdminError) as error:
                    raise AdminError(f"{self.field}: JSON-Liste ungueltig: {error}") from error
            node = self.draft
            for part in parts[:-1]:
                node = node[part]
            node[parts[-1]] = value

        def confirm_discard(self):
            return self.draft is None or messagebox.askyesno("Entwurf verwerfen?", "Ungespeicherten Entwurf verwerfen?")

        def show(self, field):
            self.field = field
            self.text.config(state="normal")
            self.text.delete("1.0", "end")
            if field:
                parts = field.split(".")
                node = self.current
                for part in parts:
                    node = node[part]
                self.text.insert("1.0", json.dumps(node, ensure_ascii=False, indent=2) if isinstance(node, list) else node)
                self.title.config(text=field)
                info = HELP[parts[-1]]
                if parts[-1] in TUTOR_LIST_KEYS:
                    info += " Jede Regel ist ein eigener String im JSON-Array; keine doppelten Regeln."
                allowed = PLACEHOLDERS.get(parts[-1])
                if allowed:
                    info += " Erlaubte Platzhalter: " + ", ".join(sorted("{" + key + "}" for key in allowed)) + "."
                self.help.config(text=info + "\nAlle Texte: nichtleer, max. 20.000 Zeichen; unbekannte Platzhalter werden abgewiesen.")
            if self.draft is None:
                self.text.config(state="disabled")
            self.text.edit_modified(False)

        def select_field(self, _):
            selection = self.tree.selection()
            target = selection[0] if selection else None
            if target in ("tutor", "tutor.sections", "judge"):
                target = None
            try:
                self.flush()
            except AdminError as error:
                messagebox.showerror("Feld ungueltig", str(error))
                if self.field:
                    self.tree.after_idle(lambda: self.tree.selection_set(self.field))
                return
            self.show(target)

        def select_revision(self):
            if not self.confirm_discard():
                self.revision.set(self.current_revision)
                return
            self.current_revision = self.revision.get()
            self.draft = None
            self.current = self.document[self.current_revision]
            self.name.set("")
            self.show(self.field)
            self.status.set(f"Nur-Lesen: {self.current_revision} | {self.current.get('description', '')}")

        def begin(self, entry, suggested):
            if not self.confirm_discard():
                return
            self.draft = copy.deepcopy(entry)
            self.current = self.draft
            self.name.set(suggested)
            self.show(self.field)
            self.status.set("Entwurf bearbeiten; Speichern prueft alle Pflichtfelder und ueberschreibt keine Revision.")

        def new(self, copy_existing):
            self.begin(self.document[self.revision.get()] if copy_existing else blank_revision(), "")

        def import_file(self):
            source = filedialog.askopenfilename(title="Revisions-JSON waehlen", filetypes=[("JSON", "*.json"), ("Alle Dateien", "*")])
            if not source:
                return
            revision = self.name.get().strip()
            if not revision:
                messagebox.showerror("Revisions-ID fehlt", "Neue Revisions-ID zuerst oben eintragen.")
                return
            try:
                entry = import_entry(Path(source), revision)
            except (AdminError, ValueError) as error:
                messagebox.showerror("Import fehlgeschlagen", str(error))
                return
            self.begin(entry, revision)

        def save(self):
            if self.draft is None:
                messagebox.showinfo("Nur-Lesen", "Zuerst eine neue Revision oder Kopie anlegen.")
                return
            try:
                self.flush()
                revision = self.name.get().strip()
                self.digest = add_revision(self.path, revision, self.draft, self.digest)
                self.document[revision] = copy.deepcopy(self.draft)
            except (AdminError, ValueError, OSError) as error:
                messagebox.showerror("Speichern fehlgeschlagen", str(error))
                return
            self.selector.config(values=sorted(self.document))
            self.draft = None
            self.revision.set(revision)
            self.current_revision = revision
            self.current = self.document[revision]
            self.name.set("")
            self.show(self.field)
            self.status.set(f"Revision {revision} gespeichert. Server-Neustart und TUTOR_PROMT_REVISION={revision} fuer Aktivierung erforderlich.")

        def reload(self):
            if not self.confirm_discard():
                return
            try:
                self.document = read_prompts(self.path)
                self.digest = _digest(self.path)
            except (AdminError, ValueError) as error:
                messagebox.showerror("Laden fehlgeschlagen", str(error))
                return
            self.selector.config(values=sorted(self.document))
            self.revision.set(sorted(self.document)[0])
            self.draft = None
            self.select_revision()

        def close(self):
            if self.confirm_discard():
                self.root.destroy()

    Editor()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Lokales Admin-Tool fuer Promptrevisionen")
    parser.add_argument("--prompts", type=Path, default=config.PROMPTS_PATH, help="Ziel-Promptdatei (Standard: TUTOR_PROMPTS_PATH)")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("gui", help="Tkinter-GUI oeffnen (Standard)")
    importer = sub.add_parser("import", help="Validierte JSON-Revision neu hinzufuegen")
    importer.add_argument("--revision", required=True, help="Neue Revisions-ID")
    importer.add_argument("--input", required=True, type=Path, help="JSON-Revisionsobjekt oder {revision: Objekt}")
    args = parser.parse_args(argv)
    try:
        if args.command == "import":
            entry = import_entry(args.input, args.revision)
            add_revision(args.prompts, args.revision, entry)
            print(f"Revision {args.revision} gespeichert in {args.prompts}")
        else:
            launch_gui(args.prompts)
    except (AdminError, ValueError, OSError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
