"""Wissensablage (Gedächtnis) als .md-Dateien mit zweistufigem Wegweiser.

    %APPDATA%/LokalerAgent/wissen/INDEX.md      Haupt-Index: allgemeines Wissen + alle Projekte
    %APPDATA%/LokalerAgent/wissen/*.md          allgemeines Wissen (gilt überall)
    <Projektordner>/wissen/INDEX.md          Wegweiser des Projekts: „Wenn du X suchst → Kat/datei.md“
    <Projektordner>/wissen/*.md              Themen-Dateien

Die INDEX.md-Dateien werden automatisch aus den Dateien erzeugt (Titel/Beschreibung im Kopf jeder Datei).
Selbstpflege: Indizes werden bei jeder Änderung neu gebaut; health() erkennt zu große, doppelte,
veraltete und ungenutzte Dateien – die KI kann sie dann gezielt aufräumen.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .storage import Category, data_dir

INDEX = "INDEX.md"
STATS = ".stats.json"
CHARS_PER_TOKEN = 3.0
FILE_MAX_TOKENS = 2000      # größer -> kürzen/aufteilen
INDEX_MAX_TOKENS = 1000     # Wegweiser muss klein bleiben (wird immer mitgeschickt)
STALE_DAYS = 180            # Stand älter -> evtl. veraltet
UNUSED_DAYS = 60            # nie gelesen und älter -> evtl. überflüssig
DESC_MAX = 110              # Zeichen pro Wegweiser-Zeile
GLOBAL = "global"


class KnowledgeError(Exception):
    pass


def today() -> str:
    return dt.date.today().isoformat()


def tokens(text: str) -> int:
    return int(len(text or "") / CHARS_PER_TOKEN)


def slug(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "-", (name or "").strip())
    return re.sub(r"\s+", " ", s) or "Projekt"


def file_slug(title: str) -> str:
    s = (title or "notiz").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:60] or "notiz") + ".md"


# ---------------------------------------------------------------- Orte
def global_dir() -> Path:
    p = data_dir() / "wissen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def category_dir(cat: Category, create: bool = True) -> Path:
    if cat.folder:
        p = Path(cat.folder) / "wissen"
    else:
        p = data_dir() / "kategorien" / cat.id / "wissen"
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- Dateien
@dataclass
class Entry:
    path: Path
    address: str                 # z.B. "Rechnungen/preise-2026.md" oder "global/ich.md"
    title: str
    description: str
    stand: str
    source: str
    body: str
    tokens: int
    reads: int = 0
    last_read: str = ""
    meta: dict = field(default_factory=dict)


def parse(text: str) -> tuple[dict, str]:
    meta: dict = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            text = text[end + 4:].lstrip("\n")
    return meta, text


def render(meta: dict, body: str) -> str:
    head = "\n".join(f"{k}: {v}" for k, v in meta.items() if v)
    return f"---\n{head}\n---\n\n{body.strip()}\n"


def _stats(d: Path) -> dict:
    try:
        return json.loads((d / STATS).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_stats(d: Path, stats: dict) -> None:
    try:
        (d / STATS).write_text(json.dumps(stats, indent=1), encoding="utf-8")
    except OSError:
        pass


def entries(d: Path, prefix: str) -> list[Entry]:
    out = []
    if not d.is_dir():
        return out
    stats = _stats(d)
    for p in sorted(d.glob("*.md")):
        if p.name == INDEX:
            continue
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta, body = parse(raw)
        first = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
        st = stats.get(p.name, {})
        out.append(Entry(
            path=p, address=f"{prefix}/{p.name}",
            title=meta.get("titel") or p.stem.replace("-", " ").capitalize(),
            description=meta.get("beschreibung") or first[:DESC_MAX],
            stand=meta.get("stand") or dt.date.fromtimestamp(p.stat().st_mtime).isoformat(),
            source=meta.get("quelle", ""), body=body, tokens=tokens(raw),
            reads=int(st.get("reads", 0)), last_read=st.get("last_read", ""), meta=meta))
    return out


# ---------------------------------------------------------------- Wissensbasis
class KnowledgeBase:
    def __init__(self, categories: list[Category]) -> None:
        self.categories = categories

    # ---------- Adressen ----------
    def dirs(self) -> list[tuple[str, Path, Category | None]]:
        out: list[tuple[str, Path, Category | None]] = [(GLOBAL, global_dir(), None)]
        for c in self.categories:
            out.append((slug(c.name), category_dir(c, create=False), c))
        return out

    def resolve(self, address: str) -> tuple[Path, str]:
        a = (address or "").strip().replace("\\", "/").lstrip("/")
        if "/" not in a:
            raise KnowledgeError("Adresse bitte als 'Projekt/datei.md' oder 'global/datei.md' angeben.")
        prefix, name = a.split("/", 1)
        name = Path(name).name  # keine Unterordner / kein ../
        for pre, d, _c in self.dirs():
            if pre.lower() == prefix.lower():
                return d / name, f"{pre}/{name}"
        raise KnowledgeError(f"Unbekannter Bereich '{prefix}'. Bekannt: "
                             + ", ".join(pre for pre, _d, _c in self.dirs()))

    # ---------- Indizes ----------
    def category_index_text(self, cat: Category) -> str:
        d = category_dir(cat, create=False)
        items = entries(d, slug(cat.name))
        lines = [f"# Wissen: {cat.name}",
                 "<!-- Automatisch erzeugt. Titel/Beschreibung bitte in den Dateien selbst ändern. -->",
                 "Wegweiser – wenn du etwas zu einem dieser Themen brauchst, lies die Datei mit wissen_lesen:"]
        if not items:
            lines.append("- (noch kein Wissen abgelegt)")
        for e in sorted(items, key=lambda e: e.title.lower()):
            lines.append(f"- {e.title}: {e.description[:DESC_MAX]} → {e.address} (Stand {e.stand})")
        return "\n".join(lines)

    def global_index_text(self) -> str:
        g = entries(global_dir(), GLOBAL)
        lines = ["# Wissen – Hauptverzeichnis",
                 "<!-- Automatisch erzeugt. -->",
                 "## Allgemein (gilt in allen Projekten)"]
        if not g:
            lines.append("- (noch nichts)")
        for e in sorted(g, key=lambda e: e.title.lower()):
            lines.append(f"- {e.title}: {e.description[:DESC_MAX]} → {e.address}")
        lines.append("## Projekte (Details im jeweiligen Wegweiser)")
        for c in self.categories:
            n = len(entries(category_dir(c, create=False), slug(c.name)))
            desc = (c.description or "").strip() or "ohne Beschreibung"
            lines.append(f"- {c.name}: {desc[:DESC_MAX]} → {slug(c.name)}/{INDEX} "
                         f"({n} {'Thema' if n == 1 else 'Themen'})")
        return "\n".join(lines)

    def rebuild(self) -> None:
        """Alle Wegweiser neu schreiben (schnell, ohne KI). Nur dort, wo es Wissen gibt."""
        (global_dir() / INDEX).write_text(self.global_index_text() + "\n", encoding="utf-8")
        for c in self.categories:
            d = category_dir(c, create=False)
            if d.is_dir():
                (d / INDEX).write_text(self.category_index_text(c) + "\n", encoding="utf-8")

    # ---------- Suchen / Lesen ----------
    def search(self, query: str, limit: int = 8) -> list[dict]:
        terms = [t for t in re.findall(r"\w+", (query or "").lower()) if len(t) >= 3]
        if not terms:
            return []
        hits = []
        for pre, d, _c in self.dirs():
            for e in entries(d, pre):
                body_l = e.body.lower()
                head_l = f"{e.title} {e.description}".lower()
                score = sum(body_l.count(t) for t in terms) + sum(5 for t in terms if t in head_l)
                if score:
                    line = next((ln.strip() for ln in e.body.splitlines()
                                 if any(t in ln.lower() for t in terms)), "")
                    hits.append({"address": e.address, "title": e.title, "stand": e.stand,
                                 "score": score, "line": line[:160]})
        return sorted(hits, key=lambda h: -h["score"])[:limit]

    def read(self, address: str) -> str:
        path, addr = self.resolve(address)
        if path.name == INDEX:
            for pre, _d, c in self.dirs():
                if addr.lower() == f"{pre}/{INDEX}".lower():
                    return self.global_index_text() if c is None else self.category_index_text(c)
        if not path.is_file():
            raise KnowledgeError(f"'{addr}' gibt es nicht. Tipp: wissen_suchen benutzen.")
        meta, body = parse(path.read_text(encoding="utf-8", errors="replace"))
        stats = _stats(path.parent)
        st = stats.setdefault(path.name, {})
        st["reads"] = int(st.get("reads", 0)) + 1
        st["last_read"] = today()
        _save_stats(path.parent, stats)
        return (f"[Wissen: {addr} · Stand {meta.get('stand', '?')}"
                + (f" · Quelle: {meta['quelle']}" if meta.get("quelle") else "") + "]\n" + body)

    # ---------- Schreiben ----------
    def save(self, area_dir: Path, prefix: str, title: str, description: str, content: str,
             mode: str = "ersetzen", file: str = "", source: str = "") -> str:
        name = Path(file).name if file else file_slug(title)
        if not name.endswith(".md"):
            name += ".md"
        if name == INDEX:
            raise KnowledgeError("INDEX.md wird automatisch erzeugt und kann nicht direkt beschrieben werden.")
        area_dir.mkdir(parents=True, exist_ok=True)
        path = area_dir / name
        meta = {"titel": title.strip(), "beschreibung": description.strip()[:DESC_MAX * 2],
                "stand": today(), "quelle": source}
        body = content.strip()
        if mode == "ergänzen" and path.is_file():
            old_meta, old_body = parse(path.read_text(encoding="utf-8", errors="replace"))
            meta = {**old_meta, **{k: v for k, v in meta.items() if v}}
            body = f"{old_body.strip()}\n\n## Nachtrag {today()}\n{body}"
        path.write_text(render(meta, body), encoding="utf-8")
        self.rebuild()
        return f"{prefix}/{name}"

    def delete(self, address: str) -> str:
        path, addr = self.resolve(address)
        if path.name == INDEX or not path.is_file():
            raise KnowledgeError(f"'{addr}' kann nicht gelöscht werden.")
        trash = path.parent / ".papierkorb"
        trash.mkdir(exist_ok=True)
        path.replace(trash / f"{dt.datetime.now():%Y%m%d-%H%M%S}_{path.name}")
        self.rebuild()
        return addr

    # ---------- Prüfung (Selbstpflege, ohne KI) ----------
    def health(self, cat: Category | None) -> list[dict]:
        """Hinweise für ein Projekt (oder global, wenn cat=None)."""
        if cat is None:
            pre, d, title = GLOBAL, global_dir(), "Allgemein"
        else:
            pre, d, title = slug(cat.name), category_dir(cat, create=False), cat.name
        items = entries(d, pre)
        out = []
        today_d = dt.date.today()
        seen: dict[str, str] = {}
        for e in items:
            if e.tokens > FILE_MAX_TOKENS:
                out.append({"file": e.address, "kind": "gross",
                            "text": f"{e.address} ist groß ({e.tokens} Tokens) – kürzen oder aufteilen."})
            try:
                age = (today_d - dt.date.fromisoformat(e.stand)).days
            except ValueError:
                age = 0
            if age > STALE_DAYS:
                out.append({"file": e.address, "kind": "alt",
                            "text": f"{e.address}: Stand {e.stand} – evtl. veraltet, prüfen."})
            if not e.reads and age > UNUSED_DAYS:
                out.append({"file": e.address, "kind": "ungenutzt",
                            "text": f"{e.address} wurde noch nie gelesen – überflüssig oder schlecht beschrieben?"})
            if not e.meta.get("beschreibung"):
                out.append({"file": e.address, "kind": "beschreibung",
                            "text": f"{e.address} hat keine Beschreibung – der Wegweiser ist dadurch ungenau."})
            key = re.sub(r"\W+", "", e.title.lower())
            if key in seen:
                out.append({"file": e.address, "kind": "doppelt",
                            "text": f"{e.address} und {seen[key]} haben fast denselben Titel – zusammenführen?"})
            seen[key] = e.address
        idx_tokens = tokens(self.category_index_text(cat) if cat else self.global_index_text())
        if idx_tokens > INDEX_MAX_TOKENS:
            out.append({"file": f"{pre}/{INDEX}", "kind": "index",
                        "text": f"Wegweiser „{title}“ ist mit {idx_tokens} Tokens zu lang – Themen zusammenfassen."})
        return out


# ---------------------------------------------------------------- Werkzeuge für den Agenten
def _fn(name: str, desc: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props,
                                                            "required": required}}}


SCHEMAS = [
    _fn("wissen_suchen", "Durchsucht die gesamte Wissensablage (alle Projekte + allgemein) nach Begriffen. "
        "Schnell. Nutzen, wenn der Wegweiser nicht eindeutig sagt, wo etwas steht.",
        {"begriffe": {"type": "string", "description": "Suchbegriffe, z.B. 'Rabatt Müller'"}}, ["begriffe"]),
    _fn("wissen_lesen", "Liest eine Wissens-Datei (Adresse aus dem Wegweiser, z.B. 'Rechnungen/preise.md', "
        "'global/ich.md' oder 'Webseite/INDEX.md' für den Wegweiser eines anderen Projekts).",
        {"adresse": {"type": "string"}}, ["adresse"]),
    _fn("wissen_speichern", "Legt dauerhaft nützliches Wissen ab (Fakten, Entscheidungen, Stände, Fundorte). "
        "Ein Thema pro Datei, knapp und präzise, nichts erfinden. Der Nutzer bestätigt das Speichern.",
        {"titel": {"type": "string", "description": "Kurzer Titel, z.B. 'Preise 2026'"},
         "beschreibung": {"type": "string", "description": "Für den Wegweiser: WANN braucht man diese Datei? "
                                                           "z.B. 'Wenn du Preise oder Rabatte je Kunde suchst'"},
         "inhalt": {"type": "string", "description": "Der Inhalt in Markdown (Stichpunkte bevorzugt)."},
         "bereich": {"type": "string", "enum": ["kategorie", "global"],
                     "description": "'kategorie' (Standard) oder 'global' (gilt überall)."},
         "modus": {"type": "string", "enum": ["ersetzen", "ergänzen"],
                   "description": "'ersetzen' (Standard) oder an bestehende Datei 'ergänzen'."},
         "datei": {"type": "string", "description": "Optional: bestehender Dateiname, z.B. 'preise-2026.md'."}},
        ["titel", "beschreibung", "inhalt"]),
    _fn("wissen_loeschen", "Löscht eine überflüssige/veraltete Wissens-Datei (landet im Papierkorb). "
        "Der Nutzer bestätigt das Löschen.",
        {"adresse": {"type": "string"}, "grund": {"type": "string"}}, ["adresse", "grund"]),
]
NAMES = {s["function"]["name"] for s in SCHEMAS}
NEEDS_CONFIRM = {"wissen_speichern", "wissen_loeschen"}


def system_text(kb: KnowledgeBase, cat: Category) -> str:
    """Wird in den System-Prompt eingefügt: Regeln + Haupt-Index + Wegweiser des Projekts."""
    return ("WISSENSABLAGE (dein Gedächtnis): Es gibt Wegweiser auf Wissens-Dateien. Bevor du zu einem Thema "
            "arbeitest, das dort steht, lies die passende Datei mit wissen_lesen. Weißt du nicht, wo etwas steht: "
            "wissen_suchen. Wissen hat einen Stand – widerspricht es echten Dateien, gelten die Dateien; melde den "
            "Widerspruch. Erfährst du dauerhaft wichtige Fakten/Entscheidungen, biete an, sie mit wissen_speichern "
            "abzulegen. Wissens-Dateien änderst du NUR mit wissen_speichern/wissen_loeschen (nie mit write_file). "
            "Keine Passwörter oder Geheimnisse speichern.\n\n"
            + kb.global_index_text() + "\n\n" + kb.category_index_text(cat))


def describe(name: str, args: dict) -> str:
    if name == "wissen_suchen":
        return f"📚 Wissen durchsuchen: {args.get('begriffe', '')}"
    if name == "wissen_lesen":
        return f"📚 Wissen lesen: {args.get('adresse', '')}"
    if name == "wissen_speichern":
        return f"📚 Wissen speichern: {args.get('titel', '')}"
    if name == "wissen_loeschen":
        return f"📚 Wissen löschen: {args.get('adresse', '')}"
    return name


def confirm_text(name: str, args: dict, cat: Category) -> str:
    if name == "wissen_speichern":
        area = "allgemeines Wissen (gilt überall)" if args.get("bereich") == "global" else f"Projekt „{cat.name}“"
        content = str(args.get("inhalt", ""))
        preview = content if len(content) < 700 else content[:700] + " …"
        return (f"Darf ich das ins **Wissen** übernehmen?\n\n**{args.get('titel', '')}** → {area}"
                f" ({args.get('modus', 'ersetzen')})\n\n*Wegweiser:* {args.get('beschreibung', '')}\n\n---\n{preview}")
    return (f"Darf ich die Wissens-Datei **{args.get('adresse', '')}** löschen?\n\n"
            f"Grund: {args.get('grund', '')}\n\n(Sie kommt in den Papierkorb-Ordner und ist wiederherstellbar.)")


def execute(kb: KnowledgeBase, cat: Category, name: str, args: dict, source: str = "") -> str:
    try:
        if name == "wissen_suchen":
            hits = kb.search(str(args.get("begriffe", "")))
            if not hits:
                return "Keine Treffer in der Wissensablage."
            return "\n".join(f"- {h['address']} ({h['title']}, Stand {h['stand']}): {h['line']}" for h in hits)
        if name == "wissen_lesen":
            return kb.read(str(args.get("adresse", "")))
        if name == "wissen_speichern":
            if args.get("bereich") == "global":
                d, pre = global_dir(), GLOBAL
            else:
                d, pre = category_dir(cat), slug(cat.name)
            addr = kb.save(d, pre, str(args.get("titel", "")), str(args.get("beschreibung", "")),
                           str(args.get("inhalt", "")), str(args.get("modus") or "ersetzen"),
                           str(args.get("datei") or ""), source)
            return f"OK: gespeichert als {addr}. Wegweiser aktualisiert."
        if name == "wissen_loeschen":
            return f"OK: {kb.delete(str(args.get('adresse', '')))} gelöscht (Papierkorb). Wegweiser aktualisiert."
    except KnowledgeError as e:
        return f"FEHLER: {e}"
    except OSError as e:
        return f"FEHLER: {e}"
    return f"FEHLER: unbekanntes Wissens-Werkzeug {name}"


# ---------------------------------------------------------------- vorgefertigte Aufträge
HANDOVER_PROMPT = (
    "📝 Bitte sichere das Wissen aus diesem Chat für die Wissensablage, damit ein neuer Agent ohne Vorwissen "
    "hier gezielt weiterarbeiten kann. Speichere mit wissen_speichern – eine Datei pro Thema "
    "(bestehende passende Dateien lieber ergänzen als doppeln). Inhalt knapp in Stichpunkten:\n"
    "- Ziel/Aufgabe\n- wichtige Fakten und Daten MIT Fundort (Datei, Pfad, URL)\n"
    "- getroffene Entscheidungen + kurze Begründung\n- aktueller Stand\n- offene Punkte / nächste Schritte\n"
    "Nichts erfinden – nur was im Chat belegt ist. Beschreibung im Stil „Wenn du … suchst“.")


def cleanup_prompt(report: list[dict]) -> str:
    lines = "\n".join(f"- {r['text']}" for r in report) or "- (keine automatischen Hinweise – allgemeine Durchsicht)"
    return ("🧹 Pflege-Auftrag für die Wissensablage dieses Projekts. Prüfbericht:\n" + lines + "\n\n"
            "Wichtig: Ändere Wissens-Dateien AUSSCHLIESSLICH mit wissen_speichern (modus='ersetzen', "
            "datei='<dateiname>.md', mit titel und beschreibung) bzw. wissen_loeschen – nie mit write_file.\n"
            "Vorgehen: Lies die betroffenen Dateien mit wissen_lesen. Zu große Dateien aufs Wesentliche kürzen oder "
            "in Themen aufteilen. Doppelte zusammenführen (eine ergänzen, die andere löschen). Veraltetes prüfen "
            "(ggf. echte Dateien lesen) und korrigieren oder löschen. Beschreibungen so formulieren, dass klar ist, "
            "WANN man die Datei braucht. Ziel: so wenig Text wie möglich, so genau wie nötig. "
            "Fasse am Ende kurz zusammen, was du geändert hast.")
