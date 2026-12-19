"""Geführte Einrichtung der 3D-Funktionen: Blender, MCP-Add-on, ComfyUI und die TRELLIS-2-Modelle.

Prüft, was fehlt, und lädt die Modelle (ca. 9 GB, Hugging Face, Comfy-Org) mit Fortschritt und Wiederaufnahme.
Blender, Add-on und ComfyUI installiert der Nutzer selbst über die offiziellen Seiten; die App führt hindurch und prüft.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import socket
import subprocess
import threading
from pathlib import Path
from typing import Callable

import requests

from . import bild3d

SEITE_BLENDER = "https://www.blender.org/download/"
SEITE_ADDON = "https://www.blender.org/lab/mcp-server/"
SEITE_COMFY = "https://www.comfy.org/download"
HF = "https://huggingface.co/"
# (Unterordner in models/, Datei, Quelle, genaue Größe in Byte) – Größen und Adressen geprüft
MODELLE = [
    ("diffusion_models", "trellis_2_int8_convrot.safetensors", "Comfy-Org/TRELLIS.2", 5253048192),
    ("clip_vision", "dino_v3_L_naf_fp32.safetensors", "Comfy-Org/Pixal3D", 1215214176),
    ("vae", "trellis_2_shape_vae_bf16.safetensors", "Comfy-Org/Pixal3D", 1095844024),
    ("vae", "trellis_2_texture_vae_bf16.safetensors", "Comfy-Org/Pixal3D", 948461364),
    ("background_removal", "birefnet.safetensors", "Comfy-Org/BiRefNet", 444473596),
]
BLENDER_MIN = (5, 1)
WIN = os.name == "nt"
LINUX_BLENDER = "sudo pacman -S blender"
LINUX_COMFY = ("git clone https://github.com/comfyanonymous/ComfyUI ~/ComfyUI\n"
               "cd ~/ComfyUI && python -m venv .venv\n"
               ".venv/bin/pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130\n"
               ".venv/bin/pip install -r requirements.txt")


def url(eintrag) -> str:
    return f"{HF}{eintrag[2]}/resolve/main/{eintrag[0]}/{eintrag[1]}"


# ---------------------------------------------------------------- Blender
def blender_exe() -> str | None:
    if WIN:
        pf = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "") + r"\Programs"]
        treffer = [p for d in pf for p in glob.glob(os.path.join(d, "Blender Foundation", "Blender *", "blender.exe"))]
        treffer.sort(key=lambda p: [int(x) for x in re.findall(r"\d+", p.rsplit("Blender ", 1)[-1].split("\\")[0])], reverse=True)
        return treffer[0] if treffer else shutil.which("blender")
    return shutil.which("blender")


def blender_version(exe: str) -> tuple[int, int] | None:
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=40, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"Blender (\d+)\.(\d+)", out)
    return (int(m[1]), int(m[2])) if m else None


def _blender_config() -> list[Path]:
    if WIN:
        basis = Path(os.environ.get("APPDATA", "")) / "Blender Foundation" / "Blender"
    else:
        basis = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "blender"
    return sorted(basis.glob("[0-9]*"), reverse=True) if basis.is_dir() else []


def addon_da() -> bool:
    """Das Add-on „MCP“ von Blender Lab ist als Erweiterung installiert (irgendeine Blender-Version)."""
    for v in _blender_config():
        for m in v.glob("extensions/*/mcp/blender_manifest.toml"):
            try:
                if "Blender Lab" in m.read_text(encoding="utf-8", errors="replace"):
                    return True
            except OSError:
                pass
    return False


def server_laeuft() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 9876), timeout=1.5):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- ComfyUI und Modelle
def comfy_knoten_da(inst: dict) -> bool:
    """ComfyUI kennt die TRELLIS-2-Knoten (stehen in neueren Versionen fest im Programm)."""
    return (Path(inst["main"]).parent / "comfy_extras" / "nodes_trellis2.py").is_file()


def modell_ordner(inst: dict) -> Path:
    """Wohin neue Modelle gehören: der gemeinsame Modellordner von Comfy Desktop, sonst models/ der Installation."""
    return Path(inst["modelle"][-1])


def modelle_fehlen(inst: dict) -> list[tuple]:
    return [m for m in MODELLE if not any((Path(o) / m[0] / m[1]).is_file() and (Path(o) / m[0] / m[1]).stat().st_size == m[3]
                                          for o in inst["modelle"])]


def status() -> dict:
    """Alles auf einmal prüfen (schnell bis auf die Blender-Version; läuft im Hintergrund)."""
    s: dict = {}
    exe = blender_exe()
    s["blender"] = exe
    s["blender_version"] = blender_version(exe) if exe else None
    s["addon"] = addon_da()
    s["server"] = server_laeuft()
    inst = bild3d.installation()
    s["comfy"] = inst is not None
    s["comfy_knoten"] = bool(inst) and comfy_knoten_da(inst)
    s["modelle_fehlen"] = modelle_fehlen(inst) if inst else list(MODELLE)
    s["modell_ordner"] = str(modell_ordner(inst)) if inst else ""
    return s


def gesamt_gb(fehlend: list[tuple]) -> float:
    return sum(m[3] for m in fehlend) / 1e9


# ---------------------------------------------------------------- Download
class DownloadFehler(Exception):
    pass


def herunterladen(ziel: Path, melden: Callable[[str, int, int], None], stop: threading.Event,
                  eintraege: list[tuple] | None = None, adresse: Callable[[tuple], str] = url) -> None:
    """Lädt fehlende Modelle nach ziel/<ordner>/<datei>. Abgebrochene Downloads werden später fortgesetzt (.teil-Datei).
    melden(text, bytes_fertig_gesamt, bytes_gesamt)."""
    liste = eintraege if eintraege is not None else MODELLE
    gesamt = sum(m[3] for m in liste)
    frei = shutil.disk_usage(ziel if ziel.exists() else ziel.anchor or ".").free
    bereits = sum((ziel / m[0] / (m[1] + ".teil")).stat().st_size for m in liste if (ziel / m[0] / (m[1] + ".teil")).exists())
    if frei < gesamt - bereits + 500 * 1024 * 1024:
        raise DownloadFehler(f"Zu wenig Platz auf dem Laufwerk: frei {frei / 1e9:.0f} GB, nötig {(gesamt - bereits) / 1e9:.0f} GB.")
    fertig = 0
    for m in liste:
        datei = ziel / m[0] / m[1]
        if datei.is_file() and datei.stat().st_size == m[3]:
            fertig += m[3]
            continue
        teil = datei.with_name(datei.name + ".teil")
        datei.parent.mkdir(parents=True, exist_ok=True)
        for versuch in range(4):
            if stop.is_set():
                raise DownloadFehler("Abgebrochen. Beim nächsten Mal geht es dort weiter, wo es aufgehört hat.")
            have = teil.stat().st_size if teil.exists() else 0
            if have > m[3]:
                teil.unlink()
                have = 0
            if have == m[3]:
                break
            try:
                with requests.get(adresse(m), stream=True, timeout=(15, 60), headers={"Range": f"bytes={have}-"} if have else {}) as r:
                    if r.status_code == 416:
                        teil.unlink(missing_ok=True)
                        continue
                    if r.status_code not in (200, 206):
                        raise DownloadFehler(f"{m[1]}: Server antwortet mit {r.status_code}.")
                    if r.status_code == 200:      # Server ignoriert Wiederaufnahme: von vorn
                        have = 0
                    with open(teil, "ab" if have else "wb") as f:
                        for block in r.iter_content(1 << 16):
                            if stop.is_set():
                                raise DownloadFehler("Abgebrochen. Beim nächsten Mal geht es dort weiter, wo es aufgehört hat.")
                            f.write(block)
                            have += len(block)
                            melden(m[1], fertig + have, gesamt)
            except requests.RequestException as e:
                if versuch == 3:
                    raise DownloadFehler(f"{m[1]}: Verbindung abgebrochen ({e}). Erneut starten, es geht dort weiter.") from e
                continue
            if teil.stat().st_size == m[3]:
                break
        if not teil.exists() or teil.stat().st_size != m[3]:
            raise DownloadFehler(f"{m[1]} ist unvollständig. Erneut starten, es geht dort weiter.")
        os.replace(teil, datei)
        fertig += m[3]
        melden(m[1], fertig, gesamt)
