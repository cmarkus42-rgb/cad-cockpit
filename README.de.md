# CAD-Cockpit

English: [README.md](README.md)

Ein Add-on für das [Coop Deck](https://github.com/cmarkus42-rgb/coop-deck): ein Projektordner, in dem ein Coding-Agent
(Claude Code, Codex, opencode, pi) und ein Mensch gemeinsam Modelle für den 3D-Druck entwickeln. Die Session baut das
Modell aus einem Skript, sieht es selbst an, zeigt es dem Menschen im Browser, bekommt Marken und Maße zurück, prüft,
schneidet und reiht die Platte für den Drucker ein.

![Das Cockpit mit zwei Versionen des Beispiels nebeneinander](doku/cockpit.png)

- **Cockpit**: ein Viewer im Browser (three.js). Drehen, Schnitt, Versionen vergleichen, Zebrastreifen zur Formprüfung,
  Farbe und Oberfläche je Teil aus einer Filament-Bibliothek, Druckzeit und Filament je Teil.
- **Rückmeldung am Modell**: Der Mensch setzt Punkte, Linien und Maße und schickt die Ansicht; die Session bekommt Bild,
  Kamera und 3D-Koordinaten.
- **Messblätter**: Die Session erfragt Maße mit einer Skizze; der Mensch tippt sie ein.
- **Werkzeuge für die Session**: Rendern ohne Fenster, Prüfen (dicht, Durchbrüche, Wandstärke), Schneiden auf der
  Kommandozeile, Stützrippen statt Baumstützen.
- **Druckschlange**: Sessions reihen geschnittene Platten ein, der Mensch startet jede selbst; eine Aufsicht beobachtet
  jeden Druck. Braucht einen Drucker mit Moonraker und kann wegbleiben.

Befehle, Ordner und Dateiformate sind deutsch. Die Oberfläche schaltet zwischen Deutsch und Englisch um, und
[ARBEITSWEISE.md](ARBEITSWEISE.md) erklärt jeden Befehl.

## Start

Gebraucht werden [uv](https://docs.astral.sh/uv/), Chrome oder ein anderer Chromium-Browser (für das Rendern ohne
Fenster) und zum Schneiden QIDI Studio oder OrcaSlicer. Stützrippen brauchen Node 22.

```
git clone https://github.com/cmarkus42-rgb/cad-cockpit
cd cad-cockpit
cp einstellungen.vorlage.toml einstellungen.toml     # Slicer, Drucker, Ports eintragen
uv run werkzeuge/einstellungen.py                    # zeigt, was gilt und was gefunden wurde
uv run werkzeuge/cockpit/server.py                   # http://127.0.0.1:8740
```

Im Coop Deck: den Ordner als Projekt öffnen. Das Cockpit ist ein Dienst des Projekts und geht als Reiter auf; Sessions
bekommen Zweck und Hilfe-Adresse in ihr Briefing (`curl -s http://127.0.0.1:8740/hilfe`).

Das Beispiel `projekte/beispiel-kabelhalter/` (ein Kabelhalter für die Tischkante) zeigt den ganzen Ablauf: zwei
Versionen, Bauskripte, ein Messblatt, eine geschnittene Platte.

```
cd projekte/beispiel-kabelhalter && uv run skripte/kabelhalter_v2.py ausgabe/v2 && cd ../..
uv run werkzeuge/render.py beispiel-kabelhalter v2 --vergleich v1
uv run werkzeuge/pruefen.py projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl --erwartet 0
uv run werkzeuge/schneiden.py projekte/beispiel-kabelhalter/ausgabe/v2/platte projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl
```

Eigene Modelle liegen unter `projekte/<name>/`; der Ordner ist bis auf das Beispiel von git ausgenommen.

## Worauf es gebaut ist

Entwickelt und benutzt mit einem QIDI Q2 (Klipper, Moonraker) und QIDI Studio unter macOS. Slicer, Profile und Drucker
sind Einstellungen. `schneiden.py` ist auch mit OrcaSlicer 2.5.3 geprüft (nur Schneiden, nichts gedruckt; zu den
Profilen siehe `einstellungen.vorlage.toml`). Andere Drucker und Linux sind nicht geprüft.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Fremde Bestandteile und ihre Lizenzen: [NOTICE](NOTICE).
