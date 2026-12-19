"""Unterschiede zwischen Windows und Linux an einer Stelle."""
from __future__ import annotations

import os
import subprocess
import sys

WIN = os.name == "nt"


def oeffnen(pfad) -> None:
    """Datei oder Ordner mit dem Standardprogramm öffnen."""
    if WIN:
        os.startfile(str(pfad))  # noqa: S606
        return
    try:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(pfad)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def linux_text(text: str) -> str:
    """Hilfetexte: Windows-Pfade und -Namen unter Linux durch die dortigen ersetzen."""
    if WIN:
        return text
    for alt, neu in (("%APPDATA%\\LokalerAgent", "~/.local/share/LokalerAgent"), ("Windows-Explorer", "Dateimanager"),
                     ("…\\wissen", "…/wissen"), ("C:\\Program Files (x86)\\Steam\\…\\Mods", "~/.steam/…/Mods"),
                     ("Windows-Befehle (cmd)", "Linux-Befehle (bash)"), ("Windows-Standardmikrofon", "Standardmikrofon"),
                     ("in Windows", "im System"), ("Windows", "Linux")):
        text = text.replace(alt, neu)
    return text
