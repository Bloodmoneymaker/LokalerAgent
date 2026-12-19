"""Leiste oben: Auslastung von CPU, RAM, GPU, VRAM und welches Modell gerade geladen ist."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from .. import ollama, sysinfo

INTERVAL_MS = 2000


class Meter(QWidget):
    def __init__(self, title: str, tooltip: str) -> None:
        super().__init__()
        self.setToolTip(tooltip)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.title = QLabel(title)
        self.title.setObjectName("meterTitle")
        self.value = QLabel("–")
        self.value.setObjectName("meterValue")
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.value)
        self.bar = QProgressBar()
        self.bar.setObjectName("meterBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        v.addLayout(top)
        v.addWidget(self.bar)
        self.setMinimumWidth(130)

    def set(self, percent: float | None, text: str) -> None:
        self.value.setText(text)
        if percent is None:
            self.bar.setValue(0)
            self.bar.setEnabled(False)
            return
        self.bar.setEnabled(True)
        p = max(0, min(100, int(percent)))
        self.bar.setValue(p)
        level = "high" if p >= 85 else "mid" if p >= 60 else "low"
        if self.bar.property("level") != level:
            self.bar.setProperty("level", level)
            self.bar.style().unpolish(self.bar)
            self.bar.style().polish(self.bar)


class _Sampler(QObject):
    sampled = Signal(object, object)  # Snapshot, list[running models]

    def __init__(self) -> None:
        super().__init__()
        self.base_url = ""
        self._busy = False

    def sample(self) -> None:
        if self._busy:
            return
        self._busy = True

        def run():
            try:
                snap = sysinfo.snapshot()
                loaded = ollama.running(ollama.root_from_base(self.base_url)) if self.base_url else []
                try:
                    self.sampled.emit(snap, loaded)
                except RuntimeError:  # Fenster wurde inzwischen geschlossen
                    pass
            finally:
                self._busy = False
        threading.Thread(target=run, daemon=True).start()


class SystemBar(QFrame):
    snapshot_ready = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("systemBar")
        h = QHBoxLayout(self)
        h.setContentsMargins(20, 8, 20, 8)
        h.setSpacing(22)
        self.cpu = Meter("CPU", "Prozessor-Auslastung")
        self.ram = Meter("RAM", "Arbeitsspeicher: belegt / gesamt")
        self.gpu = Meter("GPU", "Grafikkarten-Auslastung (nur bei NVIDIA messbar)")
        self.vram = Meter("VRAM", "Grafikspeicher: belegt / gesamt. Modelle laufen am schnellsten, "
                                  "wenn sie komplett hier hineinpassen.")
        for m in (self.cpu, self.ram, self.gpu, self.vram):
            h.addWidget(m)
        self.loaded = QLabel("")
        self.loaded.setObjectName("meterTitle")
        self.loaded.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.loaded.setToolTip("Welches Modell Ollama gerade im Speicher hält.\n"
                               "Ollama entlädt Modelle nach ca. 5 Minuten ohne Nutzung automatisch.")
        h.addWidget(self.loaded, 1)

        self.last: sysinfo.Snapshot | None = None
        self.sampler = _Sampler()
        self.sampler.sampled.connect(self._update)
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL_MS)
        self.timer.timeout.connect(self.sampler.sample)
        self.timer.start()
        self.sampler.sample()

    def set_base_url(self, url: str) -> None:
        self.sampler.base_url = url if ollama.is_ollama_url(url) else ""

    def _update(self, s: sysinfo.Snapshot, loaded: list) -> None:
        self.last = s
        self.cpu.set(s.cpu, f"{s.cpu:.0f} %")
        self.ram.set(s.ram_used / s.ram_total * 100 if s.ram_total else None,
                     f"{s.ram_used:.1f} / {s.ram_total:.0f} GB")
        gpu = sysinfo.main_gpu(s)
        if gpu:
            self.gpu.setToolTip(f"{gpu.name}\nAuslastung der Grafikkarte"
                                + ("" if gpu.util is not None else "\n(nur bei NVIDIA messbar)"))
            self.gpu.set(gpu.util, f"{gpu.util:.0f} %" if gpu.util is not None else "n/v")
            if gpu.vram_used is not None and gpu.vram_total:
                self.vram.set(gpu.vram_used / gpu.vram_total * 100,
                              f"{gpu.vram_used:.1f} / {gpu.vram_total:.0f} GB")
            else:
                self.vram.set(None, f"{gpu.vram_total:.0f} GB")
        else:
            self.gpu.set(None, "keine")
            self.vram.set(None, "–")
        if loaded:
            parts = []
            for m in loaded:
                size, vram = m.get("size", 0), m.get("size_vram", 0)
                where = "GPU" if size and vram >= size * 0.98 else (
                    "CPU" if not vram else f"{vram / size * 100:.0f}% GPU")
                ctx = m.get("context_length")
                ctx_txt = f" · {ctx // 1024}K Kontext" if ctx else ""
                parts.append(f"{m.get('name')}{ctx_txt} · {where}")
            self.loaded.setText("● Geladen: " + "  |  ".join(parts))
        else:
            self.loaded.setText("○ Kein Modell geladen")
        self.snapshot_ready.emit(s)
