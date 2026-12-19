---
name: blender-vorlage-erstellen
beschreibung: Wenn eine eigene, wiederverwendbare Blender-Vorlage angelegt werden soll, z.B. nach einem Bild oder weil es für ein Motiv noch keine Vorlage gibt
aktiv: ja
---

# Eigene Blender-Vorlage erstellen

Ziel: ein Modell sorgfältig bauen, bis es dem Bild ähnelt, und dann mit `blender__vorlage_speichern` festhalten.
Danach lässt es sich mit `blender__vorlage_bauen` in anderen Farben und Größen beliebig oft bauen.

## Selbstständig arbeiten
Zieh alle Schritte von 1 bis 5 in einem Durchgang durch. Frag NICHT nach Erlaubnis, Farben oder Zwischenständen: Triff eine sinnvolle
Annahme und nenne sie am Ende. Geht ein Schritt schief, lies die Fehlermeldung, korrigiere den Aufruf und mach weiter.
Fehlt ein Bild, stell dir das Motiv so vor, wie es die meisten Menschen zeichnen würden, und arbeite genauso.

## 1. Bild lesen
- **Was ist es**, und woran erkennt man es sofort? Nenne die 3 wichtigsten Merkmale.
- **Teileliste** von groß nach klein: erst die Hauptformen, dann ALLE Details (Augen, Pupillen, Mund, Knöpfe, Kanten, Griffe).
- Steht das Motiv von vorne oder von der Seite?

## 2. Bauen
- Passt ein fertiges Werkzeug zur Körperform (kaefer_bauen, kreatur_bauen, figur_bauen, fahrzeug_bauen)? Dann nimm es.
- Sonst **`blender__skizze_bauen`**: Zeige für jedes Teil mit `box_2d` [oben, links, unten, rechts] (0–1000), wo es im Bild liegt.
  Nicht in Metern rechnen, das macht die App. Was im Bild auf einem anderen Teil liegt (Auge im Gesicht), sitzt danach automatisch davor.
- Formen: eckig mit runden Kanten = `abgerundet`, runde flache Knöpfe und Räder von vorne = `scheibe`, Ringe = `ring`,
  dünne Stäbe, Kabel, Schwänze = `rohr` mit `punkte` [[y,x],…]. Tiere und Pflanzen: Hauptformen mit `koerper: true`.
- Seitenansicht: `ansicht` angeben und Beine, Räder, Ohren mit `beidseitig: true`.
- Ohne Bild genauso: Stell dir eine klare Zeichnung des Motivs von vorne vor (1000 breit, 1000 hoch, oben = 0) und gib je Teil
  `oben`, `unten`, `links`, `rechts` an.

Beispiel (Wecker von vorne):
```
{"name":"Wecker","ansicht":"vorne","teile":[
 {"name":"gehaeuse","form":"scheibe","farbe":"#d03030","box_2d":[250,200,850,800],"tiefe":250},
 {"name":"zifferblatt","form":"scheibe","farbe":"#f5f0e0","box_2d":[310,260,790,740]},
 {"name":"zeiger","form":"quader","farbe":"#222222","box_2d":[380,490,560,510]},
 {"name":"glocke_links","form":"halbkugel","farbe":"#c0c4c8","oberflaeche":"metall","box_2d":[130,230,280,440]},
 {"name":"glocke_rechts","form":"halbkugel","farbe":"#c0c4c8","oberflaeche":"metall","box_2d":[130,560,280,770]},
 {"name":"fuss_links","form":"zylinder","farbe":"#555555","box_2d":[820,290,920,340]},
 {"name":"fuss_rechts","form":"zylinder","farbe":"#555555","box_2d":[820,660,920,710]}]}
```

## 3. Vergleichen und verbessern (höchstens 3 Runden)
1. Nach dem Bau siehst du links das Bild, rechts dein Modell.
2. Fehlt ein Teil oder sitzt es falsch? Rufe `blender__skizze_bauen` mit der ganzen, korrigierten Liste und gleichem Namen erneut auf.
   Nicht einzelne Teile hin und her schieben.
3. Die App misst die Ähnlichkeit („GEMESSEN“) und stellt die bessere Fassung wieder her, wenn eine Änderung schadet. Vertrau der Messung.
4. Ist das Motiv gut erkennbar, hör auf. Perfektion ist nicht das Ziel.

## 4. Speichern
- Erst speichern, wenn ein Fremder das Motiv erkennen würde. Sonst eine weitere Runde.
- `blender__vorlage_speichern` mit `name` (Modell), `vorlage` (kurzer Name, z.B. roboter) und `beschreibung` im Stil „Wenn … gebaut werden soll“.
- Probe: `blender__vorlage_bauen` mit anderem `name` und anderen `farben`. Das Ergebnis ansehen.

## 5. Ehrlich melden
Sag dem Nutzer, was gut passt, was vom Bild abweicht und wie er die Vorlage benutzt („Bau mir einen blauen Roboter“).
Verbesserungswünsche: Modell ändern und unter demselben Vorlagennamen erneut speichern.

Grenzen: Feine Reliefs, Stoff, Haare und Gesichter gehen nicht. Ein Skelett haben nur Modelle aus kaefer_, kreatur_ und figur_bauen.
Andere Modelle lassen sich als Ganzes oder teilweise drehen, schweben, hüpfen und wippen.
