"""Automatischer Ordner-Überblick für den Agenten (ohne KI, schnell).

Damit ein Agent sich in einem NEUEN Projekt nicht erst mühsam durch list_dir hangeln muss, bekommt er bei jeder
Aufgabe eine kompakte Landkarte des Arbeitsordners mit: Ordner, Dateitypen, Einstiegsdateien und vor allem die
großen Dateien, die er nie von vorn lesen soll. Begrenzt auf wenige hundert Tokens.
"""
from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

SKIP = {"node_modules", "__pycache__", ".venv", "venv", ".git", "wissen", ".papierkorb"}
MAX_FILES = 30_000          # Abbruch bei riesigen Ordnern
TIME_BUDGET = 1.5           # Sekunden
BIG_LINES = 2_000           # ab so vielen Zeilen gilt eine Datei als groß
COUNT_MIN_BYTES = 60_000    # nur Dateien ab dieser Größe auf Zeilen zählen (kleinere sind nie "groß")
TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".log", ".json", ".xml", ".html", ".htm", ".py", ".cs", ".js", ".ts",
            ".java", ".cpp", ".c", ".h", ".ini", ".cfg", ".yaml", ".yml", ".sql", ".ps1", ".bat", ".css"}
ENTRY_NAMES = ("readme", "anweisung", "index", "00_index", "agents", "claude", "inhalt", "start")

_cache: dict[str, tuple[float, str]] = {}


def _count_lines(p: Path) -> int:
    n = 0
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            n += chunk.count(b"\n")
    return n + 1


def build(root: str) -> str:
    """Kompakter Überblick (Markdown-Text). Wird ~60 s zwischengespeichert."""
    if not root or not os.path.isdir(root):
        return ""
    hit = _cache.get(root)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    base = Path(root)
    t0 = time.time()
    top: dict[str, dict] = {}
    top_files: list[str] = []
    big: list[tuple[int, str]] = []
    entries: list[str] = []
    total = 0
    cut = False
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP)
        rel_dir = Path(dirpath).relative_to(base)
        first = rel_dir.parts[0] if rel_dir.parts else ""
        for fn in filenames:
            if fn.startswith("."):
                continue
            total += 1
            p = Path(dirpath) / fn
            rel = (rel_dir / fn).as_posix()
            ext = p.suffix.lower() or "(ohne)"
            if first:
                info = top.setdefault(first, {"n": 0, "ext": Counter(), "names": [], "sub": Counter()})
                info["n"] += 1
                if len(rel_dir.parts) >= 2:
                    info["sub"][rel_dir.parts[1]] += 1
                info["ext"][ext] += 1
                if len(info["names"]) < 6:
                    info["names"].append(rel)
            else:
                top_files.append(fn)
            stem = p.stem.lower()
            if len(rel_dir.parts) <= 2 and any(stem.startswith(e) for e in ENTRY_NAMES) and ext in (".md", ".txt"):
                entries.append(rel)
            try:
                size = p.stat().st_size
                if ext in TEXT_EXT and size >= COUNT_MIN_BYTES and time.time() - t0 < TIME_BUDGET:
                    lines = _count_lines(p)
                    if lines >= BIG_LINES:
                        big.append((lines, rel))
            except OSError:
                pass
            if total >= MAX_FILES or time.time() - t0 > TIME_BUDGET * 2:
                cut = True
                break
        if cut:
            break

    lines = [f"ORDNER-ÜBERBLICK (automatisch erstellt): {total}{'+' if cut else ''} Dateien. "
             "Nutze ihn, statt dich mit list_dir durchzuhangeln."]
    if entries:
        lines.append("Einstieg – zuerst lesen: " + ", ".join(f"`{e}`" for e in sorted(entries)[:6]))
    if top_files:
        shown = ", ".join(f"`{f}`" for f in sorted(top_files)[:12])
        more = f" … (+{len(top_files) - 12})" if len(top_files) > 12 else ""
        lines.append(f"Dateien direkt im Ordner: {shown}{more}")
    if top:
        lines.append("Unterordner:")
        for name in sorted(top)[:25]:
            info = top[name]
            types = ", ".join(f"{e} {c}" for e, c in info["ext"].most_common(4))
            if info["n"] <= 4:
                detail = ", ".join(f"`{x}`" for x in info["names"])
                lines.append(f"- `{name}/` – {info['n']} Datei{'en' if info['n'] != 1 else ''}: {detail}")
            else:
                lines.append(f"- `{name}/` – {info['n']} Dateien ({types})")
                if info["sub"]:
                    subs = ", ".join(f"`{name}/{d}/` {c}" for d, c in info["sub"].most_common(6))
                    more = f" … (+{len(info['sub']) - 6})" if len(info["sub"]) > 6 else ""
                    lines.append(f"  darin: {subs}{more}")
        if len(top) > 25:
            lines.append(f"- … und {len(top) - 25} weitere Ordner")
    if big:
        lines.append("GROSSE Dateien – NIE von vorn lesen, erst search_files, dann read_file(um_zeile=…):")
        for n, rel in sorted(big, reverse=True)[:10]:
            lines.append(f"- `{rel}` – {n:,} Zeilen".replace(",", "."))
        if len(big) > 10:
            lines.append(f"- … und {len(big) - 10} weitere große Dateien")
    text = "\n".join(lines)
    _cache[root] = (time.time(), text)
    return text
