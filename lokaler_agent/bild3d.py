"""Bild → 3D-Modell mit TRELLIS 2 über die ComfyUI-Installation auf diesem PC.

Die App startet dafür einen eigenen, unsichtbaren ComfyUI-Dienst (nur 127.0.0.1, eigener Port, eigene Ordner, ohne Zusatz-Nodes)
und beendet ihn danach wieder. Die Oberfläche, Einstellungen und Ausgaben des Nutzers bleiben unberührt.
Gemma und TRELLIS passen nicht zusammen auf eine 12-GB-Karte: Das Sprachmodell wird vorher entladen und lädt sich danach selbst neu.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

import requests

HOST, PORT = "127.0.0.1", 8199
WURZEL = f"http://{HOST}:{PORT}"
START_MAX = 240          # Sekunden bis der Dienst bereit sein muss
RECHNEN_MAX = 1500       # Sekunden für eine Umwandlung
VRAM_NOETIG = 7.5        # GB, die mindestens frei sein sollten
DATEIEN = {"diffusion_models": "trellis_2_int8_convrot.safetensors", "clip_vision": "dino_v3_L_naf_fp32.safetensors",
           "background_removal": "birefnet.safetensors", "vae": "trellis_2_shape_vae_bf16.safetensors", "vae ": "trellis_2_texture_vae_bf16.safetensors"}
# Stufe: (Auflösung der Form, Remesh, Dreiecke, Textur). Unter 1024 nicht gehen: Dafür ist das Farbmodell nicht trainiert (alles wird schwarz).
STUFEN = {"normal": (1024, 512, 60_000, 2048), "hoch": (1536, 768, 200_000, 4096)}


class Bild3DError(Exception):
    pass


# ---------------------------------------------------------------- Installation finden
def installation() -> dict | None:
    """{'python', 'main', 'pfade', 'modelle'} der ersten lokalen Comfy-Desktop-Installation – oder None"""
    if os.name != "nt":
        return _comfy_linux()
    basis = Path(os.environ.get("APPDATA", "")) / "Comfy Desktop"
    try:
        liste = json.loads((basis / "installations.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for q in liste if isinstance(liste, list) else []:
        ort = Path(str(q.get("installPath") or "")) / "ComfyUI"
        py, main = ort / ".venv" / "Scripts" / "python.exe", ort / "main.py"
        yaml = basis / "instance-model-paths" / f"{q.get('id')}.yaml"
        if q.get("installPath") and py.is_file() and main.is_file():
            modelle = [ort / "models"]
            if yaml.is_file():
                for z in yaml.read_text(encoding="utf-8", errors="replace").splitlines():
                    if z.strip().startswith("base_path:"):
                        modelle.append(Path(z.split(":", 1)[1].strip().strip("'\"")))
            return {"python": py, "main": main, "pfade": yaml if yaml.is_file() else None, "modelle": modelle}
    return None


def _comfy_linux() -> dict | None:
    """Linux: ComfyUI-Ordner aus COMFYUI_DIR oder an den üblichen Stellen, mit eigenem Python (.venv oder venv)"""
    orte = [Path(os.environ["COMFYUI_DIR"])] if os.environ.get("COMFYUI_DIR") else []
    orte += [Path.home() / "ComfyUI", Path.home() / "comfyui", Path("/opt/ComfyUI"), Path("/opt/comfyui")]
    for ort in orte:
        for v in (".venv", "venv"):
            py = ort / v / "bin" / "python"
            if py.is_file() and (ort / "main.py").is_file():
                return {"python": py, "main": ort / "main.py", "pfade": None, "modelle": [ort / "models"]}
    return None


KEIN_COMFY = ("Comfy Desktop ist nicht installiert." if os.name == "nt" else
              "ComfyUI nicht gefunden. Erwartet in ~/ComfyUI mit eigenem .venv (anderer Ort: Umgebungsvariable COMFYUI_DIR).")


def fehlende(inst: dict) -> list[str]:
    return [f"{ordner.strip()}/{datei}" for ordner, datei in DATEIEN.items()
            if not any((m / ordner.strip() / datei).is_file() for m in inst["modelle"])]


def verfuegbar() -> tuple[bool, str]:
    """(geht, Grund). Schnell und ohne etwas zu starten."""
    inst = installation()
    if not inst:
        return False, KEIN_COMFY + " Hilfe: Seitenleiste „🧊 3D einrichten“."
    f = fehlende(inst)
    return (False, "In ComfyUI fehlen TRELLIS-2-Dateien: " + ", ".join(f) + ". Hilfe: Seitenleiste „🧊 3D einrichten“ lädt sie herunter.") if f else (True, "")


# ---------------------------------------------------------------- Ablaufplan für ComfyUI
def ablauf(bild: str, stufe: str, seed: int, hell: str = "") -> dict:
    """hell = aufgehellte Fassung des Bildes, aus der dann die Grobform entsteht; Details und Farben kommen aus einer leicht aufgehellten ("fein_…").
    Arbeitsablauf im API-Format, nach der offiziellen TRELLIS-2-Vorlage von ComfyUI (ohne Vorschauen)."""
    form, remesh, dreiecke, textur = STUFEN[stufe]
    p: dict = {}

    def n(k, art, **ein):
        p[k] = {"class_type": art, "inputs": ein}
        return k

    def sampler(k, model, pos, neg, lat, saat, schritte, cfg, plan="normal"):
        return n(k, "KSampler", model=model, positive=pos, negative=neg, latent_image=lat, seed=saat, steps=schritte, cfg=cfg,
                 sampler_name="euler", scheduler=plan, denoise=1.0)
    n("bild", "LoadImage", image=bild)
    n("dino", "CLIPVisionLoader", clip_name=DATEIEN["clip_vision"])
    n("modell", "UNETLoader", unet_name=DATEIEN["diffusion_models"], weight_dtype="default")
    n("vae_form", "VAELoader", vae_name=DATEIEN["vae"])
    n("vae_farbe", "VAELoader", vae_name=DATEIEN["vae "])
    n("bgm", "LoadBackgroundRemovalModel", bg_removal_name=DATEIEN["background_removal"])
    n("maske", "RemoveBackground", bg_removal_model=["bgm", 0], image=["bild", 0], resolution=1024)
    n("maske_b", "MaskToImage", mask=["maske", 0])
    n("maske_s", "SaveImage", images=["maske_b", 0], filename_prefix="agent/maske")
    n("frei", "ImageCropToMask", images=["bild", 0], masks=["maske", 0], width=1024, height=1024, pad_factor=1.1, grow_mask=0, background="#000000")
    n("bed", "Trellis2Conditioning", clip_vision_model=["dino", 0], image=["frei", 0])
    grob = "bed"
    if hell:
        n("bild_h", "LoadImage", image=hell)
        n("frei_h", "ImageCropToMask", **{**p["frei"]["inputs"], "images": ["bild_h", 0]})
        grob = n("bed_h", "Trellis2Conditioning", clip_vision_model=["dino", 0], image=["frei_h", 0])
        n("bild_f", "LoadImage", image=f"fein_{bild}")
        p["frei"]["inputs"]["images"] = ["bild_f", 0]
    n("cfg_a", "CFGOverride", model=["modell", 0], cfg=1.0, start_percent=.667, end_percent=1.0)
    n("res_a", "RescaleCFG", model=["cfg_a", 0], multiplier=.7)
    n("sam_a", "ModelSamplingSD3", model=["res_a", 0], shift=5.0)
    n("cfg_b", "CFGOverride", model=["modell", 0], cfg=1.0, start_percent=.769, end_percent=1.0)
    n("res_b", "RescaleCFG", model=["cfg_b", 0], multiplier=.5)
    # 1. grobe Struktur, 2. Form, 3. Form fein, 4. Farbe
    n("leer", "EmptyTrellis2LatentStructure", batch_size=1)
    sampler("struktur", ["sam_a", 0], [grob, 0], [grob, 1], ["leer", 0], seed, 12, 7.5)
    n("voxel", "VaeDecodeStructureTrellis2", samples=["struktur", 0], vae=["vae_form", 0], resolution="32")
    n("form", "Trellis2ShapeStage", positive=["bed", 0], negative=["bed", 1], voxel=["voxel", 0])
    sampler("form_s", ["res_b", 0], ["form", 0], ["form", 1], ["form", 2], seed + 1, 20, 7.5)
    n("fein", "Trellis2UpsampleStage", positive=["form", 0], negative=["form", 1], shape_latent=["form_s", 0], vae=["vae_form", 0], target_resolution=form)
    letzte, quelle = sampler("fein_s", ["res_b", 0], ["fein", 0], ["fein", 1], ["fein", 2], seed + 2, 12, 7.5, "simple"), "fein"
    n("netz", "VaeDecodeShapeTrellis", samples=[letzte, 0], vae=["vae_form", 0])
    n("farbe", "Trellis2TextureStage", positive=[quelle, 0], negative=[quelle, 1], shape_latent=[letzte, 0])
    sampler("farbe_s", ["modell", 0], ["farbe", 0], ["farbe", 1], ["farbe", 2], seed + 3, 12, 1.0)
    n("farbvoxel", "VaeDecodeTextureTrellis", samples=["farbe_s", 0], vae=["vae_farbe", 0], shape_subdivides=["netz", 1])
    # 5. sauberes Netz, UV, Texturen
    n("remesh", "RemeshMesh", **{"mesh": ["netz", 0], "resolution": remesh, "sign_mode": "solid", "sign_mode.fill": 20.0, "sign_mode.qef": False, "band": 1.0,
                                 "project_back": 0.0, "fix_poles": False, "smooth_iters": 12, "drop_small_components": .01, "precluster_max_verts": 20000000})
    n("klein", "DecimateMesh", mesh=["remesh", 0], target_face_count=dreiecke, placement_mode="midpoint")
    n("glatt", "MeshSmoothNormals", mesh=["klein", 0], crease_angle=180.0)
    n("uv", "UnwrapMesh", mesh=["glatt", 0], segmenter="pec", resolution=textur, padding=1, weld_distance=.0002)
    n("tex", "BakeTextureFromVoxel", mesh=["uv", 0], voxel_colors=["farbvoxel", 0], texture_size=textur, reference_mesh=["netz", 0])
    n("normal", "BakeNormalMapFromMesh", low_poly=["uv", 0], high_poly=["remesh", 0], resolution=textur, cage_distance=.05, ignore_backfaces=True)
    n("fertig", "ApplyTextureToMesh", mesh=["uv", 0], base_color=["tex", 0], metallic=["tex", 1], roughness=["tex", 2], normal_map=["normal", 0])
    n("norm2", "MeshSmoothNormals", mesh=["fertig", 0], crease_angle=180.0)
    n("sichern", "SaveGLB", mesh=["norm2", 0], filename_prefix="agent/modell")
    return p


SCHRITTE = {"maske": "Motiv freistellen", "bed": "Bild verstehen", "struktur": "Grobform", "form_s": "Form", "fein_s": "feine Form", "farbe_s": "Farben",
            "remesh": "Netz säubern", "uv": "UV-Abwicklung", "tex": "Texturen backen", "sichern": "speichern"}


# ---------------------------------------------------------------- Dienst
def laeuft() -> bool:
    try:
        return requests.get(f"{WURZEL}/system_stats", timeout=2).ok
    except requests.RequestException:
        return False


def anketten(proz: subprocess.Popen):
    """Windows beendet den Dienst automatisch mit, wenn die App abstürzt – sonst bliebe die Grafikkarte belegt."""
    try:
        import ctypes
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = w.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        k.CloseHandle.argtypes = [w.HANDLE]
        job = k.CreateJobObjectW(None, None)
        info = (ctypes.c_byte * 144)()               # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (64 Bit)
        ctypes.c_uint32.from_buffer(info, 16).value = 0x2000          # KILL_ON_JOB_CLOSE
        if k.SetInformationJobObject(job, 9, info, 144) and k.AssignProcessToJobObject(job, int(proz._handle)):
            return lambda: k.CloseHandle(job)
        k.CloseHandle(job)
    except Exception:  # noqa: BLE001 – nur ein zusätzliches Netz
        pass
    return lambda: None


class Dienst:
    """Eigener ComfyUI-Prozess. Als with-Block benutzen: Er wird auch bei Fehlern oder Abbruch sicher beendet."""

    def __init__(self, ordner: Path, stop: threading.Event | None = None) -> None:
        self.ordner, self.stop = ordner, stop or threading.Event()
        self.proz: subprocess.Popen | None = None

    def __enter__(self) -> "Dienst":
        if laeuft():
            raise Bild3DError(f"Auf Port {PORT} läuft schon eine Umwandlung. Warte, bis sie fertig ist.")
        inst = installation()
        if not inst:
            raise Bild3DError(KEIN_COMFY)
        for u in ("in", "out", "tmp", "user"):
            (self.ordner / u).mkdir(parents=True, exist_ok=True)
        o = lambda u: str(self.ordner / u)
        db = (self.ordner / "user" / "agent.db").as_posix()
        befehl = [str(inst["python"]), "-s", str(inst["main"]), "--listen", HOST, "--port", str(PORT), "--disable-auto-launch", "--disable-all-custom-nodes",
                  "--offline", "--preview-method", "none", "--output-directory", o("out"), "--input-directory", o("in"), "--temp-directory", o("tmp"),
                  "--user-directory", o("user"), "--database-url", f"sqlite:///{db}"]
        if inst["pfade"]:
            befehl += ["--extra-model-paths-config", str(inst["pfade"])]
        # Umgebung der eigenen (gebauten) App nicht vererben, sonst findet das fremde Python falsche Bibliotheken
        umg = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "_MEI", "_PYI", "QT_"))}
        self.log = open(self.ordner / "dienst.log", "w", encoding="utf-8", errors="replace")
        self.proz = subprocess.Popen(befehl, cwd=str(self.ordner), stdout=self.log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=umg,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.kette = anketten(self.proz)
        ende = time.time() + START_MAX
        try:
            while not laeuft():
                if self.stop.wait(1):
                    raise Bild3DError("Abgebrochen.")
                if self.proz.poll() is not None:
                    raise Bild3DError("ComfyUI ließ sich nicht starten: " + self.logende())
                if time.time() > ende:
                    raise Bild3DError(f"ComfyUI war nach {START_MAX} s nicht bereit.")
        except BaseException:
            self.__exit__()
            raise
        return self

    def logende(self) -> str:
        try:
            z = [x.strip() for x in (self.ordner / "dienst.log").read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
            return " | ".join(z[-3:])[-400:]
        except OSError:
            return "kein Protokoll"

    def __exit__(self, *_a) -> None:
        if self.proz and self.proz.poll() is None:
            try:
                import psutil
                kinder = psutil.Process(self.proz.pid).children(recursive=True)
            except Exception:  # noqa: BLE001
                kinder = []
            self.proz.terminate()      # nur unser eigener Prozess und seine Kinder
            for k in kinder:
                try:
                    k.terminate()
                except Exception:  # noqa: BLE001
                    pass
            try:
                self.proz.wait(15)
            except subprocess.TimeoutExpired:
                self.proz.kill()
        if getattr(self, "kette", None):
            self.kette()
            self.kette = None
        if getattr(self, "log", None):
            self.log.close()


def rechnen(ordner: Path, bild: str, stufe: str, seed: int, stop: threading.Event, melden, dienst: Dienst | None = None, hell: bool = False) -> tuple[Path, Path | None]:
    """Schickt den Auftrag an den laufenden Dienst und wartet. Ergebnis: (GLB-Datei, Maske des Motivs)"""
    name = f"{uuid.uuid4().hex[:10]}.png"
    (ordner / "in").mkdir(parents=True, exist_ok=True)
    vorbereiten(bild, ordner / "in" / name)
    if hell:
        vorbereiten(bild, ordner / "in" / f"hell_{name}", .5)
        vorbereiten(bild, ordner / "in" / f"fein_{name}", .7)
    r = requests.post(f"{WURZEL}/prompt", json={"prompt": ablauf(name, stufe, seed, f"hell_{name}" if hell else ""), "client_id": "lokaler-agent"}, timeout=60)
    d = r.json()
    if r.status_code != 200 or d.get("node_errors"):
        raise Bild3DError("ComfyUI lehnt den Auftrag ab: " + json.dumps(d.get("node_errors") or d.get("error") or d, ensure_ascii=False)[:500])
    pid, ende, gemeldet = d["prompt_id"], time.time() + RECHNEN_MAX, 0.0
    start = time.time()
    while True:
        if stop.wait(2):
            raise Bild3DError("Abgebrochen.")
        if dienst and dienst.proz and dienst.proz.poll() is not None:
            raise Bild3DError("ComfyUI ist beim Rechnen abgestürzt (meist zu wenig Speicher): " + dienst.logende())
        if time.time() > ende:
            raise Bild3DError(f"Nach {RECHNEN_MAX // 60} Minuten nicht fertig – abgebrochen.")
        try:
            h = requests.get(f"{WURZEL}/history/{pid}", timeout=30).json().get(pid)
        except (requests.RequestException, ValueError):
            continue
        if time.time() - gemeldet > 20:
            gemeldet = time.time()
            melden(f"🧬 Bild → 3D läuft … {int(time.time() - start)} s")
        if not h:
            continue
        st = h.get("status", {})
        for art, info in st.get("messages", []):
            if art == "execution_error":
                was = SCHRITTE.get(str(info.get("node_id")), info.get("node_type"))
                raise Bild3DError(f"Fehler bei „{was}“: {str(info.get('exception_message'))[:300]}")
        if st.get("completed"):
            fund = {}
            for a in h.get("outputs", {}).values():
                for liste in a.values():
                    for f in liste if isinstance(liste, list) else []:
                        if isinstance(f, dict) and f.get("filename"):
                            fund[Path(f["filename"]).suffix.lower()] = ordner / "out" / f.get("subfolder", "") / f["filename"]
            if ".glb" in fund:
                return fund[".glb"], fund.get(".png")
            raise Bild3DError("ComfyUI meldet fertig, hat aber keine GLB-Datei geliefert.")


def umwandeln(bild: str, ziel: Path, stufe: str = "normal", seed: int | None = None,
              stop: threading.Event | None = None, melden=lambda _t: None, sprachmodell: tuple[str, str] | None = None) -> dict:
    """Bild -> GLB unter ziel. sprachmodell = (Ollama-Adresse, Name): wird vorher aus dem Grafikspeicher entladen."""
    geht, grund = verfuegbar()
    if not geht:
        raise Bild3DError(grund)
    if not os.path.isfile(bild):
        raise Bild3DError("Das Bild gibt es nicht mehr.")
    stop = stop or threading.Event()
    stufe = stufe if stufe in STUFEN else "normal"
    if sprachmodell:
        entladen(*sprachmodell)
    frei = vram_frei()
    if frei is not None and frei < VRAM_NOETIG:
        raise Bild3DError(f"Auf der Grafikkarte sind nur {frei:.1f} GB frei, nötig sind etwa {VRAM_NOETIG:.0f}. Bitte ComfyUI, Spiele und andere "
                          "Grafikprogramme schließen und es erneut versuchen.")
    from .paths import data_root
    ordner = data_root() / "bild3d"
    start = time.time()
    melden("🧬 Bild → 3D: TRELLIS 2 startet (Gemma macht so lange Platz auf der Grafikkarte) …")
    with Dienst(ordner, stop) as d:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        seed, beste, versuche = seed if seed is not None else random.randint(1, 2**31), -1.0, 0
        # Dunkle, stark gemalte Bilder hält TRELLIS für ein Gemälde und baut nur eine bemalte Platte.
        # Dann die Grobform aus einer aufgehellten Fassung holen (geprüft: hilft; glätten, anderer Hintergrund oder Rand helfen nicht).
        for versuch in range(3):
            try:
                glb, maske = rechnen(ordner, bild, stufe, seed + 101 * versuch, stop, melden, d, hell=versuch > 0)
            except Bild3DError:
                if beste < 0 or stop.is_set():
                    raise
                break                        # ein brauchbares Ergebnis liegt schon unter ziel
            versuche += 1
            if not versuch:
                farben = farbvorlage(bild, maske, ziel.with_suffix(".farben.png")) if maske else {}
            platt, dicke = platte(glb, farben)
            if dicke > beste:
                beste = dicke
                shutil.copy2(glb, ziel)
            if not platt:
                break
            melden("🧬 Bild → 3D: Das Ergebnis war nur eine flache Platte, neuer Versuch …")
    for u in ("in", "out", "tmp"):       # nur unser eigener Arbeitsordner
        shutil.rmtree(ordner / u, ignore_errors=True)
    return {"datei": str(ziel), "sekunden": round(time.time() - start), "stufe": stufe, "farben": farben, "versuche": versuche}


def platte(glb: Path, farben: dict) -> tuple[bool, float]:
    """(Fehlwurf?, Dicke im Verhältnis zur Größe). Flach allein reicht nicht: ein Schwert ist auch flach, hat aber den Umriss aus dem Bild."""
    import numpy as np
    try:
        roh = Path(glb).read_bytes()
        n = int.from_bytes(roh[12:16], "little")
        j, bin_ = json.loads(roh[20:20 + n]), roh[28 + n:]

        def lies(i, typ, k):
            a = j["accessors"][i]
            v = j["bufferViews"][a["bufferView"]]
            return np.frombuffer(bin_, typ, a["count"] * k, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, k)
        prim = j["meshes"][0]["primitives"][0]
        p = lies(prim["attributes"]["POSITION"], "<f4", 3)
        f = lies(prim["indices"], {5123: "<u2", 5125: "<u4"}[j["accessors"][prim["indices"]]["componentType"]], 1).reshape(-1, 3)
        gr = np.ptp(p, 0)
        dicke = float(gr.min() / max(gr.max(), 1e-9))
        if not farben.get("umriss"):
            return False, dicke
        a, b, c = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
        fl = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        z = np.random.default_rng(1)
        w = z.choice(len(f), 60000, p=fl / fl.sum())
        u, v = z.random((2, 60000, 1))
        u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
        q = (a[w] + u * (b[w] - a[w]) + v * (c[w] - a[w]) - p.min(0)) / np.maximum(gr, 1e-9)
        g = np.zeros((64, 64), bool)
        g[(63 - q[:, 1] * 63.99).astype(int).clip(0, 63), (q[:, 0] * 63.99).astype(int).clip(0, 63)] = True
        ref = np.array([c == "1" for c in farben["umriss"]]).reshape(64, 64)
        if g.mean() > .93 and ref.mean() < .85:       # füllt die ganze Fläche aus, das Motiv aber nicht: Rückwand
            return True, min(dicke, .09)
        return dicke < .1 and float((g & ref).sum() / max(1, (g | ref).sum())) < .7, dicke
    except Exception:  # noqa: BLE001 – im Zweifel das Ergebnis nehmen
        return False, 1.0


# ---------------------------------------------------------------- Bild
def vorbereiten(bild: str, ziel: Path, gamma: float = 1) -> None:
    """Jedes Format -> PNG ohne Transparenz, höchstens 2048 px; gamma < 1 hellt auf"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    q = QImage(bild)
    if q.isNull():
        raise Bild3DError("Das Bild lässt sich nicht lesen.")
    if max(q.width(), q.height()) > 2048:
        q = q.scaled(2048, 2048, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    b = QImage(q.size(), QImage.Format_RGB32)
    b.fill(Qt.white)
    p = QPainter(b)
    p.drawImage(0, 0, q)
    p.end()
    if gamma != 1:
        import numpy as np
        x = (_feld(b) ** gamma * 255).astype(np.uint8).copy()
        b = QImage(x.data, b.width(), b.height(), 3 * b.width(), QImage.Format_RGB888).copy()
    b.save(str(ziel), "PNG")


def _feld(q):
    import numpy as np
    from PySide6.QtGui import QImage
    q = q.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3].reshape(q.height(), q.width(), 3).astype(np.float32) / 255


def farbvorlage(bild: str, maske: Path, ziel: Path) -> dict:
    """Farbbild für die Korrektur in Blender: links das Motiv von vorne, rechts eine ruhige Fassung für Seiten und Rücken.
    Dazu Umriss (64×64) und mittlere Farbe des Motivs."""
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    try:
        m = QImage(str(maske))
        q0 = QImage(bild)
        q = QImage(q0.size(), QImage.Format_RGB32)
        q.fill(Qt.white)
        p = QPainter(q)
        p.drawImage(0, 0, q0)
        p.end()
        f = _feld(m)[..., 0] > .5
        ys, xs = np.nonzero(f)
        if len(ys) < 200:
            return {}
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        fx, fy = q.width() / m.width(), q.height() / m.height()
        q = q.copy(int(x0 * fx), int(y0 * fy), max(1, int((x1 - x0) * fx)), max(1, int((y1 - y0) * fy)))
        m = m.copy(int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        gross = lambda k: (_feld(q.scaled(k, k, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)), _feld(m.scaled(k, k, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))[..., 0] > .9)
        klein, km = gross(64)
        ruhig = np.zeros_like(klein)
        for y in range(64):
            for x in range(64):
                for r in (9, 18, 64):
                    u = np.s_[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
                    if km[u].sum() >= 12:
                        f_ = klein[u][km[u]]             # häufigste Farbe der Umgebung, nicht gemischt (sonst Flecken)
                        s_ = (f_ * 5.99).astype(int) @ (36, 6, 1)
                        ruhig[y, x] = np.median(f_[s_ == np.bincount(s_).argmax()], 0)
                        break
        N = 1024
        vorn, vm = gross(N)
        hinten = np.repeat(np.repeat(ruhig, N // 64, 0), N // 64, 1)
        vorn = np.where(vm[..., None], vorn, hinten)          # außerhalb des Motivs kein Hintergrund
        ganz = (np.concatenate([vorn, hinten], 1).clip(0, 1) * 255).astype(np.uint8).copy()
        QImage(ganz.data, 2 * N, N, 6 * N, QImage.Format_RGB888).save(str(ziel), "PNG")
        umriss = _feld(m.scaled(64, 64, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))[..., 0] > .5
        return {"bild": str(ziel), "umriss": "".join("1" if v else "0" for v in umriss.ravel()), "mittel": [float(v) for v in klein[km].mean(0)],
                "seiten": float((x1 - x0) / (y1 - y0))}
    except Exception:  # noqa: BLE001 – ohne Korrektur geht es auch
        return {}


def entladen(root: str, modell: str) -> None:
    """Sprachmodell aus dem Grafikspeicher nehmen und warten, bis es wirklich weg ist"""
    try:
        requests.post(f"{root}/api/generate", json={"model": modell, "keep_alive": 0}, timeout=30)
        for _ in range(40):
            if not any(m.get("name") == modell for m in requests.get(f"{root}/api/ps", timeout=5).json().get("models", [])):
                return
            time.sleep(.5)
    except (requests.RequestException, ValueError):
        pass


def vram_frei() -> float | None:
    try:
        from . import sysinfo
        g = sysinfo.main_gpu(sysinfo.snapshot())
        return g.vram_total - g.vram_used if g and g.vram_used is not None else None
    except Exception:  # noqa: BLE001
        return None
