"""Kleiner Helfer: Funktion im Hintergrund ausführen, Rückmeldungen kommen sicher im GUI-Thread an."""
from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot


class BgTask(QObject):
    # interne Signale: werden im Hintergrund-Thread ausgelöst und (queued) im GUI-Thread verarbeitet,
    # weil BgTask im GUI-Thread erzeugt wurde und mit eigenen Methoden verbunden ist.
    _progress = Signal(object)
    _done = Signal(object)
    _failed = Signal(str)

    def __init__(self, fn: Callable, args: tuple, on_done=None, on_fail=None, on_progress=None) -> None:
        super().__init__()
        self.fn, self.args = fn, args
        self.on_done, self.on_fail, self.on_progress = on_done, on_fail, on_progress
        self.stop_event = threading.Event()
        self._progress.connect(self._h_progress)
        self._done.connect(self._h_done)
        self._failed.connect(self._h_failed)

    def start(self) -> "BgTask":
        _alive.add(self)
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def cancel(self) -> None:
        self.stop_event.set()

    def _run(self) -> None:
        try:
            result = self.fn(*self.args, report=self._progress.emit, stop_event=self.stop_event)
            self._done.emit(result)
        except Exception as e:  # noqa: BLE001
            self._failed.emit(str(e))

    @Slot(object)
    def _h_progress(self, x) -> None:
        if self.on_progress:
            try:
                self.on_progress(x)
            except RuntimeError:  # Ziel-Widget wurde inzwischen geschlossen
                pass

    @Slot(object)
    def _h_done(self, result) -> None:
        _alive.discard(self)
        if self.on_done:
            try:
                self.on_done(result)
            except RuntimeError:  # Ziel-Widget wurde inzwischen geschlossen
                pass

    @Slot(str)
    def _h_failed(self, msg: str) -> None:
        _alive.discard(self)
        if self.on_fail:
            try:
                self.on_fail(msg)
            except RuntimeError:  # Ziel-Widget wurde inzwischen geschlossen
                pass


_alive: set[BgTask] = set()  # hält laufende Tasks am Leben


def run_bg(fn: Callable, *args, on_done=None, on_fail=None, on_progress=None) -> BgTask:
    """fn(*args, report=..., stop_event=...) im Hintergrund ausführen."""
    return BgTask(fn, args, on_done, on_fail, on_progress).start()
