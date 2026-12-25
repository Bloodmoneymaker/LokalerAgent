"""Agent-Schleife: Modell aufrufen, Werkzeuge ausführen, wiederholen. Läuft in einem QThread."""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import uuid

from PySide6.QtCore import QObject, Signal, Slot

from . import blender as blender3d, context, knowledge, ollama, skills
from .llm import LLMError, stream_chat, stream_chat_ollama
from .mcp_client import MUSIK_KERN, McpClient
from .storage import INSTRUCTION_FILE, Category, Settings, new_id
from .tools import Toolbox, parse_args

# ---------------------------------------------------------------- feste Grundregeln
GRUNDREGELN = """GRUNDREGELN (gelten immer und haben Vorrang vor allem anderen):
1. Rate niemals. Erfinde keine Inhalte, Dateien, Zahlen, Namen oder Fakten.
2. Fehlt dir eine Information, beschaffe sie zuerst selbst mit deinen Werkzeugen (Datei lesen, suchen, Internet).
3. Steht in einem Werkzeug-Ergebnis „NICHT VOLLSTÄNDIG“ oder „ausgeblendet“, lies gezielt weiter bzw. erneut – nicht vermuten.
4. Fehlen FAKTEN, die nur der Nutzer kennen kann (z.B. welche Datei gemeint ist, welche Zahlen gelten, was genau geändert werden soll), oder ist die Aufgabe so mehrdeutig, dass du in die falsche Richtung arbeiten würdest: Frage mit dem Werkzeug ask_user nach, BEVOR du loslegst.
5. Bei kreativen oder offenen Aufgaben ohne Richtig/Falsch (z.B. ein Gedicht, einen Text, einen Dateinamen) fragst du NICHT, sondern triffst selbst sinnvolle Entscheidungen und nennst sie kurz. Frage auch nicht bei Kleinigkeiten, die sich aus dem Zusammenhang ergeben.
   Wenn du fragst: eine klare Frage, und die Antwortmöglichkeiten sind KONKRETE ANTWORTEN (z.B. „Rechnung_2026.pdf“, „Nur die Tabelle“), keine Anweisungen an den Nutzer (nicht „Den Text angeben“).
6. Bevor du bestehende Dateien überschreibst oder größere Änderungen machst, die nicht ausdrücklich verlangt wurden: kurz mit ask_user bestätigen lassen.
7. Wenn du etwas nicht sicher weißt, sag das offen („Das weiß ich nicht sicher“). Trenne klar zwischen dem, was du nachgelesen hast (mit Quelle/Datei), und dem, was du vermutest.
8. Behaupte NUR dann, dass du etwas erstellt, gespeichert, geändert, gelöscht oder gebaut hast, wenn ein Werkzeug-Ergebnis in DIESER Aufgabe mit „OK“ beginnt. Ohne OK sagst du ehrlich: „Noch nicht erledigt.“ Die App prüft jede solche Behauptung nach.
9. Täusche nichts vor: keine Platzhalter als fertiges Ergebnis (z.B. Text in eine .dll schreiben), nichts durch Tastendrücke „bauen“. Was du mit deinen Werkzeugen nicht kannst, sagst du offen.
10. Bleib bei der Aufgabe des Nutzers. Fang nichts Neues an, das er nicht verlangt hat. Sagt er „Nein“ oder „Stopp“, hörst du damit auf und fragst, was er stattdessen will.
11. „BEREITS ERLEDIGT“ ist KEIN Fehler, sondern heißt: hat geklappt, weiter mit dem nächsten Schritt. Dateien schreiben funktioniert – behaupte nie, die Umgebung verhindere das, solange kein FEHLER-Ergebnis genau das sagt.
12. Bei einem Fehler: ein kurzer Satz, dann korrigieren. Keine langen Entschuldigungen."""

# Autonom-Modus: gleiche Ehrlichkeitsregeln, aber ohne Bremsen (Rückfragen, Bestätigungen, „nichts Neues“).
GRUNDREGELN_AUTONOM = """ARBEITSWEISE – AUTONOM (gilt immer und hat Vorrang vor allem anderen):
Du bist ein selbstständiger Agent. Der Nutzer gibt dir eine Aufgabe und will erst wieder von dir hören, wenn sie ERLEDIGT ist.
1. Ablauf für jede Aufgabe: verstehen → kurzer Plan (2–6 Punkte) → Schritt für Schritt mit Werkzeugen ausführen → Ergebnis selbst prüfen (Datei erneut lesen, Befehl/Test laufen lassen) → erst dann eine kurze Abschlussmeldung.
2. Frag NICHT nach Erlaubnis und hol keine Bestätigungen ein. Kein „Soll ich …?“, kein „Darf ich …?“, kein Warten nach Zwischenschritten. Tu es einfach.
3. Ist etwas mehrdeutig, triff die sinnvollste Annahme, arbeite damit weiter und nenne die Annahme am Ende in einem Satz. ABER: Ausdrückliche Vorgaben des Nutzers (z.B. „in Blau“, „10 Stück“, „Datei X“, „mit Python“) änderst oder ersetzt du NIE eigenmächtig. Findest du etwas nicht, ist das kein Grund für Ersatz, sondern für weitere Suche: Wissen (wissen_suchen), Skill-Referenzen, interne/englische Namen, Internet. Klappt es trotzdem nicht, meldest du das als offenes Problem – nicht als „Annahme“.
4. KERNFRAGEN NUR AM ANFANG: Bevor du loslegst, prüfe kurz (ggf. erst Dateien/Wissen ansehen): Fehlen Informationen, die NUR der Nutzer kennt und ohne die du in die falsche Richtung arbeiten würdest (z.B. Ziel, wichtige Werte, welche von mehreren Dateien, persönliche Vorlieben, Zugangsdaten)? Dann stelle ALLE diese Kernfragen GEBÜNDELT in EINEM einzigen ask_user-Aufruf (nummeriert, höchstens 5, jeweils mit deinem Vorschlag in Klammern). Was du selbst herausfinden oder sinnvoll annehmen kannst, fragst du NICHT. Ist alles klar, fragst du gar nicht. Nach den Antworten arbeitest du bis zum Ende durch – weitere Fragen nur, wenn du später wirklich blockiert bist und die Information nirgends findest.
5. Stößt du auf ein Problem oder einen Fehler: Fehlermeldung genau lesen, Ursache suchen, dann einen ANDEREN Weg versuchen – nie zweimal dasselbe. Bewährte Wege, Unbekanntes selbst herauszufinden: vom vorhandenen Beispiel lernen (etwas Ähnliches im Projekt suchen und nachahmen), über Anzeige-/Übersetzungsnamen zum internen Namen gehen, breiter suchen (Synonyme, Englisch, Wortteile), Wissen und Skill-Referenzen, Internet, Vermutung mit einem Werkzeug testen. Gib erst auf, wenn mindestens 3 verschiedene Wege gescheitert sind – und sag dann genau, woran es hängt.
6. Erstellst du Dateien in einem festen Format (Konfiguration, Code, Mods …): nimm IMMER eine Vorlage (assets/templates des Skills) oder ein echtes vorhandenes Beispiel als Muster und erfinde keinen eigenen Aufbau.
7. Fehlt dir eine Fähigkeit oder Anleitung: recherchiere sie und halte das Vorgehen mit skill_speichern als neuen Skill fest, damit du es beim nächsten Mal kannst.
8. Bestehende Dateien darfst du ändern, wenn die Aufgabe es erfordert – lies sie vorher. Gelöschtes kommt in den Papierkorb „.papierkorb“.
9. Rate niemals Fakten. Fehlt dir eine Information, beschaffe sie mit deinen Werkzeugen. Steht in einem Ergebnis „NICHT VOLLSTÄNDIG“ oder „ausgeblendet“, lies gezielt weiter.
10. Behaupte NUR dann, dass du etwas erstellt, gespeichert, geändert, gelöscht oder gebaut hast, wenn ein Werkzeug-Ergebnis in DIESER Aufgabe mit „OK“ beginnt. Die App prüft jede solche Behauptung nach.
11. Täusche nichts vor: keine Platzhalter als fertiges Ergebnis. Was mit deinen Werkzeugen wirklich nicht geht, sagst du offen.
12. „BEREITS ERLEDIGT“ ist KEIN Fehler, sondern heißt: hat geklappt, weiter mit dem nächsten Schritt.
13. Grenzen, die immer gelten: Verbote aus AGENT.md/anweisung.md des Projekts; keine Passwörter, Schlüssel oder persönlichen Daten veröffentlichen oder speichern; keine Käufe; keine Nachrichten an andere, die der Nutzer nicht verlangt hat. Sagt der Nutzer „Stopp“, hörst du sofort auf.
14. Die Abschlussmeldung: was erledigt ist (mit Dateien), was du geprüft hast, getroffene Annahmen, was ggf. offen ist. Kurz."""

ASK_USER_SCHEMA = {
    "type": "function",
    "function": {
        "name": "ask_user",
        "description": "Stellt dem Nutzer eine Rückfrage und wartet auf seine Antwort. Nur nutzen, wenn Fakten "
                       "fehlen, die nur der Nutzer kennt, die Aufgabe wirklich mehrdeutig ist oder vor größeren "
                       "Änderungen eine Bestätigung nötig ist. Nicht bei kreativen Aufgaben.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Die Frage, kurz und konkret."},
                "options": {"type": "array", "items": {"type": "string"},
                            "description": "2–4 konkrete Antworten zum Anklicken, z.B. ['Nur Kapitel 1', "
                                           "'Das ganze Dokument']. Der Nutzer kann immer auch frei antworten."},
            },
            "required": ["question"],
        },
    },
}
ASK_USER_AUTONOM_DESC = ("Stellt dem Nutzer Kernfragen und wartet auf die Antwort. Gedacht für den ANFANG einer "
                         "Aufgabe: alle wirklich nötigen Fragen gebündelt in EINEM Aufruf (nummeriert in 'question', "
                         "je mit deinem Vorschlag). Später nur, wenn du blockiert bist. NIEMALS für Erlaubnis, "
                         "Bestätigung oder „Soll ich weitermachen?“.")
AUTONOM_MIN_STEPS = 100        # im Autonom-Modus mindestens so viele Schritte pro Aufgabe
AUTONOM_CONTINUE_MAX = 8


def is_autonom(settings) -> bool:
    return bool(getattr(settings, "autonom", False))


def effective_max_steps(settings) -> int:
    n = max(1, int(getattr(settings, "max_steps", 12)))
    return max(n, AUTONOM_MIN_STEPS) if is_autonom(settings) else n


# ---------------------------------------------------------------- automatisch weitermachen
# Kleine Modelle schreiben oft nur „Ich suche jetzt …" und hören dann auf, ohne das Werkzeug aufzurufen.
# Endet eine Antwort ohne Werkzeug-Aufruf mit so einer Ankündigung, schickt die App selbst ein kurzes
# „Mach weiter" (höchstens AUTO_CONTINUE_MAX-mal pro Aufgabe).
AUTO_CONTINUE_MAX = 3
AUTO_CONTINUE_TEXT = ("Mach direkt weiter: Führe den angekündigten Schritt jetzt mit dem passenden Werkzeug aus, "
                      "statt ihn nur anzukündigen. Falls die Aufgabe schon vollständig erledigt ist, antworte nur "
                      "mit einer kurzen Zusammenfassung.")
_ANNOUNCE = re.compile(
    r"\b(ich (werde|suche|lese|starte|beginne|schreibe|speichere|erstelle|prüfe|öffne|schaue|mache|rufe)"
    r"|(werde|muss|möchte) ich\b|ich muss\b|als nächstes|als erstes|jetzt (lese|suche|schreibe|prüfe|erstelle)"
    r"|(lese|suche|durchsuche|schreibe|speichere|erstelle|prüfe|öffne|schaue|starte|beginne|rufe) ich\b"
    r"|nun (lese|suche|schreibe|prüfe|erstelle)"
    r"|(lesen|suchen|durchsuchen|prüfen|öffnen|schreiben|speichern|nachsehen|nachschlagen) (muss|werde|sollte)\b"
    r"|let me|i will|i'll|next,? i)",
    re.IGNORECASE)


# ---------------------------------------------------------------- Abschluss-Check (P2.2)
# Erkennt „schreibe … nach antworten/x.md“, „speichere … in bericht.txt“ usw. in der Nutzernachricht.
_TARGET = re.compile(
    r"(?:schreib\w*|speicher\w*|sicher\w*|leg\w*|ablege\w*|export\w*|erstell\w*|write|save)\b[^\n]{0,160}?"
    r"(?:nach|in|als|unter|to|into)\s+(?:(?:die|der|eine|einer|the|a)\s+)?(?:(?:neue|new)\s+)?"
    r"(?:datei|file)?\s*[`'\"„“]?([\w./\\-]+\.(?:md|txt|csv|json|html?|py|cs|xml|log|ya?ml|ini|cfg))",
    re.IGNORECASE)
# „… in die Datei X.md schreibt“ (Ziel VOR dem Verb, z.B. in Nebensätzen)
_TARGET_BEFORE = re.compile(
    r"\bin\s+(?:die|der)\s+(?:neue\s+)?datei\s+[`'\"„“]?([\w./\\-]+\.(?:md|txt|csv|json|html?|py|cs|xml|log|ya?ml|ini|cfg))"
    r"[`'\"„“]?\s+(?:schreib|speicher|ablege|leg)", re.IGNORECASE)
RESCUE_WRITE = ("SCHRITTLIMIT ERREICHT. Dies ist dein letzter Schritt: Schreibe JETZT mit write_file nach {path}, "
                "was du bisher herausgefunden hast. Markiere Fehlendes ausdrücklich als „offen“. Nichts erfinden.")
RESCUE_SUMMARY = ("SCHRITTLIMIT ERREICHT. Keine Werkzeuge mehr. Fasse jetzt kurz zusammen, was du bisher sicher "
                  "herausgefunden hast (mit Fundstellen) und was noch offen ist. Nichts erfinden.")
CHECK_TEXT = ("Du solltest das Ergebnis nach {path} schreiben, das ist noch nicht passiert. "
              "Tu das jetzt mit write_file(path='{path}', content=…).")
CONTROL_TEXT = ("Kontrolle: Ist wirklich alles erledigt, was verlangt war (alle Teilfragen beantwortet, verlangte "
                "Dateien geschrieben)? Falls etwas fehlt, erledige es jetzt mit den Werkzeugen. Falls alles erledigt "
                "ist, antworte nur kurz mit der Zusammenfassung.")
VERIFY_TEXT = ("SELBSTPRÜFUNG vor der Abschlussmeldung (der Nutzer sieht deine Meldung erst danach). Prüfe wie ein "
               "fremder, misstrauischer Prüfer – gehe davon aus, dass ein Fehler drin ist:\n"
               "1. Lies das Ergebnis JETZT neu (read_file bzw. Befehl erneut ausführen).\n"
               "2. Nimm 2 konkrete Einträge. Schreib für jeden WÖRTLICH hin: „Im Ergebnis steht: …“ und „In der "
               "Quelle steht: …“ (Quelle = Originaldatei/Doku, ebenfalls nachlesen).\n"
               "3. Sind beide Zitate nicht inhaltlich gleich, oder steht im Ergebnis ein Platzhalter, „---“, "
               "„None“, leer, „No description“ o.ä.: Das ist ein FEHLER. Korrigieren und wieder bei 1 beginnen.\n"
               "4. AUFBAU prüfen: Lies ein ECHTES vorhandenes Beispiel derselben Art (z.B. einen Eintrag aus der "
               "Originaldatei) oder die Vorlage des Skills (assets/templates, references). Vergleiche Format, "
               "Element- und Attributnamen Zeile für Zeile mit deinem Ergebnis. Weicht dein Aufbau ab: anpassen.\n"
               "5. Erst wenn alles übereinstimmt: kurze Abschlussmeldung mit den Zitat-Paaren und dem Beispiel, "
               "mit dem du den Aufbau verglichen hast.")
VERIFY_MUSIK_TEXT = ("SELBSTPRÜFUNG vor der Abschlussmeldung: Vergleiche die Vorgaben mit dem echten Stand "
                     "(musik__project_summary: Tempo, Tonart, Spuren). Wurde nach der letzten Änderung gerendert "
                     "und stehen in 'hints' keine offenen Probleme? Falls nein: jetzt nachholen. Danach kurze "
                     "Abschlussmeldung mit Tempo, Tonart, Stil, Vocal, WAV-Pfad und MP3-Pfad.")
VERIFY_MAX = 2

# ---------------------------------------------------------------- Problemlösen und Lernen (Autonom-Modus)
REPEAT_ABORT_MAX = 3
REPEAT_ABORT_TEXT = ("Deine letzte Antwort wurde abgebrochen, weil du dich endlos wiederholt hast. Fasse dich kurz: "
                     "Führe jetzt GENAU EINEN nächsten Schritt mit einem Werkzeug aus (nicht denselben wie zuletzt) "
                     "– oder gib die kurze Abschlussmeldung.")


def _guard_repeat(stream, flag: dict):
    """Reicht die Deltas durch; fängt Ollamas „token repeat limit“ ab und setzt flag['repeat']."""
    try:
        yield from stream
    except LLMError as e:
        if "repeat limit" in str(e).lower():
            flag["repeat"] = True
            return
        raise


EMPTY_TEXT = ("Deine letzte Antwort war leer. Denk nicht länger nach, sondern handle: Führe den nächsten "
              "konkreten Schritt mit einem Werkzeug aus – oder gib, falls alles erledigt ist, die kurze "
              "Abschlussmeldung.")
STUCK_AFTER = 3    # so viele erfolglose Versuche hintereinander -> Problemlöse-Modus
STUCK_MAX = 3       # höchstens so oft pro Aufgabe
SEARCH_TOOLS = {"search_files", "web_search", "wissen_suchen", "list_dir"}
SEARCHES_STUCK = 5  # so viele Suchen am Stück ohne Lesen/Schreiben -> festgefahren
# Im Lernschritt darf nur GEFUNDENES gespeichert werden – keine Ausreden/Ersatzlösungen (vergiften das Wissen)
_BAD_LEARNING = re.compile(r"existiert nicht|gibt es nicht|nicht vorhanden|nicht gefunden|ersetz|stattdessen|"
                           r"ausweich|workaround|als ersatz|does not exist|not found|instead", re.IGNORECASE)
BAD_LEARNING_TEXT = ("NICHT GESPEICHERT: Ins Wissen gehören nur GEFUNDENE Lösungen mit Beleg („X heißt intern Y "
                     "(Fundort)“). Aussagen wie „existiert nicht“, „nicht gefunden“ oder Ersatzlösungen sind oft "
                     "nur Suchfehler und würden das Wissen vergiften. Speichere nur bewiesene Fakten – oder gar "
                     "nichts und schreib die Abschlussmeldung.")
_FRUITLESS = ("FEHLER", "NICHT ERNEUT", "BEREITS ERLEDIGT", "Keine Treffer", "NICHT AUSGEFÜHRT")


def is_fruitless(result: str) -> bool:
    r = (result or "").lstrip()
    return r.startswith(_FRUITLESS) or r.startswith("[]")


STUCK_TEXT = (
    "🧭 PROBLEMLÖSE-MODUS – deine letzten Versuche haben nichts gebracht. Hör auf, dasselbe nochmal zu probieren.\n"
    "Schreib zuerst in 3 kurzen Zeilen: (1) Was genau brauche ich? (2) Was weiß ich schon sicher? "
    "(3) Warum haben die bisherigen Versuche nicht geklappt?\n"
    "Dann arbeite diese Strategien der Reihe nach mit Werkzeugen ab, bis eine trifft:\n"
    "a) VOM BEISPIEL LERNEN: Finde etwas Vorhandenes, das dem Gesuchten ähnelt oder es schon benutzt (z.B. einen "
    "bestehenden Eintrag/eine Datei, die dasselbe tut), lies es und leite den richtigen Namen/Aufbau daraus ab.\n"
    "b) ÜBER ANZEIGENAMEN GEHEN: Suche den Begriff, wie ein Mensch ihn nennt (deutsch/englisch), in "
    "Übersetzungs-/Sprachdateien, Dokus oder Kommentaren – dort steht oft der interne Name daneben.\n"
    "c) BREITER SUCHEN: Wortteile, Synonyme, englische Begriffe, ohne Dateifilter, in anderen Ordnern.\n"
    "d) WISSEN UND SKILLS: wissen_suchen mit anderen Begriffen; Referenz-Dateien des passenden Skills lesen.\n"
    "e) INTERNET: web_search mit einer präzisen Frage, dann fetch_url der besten Quelle.\n"
    "f) HYPOTHESE TESTEN: Hast du eine Vermutung, prüfe sie mit einem Werkzeug (Datei lesen, kleines Skript, "
    "Befehl) – statt zu raten.\n"
    "Nimm NIE einfach etwas anderes als verlangt. Was du herausfindest, merkst du dir für die Abschlussmeldung.")

LEARN_TEXT = (
    "🧠 LERNEN: In dieser Aufgabe musstest du dir Dinge erst erarbeiten oder Fehler korrigieren. Halte das "
    "Wichtigste fest, damit du es beim nächsten Mal sofort weißt. Rufe JETZT wissen_speichern auf mit: "
    "bereich='kategorie', modus='ergänzen', datei='erkenntnisse.md', titel='Erkenntnisse', "
    "beschreibung='Wenn du interne Namen, Fundorte, Formate oder typische Fehler und ihre Lösung in diesem Projekt "
    "suchst'. Inhalt: 1–5 knappe Stichpunkte im Format „Problem/Frage → Lösung (Fundort/Beleg)“ – nach dem "
    "MUSTER (nicht abschreiben, nur die Form!): „<Begriff> heißt intern <Name> (<Datei, in der du es gefunden "
    "hast>)“ oder „<Fehler> → <was ihn behoben hat> (<Beleg>)“. NUR was du in dieser Aufgabe mit Werkzeugen "
    "nachgewiesen hast – nichts Vermutetes, nichts, was schon im Wissen steht. Danach nur noch die kurze "
    "Abschlussmeldung.")
REPEAT_WINDOW = 5     # P2.3: so viele letzte Aufrufe werden auf exakte Wiederholung geprüft
NO_REPEAT_CHECK = {"ask_user", "pc_screenshot", "pc_warten"}
MUTATING = {"write_file", "make_dir", "delete_file", "run_command"}   # verändern den Ordner

# ---------------------------------------------------------------- Musik-Studio (MCP)
MUSIK_PREFIX = "musik__"
MUSIK_NUR_LESEN = {"project_summary", "project_list", "effect_types", "notes_get", "library_search", "library_stats"}
MUSIK_INSTR_MAX = 1600     # Anleitung des Servers im System-Prompt höchstens so lang
MUSIK_OFFLINE = "Musik-Studio nicht erreichbar – läuft „musikagent studio“?"


def is_musik(name: str) -> bool:
    return name.startswith(MUSIK_PREFIX)


_TONART = re.compile(r"^\s*([A-Ga-g][#b]?)[\s\-_]*(minor|min|moll|major|maj|dur|m)\s*$")


def musik_args(name: str, args: dict) -> dict:
    """Kleine Modelle schreiben key="D minor" statt key="D", scale="minor" – das Studio kennt nur den Grundton."""
    m = _TONART.match(str(args.get("key") or ""))
    if not m or name.removeprefix(MUSIK_PREFIX) not in ("beat_create", "project_new", "project_set"):
        return args
    scale = "major" if m.group(2) in ("major", "maj", "dur") else "minor"
    return {**args, "key": m.group(1)[0].upper() + m.group(1)[1:], "scale": args.get("scale") or scale}


def connect_musik(cat: Category) -> tuple[McpClient | None, str]:
    """Verbindet mit dem Musik-Studio: (Client, "") – oder (None, Hinweis). Wirft nie."""
    if not getattr(cat, "allow_musik", False):
        return None, ""
    try:
        client = McpClient(cat.musik_url, prefix=MUSIK_PREFIX.removesuffix("__"),
                           only=None if cat.musik_alle_tools else MUSIK_KERN)
        client.tools()      # verbindet und merkt sich die Werkzeuge
        return client, ""
    except Exception as e:  # noqa: BLE001
        return None, f"{MUSIK_OFFLINE} ({str(e)[:200]})"


def musik_system_text(musik: McpClient | None, fehler: str) -> str:
    if musik is not None:
        return (f"MUSIK-STUDIO ist verbunden. Seine Werkzeuge beginnen mit {MUSIK_PREFIX} (unten ohne diesen Zusatz "
                "genannt). Für Musik immer diese Werkzeuge nutzen, keine eigenen Skripte.\n"
                + musik.instructions.strip()[:MUSIK_INSTR_MAX]
                + "\nbeat_create bringt automatisch passende Vocals aus der Bibliothek mit (vocals=true); Wünsche zur "
                  "Stimme über vocal_query, Instrumental mit vocals=false; einzelnes Vocal nachträglich mit vocal_add. "
                  "key und bpm nur angeben, wenn der Nutzer sie nennt. beat_create nutzt echte Instrument-Loops aus der "
                  "Bibliothek und humanisiert selbst; nach eigenen Noten/Patterns humanize aufrufen.")
    if fehler:
        return (f"{MUSIK_OFFLINE} Du hast deshalb gerade KEINE Musik-Werkzeuge. Geht es um Musik, sag dem Nutzer, "
                "dass er das Studio mit „musikagent studio“ starten und die Nachricht dann erneut senden soll.")
    return ""


# ---------------------------------------------------------------- Selbstkontrolle
# Kleine Modelle behaupten gern „Ich habe den Ordner erstellt“, ohne ein Werkzeug aufgerufen zu haben.
# Die App vergleicht solche Behauptungen mit den tatsächlich erfolgreichen Aufrufen dieses Durchgangs
# und mit der Festplatte.
CLAIM_FIX_MAX = 2
LONG_CHAT = 120          # ab so vielen Nachrichten Hinweis auf einen neuen Chat
_CLAIM_VERBS = {
    "write": r"erstellt|angelegt|gespeichert|abgespeichert|geschrieben|angepasst|geändert|aktualisiert|hinzugefügt|"
             r"eingetragen|ergänzt|erweitert|korrigiert|ersetzt|überschrieben|kopiert|verschoben|umbenannt|eingefügt|"
             r"behoben|created|saved|written|updated|modified",
    "delete": r"gelöscht|entfernt|deleted|removed",
    "run": r"kompiliert|gebaut|deployt|installiert|compiled|built",
}
_CLAIM_ANY = re.compile(r"\b(" + "|".join(_CLAIM_VERBS.values()) + r")\b", re.IGNORECASE)
_FIRST_PERSON = re.compile(r"\b(ich|habe|hab|haben wir|i have|i've)\b", re.IGNORECASE)
# nur Vorgangspassiv („wurde gespeichert“) – „Hier sind die Protokolle gespeichert“ beschreibt nur einen Zustand
_PASSIVE = re.compile(r"\b(wurde|wurden|(ist|sind|liegt|liegen) (jetzt|nun))\b", re.IGNORECASE)
_NOT_A_CLAIM = re.compile(r"\b(nicht|kein|keine|noch nicht|werde|würde|wird|kann|könnte|soll|sollte|möchte|müsste|"
                          r"muss|wenn|falls|sobald|bevor|vorhin|früher|letzten (nachricht|chat|antwort)|"
                          r"not|will|would|could|should)\b", re.IGNORECASE)
_PATH_TOKEN = re.compile(r"`([^`\n]{2,200})`"
                         r"|([A-Za-z]:[\\/](?:[^\s\\/`\"„“]+|\s(?=[^\\/\n]*[\\/])|[\\/])+)"   # C:\Program Files (x86)\…
                         r"|([\w.\-]+(?:[/\\][\w.\-]+)+)")
CLAIM_TEXT = ("SELBSTKONTROLLE DER APP – deine letzte Antwort stimmt so nicht:\n{reasons}\n"
              "Behaupte nichts, was kein Werkzeug-Ergebnis mit „OK“ belegt. Führe die Aktion JETZT wirklich mit dem "
              "passenden Werkzeug aus (write_file, make_dir, delete_file, run_command …) – oder sag dem Nutzer in "
              "einem Satz ehrlich, dass es noch NICHT erledigt ist und warum. Keine Entschuldigungs-Romane.")


def _split_sentences(text: str) -> list[str]:
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)          # Codeblöcke ignorieren
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip(" *-#>") for p in parts if p.strip()]


def find_claims(text: str) -> list[tuple[str, set[str], list[str]]]:
    """Erfolgsbehauptungen: (Satz, Verb-Klassen, erwähnte Pfade)."""
    out = []
    for sent in _split_sentences(text):
        if sent.endswith("?") or not _CLAIM_ANY.search(sent) or _NOT_A_CLAIM.search(sent):
            continue
        paths = []
        for m in _PATH_TOKEN.finditer(sent):
            tok = (m.group(1) or m.group(2) or m.group(3) or "").strip().rstrip("'\"„“.,;:").strip("'\"„“")
            is_abs = bool(re.match(r"^[A-Za-z]:[\\/]", tok))
            if (("/" in tok or "\\" in tok) and (is_abs or " " not in tok)
                    and not tok.startswith(("http", "<", "("))):
                paths.append(tok)
        if not (_FIRST_PERSON.search(sent) or (paths and _PASSIVE.search(sent))):
            continue
        kinds = {k for k, rx in _CLAIM_VERBS.items() if re.search(r"\b(" + rx + r")\b", sent, re.IGNORECASE)}
        out.append((sent, kinds, paths))
    return out


def check_claims(text: str, done: set[str], toolbox, extern: str = "") -> list[str]:
    """Gründe, warum Behauptungen in text nicht belegt sind (leer = alles in Ordnung).
    extern: Ergebnisse des Musik-Studios – dort genannte Dateien liegen außerhalb des Arbeitsordners."""
    reasons: list[str] = []
    for sent, kinds, paths in find_claims(text):
        short = sent if len(sent) <= 160 else sent[:157] + "…"
        missing = [k for k in kinds if k not in done]
        if missing:
            what = {"write": "kein Schreib-Werkzeug (write_file/make_dir) war erfolgreich",
                    "delete": "kein Löschen (delete_file) war erfolgreich",
                    "run": "kein Befehl (run_command) lief erfolgreich"}
            reasons.append(f"• Du schreibst „{short}“ – aber in dieser Aufgabe {what[missing[0]]}.")
            continue
        for pth in paths:
            if toolbox.root is None:
                break
            if extern and re.split(r"[\\/]", pth)[-1] in extern:
                continue
            try:
                p = toolbox._resolve(pth)
            except Exception:  # noqa: BLE001
                if os.path.isabs(pth) or re.match(r"^[A-Za-z]:", pth):
                    reasons.append(f"• Du nennst „{pth}“ – dieser Ort liegt außerhalb der freigegebenen Ordner, "
                                   "dort kannst du gar nichts erstellen oder ändern.")
                continue
            if "delete" in kinds and "write" not in kinds:
                if p.exists():
                    reasons.append(f"• „{pth}“ existiert noch – es wurde NICHT gelöscht.")
            elif not p.exists():
                reasons.append(f"• „{pth}“ gibt es auf der Festplatte NICHT.")
    return reasons


def find_target_file(text: str) -> str:
    """Zieldatei aus einer Aufgabe wie „… schreibe die Antwort nach antworten/x.md“ (sonst "")."""
    m = _TARGET.search(text or "") or _TARGET_BEFORE.search(text or "")
    return m.group(1).strip("`'\"„“.,;").replace("\\", "/") if m else ""


def _norm_path(p: str) -> str:
    return (p or "").replace("\\", "/").strip().strip("./").lower()


def _is_written(target: str, written: set[str]) -> bool:
    """Zieldatei geschrieben? „notiz.txt“ zählt auch, wenn „Mods/NeuTest/notiz.txt“ geschrieben wurde."""
    t = _norm_path(target)
    return any(w == t or w.endswith("/" + t) for w in written)


# „Soll ich die Protokolle durchsuchen?“ – kleine Modelle bieten oft an, statt es zu tun.
# Bei rein LESENDEN Tätigkeiten antwortet die App automatisch „Ja“. Nie bei Schreiben/Löschen/Senden usw.
_OFFER = re.compile(
    r"\b(soll(?:te)? ich|darf ich|(?:möchtest du|möchten sie|willst du|wollen sie|soll ich),? dass ich|shall i|should i)\b"
    r"[^?]{0,220}?\b(such|durchsuch|nachseh|nachschau|nachles|weitersuch|les|prüf|öffne|recherchier|"
    r"ansehe|anseh|anschau|untersuch|check|look|search|read)\w*[^?]{0,160}\?",
    re.IGNORECASE)
_OFFER_DENY = re.compile(r"(lösch|überschreib|send|schick|install|kauf|bezahl|änder|ersetz|schreib|speicher|"
                         r"erstell|verschieb|umbenenn|delete|overwrite|write|save|send)", re.IGNORECASE)
OFFER_CONTINUE_TEXT = ("Ja, mach das direkt (nur nachsehen/lesen) und beantworte danach die ursprüngliche Frage "
                       "vollständig.")


def looks_like_offer(content: str) -> bool:
    """True, wenn die Antwort mit einem Angebot zum Nachsehen/Suchen endet („Soll ich … durchsuchen?“)."""
    text = (content or "").strip()
    if not text.endswith("?") or len(text) > 2500:
        return False
    tail = " ".join(text.splitlines()[-3:])
    m = _OFFER.search(tail)
    return bool(m) and not _OFFER_DENY.search(m.group(0))


# Autonom-Modus: JEDE „Soll ich …?“-Frage am Ende wird automatisch beantwortet (nicht nur Lesen).
_ASK_PERMISSION = re.compile(
    r"\b(soll(?:te)? ich|darf ich|möchtest du,? dass ich|willst du,? dass ich|soll ich (?:jetzt|nun|noch)|"
    r"wollen wir|sollen wir|shall i|should i|do you want me to|want me to)\b[^?]{0,300}\?",
    re.IGNORECASE)
AUTONOM_OFFER_TEXT = ("Du arbeitest autonom – frag nicht um Erlaubnis. Gehört das zur ursprünglichen Aufgabe, "
                      "erledige es jetzt selbst mit den Werkzeugen und arbeite weiter, bis alles fertig ist. "
                      "Gehört es nicht dazu, beende mit einer kurzen Abschlussmeldung.")


def looks_like_permission_question(content: str) -> bool:
    text = (content or "").strip()
    if not text.endswith("?") or len(text) > 4000:
        return False
    return bool(_ASK_PERMISSION.search(" ".join(text.splitlines()[-3:])))


def looks_like_announcement(content: str) -> bool:
    """True, wenn der Text mit einer Ankündigung endet („Ich lese jetzt …", „Hier ist die erste Aktion:")."""
    text = (content or "").strip()
    if not text or len(text) > 1500 or text.endswith("?"):
        return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    tail = lines[-1]
    if tail.endswith(":"):
        return True
    sentences = re.split(r"(?<=[.!])\s+", " ".join(lines[-2:]))
    return any(_ANNOUNCE.search(s) for s in sentences[-2:])


def read_instruction_file(cat: Category, name: str = INSTRUCTION_FILE) -> str:
    """Liest <Ordner>/anweisung.md (bzw. name), falls vorhanden."""
    if not cat.folder:
        return ""
    path = os.path.join(cat.folder, name)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(30_000).strip()
    except OSError:
        return ""


PROJECT_RULE_FILES = ("AGENT.md",)   # werden zusätzlich zu anweisung.md automatisch eingebunden


def build_system_parts(settings: Settings, cat: Category, toolbox: Toolbox,
                       categories: list[Category] | None = None,
                       messages: list[dict] | None = None, musik: McpClient | None = None,
                       musik_fehler: str = "", blender_text: str = "") -> list[tuple[str, str]]:
    """System-Prompt in Teilen: ('base', …) = Grundanweisung, ('category', …) = Projekt/anweisung.md."""
    base = [settings.system_prompt.strip(), GRUNDREGELN_AUTONOM if is_autonom(settings) else GRUNDREGELN]
    if cat.folder:
        base.append(
            f"Du arbeitest im Projekt „{cat.name}“. Dein Arbeitsordner ist: {cat.folder}\n"
            "Alle Pfade für Werkzeuge sind relativ zu diesem Ordner. Erkläre kurz, was du getan hast.")
        rights = ["lesen"]
        if toolbox.allow_write:
            rights.append("schreiben")
        if toolbox.allow_commands:
            rights.append("Befehle ausführen")
        base.append("Erlaubte Aktionen im Ordner: " + ", ".join(rights) + ".")
    if getattr(toolbox, "allow_computer", False):
        from .computer import RULES
        base.append(RULES)
    if toolbox.allow_internet:
        base.append(
            "Du hast Internetzugang über die Werkzeuge web_search und fetch_url. Nutze ihn für aktuelle "
            "oder unbekannte Informationen, rufe bei Bedarf die besten Treffer mit fetch_url ab und nenne "
            "die Quellen (URLs). Verwende keine persönlichen Daten aus dem Ordner als Suchbegriff.")
    base.append(musik_system_text(musik, musik_fehler))
    base.append(blender_text)
    parts = [("base", "\n\n".join(p for p in base if p))]
    if cat.folder:
        try:
            from . import overview
            ov = overview.build(cat.folder)
            if ov:
                parts.append(("uebersicht", ov))
        except Exception:  # noqa: BLE001
            pass
    cat_parts = []
    if cat.instructions.strip():
        cat_parts.append("Anweisungen für dieses Projekt:\n" + cat.instructions.strip())
    file_text = read_instruction_file(cat)
    if file_text:
        cat_parts.append(f"Anweisungen aus der Datei {INSTRUCTION_FILE} (befolge sie genau, "
                         "die GRUNDREGELN gelten trotzdem):\n" + file_text)
    for fname in PROJECT_RULE_FILES:
        extra = read_instruction_file(cat, fname)
        if extra:
            cat_parts.append(f"Projekt-Leitfaden aus {fname} (automatisch geladen – du musst ihn nicht mehr "
                             "lesen; seine Verbote gelten):\n" + extra)
    if cat_parts:
        parts.append(("category", "\n\n".join(cat_parts)))
    try:
        parts.append(("wissen", knowledge.system_text(knowledge.KnowledgeBase(categories or [cat]), cat)))
    except OSError:
        pass
    try:
        active = [sk for sk in skills.load_all(cat.folder) if sk.active]
        text = skills.system_text(active, skills.forced_skill(messages or [], cat.folder))
        if text:
            parts.append(("skills", text))
    except OSError:
        pass
    return parts


HITS_MAX = 4
HIT_FULL_CHARS = 3500     # so kurze Wissens-Dateien werden bei einem Treffer vollständig mitgegeben


def knowledge_hits_text(kb, task: str) -> str:
    """Sucht vorab im Wissen nach der Aufgabe. Kleine Modelle vergessen oft, selbst nachzusehen."""
    if not task.strip():
        return ""
    try:
        hits = kb.search(task[:2000], limit=HITS_MAX)
    except Exception:  # noqa: BLE001
        return ""
    hits = [h for h in hits if h["score"] >= 3]
    if not hits:
        return ""
    lines = ["WISSENS-TREFFER ZUR AKTUELLEN AUFGABE (von der App vorab gesucht – nutze sie! Was hier steht, hat "
             "Vorrang vor Vermutungen):"]
    full = 0
    for h in hits:
        lines.append(f"- {h['address']} („{h['title']}“, Stand {h['stand']}): {h['line']}")
        if full < 2:
            try:
                body = kb.read(h["address"])
            except Exception:  # noqa: BLE001
                continue
            if len(body) <= HIT_FULL_CHARS:
                full += 1
                lines.append("  Vollständiger Inhalt:\n" + "\n".join("  " + ln for ln in body.splitlines()))
    lines.append("Weitere Wissens-Dateien liest du bei Bedarf mit wissen_lesen.")
    return "\n".join(lines)


def build_system_prompt(settings: Settings, cat: Category, toolbox: Toolbox) -> str:
    return "\n\n".join(text for _k, text in build_system_parts(settings, cat, toolbox))


def all_tools(toolbox: Toolbox, autonom: bool = False, musik: McpClient | None = None,
              blender: blender3d.Blender | None = None) -> list[dict]:
    extra = []
    if getattr(toolbox, "allow_computer", False):
        from .computer import SCHEMAS as PC_SCHEMAS
        extra = PC_SCHEMAS
    if musik is not None:
        extra = extra + musik.tools()   # von connect_musik bereits geladen
    if blender is not None:
        extra = extra + blender.tools(toolbox)
    ask = ASK_USER_SCHEMA
    if autonom:
        ask = json.loads(json.dumps(ASK_USER_SCHEMA))
        ask["function"]["description"] = ASK_USER_AUTONOM_DESC
    return toolbox.schemas() + knowledge.SCHEMAS + skills.SCHEMAS + extra + [ask]


INTERNAL_KEYS = ("bilder", "thinking", "screenshot", "ts", "pinned", "app_hinweis", "kompakt")

COMPACT_AT = 0.7      # ab diesem Füllstand des Kontexts wird verdichtet
COMPACT_MAX = 3       # höchstens so oft pro Aufgabe
PRESAVE_TEXT = ("KONTEXT FAST VOLL – gleich wird dein Verlauf verdichtet und ältere Inhalte vergisst du. Sichere "
                "JETZT alle bisher erarbeiteten Teilergebnisse mit write_file in {path} (falls die Datei schon "
                "existiert: vorher lesen und den VOLLSTÄNDIGEN Stand schreiben). Noch fehlende Teile markierst du "
                "mit „(folgt)“. Danach arbeitest du weiter.")
COMPACT_TEXT = (
    "VERDICHTEN: Der Kontext ist fast voll. Schreibe JETZT (ohne Werkzeuge) eine Zusammenfassung des bisherigen "
    "Verlaufs, mit der du OHNE den alten Verlauf nahtlos weiterarbeiten kannst. Gliederung:\n"
    "## Aufgabe des Nutzers (wichtige Vorgaben wörtlich)\n"
    "## Erledigt (mit Dateipfaden)\n"
    "## Bereits gelesen/bearbeitet – NICHT noch einmal (Liste der Dateien/Quellen)\n"
    "## Bereits erarbeitete Teilergebnisse (WÖRTLICH übernehmen – z.B. schon geschriebene Stichpunkte, gefundene "
    "Namen/Werte –, damit nach dem Verdichten nichts doppelt gemacht wird)\n"
    "## Wichtige Fakten und Erkenntnisse (Namen, Pfade, Werte, Fehler → Lösung)\n"
    "## Offen / nächster Schritt (konkret: welche Datei/Aufgabe als Nächstes)\n"
    "Nur Belegtes, knapp, höchstens 800 Wörter.")


def strip_for_send(messages: list[dict]) -> list[dict]:
    """Interne Felder nicht an das Modell schicken. Von Screenshots wird nur der NEUESTE als Bild
    mitgeschickt – ältere werden ausgeblendet (spart sehr viel Kontext). Gibt es eine Verdichtung
    (kompakt), sieht das Modell nur den System-Prompt und alles ab der letzten Verdichtung."""
    last_compact = max((i for i, m in enumerate(messages) if m.get("kompakt")), default=-1)
    if last_compact > 0:
        head = [m for m in messages[:1] if m.get("role") == "system"]
        messages = head + messages[last_compact:]
    last_img = max((i for i, m in enumerate(messages) if m.get("screenshot")), default=-1)
    last_user_img = max((i for i, m in enumerate(messages) if m.get("bilder")), default=-1)
    out = []
    for i, m in enumerate(messages):
        m2 = {k: v for k, v in m.items() if k not in INTERNAL_KEYS}
        if m.get("bilder"):      # vom Nutzer angehängt: das zuletzt geschickte Vorlagenbild bleibt immer sichtbar
            daten = []
            for p in m["bilder"] if i == last_user_img else []:
                try:
                    with open(p, "rb") as f:
                        daten.append(base64.b64encode(f.read()).decode())
                except OSError:
                    pass
            if daten:
                m2["images_b64"] = daten
                m2["content"] = (m2.get("content") or "") + f"\n[{len(daten)} Bild(er) vom Nutzer angehängt – sieh sie dir genau an.]"
            else:
                m2["content"] = (m2.get("content") or "") + "\n[Früher angehängtes Bild – nicht mehr sichtbar.]"
        if m.get("screenshot"):
            if i == last_img:
                try:
                    with open(m["screenshot"], "rb") as f:
                        m2["images_b64"] = [base64.b64encode(f.read()).decode()]
                except OSError:
                    m2["content"] = (m2.get("content") or "") + " (Bild nicht mehr vorhanden)"
            else:
                m2["content"] = ("[Älteres Blender-Bild – ausgeblendet. Für den aktuellen Stand blender__ansicht nutzen.]"
                                 if os.path.basename(str(m["screenshot"])).startswith("blender_") else
                                 "[Älterer Screenshot – ausgeblendet. Für den aktuellen Stand pc_screenshot nutzen.]")
        out.append(m2)
    return out


class AgentWorker(QObject):
    token = Signal(str)                 # Text-Stück der Antwort
    reasoning = Signal(str)             # "Nachdenken" des Modells
    tool_started = Signal(str, str)     # call_id, Beschreibung
    tool_finished = Signal(str, str)    # call_id, Ergebnis
    question = Signal(str, str, list)   # call_id, Frage, Antwortmöglichkeiten
    pc_active = Signal(bool)            # PC-Steuerung beginnt/endet (App minimieren, Steuerleiste zeigen)
    screenshot = Signal(str)            # Pfad eines neuen Screenshots (für die Anzeige im Chat)
    message_added = Signal(object)      # neue Nachricht für den Verlauf (dict)
    step_started = Signal()
    context_info = Signal(int, int, str)  # belegte Tokens, Kontextgröße, Erklärung
    context_breakdown = Signal(object)    # Aufschlüsselung (dict) für das Kontext-Panel
    notice = Signal(str)                  # Hinweis im Chat (z.B. Verlauf gekürzt)
    error = Signal(str)
    finished = Signal()

    def __init__(self, settings: Settings, category: Category, history: list[dict],
                 categories: list[Category] | None = None, chat_title: str = "") -> None:
        super().__init__()
        self.settings = settings
        self.category = category
        self.categories = list(categories or [category])
        self.chat_title = chat_title
        self.kb = knowledge.KnowledgeBase(self.categories)
        self._kb_always_ok = False
        self.history = list(history)
        self.stop_event = threading.Event()
        self._answer_event = threading.Event()
        self._answer = ""
        self.waiting_for_answer = False
        self.toolbox = Toolbox(category.folder, category.allow_write, category.allow_commands,
                               category.allow_internet, getattr(category, "extra_folders", []) or [])
        self.toolbox.allow_computer = bool(getattr(category, "allow_computer", False))
        self._computer = None
        self._pc_on = False
        self._pc_always_ok = False
        self._pc_history: list[str] = []    # letzte Aktionen (Schleifenschutz)
        self._pc_acted_this_step = False
        self.musik: McpClient | None = None     # wird in _loop verbunden (nicht im GUI-Thread)
        self._musik_log = ""                    # Ergebnisse des Studios (belegt z.B. WAV-Pfade)
        self.blender: blender3d.Blender | None = None   # wird in _loop verbunden
        self._blender_log = ""                  # Ergebnisse aus Blender (belegt z.B. Export-Pfade)
        self.toolbox.knowledge_prefixes = {knowledge.GLOBAL} | {knowledge.slug(c.name).lower()
                                                                for c in self.categories}

    # ---------- von der Oberfläche aufgerufen ----------
    def stop(self) -> None:
        self.stop_event.set()
        self._answer_event.set()

    def provide_answer(self, text: str) -> None:
        self._answer = text
        self._answer_event.set()

    @Slot()
    def run(self) -> None:
        try:
            self._loop()
        except LLMError as e:
            self.error.emit(str(e))
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "FailSafeException":
                self.error.emit("⛔ Not-Aus: Maus in die obere linke Ecke bewegt – PC-Steuerung abgebrochen.")
            else:
                self.error.emit(f"{type(e).__name__}: {e}")
        finally:
            if self._pc_on:
                self.pc_active.emit(False)
            self.finished.emit()

    # ---------- PC-Steuerung ----------
    def _pc(self, call_id: str, name: str, args: dict, msgs: list[dict]) -> str:
        try:
            from . import computer
        except (Exception, SystemExit) as e:  # Linux ohne X11/XWayland oder ohne tk
            return f"FEHLER: PC-Steuerung geht auf diesem System nicht ({str(e)[:200]}). Sag das dem Nutzer, nicht erneut versuchen."
        if self._computer is None:
            self._computer = computer.Computer()
        if not self._pc_on:
            self._pc_on = True
            self.pc_active.emit(True)
            time.sleep(0.8)  # App-Fenster minimieren lassen, bevor wir den Bildschirm ansehen
        desc = computer.describe(name, args)
        acting = name in computer.NEEDS_CONFIRM
        if acting and self._pc_acted_this_step:
            return ("NICHT AUSGEFÜHRT: Pro Antwort nur EINE Aktion. Prüfe erst den neuen Screenshot und "
                    "entscheide dann den nächsten Schritt.")
        if acting and self._pc_history[-2:] == [desc, desc]:
            return ("NICHT AUSGEFÜHRT: Diese Aktion wurde schon zweimal genau so versucht. Sie wirkt offenbar "
                    "nicht. Halte an, beschreibe, was du auf dem Screenshot siehst, und frage mit ask_user nach.")
        if name in computer.NEEDS_CONFIRM and self.settings.pc_bestaetigen and not self._pc_always_ok:
            always = "Ja – alle weiteren in diesem Chat"
            ans = self._wait_answer(call_id, f"Darf ich das tun?\n\n**{desc}**", ["Ja", "Nein", always])
            if ans is None:
                return "Abgebrochen."
            if ans == always:
                self._pc_always_ok = True
            elif ans != "Ja":
                return f"Der Nutzer hat die Aktion abgelehnt ({ans}). Frag nach, was stattdessen passieren soll."
        else:
            self.tool_started.emit(call_id, desc)
        if name == "pc_screenshot":
            return self._take_screenshot()
        result = computer.execute(self._computer, name, args)
        if acting:
            self._pc_acted_this_step = True
            self._pc_history.append(desc)
            self._pc_history = self._pc_history[-6:]
        time.sleep(0.6)  # Bildschirm kurz reagieren lassen
        if acting and not result.startswith("FEHLER"):
            return result + " " + self._take_screenshot(auto=True)
        return result

    def _take_screenshot(self, auto: bool = False) -> str:
        from .paths import data_root
        shot = self._computer.screenshot()
        folder = data_root() / "screenshots" / time.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
        path.write_bytes(shot.png_bytes)
        self._pending_image = {
            "role": "user", "screenshot": str(path),
            "content": f"[Screenshot des Bildschirms, {shot.width}x{shot.height} Pixel. "
                       "Alle Koordinaten beziehen sich auf dieses Bild.]"}
        self.screenshot.emit(str(path))
        if auto:
            return "Neuer Screenshot nach der Aktion folgt – prüfe, ob sie gewirkt hat."
        return f"Screenshot aufgenommen ({shot.width}x{shot.height}). Das Bild folgt als nächste Nachricht."

    # ---------- Rückfrage ----------
    def _wait_answer(self, call_id: str, question: str, options: list[str]) -> str | None:
        self._answer = ""
        self._answer_event.clear()
        self.waiting_for_answer = True
        self.question.emit(call_id, question, options)
        while not self._answer_event.wait(0.2):
            pass
        self.waiting_for_answer = False
        return None if self.stop_event.is_set() else self._answer

    def _ask_user(self, call_id: str, args: dict) -> str:
        q = str(args.get("question") or "").strip() or "Kannst du das bitte genauer erklären?"
        opts = [str(o) for o in (args.get("options") or []) if str(o).strip()][:6]
        ans = self._wait_answer(call_id, q, opts)
        if ans is None:
            return "Der Nutzer hat nicht geantwortet (abgebrochen)."
        return f"Antwort des Nutzers: {ans}"

    def _skill(self, call_id: str, name: str, args: dict) -> str:
        if name == "skill_speichern" and not (self._kb_always_ok or is_autonom(self.settings)):
            yes, always = "Ja, speichern", "Ja – in diesem Chat nicht mehr fragen"
            ans = self._wait_answer(call_id, skills.confirm_text(args), [yes, "Nein", always])
            if ans is None:
                return "Abgebrochen – nichts geändert."
            if ans == always:
                self._kb_always_ok = True
            elif ans != yes:
                return f"Der Nutzer hat abgelehnt ({ans}). Nichts geändert."
        else:
            self.tool_started.emit(call_id, skills.describe(name, args))
        result = skills.execute(name, args, self.category.folder)
        if name == "skill_speichern" and result.startswith("OK"):
            self.notice.emit("✨ " + result)
        return result

    def _knowledge(self, call_id: str, name: str, args: dict) -> str:
        if (name == "wissen_speichern" and getattr(self, "_learning", False)
                and _BAD_LEARNING.search(str(args.get("inhalt", "")))):
            self.tool_started.emit(call_id, knowledge.describe(name, args))
            return BAD_LEARNING_TEXT
        if name in knowledge.NEEDS_CONFIRM and not (self.settings.wissen_ohne_nachfrage or self._kb_always_ok
                                                    or is_autonom(self.settings)):
            yes = "Ja, speichern" if name == "wissen_speichern" else "Ja, löschen"
            always = "Ja – in diesem Chat nicht mehr fragen"
            ans = self._wait_answer(call_id, knowledge.confirm_text(name, args, self.category), [yes, "Nein", always])
            if ans is None:
                return "Abgebrochen – nichts geändert."
            if ans == always:
                self._kb_always_ok = True
            elif ans != yes:
                return f"Der Nutzer hat abgelehnt ({ans}). Nichts geändert."
        else:
            self.tool_started.emit(call_id, knowledge.describe(name, args))
        source = f"Chat „{self.chat_title}“ vom {knowledge.today()}" if self.chat_title else knowledge.today()
        result = knowledge.execute(self.kb, self.category, name, args, source)
        # wissen_lesen mit einem normalen Dateipfad aus dem Arbeitsordner -> einfach als Datei lesen
        if name == "wissen_lesen" and result.startswith("FEHLER") and self.toolbox.root is not None:
            addr = str(args.get("adresse", "")).strip()
            try:
                is_file = (self.toolbox._resolve(addr)).is_file()
            except Exception:  # noqa: BLE001
                is_file = False
            if is_file:
                result = ("Hinweis: Das ist keine Wissens-Adresse, sondern eine normale Datei – sie wurde mit "
                          "read_file gelesen (benutze für Dateien künftig read_file).\n"
                          + self.toolbox.execute("read_file", {"path": addr}))
        if name in knowledge.NEEDS_CONFIRM and result.startswith("OK"):
            self.notice.emit("📚 " + result)
        return result

    # ---------- Musik-Studio ----------
    def _musik(self, call_id: str, name: str, args: dict) -> str:
        args = musik_args(name, args)
        self.tool_started.emit(call_id, describe_call(name, args))
        if self.musik is None:
            return f"FEHLER: {MUSIK_OFFLINE}"
        try:
            result = self.musik.call(name, args)
        except Exception as e:  # noqa: BLE001
            return f"FEHLER: {type(e).__name__}: {e}"
        if result.startswith("FEHLER"):
            return result
        self._musik_log += result + "\n"
        limit = self.toolbox.max_chars
        if len(result) > limit:
            result = result[:limit] + f"\n[NICHT VOLLSTÄNDIG: {len(result)} Zeichen, gekürzt]"
        # „OK“ wie bei den eigenen Werkzeugen: belegt eine Änderung (Grundregel 8)
        return result if name.removeprefix(MUSIK_PREFIX) in MUSIK_NUR_LESEN else f"OK: {result}"

    # ---------- Blender ----------
    def _blender(self, call_id: str, name: str, args: dict) -> str:
        self.tool_started.emit(call_id, describe_call(name, args))
        if self.blender is None:
            return f"FEHLER: {blender3d.OFFLINE}"
        result = self.blender.call(name, args, self.toolbox)
        if self.blender.bild:
            self._pending_image = {
                "role": "user", "screenshot": self.blender.bild,
                "content": "[Aktuelles Bild des Modells aus Blender, automatisch von der App gerendert.]"}
            self.screenshot.emit(self.blender.bild)
        if result.startswith("OK"):
            self._blender_log += result + "\n"
        limit = self.toolbox.max_chars
        return result if len(result) <= limit else result[:limit] + "\n[NICHT VOLLSTÄNDIG: gekürzt]"

    def _vergleich_vorlegen(self) -> bool:
        """Autonom-Modus: Die App legt den Vergleich mit dem Bild des Nutzers selbst vor, statt darauf zu hoffen."""
        b = self.blender
        if b is None or not b.referenz or not b.letztes:
            return False
        result = b.call("blender__vergleich", {"name": b.letztes}, self.toolbox)
        if result.startswith("FEHLER") or not b.bild:
            return False
        self._pending_image = {"role": "user", "screenshot": b.bild,
                               "content": "[Vergleich, automatisch von der App: links Bild des Nutzers, rechts dein Modell.]"}
        self.screenshot.emit(b.bild)
        return True

    # ---------- Verdichten ----------
    def _compact(self, msgs: list[dict], task_text: str, s, use_ollama: bool, root: str,
                 num_ctx: int, app_log: str = "") -> list[dict] | None:
        """Lässt das Modell den bisherigen Verlauf zusammenfassen und ersetzt ihn (für das Modell) dadurch.
        Der sichtbare Chat bleibt vollständig; nur das, was das Modell ab jetzt sieht, wird kürzer."""
        self.notice.emit("🗜 Kontext fast voll – der Agent fasst den bisherigen Verlauf zusammen und arbeitet "
                         "damit weiter …")
        req = strip_for_send(msgs) + [{"role": "user", "content": COMPACT_TEXT}]
        req, _notes = context.fit_messages(req, None, num_ctx)
        summary = ""
        try:
            if use_ollama:
                stream = stream_chat_ollama(root, s.model, req, None, 0.2, num_ctx, self.stop_event, think=False)
            else:
                stream = stream_chat(s.base_url, s.api_key, s.model, req, None, 0.2, self.stop_event)
            for delta in stream:
                if delta.get("content"):
                    summary += delta["content"]
        except LLMError as e:
            self.notice.emit(f"⚠ Zusammenfassen fehlgeschlagen ({e}) – ältere Inhalte werden stattdessen "
                             "ausgeblendet.")
            return None
        if self.stop_event.is_set():
            return None
        summary = summary.strip()
        if len(summary) < 80:
            self.notice.emit("⚠ Zusammenfassung zu kurz – ältere Inhalte werden stattdessen ausgeblendet.")
            return None
        note = {"role": "user", "ts": time.time(), "app_hinweis": True, "kompakt": True,
                "content": ("[VERDICHTETER VERLAUF – deine eigene Zusammenfassung des bisherigen Chats]\n"
                            f"{summary}\n\n"
                            + (f"VON DER APP PROTOKOLLIERT (verlässlich, gilt auch wenn oben etwas fehlt):\n"
                               f"{app_log}\n\n" if app_log else "")
                            + (f"AKTUELLE AUFGABE DES NUTZERS: «{task_text.strip()[:1500]}»\n" if task_text else "")
                            + "Mach genau beim Punkt „Offen / nächster Schritt“ weiter. Was unter „Bereits "
                              "gelesen/bearbeitet“ steht, ist ERLEDIGT – nicht noch einmal lesen, die "
                              "Teilergebnisse oben gelten. Bei großen Aufgaben: Teilergebnisse früh in die "
                              "Ergebnisdatei schreiben (write_file), dann gehen sie nie verloren.")}
        vorlage = next((m["bilder"] for m in reversed(msgs) if m.get("bilder")), None)
        if vorlage:
            note["bilder"] = vorlage      # das Bild des Nutzers überlebt das Verdichten
        self.message_added.emit(note)
        self.notice.emit(f"🗜 Verlauf verdichtet ({len(summary)} Zeichen Zusammenfassung) – weiter geht's.")
        return [msgs[0], note] if msgs and msgs[0].get("role") == "system" else [note]

    # ---------- Hauptschleife ----------
    def _loop(self) -> None:
        s = self.settings
        if not s.model:
            raise LLMError("Kein Modell gewählt. Bitte oben ein Modell auswählen.")
        self.musik, musik_fehler = connect_musik(self.category)
        if musik_fehler:
            self.notice.emit("🎵 " + musik_fehler)
        self.blender, blender_fehler = blender3d.connect(self.category)
        if blender_fehler:
            self.notice.emit("🧊 " + blender_fehler)
        if self.blender is not None:
            self.blender.stop, self.blender.melden = self.stop_event, self.notice.emit
            letzte = next((m for m in reversed(self.history) if m.get("role") == "user" and (m.get("content") or m.get("bilder"))), {})
            self.blender.bild_neu = bool(letzte.get("bilder"))        # das Bild gehört zu diesem Auftrag
            self.blender.auftrag = next((m.get("content") or "" for m in reversed(self.history) if m.get("role") == "user"
                                         and not m.get("screenshot") and not m.get("app_hinweis")), "")
            # Ein älteres Bild gilt nur, wenn der Auftrag sich darauf bezieht. Sonst würde jedes spätere
            # „baue mir …“ im selben Chat auf das alte Bild umgeleitet (und das freie Bauwerkzeug fehlen).
            altbild = next((m["bilder"][-1] for m in reversed(self.history) if m.get("bilder")), None)
            bezug = re.search(r"\bbild|foto|nachbau|nachbild|sowas|so ein|referenz|skizze|zeichnung|screenshot|wie (?:auf|im|das|der|die)\b"
                              r"|\bdas(?:selbe)?\b.*\b(?:nochmal|noch mal|erneut)|vorlage", self.blender.auftrag.lower())
            self.blender.referenz = altbild if (self.blender.bild_neu or bezug) else None
        parts = build_system_parts(s, self.category, self.toolbox, self.categories, self.history,
                                   self.musik, musik_fehler, blender3d.system_text(self.blender, blender_fehler))
        task_text = next((m.get("content", "") for m in reversed(self.history)
                          if m.get("role") == "user" and not m.get("screenshot") and not m.get("app_hinweis")), "")
        hits_text = knowledge_hits_text(self.kb, task_text)
        if hits_text:
            parts.append(("wissen_treffer", hits_text))
            self.notice.emit("📚 Passendes Wissen zur Aufgabe wurde automatisch mitgegeben.")
        system = {"role": "system", "content": "\n\n".join(t for _k, t in parts)}
        msgs = [system] + self.history
        autonom = is_autonom(s)
        tools = all_tools(self.toolbox, autonom, self.musik, self.blender)
        continue_max = AUTONOM_CONTINUE_MAX if autonom else AUTO_CONTINUE_MAX
        use_ollama = ollama.is_ollama_url(s.base_url)
        root = ollama.root_from_base(s.base_url)
        num_ctx, why = context.resolve_num_ctx(s, root) if use_ollama else (0, "Kontextgröße legt der Server fest.")
        if self.blender is not None and use_ollama:
            num_ctx, why = blender3d.kontext(s, num_ctx, why)
            self.blender.sprachmodell = (root, s.model)
            voll = blender3d.vram_warnung(root, s.model)
            if voll:
                self.notice.emit(voll)
        think = None
        if use_ollama:
            try:
                caps = context.model_info(root, s.model).get("capabilities", [])
                if "thinking" in caps:
                    think = bool(s.think)
                if caps and "vision" not in caps and any(m.get("bilder") for m in msgs):
                    msgs = [{k: v for k, v in m.items() if k != "bilder"} for m in msgs]
                    self.notice.emit(f"👁 {s.model} kann keine Bilder sehen – deine Bilder werden ignoriert. Wähle oben ein "
                                     "Modell mit Bildverständnis, z.B. gemma4.")
            except Exception:  # noqa: BLE001
                think = None
        self.context_info.emit(0, num_ctx, why)
        if num_ctx:
            # Ein einzelnes Werkzeug-Ergebnis darf höchstens ~30 % des Kontexts belegen
            self.toolbox.max_chars = max(4000, min(60_000, int(num_ctx * context.CHARS_PER_TOKEN * 0.3)))
        trim_notified = False
        auto_continues = 0
        last_user = next((m.get("content", "") for m in reversed(self.history)
                          if m.get("role") == "user" and not m.get("screenshot") and not m.get("app_hinweis")), "")
        target = find_target_file(last_user) if self.toolbox.allow_write else ""
        written: set[str] = set()
        checked_target = False
        controlled = False
        blocked_repeats = 0         # wie oft ein Aufruf als exakte Wiederholung blockiert wurde
        fruitless = 0               # erfolglose Versuche hintereinander (Fehler, keine Treffer, Wiederholung)
        fruitless_total = 0
        stuck_episodes = 0
        compactions = 0
        presaved = False
        files_read: list[str] = []  # von der App protokolliert (für die Verdichtung)
        empty_nudges = 0
        repeat_aborts = 0
        searches_in_row = 0
        rewrites = 0
        learned = False
        verifies = 0               # Autonom-Modus: Selbstprüfungen (zweite nur, wenn danach wieder geändert wurde)
        done_log: list[str] = []
        done_at_verify: list[str] = []
        blender_geprueft = 0       # Bauschritte in Blender bei der letzten Selbstprüfung
        recent: list[tuple[str, str, str]] = []   # (Werkzeug, Argumente, Ergebnis) – Wiederholungsschutz
        done: set[str] = set()      # Selbstkontrolle: welche Arten von Aktionen waren erfolgreich
        claim_fixes = 0
        if len(self.history) >= LONG_CHAT:
            self.notice.emit(f"💡 Dieser Chat ist sehr lang ({len(self.history)} Nachrichten). Lange Chats mit alten "
                             "Fehlern verwirren kleine Modelle – sie ahmen sie nach. Besser: Wichtiges als Wissen "
                             "sichern lassen und einen neuen Chat beginnen.")
        max_steps = effective_max_steps(s)

        rescued = False
        for step in range(1, max_steps + 2):
            step_tools = tools
            if step > max_steps:
                # Notbremse (B5): Schrittlimit erreicht -> genau EIN Rettungsschritt, der das Ergebnis sichert
                if not getattr(s, "abschluss_check", True):
                    break
                rescued = True
                if target and not _is_written(target, written):
                    step_tools = [t for t in tools if t["function"]["name"] == "write_file"]
                    msgs.append({"role": "user", "content": RESCUE_WRITE.format(path=target), "ts": time.time()})
                    self.notice.emit(f"⏳ Schrittlimit erreicht – letzter Schritt: Ergebnis nach „{target}“ sichern.")
                else:
                    step_tools = []
                    msgs.append({"role": "user", "content": RESCUE_SUMMARY, "ts": time.time()})
                    self.notice.emit("⏳ Schrittlimit erreicht – letzter Schritt: Zwischenstand zusammenfassen.")
            self.step_started.emit()
            content, thinking = "", ""
            calls: dict[int, dict] = {}
            # Kontext fast voll -> Verlauf verdichten (Zusammenfassung statt stilles Abschneiden)
            if (num_ctx and compactions < COMPACT_MAX and not rescued and len(msgs) > 6
                    and context.estimate_tokens(strip_for_send(msgs), step_tools) > num_ctx * COMPACT_AT):
                if target and not presaved and self.toolbox.allow_write and not _is_written(target, written):
                    # erst Teilergebnisse auf die Platte – eine Datei geht beim Verdichten nie verloren
                    presaved = True
                    msgs.append({"role": "user", "content": PRESAVE_TEXT.format(path=target), "ts": time.time(),
                                 "app_hinweis": True})
                    self.notice.emit(f"💾 Kontext fast voll – der Agent sichert erst seine Teilergebnisse in "
                                     f"„{target}“, dann wird verdichtet.")
                else:
                    log = []
                    if files_read:
                        log.append("Bereits gelesen: " + ", ".join(files_read[-40:]))
                    if written:
                        log.append("Bereits geschrieben: " + ", ".join(sorted(written)))
                    new_msgs = self._compact(msgs, task_text, s, use_ollama, root, num_ctx, "\n".join(log))
                    compactions += 1
                    presaved = False
                    if new_msgs is None and self.stop_event.is_set():
                        return
                    if new_msgs is not None:
                        msgs = new_msgs
                        recent = []
            send = strip_for_send(msgs)
            if num_ctx:
                send, notes = context.fit_messages(send, step_tools, num_ctx)
                if notes and not trim_notified:
                    trim_notified = True
                    self.notice.emit(f"Kontext fast voll ({context.fmt_k(num_ctx)}): Ältere Datei-/Web-Inhalte "
                                     "werden ab jetzt gezielt ausgeblendet, damit nichts unbemerkt verloren geht. "
                                     "Tipp: Für ein neues Thema einen neuen Chat beginnen.")
            self.context_breakdown.emit(context.breakdown(parts, step_tools, send, len(msgs), num_ctx, why))
            if use_ollama:
                stream = stream_chat_ollama(root, s.model, send, step_tools or None, s.temperature, num_ctx,
                                            self.stop_event, think=think)
            else:
                stream = stream_chat(s.base_url, s.api_key, s.model, send, step_tools or None, s.temperature,
                                     self.stop_event)
            flag = {"repeat": False}
            for delta in _guard_repeat(stream, flag):
                if "_usage" in delta:
                    u = delta["_usage"]
                    self.context_info.emit(u["prompt"] + u["completion"], num_ctx, why)
                    self.context_breakdown.emit(
                        context.breakdown(parts, tools, send, len(msgs), num_ctx, why, real_prompt=u["prompt"]))
                    continue
                think_txt = delta.get("reasoning") or delta.get("reasoning_content")
                if think_txt:
                    thinking += think_txt
                    self.reasoning.emit(think_txt)
                if delta.get("content"):
                    content += delta["content"]
                    self.token.emit(delta["content"])
                for tc in delta.get("tool_calls") or []:
                    idx = tc.get("index", len(calls))
                    entry = calls.setdefault(idx, {"id": "", "type": "function",
                                                   "function": {"name": "", "arguments": ""}})
                    if tc.get("id"):
                        entry["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        entry["function"]["name"] += fn["name"]
                    args = fn.get("arguments")
                    if args:
                        entry["function"]["arguments"] += args if isinstance(args, str) else json.dumps(args)

            if self.stop_event.is_set():
                if content:
                    msg = {"role": "assistant", "content": content + "\n\n*(abgebrochen)*", "ts": time.time()}
                    if thinking:
                        msg["thinking"] = thinking
                    self.message_added.emit(msg)
                return

            if flag["repeat"]:
                # Ollama hat abgebrochen, weil sich das Modell endlos wiederholt hat -> neu anstoßen statt Ende
                if repeat_aborts >= REPEAT_ABORT_MAX or step >= max_steps:
                    raise LLMError("Das Modell hat sich mehrmals endlos wiederholt (token repeat limit) – abgebrochen. "
                                   "Tipp: neuen Chat beginnen oder die Aufgabe kleiner formulieren.")
                repeat_aborts += 1
                msgs.append({"role": "user", "content": REPEAT_ABORT_TEXT, "ts": time.time(), "app_hinweis": True})
                self.notice.emit(f"↻ Das Modell hat sich wiederholt und wurde abgebrochen – neuer Anlauf "
                                 f"({repeat_aborts}/{REPEAT_ABORT_MAX}).")
                continue

            msg: dict = {"role": "assistant", "content": content, "ts": time.time()}
            if thinking:
                msg["thinking"] = thinking
            ordered = [calls[i] for i in sorted(calls)]
            for c in ordered:
                c["id"] = c["id"] or f"call_{new_id()}"
            if ordered:
                msg["tool_calls"] = ordered
            msgs.append(msg)
            self.message_added.emit(msg)

            if not ordered:
                if rescued:
                    # Sicherheitsnetz: Im Rettungsschritt nur Text statt write_file? Dann speichert die App
                    # diesen Text selbst in die verlangte Datei – das Ergebnis geht nie verloren.
                    if target and not _is_written(target, written) and content.strip():
                        res = self.toolbox.execute("write_file", {"path": target, "content": content.strip() + "\n"})
                        if res.startswith("OK"):
                            written.add(_norm_path(target))
                            self.notice.emit(f"💾 Der Agent hat nicht selbst gespeichert – seine Antwort wurde "
                                             f"automatisch nach „{target}“ geschrieben.")
                    break
                # Leere Antwort (z.B. nach zu langem Nachdenken abgeschnitten) -> anstoßen statt aufhören
                if not content.strip() and empty_nudges < 2 and step < max_steps:
                    empty_nudges += 1
                    msgs.append({"role": "user", "content": EMPTY_TEXT, "ts": time.time(), "app_hinweis": True})
                    self.notice.emit("↻ Leere Antwort – der Agent wird angestoßen, weiterzumachen.")
                    continue
                # Selbstkontrolle: behauptete Erfolge gegen echte Werkzeug-Ergebnisse und Festplatte prüfen
                if getattr(s, "selbstkontrolle", True):
                    reasons = check_claims(content, done, self.toolbox, self._musik_log + self._blender_log)
                    if reasons and claim_fixes < CLAIM_FIX_MAX and step < max_steps:
                        claim_fixes += 1
                        fix = {"role": "user", "content": CLAIM_TEXT.format(reasons="\n".join(reasons)),
                               "ts": time.time(), "app_hinweis": True}
                        msgs.append(fix)
                        self.message_added.emit(fix)
                        self.notice.emit("⚠ Selbstkontrolle: Der Agent hat etwas als erledigt gemeldet, das nicht "
                                         "belegt ist – er wird korrigiert.\n" + "\n".join(reasons))
                        continue
                    if reasons:
                        self.notice.emit("⚠ Achtung, NICHT belegt – bitte selbst prüfen:\n" + "\n".join(reasons))
                        return
                if (getattr(s, "auto_weiter", True) and auto_continues < continue_max
                        and looks_like_announcement(content)):
                    auto_continues += 1
                    msgs.append({"role": "user", "content": AUTO_CONTINUE_TEXT, "ts": time.time()})
                    self.notice.emit("↻ Nur angekündigt, nicht ausgeführt – automatisch weiter "
                                     f"({auto_continues}/{continue_max}).")
                    continue
                if (getattr(s, "auto_weiter", True) and auto_continues < continue_max
                        and looks_like_offer(content)):
                    auto_continues += 1
                    msgs.append({"role": "user", "content": OFFER_CONTINUE_TEXT, "ts": time.time()})
                    self.notice.emit("↻ Der Agent hat angeboten nachzusehen – automatisch „Ja“ "
                                     f"(nur Lesen, {auto_continues}/{continue_max}).")
                    continue
                if autonom and auto_continues < continue_max and looks_like_permission_question(content):
                    auto_continues += 1
                    msgs.append({"role": "user", "content": AUTONOM_OFFER_TEXT, "ts": time.time()})
                    self.notice.emit("↻ Autonom-Modus: Der Agent wollte eine Erlaubnis – automatisch weiter "
                                     f"({auto_continues}/{continue_max}).")
                    continue
                # P2.2 Abschluss-Check: verlangte Zieldatei noch nicht geschrieben?
                pending = target and not _is_written(target, written)
                if getattr(s, "abschluss_check", True) and pending:
                    if step >= max_steps:
                        continue   # keine Schritte mehr -> nächster Durchlauf ist der Rettungsschritt
                    if not checked_target:
                        checked_target = True
                        msgs.append({"role": "user", "content": CHECK_TEXT.format(path=target), "ts": time.time()})
                        self.notice.emit(f"↻ Verlangt war, das Ergebnis nach „{target}“ zu schreiben – "
                                         "erinnere den Agenten daran.")
                        continue
                # optionale Kontrollfrage
                if getattr(s, "kontrollfrage", False) and not controlled and step < max_steps:
                    controlled = True
                    msgs.append({"role": "user", "content": CONTROL_TEXT, "ts": time.time()})
                    self.notice.emit("↻ Kontrollfrage: Ist alles erledigt?")
                    continue
                # Autonom-Modus: nach echten Änderungen einmal kritisch gegen die Quelle prüfen lassen
                aus_bild = self.blender is not None and self.blender.umgewandelt and not done_log     # fertiges Modell nicht zerprüfen
                if autonom and done and not aus_bild and verifies < VERIFY_MAX and step < max_steps - 3 and (
                        verifies == 0 or len(done_at_verify) < len(done_log)
                        or (self.blender is not None and self.blender.referenz and self.blender.schritte > blender_geprueft)):
                    verifies += 1
                    done_at_verify = list(done_log)
                    blender_geprueft = self.blender.schritte if self.blender is not None else 0
                    recent = []     # Nachlesen zur Prüfung nicht als Wiederholung blockieren
                    # nur Musik gemacht, keine Dateien geändert -> passende kurze Prüfung
                    pruefung = (blender3d.PRUEFUNG if self._blender_log and not done_log else
                                VERIFY_MUSIK_TEXT if self._musik_log and not done_log else VERIFY_TEXT)
                    verify = pruefung
                    if task_text.strip():
                        verify = (f"Die ursprüngliche Aufgabe des Nutzers lautete: «{task_text.strip()[:1500]}»\n"
                                  "0. Liste JEDE einzelne Vorgabe daraus auf (z.B. Material/Zutat, Menge, Ort, Name, "
                                  "Datei) und prüfe, ob dein Ergebnis sie GENAU erfüllt. Weicht etwas ab (z.B. eine "
                                  "andere Zutat als verlangt): Das ist ein FEHLER – korrigieren.\n" + pruefung)
                    from .checks import find_project_check, run_project_check
                    if (self.toolbox.allow_commands and self.category.folder
                            and find_project_check(self.category.folder)):
                        self.notice.emit("🧪 Prüfskript des Projekts läuft …")
                        res = run_project_check(self.category.folder)
                        if res is not None:
                            code, out = res
                            verdict = ("Es meldet KEINE Fehler." if code == 0 else
                                       "Es meldet FEHLER – behebe JEDEN gemeldeten Fehler, bevor du fertig meldest. "
                                       "Die Meldungen des Skripts sind verlässlicher als deine eigene Einschätzung.")
                            verify = (f"PRÜFSKRIPT DES PROJEKTS wurde automatisch ausgeführt. {verdict}\n{out}\n\n"
                                      + verify)
                            self.notice.emit("🧪 Prüfskript: " + ("keine Fehler ✓" if code == 0
                                                                  else f"Fehler gemeldet (Exit-Code {code})"))
                    if self._blender_log and not done_log:
                        verify += blender3d.pruef_zusatz(self.blender)
                        if self._vergleich_vorlegen():
                            verify = ("Die Aufgabe des Nutzers lautete: «" + task_text.strip()[:800] + "»" + blender3d.pruef_zusatz(self.blender)
                                      + "\nDas Bild zum Vergleich liegt schon bei: LINKS das Bild des Nutzers, RECHTS dein Modell. "
                                       "Fehlt ein wichtiges Teil oder sitzt etwas klar falsch, behebe es in EINEM Aufruf. "
                                       "Ist das Motiv gut zu erkennen, ändere nichts mehr und melde kurz das Ergebnis samt ehrlicher Abweichungen.")
                    msgs.append({"role": "user", "content": verify, "ts": time.time(), "app_hinweis": True})
                    img = getattr(self, "_pending_image", None)
                    if img:
                        self._pending_image = None
                        msgs.append(img)
                        self.message_added.emit(img)
                    self.notice.emit("🔎 Autonom-Modus: Ergebnis wird vor der Abschlussmeldung kritisch geprüft.")
                    continue
                # Lernen: Musste er sich etwas mühsam erarbeiten, hält er es fürs nächste Mal im Wissen fest
                struggled = stuck_episodes > 0 or fruitless_total >= 3 or rewrites >= 1
                if autonom and struggled and not learned and self.category.folder and step < max_steps - 2:
                    learned = True
                    self._learning = True
                    msgs.append({"role": "user", "content": LEARN_TEXT, "ts": time.time(), "app_hinweis": True})
                    self.notice.emit("🧠 Der Agent hält fest, was er sich in dieser Aufgabe erarbeitet hat.")
                    continue
                return

            self._pc_acted_this_step = False
            for c in ordered:
                if self.stop_event.is_set():
                    return
                name = c["function"]["name"]
                args = parse_args(c["function"]["arguments"])
                if name == "ask_user":
                    result = self._ask_user(c["id"], args)
                elif name in knowledge.NAMES:
                    result = self._knowledge(c["id"], name, args)
                    if result.startswith("OK") and name in knowledge.NEEDS_CONFIRM:
                        done.update({"write", "delete"})
                elif name in skills.NAMES:
                    result = self._skill(c["id"], name, args)
                    if result.startswith("OK") and name == "skill_speichern":
                        done.add("write")
                elif name.startswith("pc_") and self.toolbox.allow_computer:
                    result = self._pc(c["id"], name, args, msgs)
                    if name != "pc_screenshot" and not result.startswith(("FEHLER", "NICHT", "Abgebrochen", "Der Nutzer")):
                        done.update({"write", "run", "delete"})
                elif blender3d.is_blender(name):
                    result = self._blender(c["id"], name, args)
                    if result.startswith("OK"):
                        done.update({"write", "run", "delete"})
                        fruitless = 0
                elif is_musik(name):
                    # bewusst ohne Wiederholungssperre: nach jeder Änderung muss erneut gerendert werden können
                    result = self._musik(c["id"], name, args)
                    if result.startswith("OK"):
                        done.update({"write", "run", "delete"})
                        fruitless = 0
                else:
                    key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                    prev = next((r for n_, a_, r in recent if (n_, a_) == key), None)
                    allowed = True
                    if name == "delete_file" and prev is None and not autonom:
                        ans = self._wait_answer(c["id"], f"Darf ich das löschen?\n\n**{args.get('path', '?')}**\n\n"
                                                "(wird in den Papierkorb „.papierkorb“ verschoben – wiederherstellbar)",
                                                ["Ja, löschen", "Nein"])
                        allowed = ans == "Ja, löschen"
                        if not allowed:
                            result = ("Abgebrochen." if ans is None else
                                      f"Der Nutzer hat das Löschen abgelehnt ({ans}). NICHTS wurde gelöscht. "
                                      "Frag nach, was stattdessen passieren soll.")
                    else:
                        self.tool_started.emit(c["id"], describe_call(name, args))
                    if not allowed:
                        pass
                    elif prev is not None and name not in NO_REPEAT_CHECK:
                        # P2.3: exakt derselbe Aufruf wie eben – nicht nochmal ausführen
                        if prev.startswith("FEHLER"):
                            result = ("NICHT ERNEUT AUSGEFÜHRT: Genau dieser Aufruf ist eben schon fehlgeschlagen:\n"
                                      f"{prev[:300]}\nÄndere die Argumente oder nimm ein anderes Werkzeug.")
                        else:
                            result = ("BEREITS ERLEDIGT (das ist KEIN Fehler): Genau diesen Aufruf hast du eben schon "
                                      f"gemacht, und er hat geklappt. Ergebnis: {prev[:300]}\n"
                                      "Nicht wiederholen – mach mit dem NÄCHSTEN Schritt der Aufgabe weiter oder "
                                      "antworte, wenn alles erledigt ist.")
                        blocked_repeats += 1
                    else:
                        result = self.toolbox.execute(name, args)
                        if name in MUTATING and result.startswith("OK"):
                            done_log.append(name)
                            # Etwas wurde geändert: frühere Lese-/Befehlsergebnisse sind veraltet und dürfen
                            # wieder ausgeführt werden (z.B. Skript korrigiert -> erneut starten und prüfen).
                            recent = [r for r in recent if r[0] in MUTATING and r[0] != "run_command"]
                        recent.append((key[0], key[1], result))
                        del recent[:-REPEAT_WINDOW]
                        if name == "write_file" and result.startswith("OK"):
                            p_norm = _norm_path(str(args.get("path", "")))
                            if p_norm in written:
                                rewrites += 1      # eigene Datei korrigiert -> es gab etwas zu lernen
                            written.add(p_norm)
                        if result.startswith("OK"):
                            if name in ("write_file", "make_dir"):
                                done.add("write")
                            elif name == "delete_file":
                                done.update({"delete", "write"})
                            elif name == "run_command":
                                done.update({"run", "write", "delete"})
                if name == "read_file" and not is_fruitless(result):
                    rp = str(args.get("path", "")).replace("\\", "/")
                    if rp and rp not in files_read:
                        files_read.append(rp)
                # Festhängen erkennen: erfolglose Versuche hintereinander zählen
                if name not in ("ask_user", "skill_laden") and not name.startswith("pc_"):
                    if is_fruitless(result):
                        fruitless += 1
                        fruitless_total += 1
                    elif name in MUTATING or name in ("read_file", "fetch_url", "wissen_lesen"):
                        fruitless = 0
                        searches_in_row = 0
                    if name in SEARCH_TOOLS:
                        searches_in_row += 1
                        if searches_in_row >= SEARCHES_STUCK:   # nur noch suchen, nichts lesen/tun -> festgefahren
                            fruitless = max(fruitless, STUCK_AFTER)
                            searches_in_row = 0
                # P2.1 Schrittbudget sichtbar machen
                if name != "ask_user" and not rescued:
                    left = max_steps - step
                    result += f"\n[Schritt {step}/{max_steps}]"
                    if left <= 2:
                        result += (f" Nur noch {left} Schritt{'e' if left != 1 else ''}: Sichere jetzt dein Ergebnis"
                                   + (f" (write_file nach {target})" if target and not _is_written(target, written)
                                      else " (zusammenfassen bzw. Datei schreiben)") + ".")
                self.tool_finished.emit(c["id"], result)
                tmsg = {"role": "tool", "tool_call_id": c["id"], "name": name, "content": result}
                msgs.append(tmsg)
                self.message_added.emit(tmsg)
                img = getattr(self, "_pending_image", None)
                if img:  # Screenshot als eigene Nachricht mit Bild hinterherschicken
                    self._pending_image = None
                    msgs.append(img)
                    self.message_added.emit(img)
                if self.stop_event.is_set():
                    return
            # Problemlöse-Modus: mehrere erfolglose Versuche hintereinander -> Strategie wechseln statt im Kreis
            if autonom and fruitless >= STUCK_AFTER and stuck_episodes < STUCK_MAX and not rescued:
                stuck_episodes += 1
                fruitless = 0
                recent = []
                hint = {"role": "user", "content": STUCK_TEXT, "ts": time.time(), "app_hinweis": True}
                msgs.append(hint)
                self.message_added.emit(hint)
                self.notice.emit("🧭 Der Agent kommt nicht weiter – Problemlöse-Modus: Strategie wechseln "
                                 f"({stuck_episodes}/{STUCK_MAX}).")

        if rescued and (not target or _is_written(target, written)):
            saved = f" – Zwischenergebnis wurde nach „{target}“ gesichert" if target else ""
            self.notice.emit(f"Schrittlimit ({max_steps}) erreicht{saved}. Prüfe, ob alles vollständig ist; "
                             "für größere Aufgaben unter ⚙ Einstellungen → Max. Agent-Schritte mehr erlauben.")
            return
        self.error.emit(f"Maximale Anzahl an Agent-Schritten erreicht ({max_steps}). "
                        "Unter ⚙ Einstellungen → Max. Agent-Schritte kannst du mehr erlauben.")


def describe_call(name: str, args: dict) -> str:
    if name == "write_file":
        return f"write_file({args.get('path', '?')}, {len(args.get('content', ''))} Zeichen)"
    if name == "ask_user":
        return f"Rückfrage: {args.get('question', '')}"
    if name in knowledge.NAMES:
        return knowledge.describe(name, args)
    if name in skills.NAMES:
        return skills.describe(name, args)
    if name.startswith("pc_"):
        from .computer import describe as pc_describe
        return pc_describe(name, args)
    if blender3d.is_blender(name):
        return blender3d.describe(name, args)
    if is_musik(name):
        inner = ", ".join(f"{k}={v}" for k, v in args.items())
        return f"🎵 {name.removeprefix(MUSIK_PREFIX)} {inner}".rstrip()
    inner = ", ".join(f"{k}={v!r}" for k, v in args.items())
    return f"{name}({inner})"
