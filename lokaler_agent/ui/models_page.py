"""Seite „Modelle“: installierte Modelle, Katalog mit Hardware-Ampel, Download, Speicherort."""
from __future__ import annotations

import os
import shutil
import webbrowser

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .. import context, ollama, sysinfo, plattform
from ..catalog import CATALOG, FEATURES, USES, has_feature, tags_for
from .bg import run_bg

AMPEL = {"green": ("🟢", "läuft gut"), "yellow": ("🟡", "langsamer"), "red": ("🔴", "zu groß")}
BADGES = {"tools": "🔧 Werkzeuge", "vision": "👁 Bilder", "thinking": "🧠 Denken"}


def _muted(text: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    return lbl


def _section(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("sectionTitle")
    return lbl


def _card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 12)
    v.setSpacing(6)
    return f, v


def _chip(text: str, tooltip: str) -> QPushButton:
    b = QPushButton(text.replace("&", "&&"))
    b.setObjectName("chip")
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(f"<qt>{tooltip}</qt>")
    return b


class _FlowRow(QWidget):
    """Einfache Zeile, die bei Platzmangel in eine zweite Zeile umbricht."""

    def __init__(self) -> None:
        super().__init__()
        self._items: list[QWidget] = []
        self._v = QVBoxLayout(self)
        self._v.setContentsMargins(0, 0, 0, 0)
        self._v.setSpacing(6)

    def add(self, w: QWidget) -> None:
        self._items.append(w)
        self._relayout()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._relayout()

    def _relayout(self) -> None:
        while self._v.count():
            item = self._v.takeAt(0)
            if item.layout():
                lay = item.layout()
                while lay.count():
                    lay.takeAt(0)
                lay.deleteLater()
        width = max(self.width(), 300)
        row, used = None, 0
        for w in self._items:
            need = w.sizeHint().width() + 6
            if row is None or used + need > width:
                row = QHBoxLayout()
                row.setSpacing(6)
                row.addStretch(1)
                self._v.addLayout(row)
                used = 0
            row.insertWidget(row.count() - 1, w)
            used += need


class ModelRow(QFrame):
    """Eine Zeile: Name, Abzeichen, Beschreibung, Größe, Ampel, Knöpfe, Fortschritt."""

    def __init__(self, name: str, size_gb: float, desc: str = "", badges: list[str] | None = None,
                 tags: list[tuple[str, str]] | None = None) -> None:
        super().__init__()
        self.setObjectName("modelRow")
        self.name, self.size_gb = name, size_gb
        self.color = ''
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(2)
        title = QLabel(f"<b>{name}</b>" + "".join(
            f"&nbsp;&nbsp;<span style='color:#a3a097;font-size:9pt'>{BADGES[b]}</span>"
            for b in (badges or []) if b in BADGES))
        trow = QHBoxLayout()
        trow.setSpacing(8)
        trow.addWidget(title)
        self.star = QLabel("⭐ Tipp für deinen PC")
        self.star.setObjectName("starTag")
        self.star.setToolTip("Das am besten passende Modell für diesen Zweck, das komplett in deine "
                             "Grafikkarte passt.")
        self.star.hide()
        trow.addWidget(self.star)
        trow.addStretch(1)
        left.addLayout(trow)
        if tags:
            tg = QHBoxLayout()
            tg.setSpacing(5)
            for text, tip_text in tags:
                pill = QLabel(text)
                pill.setObjectName("tagPill")
                pill.setToolTip(tip_text)
                tg.addWidget(pill)
            tg.addStretch(1)
            left.addLayout(tg)
        if desc:
            left.addWidget(_muted(desc))
        h.addLayout(left, 1)
        self.size_label = QLabel(f"{size_gb:.1f} GB")
        self.size_label.setObjectName("muted")
        self.size_label.setFixedWidth(64)
        self.size_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.size_label)
        self.ampel = QLabel("")
        self.ampel.setFixedWidth(96)
        h.addWidget(self.ampel)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(6)
        h.addLayout(self.buttons)
        v.addLayout(h)

        self.progress_row = QWidget()
        pr = QHBoxLayout(self.progress_row)
        pr.setContentsMargins(0, 0, 0, 0)
        self.progress = QProgressBar()
        self.progress.setObjectName("dlBar")
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress_text = _muted()
        self.progress_text.setFixedWidth(260)
        self.cancel_btn = QPushButton("Abbrechen")
        pr.addWidget(self.progress, 1)
        pr.addWidget(self.progress_text)
        pr.addWidget(self.cancel_btn)
        self.progress_row.hide()
        v.addWidget(self.progress_row)

    def add_button(self, text: str, slot, primary: bool = False, tooltip: str = "") -> QPushButton:
        b = QPushButton(text)
        if primary:
            b.setObjectName("primary")
        if tooltip:
            b.setToolTip(tooltip)
        b.clicked.connect(slot)
        self.buttons.addWidget(b)
        return b

    def set_rating(self, snap: sysinfo.Snapshot | None) -> None:
        if snap is None:
            return
        color, why = sysinfo.rate_model(self.size_gb, snap)
        self.color = color
        icon, word = AMPEL[color]
        self.ampel.setText(f"{icon} {word}")
        self.ampel.setToolTip(why)

    def show_progress(self, status: str, done: int, total: int) -> None:
        self.progress_row.show()
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done / total * 1000))
            self.progress_text.setText(f"{status}  {done / 1e9:.2f} / {total / 1e9:.2f} GB")
        else:
            self.progress.setRange(0, 0)  # unbestimmt
            self.progress_text.setText(status)


class ModelsPage(QScrollArea):
    models_changed = Signal()
    model_selected = Signal(str)
    start_ollama_requested = Signal()
    install_ollama_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.root = ollama.DEFAULT_ROOT
        self.snap: sysinfo.Snapshot | None = None
        self.installed_names: set[str] = set()
        self.downloads: dict[str, object] = {}
        self.rows: dict[str, ModelRow] = {}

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

        title = QLabel("Modelle")
        title.setObjectName("emptyTitle")
        self.v.addWidget(title)
        self.v.addWidget(_muted("Hier lädst du KI-Modelle herunter und verwaltest sie. Die Modelle laufen "
                                "über Ollama komplett auf deinem PC – nichts geht in eine Cloud."))

        # --- Status + Hardware
        card, cv = _card()
        self.status_label = QLabel("Prüfe Ollama …")
        self.hw_label = _muted("Ermittle Hardware …")
        srow = QHBoxLayout()
        srow.addWidget(self.status_label, 1)
        self.start_btn = QPushButton("Ollama starten")
        self.start_btn.clicked.connect(self.start_ollama_requested.emit)
        self.install_btn = QPushButton("Ollama installieren")
        self.install_btn.setObjectName("primary")
        self.install_btn.clicked.connect(self.install_ollama_requested.emit)
        self.start_btn.hide()
        self.install_btn.hide()
        srow.addWidget(self.start_btn)
        srow.addWidget(self.install_btn)
        cv.addLayout(srow)
        cv.addWidget(self.hw_label)
        cv.addWidget(_muted("Ampel: 🟢 passt in die Grafikkarte (schnell) · 🟡 teils im Arbeitsspeicher "
                            "(langsamer) · 🔴 zu groß für deinen PC"))
        self.v.addWidget(card)

        # --- Speicherort
        card, cv = _card()
        cv.addWidget(_section("Speicherort der Modelle"))
        row = QHBoxLayout()
        self.dir_label = QLabel("")
        self.dir_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.dir_label, 1)
        b = QPushButton("Im Explorer öffnen")
        b.clicked.connect(self._open_dir)
        row.addWidget(b)
        self.change_btn = QPushButton("Ändern …")
        self.change_btn.setToolTip("Modelle z.B. auf ein anderes Laufwerk legen, wenn C: knapp wird.")
        self.change_btn.clicked.connect(self._change_dir)
        row.addWidget(self.change_btn)
        cv.addLayout(row)
        self.dir_info = _muted("")
        cv.addWidget(self.dir_info)
        self.v.addWidget(card)

        # --- Installiert
        self.v.addWidget(_section("Installiert"))
        self.installed_box = QVBoxLayout()
        self.installed_box.setSpacing(6)
        self.v.addLayout(self.installed_box)

        # --- Freie Eingabe
        self.v.addWidget(_section("Modell per Name laden"))
        card, cv = _card()
        row = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("z.B. qwen3:8b  oder  llama3.1:8b")
        self.name_input.returnPressed.connect(self._pull_by_name)
        row.addWidget(self.name_input, 1)
        b = QPushButton("Prüfen && herunterladen")
        b.setObjectName("primary")
        b.clicked.connect(self._pull_by_name)
        row.addWidget(b)
        b = QPushButton("Alle Modelle ansehen ↗")
        b.setToolTip("Öffnet ollama.com/library im Browser. Namen dort kopieren und hier einfügen.")
        b.clicked.connect(lambda: webbrowser.open(ollama.LIBRARY_PAGE))
        row.addWidget(b)
        cv.addLayout(row)
        self.name_info = _muted("Format: name:größe – die Größe (z.B. 8b = 8 Milliarden Parameter) "
                                "bestimmt Qualität und Speicherbedarf.")
        cv.addWidget(self.name_info)
        self.free_row_box = QVBoxLayout()
        cv.addLayout(self.free_row_box)
        self.v.addWidget(card)

        # --- Katalog mit Filtern
        self.v.addWidget(_section("Empfohlene Modelle"))
        card, cv = _card()
        cv.addWidget(QLabel("<b>Wofür willst du das Modell nutzen?</b>"))
        self.use_group = QButtonGroup(self)
        self.use_group.setExclusive(True)
        use_row = _FlowRow()
        self.use_buttons: dict[str, QPushButton] = {}
        for key, label, hint in [("", "Alle", "Alle empfohlenen Modelle anzeigen")] + [
                (k, u["label"], u["hint"]) for k, u in USES.items()]:
            b = _chip(label, hint)
            self.use_group.addButton(b)
            self.use_buttons[key] = b
            b.clicked.connect(self.apply_filter)
            use_row.add(b)
        self.use_buttons[""].setChecked(True)
        cv.addWidget(use_row)
        self.use_hint = _muted("")
        cv.addWidget(self.use_hint)

        cv.addWidget(QLabel("<b>Was muss es können?</b>  <span style='color:#a3a097'>(mehrere möglich)</span>"))
        feat_row = _FlowRow()
        self.feature_buttons: dict[str, QPushButton] = {}
        for key, f in FEATURES.items():
            b = _chip(f["label"], f["tip"])
            b.clicked.connect(self.apply_filter)
            self.feature_buttons[key] = b
            feat_row.add(b)
        cv.addWidget(feat_row)
        self.v.addWidget(card)

        self.count_label = _muted("")
        self.v.addWidget(self.count_label)
        self.catalog_rows: list[ModelRow] = []
        self.catalog_box = QVBoxLayout()
        self.catalog_box.setSpacing(6)
        self.v.addLayout(self.catalog_box)
        for m in CATALOG:
            r = ModelRow(m["name"], m["size"], m["desc"], tags=tags_for(m))
            r.meta = m
            r.dl_btn = r.add_button("Herunterladen", lambda _=False, n=m["name"]: self.pull(n), primary=True)
            self.catalog_rows.append(r)
            self.rows[m["name"]] = r
            self.catalog_box.addWidget(r)
        self.apply_filter()
        self.v.addStretch(1)

    # ================================================================ Status
    def set_base_url(self, base_url: str) -> None:
        self.root = ollama.root_from_base(base_url)
        self.is_ollama = ollama.is_ollama_url(base_url)


    def set_snapshot(self, snap: sysinfo.Snapshot) -> None:
        first = self.snap is None
        self.snap = snap
        if first:
            gpu = sysinfo.main_gpu(snap)
            gtxt = (f"{gpu.name} · {gpu.vram_total:.0f} GB Grafikspeicher" if gpu and gpu.vram_total >= 2
                    else "keine dedizierte Grafikkarte")
            self.hw_label.setText(f"Dein PC: {gtxt} · {snap.ram_total:.0f} GB Arbeitsspeicher")
            for r in self.rows.values():
                r.set_rating(snap)
            self.apply_filter()

    def apply_filter(self) -> None:
        use = next((k for k, b in self.use_buttons.items() if b.isChecked()), "")
        feats = [k for k, b in self.feature_buttons.items() if b.isChecked()]
        self.use_hint.setText(USES[use]["hint"] if use else
                              "Wähle einen Zweck – die Liste wird dann nach Eignung sortiert und das "
                              "beste Modell für deinen PC markiert.")
        by_name = {r.name: r for r in self.catalog_rows}
        order = [by_name[n] for n in USES[use]["rank"]] if use else list(self.catalog_rows)
        visible = []
        for r in order:
            ok = all(has_feature(r.meta, f) for f in feats if f != "fits")
            if "fits" in feats and self.snap is not None:
                ok = ok and r.color == "green"
            if ok:
                visible.append(r)
        # Layout neu sortieren
        for r in self.catalog_rows:
            self.catalog_box.removeWidget(r)
            r.hide()
            r.star.hide()
        for r in visible:
            self.catalog_box.addWidget(r)
            r.show()
        if use and visible:
            best = next((r for r in visible if r.color == "green"), None)
            if best:
                best.star.show()
        total = len(self.catalog_rows)
        if visible:
            extra = "  ·  sortiert nach Eignung" if use else ""
            self.count_label.setText(f"{len(visible)} von {total} Modellen{extra}")
        else:
            self.count_label.setText("Kein Modell erfüllt alle gewählten Filter – entferne einen Filter.")

    def refresh(self) -> None:
        if not getattr(self, "is_ollama", True):
            self.status_label.setText("⚠ Die Modellverwaltung funktioniert nur mit Ollama. "
                                      "Für LM Studio die Modelle bitte in LM Studio laden.")
            return
        d = ollama.models_dir()
        self.dir_label.setText(d)
        run_bg(lambda report, stop_event: (ollama.version(self.root), ollama.installed(self.root)),
               on_done=self._on_installed, on_fail=self._on_offline)
        run_bg(lambda report, stop_event: (ollama.folder_size_gb(d) if os.path.isdir(d) else 0.0,
                                           shutil.disk_usage(os.path.splitdrive(d)[0] + "\\" if plattform.WIN else d if os.path.isdir(d) else "/").free / 1e9),
               on_done=lambda r: self.dir_info.setText(
                   f"Belegt: {r[0]:.1f} GB  ·  frei auf dem Laufwerk: {r[1]:.0f} GB"),
               on_fail=lambda _e: None)

    def _on_offline(self, err: str) -> None:
        exe = ollama.find_exe()
        if exe:
            self.status_label.setText("⚠ Ollama ist installiert, läuft aber gerade nicht.")
            self.start_btn.show()
            self.install_btn.hide()
        else:
            self.status_label.setText("⚠ Ollama ist nicht installiert. Ohne Ollama können keine Modelle laufen.")
            self.install_btn.show()
            self.start_btn.hide()
        self._fill_installed(None)

    def _on_installed(self, result) -> None:
        ver, models = result
        self.start_btn.hide()
        self.install_btn.hide()
        self.status_label.setText(f"● Ollama {ver} läuft · {len(models)} Modell(e) installiert")
        self._fill_installed(models)

    def _fill_installed(self, models: list[dict] | None) -> None:
        while self.installed_box.count():
            w = self.installed_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        if models is None:
            self.installed_box.addWidget(_muted("Nicht verfügbar, solange Ollama nicht läuft."))
            return
        self.installed_names = {m["name"] for m in models}
        if not models:
            self.installed_box.addWidget(_muted("Noch keine Modelle installiert. Such dir unten eins aus – "
                                                "für den Anfang z.B. qwen3:8b oder gemma4:e4b."))
        for m in models:
            caps = m.get("capabilities", [])
            det = m.get("details", {})
            desc = " · ".join(x for x in (det.get("parameter_size"), det.get("quantization_level")) if x)
            mi = m.get("model_info") or {}
            gpu = sysinfo.main_gpu(self.snap) if self.snap else None
            if mi and gpu:
                n, _why = context.auto_num_ctx(mi, m.get("size", 0) / 1e9, gpu.vram_total)
                desc += (f" · Kontext bei dir: {context.fmt_k(n)} automatisch "
                         f"(Modell kann bis {context.fmt_k(context.max_context(mi))})")
            r = ModelRow(m["name"], m.get("size", 0) / 1e9, desc, caps)
            r.set_rating(self.snap)
            r.add_button("Verwenden", lambda _=False, n=m["name"]: self.model_selected.emit(n),
                         tooltip="Dieses Modell im Chat benutzen")
            r.add_button("Entladen", lambda _=False, n=m["name"]: self._unload(n),
                         tooltip="Modell aus dem Grafikspeicher nehmen (bleibt installiert, lädt sich bei Bedarf selbst neu)")
            r.add_button("Löschen", lambda _=False, n=m["name"]: self._delete(n),
                         tooltip="Modell von der Festplatte entfernen")
            self.installed_box.addWidget(r)
        # Katalog-Knöpfe anpassen
        for r in self.catalog_rows:
            if r.name in self.downloads:
                continue
            inst = r.name in self.installed_names
            r.dl_btn.setText("✓ Installiert" if inst else "Herunterladen")
            r.dl_btn.setEnabled(not inst)

    # ================================================================ Aktionen
    def _pull_by_name(self) -> None:
        name = self.name_input.text().strip().lower()
        if not name:
            return
        if ":" not in name:
            name += ":latest"
        self.name_info.setText(f"Prüfe „{name}“ …")
        run_bg(lambda report, stop_event: ollama.registry_size(name),
               on_done=lambda size: self._after_check(name, size), on_fail=self.name_info.setText)

    def _after_check(self, name: str, size: float | None) -> None:
        if size is None:
            self.name_info.setText(f"⚠ „{name}“ gibt es nicht. Schreibweise prüfen (z.B. qwen3:8b) "
                                   "oder unter „Alle Modelle ansehen“ nachschauen.")
            return
        rating = ""
        if self.snap:
            color, why = sysinfo.rate_model(size, self.snap)
            rating = f" · {AMPEL[color][0]} {why}"
        self.name_info.setText(f"„{name}“ gefunden: {size:.1f} GB{rating}")
        if name in self.rows and name in self.downloads:
            return
        r = ModelRow(name, size)
        r.set_rating(self.snap)
        r.dl_btn = r.add_button("Herunterladen", lambda: self.pull(name), primary=True)
        self.rows[name] = r
        self.free_row_box.addWidget(r)

    def pull(self, name: str) -> None:
        if name in self.downloads:
            return
        row = self.rows.get(name)
        if row and self.snap:
            color, why = sysinfo.rate_model(row.size_gb, self.snap)
            if color == "red" and QMessageBox.question(
                    self, "Sehr großes Modell", f"{why}\n\nTrotzdem herunterladen?") != QMessageBox.Yes:
                return

        def job(report, stop_event):
            ollama.pull(self.root, name, lambda st, c, t: report((st, c, t)), stop_event)

        task = run_bg(job, on_progress=lambda p: row and row.show_progress(*p),
                      on_done=lambda _r: self._pull_finished(name, None),
                      on_fail=lambda e: self._pull_finished(name, e))
        self.downloads[name] = task
        if row:
            row.dl_btn.setEnabled(False)
            row.dl_btn.setText("Lädt …")
            row.show_progress("Starte …", 0, 0)
            try:
                row.cancel_btn.clicked.disconnect()
            except (RuntimeError, TypeError):
                pass
            row.cancel_btn.clicked.connect(task.cancel)

    def _pull_finished(self, name: str, error: str | None) -> None:
        self.downloads.pop(name, None)
        row = self.rows.get(name)
        if row:
            row.progress_row.hide()
            row.dl_btn.setEnabled(True)
            row.dl_btn.setText("Herunterladen")
        if error and error != "Abgebrochen.":
            QMessageBox.warning(self, "Download", f"„{name}“ konnte nicht geladen werden:\n{error}")
        self.refresh()
        self.models_changed.emit()

    def _unload(self, name: str) -> None:
        from .. import bild3d
        run_bg(lambda report, stop_event: bild3d.entladen(self.root, name),
               on_done=lambda _r: self.status_label.setText(f"● „{name}“ ist aus dem Grafikspeicher entladen"),
               on_fail=lambda e: QMessageBox.warning(self, "Entladen", e))

    def _delete(self, name: str) -> None:
        if QMessageBox.question(self, "Modell löschen",
                                f"„{name}“ von der Festplatte löschen?\n"
                                "Du kannst es später jederzeit wieder herunterladen.") != QMessageBox.Yes:
            return
        run_bg(lambda report, stop_event: ollama.delete(self.root, name),
               on_done=lambda _r: (self.refresh(), self.models_changed.emit()),
               on_fail=lambda e: QMessageBox.warning(self, "Löschen", e))

    def _open_dir(self) -> None:
        d = ollama.models_dir()
        os.makedirs(d, exist_ok=True)
        plattform.oeffnen(d)

    def _change_dir(self) -> None:
        if not plattform.WIN:
            QMessageBox.information(self, "Speicherort", ollama.LINUX_ORDNER)
            return
        old = ollama.models_dir()
        new = QFileDialog.getExistingDirectory(self, "Neuen Speicherort für Modelle wählen", old)
        if not new:
            return
        new = os.path.normpath(new)
        if os.path.normcase(new) == os.path.normcase(old):
            return
        has_old = os.path.isdir(os.path.join(old, "blobs"))
        box = QMessageBox(self)
        box.setWindowTitle("Speicherort ändern")
        box.setText(f"Neuer Speicherort:\n{new}\n\nOllama wird dafür kurz neu gestartet.")
        move = box.addButton("Vorhandene Modelle mitnehmen", QMessageBox.AcceptRole) if has_old else None
        only = box.addButton("Nur neue Modelle dort speichern" if has_old else "Ändern", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked not in (move, only) or clicked is None:
            return
        do_move = clicked is move

        def job(report, stop_event):
            ollama.stop()
            if do_move:
                os.makedirs(new, exist_ok=True)
                for sub in ("blobs", "manifests"):
                    src = os.path.join(old, sub)
                    if os.path.isdir(src):
                        report(f"Verschiebe {sub} … (kann bei großen Modellen dauern)")
                        dst = os.path.join(new, sub)
                        if os.path.exists(dst):
                            shutil.copytree(src, dst, dirs_exist_ok=True)
                            shutil.rmtree(src)
                        else:
                            shutil.move(src, dst)
            ollama.set_models_dir(new)
            report("Starte Ollama neu …")
            ollama.start()
            import time
            for _ in range(30):
                if ollama.is_running(self.root):
                    break
                time.sleep(1)

        self.dir_info.setText("Bitte warten …")
        run_bg(job, on_progress=self.dir_info.setText,
               on_done=lambda _r: (self.refresh(), self.models_changed.emit()),
               on_fail=lambda e: QMessageBox.warning(self, "Speicherort", f"Fehler: {e}"))
