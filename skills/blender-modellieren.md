---
name: blender-modellieren
beschreibung: Wenn in Blender ein 3D-Modell, Monster, Tier, Insekt, Alien, Möbel, Haus, Fahrzeug oder eine Szene gebaut, geändert, animiert (Bones, Skelett) oder exportiert werden soll (Werkzeuge blender__*)
aktiv: ja
---

# Modellieren in Blender

Voraussetzung: Blender ist offen, im MCP-Add-on läuft der Server, und das Projekt hat „🧊 Blender“ aktiviert.
Keine Skriptdateien schreiben und nichts installieren – die Werkzeuge `blender__*` reichen.

## Bild des Nutzers → zuerst `blender__bild_zu_3d`
- Gibt es das Werkzeug `blender__bild_zu_3d` und hat der Nutzer ein Bild angehängt: `{"name":"Kaefer","hoehe":3}`. TRELLIS 2 macht daraus in
  2–5 Minuten ein detailliertes Modell mit Texturen. Danach NICHT nachbauen, sondern melden.
- Das gilt für ALLES auf dem Bild, auch Monster, Käfer, Figuren, Soldaten, Mechs und Fahrzeuge: nicht `kaefer_bauen` oder `kreatur_bauen` nehmen.
- Das Ergebnis ist ein einziges Netz: keine Einzelteile, kein Skelett. Bewegung nur mit drehen, schweben, huepfen, wippen, pulsieren.
- Soll es laufen oder angreifen: ein Werkzeug mit Skelett nehmen (`kaefer_bauen`, `kreatur_bauen`, `figur_bauen`, `mech_bauen`).
- Meldet das Werkzeug einen Fehler (z.B. zu wenig Grafikspeicher): dem Nutzer sagen und mit den anderen Werkzeugen bauen.

## Ablauf
1. **Planen** (kurz, 3–8 Stichpunkte): Welche Teile hat das Ding? Wie groß ist es in Metern? Welche 3–5 Farben?
2. **Bauen**: alle Teile in EINEM Aufruf. Monster → `blender__kreatur_bauen`,
   Roboter oder Mech → `blender__mech_bauen`, gepanzerte oder vielbeinige Kreatur → `blender__kaefer_bauen`, Tier, Vogel, Mensch → `blender__figur_bauen`, Auto, Traktor, LKW → `blender__fahrzeug_bauen`, alles andere → `blender__skizze_bauen`.
3. **Ansehen**: Das Bild kommt automatisch. Prüfe: Erkennt man es sofort? Stimmen Proportionen und Farben? Schwebt etwas?
4. **Verbessern** (1–3 Runden): Teile ergänzen (`ergaenzen=true`) oder mit `blender__aendern` anpassen.
5. **Fertig melden**: Name des Modells, was es hat, und dass der Nutzer in Blender mit Strg+S speichern soll.

## Qualität
- Ohne Angabe entsteht **hohe Qualität**: glatte Flächen, runde Kanten, weiche Farbverläufe. Nichts angeben.
- Sagt der Nutzer „Low-Poly“ oder „eckig“: `qualitaet: "lowpoly"`. Für Spiele mit vielen Figuren: `qualitaet: "mittel"`.
- Farbe `holz` und `stein` bekommt automatisch eine Maserung.

## Skelett und Animation
- Tiere, Vögel, Menschen (`figur_bauen`) und Monster (`kreatur_bauen`) haben einen fertigen Knochenplan.
- „Mit Bones“ / „mit Skelett“ → `blender__skelett_bauen` mit dem Modellnamen.
- „Soll laufen / winken / angreifen“ → `blender__animieren` mit `art`: atmen, laufen, rennen, winken, springen, angreifen, bruellen,
  tanzen, fliegen, schiessen. Das Skelett entsteht dabei von selbst. Für mehrere Animationen mehrmals aufrufen, dann als `.glb` speichern: alle sind drin.
- Fahrzeugräder: `name: "Traktor/reifen_vorn"` und `name: "Traktor/reifen_hinten"`, jeweils `art: "drehen"`.
- Propeller, Mühlenflügel: `blender__animieren` mit `name: "Windmuehle/fluegel"` und `art: "drehen"`.
- Extras VOR dem Animieren ergänzen. Sie bewegen sich dann mit.
- Nach dem Animieren zeigt das Bild vier Momente. Sitzt alles noch am Körper?

## Alles ohne fertiges Werkzeug: `blender__skizze_bauen`
Denk in einer 2D-Zeichnung von vorne statt in 3D, 1000 breit und 1000 hoch, oben = 0, Boden = 1000.
- **Mit Bild des Nutzers**: je Teil `box_2d` = [oben, links, unten, rechts], aus dem Bild abgelesen. Ungefähr genügt, die App rastet auf die Farbflächen ein.
- **Ohne Bild**: je Teil `oben`, `unten`, `links`, `rechts`. Prüfe vor dem Aufruf: Was steht auf was? Das Untere braucht größere Zahlen bei oben/unten.
  Pflanze im Topf: Topf unten (oben 700, unten 1000), Pflanze darüber (oben 150, unten 720), beide um 500 herum zentriert.
- Teile, die sich berühren sollen, überlappen um 10–20. Was auf einem größeren Teil liegt (Auge, Knopf, Tür), sitzt automatisch davor.
```
{"name":"Schneemann","teile":[
 {"name":"bauch","form":"kugel","farbe":"#f4f6fa","oben":560,"unten":1000,"links":280,"rechts":720},
 {"name":"brust","form":"kugel","farbe":"#f4f6fa","oben":320,"unten":620,"links":340,"rechts":660},
 {"name":"kopf","form":"kugel","farbe":"#f4f6fa","oben":150,"unten":370,"links":390,"rechts":610},
 {"name":"auge_links","form":"kugel","farbe":"#111111","oben":220,"unten":250,"links":445,"rechts":475},
 {"name":"auge_rechts","form":"kugel","farbe":"#111111","oben":220,"unten":250,"links":525,"rechts":555},
 {"name":"arm_links","form":"rohr","farbe":"#5a3a1e","punkte":[[430,350],[380,230],[300,170]],"dicke":18}]}
```

## Stil: badass ist Standard
- Dunkle, gebrochene Farben statt Bonbonfarben: Stahl `#2b2f2a`, Blutrot `#5a1010`, Nachtblau `#1a2233`, Knochen, Asche. Dazu EIN glühender Akzent
  (`#ff5a14` Lava, `#39ff6a` Gift, `#37c8ff` Plasma) für Augen, Risse, Klingen.
- Wuchtige Silhouette: breite Schultern, Dornen, große Krallen, Waffen. Oberfläche `panzerstahl` für Rüstung und Maschinen.
- Niedlich oder bunt nur auf Wunsch (`niedlich: true`) oder wenn das Bild des Nutzers so aussieht.
- Kampfmech: `{"name":"Titan","farbe":"#3a4030","akzentfarbe":"#7a1812","leuchtfarbe":"#ff5a14","waffe_links":"minigun","waffe_rechts":"klinge","schulterwaffe":"raketen","bauart":"schwer"}`
- Kriegstroll: `{"name":"Kriegstroll","farbe":"#3c4a34","haltung":"zweibeinig","augen":2,"augenfarbe":"#ff5a14","ruestung":"#3a3d42","ruecken":"stacheln","arme":1.3}`
- Lavadämon: `{"name":"Lavadaemon","farbe":"#241614","bauchfarbe":"#3a1a12","glut":"#ff5a14","augenfarbe":"#ffb020","stachelfarbe":"#1a1210","ruecken":"stacheln"}`
- Danach passt fast immer eine Bewegung: `bruellen`, `angreifen` oder beim Mech `schiessen`.

## Maße für `blender__modell_bauen` (nur Ergänzungen und Räumliches)
- `position` ist die **MITTE** des Teils, `groesse` die **volle** Breite, Tiefe, Höhe.
- Ein Teil der Höhe h, das auf dem Boden steht, hat z = h/2. Tischbein 0.72 hoch → z = 0.36.
- Ein Teil der Höhe b auf einem Teil, das bei z = T endet, hat z = T + b/2.
- Einfacher als Rechnen: `an` + `seite`. `"an":"turm","seite":"oben"` setzt ein Teil bündig auf den Turm, `"seite":"vorne"` an die
  Vorderwand. Ohne `position` sitzt es mittig; mit `position` bestimmst du die anderen Achsen (z.B. die Höhe eines Fensters).
- Teile sollen sich 1–3 cm **überlappen**, dann gibt es keine Lücken.
- Vorne ist **-y** (Gesichter, Türen schauen nach -y), rechts ist +x, oben ist +z.
- Linke und rechte Seite nie doppelt schreiben: ein Teil mit x > 0 und `spiegeln: "x"`.
- Blütenblätter, Säulen im Kreis: ein Teil mit x > 0 und `kreis: 8`. Stehende Räder und Mühlenflügel: zusätzlich
  `kreis_achse: "y"` und `kreis_mitte` = Nabe. Das Teil selbst liegt dann ÜBER der Nabe (z = Nabe + halbe Länge).
- Räder am Fahrzeug: `zylinder` mit `drehung: [0,90,0]` und `groesse: [Durchmesser, Durchmesser, Breite]`, `spiegeln: "x"`.

## Was macht ein Modell gut?
- 10–30 Teile statt 3. Kleine Details: Griffe, Fensterrahmen, Dachüberstand, Augenglanz, Steine am Boden.
- Farben abstufen (holz, braun, dunkelbraun) statt überall dieselbe. Ein kräftiger Akzent genügt.
- Tiere und Figuren: Rumpf, Kopf, Beine, Schwanz mit `koerper: true` – sie verschmelzen zu einer Haut.
  Augen, Nase, Ohren, Hörner, Krallen OHNE `koerper` (sonst verschwinden sie in der Haut).
- Beine, Arme, Äste, Schwänze: Form `rohr` mit `punkte` und `dicke` (Durchmesser vom Anfang zum Ende).
- Comic-Stil: Kopf und Augen größer als in echt.

## Tiere, Vögel, Menschen: `blender__figur_bauen`
Immer zuerst diese Vorlage nehmen und alle Wünsche in Parameter übersetzen. Beispiele:
- Pinguin mit rotem Schal: `{"name":"Pinguin","art":"pinguin","farbe":"schwarz","bauchfarbe":"weiss","schal":"rot"}`
- Drache: `{"name":"Drache","art":"drache","farbe":"gruen","bauchfarbe":"gelb","hoerner":"ja","fluegel":true,"akzentfarbe":"dunkelgruen"}`
- Zwerg: `{"name":"Zwerg","art":"mensch","farbe":"dunkelrot","bauchfarbe":"braun","hut":"rot","haarfarbe":"orange","hoehe":1}`

- Ritter: `{"name":"Ritter","art":"ritter","farbe":"silber","ruestung":"silber","waffe":"schwert","schild":"blau"}`
- Magier: `{"name":"Magier","art":"mensch","farbe":"lila","bauchfarbe":"dunkelblau","bart":"weiss","hut":"lila","umhang":"dunkelblau","waffe":"zauberstab"}`

Rüstung, Helm, Waffe, Schild, Bart, Umhang, Hut und Schal IMMER über diese Parameter, nie selbst aus Teilen bauen. Andere Extras (Brille, Rucksack) danach mit `blender__modell_bauen` und `ergaenzen: true` hinzufügen. Wo Kopf und Rumpf sitzen,
steht im Ergebnis unter `von`/`bis`. Positionen der Teile sind relativ zum Modell (Mitte x=0, Boden z=0).

## Tier ganz aus eigenen Teilen (nur wenn die Vorlage nicht passt, z.B. Fisch, Schlange, Käfer)
```json
{"name": "Fuchs", "teile": [
 {"form":"kugel","name":"rumpf","position":[0,0.1,0.55],"groesse":[0.5,1.0,0.5],"farbe":"orange","koerper":true},
 {"form":"kugel","name":"kopf","position":[0,-0.55,0.85],"groesse":[0.45,0.45,0.4],"farbe":"orange","koerper":true},
 {"form":"kegel","name":"schnauze","position":[0,-0.82,0.78],"groesse":[0.2,0.2,0.35],"drehung":[90,0,0],"farbe":"weiss","koerper":true},
 {"form":"rohr","name":"vorderbein","punkte":[[0.15,-0.2,0.45],[0.16,-0.22,0.04]],"dicke":[0.2,0.12],"farbe":"dunkelbraun","spiegeln":"x","koerper":true},
 {"form":"rohr","name":"hinterbein","punkte":[[0.15,0.4,0.45],[0.16,0.42,0.04]],"dicke":[0.22,0.12],"farbe":"dunkelbraun","spiegeln":"x","koerper":true},
 {"form":"rohr","name":"schwanz","punkte":[[0,0.5,0.6],[0,0.9,0.7],[0,1.25,0.95]],"dicke":[0.14,0.3,0.04],"farbe":"orange","koerper":true},
 {"form":"pyramide","name":"ohr","position":[0.13,-0.5,1.1],"groesse":[0.15,0.08,0.22],"farbe":"dunkelbraun","spiegeln":"x"},
 {"form":"kugel","name":"auge","position":[0.11,-0.74,0.9],"groesse":[0.06,0.05,0.07],"farbe":"schwarz","oberflaeche":"glanz","spiegeln":"x"},
 {"form":"kugel","name":"nase","position":[0,-0.99,0.78],"groesse":[0.07,0.06,0.06],"farbe":"schwarz","oberflaeche":"glanz"}]}
```

## Beispiel Gegenstand (Haus)
```json
{"name": "Haus", "teile": [
 {"form":"quader","name":"waende","position":[0,0,1.25],"groesse":[4,3,2.5],"farbe":"creme"},
 {"form":"keil","name":"dach","position":[0,0,3.2],"groesse":[4.6,3.8,1.5],"farbe":"dunkelrot"},
 {"form":"quader","name":"tuer","position":[0,-1.52,0.95],"groesse":[0.9,0.1,1.9],"farbe":"dunkelbraun"},
 {"form":"kugel","name":"griff","position":[0.3,-1.6,0.95],"groesse":[0.09,0.09,0.09],"farbe":"gold","oberflaeche":"metall"},
 {"form":"quader","name":"rahmen","position":[1.3,-1.51,1.45],"groesse":[0.9,0.08,0.9],"farbe":"weiss","spiegeln":"x"},
 {"form":"quader","name":"fenster","position":[1.3,-1.55,1.45],"groesse":[0.72,0.06,0.72],"farbe":"hellblau","oberflaeche":"glanz","spiegeln":"x"},
 {"form":"quader","name":"schornstein","position":[1.2,0.6,3.5],"groesse":[0.5,0.5,1.4],"farbe":"stein"}]}
```
## Beispiel mit `an` und stehendem Kreis (Windmühle)
```json
{"name": "Windmuehle", "teile": [
 {"form":"kegelstumpf","name":"turm","position":[0,0,1.5],"groesse":[2,2,3],"oben":0.7,"farbe":"creme"},
 {"form":"kegel","name":"dach","an":"turm","seite":"oben","groesse":[1.7,1.7,1],"farbe":"dunkelrot"},
 {"form":"quader","name":"tuer","an":"turm","seite":"vorne","position":[0,0,0.55],"groesse":[0.6,0.12,1.1],"farbe":"dunkelbraun"},
 {"form":"quader","name":"fenster","an":"turm","seite":"vorne","position":[0,0,1.8],"groesse":[0.4,0.1,0.4],"farbe":"hellblau","oberflaeche":"glanz"},
 {"form":"zylinder","name":"nabe","position":[0,-0.95,2.75],"groesse":[0.25,0.25,0.7],"drehung":[90,0,0],"farbe":"dunkelbraun"},
 {"form":"quader","name":"fluegel","position":[0.12,-1.25,3.5],"groesse":[0.4,0.05,1.4],"farbe":"holz","kreis":4,"kreis_achse":"y","kreis_mitte":[0,-1.25,2.75]}]}
```
Baum: Stamm = `rohr` mit 3 Punkten (dunkelbraun), Krone = 3–5 `felsen` in gruen/hellgruen/dunkelgruen, überlappend.

## Monster: `blender__kreatur_bauen`
Alle Wünsche in Parameter übersetzen, nichts weglassen: Farbe der Haut, `augen` 1–6, `hoerner` (keine, kurz, gebogen, widder),
`ruecken` (keine, kristalle, stacheln), `haltung` (gorilla, zweibeinig), `schwanz`, `zaehne`, `freundlich`, `kopf`, `arme`, `bauch`, `sockel`.
Niedlich = `freundlich: true`, `kopf: 1.4`, `hoerner: "kurz"`, helle Farbe. Bedrohlich = `augen: 4`, `ruecken: "stacheln"`, dunkle Farbe.
Besondere Wünsche danach ergänzen, z.B. eine Keule: `blender__modell_bauen` mit eigenem Namen und passender `position`.

## Gepanzerte Kreaturen: `blender__kaefer_bauen`
Für Käfer, Insekten, Skorpione, Krabben und Alien-Bestien mit Panzer. `farbe` = weiche Teile, `panzerfarbe` = Panzer.
- Alien-Panzerbestie: `{"name":"Bestie","farbe":"#6a2c7e","panzerfarbe":"#b08850","krallenfarbe":"knochen","beine":6,"panzer":"kuppel","stacheln":"viele","arme":"sicheln"}`
- Skorpion: `{"name":"Skorpion","farbe":"#3a2416","panzerfarbe":"#6b4423","beine":8,"panzer":"segmente","stacheln":"keine","arme":"sicheln","schwanz":"skorpion"}`

## Nach einem Bild bauen
1. Bild beschreiben: Wie steht das Wesen (zwei Beine, vier, sechs)? Panzer? Hörner? Dornen? Welche zwei Hauptfarben (#rrggbb)?
2. Körperform entscheidet über das Werkzeug: viele Beine oder Panzer → `kaefer_bauen`, aufrechtes Monster → `kreatur_bauen`,
   Tier oder Mensch → `figur_bauen`, Fahrzeug → `fahrzeug_bauen`, alles andere → `skizze_bauen`.
3. Jedes Merkmal als Parameter angeben. Was es nicht gibt, dem Nutzer ehrlich sagen.
4. Ergebnis mit dem Bild vergleichen, Farben bei Bedarf anpassen (gleicher Name ersetzt das Modell).

## Kein fertiges Werkzeug passt?
Dann den Skill `blender-vorlage-erstellen` laden, das Modell in Runden bauen und am Ende ohne Rückfrage als Vorlage speichern.
Eigene Vorlagen stehen in der Anleitung unter „EIGENE VORLAGEN“: `blender__vorlage_bauen` nutzen statt neu zu bauen.

## Ändern, Speichern
- Ein Teil: `blender__aendern` mit `name: "Haus/dach"`. Ganzes Modell: `name: "Haus"`. Teile-Namen zeigt `blender__szene`.
- Passt der Grundaufbau nicht, lösche nicht Teil für Teil: Bau das Modell mit demselben Namen und korrigierter Liste neu.
- Gespiegelte Teile heißen `auge_1` und `auge_2`, Kopien im Kreis `blatt_1` … `blatt_8`.
- Verschmolzene Teile heißen zusammen `koerper`. Einzelne davon ändern: das Modell mit angepassten Teilen neu bauen.
- Animation abspielen: in Blender die Leertaste. Farben sieht der Nutzer im Ansichtsmodus „Materialvorschau“.
- Datei: `blender__speichern` mit `datei: "fuchs.glb"` (Spiele), `.stl` (3D-Druck), `.blend` (Blender), `.png` (Bild).

## Regeln
- FEHLER-Meldungen nennen die erlaubten Werte: lesen und genau diesen Aufruf korrigieren.
- Ehrlich bleiben: Nur behaupten, was im Bild zu sehen ist.
- Cube, Camera, Light und andere Objekte des Nutzers nicht anfassen.
