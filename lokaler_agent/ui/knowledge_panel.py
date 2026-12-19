"""Reiter „Wissen“ im rechten Panel: Wegweiser, Wissens-Dateien, Selbstpflege-Hinweise."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .. import knowledge, plattform
from ..storage import Category
from .bg import run_bg
from .help import HELP, InfoIcon

HELP["wissen_panel"] = (
    "Wissen – das Gedächtnis des Agenten",
    "Wissen wird als <b>.md-Dateien</b> abgelegt, mit zwei Wegweisern:<br>"
    "• <b>Hauptverzeichnis</b>: allgemeines Wissen + alle Projekte<br>"
    "• <b>Wegweiser des Projekts</b>: „Wenn du X suchst → Projekt/datei.md“<br><br>"
    "Nur die Wegweiser werden immer mitgeschickt (wenig Platz). Die Dateien liest der Agent "
    "<b>gezielt</b>, wenn er sie braucht – auch aus anderen Projekten.<br><br>"
    "Speichern und Löschen musst du bestätigen. Die Wegweiser baut die App automatisch.")
HELP["wissen_pflege"] = (
    "Selbstpflege",
    "Die App prüft automatisch (ohne KI, sofort):<br>"
    f"• zu große Dateien (&gt; {knowledge.FILE_MAX_TOKENS} Tokens)<br>"
    "• fast gleiche Titel (doppelt?)<br>"
    f"• Stand älter als {knowledge.STALE_DAYS} Tage (veraltet?)<br>"
    f"• nie gelesen und älter als {knowledge.UNUSED_DAYS} Tage (überflüssig?)<br>"
    "• fehlende Beschreibung (Wegweiser ungenau)<br>"
    f"• Wegweiser zu lang (&gt; {knowledge.INDEX_MAX_TOKENS} Tokens)<br><br>"
    "<b>🧹 Aufräumen</b> startet einen Chat, in dem der Agent genau diese Punkte bereinigt – "
    "jede Änderung bestätigst du.")


def _muted(text: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return lbl


def _section(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("sectionTitle")
    return lbl


class _EntryRow(QFrame):
    def __init__(self, e: knowledge.Entry) -> None:
        super().__init__()
        self.setObjectName("kbRow")
        self.setCursor(Qt.PointingHandCursor)
        self.path = e.path
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 6)
        v.setSpacing(1)
        t = QLabel(f"<b>{e.title}</b>")
        t.setWordWrap(True)
        t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(t)
        v.addWidget(_muted(e.description))
        reads = f"{e.reads}× gelesen" if e.reads else "noch nie gelesen"
        v.addWidget(_muted(f"{e.address} · Stand {e.stand} · {e.tokens} Tokens · {reads}"))
        self.setToolTip(f"Klicken zum Öffnen im Editor\n{e.path}")

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        if self.path.is_file():
            plattform.oeffnen(str(self.path))


class KnowledgePanel(QScrollArea):
    handover_requested = Signal()
    cleanup_requested = Signal(list)   # Prüfbericht

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("contextBody")
        body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("Wissen")
        title.setObjectName("chatTitle")
        head.addWidget(title)
        head.addWidget(InfoIcon("wissen_panel"))
        head.addStretch(1)
        v.addLayout(head)

        self.handover_btn = QPushButton("📝 Wissen aus diesem Chat sichern")
        self.handover_btn.setToolTip("Der Agent fasst diesen Chat zusammen (Fakten, Entscheidungen, Fundorte, "
                                     "Stand, offene Punkte) und legt es im Wissen ab – damit ein neuer Agent "
                                     "später ohne Vorwissen weiterarbeiten kann. Du bestätigst jedes Speichern.")
        self.handover_btn.clicked.connect(self.handover_requested.emit)
        v.addWidget(self.handover_btn)
        row = QHBoxLayout()
        self.cleanup_btn = QPushButton("🧹 Aufräumen")
        self.cleanup_btn.setToolTip("Startet einen neuen Chat, in dem der Agent die Wissensablage dieses "
                                    "Projekts pflegt: kürzen, zusammenführen, Veraltetes korrigieren.")
        self.cleanup_btn.clicked.connect(lambda: self.cleanup_requested.emit(self._report))
        folder_btn = QPushButton("📂 Ordner")
        folder_btn.setToolTip("Wissensordner dieses Projekts im Explorer öffnen")
        folder_btn.clicked.connect(self._open_folder)
        main_btn = QPushButton("🗺 Übersicht")
        main_btn.setToolTip("Den Haupt-Wegweiser (INDEX.md über alle Projekte) öffnen")
        main_btn.clicked.connect(lambda: plattform.oeffnen(str(knowledge.global_dir() / knowledge.INDEX)))
        for b in (self.handover_btn, self.cleanup_btn, folder_btn, main_btn):
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)  # dürfen schmaler werden
        for b in (self.cleanup_btn, folder_btn, main_btn):
            b.setStyleSheet("padding: 6px 4px;")
            row.addWidget(b)
        v.addLayout(row)

        ph = QHBoxLayout()
        ph.addWidget(_section("Selbstpflege"))
        ph.addWidget(InfoIcon("wissen_pflege"))
        ph.addStretch(1)
        v.addLayout(ph)
        self.health_box = QVBoxLayout()
        v.addLayout(self.health_box)

        self.cat_title = _section("Dieses Projekt")
        v.addWidget(self.cat_title)
        self.cat_box = QVBoxLayout()
        self.cat_box.setSpacing(6)
        v.addLayout(self.cat_box)

        v.addWidget(_section("Allgemein (alle Projekte)"))
        self.global_box = QVBoxLayout()
        self.global_box.setSpacing(6)
        v.addLayout(self.global_box)
        v.addWidget(_muted("Tipp: Sag dem Agenten einfach „Merk dir …“ – er schlägt dann vor, es abzulegen. "
                           "Allgemeines (z.B. über dich) landet im Bereich „Allgemein“."))
        v.addStretch(1)

        self.categories: list[Category] = []
        self.cat: Category | None = None
        self._report: list[dict] = []

    # ------------------------------------------------------------------
    def _open_folder(self) -> None:
        if self.cat:
            d = knowledge.category_dir(self.cat)
            plattform.oeffnen(str(d))

    @staticmethod
    def _clear(box: QVBoxLayout) -> None:
        while box.count():
            w = box.takeAt(0).widget()
            if w:
                w.deleteLater()

    def refresh(self, categories: list[Category], cat: Category | None, chat_has_messages: bool) -> None:
        self.categories, self.cat = categories, cat
        self.handover_btn.setEnabled(bool(cat) and chat_has_messages)
        self.cleanup_btn.setEnabled(bool(cat))

        def job(report, stop_event):
            kb = knowledge.KnowledgeBase(categories)
            kb.rebuild()  # Selbstpflege Stufe 1: Wegweiser immer aktuell halten
            cat_entries = (knowledge.entries(knowledge.category_dir(cat, create=False), knowledge.slug(cat.name))
                           if cat else [])
            glob = knowledge.entries(knowledge.global_dir(), knowledge.GLOBAL)
            health = (kb.health(cat) if cat else []) + kb.health(None)
            return cat_entries, glob, health

        run_bg(job, on_done=self._show, on_fail=lambda e: self._show(([], [], [{"text": f"Fehler: {e}"}])))

    def _show(self, data) -> None:
        cat_entries, glob, health = data
        self._report = health
        self.cat_title.setText(f"Projekt: {self.cat.name}" if self.cat else "Dieses Projekt")
        for box in (self.cat_box, self.global_box, self.health_box):
            self._clear(box)
        if health:
            for h in health:
                lbl = QLabel("• " + h["text"])
                lbl.setObjectName("noticeLabel")
                lbl.setWordWrap(True)
                lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                self.health_box.addWidget(lbl)
            self.cleanup_btn.setText(f"🧹 Aufräumen ({len(health)})")
        else:
            self.health_box.addWidget(_muted("✓ Alles in Ordnung – Wegweiser aktuell, keine Auffälligkeiten."))
            self.cleanup_btn.setText("🧹 Aufräumen")
        if not cat_entries:
            self.cat_box.addWidget(_muted("Noch kein Wissen in diesem Projekt."))
        for e in cat_entries:
            self.cat_box.addWidget(_EntryRow(e))
        if not glob:
            self.global_box.addWidget(_muted("Noch kein allgemeines Wissen."))
        for e in glob:
            self.global_box.addWidget(_EntryRow(e))
