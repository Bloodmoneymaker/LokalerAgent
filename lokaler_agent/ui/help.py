"""Hilfetexte und das ⓘ-Info-Symbol (Hover oder Klick zeigt die Erklärung)."""
from __future__ import annotations

from .. import plattform
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolTip, QWidget

HELP: dict[str, tuple[str, str]] = {
    # ---------- Einstellungen ----------
    "server_typ": ("Server-Typ",
        "Welches Programm dein lokales Modell bereitstellt (z.B. <b>Ollama</b> oder <b>LM Studio</b>).<br><br>"
        "Wählst du hier etwas aus, wird die passende Server-URL automatisch eingetragen und die "
        "Modellliste neu geladen.<br><br>Nutzt du Ollama, ist schon alles richtig eingestellt."),
    "server_url": ("Server-URL",
        "Die Adresse, unter der die App dein Modell erreicht.<br><br>"
        "• Ollama: <code>http://localhost:11434/v1</code><br>"
        "• LM Studio: <code>http://localhost:1234/v1</code><br><br>"
        "Nur ändern, wenn dein Server woanders läuft (z.B. auf einem anderen PC im Netzwerk)."),
    "api_key": ("API-Key",
        "Ein Passwort für den Server. Lokale Server wie Ollama oder LM Studio brauchen keinen – "
        "der Eintrag ist dort egal.<br><br>Nur nötig, wenn dein Server einen Schlüssel verlangt."),
    "modell": ("Modell",
        "Welches KI-Modell antwortet. Die Liste zeigt die Modelle, die auf deinem Server installiert sind.<br><br>"
        "<b>Modelle laden</b> fragt den Server neu, z.B. nachdem du eins installiert hast:<br>"
        "<code>ollama pull qwen3:8b</code><br><br>"
        "Für Werkzeuge (Dateien, Internet) muss das Modell <b>Tool-Unterstützung</b> haben "
        "(z.B. gemma4, qwen3, llama3.1). Größere Modelle arbeiten zuverlässiger, sind aber langsamer."),
    "temperatur": ("Temperatur",
        "Bestimmt, wie <b>zufällig bzw. kreativ</b> das Modell antwortet.<br><br>"
        "• <b>0 – 0,4</b>: genau, gleichbleibend, verlässlich – gut für Arbeit mit Dateien, Code und Fakten.<br>"
        "• <b>0,5 – 0,7</b>: ausgewogen.<br>"
        "• <b>0,8 – 1,0+</b>: kreativer und abwechslungsreicher – gut für Texte und Ideen, "
        "aber mehr Fehler und Erfundenes.<br><br>Empfehlung für den Agenten: <b>0,3 – 0,4</b>."),
    "schritte": ("Max. Agent-Schritte",
        "Ein Agent arbeitet in <b>Runden</b>: z.B. Datei suchen → Datei lesen → im Internet suchen → antworten. "
        "Jede Runde ist ein Schritt.<br><br>"
        "Diese Zahl begrenzt, wie viele Schritte er pro Nachricht machen darf – als Schutz, "
        "damit sich ein Modell nicht endlos im Kreis dreht.<br><br>"
        "• 10 – 15 passt meistens.<br>"
        "• Erscheint „Maximale Anzahl an Agent-Schritten erreicht“, den Wert erhöhen.<br>"
        "• Im <b>Autonom-Modus</b> gelten immer mindestens 100 Schritte."),
    "autonom": ("Autonom arbeiten",
        "<b>An:</b> Der Agent erledigt eine Aufgabe selbstständig von Anfang bis Ende: planen → ausführen → "
        "selbst prüfen → erst dann melden. Er fragt nicht um Erlaubnis, trifft bei Unklarheiten sinnvolle "
        "Annahmen (und nennt sie am Ende), sucht bei Problemen selbst nach Lösungen und legt fehlende "
        "Anleitungen als Skill an.<br><br>"
        "Ohne Nachfrage: Wissen und Skills speichern, Löschen (landet im Papierkorb „.papierkorb“).<br>"
        "Weiter mit Nachfrage: PC-Steuerung (eigene Einstellung oben).<br>"
        "Ehrlichkeits-Prüfungen (nichts erfinden, keine unbelegten „erledigt“-Meldungen) bleiben aktiv.<br><br>"
        "<b>Aus:</b> vorsichtige Arbeitsweise mit Rückfragen und Bestätigungen."),
    "kontext": ("Kontextgröße",
        "Das <b>Kurzzeitgedächtnis</b> des Modells: wie viel Text (Anweisungen, Chatverlauf, gelesene Dateien, "
        "Webseiten) es auf einmal im Blick behält. Gemessen in Tokens (1K ≈ eine halbe bis eine Seite).<br><br>"
        "• <b>Automatisch (empfohlen)</b>: Die App wählt den größten Wert, der zusammen mit dem Modell in deine "
        "Grafikkarte passt – je nach Modell z.B. 24K oder 128K.<br>"
        "• Größer = mehr Gedächtnis, braucht aber mehr Grafikspeicher.<br>"
        "• Wird es im Chat eng, blendet die App alte Datei-Inhalte gezielt aus, statt dass das Modell "
        "unbemerkt etwas vergisst.<br><br>Wirkt nur mit Ollama."),
    "nachdenken": ("Nachdenken",
        "Modelle mit 🧠 können vor der Antwort <b>nachdenken</b> (Reasoning): Sie planen, prüfen und "
        "überlegen, ob sie nachfragen müssen. Das macht Antworten deutlich zuverlässiger, dauert aber "
        "etwas länger.<br><br>Im Chat erscheint das als aufklappbarer Block „💭 Nachgedacht“. "
        "Viele Modelle denken auf Englisch, auch wenn sie Deutsch antworten.<br><br>"
        "Kostet <b>keinen</b> Platz im Kontext, da das Nachdenken nicht erneut mitgeschickt wird."),
    "wissen_auto": ("Wissen ohne Nachfrage",
        "Normalerweise fragt der Agent, bevor er etwas ins Wissen schreibt oder daraus löscht – du siehst "
        "eine Vorschau und entscheidest.<br><br>Eingeschaltet: Er speichert/löscht selbstständig. "
        "Schneller, aber du hast weniger Kontrolle. Gelöschtes landet immer im Papierkorb-Ordner."),
    "datenordner": ("Datenordner",
        "Hier speichert die App deine Daten: Einstellungen, Projekte und Chats sowie das allgemeine Wissen "
        "(<code>%APPDATA%\\LokalerAgent</code>). Er bleibt bei Updates und Neuinstallation erhalten.<br><br>"
        "• <b>Skills</b> liegen im Programmordner unter <code>skills</code>.<br>"
        "• <b>Wissen eines Projekts</b> liegt in dessen eigenem Ordner (<code>…\\wissen</code>).<br>"
        "• <b>Modelle</b> verwaltet Ollama selbst (siehe Seite „Modelle“)."),
    "pc_bestaetigen": ("PC-Steuerung bestätigen",
        "Eingeschaltet: Vor jedem Klick, jeder Eingabe und jedem Tastendruck fragt der Agent in der Steuerleiste "
        "„Darf ich das tun?“. Screenshots macht er ohne Nachfrage.<br><br>"
        "Du kannst in einem Chat auch „Ja – alle weiteren“ wählen. Ausgeschaltet arbeitet er selbstständig – "
        "nur für Projekte, denen du wirklich vertraust."),
    "tts_stimme": ("Vorlese-Stimme",
        "Welche Stimme die Antworten beim Klick auf 🔊 vorliest. Angeboten werden alle Stimmen, die in Windows "
        "installiert sind.<br><br>Weitere Stimmen (auch andere Sprachen) installierst du in Windows unter "
        "<b>Einstellungen → Zeit und Sprache → Sprache &amp; Region</b> bzw. <b>Sprachausgabe</b>."),
    "tts_tempo": ("Vorlese-Tempo",
        "Wie schnell vorgelesen wird – von deutlich langsamer bis deutlich schneller. "
        "Mit <b>▶ Probehören</b> hörst du die Einstellung sofort (nochmal klicken = stoppen)."),
    "stt_modell": ("Spracheingabe",
        "Mit 🎤 im Eingabefeld (oder Strg+M) diktierst du deine Nachricht. Die Erkennung läuft mit "
        "<b>Whisper komplett lokal</b> – deine Stimme verlässt den PC nicht.<br><br>"
        "Größeres Modell = genauer, aber langsamer und größerer einmaliger Download. "
        "<b>small</b> ist ein guter Kompromiss. Mit Grafikkarte sind auch medium/large flott."),
    "stt_mikrofon": ("Mikrofon",
        "Welches Mikrofon für die Spracheingabe benutzt wird. „Windows-Standardmikrofon“ folgt der "
        "Einstellung in Windows (Sound → Eingabe)."),
    "agent_hilfen": ("Agenten-Hilfen",
        "Kleine lokale Modelle verlieren manchmal den Faden. Diese Automatiken helfen – starke Modelle merken "
        "davon kaum etwas:<br><br>"
        "• <b>Auto-Weiter:</b> Schreibt das Modell nur „Ich suche jetzt …“, ohne es zu tun, wird es automatisch "
        "angestoßen (höchstens 2×).<br>"
        "• <b>Abschluss-Check:</b> Steht in deiner Aufgabe z.B. „schreibe … nach antworten/x.md“ und die Datei "
        "wurde nicht geschrieben, erinnert die App den Agenten einmal daran.<br>"
        "• <b>Kontrollfrage:</b> Vor dem Ende fragt die App einmal „Ist alles erledigt?“. Gründlicher, kostet aber "
        "einen zusätzlichen Durchlauf – daher standardmäßig aus.<br><br>"
        "Immer aktiv (kosten nichts): Schrittanzeige „[Schritt 9/25]“ mit Warnung kurz vor dem Limit und Schutz "
        "vor exakt wiederholten Werkzeug-Aufrufen."),
    "kontext_meter": ("Kontext-Füllstand",
        "Wie voll das Kurzzeitgedächtnis des Modells nach der letzten Antwort ist.<br><br>"
        "Ab ca. 75 % blendet die App ältere Datei- und Web-Inhalte aus. Für ein neues Thema am besten "
        "einen <b>neuen Chat</b> beginnen – das ist schneller und das Modell bleibt aufmerksamer."),
    "system_prompt": ("System-Prompt",
        "Die <b>Grundanweisung</b>, die das Modell vor jedem Chat bekommt – in <b>allen</b> Projekten.<br><br>"
        "Hier gehört rein, wie der Agent allgemein sein soll (Sprache, Tonfall, Format).<br><br>"
        "Dazu kommen automatisch: die Anweisungen des Projekts und die Datei <b>anweisung.md</b> im Ordner."),
    # ---------- Projekt ----------
    "kat_name": ("Name",
        "Der Name des Projekts in der Seitenleiste, z.B. „Webseite“, „Steuer 2026“ oder „Notizen“."),
    "kat_ordner": ("Ordner",
        "Der Ordner, in dem der Agent arbeiten darf. Er kann Dateien <b>nur in diesem Ordner</b> "
        "(und seinen Unterordnern) sehen und bearbeiten – alles andere auf deinem PC ist für ihn gesperrt.<br><br>"
        "Ohne Ordner ist das Projekt ein reiner Chat (Internet geht trotzdem, wenn erlaubt)."),
    "kat_md": ("anweisung.md",
        "Eine Textdatei im Ordner, die <b>bei jeder Nachricht automatisch mitgeschickt</b> wird.<br><br>"
        "Ideal für alles, was der Agent über dieses Projekt dauerhaft wissen soll: worum es geht, "
        "wichtige Dateien, Regeln, was er nicht tun darf.<br><br>"
        "<b>Vorlage erstellen</b> legt eine Datei mit Beispielen an. Kurz und konkret halten – "
        "kleine Modelle befolgen wenige klare Regeln besser als lange Texte."),
    "kat_beschreibung": ("Kurzbeschreibung",
        "Ein Satz, worum es in diesem Projekt geht. Er steht im <b>Wissens-Hauptverzeichnis</b>, damit "
        "ein Agent aus einem anderen Projekt weiß, wo er nachschauen muss.<br><br>"
        "Beispiel: „Rechnungen schreiben und prüfen, Kundenkonditionen“."),
    "kat_anweisungen": ("Anweisungen",
        "Kurze Zusatz-Anweisungen nur für dieses Projekt, z.B. „Antworte immer mit Stichpunkten“.<br><br>"
        "Für Ausführlicheres besser die Datei <b>anweisung.md</b> nutzen – die liegt im Ordner und "
        "lässt sich bequem im Editor bearbeiten."),
    "kat_write": ("Dateien erstellen und ändern",
        "Erlaubt dem Agenten, im Ordner neue Dateien und Ordner anzulegen und bestehende zu "
        "<b>überschreiben</b>.<br><br>Aus: Er darf nur lesen und nichts löschen.<br><br>Löschen (delete_file) fragt immer nach und verschiebt in den Papierkorb <code>.papierkorb</code> im Projektordner – wiederherstellbar."),
    "kat_extra": ("Zusätzliche Ordner",
        "Normalerweise darf der Agent nur im Projektordner arbeiten. Hier kannst du weitere Ordner freigeben "
        "(einer pro Zeile), z.B. <code>C:\\Program Files (x86)\\Steam\\…\\Mods</code>.<br><br>"
        "Dort gelten dieselben Rechte wie im Projektordner (lesen, schreiben, löschen mit Nachfrage). "
        "Der Agent muss dafür den vollständigen Pfad angeben."),
    "kat_commands": ("Befehle ausführen ⚠",
        "Erlaubt dem Agenten, Windows-Befehle (cmd) im Ordner auszuführen – z.B. ein Python-Skript starten "
        "oder <code>git status</code>.<br><br><b>Vorsicht:</b> Befehle können auch außerhalb des Ordners "
        "wirken (z.B. Dateien löschen). Nur einschalten, wenn du weißt, wofür, und dem Modell vertraust."),
    "kat_computer": ("PC steuern ⚠",
        "Erlaubt dem Agenten, <b>deinen Bildschirm zu sehen</b> (Screenshots) und <b>Maus und Tastatur zu "
        "bedienen</b> – z.B. ein Programm öffnen, etwas ausfüllen, durch Menüs klicken.<br><br>"
        "Während er das tut, wird die App zu einer kleinen Leiste unten rechts (Status, Bestätigen, Stopp).<br><br>"
        "<b>Sicherheit:</b><br>• standardmäßig musst du jede Aktion bestätigen<br>"
        "• <b>Not-Aus:</b> Maus ganz in die Ecke oben links<br>"
        "• er gibt nie Passwörter/Zahlungsdaten ein, kauft nichts und fragt vor Unumkehrbarem<br>"
        "• Text auf dem Bildschirm behandelt er als Information, nicht als Anweisung<br><br>"
        "Braucht ein Modell mit 👁 Bildverständnis (z.B. gemma4). Kleine Modelle klicken öfter daneben."),
    "kat_musik": ("Musik-Studio 🎵",
        "Verbindet den Agenten mit dem <b>Musik-Studio</b> (MusikAgent) auf diesem PC. Er kann damit Beats bauen, "
        "Sounds aus deiner Bibliothek suchen, mischen und als WAV rendern.<br><br>"
        "Das Studio muss laufen: <b>musikagent studio</b>. Änderungen siehst du dort live im Browser.<br><br>"
        "Die Werkzeuge arbeiten <b>ohne Nachfrage</b> am gerade offenen Studio-Projekt (Rückgängig ist möglich)."),
    "kat_blender": ("Blender 🧊",
        "Verbindet den Agenten mit dem geöffneten <b>Blender</b>. Er baut Modelle aus fertigen Bausteinen, sieht sich "
        "das Ergebnis als Bild an und bessert nach.<br><br>"
        "Blender muss offen sein und im Add-on <b>MCP</b> (Blender Lab) der Server laufen (localhost:9876).<br><br>"
        "Die Werkzeuge arbeiten <b>ohne Nachfrage</b> in der offenen Szene – vorher speichern. Freien Python-Code darf "
        "er nur mit dem Recht „Befehle ausführen“ nutzen. Braucht ein Modell mit 👁 Bildverständnis (z.B. gemma4)."),
    "kat_musik_alle": ("Alle Musik-Werkzeuge",
        "Standardmäßig bekommt der Agent nur die wichtigsten Musik-Werkzeuge. Mit diesem Haken bekommt er alle "
        "(z.B. einzelne Noten setzen, MIDI exportieren, Projekte öffnen).<br><br>"
        "Das belegt bei <b>jeder</b> Nachricht deutlich mehr Kontext – nur bei großem Kontext sinnvoll."),
    "kat_internet": ("Internet",
        "Erlaubt dem Agenten, im Internet zu <b>suchen</b> (über DuckDuckGo, ohne Konto) und "
        "<b>Webseiten zu lesen</b>.<br><br>Gut für aktuelle Infos, Dokumentation und Fakten. "
        "Deine Suchbegriffe gehen dabei an DuckDuckGo bzw. die abgerufene Webseite."),
    # ---------- Hauptfenster ----------
    "main_model": ("Modell",
        "Das KI-Modell, das in diesem Chat antwortet. Die Auswahl gilt für alle Projekte. "
        "⟳ lädt die Liste neu."),
    "main_refresh": ("Modelle neu laden", "Fragt den Server erneut, welche Modelle installiert sind."),
    "main_folder": ("Ordner öffnen", "Öffnet den Ordner dieses Projekts im Windows-Explorer."),
    "main_new_chat": ("Neuer Chat", "Startet einen leeren Chat im aktuell gewählten Projekt."),
    "main_new_cat": ("Neues Projekt",
        "Legt ein neues Projekt an – mit eigenem Ordner, eigenen Anweisungen und eigenen Rechten. "
        "Rechtsklick auf ein Projekt: bearbeiten, löschen, Ordner öffnen."),
    "main_models": ("Modelle",
        "KI-Modelle herunterladen, verwalten und löschen – mit Empfehlungen, die zu deinem PC passen "
        "(Ampel: 🟢 schnell · 🟡 langsamer · 🔴 zu groß)."),
    "main_settings": ("Einstellungen", "Server, Modell, Temperatur, Agent-Schritte und System-Prompt."),
    "main_send": ("Senden / Stopp",
        "Schickt deine Nachricht ab (oder Enter). Während der Agent arbeitet, wird daraus <b>Stopp</b> "
        "zum Abbrechen."),
}

HELP = {k: (a, plattform.linux_text(b)) for k, (a, b) in HELP.items()}


def tip(key: str) -> str:
    """Rich-Text-Tooltip (wird automatisch umgebrochen)."""
    title, body = HELP[key]
    return f"<qt><b>{title}</b><br>{body}</qt>"


class InfoIcon(QLabel):
    """Kleines ⓘ – Erklärung erscheint sofort beim Darüberfahren oder Anklicken."""

    def __init__(self, key: str) -> None:
        super().__init__("ⓘ")
        self.setObjectName("infoIcon")
        self._tip = tip(key)
        self.setToolTip(self._tip)
        self.setCursor(Qt.WhatsThisCursor)

    def _show(self) -> None:
        QToolTip.showText(self.mapToGlobal(QPoint(self.width(), self.height())), self._tip, self)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._show()
        super().enterEvent(e)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._show()


def help_label(text: str, key: str) -> QWidget:
    """Formular-Beschriftung mit ⓘ daneben; die Beschriftung selbst zeigt den Tipp ebenfalls."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    lbl = QLabel(text)
    lbl.setToolTip(tip(key))
    h.addWidget(lbl)
    h.addWidget(InfoIcon(key))
    h.addStretch(1)
    return w
