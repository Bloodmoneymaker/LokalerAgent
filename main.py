"""Startpunkt: python main.py – und Einstiegspunkt für die .exe (build.ps1)."""
import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

try:  # Windows UI Automation einmal im Hauptthread laden (erzeugt beim ersten Mal die COM-Schnittstellen)
    import uiautomation  # noqa: F401
except Exception:  # noqa: BLE001
    pass

from lokaler_agent.ui.main_window import MainWindow
from lokaler_agent.ui.style import STYLESHEET


def selbsttest(ziel: str) -> int:
    """LokalerAgent.exe --selbsttest <datei>: prüft, ob alle Bausteine in der gebauten Version laden."""
    import importlib
    from pathlib import Path
    import traceback
    zeilen, fehler = [], 0
    for mod in ("lokaler_agent.agent", "lokaler_agent.tools", "lokaler_agent.checks", "lokaler_agent.speech",
                "lokaler_agent.computer", "lokaler_agent.web", "lokaler_agent.mcp_client", "lokaler_agent.blender", "lokaler_agent.einrichtung", "faster_whisper", "ctranslate2", "sounddevice",
                "onnxruntime", "pyautogui", "psutil", "requests"):
        try:
            importlib.import_module(mod)
            zeilen.append(f"OK    {mod}")
        except (Exception, SystemExit):  # noqa: BLE001
            if sys.platform != "win32" and mod in ("lokaler_agent.speech", "lokaler_agent.computer", "faster_whisper", "ctranslate2",
                                                   "sounddevice", "onnxruntime", "pyautogui"):
                zeilen.append(f"FEHLT {mod} (nur Spracheingabe bzw. PC-Steuerung betroffen)")
                continue
            fehler += 1
            zeilen.append(f"FEHLER {mod}\n{traceback.format_exc()}")
    try:
        from lokaler_agent.checks import check_file
        zeilen.append(f"OK    Formatprüfung: {check_file(Path('x.xml'), '<a><b></a>')[:60]}")
    except Exception:  # noqa: BLE001
        fehler += 1
        zeilen.append(f"FEHLER Formatprüfung\n{traceback.format_exc()}")
    try:
        from lokaler_agent.blender import _kit
        compile(_kit(), "blender_kit.py", "exec")
        zeilen.append("OK    Blender-Baukasten")
    except Exception:  # noqa: BLE001
        fehler += 1
        zeilen.append(f"FEHLER Blender-Baukasten\n{traceback.format_exc()}")
    zeilen.append(f"{fehler} Fehler")
    with open(ziel, "w", encoding="utf-8") as f:
        f.write("\n".join(zeilen) + "\n")
    return 1 if fehler else 0


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--selbsttest":
        return selbsttest(sys.argv[2])
    app = QApplication(sys.argv)
    app.setApplicationName("Lokaler Agent")
    app.setDesktopFileName("lokaler-agent")   # Linux: verbindet das Fenster mit dem Menüeintrag (Symbol)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    icon = os.path.join(base, "assets", "icon.png")
    if os.path.isfile(icon):
        app.setWindowIcon(QIcon(icon))
    if sys.platform == "win32":  # eigenes Taskleisten-Symbol statt dem von Python
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LokalerAgent.App")
        except Exception:  # noqa: BLE001
            pass
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
