# Arbeitsweise im CAD-Cockpit

Für Sessions (Claude Code, Codex, opencode, pi) und für den Menschen daneben. English: [ARBEITSWEISE.en.md](ARBEITSWEISE.en.md).

Das CAD-Cockpit ist ein Ordner, in dem ein Coding-Agent und ein Mensch gemeinsam Modelle für den 3D-Druck entwickeln:
Die Session baut das Modell aus einem Skript, sieht es selbst an, zeigt es dem Menschen im Browser, bekommt Marken und
Maße zurück, prüft, schneidet und reiht die Platte für den Drucker ein. Befehle, Ordner und Formate sind deutsch.

## Ordnung

```
projekte/<name>/
  PROJEKT.md            Projektblatt: Vorgaben (V1 …, verbindlich), Maße mit Art und Quelle, Entscheidungen, Offen, Verlauf
  skripte/              Bauskripte, eine Datei je Version (teil_v1.py, teil_v2.py …)
  ausgabe/<version>/    *.stl je Teil, dazu geschnittene Platten
  referenz/             Fotos, Datenblätter, Fremdmodelle
  cockpit/              vom Cockpit geschrieben: feedback/, messen/, renders/, ansicht.json, filamente.json
werkzeuge/              Cockpit, Rendern, Prüfen, Zeigen, Schneiden, Druckschlange, Stützrippen
einstellungen.toml      eigene Einstellungen (von git ausgenommen), Vorlage: einstellungen.vorlage.toml
```

`projekte/` ist von git ausgenommen; nur das Beispiel gehört zum Repository.

Fremdteile, die nur zur Anschauung dabei sind, heißen Attrappen: `attrappe` im Dateinamen (`pi-attrappe.stl`). Das
Cockpit führt sie in einer eigenen Gruppe und zählt sie beim Druck nicht mit. In der Teileliste schaltet das Kästchen
einer Gruppe alle ihre Teile, Umschalt-Klick setzt alle dazwischen, Alt-Klick zeigt nur dieses Teil.

## Einrichten

1. [uv](https://docs.astral.sh/uv/) installieren. Alle Aufrufe laufen mit `uv run …`; die Umgebung (Python 3.12, cadquery,
   trimesh, manifold3d …) legt uv beim ersten Aufruf an. Pakete ergänzt man mit `uv add <paket>`.
2. `einstellungen.vorlage.toml` nach `einstellungen.toml` kopieren und eintragen, was abweicht: Slicer und Profile,
   Drucker (Moonraker, Kamera, Steckdose), Ports, Browser. `uv run werkzeuge/einstellungen.py` zeigt, was gilt und was
   gefunden wurde. Ohne Drucker geht alles bis zum Schneiden; die Druckschlange zeigt dann nur die Liste.
3. Cockpit starten: `uv run werkzeuge/cockpit/server.py` → http://127.0.0.1:8740. Im Coop Deck ist es ein Dienst des
   Projekts und geht als Reiter auf. `curl -s http://127.0.0.1:8740/hilfe` nennt die Befehle in Kürze.

## Der Ablauf

### 1. Vorgaben festhalten

Was der Mensch festlegt, steht im `PROJEKT.md` des Projekts, nummeriert als Vorgabe. Eine neue Vorgabe sofort eintragen;
ändern oder streichen nur auf sein Wort. Maße tragen Art (gemessen, aus dem Datenblatt, geschätzt) und Quelle.

Maße von Fremdteilen: erst Maßzeichnung, STEP-Modell oder Datenblatt suchen und die Quelle notieren; bei Klonen als
„unverifiziert“ kennzeichnen. Nur fragen, was für Bauraum und Passung kritisch ist, gesammelt in einer Liste.

### 2. Bauen

Ein Skript je Version schreibt die STL nach `ausgabe/<version>/`:

```
cd projekte/<name> && uv run skripte/teil_v2.py ausgabe/v2
```

Bewährte Technik: Außenform als Distanzfeld mit weichem Verschmelzen (smin) → marching cubes; exakte Aussparungen in
cadquery → Mesh-Boolean (manifold). Ausgabe ist STL. Das Cockpit lädt bei einem Neubau von selbst nach.

Keine neue Version auf eigene Annahme: erst die Antwort oder den Auftrag des Menschen abwarten.

**Große Netze.** Feine Oberflächenstruktur (Wellen, Narbung) macht aus einem Teil schnell zehn Millionen Dreiecke und
Hunderte MB. Dann den Körper glatt bauen und die Struktur als Formel daneben legen (`werkzeuge/struktur.py`:
`<teil>.struktur.json` und `.struktur.u8`); das Cockpit zeigt sie als Shader, `pruefen.py` prüft den glatten Körper.
Die Fassung mit echter Struktur entsteht nur zum Schneiden, auf Abruf (Schalter im Bauskript, z. B. `--druck`, nach
`ausgabe/<version>/druck/`). Dateien ab `ablage.ab_mb` (100 MB) gehören nicht in einen synchronisierten Ordner:

```
uv run werkzeuge/ablage.py [--auslagern] [<datei>…]      # zeigt bzw. verschiebt sie in die Ablage, im Projekt bleibt ein Verweis
uv run werkzeuge/ablage.py --zurueck <datei>…             # holt sie zurück
```

Die Ablage (`ablage.ordner` in den Einstellungen) spiegelt die Pfade des Hauptordners. Werkzeuge lesen und schreiben
durch den Verweis; `schneiden.py` und die Druckschlange lagern große Ergebnisse selbst aus, im Bauskript
`from ablage import auslagern`.

### 3. Selbst ansehen

```
uv run werkzeuge/render.py <projekt> <version> [-a schraeg,hinten] [-m ton,zebra,kanten] [--teile a,b]
                           [--schnitt x:0] [--vergleich v1] [--feedback <id>] [--claude]
```

Derselbe Viewer per Headless-Chrome, etwa 2 s je Bild; die Pfade der Bilder und eines Kontaktbogens werden ausgegeben
(`projekte/<p>/cockpit/renders/`). Ansichtsnamen (`werkzeuge/cockpit/ansichten.json`) gelten für Cockpit, Bilder und
Gespräch gleich: z oben, vorne = −y. Zebra prüft auf „fließend“: Streifen müssen ohne Knick und ohne Ringe durchlaufen;
Ringe sind Dellen. `--kamera '{"position":[…],"target":[…]}'` stellt einen genauen Blick ein.

Das Cockpit lädt jedes STL als indiziertes Netz, das der Server einmal umwandelt (`werkzeuge/netz.py`, Cache unter
`ablage.cache`) und nach einem Neubau schon vorab erzeugt: 10 Mio. Dreiecke in etwa 5 s statt 50 s. Kanten über 32°
bleiben scharf. Ab 1 Mio. Dreiecken eines Teils gibt es keine Darstellung „Kanten“.

### 4. Prüfen

```
uv run werkzeuge/pruefen.py <stl> --erwartet N [--wand 1.2] [--zeigen]
uv run werkzeuge/pruefen.py <stl> --gegen <nachbar.stl>… [--spalt 0.3] [--nah 1.0]
```

Dicht, Zahl der Körper, Durchbrüche (Genus; `--erwartet` = so viele sind gewollt), Wandstärke. `--zeigen` legt dünne
Stellen als Marken ins Cockpit. Etwa 20 s, 1 Mio. Dreiecke ~10 s / 1,4 GB.

Wandstärke wird bis `--strahl` mm (30) gemessen, dickere Stellen zählen als „über 30“. Über 5 Mio. Dreiecken bricht die
Prüfung ab, außer mit `--gross`; ein Wächter beendet sie, wenn sie mehr als `--speicher` GB (12) belegt. Große Netze
besser glatt prüfen (siehe „Große Netze“) und den Einfluss der Struktur rechnen.

`--gegen` prüft die Passung zu Nachbarteilen: Durchdringung (Volumen, Tiefe, Ort; immer ein Befund) und Spalt (kleinster
Wert, 5 %, Median in der Passzone bis `--nah`). Mit `--spalt` ist jede engere Stelle ein Befund; Flächen, die aufliegen,
zählen nicht. Beide Teile müssen in Einbaulage gebaut sein, ein Teil in Drucklage meldet Unsinn. Bei Gewinden zählt auch
der Drehwinkel. Gemessen werden die Netze: grob geteilte Rundungen machen den Spalt kleiner als das Nennmaß.

**Vor jeder Übergabe an den Menschen: ansehen und prüfen.**

### 5. Zeigen

Im Coop Deck zeigt die Session genau einen Stand im Reiter des Cockpits:

```
coop zeigen cad-cockpit --ref "modell:<projekt>/<version>?teile=a,b&blick=schraeg&modus=zebra&schnitt=x:0&vergleich=v1"
```

Statt `blick=` geht eine genaue Kamera `kam=px,py,pz,zx,zy,zz,ux,uy,uz`; ohne `teile` sind alle Teile sichtbar,
`umkehren=1` dreht den Schnitt. Den Bezug des aktuellen Stands meldet das Cockpit selbst (er steht auch im `#hash`
der Adresse). „Verknüpfen“ oben rechts bindet den Stand an die vordere Session.

Mit Hinweis und Punkten am Modell, auch ohne Deck:

```
uv run werkzeuge/zeigen.py <projekt> <version> --ansicht hinten --notiz "…" --punkt x,y,z:Text
                           [--teile a,b] [--modus zebra] [--schnitt x:0] [--vergleich v1] [--farbe teil=<filament-id>]
```

Immer `--teile` mitgeben, wenn nicht alle Teile gemeint sind.

### 6. Rückmeldung bekommen

Der Mensch setzt im Cockpit Punkt, Linie oder Maß, schreibt eine Notiz und drückt „Ansicht senden“.

- **Im Coop Deck** kommt das als Rückmeldung des Decks in die Session: Bild, Bezug, Marken, Notiz.
- **Ohne Deck** landet es in `projekte/<p>/cockpit/feedback/<zeit>.{json,png}`. `uv run werkzeuge/cockpit/neu.py
  --projekt <p>` meldet Ungelesenes (als Hook `UserPromptSubmit` einrichtbar); `uv run werkzeuge/cockpit/warte.py
  --projekt <p>` im Hintergrund endet, sobald etwas ankommt. Immer mit `--projekt`, sonst nehmen sich parallele
  Sessions das Feedback weg.

**Immer das Bild ansehen, bevor geantwortet wird.** Die 3D-Koordinaten der Marken stehen im JSON. Marken des Menschen
sind cyan, die der Session violett.

### 7. Maße erfragen: das Messblatt

Braucht die Session Maße, legt sie `projekte/<p>/cockpit/messen/<id>.json` an; das Cockpit öffnet den Reiter „Messen“
von selbst, der Mensch trägt ein, die Werte landen in derselben Datei (`wert`, `eingetragen`, `anmerkung`).

```json
{ "titel": "…", "wozu": "…", "erstellt": "2026-12-02",
  "skizze": "<svg viewBox='0 0 300 300'>…</svg>",
  "masse": [ { "key": "a", "label": "Breite außen", "hinweis": "Kante zu Kante", "annahme": 42, "einheit": "mm" } ] }
```

Skizze als inline-SVG: Klassen `kf` Umriss, `k` Kontur, `bt` Bauteil, `ref` Beschriftung; je Maß `<g data-mass="a">`
mit Maßlinie `.ml` (Pfeile kommen von selbst), Hilfslinien `.hl`, Punkt `.pk`, Kreis `.bu` und Buchstabe.

- Nur Maße abfragen, die man messen kann (Kante zu Kante). Mitten rechnet die Session.
- Ein Blatt, das der Mensch offen haben könnte, nie überschreiben: geänderte Fassung unter neuer id anlegen, die alte löschen.
- Bluetooth-Messschieber, die sich als Tastatur melden, gehen direkt: Taste am Gerät, der Wert landet im gewählten Feld
  (sonst im ersten leeren) und es geht zum nächsten. Erkannt wird der schnelle Zeichenschwall (unter 90 ms je Zeichen,
  mindestens drei Zeichen); die Leiste „Messschieber“ oben im Reiter zeigt den letzten Wert und was das Gerät gesendet hat.

### 8. Schneiden

```
uv run werkzeuge/schneiden.py <ziel> <stl>… [--stuetzen baum|normal] [--nur-bett] [--rand 5] [--fuellung 15]
                              [--waende 3] [--filament "Generic PLA"] [--schicht 0.20] [--fach 1…4]
                              [-s schluessel=wert] [-f schluessel=wert]
```

Ergebnis: `<ziel>.gcode.3mf`, das Plattenbild als `.png`, dazu Zeit, Filament (m, g) und Warnungen. Lage wie im STL
(z-Minimum aufs Bett). Slicer, Drucker- und Prozessprofil kommen aus den Einstellungen.

- Das Volumen des STL ist nicht der Filamentverbrauch: immer schneiden.
- Warnungen des Slicers vor dem Druck klären, nicht übergehen.
- PLA wird kühl geschnitten (Düse 210 °C, erste Schicht 215, Bett 55 °C, höchstens 10 mm³/s; `PLA_KUEHL` in
  `schneiden.py`, mit `-f` änderbar) und offen gedruckt: Tür und Abdeckung auf. Vor dem Start daran erinnern.
- Hohe, stehende Teile mit Rand (`--rand 6`).
- Schichthöhen nach Zweck: 0,28 Test, 0,20 technisch, 0,12 schön, 0,08 kleine Sichtteile.
- Das Plattenbild zeigt keine Stützen; die sieht man nur in der Vorschau des Slicers.

Mehrere Fächer einer Mehrfarben-Einheit und eigene Qualitätsstufen je Teil auf einer Platte:

```
uv run werkzeuge/schneiden_mehr.py <ziel> <stl>:<fach>[:<prozessprofil>] …
```

Slicer: gebaut und geprüft mit QIDI Studio. `schneiden.py` läuft auch mit OrcaSlicer (geprüft mit 2.5.3: Schneiden,
Stützen, Rand, `--fach`); dessen Profile liegen gepackt im Programm, wie man sie einträgt, steht in
`einstellungen.vorlage.toml`. `schneiden_mehr.py` geht nur mit QIDI Studio.

Stützrippen statt Baumstützen (Support Fins, braucht Node 22): Rippen ans Teil rechnen, dann ohne Stützen schneiden.

```
node werkzeuge/extern/support-fins/support-fins.mjs <teil>.stl -o <teil>-rippen.stl [--json]
```

Die Meldungen „unsupported“ und „too shallow“ lesen. Rippen landen auch in Aussparungen, die frei bleiben müssen:
prüfen und von Hand entfernen.

Der Reiter „Druck“ im Cockpit zeigt Zeit und Filament der sichtbaren Teile: sofort eine Faustregel, dann echte Werte,
weil der Server jedes Teil einzeln im Hintergrund schneidet. Für den echten Druck gilt die geschnittene Platte.

### 9. Drucken: die Druckschlange

Braucht einen Drucker mit Moonraker (`[drucker]` in den Einstellungen); ohne ihn entfällt dieser Schritt.

```
uv run werkzeuge/druckschlange/dienst.py                        Dienst, Seite auf Port 8742
uv run werkzeuge/druckschlange/schlange.py neu <datei.gcode.3mf> --titel "…" --notiz "…" --von "<Session>"
uv run werkzeuge/druckschlange/schlange.py liste | probe <id> | entfernen <id>
```

- **Sessions reihen ein und laden nichts hoch.** Der Mensch startet jede Platte in der Seite; sein Klick mit den
  Häkchen („Platte leer“, bei PLA „Tür offen“) ist das Go. Neu geschnitten heißt neu einreihen, sonst ist der Start gesperrt.
- Am Drucker ist Lesen frei (Status, Dateiliste, Verlauf, Kamera). Hochladen, Starten, Abbrechen, Heizen und G-Code
  senden nur nach dem Go des Menschen je Auftrag.
- Die Aufsicht im Dienst beobachtet jeden laufenden Druck (Heizleistung der Düse gegen ein Modell aus Durchsatz und
  Lüfter), meldet Auffälligkeiten und hält bei klarem Verdacht an (Pause, Düsenheizung aus). Abschaltbar in
  `werkzeuge/druckschlange/daten/aufsicht.json`.

## Farbe und Filament

Darstellung „Farbe“ im Cockpit, Farbfeld in der Teileliste: Filament aus dem Set des Projekts, dem eigenen Bestand
oder der Bibliothek (SpoolmanDB, Farbcodes aus der Community, nicht geprüft), oder freie Farbe mit Oberfläche.
Eigenes steht in `werkzeuge/cockpit/filamente.json`. Filament-Set und Farbe je Teil gehören dem Projekt:
`projekte/<p>/cockpit/filamente.json` (`set`: ids, `teile`: Dateiname → `{f}` oder `{farbe, ob}`). Sessions lesen dort,
welches Filament wohin gehört. Die Bibliothek frischt `uv run werkzeuge/cockpit/bibliothek_holen.py` auf.

## Zusammenarbeit

Sparring statt Frage-Formular: mitdenken, Gegenposition benennen, echte Lücken gesammelt in einer Nachricht ansprechen,
je Punkt mit eigenem Vorschlag, Annahmen als solche kennzeichnen, dann bauen. Bild statt Wort: zeigen, nicht beschreiben.
