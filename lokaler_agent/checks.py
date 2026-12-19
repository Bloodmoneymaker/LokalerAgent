"""Automatische Prüfungen – damit auch ein kleines Modell klare Fehlermeldungen bekommt, statt Fehler zu übersehen.

1. check_file(): Syntax-Prüfung direkt nach write_file (XML, JSON, Python, CSV, PowerShell, SKILL.md …).
2. run_project_check(): optionales Prüfskript des Projekts (pruefen.py / pruefen.ps1 / pruefen.bat im Projektordner
   oder in .agent/). Läuft vor der Abschlussmeldung; Exit-Code ≠ 0 heißt: es gibt noch Fehler.
"""
from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

XML_EXT = {".xml", ".csproj", ".props", ".targets", ".xaml", ".config", ".svg", ".resx", ".plist"}
PS_TIMEOUT = 20
CHECK_TIMEOUT = 180
CHECK_NAMES = ("pruefen.py", "pruefen.ps1", "pruefen.bat", "pruefen.cmd", "pruefen.sh")
MAX_OUT = 4000


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _show(text: str, line: int) -> str:
    lines = text.splitlines()
    if 1 <= line <= len(lines):
        return f"\n  Zeile {line}: {lines[line - 1].strip()[:200]}"
    return ""


def check_xml(text: str) -> str:
    body = text.lstrip("﻿")
    try:
        ET.fromstring(body.encode("utf-8"))
    except ET.ParseError as e:
        line, col = e.position
        return f"XML ungültig: {e}{_show(body, line)}"
    return ""


def check_json(text: str) -> str:
    try:
        json.loads(text.lstrip("﻿"))
    except json.JSONDecodeError as e:
        return f"JSON ungültig: {e.msg} (Zeile {e.lineno}, Spalte {e.colno}){_show(text, e.lineno)}"
    return ""


def check_python(text: str, name: str) -> str:
    try:
        compile(text, name, "exec")
    except SyntaxError as e:
        return f"Python-Syntaxfehler: {e.msg} (Zeile {e.lineno}){_show(text, e.lineno or 0)}"
    return ""


def check_csv(text: str) -> str:
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        return ""
    width = len(rows[0])
    bad = [i + 1 for i, r in enumerate(rows[1:], start=1) if len(r) != width]
    if bad:
        return (f"CSV uneinheitlich: Kopfzeile hat {width} Spalten, aber Zeile(n) {', '.join(map(str, bad[:5]))} "
                f"haben eine andere Anzahl (Komma im Text? Dann in \"Anführungszeichen\" setzen).")
    return ""


def check_powershell(path: Path) -> str:
    if os.name != "nt":
        return ""
    cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile("
           f"'{str(path).replace(chr(39), chr(39) * 2)}',[ref]$null,[ref]$e); "
           "$e | ForEach-Object { 'Zeile ' + $_.Extent.StartLineNumber + ': ' + $_.Message }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, text=True, timeout=PS_TIMEOUT, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return ""
    out = (r.stdout or "").strip()
    return ("PowerShell-Syntaxfehler:\n" + "\n".join(out.splitlines()[:5])) if out else ""


def check_skill(text: str) -> str:
    if not text.startswith("---") or text.find("\n---", 3) == -1:
        return "SKILL.md braucht oben einen Kopf zwischen --- und --- mit name: und description:."
    head = text[3:text.find("\n---", 3)].lower()
    missing = [k for k in ("name:", "description:") if k not in head and
               not (k == "description:" and "beschreibung:" in head)]
    return f"SKILL.md-Kopf unvollständig – es fehlt: {', '.join(missing)}" if missing else ""


def check_file(path: Path, text: str) -> str:
    """Leerer String = in Ordnung, sonst eine kurze Fehlerbeschreibung."""
    ext = path.suffix.lower()
    try:
        if path.name.upper() == "SKILL.MD":
            return check_skill(text)
        if ext in XML_EXT:
            return check_xml(text)
        if ext == ".json":
            return check_json(text)
        if ext in (".py", ".pyw"):
            return check_python(text, path.name)
        if ext == ".csv":
            return check_csv(text)
        if ext in (".ps1", ".psm1"):
            return check_powershell(path)
    except Exception:  # noqa: BLE001 – eine Prüfung darf das Schreiben nie verhindern
        return ""
    return ""


# ---------------------------------------------------------------- Projekt-Prüfskript
def find_project_check(folder: str) -> Path | None:
    if not folder:
        return None
    for sub in ("", ".agent"):
        for name in CHECK_NAMES:
            p = Path(folder) / sub / name
            if p.is_file():
                return p
    return None


def run_project_check(folder: str) -> tuple[int, str] | None:
    """Führt das Prüfskript aus. None = keins vorhanden. Sonst (Exit-Code, Ausgabe)."""
    script = find_project_check(folder)
    if script is None:
        return None
    if script.suffix == ".py":
        cmd = [sys.executable if not getattr(sys, "frozen", False) else "python", str(script)]
    elif script.suffix == ".ps1":
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    elif script.suffix == ".sh":
        cmd = ["bash", str(script)]
    else:
        cmd = ["cmd", "/c", str(script)]
    try:
        r = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=CHECK_TIMEOUT,
                           encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return 1, f"Prüfskript {script.name} hat länger als {CHECK_TIMEOUT} s gebraucht – abgebrochen."
    except OSError as e:
        return 1, f"Prüfskript {script.name} konnte nicht starten: {e}"
    out = ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
    if len(out) > MAX_OUT:
        out = out[:1000] + "\n…\n" + out[-(MAX_OUT - 1000):]
    return r.returncode, f"[{script.name}, Exit-Code {r.returncode}]\n{out or '(keine Ausgabe)'}"
