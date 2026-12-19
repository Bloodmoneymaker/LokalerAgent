"""Spracheingabe: Aufnahme vom Mikrofon + Erkennung komplett lokal mit Whisper (faster-whisper).

Das Sprachmodell wird beim ersten Benutzen einmalig heruntergeladen (huggingface.co) und in
%APPDATA%/LokalerAgent/whisper gespeichert. Danach läuft alles offline.
Bevorzugt die Grafikkarte (CUDA), sonst automatisch der Prozessor.
"""
from __future__ import annotations

import os
import threading
import time

# Hinweise der Download-Bibliothek ausblenden (Windows ohne Symlinks, kein Konto nötig)
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import numpy as np

SAMPLE_RATE = 16_000
MAX_SECONDS = 180

MODELS = {  # Name -> (ungefähre Download-Größe MB, Beschreibung)
    "base": (145, "schnell, für kurze Sätze ok"),
    "small": (465, "guter Kompromiss – empfohlen"),
    "medium": (1500, "sehr genau, langsamer"),
    "large-v3-turbo": (1600, "am genauesten, braucht eine Grafikkarte"),
}


class SpeechError(Exception):
    pass


def model_dir():
    from .paths import data_root
    p = data_root() / "whisper"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_downloaded(size: str) -> bool:
    d = model_dir()
    return any(p.name.endswith(size) or f"faster-whisper-{size}" in p.name
               for p in d.glob("models--*") if (p / "snapshots").exists())


def input_devices() -> list[tuple[int, str]]:
    """Mikrofone (nur die Standard-Windows-Schnittstelle, damit keine Doppelten erscheinen)."""
    import sounddevice as sd
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and d["hostapi"] == 0 and "Soundmapper" not in d["name"]:
            out.append((i, d["name"]))
    return out


# ---------------------------------------------------------------- Aufnahme
class Recorder:
    def __init__(self, device: int | None = None) -> None:
        self.device = device
        self.stream = None
        self.chunks: list[np.ndarray] = []
        self.level = 0.0
        self.started = 0.0
        self.rate = SAMPLE_RATE

    def start(self) -> None:
        import sounddevice as sd
        self.chunks = []
        self.level = 0.0
        dev = self.device if self.device is not None and self.device >= 0 else None
        try:
            info = sd.query_devices(dev, "input")
        except Exception as e:  # noqa: BLE001
            raise SpeechError(f"Kein Mikrofon gefunden: {e}") from e
        # Manche Mikrofone können kein 16 kHz -> mit ihrer Standardrate aufnehmen und später umrechnen
        self.rate = SAMPLE_RATE
        try:
            sd.check_input_settings(device=dev, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
        except Exception:  # noqa: BLE001
            self.rate = int(info["default_samplerate"])

        def cb(indata, _frames, _time, _status):
            mono = indata[:, 0].copy()
            self.chunks.append(mono)
            self.level = float(min(1.0, np.sqrt(np.mean(mono ** 2)) * 12))

        self.stream = sd.InputStream(device=dev, samplerate=self.rate, channels=1, dtype="float32", callback=cb)
        self.stream.start()
        self.started = time.time()

    @property
    def seconds(self) -> float:
        return time.time() - self.started if self.stream else 0.0

    def stop(self) -> np.ndarray:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        if not self.chunks:
            return np.zeros(0, dtype=np.float32)
        audio = np.concatenate(self.chunks).astype(np.float32)
        if self.rate != SAMPLE_RATE:  # einfache Umrechnung auf 16 kHz
            n = int(len(audio) * SAMPLE_RATE / self.rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        return audio


# ---------------------------------------------------------------- Erkennung
class Transcriber:
    _lock = threading.Lock()

    def __init__(self) -> None:
        self.model = None
        self.size = ""
        self.device = ""

    def load(self, size: str) -> str:
        """Lädt (und beim ersten Mal: lädt herunter) das Whisper-Modell. Gibt das Rechengerät zurück."""
        with self._lock:
            if self.model is not None and self.size == size:
                return self.device
            from faster_whisper import WhisperModel
            last_err = None
            for device, ctype in (("cuda", "float16"), ("cpu", "int8")):
                try:
                    m = WhisperModel(size, device=device, compute_type=ctype, download_root=str(model_dir()))
                    # Probelauf, damit fehlende Grafikkarten-Bibliotheken hier auffallen (nicht erst beim Diktat)
                    list(m.transcribe(np.zeros(SAMPLE_RATE // 2, dtype=np.float32), language="de")[0])
                    self.model, self.size, self.device = m, size, device
                    return device
                except Exception as e:  # noqa: BLE001
                    last_err = e
            raise SpeechError(f"Sprachmodell konnte nicht geladen werden: {last_err}")

    def transcribe(self, audio: np.ndarray, size: str, language: str = "de") -> str:
        if audio.size < SAMPLE_RATE * 0.3:
            return ""
        self.load(size)
        with self._lock:
            segments, _info = self.model.transcribe(audio, language=language or None, vad_filter=True,
                                                    beam_size=5, condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segments).strip()


TRANSCRIBER = Transcriber()
