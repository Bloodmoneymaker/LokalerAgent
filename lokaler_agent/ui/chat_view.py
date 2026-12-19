"""Chat-Verlauf: Nachrichten-Blasen, Werkzeug-Hinweise, Streaming."""
from __future__ import annotations

from .. import plattform
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QTextBrowser,
    QVBoxLayout, QWidget,
)

MAX_WIDTH = 820


class AutoText(QTextBrowser):
    """Textanzeige, deren Höhe exakt zum Inhalt passt.

    Ersetzt QLabel(wordWrap): QLabel berechnet bei Markdown/Zeilenumbruch seine Höhe oft für eine
    schmalere Breite und wird dadurch viel zu hoch – unter dem Text entsteht dann leerer Raum und der
    Chat steht „unten im Nichts“. Hier wird die Höhe immer aus dem Dokument bei der echten Breite berechnet.
    """

    def __init__(self, compact: bool = False) -> None:
        super().__init__()
        self.compact = compact  # Nutzer-Blase: nur so breit wie nötig
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setOpenExternalLinks(True)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet("QTextBrowser { background: transparent; border: none; padding: 0; }")
        self.document().setDocumentMargin(0)
        self.viewport().setAutoFillBackground(False)
        self.document().contentsChanged.connect(self._fit)

    def set_content(self, text: str, markdown: bool) -> None:
        if markdown:
            self.setMarkdown(text)
        else:
            self.setPlainText(text)
        self._fit()

    def _fit(self) -> None:
        doc = self.document()
        if self.compact:
            doc.setTextWidth(-1)
            ideal = int(doc.idealWidth()) + 4
            self.setMaximumWidth(max(40, ideal))
        width = self.viewport().width() if self.viewport().width() > 10 else self.width()
        doc.setTextWidth(max(10, width))
        h = int(doc.size().height()) + 2
        if self.height() != h:
            self.setFixedHeight(h)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()

    def wheelEvent(self, e) -> None:  # noqa: N802
        e.ignore()  # Mausrad an den Chat weitergeben (nicht im Textfeld „hängen bleiben“)


class MessageBubble(QFrame):
    def __init__(self, role: str, text: str = "") -> None:
        super().__init__()
        self.role = role
        self.setObjectName("userBubble" if role == "user" else "assistantBubble")
        self.label = AutoText(compact=(role == "user"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10) if role == "user" else lay.setContentsMargins(2, 4, 2, 4)
        lay.addWidget(self.label)
        self.text = ""
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self.text = text
        # Nutzertext nicht als Markdown interpretieren
        self.label.set_content(text, markdown=(self.role != "user"))


class ToolNote(QFrame):
    def __init__(self, description: str) -> None:
        super().__init__()
        self.setObjectName("toolNote")
        self.header = QPushButton()
        self.header.setObjectName("toolHeader")
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.clicked.connect(self.toggle)
        self.result = QPlainTextEdit()
        self.result.setObjectName("toolResult")
        self.result.setReadOnly(True)
        self.result.setMaximumHeight(220)
        self.result.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.addWidget(self.header)
        lay.addWidget(self.result)
        self.description = description
        self.done = False
        self._update_header()

    def _update_header(self) -> None:
        state = "▾" if self.result.isVisible() else "▸"
        icon = "✓" if self.done else "⏳"
        self.header.setText(f"{state}  {icon}  {self.description}")

    def set_result(self, text: str) -> None:
        self.done = True
        self.result.setPlainText(text)
        if text.startswith("FEHLER"):
            self.description = "⚠ " + self.description
        self._update_header()

    def toggle(self) -> None:
        self.result.setVisible(not self.result.isVisible())
        self._update_header()


class ThinkingNote(QFrame):
    """Aufklappbarer Block mit dem „Nachdenken“ des Modells."""

    def __init__(self, text: str = "", done: bool = False, seconds: float | None = None) -> None:
        super().__init__()
        self.setObjectName("thinkNote")
        self.started = time.time()
        self.header = QPushButton()
        self.header.setObjectName("toolHeader")
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setToolTip("Was das Modell vor seiner Antwort überlegt hat. Klicken zum Auf-/Zuklappen.\n"
                               "Hinweis: Viele Modelle denken auf Englisch nach, auch wenn sie Deutsch antworten.")
        self.header.clicked.connect(self.toggle)
        self.body = QPlainTextEdit()
        self.body.setObjectName("toolResult")
        self.body.setReadOnly(True)
        self.body.setMaximumHeight(240)
        self.body.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.addWidget(self.header)
        lay.addWidget(self.body)
        self.text = text
        self.done = done
        self.seconds = seconds
        self.body.setPlainText(text)
        self._update()

    def _update(self) -> None:
        arrow = "▾" if self.body.isVisible() else "▸"
        if self.done:
            sec = f" · {self.seconds:.0f} Sek." if self.seconds else ""
            self.header.setText(f"{arrow}  💭  Nachgedacht{sec}")
        else:
            self.header.setText(f"{arrow}  💭  Denkt nach …")

    def append(self, text: str) -> None:
        self.text += text
        self.body.setPlainText(self.text)
        self.body.verticalScrollBar().setValue(self.body.verticalScrollBar().maximum())

    def finish(self) -> None:
        if not self.done:
            self.done = True
            self.seconds = time.time() - self.started
            self._update()

    def toggle(self) -> None:
        self.body.setVisible(not self.body.isVisible())
        self._update()


class QuestionCard(QFrame):
    """Rückfrage des Agenten mit Antwort-Knöpfen und freiem Eingabefeld."""
    answered = Signal(str, str)  # call_id, Antwort

    def __init__(self, call_id: str, question: str, options: list[str], active: bool = True) -> None:
        super().__init__()
        self.setObjectName("questionCard")
        self.call_id = call_id
        self.is_answered = False
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        title = QLabel("❓  Rückfrage des Agenten")
        title.setObjectName("questionTitle")
        v.addWidget(title)
        q = QLabel(question)
        q.setWordWrap(True)
        q.setTextFormat(Qt.MarkdownText)
        q.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(q)
        self.buttons: list[QPushButton] = []
        for opt in options:
            b = QPushButton(opt.replace("&", "&&"))
            b.setObjectName("optionBtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, o=opt: self._answer(o))
            self.buttons.append(b)
            v.addWidget(b)
        row = QHBoxLayout()
        self.free = QLineEdit()
        self.free.setPlaceholderText("Eigene Antwort schreiben …" if options else "Deine Antwort …")
        self.free.returnPressed.connect(self._answer_free)
        self.send = QPushButton("Antworten")
        self.send.setObjectName("primary")
        self.send.clicked.connect(self._answer_free)
        row.addWidget(self.free, 1)
        row.addWidget(self.send)
        v.addLayout(row)
        self.result = QLabel("")
        self.result.setObjectName("muted")
        self.result.setWordWrap(True)
        self.result.hide()
        v.addWidget(self.result)
        if not active:
            self._lock()

    def _answer_free(self) -> None:
        text = self.free.text().strip()
        if text:
            self._answer(text)

    def _answer(self, text: str) -> None:
        if self.is_answered:
            return
        self.set_answered(text)
        self.answered.emit(self.call_id, text)

    def _lock(self) -> None:
        for b in self.buttons:
            b.setEnabled(False)
        self.free.setEnabled(False)
        self.send.setEnabled(False)

    def set_answered(self, text: str) -> None:
        self.is_answered = True
        self._lock()
        text = text.removeprefix("Antwort des Nutzers: ")
        self.result.setText(f"✓ Deine Antwort: {text}")
        self.result.show()
        self.free.hide()
        self.send.hide()
        for b in self.buttons:
            b.setProperty("chosen", b.text().replace("&&", "&") == text)
            b.style().unpolish(b)
            b.style().polish(b)

    def set_unanswered(self) -> None:
        self.is_answered = True
        self._lock()
        self.result.setText("Nicht beantwortet.")
        self.result.show()


class ImageNote(QFrame):
    """Screenshot im Chat: Vorschau, Klick öffnet das Bild in voller Größe."""

    def __init__(self, path: str, eigenes: bool = False) -> None:
        super().__init__()
        self.setObjectName("toolNote")
        self.path = path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        import os
        cap = QLabel("🖼  Dein Bild (klicken zum Vergrößern)" if eigenes else
                     "🧊  Blender-Vorschau – so sieht der Agent sein Modell (klicken zum Vergrößern)"
                     if os.path.basename(path).startswith("blender_") else
                     "🖥  Screenshot – so hat der Agent den Bildschirm gesehen (klicken zum Vergrößern)")
        cap.setObjectName("muted")
        lay.addWidget(cap)
        img = QLabel()
        from PySide6.QtGui import QPixmap
        pm = QPixmap(path)
        if pm.isNull():
            img.setText("(Bild nicht mehr vorhanden)")
        else:
            breit = min(320 if eigenes else 420, pm.width())
            img.setPixmap(pm.scaled(breit, 420, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            img.setCursor(Qt.PointingHandCursor)
        lay.addWidget(img)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        import os
        if os.path.isfile(self.path):
            plattform.oeffnen(self.path)


def _plain(md: str) -> str:
    """Markdown grob in Sprechtext umwandeln (für die Sprachausgabe)."""
    import re
    t = re.sub(r"```.*?```", " (Code-Block ausgelassen) ", md, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^[#>\-\*\s]+", "", t, flags=re.M)
    t = re.sub(r"[*_~|]+", "", t)
    return re.sub(r"\s+\n", "\n", t).strip()


def relative_time(ts: float) -> str:
    sec = max(0, time.time() - ts)
    if sec < 60:
        return "Gerade eben"
    m = int(sec // 60)
    if m < 60:
        return f"Vor {m} Minute{'n' if m != 1 else ''}"
    h = m // 60
    if h < 24:
        return f"Vor {h} Stunde{'n' if h != 1 else ''}"
    d = h // 24
    return f"Vor {d} Tag{'en' if d != 1 else ''}" if d < 7 else time.strftime("%d.%m.%Y", time.localtime(ts))


def create_tts():
    """Sprachausgabe von Windows (bevorzugt die moderne WinRT-Engine)."""
    from PySide6.QtTextToSpeech import QTextToSpeech
    engines = QTextToSpeech.availableEngines()
    return QTextToSpeech("winrt" if "winrt" in engines else (engines[0] if engines else ""))


def pick_voice(tts, name: str = ""):
    """Gewünschte Stimme – sonst eine deutsche (Katja bevorzugt) – sonst die Standardstimme."""
    voices = tts.availableVoices()
    chosen = next((v for v in voices if v.name() == name), None) if name else None
    if chosen is None:
        de = [v for v in voices if v.locale().name().startswith("de")]
        chosen = next((v for v in de if "Katja" in v.name()), de[0] if de else None)
    return chosen


class Speaker:
    """Vorlesen mit der Windows-Sprachausgabe (offline)."""

    def __init__(self) -> None:
        self.tts = None
        self.current_button = None
        self.voice_name = ""
        self.rate = 0.0

    def configure(self, voice_name: str, rate: float) -> None:
        self.voice_name, self.rate = voice_name or "", max(-1.0, min(1.0, float(rate or 0)))
        if self.tts is not None:
            self._apply()

    def _apply(self) -> None:
        v = pick_voice(self.tts, self.voice_name)
        if v is not None:
            self.tts.setVoice(v)
        self.tts.setRate(self.rate)

    def _engine(self):
        if self.tts is None:
            self.tts = create_tts()
            self._apply()
            self.tts.stateChanged.connect(self._state)
        return self.tts

    def _state(self, state) -> None:
        from PySide6.QtTextToSpeech import QTextToSpeech
        if state in (QTextToSpeech.State.Ready, QTextToSpeech.State.Error) and self.current_button is not None:
            try:
                self.current_button.setText("🔊")
                self.current_button.setToolTip("Vorlesen")
            except RuntimeError:
                pass
            self.current_button = None

    def toggle(self, text: str, button) -> None:
        tts = self._engine()
        speaking = self.current_button is button
        tts.stop()
        if self.current_button is not None and self.current_button is not button:
            try:
                self.current_button.setText("🔊")
            except RuntimeError:
                pass
        self.current_button = None
        if speaking:
            return
        self.current_button = button
        button.setText("⏹")
        button.setToolTip("Vorlesen stoppen")
        tts.say(_plain(text))


class ActionBar(QWidget):
    """Leiste unter einer fertigen Antwort: Kopieren, Abzweigen, Anheften, Vorlesen, Zeit."""

    def __init__(self, view: "ChatView", index: int, text: str, ts: float | None, pinned: bool) -> None:
        super().__init__()
        self.view, self.index, self.text, self.ts = view, index, text, ts
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 6)
        h.setSpacing(2)

        def btn(icon: str, tip: str, slot) -> QPushButton:
            b = QPushButton(icon)
            b.setObjectName("actionBtn")
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedSize(30, 26)
            b.clicked.connect(slot)
            h.addWidget(b)
            return b

        self.copy_btn = btn("📋", "Antwort kopieren", self._copy)
        btn("⤮", "Abzweigen: neuer Chat mit dem Verlauf bis hier – das Original bleibt unverändert",
            lambda: view.fork_requested.emit(index))
        self.pin_btn = btn("📌", "", self._pin)
        self.pin_btn.setCheckable(True)
        self.pin_btn.setChecked(pinned)
        self._pin_tip()
        self.speak_btn = btn("🔊", "Vorlesen", lambda: view.speaker.toggle(self.text, self.speak_btn))
        self.time_label = QLabel("")
        self.time_label.setObjectName("muted")
        self.time_label.setContentsMargins(8, 0, 0, 0)
        h.addWidget(self.time_label)
        h.addStretch(1)
        self.update_time()

    def _pin_tip(self) -> None:
        self.pin_btn.setToolTip("Angeheftet – klicken zum Lösen" if self.pin_btn.isChecked()
                                else "Anheften: oben im Chat als Schnellzugriff merken")

    def _copy(self) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.text)
        self.copy_btn.setText("✓")
        self.copy_btn.setToolTip("Kopiert!")
        QTimer.singleShot(1500, self._reset_copy)

    def _reset_copy(self) -> None:
        try:
            self.copy_btn.setText("📋")
            self.copy_btn.setToolTip("Antwort kopieren")
        except RuntimeError:  # Chat wurde inzwischen gewechselt
            pass

    def _pin(self) -> None:
        self._pin_tip()
        self.view.pin_toggled.emit(self.index, self.pin_btn.isChecked())

    def update_time(self) -> None:
        if self.ts:
            self.time_label.setText(relative_time(self.ts))
            self.time_label.setToolTip(time.strftime("%d.%m.%Y, %H:%M Uhr", time.localtime(self.ts)))


class ChatView(QScrollArea):
    question_answered = Signal(str, str)  # call_id, Antwort
    fork_requested = Signal(int)          # Index der Antwort im Verlauf
    pin_toggled = Signal(int, bool)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.container = QWidget()
        self.container.setObjectName("chatContainer")
        outer = QHBoxLayout(self.container)
        outer.setContentsMargins(24, 16, 24, 16)
        self.column = QWidget()
        self.column.setMaximumWidth(MAX_WIDTH)
        self.layout_ = QVBoxLayout(self.column)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(10)
        self.layout_.addStretch(1)
        outer.addStretch(1)
        outer.addWidget(self.column, 100)
        outer.addStretch(1)
        self.setWidget(self.container)

        self.tool_notes: dict[str, ToolNote] = {}
        self.question_cards: dict[str, QuestionCard] = {}
        self._think_note: ThinkingNote | None = None
        self.assistant_bubbles: list[MessageBubble] = []
        self.index_bubbles: dict[int, MessageBubble] = {}   # Verlauf-Index -> Blase (für Anheften/Springen)
        self.action_bars: list[ActionBar] = []
        self.speaker = Speaker()
        self._clock = QTimer(self)
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(lambda: [b.update_time() for b in self.action_bars])
        self._clock.start()
        self._stream_bubble: MessageBubble | None = None
        self._stream_buffer = ""
        self._stick_bottom = True
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._flush)
        self.verticalScrollBar().rangeChanged.connect(self._on_range)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)

    # ---------- Scrollen ----------
    def _on_scroll(self, value: int) -> None:
        sb = self.verticalScrollBar()
        self._stick_bottom = value >= sb.maximum() - 40

    def _on_range(self, _min: int, maximum: int) -> None:
        if self._stick_bottom:
            self.verticalScrollBar().setValue(maximum)

    def scroll_to_bottom(self) -> None:
        self._stick_bottom = True
        QTimer.singleShot(0, lambda: self.verticalScrollBar().setValue(self.verticalScrollBar().maximum()))

    # ---------- Inhalt ----------
    def clear(self) -> None:
        self._timer.stop()
        self._stream_bubble = None
        self._think_note = None
        self.assistant_bubbles.clear()
        self.index_bubbles.clear()
        self.action_bars.clear()
        self.tool_notes.clear()
        self.question_cards.clear()
        while self.layout_.count() > 1:
            item = self.layout_.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add(self, widget: QWidget, align_right: bool = False) -> None:
        if align_right:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(80, 0, 0, 0)
            h.addStretch(1)
            h.addWidget(widget)
            widget = row
        self.layout_.insertWidget(self.layout_.count() - 1, widget)

    def add_empty_state(self, category_name: str, folder: str) -> None:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 80, 0, 0)
        title = QLabel("Wie kann ich helfen?")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignCenter)
        sub = QLabel(f"Projekt: {category_name}" + (f"\nOrdner: {folder}" if folder else "\nKein Ordner zugewiesen"))
        sub.setObjectName("muted")
        sub.setAlignment(Qt.AlignCenter)
        v.addWidget(title)
        v.addWidget(sub)
        self._add(box)

    def add_user(self, text: str, bilder: list[str] | None = None) -> None:
        for p in bilder or []:
            self._add(ImageNote(p, eigenes=True), align_right=True)
        self._add(MessageBubble("user", text), align_right=True)
        self.scroll_to_bottom()

    def add_assistant(self, text: str) -> MessageBubble:
        b = MessageBubble("assistant", text)
        self._add(b)
        self.assistant_bubbles.append(b)
        return b

    def add_tool(self, call_id: str, description: str) -> None:
        self._end_thinking()
        note = ToolNote(description)
        self.tool_notes[call_id] = note
        self._add(note)

    def set_tool_result(self, call_id: str, result: str) -> None:
        card = self.question_cards.get(call_id)
        if card:
            if not card.is_answered:
                card.set_answered(result)
            return
        note = self.tool_notes.get(call_id)
        if note:
            note.set_result(result)

    def add_question(self, call_id: str, question: str, options: list[str], active: bool = True) -> None:
        self.stream_end()
        card = QuestionCard(call_id, question, options, active)
        card.answered.connect(self.question_answered.emit)
        self.question_cards[call_id] = card
        self._add(card)
        self.scroll_to_bottom()

    def pending_question(self) -> QuestionCard | None:
        return next((c for c in self.question_cards.values() if not c.is_answered), None)

    def add_thinking(self, text: str, seconds: float | None = None) -> None:
        self._add(ThinkingNote(text, done=True, seconds=seconds))

    def add_notice(self, text: str) -> None:
        self.stream_end()
        lbl = QLabel("ℹ " + text)
        lbl.setObjectName("noticeLabel")
        lbl.setWordWrap(True)
        self._add(lbl)

    def add_image(self, path: str) -> None:
        self.stream_end()
        self._add(ImageNote(path))
        self.scroll_to_bottom()

    def add_error(self, text: str) -> None:
        lbl = QLabel("⚠ " + text)
        lbl.setObjectName("errorLabel")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._add(lbl)
        self.scroll_to_bottom()

    def attach_actions(self, bubble: "MessageBubble", index: int, msg: dict) -> None:
        """Aktionsleiste direkt unter einer fertigen Antwort einfügen."""
        self.index_bubbles[index] = bubble
        bar = ActionBar(self, index, msg.get("content", ""), msg.get("ts"), bool(msg.get("pinned")))
        pos = self.layout_.indexOf(bubble)
        self.layout_.insertWidget(pos + 1 if pos >= 0 else self.layout_.count() - 1, bar)
        self.action_bars.append(bar)

    def scroll_to_index(self, index: int) -> None:
        b = self.index_bubbles.get(index)
        if b is not None:
            self._stick_bottom = False
            self.ensureWidgetVisible(b, 0, 40)
            self.verticalScrollBar().setValue(b.mapTo(self.container, b.rect().topLeft()).y() - 20)

    def load_messages(self, messages: list[dict]) -> None:
        from ..agent import describe_call
        from ..tools import parse_args
        pending: tuple | None = None   # (Blase, Index, Nachricht) der letzten Antwort eines Durchgangs
        for i, m in enumerate(messages):
            if m.get("role") == "user" and not m.get("screenshot") and not m.get("app_hinweis") and pending:
                self.attach_actions(*pending)
                pending = None
            role = m.get("role")
            if role == "user" and m.get("screenshot"):
                self.add_image(m["screenshot"])
            elif role == "user" and m.get("kompakt"):
                self.add_notice("🗜 Verlauf verdichtet – ab hier arbeitet der Agent mit seiner Zusammenfassung "
                                "weiter (der Chat darüber bleibt sichtbar).")
            elif role == "user" and m.get("app_hinweis"):
                content = m.get("content") or ""
                if content.startswith("SELBSTKONTROLLE"):
                    # Korrektur der Selbstkontrolle: als Hinweis zeigen, nicht als Nachricht des Nutzers
                    lines = [ln for ln in content.splitlines() if ln.startswith("•")]
                    self.add_notice("⚠ Selbstkontrolle: nicht belegt – Agent wurde korrigiert.\n" + "\n".join(lines))
                elif content.startswith("🧭"):
                    self.add_notice("🧭 Problemlöse-Modus: Der Agent kam nicht weiter und hat die Strategie gewechselt.")
                else:
                    self.add_notice("ℹ Hinweis der App an den Agenten.")
            elif role == "user":
                self.add_user(m.get("content", ""), m.get("bilder"))
            elif role == "assistant":
                if (m.get("thinking") or "").strip():
                    self.add_thinking(m["thinking"])
                if (m.get("content") or "").strip():
                    pending = (self.add_assistant(m["content"]), i, m)
                for c in m.get("tool_calls") or []:
                    fn = c.get("function", {})
                    args = parse_args(fn.get("arguments"))
                    if fn.get("name") == "ask_user":
                        self.add_question(c.get("id", ""), str(args.get("question", "")),
                                          [str(o) for o in args.get("options") or []], active=False)
                    else:
                        self.add_tool(c.get("id", ""), describe_call(fn.get("name", "?"), args))
            elif role == "tool":
                self.set_tool_result(m.get("tool_call_id", ""), m.get("content", ""))
        if pending:
            self.attach_actions(*pending)
        for card in self.question_cards.values():
            if not card.is_answered:
                card.set_unanswered()
        self.scroll_to_bottom()

    # ---------- Streaming ----------
    def stream_begin(self) -> None:
        self._stream_bubble = None
        self._think_note = None
        self._stream_buffer = ""

    def stream_reasoning(self, text: str) -> None:
        if self._think_note is None:
            self._think_note = ThinkingNote()
            self._add(self._think_note)
        self._think_note.append(text)

    def _end_thinking(self) -> None:
        if self._think_note is not None:
            self._think_note.finish()

    def stream_token(self, text: str) -> None:
        self._end_thinking()
        if self._stream_bubble is None:
            self._stream_bubble = self.add_assistant("")
        self._stream_buffer += text
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        if self._stream_bubble is not None and self._stream_bubble.text != self._stream_buffer:
            self._stream_bubble.set_text(self._stream_buffer)
        else:
            self._timer.stop()

    def stream_end(self) -> None:
        self._end_thinking()
        self._flush()
        self._timer.stop()
        self._stream_bubble = None
