"""Rechte Seitenleiste: Woraus besteht der Kontext gerade? Mit Erklärungen."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ..context import SEGMENTS, fmt_k
from .help import InfoIcon, HELP


def _num(n: int) -> str:
    return f"{n:,}".replace(",", ".")


class StackedBar(QWidget):
    """Horizontaler Balken aus farbigen Abschnitten."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(14)
        self.parts: list[tuple[int, str]] = []
        self.total = 1

    def set_parts(self, parts: list[tuple[int, str]], total: int) -> None:
        self.parts, self.total = parts, max(1, total)
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 5, 5)
        p.setClipPath(clip)
        p.fillRect(r, QColor("#3a3936"))
        x = r.left()
        for tokens, color in self.parts:
            w = r.width() * tokens / self.total
            if w <= 0:
                continue
            w = max(w, 2.0)
            p.fillRect(QRectF(x, r.top(), w, r.height()), QColor(color))
            x += w
        p.end()


class _Row(QWidget):
    def __init__(self, key: str) -> None:
        super().__init__()
        label, color, tip = SEGMENTS[key]
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{color}; font-size:12pt;" if key != "free" else "color:#6a6964; font-size:12pt;")
        h.addWidget(dot)
        name = QLabel(label)
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # darf schmaler werden
        name.setToolTip(f"<qt><b>{label}</b><br>{tip}</qt>")
        h.addWidget(name, 1)
        HELP[f"seg_{key}"] = (label, tip)
        h.addWidget(InfoIcon(f"seg_{key}"))
        self.value = QLabel("–")
        self.value.setObjectName("meterValue")
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value.setMinimumWidth(88)
        h.addWidget(self.value)

    def set(self, tokens: int, total: int) -> None:
        pct = tokens / total * 100 if total else 0
        self.value.setText(f"{_num(tokens)} · {pct:.0f} %" if total else _num(tokens))


class ContextPanel(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("contextPanel")
        self.setFixedWidth(360)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("contextBody")
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("Kontext")
        title.setObjectName("chatTitle")
        head.addWidget(title)
        HELP["ctx_panel"] = ("Kontext – das Kurzzeitgedächtnis",
                             "Bei <b>jeder</b> Nachricht bekommt das Modell alles hier Aufgeführte erneut "
                             "zu lesen: Anweisungen, Werkzeug-Beschreibungen, den bisherigen Chat und alle "
                             "gelesenen Inhalte. Was nicht hineinpasst, kann es nicht „sehen“.<br><br>"
                             "Die Zahlen sind <b>Tokens</b> (Wortstücke; 1.000 Tokens ≈ eine halbe bis eine "
                             "Seite Text). Nach jeder Antwort werden sie mit den echten Werten des Modells "
                             "abgeglichen.")
        head.addWidget(InfoIcon("ctx_panel"))
        head.addStretch(1)
        v.addLayout(head)

        self.total_label = QLabel("Noch keine Daten – schick eine Nachricht.")
        self.total_label.setWordWrap(True)
        self.total_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(self.total_label)
        self.bar = StackedBar()
        self.bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        v.addWidget(self.bar)
        self.source_label = QLabel("")
        self.source_label.setObjectName("muted")
        self.source_label.setWordWrap(True)
        self.source_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(self.source_label)

        sec = QLabel("Woraus besteht er?")
        sec.setObjectName("sectionTitle")
        v.addWidget(sec)
        self.rows: dict[str, _Row] = {}
        for key in SEGMENTS:
            r = _Row(key)
            self.rows[key] = r
            v.addWidget(r)

        sec = QLabel("Gelesene Inhalte")
        sec.setObjectName("sectionTitle")
        v.addWidget(sec)
        self.items_box = QVBoxLayout()
        self.items_box.setSpacing(4)
        v.addLayout(self.items_box)
        self.items_hint = QLabel("")
        self.items_hint.setObjectName("muted")
        self.items_hint.setWordWrap(True)
        self.items_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(self.items_hint)

        sec = QLabel("Gut zu wissen")
        sec.setObjectName("sectionTitle")
        v.addWidget(sec)
        tips = QLabel(
            "• <b>Neues Thema = neuer Chat.</b> Der alte Verlauf kostet sonst bei jeder Nachricht Platz "
            "und lenkt das Modell ab.<br>"
            "• <b>Wird es eng</b>, blendet die App ältere Datei-Inhalte gezielt aus (durchgestrichen). "
            "Der Agent kann sie bei Bedarf neu lesen.<br>"
            "• Das <b>Nachdenken</b> des Modells wird nicht erneut mitgeschickt und kostet keinen Platz.<br>"
            "• Ca. <b>ein Viertel</b> bleibt immer frei für die nächste Antwort.")
        tips.setObjectName("muted")
        tips.setWordWrap(True)
        tips.setTextFormat(Qt.RichText)
        tips.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        v.addWidget(tips)
        v.addStretch(1)
        self.clear()

    def clear(self, hint: str = "Noch keine Daten – schick eine Nachricht.") -> None:
        self.total_label.setText(hint)
        self.source_label.setText("")
        self.bar.set_parts([], 1)
        for r in self.rows.values():
            r.value.setText("–")
        self._set_items([], 0)

    def _set_items(self, items: list[dict], dropped: int) -> None:
        while self.items_box.count():
            w = self.items_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not items:
            self.items_hint.setText("Noch keine Dateien, Webseiten oder Suchergebnisse in diesem Chat.")
        else:
            active = sum(1 for i in items if not i["hidden"])
            self.items_hint.setText(f"{active} aktiv, {len(items) - active} ausgeblendet."
                                    + (f" {dropped} älteste Nachrichten entfernt." if dropped else ""))
        for it in items[-40:]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            lbl = QLabel(it["label"])
            lbl.setObjectName("itemLabel")
            lbl.setToolTip(it["label"] + ("\n(ausgeblendet, um Platz zu sparen)" if it["hidden"] else ""))
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            val = QLabel("ausgeblendet" if it["hidden"] else _num(it["tokens"]))
            val.setObjectName("muted")
            if it["hidden"]:
                f = lbl.font()
                f.setStrikeOut(True)
                lbl.setFont(f)
                lbl.setStyleSheet("color:#77756f;")
            h.addWidget(lbl, 1)
            h.addWidget(val)
            self.items_box.addWidget(row)

    def update_breakdown(self, b: dict) -> None:
        total = b["num_ctx"]
        used = b["used"]
        if total:
            pct = used / total * 100
            self.total_label.setText(f"<b>{_num(used)}</b> von {fmt_k(total)} Tokens belegt ({pct:.0f} %)")
        else:
            self.total_label.setText(f"<b>{_num(used)}</b> Tokens belegt")
        self.source_label.setText(("Echte Werte des Modells. " if b["real"] else "Schätzung. ") + b["why"])
        parts = [(s["tokens"], s["color"]) for s in b["segments"] if s["key"] != "free"]
        self.bar.set_parts(parts, total or max(1, used))
        for s in b["segments"]:
            self.rows[s["key"]].set(s["tokens"], total)
        if "free" not in {s["key"] for s in b["segments"]}:
            self.rows["free"].value.setText("–")
        self._set_items(b["items"], b["dropped"])
