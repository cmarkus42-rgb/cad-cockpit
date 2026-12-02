# CAD-Cockpit

Deutsch: [README.de.md](README.de.md)

An add-on for the [Coop Deck](https://github.com/cmarkus42-rgb/coop-deck): a project folder in which a coding agent
(Claude Code, Codex, opencode, pi) and a human develop models for 3D printing together. The session builds the model from
a script, looks at it itself, shows it to the human in the browser, gets marks and measurements back, checks, slices and
queues the plate for the printer.

![The cockpit with two versions of the example side by side](doku/cockpit.png)

- **Cockpit**: a viewer in the browser (three.js). Rotate, section, compare versions, zebra stripes for shape checking,
  colour and finish per part from a filament library, print time and filament per part.
- **Feedback on the model**: the human sets points, lines and measurements and sends the view; the session receives
  image, camera and 3D coordinates.
- **Measuring sheets**: the session asks for dimensions with a sketch; the human types them in.
- **Tools for the session**: render without a window, check (watertight, through-holes, wall thickness), slice on the
  command line, support fins instead of tree supports.
- **Print queue**: sessions queue sliced plates, the human starts each one; a supervision watches every print. Needs a
  printer with Moonraker and can be left out.

Commands, folders and file formats are German. The interface switches between German and English, and
[ARBEITSWEISE.en.md](ARBEITSWEISE.en.md) explains every command.

## Start

You need [uv](https://docs.astral.sh/uv/), Chrome or another Chromium browser (for rendering without a window) and, for
slicing, QIDI Studio or OrcaSlicer. Support fins need Node 22.

```
git clone https://github.com/cmarkus42-rgb/cad-cockpit
cd cad-cockpit
cp einstellungen.vorlage.toml einstellungen.toml     # enter slicer, printer, ports
uv run werkzeuge/einstellungen.py                    # shows what applies and what was found
uv run werkzeuge/cockpit/server.py                   # http://127.0.0.1:8740
```

In the Coop Deck: open the folder as a project. The cockpit is a service of the project and opens as a tab; sessions get
its purpose and help address in their briefing (`curl -s http://127.0.0.1:8740/hilfe`).

The example `projekte/beispiel-kabelhalter/` (a cable holder for the table edge) shows the whole loop: two versions,
build scripts, a measuring sheet, a sliced plate.

```
cd projekte/beispiel-kabelhalter && uv run skripte/kabelhalter_v2.py ausgabe/v2 && cd ../..
uv run werkzeuge/render.py beispiel-kabelhalter v2 --vergleich v1
uv run werkzeuge/pruefen.py projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl --erwartet 0
uv run werkzeuge/schneiden.py projekte/beispiel-kabelhalter/ausgabe/v2/platte projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl
```

Your own models live under `projekte/<name>/`; that folder is git-ignored except for the example.

## What it was built on

Developed and used with a QIDI Q2 (Klipper, Moonraker) and QIDI Studio on macOS. Slicer, profiles and printer are
settings. `schneiden.py` was also tested with OrcaSlicer 2.5.3 (slicing only, nothing printed; see
`einstellungen.vorlage.toml` for its profiles). Other printers and Linux are untested.

## Licence

MIT, see [LICENSE](LICENSE). Third-party parts and their licences: [NOTICE](NOTICE).
