"""„3D einrichten“: führt durch Blender, MCP-Add-on, ComfyUI und die TRELLIS-2-Modelle."""
from __future__ import annotations

import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
)

from .. import bild3d, einrichtung as ein
from .bg import run_bg


class Schritt(QFrame):
    def __init__(self, nr: int, titel: str) -> None:
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        kopf = QHBoxLayout()
        self.marke = QLabel("…")
        self.titel = QLabel(f"<b>{nr}. {titel}</b>")
        kopf.addWidget(self.marke)
        kopf.addWidget(self.titel, 1)
        v.addLayout(kopf)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setObjectName("muted")
        v.addWidget(self.text)
        self.knoepfe = QHBoxLayout()
        self.knoepfe.addStretch(1)
        v.addLayout(self.knoepfe)

    def setze(self, ok: bool, text: str, knoepfe: list[tuple[str, object, bool]] | None = None) -> None:
        self.marke.setText("✅" if ok else "⬜")
        self.text.setText(text)
        while self.knoepfe.count() > 1:
            w = self.knoepfe.takeAt(0).widget()
            if w:
                w.deleteLater()
        for beschr, aktion, haupt in (knoepfe or []):
            b = QPushButton(beschr)
            if haupt:
                b.setObjectName("primary")
            b.clicked.connect(aktion)
            self.knoepfe.insertWidget(self.knoepfe.count() - 1, b)


class EinrichtungDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("3D einrichten")
        self.setMinimumWidth(640)
        self.s: dict = {}
        self.dl = None
        v = QVBoxLayout(self)
        v.setSpacing(10)
        t = QLabel("3D-Funktionen einrichten")
        t.setObjectName("chatTitle")
        v.addWidget(t)
        k = QLabel("Damit der Agent in Blender bauen und Bilder in 3D-Modelle umwandeln kann, braucht es vier Dinge. "
                   "Die App prüft sie laufend und sagt dir, was als Nächstes dran ist. Ohne diese Teile läuft alles andere normal.")
        k.setWordWrap(True)
        v.addWidget(k)
        self.sb = Schritt(1, "Blender 5.1 oder neuer")
        self.sa = Schritt(2, "Blender-Add-on „MCP“")
        self.sc = Schritt(3, "ComfyUI")
        self.sm = Schritt(4, "TRELLIS-2-Modelle (ca. 9 GB)")
        for s in (self.sb, self.sa, self.sc, self.sm):
            v.addWidget(s)
        self.balken = QProgressBar()
        self.balken.setObjectName("dlBar")
        self.balken.setFixedHeight(8)
        self.balken.setTextVisible(False)
        self.balken.hide()
        self.info = QLabel("")
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        v.addWidget(self.balken)
        v.addWidget(self.info)
        fuss = QHBoxLayout()
        self.ergebnis = QLabel("")
        self.ergebnis.setWordWrap(True)
        fuss.addWidget(self.ergebnis, 1)
        neu = QPushButton("Erneut prüfen")
        neu.clicked.connect(self.pruefen)
        zu = QPushButton("Schließen")
        zu.clicked.connect(self.accept)
        fuss.addWidget(neu)
        fuss.addWidget(zu)
        v.addLayout(fuss)
        self.zeit = QTimer(self)
        self.zeit.timeout.connect(self.pruefen)
        self.zeit.start(6000)
        self._laeuft = False
        self.pruefen()

    # ---------------------------------------------------------------- Prüfung
    def pruefen(self) -> None:
        if self._laeuft or self.dl is not None:
            return
        self._laeuft = True
        run_bg(lambda report, stop_event: ein.status(), on_done=self._zeigen, on_fail=lambda e: setattr(self, "_laeuft", False))

    def _zeigen(self, s: dict) -> None:
        self._laeuft = False
        self.s = s
        win = ein.WIN
        # 1 Blender
        ver = s["blender_version"]
        if not s["blender"]:
            self.sb.setze(False, "Blender ist nicht installiert. Es ist kostenlos." + ("" if win else
                          f"<br>Im Terminal: <code>{ein.LINUX_BLENDER}</code>"),
                          [("Download-Seite öffnen", lambda: webbrowser.open(ein.SEITE_BLENDER), True)] if win else
                          [("Befehl kopieren", lambda: QApplication.clipboard().setText(ein.LINUX_BLENDER), True)])
        elif ver and ver < ein.BLENDER_MIN:
            self.sb.setze(False, f"Gefunden: Blender {ver[0]}.{ver[1]}. Das Add-on braucht mindestens 5.1. Bitte aktualisieren.",
                          [("Download-Seite öffnen", lambda: webbrowser.open(ein.SEITE_BLENDER), True)])
        else:
            self.sb.setze(True, f"Gefunden: Blender {'%d.%d' % ver if ver else ''}<br>{s['blender']}")
        # 2 Add-on
        if s["server"]:
            self.sa.setze(True, "Das Add-on läuft: Blender ist offen und der Server antwortet auf Port 9876.")
        elif s["addon"]:
            self.sa.setze(False, "Das Add-on ist installiert, aber Blender ist nicht offen oder der Server läuft nicht.<br>"
                                 "Blender öffnen. Der Server startet von selbst. Falls nicht: in Blender "
                                 "<b>Bearbeiten → Einstellungen → System → Netzwerk → Online-Zugriff erlauben</b> einschalten "
                                 "(sonst startet das Add-on nicht) und danach unter „Add-ons“ beim MCP-Eintrag den Server starten.")
        else:
            self.sa.setze(False, "Auf der Seite von Blender Lab steht ein Knopf „Install“. Zieh ihn bei geöffnetem Blender "
                                 "mit der Maus <b>zweimal</b> in das Blender-Fenster (erst wird die Quelle hinzugefügt, dann das Add-on). "
                                 "Danach in Blender <b>Bearbeiten → Einstellungen → System → Netzwerk → Online-Zugriff erlauben</b> "
                                 "einschalten. Das Add-on startet seinen Server dann selbst.",
                          [("Seite des Add-ons öffnen", lambda: webbrowser.open(ein.SEITE_ADDON), True)])
        # 3 ComfyUI
        if not s["comfy"]:
            if ein.WIN:
                self.sc.setze(False, "ComfyUI (Comfy Desktop) ist nicht gefunden. Installer herunterladen und ausführen, "
                                     "<b>einmal starten</b> und die Einrichtung dort bis zum Ende durchgehen (Grafikkarte NVIDIA wählen). "
                                     "Dann Comfy Desktop schließen. Die App startet es später selbst unsichtbar.",
                              [("Download-Seite öffnen", lambda: webbrowser.open(ein.SEITE_COMFY), True)])
            else:
                self.sc.setze(False, "ComfyUI nicht gefunden. Erwartet in <code>~/ComfyUI</code> mit eigenem <code>.venv</code> "
                                     "(anderer Ort: Umgebungsvariable <code>COMFYUI_DIR</code>). Im Terminal:<br>"
                                     "<code>" + ein.LINUX_COMFY.replace("\n", "<br>") + "</code>",
                              [("Befehle kopieren", lambda: QApplication.clipboard().setText(ein.LINUX_COMFY), True)])
        elif not s["comfy_knoten"]:
            self.sc.setze(False, "ComfyUI ist da, aber zu alt: Die TRELLIS-2-Knoten fehlen. Bitte ComfyUI aktualisieren "
                                 "(Comfy Desktop: Einstellungen → Update).")
        else:
            self.sc.setze(True, "ComfyUI gefunden, die TRELLIS-2-Knoten sind vorhanden.")
        # 4 Modelle
        fehlt = s["modelle_fehlen"]
        if self.dl is not None:
            pass
        elif not s["comfy"]:
            self.sm.setze(False, "Erst ComfyUI installieren (Schritt 3). Danach lädt die App die Modelle in dessen Modellordner.")
        elif not fehlt:
            self.sm.setze(True, "Alle Modelle sind vorhanden.")
        else:
            namen = ", ".join(m[1] for m in fehlt)
            self.sm.setze(False, f"Es fehlen {len(fehlt)} Dateien ({ein.gesamt_gb(fehlt):.1f} GB): {namen}<br>"
                                 f"Ziel: {s['modell_ordner']}<br>Quelle: huggingface.co (Comfy-Org). Ein abgebrochener Download "
                                 "geht beim nächsten Start dort weiter.",
                          [(f"Herunterladen ({ein.gesamt_gb(fehlt):.1f} GB)", self._start_download, True)])
        fertig = (s["blender"] and (not ver or ver >= ein.BLENDER_MIN) and s["addon"] and s["comfy"] and s["comfy_knoten"] and not fehlt)
        self.ergebnis.setText("✅ Alles bereit. Aktiviere im Projekt „🧊 Blender“ und ziehe ein Bild in den Chat." if fertig and s["server"] else
                              "✅ Alles installiert. Zum Arbeiten Blender öffnen." if fertig else "")

    # ---------------------------------------------------------------- Download
    def _start_download(self) -> None:
        fehlt = self.s.get("modelle_fehlen") or []
        ziel = Path(self.s["modell_ordner"])
        if QMessageBox.question(self, "Modelle herunterladen",
                                f"{len(fehlt)} Dateien, zusammen {ein.gesamt_gb(fehlt):.1f} GB, von huggingface.co nach:\n{ziel}\n\nJetzt herunterladen?") != QMessageBox.Yes:
            return
        self.sm.setze(False, "Lade herunter … Das Fenster kann offen bleiben, du kannst die App weiter benutzen.",
                      [("Abbrechen", self._abbrechen, False)])
        self.balken.setRange(0, 1000)
        self.balken.setValue(0)
        self.balken.show()
        self.dl = run_bg(lambda report, stop_event: ein.herunterladen(ziel, lambda n, a, g: report((n, a, g)), stop_event, fehlt),
                         on_progress=self._fortschritt, on_done=self._dl_fertig, on_fail=self._dl_fehler)

    def _fortschritt(self, p) -> None:
        name, fertig, gesamt = p
        self.balken.setValue(int(fertig / max(1, gesamt) * 1000))
        self.info.setText(f"{name} · {fertig / 1e9:.2f} von {gesamt / 1e9:.2f} GB")

    def _abbrechen(self) -> None:
        if self.dl:
            self.dl.cancel()

    def _dl_ende(self) -> None:
        self.dl = None
        self.balken.hide()
        self.info.setText("")
        self.pruefen()

    def _dl_fertig(self, _r) -> None:
        self._dl_ende()

    def _dl_fehler(self, e: str) -> None:
        self._dl_ende()
        QMessageBox.warning(self, "Download", e)

    def reject(self) -> None:
        if self.dl:
            if QMessageBox.question(self, "3D einrichten", "Der Download läuft noch. Abbrechen und schließen? "
                                    "Er geht später dort weiter, wo er aufgehört hat.") != QMessageBox.Yes:
                return
            self.dl.cancel()
        super().reject()

    def done(self, r: int) -> None:
        self.zeit.stop()
        super().done(r)
