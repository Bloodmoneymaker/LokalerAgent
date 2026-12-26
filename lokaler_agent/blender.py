"""Blender-Anbindung: spricht direkt mit dem Blender-Add-on „MCP“ (Blender Lab) auf localhost:9876.

Das Add-on nimmt JSON + Null-Byte entgegen und führt Python in Blender aus. Kleine Modelle schreiben solchen
Code nur schlecht selbst – deshalb bekommt das Modell fertige Werkzeuge (blender__*), deren Logik im Baukasten
assets/blender_kit.py steckt: tolerante Eingaben, verständliche Fehler, Prüfung auf schwebende Teile, Vorschaubild.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
import os
import re
import socket
import sys
import time
import uuid
import zlib
from pathlib import Path

PREFIX = "blender__"
HOST, PORT = "127.0.0.1", 9876
TIMEOUT = 180
KONTEXT_MAX = 32768      # reicht für Skill, Werkzeuge, Bild und mehrere Verbesserungsrunden
HAENGT = ("Blender antwortet nicht: Auf localhost:9876 nimmt zwar etwas Verbindungen an, beantwortet aber nichts. Entweder ist "
          "Blender gerade beschäftigt (Rendern, offener Dialog), oder der MCP-Server darin hängt. Lösung: kurz warten, sonst Blender neu "
          "starten. Sag das dem Nutzer, probiere es nicht weiter.")
OFFLINE = ("Blender nicht erreichbar – ist Blender offen und im MCP-Add-on der Server gestartet "
           "(localhost:9876)?")
NUR_LESEN = {"szene", "ansicht"}
RUNDEN_MAX = 9       # so viele Änderungen an einem Modell je Auftrag
MIT_BILD = {"bild_zu_3d", "mech_bauen", "vorlage_bauen", "skizze_bauen", "kaefer_bauen", "modell_bauen", "fahrzeug_bauen", "kreatur_bauen", "figur_bauen", "aendern"}     # danach automatisch ein Vorschaubild
FORMATE = ("blend", "glb", "fbx", "stl", "png")


class BlenderError(Exception):
    pass


def neues_motiv(auftrag: str) -> bool:
    """„Baue mir einen Drachen“ = etwas anderes als das ältere Bild im Chat. Im Zweifel False: das Bild gilt weiter."""
    if re.search(r"\bbild|foto|nachbau|nachbild|sowas|so ein|referenz|skizze|zeichnung|screenshot|vorlage|\bwie (?:auf|im|das|der|die)\b"
                 r"|noch ?mal|erneut|\bweiter|probier|versuch", auftrag.lower()):
        return False
    verb = r"\b(?i:baue?|bau|erstelle?|erzeuge?|modelliere?|generiere?|mache?|mach|kreiere?)\b"
    fueller = r"(?:\s+(?i:mir|uns|mal|bitte|jetzt|dann|nun|noch|auch|doch|schnell|als nächstes))*"
    masse = r"(?i:meter|zentimeter|cm|m|stück|bisschen|wenig|tick|paar)\b"
    return bool(re.search(verb + fueller + r"\s+(?:(?i:eine?[nmrs]?|nen?|zwei|drei|vier)\s+(?!" + masse + r")\w|[A-ZÄÖÜ][a-zäöüß]{2,})", auftrag))


def is_blender(name: str) -> bool:
    return name.startswith(PREFIX)


# ---------------------------------------------------------------- Verbindung
def _kit() -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return (base / "assets" / "blender_kit.py").read_text(encoding="utf-8")


# Zwei verbreitete Add-ons benutzen beide Port 9876 und können sogar gleichzeitig darauf lauschen – wer antwortet, ist dann
# Zufall. Deshalb vor jedem Aufruf kurz fragen, wer dran ist:
#   „lab“   = „MCP“ von Blender Lab:            {"type": "execute"}, Ende mit Nullbyte
#   „ahuja“ = „MCP for Blender“ (S. Ahuja):     {"type": "execute_code"}, ohne Nullbyte (mit wartet es ewig)
_zuletzt = "lab"
_MARKE = "@@LOKALER_AGENT@@"
_HUELLE = """import contextlib, io, json, traceback
_ns, _aus = {"result": {}}, io.StringIO()
try:
    with contextlib.redirect_stdout(_aus):
        exec(%r, _ns)
    _r = {"status": "ok", "result": _ns.get("result")}
except Exception:
    _r = {"status": "error", "message": traceback.format_exc()}
_r["stdout"] = _aus.getvalue()
print(%r + json.dumps(_r, default=repr))
"""


def _anfrage(daten: dict, art: str, timeout: float) -> dict:
    """Eine Anfrage, eine Antwort. socket.timeout = keine Antwort."""
    frist = time.monotonic() + timeout
    with socket.create_connection((HOST, PORT), timeout=4) as s:
        s.settimeout(timeout)
        s.sendall(json.dumps(daten).encode("utf-8") + (b"\0" if art == "lab" else b""))
        buf = bytearray()
        while True:
            s.settimeout(max(.05, frist - time.monotonic()))
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            if art == "lab":
                if b"\0" in chunk:
                    break
            elif chunk.rstrip().endswith(b"}"):     # kein Endzeichen: fertig, sobald es gültiges JSON ist
                try:
                    return json.loads(buf.decode("utf-8"))
                except ValueError:
                    pass
    raw = bytes(buf).split(b"\0", 1)[0]
    if not raw:
        raise BlenderError("Blender hat die Verbindung ohne Antwort beendet.")
    return json.loads(raw.decode("utf-8"))


def _wer_antwortet(timeout: float) -> str:
    """„lab“ oder „ahuja“ – fragt abwechselnd, bis einer antwortet; das zuletzt gültige zuerst."""
    global _zuletzt
    frist, warten = time.monotonic() + timeout, 3.0
    while True:
        for art in (_zuletzt, "ahuja" if _zuletzt == "lab" else "lab"):
            probe = {"type": "execute", "code": "result = {}", "strict_json": False} if art == "lab" else {"type": "ping"}
            try:
                r = _anfrage(probe, art, warten)
            except (socket.timeout, ConnectionResetError, ValueError, BlenderError):
                continue
            if r.get("status") == ("ok" if art == "lab" else "success"):
                _zuletzt = art
                return art
        if time.monotonic() >= frist:
            raise BlenderError(HAENGT)
        warten = 8.0


def ausfuehren(code: str, timeout: float = TIMEOUT) -> dict:
    """Führt Python in Blender aus und liefert die Antwort (status/result/message/stdout), egal welches der beiden Add-ons läuft."""
    try:
        art = _wer_antwortet(min(timeout, 30))
        if art == "lab":
            return _anfrage({"type": "execute", "code": code, "strict_json": False}, art, timeout)
        r = _anfrage({"type": "execute_code", "params": {"code": _HUELLE % (code, _MARKE)}}, art, timeout)
    except socket.timeout as e:
        raise BlenderError(HAENGT) from e
    except OSError as e:
        raise BlenderError(OFFLINE) from e
    text = str((r.get("result") or {}).get("result", "")) if isinstance(r.get("result"), dict) else ""
    if r.get("status") != "success" or _MARKE not in text:
        return {"status": "error", "message": str(r.get("message") or "Unerwartete Antwort von Blender.")}
    return json.loads(text.rsplit(_MARKE, 1)[1])


def connect(cat) -> tuple["Blender | None", str]:
    """(Verbindung, "") – oder (None, Hinweis). Wirft nie."""
    if not getattr(cat, "allow_blender", False):
        return None, ""
    try:
        socket.create_connection((HOST, PORT), timeout=2).close()
        return Blender(), ""
    except OSError:
        return None, OFFLINE


# ---------------------------------------------------------------- Werkzeuge für das Modell
def _fn(name, desc, props, required=()):
    return {"type": "function", "function": {"name": PREFIX + name, "description": desc, "parameters": {
        "type": "object", "properties": props, "required": list(required)}}}


_S = {"type": "string"}
_N = {"type": "number"}
_B = {"type": "boolean"}


def _v(d):
    return {"type": "array", "items": {"type": "number"}, "description": d}


def _s(d, enum=None):
    return {"type": "string", "description": d, **({"enum": enum} if enum else {})}


TEIL = {"type": "object", "properties": {
    "form": _s("Grundform", ["quader", "abgerundet", "kugel", "halbkugel", "zylinder", "kegel", "kegelstumpf",
                             "pyramide", "keil", "torus", "rohr", "kristall", "felsen"]),
    "name": _s("sprechender Name, z.B. tischbein"),
    "position": _v("MITTE des Teils [x,y,z] in Metern, z = Höhe"),
    "an": _s("Name eines FRÜHEREN Teils, an das dieses bündig angesetzt wird – dann stimmt die Höhe bzw. der Abstand automatisch"),
    "seite": _s("bei an: wo; Standard oben", ["oben", "unten", "vorne", "hinten", "links", "rechts"]),
    "groesse": _v("volle Breite, Tiefe, Höhe [x,y,z]"),
    "drehung": _v("Grad um [x,y,z]"),
    "farbe": _s("Name (rot, holz, petrol …) oder #rrggbb"),
    "oberflaeche": _s("", ["matt", "glanz", "metall", "leuchtend", "glas", "holz", "stein", "panzerstahl"]),
    "punkte": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
               "description": "nur rohr: Verlauf [[x,y,z],…]"},
    "dicke": {"type": "array", "items": {"type": "number"}, "description": "nur rohr: Durchmesser von Anfang bis Ende"},
    "spiegeln": _s("x = Kopie auf der anderen Seite (links/rechts), y = vorne/hinten", ["x", "y"]),
    "kreis": {"type": "integer", "description": "so viele Kopien im Kreis (Blütenblätter, Speichen, Mühlenflügel)"},
    "kreis_achse": _s("Drehachse: z = liegender Kreis (Standard), y = stehendes Rad von vorne, x = Rad von der Seite", ["z", "y", "x"]),
    "kreis_mitte": _v("Mittelpunkt des Kreises, Standard [0,0,0]"),
    "koerper": {"type": "boolean", "description": "true = verschmilzt mit allen anderen koerper-Teilen zu einer "
                                                  "organischen Haut (Tiere, Figuren)"},
    "schweben": {"type": "boolean", "description": "true = Teil soll absichtlich frei schweben (Wolke, Mond)"},
}, "required": ["form", "farbe"]}

QUALI = _s("Standard hoch = glatt, runde Kanten; lowpoly nur, wenn der Nutzer Low-Poly will", ["hoch", "mittel", "lowpoly"])
SCHEMAS = [
    _fn("szene", "Zeigt, welche Modelle in Blender stehen; mit name die Teile dieses Modells samt Lage.", {"name": _S}),
    _fn("modell_bauen", "Fügt Teile mit 3D-Koordinaten hinzu (ergaenzen=true) oder baut Räumliches, das keine klare Vorderansicht hat. "
        "Für neue Motive lieber skizze_bauen. Gleicher Name = wird ersetzt. Vorne ist -y, oben ist +z, Boden ist z=0.",
        {"name": _S, "teile": {"type": "array", "items": TEIL},
         "ergaenzen": {"type": "boolean", "description": "true = Teile zum vorhandenen Modell hinzufügen bzw. "
                                                         "gleichnamige ersetzen"},
         "position": _v("Platz in der Szene; weglassen = freier Platz"), "qualitaet": QUALI}, ["name", "teile"]),
    _fn("figur_bauen", "Baut ein fertiges Tier, einen Vogel oder Menschen mit richtigen Proportionen. Für Hund, Katze, "
        "Fuchs, Bär, Hase, Drache, Pinguin, Eule, Ente, Mensch, Zwerg … IMMER dieses Werkzeug nehmen, danach Extras ergänzen.",
        {"name": _S, "art": _s("Tierart oder mensch, z.B. fuchs, katze, baer, hase, drache, pinguin, eule, vogel, mensch"),
         "farbe": _s("Fell/Gefieder, bei Menschen das Oberteil"), "bauchfarbe": _s("Bauch und Gesicht, bei Menschen die Hose"),
         "akzentfarbe": _s("Pfoten, Schnabel, Füße, Schuhe, Flügel"), "augenfarbe": _S,
         "ohren": _s("", ["spitz", "rund", "lang", "haengend", "keine"]), "schnauze": _s("", ["kurz", "lang"]),
         "schwanz": _s("", ["buschig", "duenn", "kurz", "keine"]),
         "schal": _s("Farbe des Schals; weglassen = kein Schal"), "hut": _s("Farbe des Huts; weglassen = kein Hut"),
         "hoerner": _s("", ["ja", "keine"]), "fluegel": {"type": "boolean", "description": "z.B. Drache, Fee"},
         "haarfarbe": _s("nur Mensch"), "hautfarbe": _s("nur Mensch"), "bart": _s("nur Mensch: Bartfarbe"), "umhang": _s("nur Mensch: Farbe"),
         "ruestung": _s("nur Mensch: Farbe der kompletten Metallrüstung mit Helm"), "helm": _s("nur Mensch: Helmfarbe oder keine"),
         "waffe": _s("nur Mensch, in der rechten Hand", ["schwert", "axt", "hammer", "keule", "zauberstab", "keine"]),
         "schild": _s("nur Mensch: Farbe des Schilds am linken Arm"),
         "niedlich": {"type": "boolean", "description": "großer Kopf, große Augen; nur wenn der Nutzer niedlich will"},
         "hoehe": {"type": "number", "description": "Höhe in Metern"}, "position": _v(""), "qualitaet": QUALI}, ["name", "art", "farbe"]),
    _fn("mech_bauen", "Baut einen detaillierten schweren Kampfmech/Kampfroboter mit Panzerplatten, Reaktor, Waffen. Für Roboter, Mech, Cyborg, "
        "Kampfmaschine IMMER dieses Werkzeug (außer der Nutzer will ausdrücklich einen niedlichen Roboter).",
        {"name": _S, "farbe": _s("Panzerung"), "akzentfarbe": _s("Streifen, Kanten"), "leuchtfarbe": _s("Visier, Reaktor, Klingen"),
         "waffe_links": _s("", ["kanone", "minigun", "klinge", "klauen"]), "waffe_rechts": _s("", ["kanone", "minigun", "klinge", "klauen"]),
         "schulterwaffe": _s("", ["raketen", "kanonen", "keine"]), "bauart": _s("", ["leicht", "normal", "schwer"]),
         "hoehe": {"type": "number", "description": "Höhe in Metern, Standard 4"}, "position": _v(""), "qualitaet": QUALI}, ["name", "farbe"]),
    _fn("kaefer_bauen", "Baut eine detaillierte gepanzerte Kreatur auf 4 bis 8 Krallenbeinen: Käfer, Insekt, Skorpion, Krabbe, Alien-Bestie "
        "mit Rückenpanzer. Nehmen, wenn die Kreatur flach am Boden steht, viele Beine oder einen Panzer hat.",
        {"name": _S, "farbe": _s("weiche Körperteile"), "panzerfarbe": _s("Panzer und Beinschienen"), "krallenfarbe": _s("Krallen, Dornen, Zähne"),
         "augenfarbe": _S, "beine": {"type": "integer", "description": "4, 6 oder 8"},
         "panzer": _s("", ["kuppel", "segmente", "keiner"]), "stacheln": _s("Dornen auf dem Rücken", ["viele", "wenige", "keine"]),
         "arme": _s("erhobene Klingenarme", ["sicheln", "keine"]), "schwanz": _s("", ["keiner", "skorpion"]), "glut": _s("Farbe glühender Risse in Haut und Panzer (Lava, Gift, Magie); weglassen = keine"),
         "hoehe": {"type": "number", "description": "Höhe in Metern, Standard 3"},
         "variante": {"type": "integer", "description": "Zufallszahl"}, "position": _v(""), "qualitaet": QUALI}, ["name", "farbe", "panzerfarbe"]),
    _fn("fahrzeug_bauen", "Baut ein fertiges, detailliertes Fahrzeug. Für Auto, Traktor und LKW IMMER dieses Werkzeug nehmen.",
        {"name": _S, "art": _s("", ["auto", "traktor", "lkw"]), "farbe": _s("Lack"),
         "akzentfarbe": _s("Traktor: Felgen und Streifen; LKW: Laderaum; Auto: Stoßstangen"), "scheibenfarbe": _S,
         "position": _v(""), "qualitaet": QUALI}, ["name", "art", "farbe"]),
    _fn("kreatur_bauen", "Baut ein fertiges, hochwertiges Monster (Maul, Zähne, Augen, Krallen). Für Monster, "
        "Dämon, Troll, Yeti IMMER dieses Werkzeug nehmen.",
        {"name": _S, "farbe": _s("Haut"), "bauchfarbe": _S, "augenfarbe": _S, "hornfarbe": _S,
         "stachelfarbe": _s("Farbe von Kristallen/Stacheln"), "glut": _s("Farbe glühender Risse in Haut und Panzer (Lava, Gift, Magie); weglassen = keine"),
         "ruestung": _s("Farbe einer schweren Stahlrüstung (Schulterpanzer mit Dornen, Armschienen, Gürtel); weglassen = keine"),
         "haltung": _s("", ["gorilla", "zweibeinig"]), "augen": {"type": "integer", "description": "1 bis 6"},
         "hoerner": _s("", ["keine", "kurz", "gebogen", "widder"]),
         "ruecken": _s("", ["keine", "kristalle", "stacheln"]), "schwanz": _B, "zaehne": _B,
         "freundlich": {"type": "boolean", "description": "true = ohne böse Augenbrauen"},
         "kopf": {"type": "number", "description": "Kopfgröße 0.6–1.6"}, "arme": {"type": "number", "description": "Armdicke 0.6–1.6"},
         "bauch": {"type": "number", "description": "Bauchumfang 0.6–1.6"}, "sockel": _B,
         "hoehe": {"type": "number", "description": "Gesamthöhe in Metern, Standard 4"},
         "variante": {"type": "integer", "description": "Zufallszahl für andere Details"}, "position": _v(""), "qualitaet": QUALI},
        ["name", "farbe"]),
    _fn("aendern", "Ändert ein Modell („Tisch“) oder ein Teil („Tisch/platte“).",
        {"name": _s("Modell oder Modell/teil"), "nutzer_objekt": {"type": "boolean", "description": "true nur, wenn der Nutzer ausdrücklich sein eigenes Objekt ändern lassen will"}, "farbe": _s("nur für ein Teil"), "oberflaeche": _S, "position": _v("neuer Ort; bei Teilen ab der Modellmitte"),
         "verschieben": _v("um so viel verschieben"), "drehung": _v("Grad"),
         "skalierung": {"type": "number", "description": "2 = doppelt so groß"}}, ["name"]),
    _fn("loeschen", "Löscht ein Modell oder ein Teil („Tisch/platte“).", {"name": _S, "nutzer_objekt": _B}, ["name"]),
    _fn("ansicht", "Zeigt dir ein Bild des Modells.",
        {"name": _s("weglassen = alle"), "von": _s("", ["schraeg", "vorne", "hinten", "links", "rechts", "oben"])}),
    _fn("skelett_bauen", "Gibt einem Modell aus figur_bauen, kreatur_bauen oder kaefer_bauen ein Skelett (Bones) mit fertigen Gewichten.", {"name": _S}, ["name"]),
    _fn("animieren", "Bewegt ein Modell als Endlosschleife. Figuren und Kreaturen: atmen bis schiessen (das Skelett entsteht automatisch). "
        "Alle Modelle: drehen bis pulsieren. Mehrere Aufrufe = mehrere Animationen, die alle mit exportiert werden. "
        "Räder oder Mühlenflügel drehen: name='Modell/teilname', art='drehen'.",
        {"name": _S, "art": _s("", ["atmen", "laufen", "rennen", "winken", "springen", "angreifen", "bruellen", "tanzen", "fliegen", "schiessen",
                                    "drehen", "schweben", "huepfen", "wippen", "pulsieren", "stopp"]),
         "achse": _s("nur drehen, Standard automatisch", ["x", "y", "z"]),
         "sekunden": {"type": "number", "description": "Dauer einer Runde; weglassen = passend"}}, ["name", "art"]),
    _fn("bild_zu_3d", "Verwandelt das Bild des Nutzers mit TRELLIS 2 in ein echtes, detailliertes 3D-Modell mit Texturen (dauert 2–5 Minuten). "
        "Liegt ein Bild vor, IMMER zuerst dieses Werkzeug. Das Ergebnis ist EIN Netz ohne einzelne Teile und ohne Skelett.",
        {"name": _S, "hoehe": {"type": "number", "description": "Höhe in Metern, Standard 2"},
         "qualitaet": _s("Standard normal; hoch nur auf Wunsch (dauert länger)", ["normal", "hoch"]), "position": _v("")}, ["name"]),
    _fn("skizze_bauen", "Macht aus einer 2D-Ansicht ein 3D-Modell. Du gibst für jedes Teil nur an, WO es im Bild des Nutzers liegt. Ohne Bild: stell dir "
        "eine Zeichnung des Motivs von vorne vor (1000×1000, oben=0) und gib die Lage darin an. 3D-Maße und Tiefe rechnet die App. "
        "Für ALLES ohne fertiges Werkzeug (Schneemann, Pflanze, Möbel, Gebäude, Gerät). Alle Teile in einem Aufruf (10–30), auch "
        "kleine. Verbessern: mit korrigierter Liste erneut aufrufen.",
        {"name": _S, "teile": {"type": "array", "items": {"type": "object", "properties": {
            "name": _s("sprechend, z.B. auge_links"),
            "form": _s("", ["abgerundet", "quader", "kugel", "halbkugel", "zylinder", "kegel", "kegelstumpf", "pyramide", "scheibe", "ring", "kristall", "felsen", "rohr"]),
            "farbe": _s("#rrggbb aus dem Bild"), "oberflaeche": _s("", ["matt", "glanz", "metall", "leuchtend", "glas", "holz", "stein"]),
            "box_2d": _v("[oben, links, unten, rechts] im Bild, 0–1000"),
            "punkte": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}, "description": "nur rohr (Kabel, Schwanz, gebogener Arm): [[y,x],…] 0–1000"},
            "dicke": {"type": "number", "description": "nur rohr, 0–1000"}, "tiefe": {"type": "number", "description": "0–1000, weglassen = automatisch"},
            "ebene": _s("nur wenn nötig", ["vorne", "hinten"]), "koerper": {"type": "boolean", "description": "true = weich verschmelzen (Tiere, Pflanzen)"},
            "beidseitig": {"type": "boolean", "description": "nur Seitenansicht: gibt es auch auf der anderen Seite (Bein, Rad, Ohr)"}}, "required": ["name", "form", "farbe"]}},
         "ansicht": _s("wie das Motiv im Bild steht", ["vorne", "seite_blickt_links", "seite_blickt_rechts"]),
         "hoehe": {"type": "number", "description": "Höhe in Metern, Standard 2"}, "qualitaet": QUALI}, ["name", "teile"]),
    _fn("vergleich", "Zeigt links das Bild des Nutzers und rechts dein Modell nebeneinander.",
        {"name": _S, "von": _s("Blickrichtung wie im Bild", ["schraeg", "vorne", "hinten", "links", "rechts", "oben"])}, ["name"]),
    _fn("vorlage_speichern", "Speichert ein gebautes Modell als eigene, wiederverwendbare Vorlage.",
        {"name": _s("Modell in Blender"), "vorlage": _s("kurzer Name der Vorlage, z.B. roboter"),
         "beschreibung": _s("Wenn … gebaut werden soll")}, ["name", "vorlage", "beschreibung"]),
    _fn("vorlage_bauen", "Baut ein Modell aus einer selbst gespeicherten Vorlage.",
        {"vorlage": _S, "name": _s("Name des neuen Modells"),
         "farben": {"type": "object", "description": "nur was anders sein soll, je Teil: {\"kopf\":\"blau\",\"arm\":\"#333333\"}"},
         "hoehe": {"type": "number", "description": "Höhe in Metern"}, "position": _v("")}, ["vorlage", "name"]),
    _fn("speichern", "Speichert in den Arbeitsordner: .blend (ganze Szene), .glb/.fbx/.stl (Export), .png (Bild).",
        {"datei": _s("z.B. tisch.glb"), "name": _s("nur dieses Modell")}, ["datei"]),
]
PYTHON_SCHEMA = _fn(
    "python", "NUR wenn kein anderes blender__-Werkzeug passt: führt bpy-Python in Blender aus. Ergebnis in das dict "
    "result schreiben, z.B. result={'n': len(bpy.data.objects)}.", {"code": _S}, ["code"])
NAMEN = [s["function"]["name"].removeprefix(PREFIX) for s in SCHEMAS] + ["python"]

ANLEITUNG = f"""BLENDER ist verbunden. Seine Werkzeuge beginnen mit {PREFIX}. Der Nutzer sieht jede Änderung live.
- Für alles in Blender NUR diese Werkzeuge nutzen. Keine Skriptdateien schreiben, nichts installieren, keinen Server starten.
- STIL: Standard ist düster, wuchtig, kampfbereit („badass“): dunkle Grundfarben (#2b2f2a, #3a1512, #20242c), ein glühender Akzent,
  Dornen, Panzerung, Narben. Monster gern mit ruestung und glut. Bunt, rund oder niedlich NUR, wenn der Nutzer das sagt oder sein Bild es zeigt.
- Roboter/Mech/Cyborg: {PREFIX}mech_bauen. Monster/Dämon/Troll: {PREFIX}kreatur_bauen. Gepanzerte/vielbeinige Kreatur, Insekt, Alien: {PREFIX}kaefer_bauen. Tier/Vogel/Mensch/Ritter: {PREFIX}figur_bauen. Auto/Traktor/LKW: {PREFIX}fahrzeug_bauen.
  Alles andere (Gegenstand, Pflanze, Gebäude, Schneemann …): {PREFIX}skizze_bauen – auch ohne Bild. Vorher den Skill „blender-modellieren“ laden.
- Nach jedem Bau bekommst du ein Bild. Sieh es an, vergleiche es mit dem Auftrag und verbessere, was nicht stimmt.
- Verbessern heißt: dasselbe Bau-Werkzeug mit korrigierten Angaben und gleichem Namen erneut aufrufen. Einzelne Teile: {PREFIX}aendern.
- Standard ist hohe Qualität (glatt). Nur wenn der Nutzer Low-Poly sagt: qualitaet=lowpoly.
- Bones/Skelett: {PREFIX}skelett_bauen. Bewegung: {PREFIX}animieren (laufen, winken, angreifen …). Nie selbst Knochen per Python bauen.
- Hat der Nutzer ein Bild angehängt und gibt es {PREFIX}bild_zu_3d: ZUERST und nur dieses Werkzeug nehmen, fertig ist das Modell. Danach nicht
  nachbauen. Animieren geht dort nur mit drehen, schweben, huepfen, wippen, pulsieren. Will der Nutzer laufen/angreifen oder Bones: passendes
  Werkzeug mit Skelett (kaefer_bauen, kreatur_bauen …) nehmen und den Unterschied sagen.
- Bild, aber kein {PREFIX}bild_zu_3d: Beschreibe zuerst in Stichpunkten, was du siehst (Körperform, Zahl der Beine, Panzer, Hörner, Dornen,
  Farben als #rrggbb). Wähle danach das Werkzeug, dessen Körperform am besten passt, und übersetze JEDES Merkmal in einen Parameter.
  Passt kein fertiges Werkzeug: {PREFIX}skizze_bauen und jedes Teil im Bild mit box_2d zeigen.
  Vergleiche am Ende dein Ergebnis mit dem Bild des Nutzers und sag ehrlich, was abweicht.
- Will der Nutzer eine eigene Vorlage, oder gibt es für ein Motiv keine: Skill „blender-vorlage-erstellen“ laden.
- „automatisch_angedockt“: Diese Teile hingen in der Luft und wurden ans Modell geschoben. Prüfe im Bild, ob sie richtig sitzen.
- „WARNUNG_schwebt“: Diese Teile sind viel zu weit weg. Position korrigieren (Absicht: schweben=true).
- Objekte des Nutzers („andere_objekte“) nie ohne Auftrag ändern oder löschen."""

PRUEFUNG = ("SELBSTPRÜFUNG vor der Abschlussmeldung: Sieh dir das Modell mit blender__ansicht an (einmal von=„schraeg“, bei "
            "Bedarf von=„hinten“). Beschreibe ZUERST neutral, was du im Bild siehst, als hättest du es nicht gebaut: Welche Form hat "
            "jedes Teil, wo sitzt es? Würde ein Fremder das Ding sofort erkennen? Such aktiv nach Fehlern. Geh DANN die "
            "Vorgaben der Aufgabe (und das Bild des Nutzers, falls eins angehängt ist) einzeln durch. Fehlt etwas, schwebt ein Teil oder stimmt eine Farbe nicht: jetzt korrigieren (dasselbe "
            "Bau-Werkzeug mit verbesserten Angaben oder blender__aendern). Stimmt alles, melde kurz das Ergebnis.")


# ---------------------------------------------------------------- vom Bild zu 3D
def _zahlen(x, n: int) -> list[float] | None:
    try:
        x = [float(v) for v in x]
    except (TypeError, ValueError):
        return None
    return x if len(x) == n else None


def _pixel(pfad: str, kante: int):
    """Bild als numpy-Feld (Höhe, Breite, 3), längste Kante = kante"""
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    im = QImage(pfad)
    if im.isNull():
        return None
    im = im.scaled(kante, kante, Qt.KeepAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB888)
    roh = np.frombuffer(im.constBits(), dtype=np.uint8).reshape(im.height(), im.bytesPerLine())
    return roh[:, :im.width() * 3].reshape(im.height(), im.width(), 3).astype(np.int16).copy()


def _motiv(px):
    """Maske des Motivs vor einfarbigem Hintergrund – oder None, wenn der Hintergrund unruhig ist (Foto)"""
    import numpy as np
    rand = np.concatenate([px[0], px[-1], px[:, 0], px[:, -1]])
    hg = np.median(rand, axis=0)
    if (np.abs(rand - hg).max(axis=1) > 40).mean() > .15:
        return None
    m = np.abs(px - hg).max(axis=2) > 34
    return m if m.mean() > .01 else None


def aehnlichkeit(vorlage: str, bild: str) -> float | None:
    """0–1: Wie gut passen Umriss, Seitenverhältnis und Farbverteilung? None = nicht messbar."""
    import numpy as np
    teile = []
    for pfad in (vorlage, bild):
        px = _pixel(pfad, 320)
        m = _motiv(px) if px is not None else None
        if m is None:
            return None
        ys, xs = np.where(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        iy = np.linspace(y0, y1 - 1, 64).astype(int)
        ix = np.linspace(x0, x1 - 1, 64).astype(int)
        teile.append((m[iy][:, ix], px[iy][:, ix].astype(float), (x1 - x0) / (y1 - y0)))
    (ma, pa, va), (mb, pb, vb) = teile
    beide = ma & mb
    umriss = beide.sum() / max((ma | mb).sum(), 1)

    def ton(p):        # Farbton ohne Helligkeit plus etwas Helligkeit: das Rendering ist schattiert, die Vorlage nicht
        s = p.sum(axis=2, keepdims=True) + 60
        return np.concatenate([p / s * 2.2, p.mean(axis=2, keepdims=True) / 255 * .45], axis=2)
    abstand = np.abs(ton(pa) - ton(pb)).sum(axis=2)[beide]
    farbe = float(1 - np.clip(abstand / .8, 0, 1).mean()) if beide.any() else 0.0
    return float(.4 * umriss + .45 * farbe + .15 * min(va, vb) / max(va, vb))


def einrasten(teile: list, pfad: str) -> int:
    """Kleine Modelle treffen Boxen nur ungefähr. Liegt dort im Bild eine einfarbige Fläche, übernimmt die App deren genaue Grenzen und Farbe."""
    import numpy as np
    px = _pixel(pfad, 420)
    if px is None:
        return 0
    H, W = px.shape[:2]
    hg = np.median(np.concatenate([px[0], px[-1], px[:, 0], px[:, -1]]), axis=0)
    n = 0
    for t in teile:
        b = _zahlen(t.get("box_2d"), 4) if isinstance(t, dict) and not t.get("punkte") else None
        if not b:
            continue
        y0, y1, x0, x1 = min(b[0], b[2]) * H / 1000, max(b[0], b[2]) * H / 1000, min(b[1], b[3]) * W / 1000, max(b[1], b[3]) * W / 1000
        a, c, d, e = max(0, int(y0)), min(H, int(y1) + 1), max(0, int(x0)), min(W, int(x1) + 1)
        if c - a < 2 or e - d < 2:
            continue
        aus = px[a:c, d:e].reshape(-1, 3)
        aus = aus[np.abs(aus - hg).max(axis=1) > 30]
        if len(aus) < 4:
            continue
        # die häufigsten Farben im Kasten ausprobieren und die Fläche nehmen, die am besten zum Kasten passt
        q, zahl = np.unique(aus // 24, axis=0, return_counts=True)
        bestes = (0.0, None, None)
        for k in np.argsort(-zahl)[:4]:
            ton = np.median(aus[(aus // 24 == q[k]).all(axis=1)], axis=0)
            m = np.abs(px - ton).max(axis=2) < 26
            # zusammenhängende Fläche durch schrittweises Wachsen ab dem Kasten
            f = np.zeros_like(m)
            f[a:c, d:e] = m[a:c, d:e]
            for _ in range(160):
                g = f.copy()
                g[1:] |= f[:-1]; g[:-1] |= f[1:]; g[:, 1:] |= f[:, :-1]; g[:, :-1] |= f[:, 1:]
                g &= m
                if (g == f).all():
                    break
                f = g
            # mehrere gleichfarbige Inseln im Kasten: die größte zählt
            f = _groesste(f)
            ys, xs = np.where(f)
            if len(ys) < 6:
                continue
            fy0, fy1, fx0, fx1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            s = max(0, min(y1, fy1) - max(y0, fy0)) * max(0, min(x1, fx1) - max(x0, fx0))
            iou = s / max((y1 - y0) * (x1 - x0) + (fy1 - fy0) * (fx1 - fx0) - s, 1)
            if iou > bestes[0]:
                bestes = (iou, (fy0, fx0, fy1, fx1), ton)
        if bestes[0] >= .3:
            fy0, fx0, fy1, fx1 = bestes[1]
            t["box_2d"] = [round(float(v), 1) for v in (fy0 / H * 1000, fx0 / W * 1000, fy1 / H * 1000, fx1 / W * 1000)]
            t["farbe"] = "#%02x%02x%02x" % tuple(int(v) for v in bestes[2])
            n += 1
    return n


def _groesste(f):
    import numpy as np
    rest, best = f.copy(), np.zeros_like(f)
    while rest.sum() > best.sum():
        i = np.zeros_like(f)
        y, x = np.argwhere(rest)[0]
        i[y, x] = True
        while True:
            g = i.copy()
            g[1:] |= i[:-1]; g[:-1] |= i[1:]; g[:, 1:] |= i[:, :-1]; g[:, :-1] |= i[:, 1:]
            g &= rest
            if (g == i).all():
                break
            i = g
        if i.sum() > best.sum():
            best = i
        rest &= ~i
    return best


def teile_aus_bild(teile, breite: int, hoch: int, hoehe=None) -> list[dict]:
    """box_2d = [oben, links, unten, rechts] in 0–1000 -> Teile mit Position und Größe in Metern.

    Was im Bild innerhalb eines größeren Teils liegt (Auge im Kopf), wird auf dessen Vorderseite gesetzt."""
    if not isinstance(teile, list) or not teile or not all(isinstance(t, dict) for t in teile):
        raise BlenderError('teile muss eine Liste sein, z.B. [{"name":"kopf","form":"abgerundet","farbe":"#2aa6a0","box_2d":[160,320,390,680]}]')
    ps = []
    teile = [dict(t) for t in teile]
    for t in teile:          # benannte Kanten statt Liste (ohne Bild eindeutiger für das Modell)
        k = [t.get(x) for x in ("oben", "links", "unten", "rechts")]
        if None not in k and not t.get("box_2d"):
            t["box_2d"] = k
    for i, t in enumerate(teile):
        name = str(t.get("name") or f"teil{i + 1}")
        form = str(t.get("form") or "abgerundet").lower()
        p = {"t": t, "name": name, "form": form, "i": i}
        if form.startswith("rohr") and not t.get("punkte") and (t.get("box_2d") or t.get("box")):
            form = p["form"] = "zylinder"
        if form.startswith("rohr") or t.get("punkte"):
            pts = [_zahlen(q, 2) for q in (t.get("punkte") or [])]
            if len(pts) < 2 or None in pts:
                raise BlenderError(f"Teil {name}: rohr braucht punkte als [[y,x],[y,x],…] in 0–1000.")
            d = t.get("dicke") or 20
            d = [float(v) for v in d] if isinstance(d, list) else [float(d)]
            p.update(form="rohr", pts=[(x * breite / 1000, -y * hoch / 1000) for y, x in pts], dicke=[max(4, v) * breite / 1000 for v in d])
            xs, zs = [q[0] for q in p["pts"]], [q[1] for q in p["pts"]]
            r = max(p["dicke"]) / 2
            x0, x1, z0, z1 = min(xs) - r, max(xs) + r, min(zs) - r, max(zs) + r
        else:
            b = _zahlen(t.get("box_2d") or t.get("box"), 4)
            if not b:
                raise BlenderError(f"Teil {name}: Lage fehlt. Nötig sind oben, unten, links, rechts (0–1000) oder box_2d=[oben, links, unten, rechts].")
            y0, y1, x0, x1 = min(b[0], b[2]), max(b[0], b[2]), min(b[1], b[3]), max(b[1], b[3])
            x0, x1, z0, z1 = x0 * breite / 1000, x1 * breite / 1000, -y1 * hoch / 1000, -y0 * hoch / 1000
        p.update(x=(x0 + x1) / 2, z=(z0 + z1) / 2, w=max(x1 - x0, 2), h=max(z1 - z0, 2))
        ps.append(p)
    unten, oben = min(p["z"] - p["h"] / 2 for p in ps), max(p["z"] + p["h"] / 2 for p in ps)
    links, rechts = min(p["x"] - p["w"] / 2 for p in ps), max(p["x"] + p["w"] / 2 for p in ps)
    gross = max(ps, key=lambda p: p["w"] * p["h"])
    mitte = gross["x"] if abs(gross["x"] - (links + rechts) / 2) < (rechts - links) * .1 else (links + rechts) / 2
    try:
        ziel = float(hoehe or 2)
    except (TypeError, ValueError):
        ziel = 2.0
    s = (ziel if ziel > 0 else 2.0) / max(oben - unten, 1)
    for p in ps:
        p.update(x=(p["x"] - mitte) * s, z=(p["z"] - unten) * s, w=p["w"] * s, h=p["h"] * s)
        if p["form"] == "rohr":
            p["pts"] = [((x - mitte) * s, (z - unten) * s) for x, z in p["pts"]]
            p["dicke"] = [d * s for d in p["dicke"]]
    spann = (rechts - links) * s
    # fast symmetrische Paare und mittige Teile gerade rücken – Boxen aus dem Bild sind nie ganz genau
    for i, p in enumerate(ps):
        if p["form"] == "rohr":
            continue
        if abs(p["x"]) < spann * .03:
            p["x"] = 0.0
            continue
        for q in ps[i + 1:]:
            if q["form"] == p["form"] and abs(p["x"] + q["x"]) < spann * .07 and abs(p["z"] - q["z"]) < ziel * .05 and abs(p["w"] - q["w"]) < .35 * max(p["w"], q["w"]):
                x, z, w, h = (abs(p["x"]) + abs(q["x"])) / 2, (p["z"] + q["z"]) / 2, (p["w"] + q["w"]) / 2, (p["h"] + q["h"]) / 2
                vz = 1 if p["x"] > 0 else -1
                p.update(x=vz * x, z=z, w=w, h=h)
                q.update(x=-vz * x, z=z, w=w, h=h)
                break
    rund = ("kugel", "halbkugel", "felsen", "kristall")
    saeule = ("zylinder", "kegel", "kegelstumpf", "pyramide")
    fertig: list[dict] = []
    for p in sorted(ps, key=lambda p: -p["w"] * p["h"]):
        halter = None
        for q in fertig:
            ux = min(p["x"] + p["w"] / 2, q["x"] + q["w"] / 2) - max(p["x"] - p["w"] / 2, q["x"] - q["w"] / 2)
            uz = min(p["z"] + p["h"] / 2, q["z"] + q["h"] / 2) - max(p["z"] - p["h"] / 2, q["z"] - q["h"] / 2)
            if q["form"] != "rohr" and ux > 0 and uz > 0 and ux * uz > .72 * p["w"] * p["h"] and q["w"] * q["h"] > 1.5 * p["w"] * p["h"]:
                if halter is None or q["w"] * q["h"] < halter["w"] * halter["h"]:
                    halter = q
        klein = min(p["w"], p["h"])
        tiefe = p["t"].get("tiefe")
        try:
            d = float(tiefe) * breite / 1000 * s if tiefe else 0
        except (TypeError, ValueError):
            d = 0
        if 0 < d < .1 * klein and float(tiefe) <= 20 and p["form"] in rund + saeule:
            d = 0           # „1.5“ war in Metern gedacht und machte aus einem Turm ein Blatt Papier: Tiefe automatisch
            p["t"].pop("tiefe")
        if d <= 0:
            d = (klein if p["form"] in rund else p["w"] if p["form"] in saeule else klein * .3 if p["form"] in ("scheibe", "ring") else
                 klein * (.3 if halter else .8))
        p["d"] = d
        ebene = str(p["t"].get("ebene") or "")
        if halter and "hint" not in ebene:
            nx, nz = (p["x"] - halter["x"]) / (halter["w"] / 2), (p["z"] - halter["z"]) / (halter["h"] / 2)
            p["halter"] = True
            tief = halter["d"] / 2
            if halter["form"] in rund:
                tief *= max(.2, 1 - nx * nx - nz * nz) ** .5
            elif halter["form"] in saeule:
                tief *= max(.2, 1 - nx * nx) ** .5
            p["y"] = halter["y"] - tief - d * (.2 if p["form"] in rund else .3)
        else:
            p["y"] = gross.get("d", d) * (.55 if "hint" in ebene else -.5 if "vor" in ebene else 0)
        fertig.append(p)
    out = []
    for p in sorted(ps, key=lambda p: p["i"]):
        t = p["t"]
        n = {"name": p["name"], "farbe": t.get("farbe"), "oberflaeche": t.get("oberflaeche"), "koerper": t.get("koerper")}
        r = lambda v: round(v, 4)
        if p["form"] == "rohr":
            n.update(form="rohr", punkte=[[r(x), r(p["y"]), r(z)] for x, z in p["pts"]], dicke=[r(d) for d in p["dicke"]])
        elif p["form"] in ("scheibe", "ring"):
            n.update(form="zylinder" if p["form"] == "scheibe" else "torus", position=[r(p["x"]), r(p["y"]), r(p["z"])], groesse=[r(p["w"]), r(p["h"]), r(p["d"])], drehung=[90, 0, 0])
        elif p["form"] == "zylinder" and p["w"] > 1.5 * p["h"] and not t.get("tiefe"):       # liegender Zylinder
            n.update(form="zylinder", position=[r(p["x"]), r(p["y"]), r(p["z"])], groesse=[r(p["h"]), r(p["h"]), r(p["w"])], drehung=[0, 90, 0])
        else:
            n.update(form=p["form"], position=[r(p["x"]), r(p["y"]), r(p["z"])], groesse=[r(p["w"]), r(p["d"]), r(p["h"])])
        if p["form"] == "kegelstumpf" and (t.get("umgedreht") or any(w in p["name"].lower() for w in ("topf", "eimer", "becher", "schale", "vase", "tasse", "kübel"))):
            n["drehung"] = [180, 0, 0]          # Gefäße sind oben weiter als unten
        if t.get("beidseitig") and str(t["beidseitig"]).lower() not in ("false", "nein", "0"):
            versatz = -p["y"] if p.get("halter") else gross["d"] * .3      # Auge: auf die Kopfseite, Bein: unter den Rumpf
            if p["form"] == "rohr":
                n["punkte"] = [[x, r(-versatz), z] for x, _y, z in n["punkte"]]
            else:
                n["position"][1] = r(-versatz)
            n["spiegeln"] = "y"
        out.append({k: v for k, v in n.items() if v is not None})
    return out


# ---------------------------------------------------------------- eigene Vorlagen
def vorlagen_ordner() -> Path:
    from .paths import data_root
    return data_root() / "blender_vorlagen"


def _kurz(x: str) -> str:
    x = str(x or "").strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        x = x.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", x).strip("-")[:40]


def vorlagen() -> dict[str, dict]:
    out = {}
    for f in sorted(vorlagen_ordner().glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d.get("plan"), list):
                out[f.stem] = d
        except (OSError, ValueError):
            continue      # eine kaputte Datei darf die anderen nicht blockieren
    return out


_FARB_EXTRA = ("schal", "hut", "bart", "umhang", "ruestung", "helm", "schild")


def farbstellen(plan: list) -> dict[str, str]:
    """Was lässt sich umfärben? Teilname bzw. Parameter -> jetzige Farbe"""
    out: dict[str, str] = {}
    for _w, a in plan:
        for t in a.get("teile") or []:
            if isinstance(t, dict) and t.get("farbe"):
                out[str(t.get("name") or t.get("form"))] = str(t["farbe"])
        for k, v in a.items():
            if (k.endswith("farbe") or k in _FARB_EXTRA) and isinstance(v, str) and v and "name" not in a:
                out[k] = v
    return out


def umfaerben(plan: list, farben: dict) -> list:
    """Farben je Teil/Parameter ersetzen; eine Farbe als Schlüssel ({"rot": "blau"}) tauscht sie überall."""
    plan = json.loads(json.dumps(plan))
    stellen = farbstellen(plan)
    neu = {_kurz(k): v for k, v in (farben or {}).items() if v}
    bekannt = {_kurz(k) for k in stellen} | {_kurz(v) for v in stellen.values()}
    fremd = [k for k in neu if k not in bekannt]
    if fremd:
        raise BlenderError(f"farben: „{', '.join(fremd)}“ gibt es in der Vorlage nicht. Umfärbbar: "
                           + ", ".join(f"{k} ({v})" for k, v in stellen.items()))

    def tausch(name, alt):
        return neu.get(_kurz(name)) or neu.get(_kurz(alt)) or alt
    for _w, a in plan:
        for t in a.get("teile") or []:
            if isinstance(t, dict) and t.get("farbe"):
                t["farbe"] = tausch(t.get("name") or t.get("form"), str(t["farbe"]))
        for k in list(a):
            if (k.endswith("farbe") or k in _FARB_EXTRA) and isinstance(a[k], str) and a[k]:
                a[k] = tausch(str(a["name"]).split("/")[-1] if "name" in a else k, a[k])
    return plan


def vorlagen_text() -> str:
    v = vorlagen()
    if not v:
        return ""
    return ("\n- EIGENE VORLAGEN (passt eine, nimm {p}vorlage_bauen statt neu zu bauen): ".format(p=PREFIX)
            + "; ".join(f"{k} = {str(d.get('beschreibung', ''))[:90]}" for k, d in list(v.items())[:25]))


def pruef_zusatz(b: "Blender | None") -> str:
    """Autonomes Arbeiten: gelungene neue Motive von selbst als Vorlage festhalten"""
    if b is None or not b.letztes or not b.frei_gebaut or b.vorlage_gespeichert:
        return ""
    return (f"\nFür dieses Motiv gab es kein fertiges Werkzeug. Sobald das Modell gut erkennbar ist, speichere es ohne Rückfrage mit "
            f"{PREFIX}vorlage_speichern(name='{b.letztes}', vorlage='…', beschreibung='Wenn … gebaut werden soll') für das nächste Mal.")


def system_text(blender: "Blender | None", fehler: str) -> str:
    if blender is not None:
        return ANLEITUNG + vorlagen_text()
    if fehler:
        return (f"{fehler} Du hast deshalb gerade KEINE Blender-Werkzeuge. Geht es um Blender, sag dem Nutzer genau das: "
                "Blender öffnen, im MCP-Add-on den Server starten, Nachricht erneut senden. Baue keinen eigenen Ersatz.")
    return ""


def kontext(settings, num_ctx: int, why: str) -> tuple[int, str]:
    """Blender braucht selbst Grafikspeicher: Automatik begrenzen, damit das Modell auf der Karte bleibt."""
    if getattr(settings, "num_ctx", 0) or num_ctx <= KONTEXT_MAX:
        return num_ctx, why
    return KONTEXT_MAX, "Automatisch: begrenzt, weil Blender ebenfalls Grafikspeicher braucht."


def vram_warnung(root: str, model: str) -> str:
    """Hinweis, wenn andere Programme die Grafikkarte belegen und das Modell deshalb sehr langsam würde."""
    from . import ollama, sysinfo
    try:
        if any(m.get("name") == model for m in ollama.running(root)):
            return ""      # schon geladen – der belegte Speicher ist (auch) das Modell selbst
        size = next((m.get("size", 0) / 1e9 for m in ollama.installed_light(root) if m.get("name") == model), 0.0)
        gpu = sysinfo.main_gpu(sysinfo.snapshot())
        frei = gpu.vram_total - gpu.vram_used
    except Exception:  # noqa: BLE001 – nur ein Hinweis
        return ""
    if not size or frei >= size:
        return ""
    return (f"🐢 Auf der Grafikkarte sind nur {frei:.1f} GB frei, das Modell braucht etwa {size:.1f} GB. Es läuft deshalb "
            "sehr langsam. Schließe andere Programme mit Grafikspeicher (z.B. ComfyUI, Spiele).")


def _wert(x):
    """Kleine Modelle schicken Listen/Objekte oft als Text – hier wieder auspacken."""
    if isinstance(x, str) and x.strip()[:1] in ("[", "{"):
        for lesen in (json.loads, ast.literal_eval):
            try:
                return _wert(lesen(x.strip()))
            except (ValueError, SyntaxError):
                continue
    if isinstance(x, list):
        return [_wert(v) for v in x]
    if isinstance(x, dict):
        return {str(k).strip(): _wert(v) for k, v in x.items()}
    return x


def _fehlerzeile(msg: str) -> str:
    """Aus einem Traceback nur das Nützliche: letzte Zeile und Zeile im eigenen Code."""
    zeilen = [z for z in (msg or "").strip().splitlines() if z.strip()]
    ort = re.findall(r'File "<string>", line (\d+)', msg or "")
    return (zeilen[-1] if zeilen else "unbekannter Fehler") + (f" (Zeile {ort[-1]})" if ort else "")


class Blender:
    """Eine Agent-Sitzung mit Blender. call() liefert Text; ein neues Bild liegt danach in self.bild."""

    def __init__(self) -> None:
        self.bild: str | None = None
        self.referenz: str | None = None      # zuletzt vom Nutzer angehängtes Bild
        self.letztes = ""                     # zuletzt gebautes Modell
        self.schritte = 0                     # Bauschritte in diesem Auftrag
        self.frei_gebaut = False              # aus eigenen Teilen statt mit einer fertigen Vorlage
        self.vorlage_gespeichert = False
        self.wert: float | None = None        # gemessene Ähnlichkeit des letzten Vergleichs
        self.beste: dict[str, tuple[float, list]] = {}      # je Modell: (Wert, Bauplan) der besten Fassung
        self.rueckschritte = 0
        self.auftrag = ""                     # Text des Nutzers, um passende eigene Vorlagen zu erkennen
        self._umgeleitet = False
        self.sicht = "schraeg"                # Blickrichtung, die zum Bild des Nutzers passt
        self.runden: dict[str, int] = {}      # Änderungen je Modell (gegen endloses Nachbessern)
        self.stop = None                      # threading.Event des Agenten
        self.melden = lambda _text: None      # Zwischenstand für den Nutzer
        self.sprachmodell: tuple[str, str] | None = None      # (Ollama-Adresse, Name): macht für TRELLIS den Grafikspeicher frei
        self.umgewandelt = 0                  # Bild → 3D in diesem Auftrag
        self.bild3d_fehler = ""
        self.bild_neu = False                 # Bild hängt am aktuellen Auftrag (nicht an einem früheren)

    def tools(self, toolbox) -> list[dict]:
        schreiben = (PREFIX + "speichern", PREFIX + "vorlage_speichern")
        out = [s for s in SCHEMAS if toolbox.allow_write or s["function"]["name"] not in schreiben]
        weg = PREFIX + ("modell_bauen" if self.referenz else "vergleich")       # mit Bild: nur vom Bild ablesen, nie frei rechnen
        out = [s for s in out if s["function"]["name"] != weg]
        if not self._bild3d_geht():
            out = [s for s in out if s["function"]["name"] != PREFIX + "bild_zu_3d"]
        if not self.referenz:          # ohne Bild benannte Kanten verlangen, Zahlenlisten verdreht das Modell leicht
            out = json.loads(json.dumps(out))
            for s in out:
                if s["function"]["name"] == PREFIX + "skizze_bauen":
                    it = s["function"]["parameters"]["properties"]["teile"]["items"]
                    it["properties"].pop("box_2d")
                    it["properties"].pop("beidseitig")
                    for k, d in (("oben", "Oberkante, 0 = ganz oben"), ("unten", "Unterkante, 1000 = Boden"), ("links", "0 = linker Rand"), ("rechts", "1000 = rechter Rand")):
                        it["properties"][k] = {"type": "number", "description": d}
        return out + ([PYTHON_SCHEMA] if toolbox.allow_commands else [])   # freier Code nur mit Befehls-Recht

    def _run(self, werkzeug: str, args: dict) -> dict:
        # Der Baukasten bleibt in Blender geladen (je Version ein Modul); geschickt wird er nur, wenn er dort fehlt.
        args = {**args, "_letztes": self.letztes}
        kit = _kit()
        modul = "agent_kit_" + hashlib.md5(kit.encode()).hexdigest()[:10]
        aufruf = (f"import sys, json\nk = sys.modules.get({modul!r})\n"
                  f"result = k.RUN({werkzeug!r}, json.loads({json.dumps(args)!r})) if k else {{'kit_fehlt': True}}\n")
        r = ausfuehren(aufruf)
        if (r.get("result") or {}).get("kit_fehlt"):
            # Das Add-on liest je Takt nur ein Stück und bricht große Pakete nach wenigen Takten ab: komprimiert schicken
            paket = base64.b64encode(zlib.compress(kit.encode("utf-8"), 9)).decode("ascii")
            laden = (f"import sys, types, zlib, base64\nm = types.ModuleType({modul!r})\n"
                     f"exec(zlib.decompress(base64.b64decode('{paket}')).decode('utf-8'), m.__dict__)\n"
                     f"sys.modules[{modul!r}] = m\n")
            geladen = ausfuehren(laden)
            if "timed out" in str(geladen.get("message", "")):      # seltener Aussetzer des Add-ons bei großen Paketen
                time.sleep(1)
                geladen = ausfuehren(laden)
            if geladen.get("status") != "ok":
                raise BlenderError(f"Baukasten lädt nicht: {_fehlerzeile(geladen.get('message', ''))}")
            r = ausfuehren(aufruf)
        if r.get("status") != "ok":
            raise BlenderError(f"Blender meldet: {_fehlerzeile(r.get('message', ''))}")
        res = r.get("result") or {}
        if not res.pop("ok", False):
            raise BlenderError(res.get("fehler") or "Unbekannter Fehler im Baukasten.")
        return res

    def _bild(self, args: dict) -> dict:
        from .paths import data_root
        folder = data_root() / "screenshots" / time.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        ziel = folder / f"blender_{time.strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
        res = self._run("ansicht", {**args, "_bild": str(ziel)})
        if not ziel.is_file():
            raise BlenderError("Das Vorschaubild konnte nicht gerendert werden.")
        self.bild = str(ziel)
        return res

    def _bildfolge(self, name: str, phasen: list[int]) -> None:
        """Vier Momente einer Animation als ein Bild (2×2), damit das Modell die Bewegung beurteilen kann."""
        from PySide6.QtGui import QImage, QPainter
        bilder = []
        for f in phasen[:4]:
            self._bild({"name": name, "_frame": f, "pixel": 400})
            bilder.append(self.bild)
        ganz = QImage(800, 800, QImage.Format_RGB32)
        ganz.fill(0)
        p = QPainter(ganz)
        for i, b in enumerate(bilder):
            p.drawImage(i % 2 * 400, i // 2 * 400, QImage(b))
        p.end()
        ganz.save(bilder[0])
        for b in bilder[1:]:
            Path(b).unlink(missing_ok=True)
        self.bild = bilder[0]

    def _vergleich(self, args: dict) -> None:
        """Bild des Nutzers und Modell nebeneinander – kleine Modelle vergleichen so viel zuverlässiger."""
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage, QPainter
        if not self.referenz or not os.path.isfile(self.referenz):
            raise BlenderError("Der Nutzer hat in diesem Chat kein Bild angehängt. Nimm blender__ansicht.")
        self._bild({"name": args.get("name"), "von": args.get("von") or self.sicht, "pixel": 640})
        self.wert = aehnlichkeit(self.referenz, self.bild) if self.sicht != "schraeg" else None
        ganz = QImage(1290, 640, QImage.Format_RGB32)
        ganz.fill(Qt.white)
        p = QPainter(ganz)
        ref = QImage(self.referenz).scaled(640, 640, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawImage((640 - ref.width()) // 2, (640 - ref.height()) // 2, ref)
        p.drawImage(650, 0, QImage(self.bild))
        p.end()
        ganz.save(self.bild)

    def _vorlage_speichern(self, args: dict, toolbox) -> str:
        import shutil
        if not toolbox.allow_write:
            raise BlenderError("In diesem Projekt ist das Schreiben nicht erlaubt.")
        kurz = _kurz(args.get("vorlage") or args.get("name"))
        if not kurz:
            raise BlenderError("vorlage braucht einen Namen, z.B. roboter.")
        r = self._run("bauplan", {"name": args.get("name")})
        ordner = vorlagen_ordner()
        ordner.mkdir(parents=True, exist_ok=True)
        ziel = ordner / f"{kurz}.json"
        if ziel.exists():
            shutil.copy2(ziel, ordner / f"{kurz}.json.vorher")      # letzte Fassung bleibt als Sicherung
        self.vorlage_gespeichert = True
        stellen = farbstellen(r["plan"])
        ziel.write_text(json.dumps({"beschreibung": str(args.get("beschreibung") or "").strip()[:200], "umfaerbbar": stellen, "plan": r["plan"]},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            self._bild({"name": r["modell"]})
            shutil.copy2(self.bild, ordner / f"{kurz}.png")
        except Exception:  # noqa: BLE001 – die Vorlage ist trotzdem gespeichert
            pass
        return (f"OK: Vorlage „{kurz}“ gespeichert ({len(r['plan'])} Bauschritte). Umfärbbar: " + ", ".join(list(stellen)[:30])
                + f". Bauen mit {PREFIX}vorlage_bauen(vorlage='{kurz}', name='…').")

    def _plan_bauen(self, plan: list, name: str, position=None) -> dict:
        res: dict = {}
        for i, (werkzeug, a) in enumerate(plan):
            a = dict(a)
            a["name"] = name + "/" + str(a["name"]).split("/", 1)[-1] if "/" in str(a.get("name")) else name
            if i == 0 and position:
                a["position"] = position
            r = self._run(werkzeug, a)
            res = r if "modell" in r else res
        return res

    def _beste_behalten(self, name: str) -> str:
        """Gemessen statt geglaubt: Eine Änderung, die das Modell dem Bild unähnlicher macht, wird zurückgenommen."""
        if self.wert is None:
            return ""
        wert, k = self.wert, name.lower()
        alt = self.beste.get(k)
        if alt and wert < alt[0] - .004:
            self._plan_bauen(alt[1], name)
            self._vergleich({"name": name})
            self.rueckschritte += 1
            text = (f"\nGEMESSEN: Diese Fassung war dem Bild UNÄHNLICHER ({wert:.0%} statt {alt[0]:.0%}). Die App hat die bessere Fassung "
                    "wiederhergestellt; sie steht jetzt in Blender und im Bild.")
            if self.rueckschritte >= 2:
                self.runden[k] = RUNDEN_MAX
                text += " Weitere Änderungen sind gesperrt. Speichere bzw. melde jetzt diese Fassung."
            return text
        try:
            self.beste[k] = (wert, self._run("bauplan", {"name": name})["plan"])
        except BlenderError:
            return ""
        return f"\nGEMESSEN: Ähnlichkeit mit dem Bild {wert:.0%}" + (f" (vorher {alt[0]:.0%})." if alt else ". Nur ändern, wenn etwas Wichtiges fehlt.")

    def _vorlage_bauen(self, args: dict) -> dict:
        alle = vorlagen()
        kurz = _kurz(args.get("vorlage"))
        if kurz not in alle:
            raise BlenderError(f"Vorlage „{args.get('vorlage')}“ gibt es nicht. Vorhanden: " + (", ".join(alle) or "noch keine"))
        name = str(args.get("name") or kurz).strip().replace("/", "-")
        farben = args.get("farben") or {}
        if not isinstance(farben, dict):
            raise BlenderError('farben muss so aussehen: {"kopf": "blau", "arm": "#333333"}')
        res = self._plan_bauen(umfaerben(alle[kurz]["plan"], farben), name, args.get("position"))
        try:
            hoehe = float(args.get("hoehe") or 0)
        except (TypeError, ValueError):
            hoehe = 0
        if hoehe > 0 and res.get("groesse"):
            self._run("aendern", {"name": name, "skalierung": hoehe / max(res["groesse"][2], .01)})
            res = self._run("auf_boden", {"name": name, "z": res["von"][2]})
        res.pop("TIPP", None)
        return {**res, "aus_vorlage": kurz}

    # ---------- Nachbauen nach Bild ----------
    def passende_vorlage(self) -> str:
        """Eigene Vorlage, deren Name im Auftrag vorkommt (retro-roboter passt zu „roter Roboter“)"""
        if self.referenz:
            return ""          # ein neues Bild geht vor
        woerter = set(_kurz(self.auftrag[:400] and w) for w in re.findall(r"\w+", self.auftrag[:400]))
        for k in vorlagen():
            if any(len(t) >= 4 and any(w == t or (len(w) >= 5 and w.startswith(t)) for w in woerter) for t in k.split("-")):
                return k
        return ""

    def _bild3d_geht(self) -> bool:
        from . import bild3d
        return bool(self.referenz and os.path.isfile(self.referenz) and bild3d.verfuegbar()[0])

    def _bild_zu_3d(self, args: dict) -> dict:
        from . import bild3d
        from .paths import data_root
        if not self.referenz or not os.path.isfile(self.referenz):
            raise BlenderError("Der Nutzer hat kein Bild angehängt. Nimm ein anderes Bau-Werkzeug.")
        if self.umgewandelt >= 2:
            raise BlenderError("Das Bild wurde schon zweimal umgewandelt. Melde jetzt das Ergebnis.")
        name = str(args.get("name") or "Modell")
        try:                          # Schnelltest: sonst rechnet TRELLIS minutenlang und das Laden scheitert am Ende
            if ausfuehren("result = {}", timeout=10).get("status") != "ok":
                raise BlenderError(HAENGT)
        except BlenderError as e:
            raise BlenderError(f"{e} (Geprüft, bevor das Modell berechnet wird.)") from e
        # „hoch“ dauert ein Vielfaches: nur, wenn der Nutzer es wirklich verlangt (nicht bei „3 Meter hoch“)
        hoch = bool(re.search(r"(höchst|hoh|best|maximal|max)\w*\.?\s+(qualität|auflösung|detail)|detailliert|qualität\s+(hoch|max)", self.auftrag.lower()))
        ziel = data_root() / "bild3d_modelle" / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name)[:40]}_{time.strftime('%Y%m%d_%H%M%S')}.glb"
        try:
            r = bild3d.umwandeln(self.referenz, ziel, "hoch" if hoch else "normal",
                                 stop=self.stop, melden=self.melden, sprachmodell=self.sprachmodell)
        except bild3d.Bild3DError as e:
            self.bild3d_fehler = str(e)          # dann darf das Modell selbst bauen
            raise BlenderError(f"{e} Sag das dem Nutzer.") from e
        self.sicht = "schraeg"
        laden = {"name": name, "hoehe": args.get("hoehe"), "position": args.get("position"), "_datei": str(ziel), "_farben": r["farben"]}
        try:
            res = self._run("glb_laden", laden)
        except BlenderError:                     # das Modell ist schon berechnet: nur das Laden wiederholen
            time.sleep(2)
            try:
                res = self._run("glb_laden", laden)
            except BlenderError as e:
                self.bild3d_fehler = str(e)
                raise BlenderError(f"{e} Das Modell ist aber fertig berechnet: {ziel} – sag das dem Nutzer.") from e
        self.umgewandelt += 1
        self.bild3d_fehler = ""
        return {**res, "sekunden": r["sekunden"], "glb": str(ziel)}

    def umleiten(self, tool: str, args: dict) -> str:
        """Kleine Modelle folgen Hinweisen nicht zuverlässig – die zwei wichtigsten Wege setzt die App durch."""
        ergaenzen = str(args.get("ergaenzen") or "").lower() in ("true", "1", "ja")
        if tool == "aendern" and self.umgewandelt and (self.runden.get("bild3d", 0) or args.get("groesse") or args.get("skalierung")):
            return "NICHT AUSGEFÜHRT: Das Modell aus dem Bild ist fertig und hat schon die richtige Größe. Melde jetzt das Ergebnis."
        if tool == "aendern" and self.umgewandelt:
            self.runden["bild3d"] = 1
        fertig = ("kreatur_bauen", "kaefer_bauen", "mech_bauen", "figur_bauen", "fahrzeug_bauen", "vorlage_bauen")
        # Baukästen nur, wenn der Nutzer etwas will, das ein Modell aus dem Bild nicht kann (Skelett, Laufen …) oder selbst nach Einzelteilen fragt
        frei = re.search(r"skelett|knochen|bones?\b|\brig|geriggt|lauf|läuf|renn|angreif|angriff|wink|spring|tanz|flieg|atme|atmen|brüll|schieß|schiess"
                         r"|low.?poly|einzelteil|baukasten|vorlage", self.auftrag.lower())
        if (tool in ("modell_bauen", "skizze_bauen") or tool in fertig and self.bild_neu and not frei) and self._bild3d_geht() and not ergaenzen and not self.bild3d_fehler:
            return (f"NICHT AUSGEFÜHRT: Es liegt ein Bild des Nutzers vor. Nimm {PREFIX}bild_zu_3d(name='{args.get('name') or 'Modell'}') – das wird viel besser."
                    if not self.umgewandelt else "NICHT AUSGEFÜHRT: Das Modell aus dem Bild ist schon fertig. Nicht nachbauen, sondern das Ergebnis melden.")
        if tool in ("modell_bauen", "skizze_bauen") and not ergaenzen and not self._umgeleitet and not self.letztes:
            v = self.passende_vorlage()
            if v:
                self._umgeleitet = True
                stellen = farbstellen(vorlagen()[v]["plan"])
                return (f"NICHT AUSGEFÜHRT: Dafür gibt es schon deine gespeicherte Vorlage „{v}“. Baue sie mit {PREFIX}vorlage_bauen(vorlage='{v}', "
                        f"name='{args.get('name') or v}', farben={{…}}, hoehe=…). Umfärbbar (Teil: jetzige Farbe): "
                        + ", ".join(f"{k}: {f}" for k, f in list(stellen.items())[:30])
                        + ". Eine Farbe als Schlüssel tauscht sie überall. Passt die Vorlage wirklich nicht, ruf dein Werkzeug einfach noch einmal auf.")
        if tool == "modell_bauen" and self.referenz and not ergaenzen:
            return (f"NICHT AUSGEFÜHRT: Es liegt ein Bild des Nutzers vor. Nimm {PREFIX}skizze_bauen: dieselben Teile, aber statt position/groesse je Teil "
                    'box_2d=[oben, links, unten, rechts] (0–1000), abgelesen aus dem Bild. Beispiel: {"name":"kopf","form":"abgerundet","farbe":"#2aa6a0",'
                    '"box_2d":[160,320,390,680]}. Alle sichtbaren Teile in einem Aufruf.')
        return ""

    def _nach_bild(self, args: dict) -> dict:
        """Das Modell zeigt nur, WO im Bild jedes Teil liegt; Maße, Höhe und Tiefe rechnet die App."""
        from PySide6.QtGui import QImageReader
        breite, hoch = 1000, 1000            # ohne Bild: gedachte, quadratische Vorderansicht
        if self.referenz and os.path.isfile(self.referenz):
            gr = QImageReader(self.referenz).size()
            breite, hoch = gr.width(), gr.height()
            if isinstance(args.get("teile"), list):
                args = {**args, "teile": [dict(t) if isinstance(t, dict) else t for t in args["teile"]]}
                einrasten(args["teile"], self.referenz)
        teile = teile_aus_bild(args.get("teile"), breite, hoch, args.get("hoehe"))
        name = str(args.get("name") or "Modell")
        res = self._run("modell_bauen", {"name": name, "teile": teile, "qualitaet": args.get("qualitaet"), "position": args.get("position")})
        ansicht = str(args.get("ansicht") or "vorne")
        if "links" in ansicht or "rechts" in ansicht:      # Seitenansicht: das Vorderteil soll nach vorne (-y) zeigen
            self._run("aendern", {"name": name, "drehung": [0, 0, 90 if "links" in ansicht else -90]})
            self.sicht = "rechts" if "links" in ansicht else "links"
        else:
            self.sicht = "vorne"
        res.pop("TIPP", None)
        return res

    def _speichern(self, args: dict, toolbox) -> str:
        if not toolbox.allow_write:
            raise BlenderError("In diesem Projekt ist das Schreiben von Dateien nicht erlaubt.")
        datei = str(args.get("datei") or args.get("pfad") or "").strip()
        fmt = Path(datei).suffix.lower().lstrip(".")
        if fmt not in FORMATE:
            raise BlenderError("datei braucht eine dieser Endungen: " + ", ".join("." + f for f in FORMATE))
        ziel = toolbox._resolve(datei)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        n = 2
        while ziel.exists():       # nie etwas Vorhandenes überschreiben
            ziel = ziel.with_name(f"{Path(datei).stem}_{n}.{fmt}")
            n += 1
        if fmt == "png":
            self._run("ansicht", {"name": args.get("name"), "von": args.get("von"), "pixel": 1200, "_bild": str(ziel)})
        else:
            self._run("speichern", {"name": args.get("name"), "_datei": str(ziel), "_format": fmt})
        if not ziel.is_file():
            raise BlenderError(f"{ziel.name} wurde nicht geschrieben.")
        return f"OK: gespeichert: {ziel} ({os.path.getsize(ziel) // 1024 + 1} KB)"

    def _python(self, args: dict, toolbox) -> str:
        if not toolbox.allow_commands:
            raise BlenderError("Eigener Code ist hier nicht erlaubt (Recht „Befehle ausführen“ fehlt).")
        code = str(args.get("code") or "")
        if not code.strip():
            raise BlenderError("code ist leer.")
        code = re.sub(r"^\s*```(?:python)?\s*\n|\n\s*```\s*$", "", code)
        r = ausfuehren("import bpy\n" + code)
        if r.get("status") != "ok":
            raise BlenderError(_fehlerzeile(r.get("message", "")) + ". Tipp: Nimm lieber modell_bauen oder aendern.")
        return "OK: " + json.dumps(r.get("result") or {}, ensure_ascii=False, default=str) + (
            "\n" + r["stdout"].strip() if r.get("stdout") else "")

    def call(self, name: str, args: dict, toolbox) -> str:
        """Führt ein Werkzeug aus. Fehler beginnen mit „FEHLER:“, Änderungen mit „OK:“ wie im Agenten üblich."""
        tool = name.removeprefix(PREFIX)
        args = _wert(args or {})
        self.bild = None
        try:
            if tool not in NAMEN:
                return f"FEHLER: Werkzeug {name} gibt es nicht. Vorhanden: " + ", ".join(PREFIX + n for n in NAMEN)
            if tool == "python":
                return self._python(args, toolbox)
            if tool == "speichern":
                return self._speichern(args, toolbox)
            if tool == "ansicht":
                self._bild(args)
                return "Das Bild folgt als nächste Nachricht."
            if tool == "vergleich":
                self._vergleich(args)
                return ("Das Bild folgt: LINKS die Vorlage des Nutzers, RECHTS dein Modell. Nenne die zwei größten Unterschiede "
                        "in der Form und behebe sie.")
            if tool == "vorlage_speichern":
                return self._vorlage_speichern(args, toolbox)
            runde = 0
            hinweis = self.umleiten(tool, args)
            if hinweis:
                return hinweis
            if tool in ("modell_bauen", "skizze_bauen", "aendern"):
                m = str(args.get("name") or "").split("/")[0].lower()
                m = m if "/" in str(args.get("name")) or tool != "aendern" else (self.letztes.lower() or m)
                runde = self.runden[m] = self.runden.get(m, 0) + 1
                if runde > RUNDEN_MAX:
                    return (f"NICHT AUSGEFÜHRT: Das war die {runde}. Änderung an „{m}“ – weiteres Nachbessern bringt nichts mehr. "
                            "Melde jetzt das Ergebnis und sag dem Nutzer ehrlich, was noch nicht passt.")
            res = (self._vorlage_bauen(args) if tool == "vorlage_bauen" else self._nach_bild(args) if tool == "skizze_bauen"
                   else self._bild_zu_3d(args) if tool == "bild_zu_3d"
                   else self._run(tool, args))
            phasen = res.pop("_phasen", None)
        except Exception as e:  # noqa: BLE001 – BlenderError, ToolError, kaputtes JSON …
            return f"FEHLER: {e}"
        if (tool.endswith("_bauen") or tool == "bild_zu_3d") and tool != "skelett_bauen" and res.get("modell"):
            self.letztes = str(res["modell"])
            self.schritte += 1
            if not str(args.get("ergaenzen") or "").lower() in ("true", "1", "ja"):
                self.frei_gebaut = tool in ("modell_bauen", "skizze_bauen")
        elif tool in ("aendern", "loeschen"):
            self.schritte += 1
        text = json.dumps(res, ensure_ascii=False)
        if tool in NUR_LESEN:
            return text
        if phasen:
            try:
                self._bildfolge(str(args.get("name")), phasen)
                text += "\nAls nächste Nachricht folgt ein Bild mit 4 Momenten der Bewegung (Zeile für Zeile): prüfe, ob sie stimmt."
            except Exception as e:  # noqa: BLE001
                text += f"\n(Keine Vorschau: {e})"
        if tool in MIT_BILD:
            ziel = str(res.get("modell") or args.get("name") or "").split("/")[0]
            if tool == "aendern" and "/" not in str(args.get("name")) and self.letztes and str(args.get("name")).lower() != self.letztes.lower():
                ziel = self.letztes          # bloßer Teilname: das ganze Modell zeigen, nicht nur das Teil
            try:
                if self.referenz and self.sicht != "schraeg" and ziel.lower() == self.letztes.lower():
                    self._vergleich({"name": ziel})
                    text += self._beste_behalten(ziel)
                    text += ("\nDas Bild folgt: LINKS das Bild des Nutzers, RECHTS dein Modell. Stimmen Form und Anordnung, hör auf zu ändern. "
                             "Sonst die zwei größten Fehler in EINEM Aufruf beheben.")
                else:
                    self._bild({"name": ziel})
                    text += ("\nDas Bild folgt. Das Modell ist FERTIG: nicht ändern, nicht nachbauen. Nur noch ausführen, was der Nutzer zusätzlich "
                             "verlangt hat (z.B. animieren, speichern), dann kurz melden." if tool == "bild_zu_3d" else
                             "\nDas Bild folgt als nächste Nachricht: ansehen und mit dem Auftrag vergleichen.")
                if runde >= RUNDEN_MAX - 2:
                    text += f"\nNoch {RUNDEN_MAX - runde} Änderungen möglich. Danach melden."
            except Exception as e:  # noqa: BLE001 – gebaut ist es trotzdem
                text += f"\n(Kein Vorschaubild: {e})"
        return "OK: " + text


def describe(name: str, args: dict) -> str:
    tool = name.removeprefix(PREFIX)
    ziel = args.get("name") or args.get("datei") or ""
    extra = ""
    if isinstance(args.get("teile"), list):
        extra = f" ({len(args['teile'])} Teile)"
    elif tool == "python":
        extra = f"{len(str(args.get('code', '')))} Zeichen Code"
    return f"🧊 {tool} {ziel}{extra}".rstrip()
