"""Session -> Mensch: eine Ansicht ins Cockpit schicken (projekte/<p>/cockpit/ansicht.json).
Das Cockpit zeigt oben einen Hinweis, "ansehen" springt in genau diesen Blick.

    uv run werkzeuge/zeigen.py beispiel-kabelhalter v2 --ansicht hinten --modus zebra \
        --notiz "Rücken jetzt ohne Stufe – passt die Linie?" \
        --punkt "0,40,60:hier lief vorher die Kante" --vergleich v1 --schnitt x:0

    --kamera '{"position":[..],"target":[..]}'   statt --ansicht (z.B. aus einem Feedback übernommen)
    --von-feedback 20261110-193012               Blickwinkel und Version aus einem Feedback übernehmen
"""
import os, argparse, json
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent

ap = argparse.ArgumentParser()
ap.add_argument("projekt"); ap.add_argument("version", nargs="?")
ap.add_argument("--ansicht"); ap.add_argument("--kamera"); ap.add_argument("--von-feedback")
ap.add_argument("--modus"); ap.add_argument("--teile"); ap.add_argument("--vergleich"); ap.add_argument("--art", default="neben")
ap.add_argument("--schnitt", help="achse:wert")
ap.add_argument("--punkt", action="append", default=[], help="x,y,z:Text")
ap.add_argument("--notiz", default="")
ap.add_argument("--farbe", action="append", default=[], metavar="teil=filament|#rrggbb[:oberflaeche]",
                help="Farbe je Teil (Dateiname ohne .stl, oder * für alle); Filament-id aus cockpit/filamente.json")
a = ap.parse_args()

p = WURZEL / "projekte" / a.projekt
d = {"zeit": datetime.now().isoformat(timespec="seconds"), "notiz": a.notiz}
if a.von_feedback:
    fb = json.loads((p / "cockpit/feedback" / f"{a.von_feedback}.json").read_text())
    for k in ("version", "kamera", "teile", "modus", "schnitt", "vergleich", "vergleich_art"):
        if fb.get(k) is not None:
            d[k] = fb[k]
if a.version: d["version"] = a.version
if a.ansicht: d["ansicht"] = a.ansicht; d.pop("kamera", None)
if a.kamera: d["kamera"] = json.loads(a.kamera)
if a.modus: d["modus"] = a.modus
if a.teile: d["teile"] = [t if t.endswith(".stl") else t + ".stl" for t in a.teile.split(",")]
# ohne --teile zeigt das Cockpit alle Teile der Version
if a.farbe:
    d["farben"] = {}
    for x in a.farbe:
        teil, _, w = x.partition("=")
        name = teil if teil == "*" or teil.endswith(".stl") else teil + ".stl"
        farbe, _, ob = w.partition(":")
        d["farben"][name] = {"farbe": farbe, "ob": ob or "glanz"} if farbe.startswith("#") else {"f": farbe}
if os.environ.get("COOP_SITZUNG"): d["sitzung"] = os.environ["COOP_SITZUNG"]
if a.vergleich: d["vergleich"] = a.vergleich; d["vergleich_art"] = a.art
if a.schnitt:
    ach, w = a.schnitt.split(":"); d["schnitt"] = {"achse": ach, "wert": float(w)}
d["punkte"] = []
for s in a.punkt:
    xyz, _, text = s.partition(":")
    d["punkte"].append({"pos": [float(v) for v in xyz.split(",")], "text": text})
ziel = p / "cockpit" / "ansicht.json"
ziel.parent.mkdir(parents=True, exist_ok=True)
ziel.write_text(json.dumps(d, ensure_ascii=False, indent=1))
# Fokus je Session: was diese Session zuletzt gezeigt hat (für die Verknüpfung mit dem Coop Deck)
if d.get("sitzung"):
    fz = p / "cockpit" / "fokus" / f"{d['sitzung']}.json"
    fz.parent.mkdir(parents=True, exist_ok=True)
    fz.write_text(json.dumps(d, ensure_ascii=False, indent=1))
print(ziel)
