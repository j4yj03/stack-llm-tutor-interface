@echo off
setlocal

REM Wechsle in das code-Verzeichnis (drei Level hoch von docs/eval/manuell_erstantworten)
cd /d "%~dp0..\..\..\code"

REM Prüfe, ob das Python-Skript existiert
if not exist "evaluation\extract_summary.py" (
    echo FEHLER: evaluation\extract_summary.py nicht gefunden!
    echo Aktueller Pfad: %CD%
    pause
    exit /b 1
)

REM Rufe das Skript mit explizitem Ausgabepfad auf
python evaluation\extract_summary.py "..\docs\eval\manuell_erstantworten\real_klausur_erstantworten.xlsx" -o "..\docs\eval\manuell_erstantworten\real_klausur_erstantworten_summary.xlsx"

if %ERRORLEVEL% neq 0 (
    echo.
    echo FEHLER beim Extrahieren der Summary-Datei!
    pause
    exit /b 1
)

echo.
echo ✓ Fertig! Die Summary-Datei wurde erstellt.
pause
