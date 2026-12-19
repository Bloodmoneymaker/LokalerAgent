"""Kleine Steuerleiste, solange der Agent den PC bedient.

Sie bleibt immer im Vordergrund (unten rechts), zeigt die aktuelle Aktion, fragt Bestätigungen ab
und hat einen Stopp-Knopf. Für Screenshots ist sie unsichtbar (Windows: WDA_EXCLUDEFROMCAPTURE),
damit der Agent sie weder sieht noch versehentlich anklickt.
"""
from __future__ import annotations

import ctypes

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

WDA_EXCLUDEFROMCAPTURE = 0x11


def exclude_from_capture(widget: QWidget) -> bool:
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), WDA_EXCLUDEFROMCAPTURE))
    except (AttributeError, OSError):
        return False


class PcOverlay(QFrame):
    stop_requested = Signal()
    answered = Signal(str)

    def __init__(self) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("pcOverlay")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(400)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        head = QHBoxLayout()
        title = QLabel("🖱  Agent steuert den PC")
        title.setObjectName("questionTitle")
        head.addWidget(title, 1)
        stop = QPushButton("⏹ Stopp")
        stop.setObjectName("primary")
        stop.clicked.connect(self.stop_requested.emit)
        head.addWidget(stop)
        v.addLayout(head)
        self.status = QLabel("Startet …")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        hint = QLabel("Not-Aus: Maus ganz in die Ecke oben links bewegen.")
        hint.setObjectName("muted")
        v.addWidget(hint)

        self.ask_box = QWidget()
        av = QVBoxLayout(self.ask_box)
        av.setContentsMargins(0, 6, 0, 0)
        self.question = QLabel("")
        self.question.setWordWrap(True)
        self.question.setTextFormat(Qt.MarkdownText)
        av.addWidget(self.question)
        self.btn_row = QVBoxLayout()
        av.addLayout(self.btn_row)
        self.free = QLineEdit()
        self.free.setPlaceholderText("oder eigene Antwort …")
        self.free.returnPressed.connect(lambda: self.free.text().strip() and self._answer(self.free.text().strip()))
        av.addWidget(self.free)
        self.ask_box.hide()
        v.addWidget(self.ask_box)

    # ------------------------------------------------------------------
    def start(self) -> None:
        self.ask_box.hide()
        self.status.setText("Startet …")
        self.adjustSize()
        self._place()
        self.show()
        exclude_from_capture(self)

    def _place(self) -> None:
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(geo.right() - self.width() - 16, geo.bottom() - self.height() - 16)

    def set_status(self, text: str) -> None:
        self.status.setText(text)
        self._place()

    def ask(self, question: str, options: list[str]) -> None:
        while self.btn_row.count():
            w = self.btn_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.question.setText(question)
        for opt in options:
            b = QPushButton(opt.replace("&", "&&"))
            b.setObjectName("optionBtn")
            b.clicked.connect(lambda _=False, o=opt: self._answer(o))
            self.btn_row.addWidget(b)
        self.free.clear()
        self.ask_box.show()
        self._place()
        self.raise_()
        self.activateWindow()  # damit Tastatur-Eingaben im Antwortfeld ankommen

    def _answer(self, text: str) -> None:
        self.ask_box.hide()
        self.set_status(f"Antwort: {text}")
        self.answered.emit(text)

    def clear_question(self) -> None:
        self.ask_box.hide()
        self._place()
