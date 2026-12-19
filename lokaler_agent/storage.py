"""Persistenz: Einstellungen, Projekte und Chats als JSON in %APPDATA%/LokalerAgent (siehe paths.py)."""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path


def data_dir() -> Path:
    """Benutzerdaten: %APPDATA%/LokalerAgent."""
    from .paths import data_root
    return data_root()


INSTRUCTION_FILE = "anweisung.md"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Settings:
    base_url: str = "http://localhost:11434/v1"   # Ollama (OpenAI-kompatibel)
    api_key: str = "ollama"
    model: str = ""
    temperature: float = 0.4
    max_steps: int = 12
    autonom: bool = True            # Agent arbeitet Aufgaben selbstständig bis zum Ende ab (keine Erlaubnis-Fragen)
    auto_weiter: bool = True        # „Ich suche nun …“ ohne Werkzeug -> automatisch weitermachen lassen
    abschluss_check: bool = True    # verlangte Zieldatei nicht geschrieben -> einmal nachhaken
    selbstkontrolle: bool = True    # Erfolgsbehauptungen ohne passenden Werkzeugaufruf erkennen und korrigieren
    kontrollfrage: bool = False     # vor dem Ende einmal „Ist alles erledigt?“ (kostet einen Modellaufruf)
    check_ollama_on_start: bool = True
    num_ctx: int = 0  # 0 = automatisch
    think: bool = True  # Nachdenken einschalten, wenn das Modell es kann
    show_context_panel: bool = True
    wissen_ohne_nachfrage: bool = False
    pc_bestaetigen: bool = True  # bei PC-Steuerung jede Aktion bestätigen
    tts_stimme: str = ""         # Vorlesen: Name der Stimme ("" = automatisch, deutsch bevorzugt)
    tts_tempo: float = 0.0       # Vorlesen: -1.0 (langsam) … 0 (normal) … 1.0 (schnell)
    diktat_modell: str = "small"     # Whisper-Modell für die Spracheingabe
    diktat_mikrofon: int = -1        # -1 = Windows-Standardmikrofon
    diktat_auto_senden: bool = False # nach dem Diktat sofort senden
    system_prompt: str = (
        "Du bist ein hilfreicher lokaler Assistent. Antworte auf Deutsch, "
        "präzise und gut strukturiert (Markdown)."
    )


@dataclass
class Chat:
    id: str = field(default_factory=new_id)
    title: str = "Neuer Chat"
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    messages: list = field(default_factory=list)  # OpenAI-Format


@dataclass
class Category:
    id: str = field(default_factory=new_id)
    name: str = "Neues Projekt"
    folder: str = ""
    instructions: str = ""
    description: str = ""  # 1 Satz für den Wissens-Wegweiser
    allow_write: bool = True
    allow_commands: bool = False
    allow_internet: bool = True
    allow_computer: bool = False  # Agent darf Maus/Tastatur bedienen und den Bildschirm sehen
    allow_musik: bool = False     # Werkzeuge des Musik-Studios (musikagent) über MCP einbinden
    musik_url: str = "http://127.0.0.1:8765/mcp"
    musik_alle_tools: bool = False  # False = nur die Kernauswahl (spart Kontext)
    allow_blender: bool = False   # fertige Blender-Werkzeuge (blender.py) über das MCP-Add-on auf Port 9876
    extra_folders: list = field(default_factory=list)  # weitere Ordner, in denen er schreiben darf
    chats: list = field(default_factory=list)  # list[Chat]


class Store:
    def __init__(self) -> None:
        self.dir = data_dir()
        self.settings_file = self.dir / "settings.json"
        self.data_file = self.dir / "data.json"
        self.settings = Settings()
        self.categories: list[Category] = []
        self.load()

    # ---------- laden / speichern ----------
    def load(self) -> None:
        if self.settings_file.exists():
            try:
                raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
                known = Settings.__dataclass_fields__.keys()
                self.settings = Settings(**{k: v for k, v in raw.items() if k in known})
            except Exception:
                self.settings = Settings()
        if self.data_file.exists():
            try:
                raw = json.loads(self.data_file.read_text(encoding="utf-8"))
                self.categories = []
                for c in raw.get("categories", []):
                    chats = [Chat(**ch) for ch in c.pop("chats", [])]
                    known = Category.__dataclass_fields__.keys()
                    cat = Category(**{k: v for k, v in c.items() if k in known})
                    cat.chats = chats
                    self.categories.append(cat)
            except Exception:
                backup = self.data_file.with_suffix(".defekt.json")
                self.data_file.replace(backup)
                self.categories = []

    def _atomic_write(self, path: Path, obj) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def save_settings(self) -> None:
        self._atomic_write(self.settings_file, asdict(self.settings))

    def save(self) -> None:
        self._atomic_write(self.data_file, {"categories": [asdict(c) for c in self.categories]})

    # ---------- Helfer ----------
    def category(self, cat_id: str) -> Category | None:
        return next((c for c in self.categories if c.id == cat_id), None)

    def chat(self, cat_id: str, chat_id: str) -> Chat | None:
        cat = self.category(cat_id)
        if not cat:
            return None
        return next((ch for ch in cat.chats if ch.id == chat_id), None)
