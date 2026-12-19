"""Werkzeuge des Agents. Alle Dateizugriffe sind auf den Ordner des Projekts beschränkt."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .web import WebError, fetch_url, web_search

MAX_READ = 60_000
MAX_LIST = 400
READ_CHUNK_CHARS = 15_000   # P1.4: Standard-Häppchen für read_file (schont den Kontext)
READ_CHUNK_LINES = 300
BIG_FILE_LINES = 2_000      # größere Dateien ohne Startzeile -> erst Vorschau + Hinweis
AROUND = 40                 # um_zeile: so viele Zeilen davor/danach
COMMAND_TIMEOUT = 120         # Sekunden für run_command
MAX_HITS = 200
SKIP_PARTS = ("node_modules", "__pycache__", ".venv", ".git", ".papierkorb")


class ToolError(Exception):
    pass


class Toolbox:
    def __init__(self, root: str, allow_write: bool, allow_commands: bool, allow_internet: bool = False,
                 extra_roots: list[str] | None = None) -> None:
        self.root = Path(root).resolve() if root else None
        # zusätzliche erlaubte Ordner (z.B. der Mods-Ordner eines Spiels) – nur mit absolutem Pfad erreichbar
        self.extra_roots = [Path(p).resolve() for p in (extra_roots or []) if str(p).strip()] if root else []
        self.allow_write = allow_write and self.root is not None
        self.allow_commands = allow_commands and self.root is not None
        self.allow_internet = allow_internet
        self.max_chars = MAX_READ  # wird vom Agenten an die Kontextgröße angepasst
        self.knowledge_prefixes: set[str] = set()
        self._page_streak: dict[str, int] = {}   # Blätter-Bremse: Weiterlesen pro Datei  # z.B. {"rechnungen", "global"} – vom Agenten gesetzt

    def _guard_knowledge(self, rel: str) -> None:
        """Wissens-Dateien dürfen nur über die Wissens-Werkzeuge geändert werden."""
        first = (rel or "").replace("\\", "/").strip("/").split("/", 1)[0].lower()
        target = self._resolve(rel)
        in_wissen = (self.root / "wissen") in target.parents or target == self.root / "wissen"
        # Wissens-Adressen sehen aus wie „<projekt>/<datei>.md“ – nur genau das abfangen, sonst blockiert ein
        # Projektname wie „Mods“ jeden Ordner Mods/… im Arbeitsordner
        parts = [x for x in (rel or "").replace("\\", "/").strip("/").split("/") if x]
        looks_like_address = (first in self.knowledge_prefixes and not (self.root / first).exists()
                              and len(parts) == 2 and parts[1].lower().endswith(".md"))
        if in_wissen or looks_like_address:
            raise ToolError("Das ist die Wissensablage. Wissens-Dateien NUR mit wissen_speichern "
                            "(z.B. modus='ersetzen', datei='name.md') oder wissen_loeschen ändern – "
                            "nicht mit write_file/make_dir.")

    # ---------- Sicherheit ----------
    def _resolve(self, rel: str) -> Path:
        if self.root is None:
            raise ToolError("Diesem Projekt ist kein Ordner zugewiesen.")
        rel = (rel or ".").strip().strip('"')
        p = Path(rel)
        target = (p if p.is_absolute() else self.root / p).resolve()
        for base in [self.root] + self.extra_roots:
            if target == base or base in target.parents:
                return target
        extra = ("" if not self.extra_roots else
                 " Erlaubt sind außerdem nur: " + "; ".join(str(b) for b in self.extra_roots) + ".")
        raise ToolError(f"Zugriff verweigert: '{rel}' liegt außerhalb des Arbeitsordners.{extra} "
                        "Es wurde NICHTS geändert. Sag dem Nutzer ehrlich, dass du dort nicht hinkommst – "
                        "er kann den Ordner im Projekt unter „Zusätzliche Ordner“ freigeben.")

    def _rel(self, p: Path) -> str:
        try:
            return str(p.relative_to(self.root)).replace("\\", "/") or "."
        except ValueError:
            return str(p)   # liegt in einem zusätzlichen Ordner -> absoluter Pfad

    # ---------- Schemas ----------
    def schemas(self) -> list[dict]:
        def fn(name, desc, props, required):
            return {
                "type": "function",
                "function": {
                    "name": name,
                    "description": desc,
                    "parameters": {"type": "object", "properties": props, "required": required},
                },
            }

        s = []
        if self.allow_internet:
            s += [
                fn("web_search", "Sucht im Internet (DuckDuckGo) und liefert Titel, URL und Kurztext der Treffer. "
                   "Für aktuelle Informationen, Fakten, Dokumentation usw.",
                   {"query": {"type": "string", "description": "Suchbegriffe"}}, ["query"]),
                fn("fetch_url", "Ruft eine Webseite ab und gibt ihren Text zurück (z.B. eine URL aus web_search).",
                   {"url": {"type": "string", "description": "Vollständige http(s)-URL"}}, ["url"]),
            ]
        if self.root is None:
            return s
        s += [
            fn("list_dir", "Listet Dateien und Unterordner eines Ordners (relativ zum Arbeitsordner).",
               {"path": {"type": "string", "description": "Relativer Pfad, '.' für den Arbeitsordner"},
                "recursive": {"type": "boolean", "description": "Rekursiv auflisten"}}, ["path"]),
            fn("read_file", "Liest eine Textdatei mit Zeilennummern, in Häppchen (Standard 300 Zeilen). "
               "Nach einer Suche mit search_files: um_zeile=<Zeilennummer des Treffers> liest genau die Umgebung der "
               "Fundstelle. "
               "Große Dateien NICHT von vorn durchblättern, sondern erst suchen.",
               {"path": {"type": "string", "description": "Relativer Dateipfad, z.B. 'src/Fahrzeug.cs'"},
                "um_zeile": {"type": "integer", "description": "ZEILENNUMMER der Fundstelle aus search_files "
                                                              "(z.B. 22139 bei 'items.xml:22139: …'); liest die "
                                                              "Zeilen davor und danach"},
                "start_line": {"type": "integer", "description": "Ab welcher Zeile lesen (zum Weiterlesen)"},
                "max_zeilen": {"type": "integer", "description": "Höchstens so viele Zeilen (Standard 300)"}},
               ["path"]),
            fn("search_files", "Findet Dateien nach Namen und/oder Textstellen im Inhalt (mit Datei und Zeile). "
               "RICHTIG: dateiname='Fahrzeug.cs' oder '*.cs' oder 'Fahrzeug*'; suchtext='id=7741'. "
               "FALSCH: Pfade oder Suchbegriffe in dateiname (z.B. 'src/*' oder 'id=7741') – Suchbegriffe gehören "
               "in suchtext, Ordner in ordner.",
               {"dateiname": {"type": "string", "description": "Nur der Dateiname, Platzhalter * erlaubt. "
                                                               "Standard '*' (alle Dateien)"},
                "suchtext": {"type": "string", "description": "Optional: Text, der im Inhalt vorkommen soll"},
                "ordner": {"type": "string", "description": "Optional: nur in diesem Unterordner suchen, z.B. 'src'"}},
               []),
        ]
        if self.allow_write:
            s += [
                fn("write_file", "Schreibt (erstellt/überschreibt) eine Textdatei.",
                   {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
                fn("make_dir", "Erstellt einen Ordner.", {"path": {"type": "string"}}, ["path"]),
                fn("delete_file", "Löscht eine Datei oder einen Ordner. Wird in den Papierkorb des Projekts "
                   "(.papierkorb) verschoben und ist wiederherstellbar. Der Nutzer muss zustimmen.",
                   {"path": {"type": "string", "description": "Relativer Pfad der Datei/des Ordners"}}, ["path"]),
            ]
            if self.extra_roots:
                s[-3]["function"]["description"] += (" Außer im Arbeitsordner darfst du auch hier schreiben "
                                                     "(absoluten Pfad angeben): "
                                                     + "; ".join(str(b) for b in self.extra_roots))
        if self.allow_commands:
            s.append(fn("run_command",
                        f"Führt einen Shell-Befehl ({'Windows cmd' if os.name == 'nt' else 'Linux bash'}) im Arbeitsordner aus und gibt die Ausgabe zurück.",
                        {"command": {"type": "string"}}, ["command"]))
        return s

    # ---------- Ausführung ----------
    def execute(self, name: str, args: dict) -> str:
        try:
            handler = getattr(self, f"_t_{name}", None)
            if handler is None:
                raise ToolError(f"Unbekanntes Werkzeug: {name}")
            return handler(**args)
        except ToolError as e:
            return f"FEHLER: {e}"
        except TypeError as e:
            import inspect
            params = [p for p in inspect.signature(handler).parameters if p not in ("alias", "self")]
            return f"FEHLER: ungültige Argumente für {name} ({e}). Erlaubt sind: {', '.join(params)}."
        except Exception as e:  # noqa: BLE001
            return f"FEHLER: {type(e).__name__}: {e}"

    def _t_web_search(self, query: str) -> str:
        if not self.allow_internet:
            raise ToolError("Internet ist für dieses Projekt deaktiviert.")
        try:
            hits = web_search(query)
        except WebError as e:
            raise ToolError(str(e)) from e
        if not hits:
            return "Keine Treffer."
        return "\n\n".join(f"{i}. {h['title']}\n   {h['url']}\n   {h['snippet']}"
                           for i, h in enumerate(hits, 1))

    def _t_fetch_url(self, url: str) -> str:
        if not self.allow_internet:
            raise ToolError("Internet ist für dieses Projekt deaktiviert.")
        try:
            return fetch_url(url, min(self.max_chars, 20_000))
        except WebError as e:
            raise ToolError(str(e)) from e

    def _t_list_dir(self, path: str = ".", recursive: bool = False) -> str:
        base = self._resolve(path)
        if not base.is_dir():
            raise ToolError(f"Kein Ordner: {path}")
        entries = []
        it = base.rglob("*") if recursive else base.iterdir()
        for p in it:
            if any(part.startswith(".") or part in ("node_modules", "__pycache__", ".venv")
                   for part in p.relative_to(base).parts):
                continue
            entries.append(self._rel(p) + ("/" if p.is_dir() else f"  ({p.stat().st_size} B)"))
            if len(entries) >= MAX_LIST:
                entries.append("… (gekürzt)")
                break
        return "\n".join(sorted(entries)) or "(leer)"

    def _t_read_file(self, path: str = "", start_line: int | None = None, um_zeile: int | None = None,
                      max_zeilen: int | None = None, **alias) -> str:
        path = path or alias.get("datei") or alias.get("pfad") or ""
        start_line = start_line or alias.get("start_zeile") or alias.get("zeile")
        if not str(path).strip():
            raise ToolError("Parameter path fehlt, z.B. read_file(path='src/Fahrzeug.cs'). "
                            "Erlaubt: path, um_zeile, start_line, max_zeilen.")
        p = self._resolve(path)
        # Blätter-Bremse: dieselbe Datei zum 3. Mal stückweise weiterlesen -> stoppen und Suchen/Zählen vorschlagen
        key = str(p).lower()
        if start_line and not um_zeile:
            streak = self._page_streak.get(key, 0) + 1
            self._page_streak[key] = streak
            if streak >= 3:   # bleibt gesperrt, bis gezielt (um_zeile) oder neu von vorn gelesen wird
                return (f"NICHT AUSGEFÜHRT: Du blätterst '{path}' Stück für Stück durch – so drehst du dich im Kreis "
                        "und füllst nur den Speicher. Stattdessen:\n"
                        f"- Etwas FINDEN: search_files(dateiname='{Path(path).name}', suchtext='…') liefert die Zeile, "
                        "dann read_file(um_zeile=<Zeile>).\n"
                        f"- ZÄHLEN (wie viele Zeilen enthalten X?): search_files(dateiname='{Path(path).name}', "
                        "suchtext='X') – die Kopfzeile nennt die exakte Anzahl.\n"
                        "- Summen/Rechnungen über sehr viele Zeilen kannst du nicht zuverlässig von Hand: sag das "
                        "dem Nutzer ehrlich und nenne, was du stattdessen sicher sagen kannst.")
        else:
            self._page_streak[key] = 0
        if not p.is_file():
            hint = ""
            if self.root is not None:
                name = Path(path).name.lower()
                same = [self._rel(f) for f in self.root.rglob("*") if f.is_file() and f.name.lower() == name][:5]
                if same:
                    hint = " Gleichnamige Datei gefunden: " + ", ".join(same) + " – benutze diesen Pfad."
            raise ToolError(f"Datei nicht gefunden: {path}.{hint}")
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        limit_lines = max(1, min(int(max_zeilen or READ_CHUNK_LINES), 2000))
        limit_chars = min(self.max_chars, READ_CHUNK_CHARS)
        note = ""
        if um_zeile:
            um = max(1, min(int(um_zeile), total or 1))
            start = max(1, um - AROUND)
            limit_lines = AROUND * 2 + 1
        else:
            start = max(1, int(start_line or 1))
            if total > BIG_FILE_LINES and not start_line:
                limit_lines = 100   # Riesendatei von vorn: nur Vorschau
                note = (f"[HINWEIS: Die Datei hat {total} Zeilen. Nicht von vorn durchblättern! Suche zuerst mit "
                        f"search_files(suchtext='…', dateiname='{p.name}') nach der Stelle und lies dann mit "
                        f"read_file(path='{path}', um_zeile=<Zeile>).]")
        if start > total:
            return f"(Datei hat nur {total} Zeilen.)"
        out, used, end = [], 0, start - 1
        for i in range(start - 1, total):
            line = f"{i + 1}: {lines[i]}"
            if (used + len(line) > limit_chars or len(out) >= limit_lines) and out:
                break
            out.append(line)
            used += len(line) + 1
            end = i + 1
        header = f"[{self._rel(p)} – Zeilen {start}–{end} von {total}]"
        body = "\n".join(out)
        parts = [header, body]
        if end < total and not um_zeile:
            parts.append(f"[NICHT VOLLSTÄNDIG: noch {total - end} Zeilen. Weiterlesen mit "
                         f"read_file(path='{path}', start_line={end + 1}) – oder gezielt suchen. Nicht raten!]")
        if note:
            parts.append(note)
        return "\n".join(parts)

    def _iter_files(self, base: Path):
        for f in base.rglob("*"):
            if f.is_file() and not any(part.startswith(".") or part in SKIP_PARTS
                                       for part in f.relative_to(self.root).parts):
                yield f

    def _search(self, base: Path, pattern: str, text: str, limit_s: float = 25.0,
                exclude: str = "") -> tuple[list[str], int, bool]:
        """Gibt (angezeigte Trefferzeilen, Anzahl Dateien mit Treffer, gekürzt?) zurück.
        self._last_total enthält danach die EXAKTE Gesamtzahl der Treffer (auch über MAX_HITS hinaus)."""
        hits: list[str] = []
        files_with_hits = 0
        total = 0
        t0 = time.time()
        pat = pattern.lower()
        needle = text.lower()
        for f in self._iter_files(base):
            if not fnmatch.fnmatch(f.name.lower(), pat) or (exclude and f.name.lower() == exclude):
                continue
            if not text:
                total += 1
                files_with_hits += 1
                if len(hits) < MAX_HITS:
                    hits.append(self._rel(f))
            else:
                try:
                    if f.stat().st_size > 30_000_000:
                        continue
                    content = f.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if needle not in content.lower():
                    continue
                files_with_hits += 1
                for i, line in enumerate(content.splitlines(), 1):
                    if needle in line.lower():
                        total += 1
                        if len(hits) < MAX_HITS:
                            hits.append(f"{self._rel(f)}:{i}: {line.strip()[:200]}")
            if time.time() - t0 > limit_s:   # Notbremse bei riesigen Ordnern
                self._last_total, self._total_exact = total, False
                return hits, files_with_hits, True
        self._last_total, self._total_exact = total, True
        return hits, files_with_hits, total > len(hits)

    def _where_else(self, text: str, exclude: str, limit_s: float = 1.5) -> dict[str, list]:
        """Pro anderer Datei: [erste Fundstelle, Anzahl]. Abbruch nach limit_s Sekunden (dann leer)."""
        needle = text.lower()
        out: dict[str, list] = {}
        t0 = time.time()
        for f in self._iter_files(self.root):
            if time.time() - t0 > limit_s:
                return {}
            if f.name.lower() == exclude:
                continue
            try:
                if f.stat().st_size > 30_000_000:
                    continue
                content = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if needle not in content.lower():
                continue
            for i, line in enumerate(content.splitlines(), 1):
                if needle in line.lower():
                    rel = self._rel(f)
                    if rel not in out:
                        out[rel] = [f"{rel}:{i}: {line.strip()[:160]}", 0]
                    out[rel][1] += 1
        return out

    def _t_search_files(self, dateiname: str = "", suchtext: str = "", ordner: str = "", **alias) -> str:
        pattern = (dateiname or alias.get("pattern") or alias.get("name") or "*").strip().strip('"\'') or "*"
        text = (suchtext or alias.get("text") or alias.get("query") or "").strip()
        folder = (ordner or alias.get("folder") or alias.get("path") or "").strip()
        notes: list[str] = []
        # Pfadteil im Dateinamen -> als Ordner deuten (z.B. "Base/Code/*" oder "src\\Fahrzeug.cs")
        norm = pattern.replace("\\", "/")
        if "/" in norm:
            head, _, tail = norm.rpartition("/")
            folder = "/".join(x for x in (folder, head.strip("/*")) if x)
            pattern = tail or "*"
            notes.append(f"Pfadteil aus dateiname als ordner='{folder}' verwendet.")
        base = self._resolve(folder or ".")
        if not base.is_dir():
            raise ToolError(f"Ordner nicht gefunden: {folder}. Mit list_dir(path='.') die Ordner ansehen.")
        tried = [pattern]
        hits, nfiles, cut = self._search(base, pattern, text)
        # Name ohne Platzhalter und ohne Endung -> auch "Name*" versuchen (z.B. "Fahrzeug" -> Fahrzeug.cs)
        if not hits and "*" not in pattern and "?" not in pattern and "." not in pattern:
            tried.append(pattern + "*")
            hits, nfiles, cut = self._search(base, pattern + "*", text)
            if hits:
                notes.append(f"Keine Datei heißt genau '{pattern}' – habe '{pattern}*' gesucht.")
        # "Klasse.Unterteil" (z.B. Fahrzeug.Motor) -> Datei der äußeren Klasse suchen
        if not hits and "*" not in pattern and "." in pattern:
            first = pattern.split(".")[0]
            ext = pattern.rsplit(".", 1)[1]
            if first and (len(ext) > 4 or ext[:1].isupper()):
                tried.append(first + ".*")
                hits, nfiles, cut = self._search(base, first + ".*", text)
                if hits:
                    notes.append(f"'{pattern}' ist wohl kein Dateiname – habe nach der Datei '{first}.*' gesucht. "
                                 f"Lies sie und suche darin nach '{pattern.split('.', 1)[1]}'.")
        # suchtext wie "Fahrzeug.Motor" (Klasse.Unterteil) kommt so im Code nie vor ->
        # in Dateien der äußeren Klasse nach dem inneren Namen suchen
        if not hits and text and "." in text and " " not in text:
            outer, _, inner = text.rpartition(".")
            outer = outer.split(".")[-1]
            if outer and inner and outer.replace("_", "").isalnum() and inner.replace("_", "").isalnum():
                hits, nfiles, cut = self._search(base, f"{outer}.*", inner)
                if not hits:
                    hits, nfiles, cut = self._search(base, "*", inner)
                if hits:
                    notes.append(f"'{text}' steht so nicht im Text (Code schreibt das verschachtelt). Habe in "
                                 f"Dateien '{outer}.*' nach '{inner}' gesucht – lies die Fundstelle mit um_zeile.")
        # Begriff ohne Treffer als Dateiname und ohne suchtext -> als Inhaltssuche versuchen
        if not hits and not text and "*" not in pattern and "?" not in pattern:
            hits, nfiles, cut = self._search(base, "*", pattern)
            if hits:
                notes.append(f"Keine Datei heißt '{pattern}'. Habe stattdessen im INHALT nach '{pattern}' gesucht "
                             "(Suchbegriffe gehören in suchtext).")
        where = f" in '{folder}'" if folder else ""
        if not hits and text and "*" not in pattern and "?" not in pattern:
            # nur in einer bestimmten Datei gesucht -> zusätzlich überall nachsehen
            wide, wfiles, wcut = self._search(self._resolve("."), "*", text)
            if wide:
                total_w = getattr(self, "_last_total", len(wide))
                return "\n".join(
                    [f"In '{pattern}' steht '{text}' nicht – aber in {wfiles} anderen Datei(en) "
                     f"({total_w} Treffer):"] + wide[:40]
                    + (["… (weitere Treffer – eingrenzen mit dateiname/ordner)"] if len(wide) > 40 else []))
        if not hits:
            what = f"Dateiname '{pattern}'" + (f" mit Text '{text}'" if text else "")
            return (f"Keine Treffer für {what}{where} (versucht: {', '.join(tried)}).\n"
                    "Hinweis: dateiname ist nur der Name mit Endung (z.B. 'Fahrzeug.cs', '*.cs', 'Fahrzeug*') – "
                    "kein Pfad und kein Suchbegriff. Suchbegriffe gehören in suchtext, Ordner in ordner. "
                    "Versuche z.B. einen kürzeren suchtext, dateiname='*' oder list_dir, um die Ordner zu sehen."
                    + (f"\nDein suchtext '{text}' ist eine ganze Wortgruppe – die steht selten wörtlich so da. "
                       "Suche nach EINEM Stichwort (z.B. dem wichtigsten Nomen)." if " " in text.strip() else ""))
        kind = "Treffer" if text or any(":" in h for h in hits[:1]) else "Dateien"
        total = getattr(self, "_last_total", len(hits))
        exact = getattr(self, "_total_exact", True)
        n_txt = f"{total:,}".replace(",", ".") + ("" if exact else "+")
        shown = f" (die ersten {len(hits)} angezeigt)" if total > len(hits) else ""
        head = (f"{n_txt} Treffer in {nfiles} Datei{'en' if nfiles != 1 else ''}{where}{shown}"
                if kind == "Treffer" else f"{n_txt} Datei{'en' if total != 1 else ''}{where}{shown}")
        if text and exact and total > 20:
            head += (f"\n(Die Zahl {n_txt} ist EXAKT gezählt: so viele Zeilen enthalten '{text}'. "
                     "Zum Zählen nicht die Datei durchblättern – diese Zahl benutzen.)")
        out = [head] + [f"Hinweis: {n}" for n in notes] + hits
        if cut:
            out.append(f"… (nur {len(hits)} angezeigt). Zum Ansehen eingrenzen: genauerer suchtext, "
                       "dateiname (z.B. '*.cs') oder ordner.")
        elif kind == "Treffer":
            out.append("Tipp: Mit read_file(path=…, um_zeile=<Zeile>) die Umgebung einer Fundstelle lesen.")
        # Nur in EINER bestimmten Datei gesucht? Kurz prüfen, ob der Begriff auch anderswo steht –
        # sonst übersieht der Agent leicht die eigentliche Fundstelle (z.B. Name im Protokoll statt in der Satzung).
        if text and hits and "*" not in pattern and "?" not in pattern:
            per_file = self._where_else(text, pattern.lower())
            if per_file:
                n_else = sum(c for _f, c in per_file.values())
                out.append(f"Außerdem steht '{text}' noch in {len(per_file)} weiteren Datei(en) ({n_else} Treffer) – "
                           "dort steht vielleicht das, was dir noch fehlt:")
                # pro Datei nur die erste Fundstelle; seltene (aussagekräftige) Dateien zuerst – sonst verdeckt
                # eine Datei mit vielen Treffern (z.B. ein Kassenbuch) die eine wichtige Fundstelle woanders
                for first, cnt in sorted(per_file.values(), key=lambda x: x[1])[:8]:
                    out.append(f"  {first}" + (f"   (+{cnt - 1} weitere in dieser Datei)" if cnt > 1 else ""))
                if len(per_file) > 8:
                    out.append(f"  … alle sehen: search_files(suchtext='{text}')")
        return "\n".join(out)

    def _t_write_file(self, path: str, content: str) -> str:
        if not self.allow_write:
            raise ToolError("Schreiben ist für dieses Projekt deaktiviert.")
        self._guard_knowledge(path)
        p = self._resolve(path)
        existed = p.exists()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        except OSError as e:
            raise ToolError(f"Konnte {self._rel(p)} nicht schreiben ({e}). Es wurde NICHTS gespeichert.")
        # Nachweis: wirklich auf der Platte?
        try:
            back = p.read_text(encoding="utf-8")
        except OSError:
            back = None
        if back != content:
            raise ToolError(f"Nachprüfung fehlgeschlagen: {self._rel(p)} hat nach dem Schreiben nicht den "
                            "erwarteten Inhalt. Behaupte NICHT, dass gespeichert wurde.")
        lines = content.count("\n") + (0 if content.endswith("\n") or not content else 1)
        from .checks import check_file
        problem = check_file(p, content)
        if problem:
            return (f"OK: {self._rel(p)} {'überschrieben' if existed else 'neu erstellt'} ({lines} Zeilen) – "
                    f"ABER ⚠ FORMATFEHLER, die Datei ist so ungültig:\n{problem}\n"
                    "Korrigiere die Datei JETZT (write_file mit dem vollständigen, berichtigten Inhalt).")
        return (f"OK: {self._rel(p)} {'überschrieben' if existed else 'neu erstellt'} – geprüft: Datei existiert, "
                f"{len(content)} Zeichen, {lines} Zeilen, Format gültig. Nicht noch einmal schreiben.")

    def _t_make_dir(self, path: str) -> str:
        if not self.allow_write:
            raise ToolError("Schreiben ist für dieses Projekt deaktiviert.")
        self._guard_knowledge(path)
        p = self._resolve(path)
        existed = p.is_dir()
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ToolError(f"Konnte Ordner {self._rel(p)} nicht erstellen ({e}). Es wurde NICHTS erstellt.")
        if not p.is_dir():
            raise ToolError(f"Nachprüfung fehlgeschlagen: Ordner {self._rel(p)} existiert nicht.")
        if existed:
            return f"OK: Ordner {self._rel(p)} gab es schon – geprüft: existiert. Nicht noch einmal anlegen."
        return f"OK: Ordner {self._rel(p)} neu erstellt – geprüft: existiert. Nicht noch einmal anlegen."

    def trash_dir(self, p: Path) -> Path:
        """Papierkorb des Bereichs, in dem p liegt (Arbeitsordner oder zusätzlicher Ordner)."""
        for base in [self.root] + self.extra_roots:
            if base in p.parents:
                return base / ".papierkorb"
        raise ToolError("Den Arbeitsordner selbst kann man nicht löschen.")

    def _t_delete_file(self, path: str) -> str:
        if not self.allow_write:
            raise ToolError("Löschen ist für dieses Projekt deaktiviert.")
        self._guard_knowledge(path)
        p = self._resolve(path)
        if not p.exists():
            raise ToolError(f"{self._rel(p)} gibt es nicht (nichts gelöscht). Prüfe den Pfad mit list_dir.")
        trash = self.trash_dir(p)
        if trash == p or trash in p.parents:
            raise ToolError("Das liegt schon im Papierkorb.")
        dest = trash / time.strftime("%Y-%m-%d_%H%M%S") / p.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            import shutil
            shutil.move(str(p), str(dest))
        except OSError as e:
            raise ToolError(f"Konnte {self._rel(p)} nicht löschen ({e}). Es wurde NICHTS gelöscht.")
        if p.exists():
            raise ToolError(f"Nachprüfung fehlgeschlagen: {self._rel(p)} existiert immer noch.")
        return (f"OK: {self._rel(p)} gelöscht – geprüft: existiert nicht mehr. "
                f"Wiederherstellbar aus {self._rel(dest)}.")

    def _t_run_command(self, command: str) -> str:
        if not self.allow_commands:
            raise ToolError("Befehle sind für dieses Projekt deaktiviert.")
        cmd = command.strip()
        # PowerShell-Skripte scheitern sonst an der Ausführungsrichtlinie (ExecutionPolicy)
        low = cmd.lower()
        if low.endswith(".ps1") and not low.startswith(("powershell", "pwsh")) and " " not in cmd.strip('"'):
            cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -File {cmd}'
        elif low.startswith(("powershell ", "powershell.exe ")) and "executionpolicy" not in low:
            first, rest = cmd.split(" ", 1)
            cmd = f"{first} -NoProfile -ExecutionPolicy Bypass {rest}"
        command = cmd
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            # stdin=DEVNULL: Befehle, die auf eine Eingabe warten (pause, set /p), hängen nicht
            r = subprocess.run(command, shell=True, cwd=self.root, capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=COMMAND_TIMEOUT, creationflags=flags, env=os.environ.copy(),
                               executable=None if os.name == "nt" else shutil.which("bash"))
        except subprocess.TimeoutExpired:
            raise ToolError(f"Befehl nach {COMMAND_TIMEOUT} s abgebrochen (zu lang oder wartet auf eine Eingabe). "
                            "Ob er etwas bewirkt hat, ist UNKLAR – nachprüfen, nicht als erledigt melden.")
        out = _decode(r.stdout) + _decode(r.stderr)
        if not out.strip():
            # Kleine Modelle deuten „OK“ ohne Text gern als „alles vorhanden“ – leere Ausgabe ausdrücklich benennen
            out = ("(LEERE AUSGABE: Der Befehl hat nichts ausgegeben. Bei Abfragen/Listen wie --list-sdks, "
                   "tasklist /fi, dir heißt das: NICHTS gefunden bzw. nichts vorhanden.)")
        if len(out) > self.max_chars:
            out = out[:self.max_chars] + "\n… (gekürzt)"
        first_prog = re.split(r"[\s.]", cmd.strip('"').split("\\")[-1].lower(), maxsplit=1)[0]
        # bei „a | findstr x“ entscheidet der letzte Filter über den Exit-Code
        last = re.split(r"(?<!\|)\|(?!\|)", cmd)[-1].strip().strip('"').lower()
        last_prog = re.split(r"[\s.]", last, maxsplit=1)[0]
        prog = last_prog if last_prog in ("findstr", "find", "grep", "rg") else first_prog
        rc = r.returncode
        if prog == "robocopy" and rc < 8:
            # robocopy: 0 = nichts zu tun, 1-7 = kopiert/Unterschiede – alles Erfolg
            return f"OK (robocopy Exit-Code {rc} = Erfolg; erst ab 8 ist es ein Fehler)\n{out}"
        suche = ("findstr", "find", "where") if os.name == "nt" else ("grep", "rg", "which", "pgrep")
        if prog in suche and rc == 1 and not out.strip().upper().startswith(("FINDSTR:", "FIND:")):
            return (f"KEINE TREFFER (Exit-Code 1) – das ist kein Fehler, {prog} hat nur nichts gefunden.\n{out}")
        if rc != 0:
            return (f"FEHLER: Befehl fehlgeschlagen (Exit-Code {rc}). Melde das NICHT als erledigt.\n"
                    f"Befehl: {command}\n{out}")
        return f"OK (Exit-Code 0)\n{out}"


def _decode(data: bytes | None) -> str:
    """cmd-Ausgaben: erst UTF-8 (z.B. nach chcp 65001, Python), sonst die OEM-Codepage (meist 850 – Umlaute)."""
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        import ctypes
        cp = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    except Exception:  # noqa: BLE001
        cp = "cp850"
    return data.decode(cp, "replace")


def parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(raw or "{}")
        return val if isinstance(val, dict) else {}
    except json.JSONDecodeError:
        return {}
