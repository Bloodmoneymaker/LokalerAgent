"""Speicherorte.

    <Programmordner>/skills/          Skills (gehören zum Programm, der Installer bringt die Start-Skills mit)
    %APPDATA%/LokalerAgent/           Benutzerdaten: Einstellungen, Kategorien, Chats, allgemeines Wissen
    Ollama + Modelle                  ausgelagert: das systemweit installierte Ollama mit eigenem Modellordner

Ist der Programmordner nicht beschreibbar (z.B. unter C:\\Programme), liegen die Skills ersatzweise in
%APPDATA%/LokalerAgent/skills. Unter Linux steht ~/.local/share statt %APPDATA%. Mit LOKALERAGENT_DATA lässt sich der Datenordner überschreiben (z.B. für Tests).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def app_dir() -> Path:
    """Ordner des Programms: bei der .exe der Ordner der .exe, sonst der Projektordner."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_root() -> Path:
    override = os.environ.get("LOKALERAGENT_DATA")
    if os.name == "nt":
        basis = Path(os.environ.get("APPDATA") or Path.home())
    else:
        basis = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    p = Path(override) if override else basis / "LokalerAgent"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        probe = d / ".schreibtest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


_skills: Path | None = None


def skills_dir() -> Path:
    global _skills
    if _skills is None:
        override = os.environ.get("LOKALERAGENT_SKILLS")
        preferred = Path(override) if override else app_dir() / "skills"
        _skills = preferred if _writable(preferred) else data_root() / "skills"
        _skills.mkdir(parents=True, exist_ok=True)
        _move_old_skills(data_root() / "skills", _skills)
    return _skills


def _move_old_skills(old: Path, new: Path) -> None:
    """Einmalig: Skills aus dem früheren Ort (%APPDATA%/…/skills) in den Programmordner übernehmen."""
    if old == new or not old.is_dir():
        return
    for f in old.glob("*.md"):
        target = new / f.name
        if not target.exists():
            shutil.copy2(f, target)
    note = old / "LIES-MICH.txt"
    if not note.exists():
        note.write_text(f"Die Skills liegen jetzt im Programmordner:\n{new}\n"
                        "Dieser Ordner ist nur noch eine Sicherung.\n", encoding="utf-8")
