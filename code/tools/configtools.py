"""Lokales GUI-/CLI-Werkzeug fuer nicht-geheime JSON-Defaults in code/config/."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CODE_DIR))
from app.config import (  # noqa: E402
    SETTINGS_PATH, SETTINGS, _unique_settings_keys, read_settings, validate_settings,
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path: Path, data: dict, expected: str) -> None:
    """Nur gepruefte Daten atomar schreiben; externe Aenderungen nicht uebernehmen."""
    validate_settings(data)
    if digest(path) != expected:
        raise ValueError("Datei wurde extern geaendert; bitte neu laden")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".settings-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if digest(path) != expected:
            raise ValueError("Datei wurde waehrend des Speicherns geaendert")
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def parse_value(name: str, raw: str):
    if name not in SETTINGS:
        raise ValueError(f"Unbekannte oder geheime Einstellung: {name}")
    kind = SETTINGS[name][0]
    if kind in {"text", "csv"}:
        value = raw
    else:
        try:
            value = json.loads(raw, object_pairs_hook=_unique_settings_keys,
                               parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        except (ValueError, json.JSONDecodeError) as error:
            raise ValueError(f"{name}: ungueltiger JSON-Wert: {error}") from error
    validate_settings({name: value})
    return value


def gui(path: Path) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox, ttk
    except ImportError as error:
        raise RuntimeError("Tkinter fehlt; fuer die GUI Python mit Tk-Unterstuetzung installieren") from error
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise RuntimeError(f"Grafische Sitzung nicht verfuegbar: {error}") from error
    root.title("configtools – Konfiguration")
    root.geometry("950x600")
    data = read_settings(path)
    state = {"digest": digest(path), "selected": None}
    frame = ttk.Frame(root, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=f"JSON-Defaults: {path}  |  .env hat Vorrang; Geheimnisse nur in .env",
              wraplength=900).pack(anchor="w", pady=6)
    body = ttk.Frame(frame)
    body.pack(fill="both", expand=True)
    menu = ttk.Frame(body)
    menu.pack(side="left", fill="y", padx=(0, 12))
    scrollbar = ttk.Scrollbar(menu, orient="vertical")
    names = tk.Listbox(menu, width=39, exportselection=False,
                       yscrollcommand=scrollbar.set)
    scrollbar.config(command=names.yview)
    names.pack(side="left", fill="y")
    scrollbar.pack(side="right", fill="y")
    for name in SETTINGS:
        names.insert("end", name)
    right = ttk.Frame(body)
    right.pack(side="left", fill="both", expand=True)
    title = ttk.Label(right, text="Einstellung auswaehlen", font=("TkDefaultFont", 12, "bold"))
    title.pack(anchor="w")
    info = ttk.Label(right, wraplength=560, justify="left")
    info.pack(anchor="w", pady=10)
    value = tk.Text(right, height=8, wrap="word")
    value.pack(fill="both", expand=True)
    status = tk.StringVar(value="Wert bearbeiten, speichern oder JSON-Override entfernen.")
    ttk.Label(frame, textvariable=status, wraplength=900).pack(anchor="w", pady=5)

    def selected(_=None):
        selection = names.curselection()
        if not selection:
            return
        name = names.get(selection[0])
        state["selected"] = name
        kind, explanation = SETTINGS[name]
        title.config(text=name)
        info.config(text=f"{explanation}\nJSON-Typ: {kind}. "
                    "Text/CSV ohne Anfuehrungszeichen; Boolesche Werte true/false; "
                    "Objekte und Zahlen als JSON eingeben. Leeres Textfeld ist ein leerer String.")
        value.delete("1.0", "end")
        if name in data:
            current = data[name]
            value.insert("1.0", current if isinstance(current, str) else
                         json.dumps(current, ensure_ascii=False, indent=2))
            status.set("JSON-Override vorhanden; .env kann ihn beim Serverstart uebersteuern.")
        else:
            status.set("Kein JSON-Override: bisheriger Code-Standard oder .env gilt.")

    names.bind("<<ListboxSelect>>", selected)

    def change(remove=False):
        name = state["selected"]
        if name is None:
            messagebox.showinfo("Auswahl", "Zuerst eine Einstellung auswaehlen.")
            return
        try:
            updated = dict(data)
            if remove:
                updated.pop(name, None)
            else:
                updated[name] = parse_value(name, value.get("1.0", "end-1c"))
            save(path, updated, state["digest"])
            data.clear()
            data.update(updated)
            state["digest"] = digest(path)
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("Speichern fehlgeschlagen", str(error))
            return
        selected()
        status.set(f"{name} {'entfernt' if remove else 'gespeichert'}; Server-Neustart erforderlich.")

    def reload_file():
        try:
            new_data = read_settings(path)
            state["digest"] = digest(path)
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Laden fehlgeschlagen", str(error))
            return
        data.clear()
        data.update(new_data)
        selected()

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=5)
    ttk.Button(buttons, text="Wert speichern", command=change).pack(side="left", padx=3)
    ttk.Button(buttons, text="JSON-Override entfernen", command=lambda: change(True)).pack(side="left", padx=3)
    ttk.Button(buttons, text="Neu laden", command=reload_file).pack(side="left", padx=3)
    root.mainloop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Nicht-geheime Konfiguration in code/config/settings.json")
    parser.add_argument("--settings", type=Path, default=SETTINGS_PATH, help="JSON-Zieldatei")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("gui", help="Grafischen Editor starten (Standard)")
    sub.add_parser("list", help="Zulaessige Einstellungen und Beschreibungen")
    put = sub.add_parser("set", help="JSON-Default setzen")
    put.add_argument("name")
    put.add_argument("value", help="Text direkt, sonst JSON (true/false/Zahl/Objekt)")
    drop = sub.add_parser("unset", help="JSON-Default entfernen")
    drop.add_argument("name")
    args = parser.parse_args(argv)
    try:
        if args.action == "list":
            for name, (kind, help_text) in SETTINGS.items():
                print(f"{name} ({kind}): {help_text}")
        elif args.action in {"set", "unset"}:
            if args.name not in SETTINGS:
                raise ValueError(f"Unbekannte oder geheime Einstellung: {args.name}")
            data = read_settings(args.settings)
            expected = digest(args.settings)
            if args.action == "set":
                data[args.name] = parse_value(args.name, args.value)
            else:
                data.pop(args.name, None)
            save(args.settings, data, expected)
            print(f"{args.name}: JSON-Defaults gespeichert; Neustart erforderlich")
        else:
            gui(args.settings)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
