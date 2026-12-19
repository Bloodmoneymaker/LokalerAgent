"""Systemauslastung (CPU, RAM, GPU, VRAM) und Hardware-Einschätzung für Modelle."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field

import psutil

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NVSMI = shutil.which("nvidia-smi")


@dataclass
class Gpu:
    name: str
    util: float | None = None      # %
    vram_used: float | None = None  # GB
    vram_total: float = 0.0         # GB


@dataclass
class Snapshot:
    cpu: float = 0.0
    ram_used: float = 0.0
    ram_total: float = 0.0
    gpus: list[Gpu] = field(default_factory=list)


def _nvidia() -> list[Gpu]:
    if not _NVSMI:
        return []
    try:
        out = subprocess.run(
            [_NVSMI, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 4:
            try:
                gpus.append(Gpu(parts[0], float(parts[1]), float(parts[2]) / 1024, float(parts[3]) / 1024))
            except ValueError:
                pass
    return gpus


def _drm_gpus() -> list[Gpu]:
    """Linux ohne NVIDIA: AMD meldet Auslastung und Speicher unter /sys (Intel hat keinen eigenen Speicher)."""
    from pathlib import Path
    gpus = []
    for d in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        try:
            zahl = lambda n: int((d / n).read_text())  # noqa: B023, E731
            gpus.append(Gpu("AMD-Grafikkarte", float(zahl("gpu_busy_percent")), zahl("mem_info_vram_used") / 1024**3,
                            zahl("mem_info_vram_total") / 1024**3))
        except (OSError, ValueError):
            continue
    return gpus


def _registry_gpus() -> list[Gpu]:
    """Fallback für AMD/Intel: Name + VRAM aus der Registry (ohne Auslastung)."""
    if os.name != "nt":
        return _drm_gpus()
    gpus = []
    try:
        import winreg
        base = r"SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            for i in range(32):
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                try:
                    with winreg.OpenKey(root, sub) as k:
                        name = winreg.QueryValueEx(k, "DriverDesc")[0]
                        mem = winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0]
                        gpus.append(Gpu(name, vram_total=int(mem) / 1024**3))
                except OSError:
                    continue
    except ImportError:
        pass
    return gpus


_static_gpus: list[Gpu] | None = None


def snapshot() -> Snapshot:
    global _static_gpus
    vm = psutil.virtual_memory()
    s = Snapshot(cpu=psutil.cpu_percent(None), ram_used=vm.used / 1024**3, ram_total=vm.total / 1024**3)
    s.gpus = _nvidia()
    if not s.gpus:
        if _static_gpus is None or os.name != "nt":
            _static_gpus = _registry_gpus()
        s.gpus = _static_gpus
    return s


def main_gpu(s: Snapshot) -> Gpu | None:
    """Die Grafikkarte mit dem meisten Speicher (die dedizierte)."""
    return max(s.gpus, key=lambda g: g.vram_total, default=None)


# ---------------------------------------------------------------- Ampel
def rate_model(size_gb: float, s: Snapshot) -> tuple[str, str]:
    """Bewertet, wie gut ein Modell auf diesem PC läuft -> (Farbe, Erklärung)."""
    need = size_gb * 1.15 + 0.8          # Modell + Kontext/Puffer
    gpu = main_gpu(s)
    vram = gpu.vram_total if gpu and gpu.vram_total >= 2 else 0
    ram = s.ram_total
    if vram and need <= vram:
        return "green", f"Passt komplett in die Grafikkarte ({vram:.0f} GB) – schnell."
    if need <= vram + ram * 0.6:
        if vram:
            return "yellow", "Passt nicht ganz in die Grafikkarte – teils im Arbeitsspeicher, dadurch langsamer."
        return "yellow", "Keine passende Grafikkarte – läuft auf dem Prozessor, eher langsam."
    return "red", f"Zu groß für deinen PC (braucht ca. {need:.0f} GB Speicher)."
