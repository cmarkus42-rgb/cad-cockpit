# Working in the CAD-Cockpit

For sessions (Claude Code, Codex, opencode, pi) and for the human next to them. Deutsch: [ARBEITSWEISE.md](ARBEITSWEISE.md).

The CAD-Cockpit is a folder in which a coding agent and a human develop models for 3D printing together: the session
builds the model from a script, looks at it itself, shows it to the human in the browser, gets marks and measurements
back, checks, slices and queues the plate for the printer. Commands, folders and formats are German and stay that way;
this page explains them.

## Layout

```
projekte/<name>/
  PROJEKT.md            project sheet: requirements (V1 …, binding), dimensions with kind and source, decisions, open, log
  skripte/              build scripts, one file per version (teil_v1.py, teil_v2.py …)
  ausgabe/<version>/    *.stl per part, plus sliced plates
  referenz/             photos, data sheets, third-party models
  cockpit/              written by the cockpit: feedback/, messen/, renders/, ansicht.json, filamente.json
werkzeuge/              cockpit, render, check, show, slice, print queue, support fins
einstellungen.toml      your settings (git-ignored), template: einstellungen.vorlage.toml
```

`projekte/` is git-ignored; only the example belongs to the repository.

Third-party parts shown only for reference are dummies: put `attrappe` into the file name (`pi-attrappe.stl`). The
cockpit lists them in their own group and leaves them out of the print totals. In the parts list a group's box
switches all of its parts, shift-click sets everything in between, alt-click shows only that part.

## Setup

1. Install [uv](https://docs.astral.sh/uv/). Everything runs with `uv run …`; uv creates the environment (Python 3.12,
   cadquery, trimesh, manifold3d …) on first use. Add packages with `uv add <package>`.
2. Copy `einstellungen.vorlage.toml` to `einstellungen.toml` and enter what differs: slicer and profiles, printer
   (Moonraker, camera, smart plug), ports, browser. `uv run werkzeuge/einstellungen.py` shows what applies and what was
   found. Without a printer everything works up to slicing; the print queue then only shows the list.
3. Start the cockpit: `uv run werkzeuge/cockpit/server.py` → http://127.0.0.1:8740. In the Coop Deck it is a service of
   the project and opens as a tab. `curl -s http://127.0.0.1:8740/hilfe` lists the commands in brief.

## The workflow

### 1. Record requirements

What the human decides goes into the project's `PROJEKT.md`, numbered as a requirement (Vorgabe). Enter a new one
immediately; change or remove one only on their word. Dimensions carry a kind (measured, from the data sheet, estimated)
and a source.

Dimensions of third-party parts: first look for a dimensional drawing, STEP model or data sheet and note the source; mark
clones as “unverified”. Ask only for what is critical for space and fit, collected in one list.

### 2. Build

One script per version writes the STL files to `ausgabe/<version>/`:

```
cd projekte/<name> && uv run skripte/teil_v2.py ausgabe/v2
```

Proven technique: outer shape as a signed distance field with smooth blending (smin) → marching cubes; exact cut-outs in
cadquery → mesh boolean (manifold). Output is STL. The cockpit reloads by itself after a rebuild.

No new version on your own assumption: wait for the human's answer or request first.

**Large meshes.** Fine surface texture (waves, grain) quickly turns a part into ten million triangles and hundreds of MB.
Then build the body smooth and put the texture next to it as a formula (`werkzeuge/struktur.py`:
`<part>.struktur.json` and `.struktur.u8`); the cockpit draws it as a shader, `pruefen.py` checks the smooth body. The
version with real texture is built only for slicing, on demand (a switch in the build script, e.g. `--druck`, into
`ausgabe/<version>/druck/`). Files from `ablage.ab_mb` (100 MB) on do not belong in a synced folder:

```
uv run werkzeuge/ablage.py [--auslagern] [<file>…]      # lists or moves them to the store, a link stays in the project
uv run werkzeuge/ablage.py --zurueck <file>…             # brings them back
```

The store (`ablage.ordner` in the settings) mirrors the paths below the main folder. Tools read and write through the
link; `schneiden.py` and the print queue move large results there themselves, in a build script use
`from ablage import auslagern`.

### 3. Look at it yourself

```
uv run werkzeuge/render.py <project> <version> [-a schraeg,hinten] [-m ton,zebra,kanten] [--teile a,b]
                           [--schnitt x:0] [--vergleich v1] [--feedback <id>] [--claude]
```

The same viewer through headless Chrome, about 2 s per image; the paths of the images and of a contact sheet are printed
(`projekte/<p>/cockpit/renders/`). View names (`werkzeuge/cockpit/ansichten.json`: `schraeg` oblique, `vorne` front,
`hinten` back, `links`, `rechts`, `oben` top …) are the same for cockpit, images and conversation: z up, front = −y.
Zebra checks for “flowing” surfaces: stripes must run without kinks and without rings; rings are dents.
`--kamera '{"position":[…],"target":[…]}'` sets an exact view.

The cockpit loads every STL as an indexed mesh that the server converts once (`werkzeuge/netz.py`, cache in
`ablage.cache`) and prepares right after a rebuild: 10 million triangles in about 5 s instead of 50 s. Edges over 32°
stay sharp. From 1 million triangles in one part on, the “Kanten” (edges) display is off.

### 4. Check

```
uv run werkzeuge/pruefen.py <stl> --erwartet N [--wand 1.2] [--zeigen]
uv run werkzeuge/pruefen.py <stl> --gegen <neighbour.stl>… [--spalt 0.3] [--nah 1.0]
```

Watertight, number of bodies, through-holes (genus; `--erwartet` = that many are intended), wall thickness. `--zeigen`
puts thin spots into the cockpit as marks. About 20 s, 1 million triangles ~10 s / 1.4 GB.

Wall thickness is measured up to `--strahl` mm (30); thicker spots count as “over 30”. Above 5 million triangles the check
stops unless `--gross` is given; a watchdog ends it when it uses more than `--speicher` GB (12). Check large meshes
smooth instead (see “Large meshes”) and calculate the effect of the texture.

`--gegen` checks the fit against neighbouring parts: interpenetration (volume, depth, location; always a finding) and
clearance (smallest value, 5 %, median within the fit zone up to `--nah`). With `--spalt` every tighter spot is a finding;
faces that rest on each other do not count. Both parts must be built in their assembled position; a part in print
orientation reports nonsense. For threads the rotation angle matters too. The meshes are measured: coarsely faceted
curves make the clearance smaller than the nominal value.

**Before every hand-over to the human: look and check.**

### 5. Show

In the Coop Deck the session shows exactly one state in the cockpit's tab:

```
coop zeigen cad-cockpit --ref "modell:<project>/<version>?teile=a,b&blick=schraeg&modus=zebra&schnitt=x:0&vergleich=v1"
```

Instead of `blick=` an exact camera `kam=px,py,pz,zx,zy,zz,ux,uy,uz` works; without `teile` all parts are visible,
`umkehren=1` flips the section. The cockpit reports the reference of its current state itself (it is also in the `#hash`
of the address). “Verknüpfen” (link) at the top right binds the state to the front session.

With a note and points on the model, also without the Deck:

```
uv run werkzeuge/zeigen.py <project> <version> --ansicht hinten --notiz "…" --punkt x,y,z:text
                           [--teile a,b] [--modus zebra] [--schnitt x:0] [--vergleich v1] [--farbe part=<filament-id>]
```

Always pass `--teile` unless all parts are meant.

### 6. Get feedback

The human sets a point, line or measurement in the cockpit, writes a note and presses “Ansicht senden” (send view).

- **In the Coop Deck** this arrives in the session as the Deck's feedback: image, reference, marks, note.
- **Without the Deck** it lands in `projekte/<p>/cockpit/feedback/<time>.{json,png}`. `uv run werkzeuge/cockpit/neu.py
  --projekt <p>` reports unread items (can be set up as a `UserPromptSubmit` hook); `uv run werkzeuge/cockpit/warte.py
  --projekt <p>` in the background ends as soon as something arrives. Always with `--projekt`, otherwise parallel
  sessions take each other's feedback.

**Always look at the image before answering.** The 3D coordinates of the marks are in the JSON. The human's marks are
cyan, the session's violet.

### 7. Ask for dimensions: the measuring sheet

When the session needs dimensions it creates `projekte/<p>/cockpit/messen/<id>.json`; the cockpit opens the “Messen” tab
by itself, the human fills it in, the values land in the same file (`wert`, `eingetragen`, `anmerkung`).

```json
{ "titel": "…", "wozu": "…", "erstellt": "2026-12-02",
  "skizze": "<svg viewBox='0 0 300 300'>…</svg>",
  "masse": [ { "key": "a", "label": "outer width", "hinweis": "edge to edge", "annahme": 42, "einheit": "mm" } ] }
```

Sketch as inline SVG: classes `kf` outline, `k` contour, `bt` component, `ref` label; per dimension `<g data-mass="a">`
with dimension line `.ml` (arrows are added), extension lines `.hl`, point `.pk`, circle `.bu` and letter.

- Ask only for dimensions that can be measured (edge to edge). The session computes centres.
- Never overwrite a sheet the human might have open: create the changed version under a new id, delete the old one.
- Bluetooth calipers that pair as a keyboard work directly: press the button on the device, the value goes into the selected
  field (otherwise the first empty one) and focus moves to the next. Detection is by the fast burst of keys (under 90 ms per key,
  at least three keys); the “Caliper” bar at the top of the tab shows the last value and what the device sent.

### 8. Slice

```
uv run werkzeuge/schneiden.py <target> <stl>… [--stuetzen baum|normal] [--nur-bett] [--rand 5] [--fuellung 15]
                              [--waende 3] [--filament "Generic PLA"] [--schicht 0.20] [--fach 1…4]
                              [-s key=value] [-f key=value]
```

(`stuetzen` supports: tree or normal, `nur-bett` on build plate only, `rand` brim in mm, `fuellung` infill in %,
`waende` walls, `schicht` layer height, `fach` slot of a multi-material unit, `-s` process value, `-f` filament value.)

Result: `<target>.gcode.3mf`, the plate image as `.png`, plus time, filament (m, g) and warnings. Orientation as in the
STL (z minimum on the bed). Slicer, printer and process profile come from the settings.

- The volume of the STL is not the filament use: always slice.
- Resolve slicer warnings before printing, do not skip them.
- PLA is sliced cool (nozzle 210 °C, first layer 215, bed 55 °C, at most 10 mm³/s; `PLA_KUEHL` in `schneiden.py`,
  changeable with `-f`) and printed open: door and top cover open. Remind the human before the start.
- Tall, standing parts with a brim (`--rand 6`).
- Layer heights by purpose: 0.28 test, 0.20 technical, 0.12 nice, 0.08 small visible parts.
- The plate image shows no supports; those are only visible in the slicer's preview.

Several slots of a multi-material unit and separate quality levels per part on one plate:

```
uv run werkzeuge/schneiden_mehr.py <target> <stl>:<slot>[:<process profile>] …
```

Slicer: built and tested with QIDI Studio. `schneiden.py` also runs with OrcaSlicer (tested with 2.5.3: slicing,
supports, brim, `--fach`); its profiles are packed inside the program, how to enter them is described in
`einstellungen.vorlage.toml`. `schneiden_mehr.py` works with QIDI Studio only.

Support fins instead of tree supports (Support Fins, needs Node 22): add fins to the part, then slice without supports.

```
node werkzeuge/extern/support-fins/support-fins.mjs <part>.stl -o <part>-rippen.stl [--json]
```

Read the messages “unsupported” and “too shallow”. Fins also land in recesses that must stay free: check and remove by hand.

The “Druck” (print) tab in the cockpit shows time and filament of the visible parts: a rule of thumb at once, then real
values, because the server slices each part separately in the background. For the real print the sliced plate counts.

### 9. Print: the print queue (Druckschlange)

Needs a printer with Moonraker (`[drucker]` in the settings); without one this step is skipped.

```
uv run werkzeuge/druckschlange/dienst.py                        service, page on port 8742
uv run werkzeuge/druckschlange/schlange.py neu <file.gcode.3mf> --titel "…" --notiz "…" --von "<session>"
uv run werkzeuge/druckschlange/schlange.py liste | probe <id> | entfernen <id>
```

- **Sessions queue and upload nothing.** The human starts each plate on the page; their click with the check boxes
  (“plate empty”, for PLA “door open”) is the go. Sliced again means queue again, otherwise the start is blocked.
- Reading from the printer is free (status, file list, history, camera). Uploading, starting, cancelling, heating and
  sending G-code only after the human's go per job.
- The supervision inside the service watches every running print (nozzle heater power against a model of flow and fan),
  reports anomalies and stops on clear suspicion (pause, nozzle heater off). Can be switched off in
  `werkzeuge/druckschlange/daten/aufsicht.json`.

## Colour and filament

Display mode “Farbe” (colour) in the cockpit, colour field in the parts list: filament from the project's set, your own
stock or the library (SpoolmanDB, community colour codes, not verified), or a free colour with a finish. Your own entries
live in `werkzeuge/cockpit/filamente.json`. Filament set and colour per part belong to the project:
`projekte/<p>/cockpit/filamente.json` (`set`: ids, `teile`: file name → `{f}` or `{farbe, ob}`). Sessions read there which
filament goes where. `uv run werkzeuge/cockpit/bibliothek_holen.py` refreshes the library.

## Working together

Sparring instead of a questionnaire: think along, name the counter-position, raise real gaps collected in one message,
each with your own proposal, mark assumptions as such, then build. Picture over word: show, do not describe.
