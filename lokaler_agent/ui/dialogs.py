"""Dialoge: Projekt anlegen/bearbeiten, Einstellungen."""
from __future__ import annotations

from .. import plattform
import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

from ..llm import LLMError, list_models
from ..storage import INSTRUCTION_FILE, Category, Settings
from ..templates import ANWEISUNG_VORLAGE
from .help import InfoIcon, help_label, tip


class CategoryDialog(QDialog):
    def __init__(self, parent=None, category: Category | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Projekt bearbeiten" if category else "Neues Projekt")
        self.setMinimumWidth(520)
        cat = category or Category(name="")

        self.name = QLineEdit(cat.name)
        self.name.setPlaceholderText("z.B. Webseite, Steuer 2026, Notizen …")
        self.folder = QLineEdit(cat.folder)
        self.folder.setPlaceholderText("Ordner, in dem der Agent arbeiten darf")
        browse = QPushButton("Durchsuchen …")
        browse.clicked.connect(self._browse)
        folder_row = QWidget()
        fl = QHBoxLayout(folder_row)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.folder, 1)
        fl.addWidget(browse)

        self.extra = QPlainTextEdit("\n".join(getattr(cat, "extra_folders", []) or []))
        self.extra.setPlaceholderText("Optional: weitere Ordner, in denen der Agent lesen/schreiben darf – "
                                      "einer pro Zeile, z.B. der Mods-Ordner eines Spiels")
        self.extra.setFixedHeight(54)
        self.description = QLineEdit(cat.description)
        self.description.setPlaceholderText("Worum geht es? 1 Satz – erscheint im Wissens-Hauptverzeichnis")
        self.instructions = QPlainTextEdit(cat.instructions)
        self.instructions.setPlaceholderText(
            "Kurze Zusatz-Anweisungen (optional). Ausführlicher geht es in der Datei anweisung.md im Ordner.")
        self.instructions.setFixedHeight(80)

        self.md_status = QLabel()
        self.md_status.setObjectName("muted")
        self.md_status.setWordWrap(True)
        self.md_button = QPushButton()
        self.md_button.clicked.connect(self._open_or_create_md)
        md_row = QWidget()
        ml = QHBoxLayout(md_row)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.md_status, 1)
        ml.addWidget(self.md_button)
        guide_btn = QPushButton("📖 Anleitung")
        guide_btn.setToolTip("Wie schreibe ich eine gute anweisung.md? Aufbau, Verweise auf Referenzen, typische Fehler.")
        guide_btn.clicked.connect(self._open_guide)
        ml.addWidget(guide_btn)
        self.folder.textChanged.connect(self._update_md_status)
        self._update_md_status()

        self.allow_write = QCheckBox("Agent darf Dateien erstellen und ändern")
        self.allow_write.setChecked(cat.allow_write)
        self.allow_commands = QCheckBox("Agent darf Befehle (cmd) im Ordner ausführen  ⚠")
        self.allow_commands.setChecked(cat.allow_commands)
        self.allow_internet = QCheckBox("Agent darf im Internet suchen und Webseiten abrufen")
        self.allow_internet.setChecked(cat.allow_internet)
        self.allow_computer = QCheckBox("Agent darf den PC steuern (Bildschirm sehen, Maus && Tastatur)  ⚠")
        self.allow_computer.setChecked(cat.allow_computer)
        self.allow_musik = QCheckBox("🎵 Musik-Studio (MCP): Agent darf Beats bauen und rendern")
        self.allow_musik.setChecked(cat.allow_musik)
        self.musik_alle = QCheckBox("alle Musik-Werkzeuge (mehr Kontext)")
        self.musik_alle.setChecked(cat.musik_alle_tools)
        self.musik_alle.setEnabled(cat.allow_musik)
        self.allow_musik.toggled.connect(self.musik_alle.setEnabled)
        self.allow_blender = QCheckBox("🧊 Blender: Agent darf 3D-Modelle bauen und ändern")
        self.allow_blender.setChecked(cat.allow_blender)

        form = QFormLayout()
        form.addRow(help_label("Name", "kat_name"), self.name)
        form.addRow(help_label("Ordner", "kat_ordner"), folder_row)
        form.addRow(help_label("Zusätzliche Ordner", "kat_extra"), self.extra)
        form.addRow(help_label("Kurzbeschreibung", "kat_beschreibung"), self.description)
        form.addRow(help_label(INSTRUCTION_FILE, "kat_md"), md_row)
        form.addRow(help_label("Anweisungen", "kat_anweisungen"), self.instructions)
        form.addRow("", _with_info(self.allow_write, "kat_write"))
        form.addRow("", _with_info(self.allow_commands, "kat_commands"))
        form.addRow("", _with_info(self.allow_internet, "kat_internet"))
        form.addRow("", _with_info(self.allow_computer, "kat_computer"))
        form.addRow("", _with_info(self.allow_musik, "kat_musik"))
        alle_row = _with_info(self.musik_alle, "kat_musik_alle")
        alle_row.layout().setContentsMargins(24, 0, 0, 0)   # eingerückt: gehört zum Haken darüber
        form.addRow("", alle_row)
        form.addRow("", _with_info(self.allow_blender, "kat_blender"))
        self.name.setToolTip(tip("kat_name"))
        self.folder.setToolTip(tip("kat_ordner"))
        self.md_button.setToolTip(tip("kat_md"))
        self.instructions.setToolTip(tip("kat_anweisungen"))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Speichern")
        buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _browse(self) -> None:
        start = self.folder.text() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Ordner wählen", start)
        if path:
            self.folder.setText(os.path.normpath(path))
            if not self.name.text().strip():
                self.name.setText(os.path.basename(path))

    def _md_path(self) -> str:
        folder = self.folder.text().strip()
        return os.path.join(folder, INSTRUCTION_FILE) if folder and os.path.isdir(folder) else ""

    def _update_md_status(self) -> None:
        path = self._md_path()
        if not path:
            self.md_status.setText("Erst einen Ordner wählen.")
            self.md_button.setText("Vorlage erstellen")
            self.md_button.setEnabled(False)
        elif os.path.isfile(path):
            self.md_status.setText("✓ Vorhanden – wird automatisch in jeden Chat eingebunden.")
            self.md_button.setText("Öffnen")
            self.md_button.setEnabled(True)
        else:
            self.md_status.setText("Nicht vorhanden. Eine Vorlage mit Beispielen anlegen?")
            self.md_button.setText("Vorlage erstellen")
            self.md_button.setEnabled(True)

    def _open_guide(self) -> None:
        from ..paths import app_dir
        guide = app_dir() / "README_anweisung.md"
        if guide.is_file():
            plattform.oeffnen(str(guide))
        else:
            QMessageBox.information(self, "Anleitung", f"Anleitung nicht gefunden:\n{guide}")

    def _open_or_create_md(self) -> None:
        path = self._md_path()
        if not path:
            return
        if not os.path.isfile(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(ANWEISUNG_VORLAGE)
        plattform.oeffnen(path)
        self._update_md_status()

    def _accept(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "Fehlt", "Bitte einen Namen eingeben.")
            return
        folder = self.folder.text().strip()
        if folder and not os.path.isdir(folder):
            QMessageBox.warning(self, "Ordner", "Der Ordner existiert nicht.")
            return
        self.accept()

    def apply_to(self, cat: Category) -> None:
        cat.name = self.name.text().strip()
        cat.folder = os.path.normpath(self.folder.text().strip()) if self.folder.text().strip() else ""
        cat.instructions = self.instructions.toPlainText()
        cat.description = self.description.text().strip()
        cat.allow_write = self.allow_write.isChecked()
        cat.allow_commands = self.allow_commands.isChecked()
        cat.allow_internet = self.allow_internet.isChecked()
        cat.allow_computer = self.allow_computer.isChecked()
        cat.allow_musik = self.allow_musik.isChecked()
        cat.musik_alle_tools = self.musik_alle.isChecked()
        cat.allow_blender = self.allow_blender.isChecked()
        cat.extra_folders = [os.path.normpath(x.strip().strip('"')) for x in self.extra.toPlainText().splitlines()
                             if x.strip()]


class _ModelLoader(QObject):
    """Lädt die Modellliste im Hintergrund, damit das Fenster nicht einfriert."""
    done = Signal(list, str)

    def start(self, base_url: str, api_key: str) -> None:
        def run():
            try:
                self.done.emit(list_models(base_url, api_key), "")
            except LLMError as e:
                self.done.emit([], str(e))
        threading.Thread(target=run, daemon=True).start()


def _with_info(widget: QWidget, key: str) -> QWidget:
    """Widget (z.B. Checkbox) mit ⓘ daneben."""
    widget.setToolTip(tip(key))
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    h.addWidget(widget)
    h.addWidget(InfoIcon(key))
    h.addStretch(1)
    return w


def _hint(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    return lbl


class SettingsDialog(QDialog):
    PRESETS = {
        "Ollama": "http://localhost:11434/v1",
        "LM Studio": "http://localhost:1234/v1",
        "llama.cpp-Server": "http://localhost:8080/v1",
    }

    def __init__(self, parent, settings: Settings) -> None:
        super().__init__(parent)
        self.setWindowTitle("Einstellungen")
        self.setMinimumWidth(600)

        self.preset = QComboBox()
        self.preset.addItem("— Adresse selbst eintragen —")
        self.preset.addItems(list(self.PRESETS))
        for name, url in self.PRESETS.items():
            if url == settings.base_url:
                self.preset.setCurrentText(name)
        self.preset.currentTextChanged.connect(self._preset)
        self.base_url = QLineEdit(settings.base_url)
        self.api_key = QLineEdit(settings.api_key)
        self.api_key.setPlaceholderText("bei lokalen Servern meist egal")

        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItem(settings.model)
        self.model.setCurrentText(settings.model)
        self.refresh = QPushButton("Modelle laden")
        self.refresh.setToolTip("Fragt den Server, welche Modelle installiert sind")
        self.refresh.clicked.connect(self._load_models)
        mrow = QWidget()
        ml = QHBoxLayout(mrow)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(self.model, 1)
        ml.addWidget(self.refresh)
        self.status = _hint("")

        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(settings.temperature)
        self.num_ctx = QComboBox()
        self.num_ctx.addItem("Automatisch (empfohlen)", 0)
        for n in (4096, 8192, 16384, 32768, 65536, 131072, 262144):
            self.num_ctx.addItem(f"{n // 1024}K Tokens", n)
        idx = self.num_ctx.findData(settings.num_ctx)
        self.num_ctx.setCurrentIndex(idx if idx >= 0 else 0)
        self.pc_confirm = QCheckBox("Bei PC-Steuerung jede Aktion bestätigen (empfohlen)")
        self.pc_confirm.setChecked(settings.pc_bestaetigen)
        # --- Vorlesen: Stimme, Geschwindigkeit, Probehören
        self._tts = None
        self.voice = QComboBox()
        self.voice.addItem("Automatisch (deutsche Stimme)", "")
        try:
            from .chat_view import create_tts
            self._tts = create_tts()
            for v in self._tts.availableVoices():
                lang = v.locale().name().replace("_", "-")
                self.voice.addItem(f"{v.name()}  ({lang})", v.name())
        except Exception:  # noqa: BLE001
            self.voice.addItem("(Sprachausgabe nicht verfügbar)", "")
        idx = self.voice.findData(settings.tts_stimme)
        self.voice.setCurrentIndex(idx if idx >= 0 else 0)
        self.rate = QSlider(Qt.Horizontal)
        self.rate.setRange(-10, 10)
        self.rate.setSingleStep(1)
        self.rate.setPageStep(2)
        self.rate.setTickPosition(QSlider.TicksBelow)
        self.rate.setTickInterval(5)
        self.rate.setValue(round(settings.tts_tempo * 10))
        self.rate_label = QLabel()
        self.rate_label.setMinimumWidth(130)
        self.rate.valueChanged.connect(self._rate_text)
        self._rate_text(self.rate.value())
        self.preview = QPushButton("▶ Probehören")
        self.preview.clicked.connect(self._preview)
        trow = QWidget()
        tl = QHBoxLayout(trow)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.rate, 1)
        tl.addWidget(self.rate_label)
        tl.addWidget(self.preview)
        # --- Spracheingabe
        from .. import speech
        self.stt_model = QComboBox()
        for name, (mb, desc) in speech.MODELS.items():
            mark = "✓ geladen" if speech.is_downloaded(name) else f"~{mb} MB Download"
            self.stt_model.addItem(f"{name} – {desc} ({mark})", name)
        i = self.stt_model.findData(settings.diktat_modell)
        self.stt_model.setCurrentIndex(i if i >= 0 else 1)
        self.stt_mic = QComboBox()
        self.stt_mic.addItem(plattform.linux_text("Windows-Standardmikrofon"), -1)
        try:
            for idx, name in speech.input_devices():
                self.stt_mic.addItem(name, idx)
        except Exception:  # noqa: BLE001
            pass
        i = self.stt_mic.findData(settings.diktat_mikrofon)
        self.stt_mic.setCurrentIndex(i if i >= 0 else 0)
        self.stt_auto = QCheckBox("Nach dem Diktat automatisch senden")
        self.stt_auto.setChecked(settings.diktat_auto_senden)
        self.kb_auto = QCheckBox("Wissen ohne Nachfrage speichern/löschen lassen")
        self.kb_auto.setChecked(settings.wissen_ohne_nachfrage)
        self.think = QCheckBox("Modell vor der Antwort nachdenken lassen (wenn es das kann)")
        self.think.setChecked(settings.think)
        self.auto_weiter = QCheckBox("Auto-Weiter: nur Angekündigtes automatisch ausführen lassen")
        self.auto_weiter.setChecked(getattr(settings, "auto_weiter", True))
        self.abschluss = QCheckBox("Abschluss-Check: an verlangte Zieldatei erinnern")
        self.abschluss.setChecked(getattr(settings, "abschluss_check", True))
        self.selbst = QCheckBox("Selbstkontrolle: Behauptungen wie „erstellt/gespeichert“ gegen echte Aktionen prüfen")
        self.selbst.setChecked(getattr(settings, "selbstkontrolle", True))
        self.kontrolle = QCheckBox("Kontrollfrage vor dem Ende („Ist alles erledigt?“ – kostet einen Durchlauf)")
        self.kontrolle.setChecked(getattr(settings, "kontrollfrage", False))
        hilfen = QWidget()
        hl = QVBoxLayout(hilfen)
        hl.setContentsMargins(0, 0, 0, 0)
        for w_ in (self.auto_weiter, self.abschluss, self.selbst, self.kontrolle):
            hl.addWidget(w_)
        self.autonom = QCheckBox("Autonom arbeiten: Aufgaben selbstständig bis zum Ende erledigen, "
                                 "keine Erlaubnis-Fragen (mind. 100 Schritte)")
        self.autonom.setChecked(getattr(settings, "autonom", True))
        self.max_steps = QSpinBox()
        self.max_steps.setRange(1, 300)
        self.max_steps.setValue(settings.max_steps)
        self.system_prompt = QPlainTextEdit(settings.system_prompt)
        self.system_prompt.setFixedHeight(100)

        form = QFormLayout()
        form.addRow(help_label("Server-Typ", "server_typ"), self.preset)
        form.addRow(help_label("Server-URL", "server_url"), self.base_url)
        form.addRow(help_label("API-Key", "api_key"), self.api_key)
        form.addRow(help_label("Modell", "modell"), mrow)
        form.addRow("", self.status)
        form.addRow(help_label("Temperatur", "temperatur"), self.temperature)
        form.addRow(help_label("Kontextgröße", "kontext"), self.num_ctx)
        form.addRow(help_label("Nachdenken", "nachdenken"), self.think)
        form.addRow(help_label("Wissen", "wissen_auto"), self.kb_auto)
        form.addRow(help_label("PC-Steuerung", "pc_bestaetigen"), self.pc_confirm)
        form.addRow(help_label("Vorlese-Stimme", "tts_stimme"), self.voice)
        form.addRow(help_label("Vorlese-Tempo", "tts_tempo"), trow)
        form.addRow(help_label("Spracheingabe", "stt_modell"), self.stt_model)
        form.addRow(help_label("Mikrofon", "stt_mikrofon"), self.stt_mic)
        form.addRow("", self.stt_auto)
        form.addRow(help_label("Arbeitsweise", "autonom"), self.autonom)
        form.addRow(help_label("Max. Agent-Schritte", "schritte"), self.max_steps)
        form.addRow(help_label("Agenten-Hilfen", "agent_hilfen"), hilfen)
        form.addRow(help_label("System-Prompt", "system_prompt"), self.system_prompt)
        for widget, key in ((self.preset, "server_typ"), (self.base_url, "server_url"),
                            (self.api_key, "api_key"), (self.model, "modell"),
                            (self.temperature, "temperatur"), (self.max_steps, "schritte"), (self.num_ctx, "kontext"),
                            (self.system_prompt, "system_prompt")):
            widget.setToolTip(tip(key))
        self.status.setText("Fahre mit der Maus über ⓘ, um zu sehen, was eine Einstellung bewirkt.")

        from .. import paths
        drow = QWidget()
        dl = QHBoxLayout(drow)
        dl.setContentsMargins(0, 0, 0, 0)
        dlabel = QLabel(str(paths.data_root()))
        dlabel.setObjectName("muted")
        dlabel.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dlabel.setToolTip("Hier liegen Einstellungen, Projekte, Chats und allgemeines Wissen.")
        dl.addWidget(dlabel, 1)
        ob = QPushButton("Öffnen")
        ob.clicked.connect(lambda: plattform.oeffnen(str(paths.data_root())))
        dl.addWidget(ob)
        form.addRow(help_label("Datenordner", "datenordner"), drow)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Speichern")
        buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

        self.loader = _ModelLoader()
        self.loader.done.connect(self._on_models)

    def _rate_text(self, v: int) -> None:
        if v == 0:
            txt = "normal"
        elif v < 0:
            txt = f"{abs(v) * 10} % langsamer"
        else:
            txt = f"{v * 10} % schneller"
        self.rate_label.setText(txt)

    def _preview(self) -> None:
        if self._tts is None:
            return
        from PySide6.QtTextToSpeech import QTextToSpeech
        from .chat_view import pick_voice
        if self._tts.state() == QTextToSpeech.State.Speaking:
            self._tts.stop()
            return
        v = pick_voice(self._tts, self.voice.currentData() or "")
        if v is not None:
            self._tts.setVoice(v)
        self._tts.setRate(self.rate.value() / 10)
        self._tts.say("Hallo! So klinge ich, wenn ich dir eine Antwort des Agenten vorlese.")

    def done(self, r: int) -> None:  # Probehören beim Schließen beenden
        if self._tts is not None:
            self._tts.stop()
        super().done(r)

    def _preset(self, name: str) -> None:
        if name in self.PRESETS:
            self.base_url.setText(self.PRESETS[name])
            self._load_models()

    def _load_models(self) -> None:
        self.refresh.setEnabled(False)
        self.refresh.setText("Lade …")
        self.status.setText(f"Frage {self.base_url.text().strip()} nach installierten Modellen …")
        self.loader.start(self.base_url.text().strip(), self.api_key.text().strip())

    def _on_models(self, models: list, err: str) -> None:
        self.refresh.setEnabled(True)
        self.refresh.setText("Modelle laden")
        if err:
            self.status.setText("⚠ Server nicht erreichbar. Läuft Ollama / LM Studio?\n" + err)
            return
        current = self.model.currentText()
        self.model.clear()
        self.model.addItems(models)
        self.model.setCurrentText(current if current in models else (models[0] if models else ""))
        if models:
            self.status.setText(f"✓ {len(models)} Modell(e) installiert: {', '.join(models)}")
        else:
            self.status.setText("Server erreichbar, aber keine Modelle installiert (z.B. 'ollama pull qwen3').")

    def apply_to(self, s: Settings) -> None:
        s.base_url = self.base_url.text().strip()
        s.api_key = self.api_key.text().strip()
        s.model = self.model.currentText().strip()
        s.temperature = self.temperature.value()
        s.max_steps = self.max_steps.value()
        s.autonom = self.autonom.isChecked()
        s.auto_weiter = self.auto_weiter.isChecked()
        s.abschluss_check = self.abschluss.isChecked()
        s.kontrollfrage = self.kontrolle.isChecked()
        s.selbstkontrolle = self.selbst.isChecked()
        s.num_ctx = int(self.num_ctx.currentData() or 0)
        s.think = self.think.isChecked()
        s.wissen_ohne_nachfrage = self.kb_auto.isChecked()
        s.pc_bestaetigen = self.pc_confirm.isChecked()
        s.tts_stimme = self.voice.currentData() or ""
        s.tts_tempo = self.rate.value() / 10
        s.diktat_modell = self.stt_model.currentData() or "small"
        s.diktat_mikrofon = int(self.stt_mic.currentData() if self.stt_mic.currentData() is not None else -1)
        s.diktat_auto_senden = self.stt_auto.isChecked()
        s.system_prompt = self.system_prompt.toPlainText()
