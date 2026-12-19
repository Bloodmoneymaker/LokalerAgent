"""Ollama-Verwaltung: erkennen, starten, installieren, Modelle laden/löschen, Speicherort."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

import requests

DEFAULT_ROOT = "http://127.0.0.1:11434"
INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
DOWNLOAD_PAGE = "https://ollama.com/download/" + ("windows" if os.name == "nt" else "linux")
LIBRARY_PAGE = "https://ollama.com/library"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LINUX_ORDNER = ("Unter Linux legt der Ollama-Dienst den Ordner fest. So änderst du ihn: im Terminal "
                "„sudo systemctl edit ollama“ öffnen, darin unter [Service] die Zeile "
                "Environment=OLLAMA_MODELS=/dein/ordner eintragen und danach „sudo systemctl restart ollama“ ausführen.")
SYSTEM_URL = "http://localhost:11434/v1"


class OllamaError(Exception):
    pass


# ---------------------------------------------------------------- Adressen
def root_from_base(base_url: str) -> str:
    """'http://localhost:11434/v1' -> 'http://127.0.0.1:11434'."""
    url = (base_url or DEFAULT_ROOT).strip().rstrip("/")
    url = re.sub(r"/v1$", "", url)
    return re.sub(r"^(https?://)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", url, flags=re.I)


def is_ollama_url(base_url: str) -> bool:
    return ":11434" in (base_url or "")


# ---------------------------------------------------------------- Installation / Start
def find_exe() -> str | None:
    """Pfad zum installierten Ollama (systemweit)."""
    candidates = [
        shutil.which("ollama"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Ollama", "ollama.exe"),
    ]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def is_running(root: str = DEFAULT_ROOT) -> bool:
    try:
        return requests.get(f"{root}/api/version", timeout=2).ok
    except requests.RequestException:
        return False


def version(root: str = DEFAULT_ROOT) -> str:
    try:
        return requests.get(f"{root}/api/version", timeout=2).json().get("version", "?")
    except Exception:  # noqa: BLE001
        return ""


def start() -> None:
    """Startet Ollama (bevorzugt die Tray-App, sonst 'ollama serve') im Hintergrund."""
    exe = find_exe()
    if not exe:
        raise OllamaError("Ollama ist nicht installiert.")
    tray = os.path.join(os.path.dirname(exe), "ollama app.exe")
    if os.path.isfile(tray):
        subprocess.Popen([tray], creationflags=NO_WINDOW, close_fds=True)
    else:
        extra = {} if os.name == "nt" else {"start_new_session": True, "stdin": subprocess.DEVNULL,
                                            "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        subprocess.Popen([exe, "serve"], creationflags=NO_WINDOW, close_fds=True, **extra)


def stop() -> None:
    import psutil
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in ("ollama app.exe", "ollama.exe"):
            try:
                p.terminate()
            except psutil.Error:
                pass


def download_installer(progress: Callable[[int, int], None], stop_event: threading.Event) -> str:
    """Lädt OllamaSetup.exe in den Temp-Ordner und gibt den Pfad zurück."""
    target = os.path.join(tempfile.gettempdir(), "OllamaSetup.exe")
    try:
        with requests.get(INSTALLER_URL, stream=True, timeout=(10, 120)) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length", 0))
            done = 0
            with open(target, "wb") as f:
                for chunk in r.iter_content(1024 * 256):
                    if stop_event.is_set():
                        raise OllamaError("Abgebrochen.")
                    f.write(chunk)
                    done += len(chunk)
                    progress(done, total)
    except requests.RequestException as e:
        raise OllamaError(f"Download fehlgeschlagen: {e}") from e
    return target


# ---------------------------------------------------------------- Modelle
def installed(root: str) -> list[dict]:
    """Installierte Modelle inkl. Fähigkeiten (tools, vision, thinking …)."""
    try:
        r = requests.get(f"{root}/api/tags", timeout=5)
        r.raise_for_status()
    except requests.RequestException as e:
        raise OllamaError(f"Ollama nicht erreichbar: {e}") from e
    models = r.json().get("models", [])
    for m in models:
        try:
            info = requests.post(f"{root}/api/show", json={"model": m["name"]}, timeout=10).json()
            m["capabilities"] = info.get("capabilities", [])
            m["model_info"] = info.get("model_info", {})
        except Exception:  # noqa: BLE001
            m["capabilities"] = []
            m["model_info"] = {}
    return sorted(models, key=lambda m: m["name"])


def installed_light(root: str) -> list[dict]:
    """Nur /api/tags (schnell, ohne Details)."""
    try:
        return requests.get(f"{root}/api/tags", timeout=5).json().get("models", [])
    except Exception:  # noqa: BLE001
        return []


def running(root: str) -> list[dict]:
    try:
        return requests.get(f"{root}/api/ps", timeout=2).json().get("models", [])
    except Exception:  # noqa: BLE001
        return []


def pull(root: str, name: str, progress: Callable[[str, int, int], None], stop_event: threading.Event) -> None:
    """Lädt ein Modell herunter. progress(status, erledigt, gesamt)."""
    try:
        with requests.post(f"{root}/api/pull", json={"model": name, "stream": True},
                           stream=True, timeout=(10, 600)) as r:
            if r.status_code != 200:
                raise OllamaError(f"HTTP {r.status_code}: {r.text[:300]}")
            for line in r.iter_lines():
                if stop_event.is_set():
                    raise OllamaError("Abgebrochen.")
                if not line:
                    continue
                data = json.loads(line)
                if "error" in data:
                    raise OllamaError(data["error"])
                progress(data.get("status", ""), int(data.get("completed") or 0), int(data.get("total") or 0))
    except requests.RequestException as e:
        raise OllamaError(f"Download fehlgeschlagen: {e}") from e


def delete(root: str, name: str) -> None:
    r = requests.delete(f"{root}/api/delete", json={"model": name}, timeout=30)
    if not r.ok:
        raise OllamaError(f"Löschen fehlgeschlagen: {r.text[:300]}")


def registry_size(name: str) -> float | None:
    """Download-Größe in GB aus der Ollama-Registry (None = Modell existiert nicht)."""
    model, _, tag = name.partition(":")
    tag = tag or "latest"
    if "/" not in model:
        model = f"library/{model}"
    try:
        r = requests.get(f"https://registry.ollama.ai/v2/{model}/manifests/{tag}", timeout=10,
                         headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"})
        if r.status_code != 200:
            return None
        return sum(layer.get("size", 0) for layer in r.json().get("layers", [])) / 1e9
    except requests.RequestException:
        return None


# ---------------------------------------------------------------- Speicherort
def models_dir() -> str:
    path = os.environ.get("OLLAMA_MODELS") or _user_env("OLLAMA_MODELS")
    if not path and os.name != "nt":     # als Systemdienst installiert (Arch-Paket bzw. offizielles Skript)
        for d in ("/var/lib/ollama", "/usr/share/ollama/.ollama/models"):
            if os.path.isdir(d):
                return d
    return path or str(Path.home() / ".ollama" / "models")


def _user_env(name: str) -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return winreg.QueryValueEx(k, name)[0]
    except (ImportError, OSError):
        return ""


def set_models_dir(path: str) -> None:
    """Setzt OLLAMA_MODELS dauerhaft für den Benutzer (Ollama muss neu gestartet werden)."""
    if os.name != "nt":
        raise OllamaError(LINUX_ORDNER)
    import ctypes
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "OLLAMA_MODELS", 0, winreg.REG_EXPAND_SZ, path)
    os.environ["OLLAMA_MODELS"] = path  # damit ein von uns gestartetes Ollama ihn sofort nutzt
    # anderen Programmen Bescheid geben
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)


def folder_size_gb(path: str) -> float:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total / 1e9


