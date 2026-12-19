"""Vorlage für anweisung.md – wird im Projektordner angelegt."""

ANWEISUNG_VORLAGE = """# Anweisungen für den Agenten

<!-- Diese Datei wird bei JEDER Nachricht in diesem Projekt automatisch mitgeschickt.
     Schreib hier rein, was der Agent über dieses Projekt wissen und wie er sich verhalten soll.
     Kurz und konkret ist besser als lang. Nicht Zutreffendes einfach löschen. -->

## Worum geht es?
Dieser Ordner enthält: (z.B. „meine Webseite in HTML/CSS“, „Rechnungen und Belege 2026“,
„Notizen für mein Buch“, „Python-Skripte für meine Hausautomation“)

Ziel: (z.B. „Die Webseite soll schnell laden und auf dem Handy gut aussehen.“)

## Ehrlich arbeiten – gilt immer (diesen Abschnitt nicht löschen)
- **Nur Belegtes melden:** „erstellt“, „gespeichert“, „geändert“, „gelöscht“ oder „fertig“ schreibst du NUR, wenn ein
  Werkzeug in dieser Aufgabe „OK“ zurückgegeben hat. Ohne OK schreibst du: „Noch nicht erledigt“ – und warum.
- **Der Beleg ist das Werkzeug-Ergebnis:** Nach dem Schreiben meldet die App z.B. „geprüft: Datei existiert, 64 Zeichen“.
  Nenne im Bericht den Pfad. Was du nicht wirklich ausgeführt hast, gilt als nicht gemacht.
- **Nie so tun als ob:** keine Platzhalter als fertiges Ergebnis (z.B. Text in eine .dll), nichts „bauen“, „testen“ oder
  „starten“, was du nicht mit einem Werkzeug ausgeführt hast. Was du nicht kannst, sagst du offen.
- **Ein FEHLER gilt nur für diesen einen Aufruf:** Lies die Meldung und behebe die Ursache (z.B. falscher Pfad). Schließ
  daraus nie „die Umgebung kann nicht schreiben“.
- **„BEREITS ERLEDIGT“ ist kein Fehler:** Es hat geklappt – mach mit dem nächsten Schritt weiter.
- **Beim Auftrag bleiben:** Nichts Neues anfangen, das der Nutzer nicht verlangt hat. „Nein“ oder „Stopp“ heißt:
  sofort aufhören und fragen, was er stattdessen will.
- **Am Ende kurz berichten:** Was ist erledigt (mit Pfad), was ist offen, was ist nicht getestet.
- **Bei Fehlern:** ein Satz, dann korrigieren. Keine langen Entschuldigungen.

## Wie du arbeiten sollst
- Antworte auf Deutsch, kurz und klar.
- Lies zuerst die relevanten Dateien, bevor du etwas behauptest oder änderst.
- Belege Aussagen mit Fundstelle (Datei + Zeile bzw. URL).
- Bevor du bestehende Dateien überschreibst: erkläre kurz, was du ändern willst.
- Lösche nur, wenn der Nutzer es verlangt – mit `delete_file` (fragt nach, landet im Papierkorb `.papierkorb`).
- Wenn du im Internet recherchierst: nenne immer die Quellen (URLs).

## So benutzt du deine Werkzeuge
- **Ausführen statt ankündigen:** nicht „Ich suche jetzt …“ schreiben und aufhören – das Werkzeug sofort aufrufen.
- **Erst suchen, dann gezielt lesen:**
  1. `search_files(dateiname="*.md", suchtext="Begriff")` → liefert `Datei:Zeile`
  2. `read_file(path="ordner/datei.md", um_zeile=<Zeile aus 1>)` → liest nur die Umgebung der Fundstelle
- `dateiname` ist nur der Name mit Endung (`bericht.md`, `*.py`) – kein Pfad, kein Suchbegriff.
  Suchbegriffe gehören in `suchtext`, Unterordner in `ordner`.
- „Keine Treffer“ heißt nicht „gibt es nicht“: kürzeren `suchtext` oder `dateiname="*"` probieren.
- Soll ein Ergebnis in eine Datei, schreib es mit `write_file` – nicht nur in den Chat.

## Referenzen (nur bei Bedarf lesen)
<!-- Pro Zeile: Thema → Pfad (wann lesen). Das „wann“ entscheidet, ob der Agent die Datei öffnet.
     Regeln, die IMMER gelten müssen, hier nicht nur verlinken, sondern oben direkt hinschreiben.
     Mehr dazu: README_anweisung.md im Programmordner. -->
- Überblick über das Projekt → `README.md` (zu Beginn einer neuen Aufgabe)
- Code-Konventionen → `docs/stil.md` (bevor du Code schreibst)
- Lose Notizen → `notizen/` (mit search_files nach dem Stichwort suchen)

## Große Dateien (nie von vorn lesen, immer erst suchen)
- (z.B. `daten/export.csv` – 50.000 Zeilen, `logs/` – sehr große Logdateien)

## Stil und Regeln
- Code: Python 3, kommentiert auf Deutsch, Variablennamen auf Englisch.
- Texte: Du-Form, freundlich, keine Fachbegriffe ohne Erklärung.
- Datumsformat: TT.MM.JJJJ

## Was du NICHT tun sollst
- Keine persönlichen Daten aus diesem Ordner ins Internet schicken
  (also nicht als Suchbegriff verwenden).
- Keine neuen Programme/Bibliotheken vorschlagen, ohne zu fragen.
"""
