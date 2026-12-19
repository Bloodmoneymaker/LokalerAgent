"""Baut beide Installer nach setup/fertig/. Vorher build.ps1 ausführen (liefert dist/LokalerAgent).

    .venv\\Scripts\\python.exe setup\\setup_bauen.py
"""
import gzip
import hashlib
import io
import os
import struct
import subprocess
import tarfile
import zipfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
AUS = HIER / "fertig"
AUS.mkdir(exist_ok=True)


def skills():
    return sorted(p for p in (WURZEL / "skills").rglob("*") if p.is_file() and (p.suffix == ".md" or p.name == ".initialisiert"))


def windows() -> None:
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    stub = WURZEL / "build" / "stub.exe"
    subprocess.run([str(csc), "/nologo", "/target:winexe", "/optimize+", "/codepage:65001", f"/out:{stub}", f"/win32icon:{WURZEL / 'assets/icon.ico'}",
                    f"/win32manifest:{HIER / 'setup.manifest'}", "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                    "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", str(HIER / "Setup.cs")], check=True)
    ziel, kopf, dist = AUS / "LokalerAgent-Setup.exe", stub.read_bytes(), WURZEL / "dist/LokalerAgent"
    roh = WURZEL / "build" / "paket.zip"
    with zipfile.ZipFile(roh, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(dist.rglob("*")):
            rel = p.relative_to(dist)
            if p.is_file() and rel.parts[0] != "skills" and "__pycache__" not in rel.parts:
                z.write(p, rel.as_posix())
        for p in skills():
            z.write(p, p.relative_to(WURZEL).as_posix())
    with open(ziel, "wb") as f:
        f.write(kopf)
        with open(roh, "rb") as q:
            while b := q.read(1 << 20):
                f.write(b)
        f.write(struct.pack("<q", len(kopf)) + b"LAGENT01")
    roh.unlink()
    print(f"{ziel.name}: {ziel.stat().st_size / 1e6:.0f} MB")


def arch() -> None:
    dateien = [WURZEL / n for n in ("main.py", "README.md", "requirements.txt")] + skills()
    dateien += sorted((WURZEL / "lokaler_agent").rglob("*.py"))
    dateien += [WURZEL / "assets" / n for n in ("icon.png", "icon.ico", "blender_kit.py")]
    puffer = io.BytesIO()
    with gzip.GzipFile(fileobj=puffer, mode="wb", mtime=0) as g, tarfile.open(fileobj=g, mode="w") as t:
        for p in dateien:
            daten = p.read_bytes()
            if p.suffix in (".py", ".md", ".txt"):
                daten = daten.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(p.relative_to(WURZEL).as_posix())
            info.size, info.mode, info.mtime = len(daten), 0o644, int(p.stat().st_mtime)
            t.addfile(info, io.BytesIO(daten))
    paket = puffer.getvalue()
    kopf = (HIER / "arch_kopf.sh").read_bytes().replace(b"\r\n", b"\n").replace(b"@SUMME@", hashlib.sha256(paket).hexdigest().encode())
    ziel = AUS / "LokalerAgent-Setup-Arch.sh"
    ziel.write_bytes(kopf + paket)
    print(f"{ziel.name}: {ziel.stat().st_size / 1e3:.0f} KB, {len(dateien)} Dateien")


if __name__ == "__main__":
    arch()
    windows()
