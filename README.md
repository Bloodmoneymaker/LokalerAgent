# Lokaler Agent

Desktop-App für Windows und Arch Linux (Python + PySide6), mit der du einen Agenten mit einem **lokalen Modell** nutzt.
Aufgebaut wie die Claude-App: links **Kategorien** mit eigenen Chats, jeder Kategorie wird ein **Ordner** zugewiesen,
in dem der Agent arbeiten darf.

## Installieren

Fertige Setups gibt es unter [Releases](https://github.com/Bloodmoneymaker/LokalerAgent/releases/latest).

**Windows 10/11:** `LokalerAgent-Setup.exe` herunterladen und starten, ohne Administratorrechte.
Die Datei ist nicht signiert, SmartScreen warnt deshalb: „Weitere Informationen“ → „Trotzdem ausführen“.

**Arch Linux:** im Terminal, ohne sudo:

```bash
curl -LO https://github.com/Bloodmoneymaker/LokalerAgent/releases/latest/download/LokalerAgent-Setup-Arch.sh
bash LokalerAgent-Setup-Arch.sh
```

Zusätzlich nötig ist [Ollama](https://ollama.com) mit einem Modell, z.B. `ollama pull gemma4:12b`.

**3D-Funktionen:** In der App links auf **„🧊 3D einrichten“** klicken. Die Seite prüft laufend, was fehlt, und führt Schritt für Schritt durch
Blender (ab 5.1), das Add-on „MCP“ von Blender Lab, ComfyUI und die TRELLIS-2-Modelle. Blender, Add-on und ComfyUI installierst du über deren
Seiten (die App öffnet sie und prüft das Ergebnis), die Modelle (ca. 9 GB, von Hugging Face) lädt die App selbst mit Fortschritt und kann
abgebrochene Downloads fortsetzen. Nötig sind eine NVIDIA-Grafikkarte mit etwa 12 GB Speicher und rund 15 GB freier Platz.
Lizenz: MIT.

## Aus dem Quellcode starten

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Dann:

```powershell
.\.venv\Scripts\python.exe main.py
```

Voraussetzung: Ein lokaler Modell-Server mit OpenAI-kompatibler API, z.B.
- **Ollama** → `http://localhost:11434/v1` (Standard)
- **LM Studio** → `http://localhost:1234/v1`
- **llama.cpp-Server** → `http://localhost:8080/v1`

Für Werkzeuge (Dateien lesen/schreiben) braucht das Modell Tool-Unterstützung (z.B. gemma4, qwen3, llama3.1).

## Funktionen

- Kategorien mit Ordner, eigenen Anweisungen und Rechten (lesen / schreiben / Befehle)
- Mehrere Chats pro Kategorie, automatisch gespeichert
- Agent-Werkzeuge: `list_dir`, `read_file`, `search_files`, `write_file`, `make_dir`, optional `run_command`
- Internet (pro Kategorie abschaltbar): `web_search` (DuckDuckGo, ohne API-Key) und `fetch_url`
- **Modelle-Seite**: installierte Modelle (verwenden/löschen), Katalog mit Hardware-Ampel,
  Download per Name mit Fortschritt, Speicherort ändern (inkl. Verschieben vorhandener Modelle)
- **Systemleiste oben**: CPU, RAM, GPU, VRAM live (GPU-Auslastung nur bei NVIDIA) + geladenes Modell
- **Start-Check**: Ollama läuft nicht → wird automatisch gestartet; nicht installiert → Angebot,
  den Installer herunterzuladen und zu starten
- **Feste Grundregeln**: nicht raten, erst nachlesen, bei echten Unklarheiten per `ask_user` nachfragen
  (Rückfrage-Karte mit Antwort-Knöpfen im Chat)
- **Nachdenken** (bei Modellen mit 🧠) als aufklappbarer Block „💭 Nachgedacht“
- **Kontext-Panel** rechts (📊 Kontext): Aufschlüsselung, gelesene Inhalte, Erklärungen
- **Kontextgröße automatisch** passend zur Grafikkarte, gezieltes Ausblenden statt stillem Abschneiden
- **Wissen (Langzeitgedächtnis)** als .md mit zweistufigem Wegweiser:
  `%APPDATA%\LokalerAgent\wissen\INDEX.md` (Hauptverzeichnis: allgemein + alle Kategorien) →
  `<Ordner>\wissen\INDEX.md` („Wenn du X suchst → Kategorie/datei.md“) → Themen-Dateien.
  Nur die Wegweiser sind immer im Kontext, Dateien werden gezielt gelesen (`wissen_suchen`, `wissen_lesen`).
  Speichern/Löschen mit Bestätigung, Übergabe „📝 Wissen aus diesem Chat sichern“,
  Selbstpflege (Wegweiser automatisch, Prüfung auf groß/doppelt/veraltet/ungenutzt, „🧹 Aufräumen“)
- **Skills** (✨ in der Seitenleiste): wiederverwendbare Arbeitsanleitungen als .md in
  `skills\` im Programmordner. Im Kontext steht nur die Liste; der Agent lädt passende Skills selbst
  (`skill_laden`), mit `/name` am Anfang einer Nachricht erzwingst du einen. Neue Skills per Seite oder
  „Mach daraus einen Skill“. 5 Start-Skills: zusammenfassen, email-schreiben, recherche, code-pruefen, skill-erstellen
  Import/Export: einzelne .md oder .zip (je Skill ein Ordner mit SKILL.md, kompatibel mit Claude-Skills)
- **PC-Steuerung** (pro Kategorie, standardmäßig aus): Agent sieht den Hauptmonitor (Screenshots) und bedient
  Maus/Tastatur. Bevorzugt über Windows UI Automation: `pc_elemente` listet Knöpfe/Felder des vorderen Fensters,
  `pc_element_klick` / `pc_element_tippen` bedienen sie exakt; Koordinaten (`pc_klick`, `pc_tippen`) nur als
  Ausweichweg. Nach jeder Aktion automatisch ein Screenshot, eine Aktion pro Schritt, Schleifenschutz. Während der Steuerung
  wird die App zu einer Steuerleiste (Status, Bestätigen, Stopp; für Screenshots unsichtbar). Jede Aktion wird
  standardmäßig bestätigt, Not-Aus: Maus in die Ecke oben links. Skill `pc-steuerung`.
- **Musik-Studio** (pro Kategorie, standardmäßig aus): bindet die Werkzeuge von `musikagent studio` über MCP ein
  (`musik__beat_create`, `musik__render` …). Das Studio muss laufen (http://127.0.0.1:8765). Standard ist eine
  Kernauswahl, „alle Musik-Werkzeuge“ kostet mehr Kontext. Skill `musik-produzieren`.
- **Bilder im Chat**: ins Fenster ziehen, mit Strg+V einfügen oder über 🖼 auswählen (bis 4 je Nachricht). Sie werden verkleinert in
  `%APPDATA%\LokalerAgent\bilder` abgelegt; das zuletzt geschickte Bild sieht das Modell den ganzen Chat über. Nötig: Modell mit 👁.
- **Blender** (pro Kategorie, standardmäßig aus): Der Agent baut 3D-Modelle im geöffneten Blender (`blender__figur_bauen`,
  `blender__kreatur_bauen`, `blender__modell_bauen`, `blender__aendern` …), sieht sich ein Vorschaubild an und bessert nach.
  Qualität: `hoch` (Standard, glatt mit runden Kanten), `mittel`, `lowpoly`. Figuren und Kreaturen bekommen auf Wunsch ein
  Skelett (`blender__skelett_bauen`) und Animationen (`blender__animieren`: atmen, laufen, rennen, winken, springen, angreifen,
  bruellen, tanzen, fliegen); im `.glb` sind alle Bewegungen des Modells enthalten.
  Bild → 3D: `blender__bild_zu_3d` wandelt das angehängte Bild mit TRELLIS 2 um (`lokaler_agent/bild3d.py`). Dafür startet die App die vorhandene
  Comfy-Desktop-Installation unsichtbar als eigenen Dienst (Port 8199) und entlädt so lange das Sprachmodell. GLB-Dateien: `%APPDATA%\LokalerAgent\bild3d_modelle`.
  Automatische Kontrollen: Kommt nur eine bemalte Platte heraus, rechnet die App bis zu zweimal neu (mit aufgehelltem Bild); eine erfundene
  Bodenscheibe wird abgeschnitten; das Modell wird nach vorne gedreht; zu dunkle oder blasse Farben werden an das Bild angeglichen.
  Eigene Vorlagen: Der Agent kann ein gebautes Modell mit `blender__vorlage_speichern` festhalten (Bauplan als JSON samt Bild in
  `%APPDATA%\LokalerAgent\blender_vorlagen`) und mit `blender__vorlage_bauen` in anderen Farben und Größen neu bauen.
  Skill `blender-vorlage-erstellen`.
  Nötig: Blender offen, Add-on „MCP“ (Blender Lab) mit laufendem Server auf localhost:9876. Export als .blend/.glb/.fbx/.stl/.png
  in den Projektordner. Die Logik läuft in Blender (`assets/blender_kit.py`), die Anbindung steht in `lokaler_agent/blender.py`.
  Kontext automatisch höchstens 24K, weil Blender selbst Grafikspeicher braucht. Skill `blender-modellieren`.
- `anweisung.md` im Kategorie-Ordner wird automatisch in jeden Chat eingebunden
  (Vorlage per Knopf im Kategorie-Dialog, Beispiel: `beispiel-anweisung.md`)
- Alle Dateizugriffe sind auf den Kategorie-Ordner beschränkt
- Streaming-Antworten, Stopp-Knopf, Modellauswahl oben rechts
- Rechtsklick in der Seitenleiste: bearbeiten, umbenennen, löschen, Ordner öffnen

**Speicherorte:**
- `skills\` im Programmordner – Skills (die Start-Skills gehören zum Programm)
- `%APPDATA%\LokalerAgent` – Einstellungen, Kategorien, Chats, allgemeines Wissen
- `<Kategorie-Ordner>\wissen\` – Wissen der jeweiligen Kategorie
- Ollama und Modelle sind ausgelagert (systemweit installiertes Ollama, eigener Modellordner)

## Struktur

```
main.py                      Startpunkt
lokaler_agent/
  storage.py                 Einstellungen, Kategorien, Chats (JSON)
  llm.py                     OpenAI-kompatibler Streaming-Client
  tools.py                   Agent-Werkzeuge (Ordner-Sandbox)
  agent.py                   Agent-Schleife (QThread)
  ui/main_window.py          Hauptfenster
  ui/chat_view.py            Chat-Darstellung
  ui/dialogs.py              Kategorie- & Einstellungsdialog
  ui/style.py                Dunkles Theme
```

## Setup für Windows und Arch Linux

```powershell
.\build.ps1                                              # zuerst die Windows-Version bauen
.\.venv\Scripts\python.exe setup\setup_bauen.py          # dann beide Installer nach setup\fertig\
```

- `LokalerAgent-Setup.exe` – Windows 10/11 (64 Bit), ohne Administratorrechte, mit Deinstallation in den Windows-Einstellungen.
- `LokalerAgent-Setup-Arch.sh` – Arch Linux: `bash LokalerAgent-Setup-Arch.sh` (ohne sudo), entfernen mit `--entfernen`.
  Programm: `~/.local/lib/lokaler-agent`, Daten: `~/.local/share/LokalerAgent`.
- Erneut ausführen = aktualisieren. Eigene und geänderte Skills, Chats und Einstellungen bleiben.
- Nicht enthalten: Ollama und Modelle, Blender mit Add-on „MCP“, ComfyUI mit TRELLIS 2, Musik-Studio.
- Unter Linux anders: keine Elementliste bei der PC-Steuerung (nur Screenshot + Koordinaten, zuverlässig nur unter X11);
  ComfyUI wird in `~/ComfyUI` mit eigenem `.venv` erwartet (sonst `COMFYUI_DIR` setzen).

## Programm bauen und installieren

```powershell
.\build.ps1                # baut dist\LokalerAgent\LokalerAgent.exe (ca. 490 MB Ordner)
.\build.ps1 -Installieren  # baut + installiert nach %LOCALAPPDATA%\Programs\LokalerAgent,
                           # Verknüpfungen im Startmenü und auf dem Desktop
```

- Einstellungen, Chats und Wissen bleiben in `%APPDATA%\LokalerAgent` – das Programm übernimmt sie.
- Beim Aktualisieren werden nur die Programmdateien ersetzt; eigene/geänderte Skills bleiben erhalten.
- Ollama muss weiterhin separat installiert sein.
- Prüfen, ob alles drin ist: `LokalerAgent.exe --selbsttest ergebnis.txt` (Exit-Code 0 = alles OK).
