---
name: musik-produzieren
beschreibung: Wenn Musik, ein Beat, Drums, Akkorde, Vocals, ein Loop oder ein Mix gebaut werden soll (Werkzeuge musik__*)
aktiv: ja
---

# Musik produzieren mit dem Musik-Studio

Voraussetzung: Das Studio läuft (`musikagent studio`) und die Kategorie hat „Musik-Studio (MCP)“ aktiviert.
Alle Werkzeuge beginnen mit `musik__`. Der Nutzer sieht jede Änderung live im Browser (http://127.0.0.1:8765).

## Schnellster Weg
1. `musik__beat_create` mit `style` (trap, boom_bap, lofi, house, techno, drum_and_bass, reggaeton). Baut Drums mit
   Sounds aus der Bibliothek, **echten Instrument-Loops** (Akkorde, Bass, Melodie aus einem Construction-Kit
   deiner Packs), einem passenden **Vocal in den Hooks**, Song-Struktur, Übergängen, Humanizing und Mix.
   Render mastert automatisch auf -11 LUFS (`loudness_lufs=-14` für Streaming).
   - `key` und `bpm` nur angeben, wenn der Nutzer sie verlangt. Ohne sie richtet sich der Beat nach dem besten
     Vocal, dann passt es ohne Verbiegen.
   - Wunsch zur Stimme (z. B. „weibliche Vocals“) → `vocal_query="female"` (auch "male", "acapella", "chop", Packname).
   - Ausdrücklich ohne Gesang / Instrumental → `vocals=false`.
2. `musik__render` und die Analyse lesen: `loudness_lufs`, `track_level_dbfs`, `hints`.
3. Hinweise umsetzen (siehe unten), erneut rendern, dem Nutzer WAV- und MP3-Pfad nennen.

## Gezielt verändern
- Anderes Drum-Kit: `musik__kit_from_library` mit `track_id="drums"` und anderem `seed`.
- Andere Akkorde: `musik__chords_add` (z. B. progression "i iv VI v").
- Neue Melodie: `musik__melody_generate` mit anderem `seed`.
- Vocals dazu oder ein anderes Vocal: `musik__vocal_add` (sucht selbst nach Tempo und Tonart, kein library_search
  nötig), anderes mit neuem `seed`, Stimme eingrenzen mit `query`. Das alte Vocal vorher mit `musik__track_remove`
  entfernen, falls es ersetzt werden soll. Danach in `musik__song_structure` die Vocal-Spur in die Hooks nehmen.
  Meldet es „Kein Vocal passt“, stehen die vorhandenen Tempi und Tonarten in der Meldung: `musik__project_set`
  auf eines davon setzen und `musik__vocal_add` erneut aufrufen.
- Loop dazu: `musik__library_search` mit `loops=true`, `bpm` und `key` des Projekts, dann `musik__loop_add` mit `sample="lib:<id>"`.
- Klingt zu starr: `musik__humanize` (amount 0.5–0.8), besonders nach eigenen Noten oder Patterns.
- Nur Synths gewünscht: `musik__beat_create` mit `instruments="synth"`.
- Lautstärke: `musik__track_mix` (volume_db), Grundbalance `musik__mix_auto`.
- Pumpen auf die Kick: `musik__effect_add` mit `type="sidechain"`, `params={"source":"drums","source_pitch":36}`.
- Fehler gemacht: `musik__undo`.

## Regeln
- Erst `musik__project_summary` lesen, wenn unklar ist, welche Spuren es gibt (Spur-ids!).
- Fehlermeldungen nennen die erlaubten Werte: lesen und den Aufruf korrigieren, nicht raten.
- Am Ende immer rendern (erzeugt WAV 24 Bit und MP3 320 kbps) und dem Nutzer die Zeile `info` aus dem Ergebnis
  (Tempo, Tonart, Name des Vocals) sowie den WAV- und den MP3-Pfad wörtlich nennen.
