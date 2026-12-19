"""Seite „Skills“: wiederverwendbare Arbeitsanleitungen auflisten, anlegen, bearbeiten, nutzen."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
    QWidget,
)

from .. import skills, plattform
from .help import HELP, InfoIcon

HELP["skills_page"] = (
    "Was ist ein Skill?",
    "Ein Skill ist eine <b>bewährte Arbeitsanleitung</b> für eine wiederkehrende Aufgabe – z.B. "
    "„Recherche mit Quellen“ oder „E-Mail schreiben“. Er sagt dem Agenten Schritt für Schritt, "
    "<b>wie</b> er vorgehen und was er liefern soll.<br><br>"
    "• Im Kontext steht nur die <b>Liste</b> (Name + „wann benutzen“) – sehr wenig Platz.<br>"
    "• Passt eine Aufgabe, lädt der Agent die Anleitung selbst (<code>skill_laden</code>).<br>"
    "• Mit <b>/name</b> am Anfang deiner Nachricht erzwingst du einen Skill, z.B. "
    "<code>/recherche Wie hoch ist …</code><br><br>"
    "<b>Abgrenzung:</b><br>"
    "• <b>Skill</b> = WIE eine bestimmte Art Aufgabe erledigt wird (gilt überall)<br>"
    "• <b>Wissen</b> = WAS der Agent über ein Projekt wissen muss (Fakten, Entscheidungen)<br>"
    "• <b>anweisung.md</b> = Regeln für EIN Projekt")


def _muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    return lbl


class SkillDialog(QDialog):
    def __init__(self, parent, skill: skills.Skill | None = None) -> None:
        super().__init__(parent)
        self.skill = skill
        self.setWindowTitle("Skill bearbeiten" if skill else "Neuer Skill")
        self.setMinimumSize(640, 560)
        self.name = QLineEdit(skill.name if skill else "")
        self.name.setPlaceholderText("z.B. angebot-schreiben  (aufrufbar als /angebot-schreiben)")
        self.desc = QLineEdit(skill.description if skill else "")
        self.desc.setPlaceholderText("Wenn … (danach entscheidet der Agent, ob er den Skill benutzt)")
        self.body = QPlainTextEdit(skill.body if skill else
                                   "1. …\n2. …\n3. Ausgabeformat: …")
        self.body.setPlaceholderText("Schritt-für-Schritt-Anleitung in Markdown")
        self.active = QCheckBox("Aktiv (Agent darf den Skill selbst benutzen)")
        self.active.setChecked(skill.active if skill else True)
        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Wann benutzen?", self.desc)
        form.addRow("", self.active)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(QLabel("Anleitung:"))
        lay.addWidget(self.body, 1)
        lay.addWidget(_muted("Tipp: Konkrete, nummerierte Schritte und ein klares Ausgabeformat wirken am besten. "
                             "Kurz halten – die Anleitung wird beim Benutzen komplett in den Kontext geladen."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Speichern")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _accept(self) -> None:
        if not skills.clean_name(self.name.text()) or not self.body.toPlainText().strip():
            QMessageBox.warning(self, "Fehlt", "Bitte Name und Anleitung ausfüllen.")
            return
        try:
            skills.save(self.name.text(), self.desc.text(), self.body.toPlainText(), self.active.isChecked(),
                        self.skill.path if self.skill else None)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Fehler", str(e))
            return
        self.accept()


class ImportDialog(QDialog):
    """Vorschau vor dem Import: Auswahl, Umgang mit gleichen Namen, aktiv/inaktiv."""

    def __init__(self, parent, items: list[skills.ImportItem]) -> None:
        super().__init__(parent)
        self.items = items
        self.setWindowTitle("Skills importieren")
        self.setMinimumWidth(640)
        v = QVBoxLayout(self)
        warn = QLabel("⚠ Skills sind <b>Anweisungen an den Agenten</b>. Importiere nur Skills aus "
                      "vertrauenswürdigen Quellen und lies sie im Zweifel vorher durch "
                      "(Vorschau per Maus über dem Namen).")
        warn.setObjectName("noticeLabel")
        warn.setWordWrap(True)
        v.addWidget(warn)
        self.checks: list[tuple[QCheckBox, skills.ImportItem]] = []
        for it in items:
            row = QFrame()
            row.setObjectName("modelRow")
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 6, 10, 6)
            cb = QCheckBox()
            cb.setChecked(not it.error)
            cb.setEnabled(not it.error)
            h.addWidget(cb)
            col = QVBoxLayout()
            col.setSpacing(1)
            status = ("✗ " + it.error) if it.error else ("gibt es schon" if it.exists else "neu")
            title = QLabel(f"<b>/{it.name}</b>&nbsp;&nbsp;<span style='color:#a3a097'>{status}</span>")
            preview = it.body if len(it.body) < 1500 else it.body[:1500] + " …"
            title.setToolTip(f"<qt><b>{it.name}</b><br><i>{it.description}</i><br><br>"
                             f"<pre>{preview.replace('<', '&lt;')}</pre></qt>")
            col.addWidget(title)
            col.addWidget(_muted(it.description or "ohne Beschreibung"))
            extra = f" · ⚠ {it.extra_files} Zusatzdatei(en) werden nicht übernommen" if it.extra_files else ""
            col.addWidget(_muted(f"Quelle: {it.source}{extra}"))
            h.addLayout(col, 1)
            v.addWidget(row)
            self.checks.append((cb, it))
        form = QFormLayout()
        self.conflict = QComboBox()
        self.conflict.addItem("Als Kopie anlegen (name-2)", "kopie")
        self.conflict.addItem("Überschreiben", "ueberschreiben")
        self.conflict.addItem("Überspringen", "ueberspringen")
        form.addRow("Bei gleichem Namen", self.conflict)
        self.active = QCheckBox("Importierte Skills gleich aktivieren (Agent darf sie selbst nutzen)")
        self.active.setChecked(True)
        form.addRow("", self.active)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Importieren")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def run_import(self) -> list[str]:
        mode = self.conflict.currentData()
        return [skills.import_item(it, mode, self.active.isChecked())
                for cb, it in self.checks if cb.isChecked()]


class SkillCard(QFrame):
    def __init__(self, page: "SkillsPage", sk: skills.Skill) -> None:
        super().__init__()
        self.setObjectName("modelRow")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)  # nie zusammenquetschen – lieber scrollen
        self.sk = sk
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(2)
        title = QLabel(f"<b>/{sk.name}</b>" + ("" if sk.active else
                                                "&nbsp;&nbsp;<span style='color:#a3a097'>(inaktiv)</span>"))
        left.addWidget(title)
        left.addWidget(_muted(sk.description or "ohne Beschreibung – der Agent weiß nicht, wann er ihn nutzen soll"))
        left.addWidget(_muted(f"Anleitung: ca. {sk.tokens} Tokens · {sk.path.name}"))
        h.addLayout(left, 1)
        active = QCheckBox("Aktiv")
        active.setChecked(sk.active)
        active.setToolTip("Aktiv: steht in der Skill-Liste des Agenten. Inaktiv: nur per /name nutzbar.")
        active.toggled.connect(lambda on: (skills.set_active(sk, on), page.refresh()))
        h.addWidget(active)
        for text, tip, slot in (
                ("Im Chat nutzen", f"Schreibt /{sk.name} ins Eingabefeld – dann nur noch die Aufgabe ergänzen.",
                 lambda: page.use_skill.emit(sk.name)),
                ("Bearbeiten", "Name, Beschreibung und Anleitung ändern", lambda: page.edit(sk))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            if text == "Im Chat nutzen":
                b.setObjectName("primary")
            h.addWidget(b)
        more = QPushButton("Mehr")
        more.setToolTip("Weitere Aktionen: Datei öffnen, Exportieren, Löschen")
        menu = QMenu(more)
        menu.addAction("Datei im Editor öffnen", lambda: plattform.oeffnen(str(sk.path)))
        menu.addAction("Exportieren …", lambda: page.export_one(sk))
        menu.addSeparator()
        menu.addAction("Löschen", lambda: page.remove(sk))
        more.setMenu(menu)
        h.addWidget(more)
        # Mindesthöhe festlegen: Labels mit Zeilenumbruch melden ihre Höhe in Qt sonst zu klein
        self.setMinimumHeight(self.sizeHint().height())


class SkillsPage(QScrollArea):
    use_skill = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        container.setObjectName("chatContainer")
        outer = QHBoxLayout(container)
        outer.setContentsMargins(24, 18, 24, 24)
        col = QWidget()
        col.setMaximumWidth(920)
        self.v = QVBoxLayout(col)
        self.v.setSpacing(10)
        outer.addStretch(1)
        outer.addWidget(col, 100)
        outer.addStretch(1)
        self.setWidget(container)

        head = QHBoxLayout()
        title = QLabel("Skills")
        title.setObjectName("emptyTitle")
        head.addWidget(title)
        head.addWidget(InfoIcon("skills_page"))
        head.addStretch(1)
        new = QPushButton("＋  Neuer Skill")
        new.setObjectName("primary")
        new.clicked.connect(lambda: self.edit(None))
        head.addWidget(new)
        imp = QPushButton("⬇ Importieren")
        imp.setToolTip("Skills aus .md-Dateien oder einer .zip übernehmen – auch Claude-Skills "
                       "(Ordner mit SKILL.md)")
        imp.clicked.connect(self.import_skills)
        head.addWidget(imp)
        exp = QPushButton("⬆ Alle exportieren")
        exp.setToolTip("Alle Skills als .zip speichern (je Skill ein Ordner mit SKILL.md – kompatibel "
                       "mit Claude-Skills)")
        exp.clicked.connect(self.export_all)
        head.addWidget(exp)
        folder = QPushButton("📂 Ordner")
        folder.setToolTip("Skills-Ordner im Explorer öffnen")
        folder.clicked.connect(lambda: plattform.oeffnen(str(skills.skills_dir())))
        head.addWidget(folder)
        self.v.addLayout(head)
        self.v.addWidget(_muted(
            "Bewährte Arbeitsanleitungen, die der Agent bei passenden Aufgaben selbst lädt. "
            "Erzwingen kannst du einen Skill mit <b>/name</b> am Anfang deiner Nachricht. "
            "Neue Skills legst du hier an – oder sagst dem Agenten: „Mach daraus einen Skill“."))
        self.count = _muted("")
        self.v.addWidget(self.count)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(8)
        self.v.addLayout(self.list_box)
        self.v.addStretch(1)

    def refresh(self) -> None:
        while self.list_box.count():
            w = self.list_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        all_skills = skills.load_all()
        active = [s for s in all_skills if s.active]
        list_tokens = int(len(skills.system_text(active, None)) / 3)
        self.count.setText(f"{len(all_skills)} Skills, {len(active)} aktiv · die Skill-Liste belegt "
                           f"ca. {list_tokens} Tokens im Kontext")
        for sk in all_skills:
            self.list_box.addWidget(SkillCard(self, sk))
        if not all_skills:
            self.list_box.addWidget(_muted("Noch keine Skills."))

    def edit(self, sk: skills.Skill | None) -> None:
        if SkillDialog(self, sk).exec():
            self.refresh()

    def export_one(self, sk: skills.Skill) -> None:
        target, _ = QFileDialog.getSaveFileName(self, "Skill exportieren",
                                                os.path.join(os.path.expanduser("~"), f"{sk.name}.md"),
                                                "Skill (*.md)")
        if target:
            skills.export_file(sk, target)
            QMessageBox.information(self, "Exportiert", f"Skill „{sk.name}“ gespeichert:\n{target}")

    def export_all(self) -> None:
        items = skills.load_all()
        if not items:
            return
        target, _ = QFileDialog.getSaveFileName(self, "Alle Skills exportieren",
                                                os.path.join(os.path.expanduser("~"), "skills.zip"),
                                                "ZIP-Archiv (*.zip)")
        if target:
            n = skills.export_zip(items, target)
            QMessageBox.information(self, "Exportiert", f"{n} Skills gespeichert:\n{target}")

    def import_skills(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Skills importieren", os.path.expanduser("~"),
                                                "Skills (*.md *.zip)")
        if not paths:
            return
        items: list[skills.ImportItem] = []
        for p in paths:
            try:
                items += skills.read_import(p)
            except Exception as e:  # noqa: BLE001
                items.append(skills.ImportItem(os.path.basename(p), "", "", p, error=str(e)))
        dlg = ImportDialog(self, items)
        if dlg.exec():
            results = dlg.run_import()
            self.refresh()
            QMessageBox.information(self, "Import abgeschlossen", "\n".join(results) or "Nichts importiert.")

    def remove(self, sk: skills.Skill) -> None:
        if QMessageBox.question(self, "Skill löschen", f"Skill „{sk.name}“ löschen?\n"
                                "(Er kommt in den Papierkorb-Ordner.)") == QMessageBox.Yes:
            skills.delete(sk)
            self.refresh()
