"""Skills: wiederverwendbare Arbeitsanleitungen als .md-Dateien.

    <Programmordner>/skills/<name>.md
        ---
        name: recherche
        beschreibung: Wenn etwas im Internet recherchiert und mit Quellen belegt werden soll
        aktiv: ja
        ---
        Schritt-für-Schritt-Anleitung …

Nur die Liste (Name + „wann benutzen“) steht im Kontext. Die Anleitung lädt der Agent mit skill_laden,
wenn eine Aufgabe passt – oder sofort, wenn die Nachricht mit /name beginnt.
"""
from __future__ import annotations

import datetime as dt
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .knowledge import parse, render
from .paths import skills_dir as _skills_dir

DESC_MAX = 160


@dataclass
class Skill:
    name: str
    description: str
    active: bool
    body: str
    path: Path

    @property
    def tokens(self) -> int:
        return int(len(self.body) / 3)


def skills_dir() -> Path:
    return _skills_dir()


def clean_name(name: str) -> str:
    s = (name or "").strip().lower().lstrip("/")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]


PROJECT_SKILL_DIRS = ("SKILLS", ".skills")   # im Projektordner: <dir>/<name>/SKILL.md (Claude-Format)
MAX_PROJECT_SKILLS = 200


def _project_skill_files(folder: str) -> list[Path]:
    """SKILL.md-Dateien eines Projekts. Ordner ohne SKILL.md, aber mit genau einer skill*.md, zählen auch."""
    found: list[Path] = []
    seen: set[str] = set()
    for sub in PROJECT_SKILL_DIRS:
        base = Path(folder) / sub
        if not base.is_dir():
            continue
        key = str(base.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        for p in sorted(base.rglob("*.md")):
            if len(found) >= MAX_PROJECT_SKILLS or ".papierkorb" in p.parts:
                continue
            if p.name.upper() == "SKILL.MD":
                found.append(p)
            elif (p.name.lower().startswith("skill") and p.parent != base
                  and not (p.parent / "SKILL.md").exists()
                  and len(list(p.parent.glob("skill*.md"))) == 1):
                found.append(p)
    return found


def _load_project(folder: str) -> list[Skill]:
    out = []
    for p in _project_skill_files(folder):
        try:
            meta, body = parse(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        name = meta.get("name") or p.parent.name
        out.append(Skill(name=name, description=meta.get("beschreibung") or meta.get("description", ""),
                         active=meta.get("aktiv", "ja").lower() not in ("nein", "no", "false", "0"),
                         body=body, path=p))
    return out


def load_all(folder: str | None = None) -> list[Skill]:
    """Alle Skills: globale aus dem Programmordner + (falls folder) die des Projekts.
    Projekt-Skills gewinnen bei gleichem Namen."""
    ensure_starters()
    out = []
    for p in sorted(skills_dir().glob("*.md")):
        try:
            meta, body = parse(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        out.append(Skill(name=meta.get("name") or p.stem,
                         description=meta.get("beschreibung") or meta.get("description", ""),
                         active=meta.get("aktiv", "ja").lower() not in ("nein", "no", "false", "0"),
                         body=body, path=p))
    if folder:
        try:
            proj = _load_project(folder)
        except OSError:
            proj = []
        names = {clean_name(s.name) for s in proj}
        out = [s for s in out if clean_name(s.name) not in names] + proj
    return out


def get(name: str, folder: str | None = None) -> Skill | None:
    n = clean_name(name)
    return next((s for s in load_all(folder) if clean_name(s.name) == n), None)


def extra_files_text(sk: Skill, folder: str | None) -> str:
    """Zusatzdateien (references/, scripts/, templates/ …) eines Ordner-Skills als Liste für den Agenten."""
    d = sk.path.parent
    if d == skills_dir():
        return ""
    files = [f for f in sorted(d.rglob("*")) if f.is_file() and f != sk.path][:40]
    if not files:
        return ""

    def rel(f: Path) -> str:
        try:
            return str(f.relative_to(folder)) if folder else str(f)
        except ValueError:
            return str(f)
    return ("\n\nZusatzdateien dieses Skills (bei Bedarf mit read_file lesen, Skripte mit run_command "
            "ausführen):\n" + "\n".join(f"- {rel(f)}" for f in files))


def save(name: str, description: str, body: str, active: bool = True, old_path: Path | None = None) -> Skill:
    n = clean_name(name)
    if not n:
        raise ValueError("Der Skill braucht einen Namen.")
    path = skills_dir() / f"{n}.md"
    if old_path and old_path != path and old_path.exists():
        old_path.unlink()
    meta = {"name": n, "beschreibung": description.strip()[:DESC_MAX * 2],
            "aktiv": "ja" if active else "nein", "stand": dt.date.today().isoformat()}
    path.write_text(render(meta, body), encoding="utf-8")
    return Skill(n, description, active, body.strip(), path)


def set_active(skill: Skill, active: bool) -> None:
    save(skill.name, skill.description, skill.body, active, skill.path)


def delete(skill: Skill) -> None:
    trash = skills_dir() / ".papierkorb"
    trash.mkdir(exist_ok=True)
    skill.path.replace(trash / f"{dt.datetime.now():%Y%m%d-%H%M%S}_{skill.path.name}")


# ---------------------------------------------------------------- für den Agenten
def system_text(active: list[Skill], forced: Skill | None) -> str:
    if not active and not forced:
        return ""
    lines = ["SKILLS (bewährte Arbeitsanleitungen): Passt die Aufgabe zu einem Skill, lade ihn ZUERST mit "
             "skill_laden und befolge ihn genau. Liste (Name: wann benutzen):"]
    for s in active:
        lines.append(f"- {s.name}: {s.description[:DESC_MAX]}")
    text = "\n".join(lines)
    if forced:
        text += (f"\n\nDER NUTZER HAT DEN SKILL „{forced.name}“ AUSDRÜCKLICH GEWÄHLT – befolge diese Anleitung "
                 f"(du musst ihn nicht mehr laden):\n{forced.body}")
    return text


def forced_skill(messages: list[dict], folder: str | None = None) -> Skill | None:
    """Beginnt die letzte Nutzer-Nachricht mit /name, wird dieser Skill direkt aktiviert."""
    last = next((m for m in reversed(messages) if m.get("role") == "user"), None)
    if not last:
        return None
    m = re.match(r"\s*/([\w\-äöüß]+)", last.get("content") or "")
    return get(m.group(1), folder) if m else None


def _fn(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props,
                                                            "required": required}}}


SCHEMAS = [
    _fn("skill_laden", "Lädt die vollständige Anleitung eines Skills aus der Skill-Liste.",
        {"name": {"type": "string", "description": "Name des Skills, z.B. 'recherche'"}}, ["name"]),
    _fn("skill_speichern", "Legt einen neuen Skill an oder aktualisiert ihn (wenn der Nutzer eine Arbeitsweise "
        "wiederverwenden möchte, z.B. 'mach daraus einen Skill'). Der Nutzer bestätigt das Speichern.",
        {"name": {"type": "string", "description": "kurz, klein, mit Bindestrichen, z.B. 'angebot-schreiben'"},
         "beschreibung": {"type": "string", "description": "WANN soll der Skill benutzt werden?"},
         "anleitung": {"type": "string", "description": "Schritt-für-Schritt-Anleitung in Markdown"}},
        ["name", "beschreibung", "anleitung"]),
]
NAMES = {s["function"]["name"] for s in SCHEMAS}


def describe(name: str, args: dict) -> str:
    if name == "skill_laden":
        return f"✨ Skill laden: {args.get('name', '')}"
    return f"✨ Skill speichern: {args.get('name', '')}"


def confirm_text(args: dict) -> str:
    body = str(args.get("anleitung", ""))
    preview = body if len(body) < 700 else body[:700] + " …"
    exists = get(str(args.get("name", ""))) is not None
    return (f"Darf ich den Skill **{clean_name(str(args.get('name', '')))}** "
            f"{'aktualisieren' if exists else 'anlegen'}?\n\n*Wann:* {args.get('beschreibung', '')}\n\n---\n{preview}")


def execute(name: str, args: dict, folder: str | None = None) -> str:
    if name == "skill_laden":
        s = get(str(args.get("name", "")), folder)
        if not s:
            return ("FEHLER: Diesen Skill gibt es nicht. Verfügbare: "
                    + ", ".join(x.name for x in load_all(folder) if x.active))
        return f"[Skill: {s.name}]\n{s.body}" + extra_files_text(s, folder)
    if name == "skill_speichern":
        try:
            s = save(str(args.get("name", "")), str(args.get("beschreibung", "")), str(args.get("anleitung", "")))
        except (ValueError, OSError) as e:
            return f"FEHLER: {e}"
        return f"OK: Skill „{s.name}“ gespeichert. Er ist ab der nächsten Nachricht verfügbar (auch als /{s.name})."
    return f"FEHLER: unbekannt {name}"


# ---------------------------------------------------------------- Start-Skills
STARTERS = {
    "zusammenfassen": ("Wenn ein Text, eine Datei, ein Chat oder eine Webseite zusammengefasst werden soll", """
1. Quelle vollständig lesen (bei „NICHT VOLLSTÄNDIG“ weiterlesen, bis alles gelesen ist).
2. Kernaussage in **einem Satz** an den Anfang.
3. Danach die wichtigsten Punkte als 3–7 Stichpunkte – nur, was wirklich drinsteht.
4. Zahlen, Daten, Namen exakt übernehmen.
5. Am Ende: „Offen/unklar:“ falls etwas fehlt oder widersprüchlich ist.
6. Quelle nennen (Dateiname oder URL)."""),
    "email-schreiben": ("Wenn eine E-Mail, ein Brief oder eine Nachricht formuliert werden soll", """
1. Klären (nur wenn nicht erkennbar – sonst sinnvoll annehmen): Empfänger, Anlass, gewünschtes Ergebnis, Du/Sie.
2. Betreff: kurz und konkret.
3. Aufbau: Anrede → Anlass in 1 Satz → Details/Bitte → konkreter nächster Schritt mit Frist → Gruß.
4. Kurze Sätze, freundlich, keine Floskeln.
5. Fakten (Beträge, Daten, Namen) nur aus Chat/Dateien/Wissen – nichts erfinden, Platzhalter wie [Datum] markieren.
6. Ausgabe als fertiger Text zum Kopieren."""),
    "recherche": ("Wenn etwas im Internet recherchiert und mit Quellen belegt werden soll", """
1. Frage in 2–3 präzise Suchanfragen zerlegen und mit web_search suchen.
2. Die 2–4 vertrauenswürdigsten Treffer mit fetch_url lesen (offizielle Seiten, Fachquellen bevorzugen).
3. Fakten gegenprüfen: Was sagen mehrere Quellen übereinstimmend? Widersprüche benennen.
4. Antwort: zuerst das Ergebnis, dann Details – jede Aussage mit Quelle (URL).
5. Datum/Aktualität der Information angeben, wenn erkennbar.
6. Wenn nichts Belastbares gefunden: das klar sagen statt zu raten."""),
    "code-pruefen": ("Wenn Code auf Fehler geprüft, erklärt oder verbessert werden soll", """
1. Betroffene Dateien vollständig lesen; bei Bedarf verwandte Dateien suchen (search_files).
2. Zuerst verstehen: Was soll der Code tun? (kurz zusammenfassen)
3. Prüfen auf: echte Fehler (Logik, Grenzfälle, None/leer), Sicherheit (Eingaben, Pfade), Lesbarkeit.
4. Ergebnis als Liste, sortiert nach Schwere: Datei:Zeile – Problem – konkreter Vorschlag.
5. Nur Probleme melden, die du im Code belegen kannst. Unsicheres als „prüfen“ markieren.
6. Änderungen erst nach Rückfrage schreiben."""),
    "skill-erstellen": ("Wenn der Nutzer eine Arbeitsweise als neuen Skill festhalten möchte", """
1. Klären, wofür der Skill ist und wann er benutzt werden soll (falls nicht klar: ask_user).
2. Name: kurz, klein, mit Bindestrichen (z.B. „angebot-schreiben“).
3. Beschreibung im Stil „Wenn …“ – danach entscheidet der Agent, ob er den Skill lädt.
4. Anleitung als nummerierte Schritte: konkret, prüfbar, mit gewünschtem Ausgabeformat.
5. Mit skill_speichern ablegen."""),
}


def ensure_starters() -> None:
    d = skills_dir()
    marker = d / ".initialisiert"
    if marker.exists():
        return
    for name, (desc, body) in STARTERS.items():
        p = d / f"{name}.md"
        if not p.exists():
            p.write_text(render({"name": name, "beschreibung": desc, "aktiv": "ja"}, body.strip()), encoding="utf-8")
    marker.write_text("ja", encoding="utf-8")



# ---------------------------------------------------------------- Import / Export
MAX_IMPORT_BYTES = 1_000_000          # pro Skill-Datei
MAX_ZIP_TOTAL = 20_000_000            # Schutz gegen „ZIP-Bomben“


def export_text(sk: Skill) -> str:
    """Kompatibel mit dem Claude-Skill-Format (name/description) und dem eigenen Format (beschreibung/aktiv)."""
    meta = {"name": clean_name(sk.name), "description": sk.description, "beschreibung": sk.description,
            "aktiv": "ja" if sk.active else "nein"}
    return render(meta, sk.body)


def export_file(sk: Skill, target: str) -> None:
    Path(target).write_text(export_text(sk), encoding="utf-8")


def export_zip(items: list[Skill], target: str) -> int:
    """Jeder Skill als Ordner <name>/SKILL.md (wie bei Claude-Skills)."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for sk in items:
            z.writestr(f"{clean_name(sk.name)}/SKILL.md", export_text(sk))
    return len(items)


@dataclass
class ImportItem:
    name: str
    description: str
    body: str
    source: str
    active: bool = True
    extra_files: int = 0      # Zusatzdateien (Skripte, Vorlagen) – werden noch nicht übernommen
    error: str = ""

    @property
    def exists(self) -> bool:
        return get(self.name) is not None


def _item_from_text(text: str, fallback_name: str, source: str) -> ImportItem:
    meta, body = parse(text)
    name = clean_name(meta.get("name") or fallback_name)
    desc = meta.get("beschreibung") or meta.get("description") or ""
    active = meta.get("aktiv", "ja").lower() not in ("nein", "no", "false", "0")
    item = ImportItem(name=name, description=desc, body=body.strip(), source=source, active=active)
    if not name:
        item.error = "kein Name"
    elif not item.body:
        item.error = "leere Anleitung"
    return item


def read_import(path: str) -> list[ImportItem]:
    """Liest Skills aus einer .md-Datei oder einer .zip (einzelne .md oder Ordner mit SKILL.md)."""
    p = Path(path)
    if p.suffix.lower() == ".md":
        if p.stat().st_size > MAX_IMPORT_BYTES:
            return [ImportItem(p.stem, "", "", p.name, error="Datei zu groß")]
        fallback = p.parent.name if p.name.upper() == "SKILL.MD" else p.stem
        return [_item_from_text(p.read_text(encoding="utf-8", errors="replace"), fallback, p.name)]
    if p.suffix.lower() != ".zip":
        return [ImportItem(p.stem, "", "", p.name, error="Nur .md oder .zip")]
    items: list[ImportItem] = []
    with zipfile.ZipFile(p) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            return [ImportItem(p.stem, "", "", p.name, error="ZIP-Inhalt zu groß")]
        names = [i.filename.replace("\\", "/") for i in infos]
        skill_dirs = {n.rsplit("/", 1)[0] for n in names if n.upper().endswith("/SKILL.MD")}
        if any(n.upper() == "SKILL.MD" for n in names):
            skill_dirs.add("")
        for info, n in zip(infos, names):
            folder, _, fname = n.rpartition("/")
            if "__MACOSX" in n or not fname.lower().endswith(".md"):
                continue
            if folder in skill_dirs and fname.upper() != "SKILL.MD":
                continue  # Zusatz-.md in einem Skill-Ordner (z.B. Referenz) – kein eigener Skill
            if info.file_size > MAX_IMPORT_BYTES:
                items.append(ImportItem(fname, "", "", n, error="Datei zu groß"))
                continue
            text = z.read(info).decode("utf-8", errors="replace")
            fallback = folder.rsplit("/", 1)[-1] if fname.upper() == "SKILL.MD" else fname[:-3]
            item = _item_from_text(text, fallback or p.stem, n)
            if fname.upper() == "SKILL.MD":
                prefix = folder + "/" if folder else ""
                item.extra_files = sum(1 for m in names if m.startswith(prefix) and m != n
                                       and (not folder or m.count("/") >= folder.count("/") + 1))
            items.append(item)
    return items or [ImportItem(p.stem, "", "", p.name, error="Keine Skills (.md) gefunden")]


def unique_name(name: str) -> str:
    base, n = clean_name(name), 2
    cand = base
    while get(cand) is not None:
        cand = f"{base}-{n}"
        n += 1
    return cand


def import_item(item: ImportItem, conflict: str, active: bool) -> str:
    """conflict: 'ueberschreiben' | 'kopie' | 'ueberspringen'. Gibt das Ergebnis als Text zurück."""
    if item.error:
        return f"✗ {item.name}: {item.error}"
    name = item.name
    existing = get(name)
    if existing:
        if conflict == "ueberspringen":
            return f"– {name}: übersprungen (gibt es schon)"
        if conflict == "kopie":
            name = unique_name(name)
            existing = None
    save(name, item.description, item.body, active, existing.path if existing else None)
    extra = f" ({item.extra_files} Zusatzdateien nicht übernommen)" if item.extra_files else ""
    return f"✓ {name}" + (" (überschrieben)" if existing else "") + extra
