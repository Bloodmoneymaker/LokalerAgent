"""Bilder an eine Chat-Nachricht hängen: hineinziehen, einfügen (Strg+V) oder auswählen."""
from __future__ import annotations

import os
import time
import uuid

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..paths import data_root

ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".jfif")
MAX_BILDER = 4
MAX_KANTE = 1280      # größer bringt dem Modell nichts und kostet nur Zeit


def _dateien(mime) -> list[str]:
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile() and u.toLocalFile().lower().endswith(ENDUNGEN)]


def hat_bilder(mime) -> bool:
    """Bilddateien oder ein kopiertes Bild? (Kopierter Text mit Vorschaubild, z.B. aus Word, bleibt Text.)"""
    return bool(_dateien(mime)) or (mime.hasImage() and not mime.hasText())  or (mime.hasImage() and mime.hasUrls())


def ablegen(bild: QImage) -> str:
    """Verkleinert, auf weißem Grund, als PNG im Datenordner – unabhängig davon, was mit dem Original passiert."""
    if max(bild.width(), bild.height()) > MAX_KANTE:
        bild = bild.scaled(MAX_KANTE, MAX_KANTE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    grund = QImage(bild.size(), QImage.Format_RGB32)
    grund.fill(Qt.white)
    p = QPainter(grund)
    p.drawImage(0, 0, bild)
    p.end()
    ordner = data_root() / "bilder" / time.strftime("%Y-%m-%d")
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / f"{time.strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
    if not grund.save(str(ziel)):
        raise OSError(f"Bild konnte nicht gespeichert werden: {ziel}")
    return str(ziel)


def laden(pfad: str) -> QImage:
    r = QImageReader(pfad)
    r.setAutoTransform(True)      # Handyfotos richtig herum
    return r.read()


class BildLeiste(QWidget):
    """Vorschau der angehängten Bilder über dem Eingabefeld; ✕ entfernt eins."""

    def __init__(self) -> None:
        super().__init__()
        self.pfade: list[str] = []
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(6, 0, 6, 0)
        self._lay.setSpacing(8)
        self._meldung = QLabel("")
        self._meldung.setObjectName("muted")
        self.hide()

    def aus_mime(self, mime) -> None:
        dateien = _dateien(mime)
        if dateien:
            self.dazu(dateien)
            return
        bild = QImage(mime.imageData())
        self._aufnehmen([("Zwischenablage", bild)])

    def auswaehlen(self) -> None:
        dateien, _f = QFileDialog.getOpenFileNames(self, "Bilder anhängen", "", "Bilder (" + " ".join("*" + e for e in ENDUNGEN) + ")")
        if dateien:
            self.dazu(dateien)

    def dazu(self, dateien: list[str]) -> None:
        self._aufnehmen([(os.path.basename(d), laden(d)) for d in dateien])

    def _aufnehmen(self, bilder: list[tuple[str, QImage]]) -> None:
        fehler = []
        for name, bild in bilder:
            if len(self.pfade) >= MAX_BILDER:
                fehler.append(f"Höchstens {MAX_BILDER} Bilder je Nachricht.")
                break
            if bild.isNull():
                fehler.append(f"{name} ist kein lesbares Bild.")
                continue
            try:
                self.pfade.append(ablegen(bild))
            except OSError as e:
                fehler.append(str(e))
        self._zeichnen(" ".join(fehler))

    def nehmen(self) -> list[str]:
        """Bilder für die Nachricht abholen und Leiste leeren"""
        p, self.pfade = self.pfade, []
        self._zeichnen()
        return p

    def _weg(self, pfad: str) -> None:
        if pfad in self.pfade:
            self.pfade.remove(pfad)
            try:
                os.remove(pfad)      # nur unsere verkleinerte Kopie, nie das Original
            except OSError:
                pass
        self._zeichnen()

    def _zeichnen(self, meldung: str = "") -> None:
        while self._lay.count():
            w = self._lay.takeAt(0).widget()
            if w is not None and w is not self._meldung:
                w.hide()
                w.deleteLater()
        for pfad in self.pfade:
            k = QWidget()
            v = QVBoxLayout(k)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(2)
            bild = QLabel()
            bild.setPixmap(QPixmap(pfad).scaled(96, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            weg = QPushButton("✕ entfernen")
            weg.setCursor(Qt.PointingHandCursor)
            weg.clicked.connect(lambda _c=False, p=pfad: self._weg(p))
            v.addWidget(bild)
            v.addWidget(weg)
            self._lay.addWidget(k)
        self._meldung.setText(meldung)
        self._meldung.setVisible(bool(meldung))
        self._lay.addWidget(self._meldung)
        self._lay.addStretch(1)
        self.setVisible(bool(self.pfade or meldung))
