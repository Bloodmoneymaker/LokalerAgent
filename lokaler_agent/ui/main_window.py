"""Hauptfenster: Seitenleiste mit Projekten/Chats, Chatbereich, Eingabe."""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QStackedWidget, QTabWidget, QStyle, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from .. import context, knowledge, ollama, plattform
from ..agent import AgentWorker
from ..llm import LLMError, list_models
from ..storage import INSTRUCTION_FILE, Category, Chat, Store
from .bilder import BildLeiste, hat_bilder
from .chat_view import ChatView
from .context_panel import ContextPanel
from .knowledge_panel import KnowledgePanel
from .dialogs import CategoryDialog, SettingsDialog
from .bg import run_bg
from .help import tip
from .models_page import ModelsPage
from .pc_overlay import PcOverlay
from .skills_page import SkillsPage
from .ollama_setup import OllamaSetupDialog
from .system_bar import SystemBar

ROLE_KIND = Qt.UserRole
ROLE_CAT = Qt.UserRole + 1
ROLE_CHAT = Qt.UserRole + 2


class InputEdit(QPlainTextEdit):
    submitted = Signal()
    bilder = Signal(object)      # QMimeData mit Bildern (eingefügt oder hineingezogen)

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return hat_bilder(source) or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if hat_bilder(source):
            self.bilder.emit(source)
            return
        super().insertFromMimeData(source)

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not (e.modifiers() & Qt.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(e)


class ModelLoader(QObject):
    loaded = Signal(list, str)

    def load(self, base_url: str, api_key: str) -> None:
        def run():
            try:
                self.loaded.emit(list_models(base_url, api_key), "")
            except LLMError as e:
                self.loaded.emit([], str(e))
        threading.Thread(target=run, daemon=True).start()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.store = Store()
        self.current_cat_id: str | None = None
        self.current_chat_id: str | None = None
        self.thread: QThread | None = None
        self.worker: AgentWorker | None = None

        self.setWindowTitle("Lokaler Agent")
        self.resize(1280, 820)
        self._build_ui()
        self._rebuild_tree()

        self.model_loader = ModelLoader()
        self.model_loader.loaded.connect(self._on_models)
        self._apply_base_url()
        self._refresh_models()
        QTimer.singleShot(400, self._startup_check)

        if self.store.categories:
            self.select_category(self.store.categories[0].id)
        else:
            self._show_welcome()

    # ================= UI-Aufbau =================
    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_main())
        splitter.setSizes([280, 1000])
        splitter.setCollapsible(1, False)
        self.setCentralWidget(splitter)

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("sidebar")
        side.setMinimumWidth(220)
        v = QVBoxLayout(side)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        title = QLabel("Lokaler Agent")
        title.setObjectName("appTitle")
        v.addWidget(title)

        new_chat = QPushButton("＋  Neuer Chat")
        new_chat.setObjectName("flat")
        new_chat.clicked.connect(self.new_chat)
        new_chat.setToolTip(tip("main_new_chat"))
        new_cat = QPushButton("🗂  Neues Projekt")
        new_cat.setObjectName("flat")
        new_cat.clicked.connect(self.new_category)
        new_cat.setToolTip(tip("main_new_cat"))
        models_btn = QPushButton("🧩  Modelle")
        models_btn.setObjectName("flat")
        models_btn.clicked.connect(self.show_models)
        models_btn.setToolTip(tip("main_models"))
        skills_btn = QPushButton("✨  Skills")
        skills_btn.setObjectName("flat")
        skills_btn.clicked.connect(self.show_skills)
        skills_btn.setToolTip("Bewährte Arbeitsanleitungen, die der Agent bei passenden Aufgaben nutzt "
                              "(oder du per /name im Chat erzwingst).")
        v.addWidget(new_chat)
        v.addWidget(new_cat)
        e3d_btn = QPushButton("🧊  3D einrichten")
        e3d_btn.setObjectName("flat")
        e3d_btn.clicked.connect(self.show_3d_setup)
        e3d_btn.setToolTip("Führt durch Blender, das Add-on „MCP“, ComfyUI und die TRELLIS-2-Modelle, "
                           "damit der Agent 3D-Modelle bauen und aus Bildern erzeugen kann.")
        v.addWidget(models_btn)
        v.addWidget(skills_btn)
        v.addWidget(e3d_btn)

        lbl = QLabel("PROJEKTE")
        lbl.setObjectName("muted")
        lbl.setContentsMargins(4, 10, 0, 2)
        v.addWidget(lbl)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemClicked.connect(self._tree_clicked)
        v.addWidget(self.tree, 1)

        settings = QPushButton("⚙  Einstellungen")
        settings.setObjectName("flat")
        settings.clicked.connect(self.open_settings)
        settings.setToolTip(tip("main_settings"))
        v.addWidget(settings)
        self.conn_label = QLabel("")
        self.conn_label.setObjectName("muted")
        self.conn_label.setWordWrap(True)
        v.addWidget(self.conn_label)
        return side

    def _build_main(self) -> QWidget:
        main = QWidget()
        main.setObjectName("mainArea")
        mv = QVBoxLayout(main)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        self.system_bar = SystemBar()
        mv.addWidget(self.system_bar)
        self.stack = QStackedWidget()
        mv.addWidget(self.stack, 1)

        chat_page = QWidget()
        page_h = QHBoxLayout(chat_page)
        page_h.setContentsMargins(0, 0, 0, 0)
        page_h.setSpacing(0)
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        page_h.addWidget(left, 1)
        self.context_panel = ContextPanel()
        self.knowledge_panel = KnowledgePanel()
        self.knowledge_panel.handover_requested.connect(self._handover)
        self.knowledge_panel.cleanup_requested.connect(self._cleanup_knowledge)
        self.right_tabs = QTabWidget()
        self.right_tabs.setObjectName("rightTabs")
        self.right_tabs.setFixedWidth(372)
        self.right_tabs.addTab(self.context_panel, "📊 Kontext")
        self.right_tabs.addTab(self.knowledge_panel, "📚 Wissen")
        self.right_tabs.currentChanged.connect(lambda _i: self._refresh_side())
        page_h.addWidget(self.right_tabs)
        self.right_tabs.setVisible(self.store.settings.show_context_panel)
        self.stack.addWidget(chat_page)
        self.models_page = ModelsPage()
        self.stack.addWidget(self.models_page)
        self.skills_page = SkillsPage()
        self.skills_page.use_skill.connect(self._use_skill)
        self.stack.addWidget(self.skills_page)
        self.system_bar.snapshot_ready.connect(self.models_page.set_snapshot)
        self.models_page.models_changed.connect(self._refresh_models)
        self.models_page.model_selected.connect(self._use_model)
        self.models_page.start_ollama_requested.connect(self._start_ollama)
        self.models_page.install_ollama_requested.connect(self._show_setup_missing)

        # Kopfzeile
        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 10, 20, 10)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.title_label = QLabel("")
        self.title_label.setObjectName("chatTitle")
        self.folder_label = QLabel("")
        self.folder_label.setObjectName("folderLabel")
        tv.addWidget(self.title_label)
        tv.addWidget(self.folder_label)
        h.addLayout(tv, 1)
        self.open_folder_btn = QPushButton("Ordner öffnen")
        self.open_folder_btn.clicked.connect(self.open_folder)
        self.open_folder_btn.setToolTip(tip("main_folder"))
        h.addWidget(self.open_folder_btn)
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(220)
        self.model_combo.setToolTip(tip("main_model"))
        self.model_combo.activated.connect(self._model_chosen)
        h.addWidget(self.model_combo)
        refresh = QPushButton("⟳")
        refresh.setToolTip(tip("main_refresh"))
        refresh.setFixedWidth(36)
        refresh.clicked.connect(self._refresh_models)
        h.addWidget(refresh)
        self.ctx_toggle = QPushButton("📊 Kontext && Wissen")
        self.ctx_toggle.setCheckable(True)
        self.ctx_toggle.setChecked(self.store.settings.show_context_panel)
        self.ctx_toggle.setToolTip("Rechte Seitenleiste ein-/ausblenden: Kontext (Kurzzeitgedächtnis) und "
                                   "Wissen (Langzeitgedächtnis als .md-Dateien).")
        self.ctx_toggle.toggled.connect(self._toggle_context_panel)
        h.addWidget(self.ctx_toggle)
        v.addWidget(header)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#3e3e3a;")
        v.addWidget(line)

        # Angeheftete Antworten (Schnellzugriff über dem Chat)
        self.pins_bar = QWidget()
        self.pins_bar.setObjectName("pinsBar")
        self.pins_layout = QHBoxLayout(self.pins_bar)
        self.pins_layout.setContentsMargins(20, 6, 20, 6)
        self.pins_layout.setSpacing(6)
        self.pins_bar.hide()
        v.addWidget(self.pins_bar)

        self.chat_view = ChatView()
        self.chat_view.question_answered.connect(self._on_question_answered)
        self.chat_view.fork_requested.connect(self._fork_chat)
        self.chat_view.pin_toggled.connect(self._toggle_pin)
        self.chat_view.speaker.configure(self.store.settings.tts_stimme, self.store.settings.tts_tempo)
        v.addWidget(self.chat_view, 1)

        # Eingabe
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(24, 8, 24, 16)
        box = QFrame()
        box.setObjectName("inputBox")
        box.setMaximumWidth(860)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(10, 8, 8, 8)
        self.input = InputEdit()
        self.input.setObjectName("input")
        self.input.setPlaceholderText("Nachricht an den Agent …  (Enter = senden, Shift+Enter = neue Zeile, Bilder hierher ziehen)")
        self.input.setFixedHeight(80)
        self.bild_leiste = BildLeiste()
        self.input.bilder.connect(self.bild_leiste.aus_mime)
        self.setAcceptDrops(True)      # Bilder dürfen überall im Fenster losgelassen werden
        self.bild_btn = QPushButton("🖼")
        self.bild_btn.setObjectName("micBtn")
        self.bild_btn.setFixedHeight(38)
        self.bild_btn.setMinimumWidth(44)
        self.bild_btn.setCursor(Qt.PointingHandCursor)
        self.bild_btn.setToolTip("<qt><b>Bild anhängen</b><br>Auswählen, ins Fenster ziehen oder mit Strg+V einfügen. "
                                 "Braucht ein Modell mit 👁 Bildverständnis (z.B. gemma4).</qt>")
        self.bild_btn.clicked.connect(self.bild_leiste.auswaehlen)
        self.input.submitted.connect(self.send_or_stop)
        self.send_btn = QPushButton("Senden")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedWidth(90)
        self.send_btn.clicked.connect(self.send_or_stop)
        self.send_btn.setToolTip(tip("main_send"))
        self.mic_btn = QPushButton("🎤")
        self.mic_btn.setObjectName("micBtn")
        self.mic_btn.setFixedHeight(38)
        self.mic_btn.setMinimumWidth(44)
        self.mic_btn.setCursor(Qt.PointingHandCursor)
        self.mic_btn.setToolTip("<qt><b>Spracheingabe</b> (Strg+M)<br>Klicken, sprechen, nochmal klicken – der Text "
                                "erscheint im Eingabefeld. Die Erkennung läuft komplett lokal auf deinem PC.</qt>")
        self.mic_btn.clicked.connect(self._mic_clicked)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Ctrl+M"), self, activated=self._mic_clicked)
        self._recorder = None
        self._mic_timer = QTimer(self)
        self._mic_timer.setInterval(100)
        self._mic_timer.timeout.connect(self._mic_tick)
        bl.addWidget(self.input, 1)
        bl.addWidget(self.bild_btn, 0, Qt.AlignBottom)
        bl.addWidget(self.mic_btn, 0, Qt.AlignBottom)
        bl.addWidget(self.send_btn, 0, Qt.AlignBottom)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(self.bild_leiste)
        col.addWidget(box)
        meter = QHBoxLayout()
        meter.setContentsMargins(6, 0, 6, 0)
        self.ctx_label = QLabel("Kontext: –")
        self.ctx_label.setObjectName("meterTitle")
        self.ctx_bar = QProgressBar()
        self.ctx_bar.setObjectName("meterBar")
        self.ctx_bar.setRange(0, 1000)
        self.ctx_bar.setTextVisible(False)
        self.ctx_bar.setFixedHeight(4)
        self.ctx_bar.setFixedWidth(160)
        for w_ in (self.ctx_label, self.ctx_bar):
            w_.setToolTip(tip("kontext_meter"))
        meter.addStretch(1)
        meter.addWidget(self.ctx_label)
        meter.addWidget(self.ctx_bar)
        col.addLayout(meter)
        holder = QWidget()
        holder.setLayout(col)
        holder.setMaximumWidth(860)
        wl.addStretch(1)
        wl.addWidget(holder, 100)
        wl.addStretch(1)
        v.addWidget(wrap)
        return main

    # ================= Seiten / Ollama =================
    def show_chat_page(self) -> None:
        self.stack.setCurrentIndex(0)

    def show_models(self) -> None:
        self.stack.setCurrentIndex(1)
        self.tree.clearSelection()
        self.models_page.refresh()

    def show_3d_setup(self) -> None:
        from .einrichtung_dialog import EinrichtungDialog
        EinrichtungDialog(self).exec()

    def show_skills(self) -> None:
        self.stack.setCurrentWidget(self.skills_page)
        self.tree.clearSelection()
        self.skills_page.refresh()

    def _use_skill(self, name: str) -> None:
        self.show_chat_page()
        if not self.current_category() and self.store.categories:
            self.select_category(self.store.categories[0].id)
        self.input.setPlainText(f"/{name} ")
        cur = self.input.textCursor()
        cur.movePosition(cur.MoveOperation.End)
        self.input.setTextCursor(cur)
        self.input.setFocus()

    def _apply_base_url(self) -> None:
        url = self.store.settings.base_url
        self.system_bar.set_base_url(url)
        self.models_page.set_base_url(url)

    def _use_model(self, name: str) -> None:
        self.store.settings.model = name
        self.store.save_settings()
        if self.model_combo.findText(name) < 0:
            self.model_combo.addItem(name)
        self.model_combo.setCurrentText(name)
        self.conn_label.setText(f"Modell gewählt: {name}")
        self.show_chat_page()

    def _startup_check(self) -> None:
        """Beim Start: Läuft Ollama? Sonst automatisch starten oder Installation anbieten."""
        s = self.store.settings
        if not ollama.is_ollama_url(s.base_url):
            return
        root = ollama.root_from_base(s.base_url)
        if ollama.is_running(root):
            self._check_first_model(root)
            return
        if ollama.find_exe():
            self._start_ollama()
        elif s.check_ollama_on_start:
            self._show_setup("missing")

    def _start_ollama(self) -> None:
        root = ollama.root_from_base(self.store.settings.base_url)
        self.conn_label.setText("Starte Ollama …")

        def job(report, stop_event):
            ollama.start()
            for _ in range(30):
                if ollama.is_running(root):
                    return True
                time.sleep(1)
            return False

        run_bg(job, on_done=self._ollama_started, on_fail=lambda _e: self._show_setup("not_starting"))

    def _ollama_started(self, ok: bool) -> None:
        if ok:
            self._refresh_models()
            self.models_page.refresh()
            self._check_first_model(ollama.root_from_base(self.store.settings.base_url))
        else:
            self._show_setup("not_starting")

    def _show_setup_missing(self) -> None:
        self._show_setup("missing")

    def _show_setup(self, reason: str) -> None:
        root = ollama.root_from_base(self.store.settings.base_url)
        dlg = OllamaSetupDialog(self, root, reason)
        ok = dlg.exec()
        if dlg.dont_ask.isChecked():
            self.store.settings.check_ollama_on_start = False
            self.store.save_settings()
        if ok:
            self._refresh_models()
            self.show_models()

    def _check_first_model(self, root: str) -> None:
        """Kein Modell installiert? Dann direkt zur Modelle-Seite."""
        def job(report, stop_event):
            return len(ollama.installed(root))

        def done(n: int):
            if n == 0:
                self.show_models()
        run_bg(job, on_done=done, on_fail=lambda _e: None)

    # ================= Baum =================
    def _rebuild_tree(self) -> None:
        self.tree.clear()
        folder_icon = self.style().standardIcon(QStyle.SP_DirIcon)
        for cat in self.store.categories:
            item = QTreeWidgetItem([cat.name])
            item.setIcon(0, folder_icon)
            item.setData(0, ROLE_KIND, "cat")
            item.setData(0, ROLE_CAT, cat.id)
            item.setToolTip(0, cat.folder or "Kein Ordner zugewiesen")
            f = item.font(0)
            f.setBold(True)
            item.setFont(0, f)
            for chat in sorted(cat.chats, key=lambda c: c.updated, reverse=True):
                ch = QTreeWidgetItem([chat.title])
                ch.setData(0, ROLE_KIND, "chat")
                ch.setData(0, ROLE_CAT, cat.id)
                ch.setData(0, ROLE_CHAT, chat.id)
                ch.setToolTip(0, chat.title)
                item.addChild(ch)
            self.tree.addTopLevelItem(item)
            item.setExpanded(True)
        self._highlight_current()

    def _highlight_current(self) -> None:
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top.data(0, ROLE_CAT) != self.current_cat_id:
                continue
            if self.current_chat_id is None:
                self.tree.setCurrentItem(top)
                return
            for j in range(top.childCount()):
                if top.child(j).data(0, ROLE_CHAT) == self.current_chat_id:
                    self.tree.setCurrentItem(top.child(j))
                    return

    def _tree_clicked(self, item: QTreeWidgetItem) -> None:
        self.show_chat_page()
        if self._busy():
            self._highlight_current()
            return
        if item.data(0, ROLE_KIND) == "cat":
            self.select_category(item.data(0, ROLE_CAT))
        else:
            self.open_chat(item.data(0, ROLE_CAT), item.data(0, ROLE_CHAT))

    def _tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item is None:
            menu.addAction("Neues Projekt", self.new_category)
        elif item.data(0, ROLE_KIND) == "cat":
            cid = item.data(0, ROLE_CAT)
            menu.addAction("Neuer Chat", lambda: (self.select_category(cid)))
            menu.addAction("Projekt bearbeiten …", lambda: self.edit_category(cid))
            menu.addAction("Ordner im Explorer öffnen", lambda: self.open_folder(cid))
            menu.addSeparator()
            menu.addAction("Projekt löschen", lambda: self.delete_category(cid))
        else:
            cid, chid = item.data(0, ROLE_CAT), item.data(0, ROLE_CHAT)
            menu.addAction("Umbenennen …", lambda: self.rename_chat(cid, chid))
            menu.addAction("Löschen", lambda: self.delete_chat(cid, chid))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    # ================= Projekte =================
    def current_category(self) -> Category | None:
        return self.store.category(self.current_cat_id) if self.current_cat_id else None

    def new_category(self) -> None:
        dlg = CategoryDialog(self)
        if dlg.exec():
            cat = Category()
            dlg.apply_to(cat)
            self.store.categories.append(cat)
            self.store.save()
            self._rebuild_tree()
            self.select_category(cat.id)

    def edit_category(self, cat_id: str) -> None:
        cat = self.store.category(cat_id)
        if not cat:
            return
        dlg = CategoryDialog(self, cat)
        if dlg.exec():
            dlg.apply_to(cat)
            self.store.save()
            self._rebuild_tree()
            self._update_header()

    def delete_category(self, cat_id: str) -> None:
        cat = self.store.category(cat_id)
        if not cat or self._busy():
            return
        if QMessageBox.question(
            self, "Projekt löschen",
            f"Projekt „{cat.name}“ mit {len(cat.chats)} Chat(s) löschen?\n"
            "Der Ordner und seine Dateien bleiben erhalten.") != QMessageBox.Yes:
            return
        self.store.categories.remove(cat)
        self.store.save()
        if self.current_cat_id == cat_id:
            self.current_cat_id = self.current_chat_id = None
        self._rebuild_tree()
        if self.store.categories and not self.current_cat_id:
            self.select_category(self.store.categories[0].id)
        elif not self.store.categories:
            self._show_welcome()

    def select_category(self, cat_id: str) -> None:
        """Projekt wählen = neuer, leerer Chat in diesem Projekt."""
        cat = self.store.category(cat_id)
        if not cat:
            return
        self.current_cat_id = cat_id
        self.current_chat_id = None
        self.chat_view.clear()
        self.chat_view.add_empty_state(cat.name, cat.folder)
        self._update_header()
        self._refresh_side()
        self._highlight_current()
        self.input.setFocus()

    def open_folder(self, cat_id: str | None = None) -> None:
        cat = self.store.category(cat_id) if isinstance(cat_id, str) else self.current_category()
        if cat and cat.folder and os.path.isdir(cat.folder):
            plattform.oeffnen(cat.folder)

    # ================= Chats =================
    def new_chat(self) -> None:
        self.show_chat_page()
        if self._busy():
            return
        if not self.current_cat_id:
            self.new_category()
            return
        self.select_category(self.current_cat_id)

    def open_chat(self, cat_id: str, chat_id: str) -> None:
        chat = self.store.chat(cat_id, chat_id)
        if not chat:
            return
        self.current_cat_id, self.current_chat_id = cat_id, chat_id
        self.chat_view.clear()
        self.chat_view.load_messages(chat.messages)
        self._update_header()
        self._refresh_side()
        self._highlight_current()
        self._refresh_pins()

    # ================= Spracheingabe =================
    def _mic_clicked(self) -> None:
        from .. import speech
        if self._recorder is not None:          # läuft -> stoppen und erkennen
            self._mic_finish()
            return
        if not self.mic_btn.isEnabled():
            return
        s = self.store.settings
        size = s.diktat_modell or "small"
        if not speech.is_downloaded(size):
            mb, desc = speech.MODELS.get(size, (0, ""))
            if QMessageBox.question(
                    self, "Sprachmodell herunterladen",
                    f"Für die Spracheingabe wird einmalig das Sprachmodell „{size}“ ({desc}) benötigt – "
                    f"ca. {mb} MB von huggingface.co.\n\nDanach läuft die Erkennung komplett offline auf "
                    "deinem PC. Jetzt herunterladen?") != QMessageBox.Yes:
                return
            self._mic_busy("⏳ Modell lädt …", "Sprachmodell wird heruntergeladen – das dauert beim ersten Mal etwas.")
            run_bg(lambda report, stop_event: speech.TRANSCRIBER.load(size),
                   on_done=lambda dev: (self._mic_idle(), self.conn_label.setText(
                       f"🎤 Spracheingabe bereit ({'Grafikkarte' if dev == 'cuda' else 'Prozessor'})"),
                       self._mic_clicked()),
                   on_fail=lambda e: (self._mic_idle(), QMessageBox.warning(self, "Spracheingabe", e)))
            return
        try:
            self._recorder = speech.Recorder(s.diktat_mikrofon)
            self._recorder.start()
        except Exception as e:  # noqa: BLE001
            self._recorder = None
            QMessageBox.warning(self, "Mikrofon", f"Aufnahme nicht möglich:\n{e}")
            return
        # Modell schon während des Sprechens laden, damit die Erkennung danach schnell geht
        run_bg(lambda report, stop_event: speech.TRANSCRIBER.load(size), on_fail=lambda _e: None)
        self.mic_btn.setObjectName("micBtnRec")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self._mic_timer.start()
        self._mic_tick()

    def _mic_tick(self) -> None:
        from .. import speech
        r = self._recorder
        if r is None:
            return
        sec = int(r.seconds)
        bars = int(r.level * 5 + 0.5)
        self.mic_btn.setText(f"⏹ {sec // 60}:{sec % 60:02d} " + "●" * bars + "○" * (5 - bars))
        self.mic_btn.setToolTip("Aufnahme läuft – klicken (oder Strg+M) zum Beenden")
        if sec >= speech.MAX_SECONDS:
            self._mic_finish()

    def _mic_finish(self) -> None:
        from .. import speech
        self._mic_timer.stop()
        audio = self._recorder.stop() if self._recorder else None
        self._recorder = None
        if audio is None or audio.size < speech.SAMPLE_RATE * 0.3:
            self._mic_idle()
            return
        self._mic_busy("✍ erkenne …", "Sprache wird erkannt (lokal) …")
        size = self.store.settings.diktat_modell or "small"
        run_bg(lambda report, stop_event: speech.TRANSCRIBER.transcribe(audio, size),
               on_done=self._mic_text, on_fail=lambda e: (self._mic_idle(), QMessageBox.warning(self, "Spracheingabe", e)))

    def _mic_text(self, text: str) -> None:
        self._mic_idle()
        if not text:
            self.conn_label.setText("🎤 Nichts erkannt – bitte nochmal deutlicher sprechen.")
            return
        cur = self.input.toPlainText().rstrip()
        self.input.setPlainText(f"{cur} {text}".strip() if cur else text)
        c = self.input.textCursor()
        c.movePosition(c.MoveOperation.End)
        self.input.setTextCursor(c)
        self.input.setFocus()
        if self.store.settings.diktat_auto_senden and not self._busy():
            self.send_or_stop()

    def _mic_busy(self, text: str, tip: str) -> None:
        self.mic_btn.setEnabled(False)
        self.mic_btn.setText(text)
        self.mic_btn.setToolTip(tip)

    def _mic_idle(self) -> None:
        self.mic_btn.setEnabled(True)
        self.mic_btn.setObjectName("micBtn")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self.mic_btn.setText("🎤")
        self.mic_btn.setToolTip("<qt><b>Spracheingabe</b> (Strg+M)<br>Klicken, sprechen, nochmal klicken – der Text "
                                "erscheint im Eingabefeld. Die Erkennung läuft komplett lokal auf deinem PC.</qt>")

    # ================= Antwort-Aktionen =================
    def _fork_chat(self, index: int) -> None:
        """Neuer Chat mit dem Verlauf bis einschließlich dieser Antwort."""
        import copy
        cat, chat = self.current_category(), self.current_chat()
        if self._busy() or not cat or not chat:
            return
        new = Chat(title=f"⤮ {chat.title}"[:60], messages=copy.deepcopy(chat.messages[:index + 1]))
        for m in new.messages:
            m.pop("pinned", None)
        cat.chats.append(new)
        self.store.save()
        self._rebuild_tree()
        self.open_chat(cat.id, new.id)
        self.chat_view.add_notice(f"Abgezweigt aus „{chat.title}“ – der Original-Chat bleibt unverändert. "
                                  "Schreib hier weiter, um eine andere Richtung auszuprobieren.")
        self.input.setFocus()

    def _toggle_pin(self, index: int, on: bool) -> None:
        chat = self.current_chat()
        if not chat or index >= len(chat.messages):
            return
        if on:
            chat.messages[index]["pinned"] = True
        else:
            chat.messages[index].pop("pinned", None)
        self.store.save()
        self._refresh_pins()

    def _refresh_pins(self) -> None:
        while self.pins_layout.count():
            w = self.pins_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        chat = self.current_chat()
        pins = [(i, m) for i, m in enumerate(chat.messages) if m.get("pinned")] if chat else []
        self.pins_bar.setVisible(bool(pins))
        if not pins:
            return
        lbl = QLabel("📌 Angeheftet:")
        lbl.setObjectName("muted")
        self.pins_layout.addWidget(lbl)
        for i, m in pins[-6:]:
            from .chat_view import _plain
            text = " ".join(_plain(m.get("content") or "").split())
            b = QPushButton((text[:38] + "…") if len(text) > 38 else text)
            b.setObjectName("chip")
            b.setToolTip(text[:400])
            b.clicked.connect(lambda _=False, idx=i: self.chat_view.scroll_to_index(idx))
            self.pins_layout.addWidget(b)
        self.pins_layout.addStretch(1)

    def rename_chat(self, cat_id: str, chat_id: str) -> None:
        chat = self.store.chat(cat_id, chat_id)
        if not chat:
            return
        title, ok = QInputDialog.getText(self, "Chat umbenennen", "Titel:", text=chat.title)
        if ok and title.strip():
            chat.title = title.strip()
            self.store.save()
            self._rebuild_tree()
            self._update_header()

    def delete_chat(self, cat_id: str, chat_id: str) -> None:
        cat = self.store.category(cat_id)
        chat = self.store.chat(cat_id, chat_id)
        if not cat or not chat or self._busy():
            return
        if QMessageBox.question(self, "Chat löschen", f"„{chat.title}“ löschen?") != QMessageBox.Yes:
            return
        cat.chats.remove(chat)
        self.store.save()
        if self.current_chat_id == chat_id:
            self.select_category(cat_id)
        self._rebuild_tree()

    def current_chat(self) -> Chat | None:
        if self.current_cat_id and self.current_chat_id:
            return self.store.chat(self.current_cat_id, self.current_chat_id)
        return None

    # ================= Kopfzeile / Modelle =================
    def _update_header(self) -> None:
        cat = self.current_category()
        chat = self.current_chat()
        if not cat:
            self.title_label.setText("Lokaler Agent")
            self.folder_label.setText("")
            self.open_folder_btn.setEnabled(False)
            return
        self.title_label.setText(f"{cat.name}  ›  {chat.title if chat else 'Neuer Chat'}")
        rights = (["lesen"] + (["schreiben"] if cat.allow_write else [])
                  + (["🖱 PC"] if cat.allow_computer else [])
                  + (["Befehle"] if cat.allow_commands else [])) if cat.folder else []
        if cat.allow_internet:
            rights.append("🌐 Internet")
        if cat.allow_musik:
            rights.append("🎵 Musik")
        if cat.allow_blender:
            rights.append("🧊 Blender")
        has_md = bool(cat.folder) and os.path.isfile(os.path.join(cat.folder, INSTRUCTION_FILE))
        info = f"📁 {cat.folder}" if cat.folder else "Kein Ordner zugewiesen"
        if rights:
            info += f"   ·   Rechte: {', '.join(rights)}"
        if has_md:
            info += f"   ·   📄 {INSTRUCTION_FILE} aktiv"
        self.folder_label.setText(info)
        self.open_folder_btn.setEnabled(bool(cat.folder))

    def _refresh_models(self) -> None:
        self.conn_label.setText("Verbinde …")
        self.model_loader.load(self.store.settings.base_url, self.store.settings.api_key)

    def _on_models(self, models: list, err: str) -> None:
        s = self.store.settings
        self.model_combo.clear()
        if err:
            self.conn_label.setText("⚠ Kein Server erreichbar.\n" + s.base_url)
            self.conn_label.setToolTip(err)
            if s.model:
                self.model_combo.addItem(s.model)
            return
        self.conn_label.setText(f"● Verbunden · {len(models)} Modell(e)")
        self.conn_label.setToolTip(s.base_url)
        self.model_combo.addItems(models)
        if s.model in models:
            self.model_combo.setCurrentText(s.model)
        elif models:
            s.model = models[0]
            self.model_combo.setCurrentIndex(0)
            self.store.save_settings()

    def _model_chosen(self, _idx: int) -> None:
        self.store.settings.model = self.model_combo.currentText()
        self.store.save_settings()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self, self.store.settings)
        if dlg.exec():
            dlg.apply_to(self.store.settings)
            self.store.save_settings()
            self.chat_view.speaker.configure(self.store.settings.tts_stimme, self.store.settings.tts_tempo)
            self._apply_base_url()
            self._refresh_models()
            self._refresh_side()

    def _show_welcome(self) -> None:
        self.current_cat_id = self.current_chat_id = None
        self.chat_view.clear()
        self.chat_view.add_empty_state("—", "")
        self.chat_view.add_assistant(
            "### Willkommen!\n"
            "1. Lege links ein **Projekt** an und weise ihm einen **Ordner** zu.\n"
            "2. Wähle oben rechts dein **lokales Modell** (z.B. über Ollama).\n"
            "3. Stelle deine Frage – der Agent kann die Dateien im Ordner lesen und bearbeiten.")
        self._update_header()

    # ================= Senden / Agent =================
    def _busy(self) -> bool:
        return self.worker is not None

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if hat_bilder(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:  # noqa: N802
        if hat_bilder(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        if hat_bilder(e.mimeData()):
            self.bild_leiste.aus_mime(e.mimeData())
            e.acceptProposedAction()
            self.input.setFocus()

    def send_or_stop(self) -> None:
        card = self.chat_view.pending_question() if self._busy() else None
        if card is not None:
            text = self.input.toPlainText().strip()
            if text:
                self.input.clear()
                card._answer(text)
                return
        if self._busy():
            self.worker.stop()
            self.send_btn.setEnabled(False)
            self.send_btn.setText("Stoppe …")
            return
        text = self.input.toPlainText().strip()
        if not text and not self.bild_leiste.pfade:
            return
        text = text or "Sieh dir das Bild an und beschreibe, was du siehst."
        cat = self.current_category()
        if not cat:
            QMessageBox.information(self, "Projekt", "Bitte zuerst ein Projekt anlegen.")
            self.new_category()
            return
        chat = self.current_chat()
        if chat is None:
            if self.chat_view.layout_.count() > 1:
                self.chat_view.clear()
            chat = Chat(title=text.splitlines()[0][:50])
            cat.chats.append(chat)
            self.current_chat_id = chat.id
        self.input.clear()
        bilder = self.bild_leiste.nehmen()

        chat.messages.append({"role": "user", "content": text, "ts": time.time(), **({"bilder": bilder} if bilder else {})})
        chat.updated = time.time()
        self.store.save()
        self._rebuild_tree()
        self._update_header()
        self.chat_view.add_user(text, bilder)
        self._start_agent(cat, chat)

    def _start_agent(self, cat: Category, chat: Chat) -> None:
        self._bubbles_before = len(self.chat_view.assistant_bubbles)
        self.thread = QThread(self)
        self.worker = AgentWorker(self.store.settings, cat, chat.messages, self.store.categories, chat.title)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)

        # Nur gebundene Methoden von QObjects verbinden -> Aufruf im GUI-Thread (queued)
        self._target = (cat.id, chat.id)
        self.worker.step_started.connect(self.chat_view.stream_begin)
        self.worker.token.connect(self.chat_view.stream_token)
        self.worker.tool_started.connect(self._on_tool_started)
        self.worker.tool_finished.connect(self.chat_view.set_tool_result)
        self.worker.message_added.connect(self._persist)
        self.worker.error.connect(self.chat_view.add_error)
        self.worker.notice.connect(self.chat_view.add_notice)
        self.worker.reasoning.connect(self.chat_view.stream_reasoning)
        self.worker.question.connect(self._on_question)
        self.worker.pc_active.connect(self._on_pc_active)
        self.worker.screenshot.connect(self.chat_view.add_image)
        self.worker.context_breakdown.connect(self.context_panel.update_breakdown)
        self.worker.context_info.connect(self._on_context)
        self.worker.finished.connect(self._agent_done)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)

        self.send_btn.setText("Stopp")
        self.thread.start()

    def _toggle_context_panel(self, on: bool) -> None:
        self.right_tabs.setVisible(on)
        self.store.settings.show_context_panel = on
        self.store.save_settings()
        if on:
            self._refresh_side()

    def _refresh_side(self) -> None:
        if not self.right_tabs.isVisible():
            return
        if self.right_tabs.currentWidget() is self.knowledge_panel:
            chat = self.current_chat()
            self.knowledge_panel.refresh(self.store.categories, self.current_category(),
                                         bool(chat and chat.messages))
        else:
            self._refresh_context_panel()

    def _handover(self) -> None:
        chat = self.current_chat()
        if self._busy() or not chat or not chat.messages:
            return
        self.show_chat_page()
        self.input.setPlainText(knowledge.HANDOVER_PROMPT)
        self.send_or_stop()

    def _cleanup_knowledge(self, report: list) -> None:
        cat = self.current_category()
        if self._busy() or not cat:
            return
        self.select_category(cat.id)  # eigener, neuer Chat für die Pflege
        self.input.setPlainText(knowledge.cleanup_prompt(report))
        self.send_or_stop()

    def _on_pc_active(self, on: bool) -> None:
        """Während der PC-Steuerung: App minimieren, kleine Steuerleiste zeigen."""
        if not hasattr(self, "pc_overlay"):
            self.pc_overlay = PcOverlay()
            self.pc_overlay.stop_requested.connect(self._pc_stop)
            self.pc_overlay.answered.connect(self._pc_answer)
            self.worker_status_hook = True
        self._pc_mode = on
        if on:
            self.pc_overlay.start()
            if self.worker is not None:
                self.worker.tool_started.connect(self._pc_status)
            self.showMinimized()
        else:
            self.pc_overlay.hide()
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _pc_status(self, _cid: str, desc: str) -> None:
        if getattr(self, "_pc_mode", False):
            self.pc_overlay.set_status(desc)

    def _pc_stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
        self.pc_overlay.set_status("Wird gestoppt …")

    def _pc_answer(self, text: str) -> None:
        card = self.chat_view.pending_question()
        if card is not None:
            card._answer(text)  # markiert die Karte im Chat und gibt die Antwort an den Agenten
        elif self.worker is not None:
            self.worker.provide_answer(text)

    def _on_question(self, call_id: str, question: str, options: list) -> None:
        if getattr(self, "_pc_mode", False):
            self.pc_overlay.ask(question, options)
        self.chat_view.add_question(call_id, question, options)
        self.send_btn.setText("Antworten")
        self.input.setPlaceholderText("Antwort auf die Rückfrage schreiben … (oder oben eine Möglichkeit anklicken)")
        self.input.setFocus()

    def _on_question_answered(self, call_id: str, text: str) -> None:
        if self.worker is not None:
            self.worker.provide_answer(text)
        self.send_btn.setText("Stopp")
        self.input.setPlaceholderText("Nachricht an den Agent …  (Enter = senden, Shift+Enter = neue Zeile)")

    def _refresh_context_panel(self) -> None:
        """Kontext-Aufschlüsselung für den aktuell offenen Chat (ohne laufenden Agenten)."""
        if self._busy() or not self.right_tabs.isVisible():
            return
        cat = self.current_category()
        if not cat:
            self.context_panel.clear("Wähle ein Projekt oder einen Chat.")
            return
        from .. import blender as blender3d
        from ..agent import all_tools, build_system_parts, connect_musik, strip_for_send
        from ..tools import Toolbox
        settings = self.store.settings
        chat = self.current_chat()
        msgs = strip_for_send(chat.messages) if chat else []
        toolbox = Toolbox(cat.folder, cat.allow_write, cat.allow_commands, cat.allow_internet)

        def job(report, stop_event):
            musik, musik_fehler = connect_musik(cat)   # Netzwerk -> nicht im GUI-Thread
            blender, blender_fehler = blender3d.connect(cat)
            parts = build_system_parts(settings, cat, toolbox, self.store.categories, msgs, musik, musik_fehler,
                                       blender3d.system_text(blender, blender_fehler))
            tools = all_tools(toolbox, bool(getattr(settings, "autonom", False)), musik, blender)
            if ollama.is_ollama_url(settings.base_url) and settings.model:
                n, why = context.resolve_num_ctx(settings, ollama.root_from_base(settings.base_url))
                if blender is not None:
                    n, why = blender3d.kontext(settings, n, why)
            else:
                n, why = 0, "Kontextgröße legt der Server fest."
            sent = [{"role": "system", "content": ""}] + msgs
            if n:
                sent, _notes = context.fit_messages(
                    [{"role": "system", "content": "\n\n".join(t for _k, t in parts)}] + msgs, tools, n)
            return context.breakdown(parts, tools, sent, len(msgs) + 1, n, why)

        run_bg(job, on_done=self.context_panel.update_breakdown, on_fail=lambda _e: None)

    def _on_context(self, used: int, num_ctx: int, why: str) -> None:
        from ..context import fmt_k
        if not num_ctx:
            self.ctx_label.setText(f"Kontext: {used:,} Tokens".replace(",", "."))
            self.ctx_bar.setValue(0)
            return
        pct = used / num_ctx * 100
        used_txt = "–" if not used else f"{used:,}".replace(",", ".")
        self.ctx_label.setText(f"Kontext: {used_txt} / {fmt_k(num_ctx)}" + (f"  ({pct:.0f} %)" if used else ""))
        self.ctx_bar.setValue(int(min(pct, 100) * 10))
        level = "high" if pct >= 75 else "mid" if pct >= 50 else "low"
        if self.ctx_bar.property("level") != level:
            self.ctx_bar.setProperty("level", level)
            self.ctx_bar.style().unpolish(self.ctx_bar)
            self.ctx_bar.style().polish(self.ctx_bar)
        self.ctx_label.setToolTip(tip("kontext_meter") + f"<br><br><i>{why}</i>")

    def _on_tool_started(self, call_id: str, description: str) -> None:
        self.chat_view.stream_end()
        self.chat_view.add_tool(call_id, description)

    def _persist(self, msg: dict) -> None:
        chat = self.store.chat(*self._target)
        if chat is None:
            return
        chat.messages.append(msg)
        chat.updated = time.time()
        self.store.save()

    def _agent_done(self) -> None:
        self.chat_view.stream_end()
        # Aktionsleiste unter die fertige Antwort setzen
        chat = self.store.chat(*self._target) if getattr(self, "_target", None) else None
        if chat and self.current_chat() is chat and len(self.chat_view.assistant_bubbles) > self._bubbles_before:
            idx = max((i for i, m in enumerate(chat.messages)
                       if m.get("role") == "assistant" and (m.get("content") or "").strip()), default=-1)
            if idx >= 0:
                self.chat_view.attach_actions(self.chat_view.assistant_bubbles[-1], idx, chat.messages[idx])
        if self.worker:
            self.worker.deleteLater()
        self.worker = None
        self.thread = None
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Senden")
        if self.right_tabs.currentWidget() is self.knowledge_panel:
            self._refresh_side()
        self.input.setFocus()

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.worker:
            self.worker.stop()
        if self.thread:
            self.thread.quit()
            self.thread.wait(3000)
        super().closeEvent(e)
