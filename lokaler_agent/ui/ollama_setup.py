"""Einrichtungs-Dialog: Ollama fehlt -> herunterladen & installieren (oder Download-Seite öffnen)."""
from __future__ import annotations

import os
import time
import webbrowser

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
)

from .. import ollama, plattform
from .bg import run_bg


class OllamaSetupDialog(QDialog):
    """Zeigt sich beim Start, wenn Ollama nicht installiert ist (oder nicht startet)."""

    def __init__(self, parent, root: str, reason: str = "missing") -> None:
        super().__init__(parent)
        self.root = root
        self.task = None
        self.setWindowTitle("Ollama einrichten")
        self.setMinimumWidth(560)

        v = QVBoxLayout(self)
        v.setSpacing(12)
        title = QLabel("Ollama wird benötigt")
        title.setObjectName("chatTitle")
        v.addWidget(title)

        if reason == "missing":
            text = ("Ollama ist auf diesem PC <b>nicht installiert</b>.<br><br>"
                    "Ollama ist ein kostenloses Programm, das die KI-Modelle auf deinem PC ausführt – "
                    "quasi der <b>Motor</b> dieser App. Es läuft unauffällig im Hintergrund "
                    "(Symbol unten rechts in der Taskleiste).<br><br>"
                    "Die App kann Ollama jetzt für dich herunterladen (ca. 2 GB) und den Installer starten. "
                    "Im Installer nur auf <b>Install</b> klicken.")
            if not plattform.WIN:
                text = ("Ollama ist auf diesem PC <b>nicht installiert</b>. Es ist der <b>Motor</b> dieser App und führt "
                        "die KI-Modelle aus.<br><br>Unter Arch Linux im Terminal:<br>"
                        "<code>sudo pacman -S ollama-cuda</code> (NVIDIA), <code>ollama-rocm</code> (AMD) "
                        "oder <code>ollama</code> (nur Prozessor)<br>"
                        "<code>sudo systemctl enable --now ollama</code><br><br>Danach die App neu starten.")
        else:
            text = ("Ollama ist installiert, ließ sich aber <b>nicht automatisch starten</b>.<br><br>"
                    + ("Starte Ollama bitte über das Startmenü oder installiere es neu." if plattform.WIN else
                       "Im Terminal: <code>sudo systemctl enable --now ollama</code>"))
        info = QLabel(text)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)
        v.addWidget(info)

        self.progress = QProgressBar()
        self.progress.setObjectName("dlBar")
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        v.addWidget(self.progress)
        v.addWidget(self.status)

        self.dont_ask = QCheckBox("Beim Start nicht mehr nachfragen")
        v.addWidget(self.dont_ask)

        row = QHBoxLayout()
        row.addStretch(1)
        later = QPushButton("Später")
        later.clicked.connect(self.reject)
        page = QPushButton("Download-Seite öffnen ↗")
        page.clicked.connect(lambda: webbrowser.open(ollama.DOWNLOAD_PAGE))
        row.addWidget(later)
        row.addWidget(page)
        if reason == "missing" and plattform.WIN:
            self.install_btn = QPushButton("Herunterladen && installieren")
            self.install_btn.setObjectName("primary")
            self.install_btn.clicked.connect(self._install)
            row.addWidget(self.install_btn)
        v.addLayout(row)

    # ---------------------------------------------------------------- Installation
    def _install(self) -> None:
        self.install_btn.setEnabled(False)
        self.progress.show()
        self.status.setText("Lade Ollama-Installer von ollama.com …")
        self.task = run_bg(lambda report, stop_event: ollama.download_installer(
                               lambda d, t: report((d, t)), stop_event),
                           on_progress=self._dl_progress, on_done=self._run_installer, on_fail=self._failed)

    def _dl_progress(self, p) -> None:
        done, total = p
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done / total * 1000))
            self.status.setText(f"Lade Installer … {done / 1e6:.0f} / {total / 1e6:.0f} MB")
        else:
            self.progress.setRange(0, 0)
            self.status.setText(f"Lade Installer … {done / 1e6:.0f} MB")

    def _run_installer(self, path: str) -> None:
        self.progress.setRange(0, 0)
        self.status.setText("Installer gestartet – bitte im Installationsfenster auf „Install“ klicken. "
                            "Ich warte, bis Ollama läuft …")
        plattform.oeffnen(path)
        self.task = run_bg(self._wait_running, on_done=self._installed, on_fail=self._failed)

    def _wait_running(self, report, stop_event) -> bool:
        for _ in range(60 * 15):  # bis zu 15 Minuten
            if stop_event.is_set():
                return False
            if ollama.is_running(self.root):
                return True
            time.sleep(1)
        return False

    def _installed(self, ok: bool) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        if ok:
            self.status.setText("✓ Ollama läuft! Als Nächstes lädst du auf der Seite „Modelle“ ein Modell herunter.")
            QTimer.singleShot(1500, self.accept)
        else:
            self.status.setText("Ollama läuft noch nicht. Falls die Installation fertig ist: App neu starten.")
            self.install_btn.setEnabled(True)

    def _failed(self, err: str) -> None:
        self.progress.hide()
        self.status.setText(f"⚠ {err}\nAlternativ über „Download-Seite öffnen“ selbst installieren.")
        self.install_btn.setEnabled(True)

    def reject(self) -> None:
        if self.task:
            self.task.cancel()
        super().reject()
