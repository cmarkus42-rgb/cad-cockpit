#!/usr/bin/env python3
"""Filament-Bibliothek des Cockpits aus SpoolmanDB holen und verdichten.

Quelle: https://github.com/Donkie/SpoolmanDB (MIT, Community-Datenbank, Farbcodes von Nutzern/Herstellern).
Schreibt bibliothek/spoolmandb.json: je Hersteller+Name+Material ein Eintrag (1,75 mm bevorzugt).
Eigene Einträge, Bestand und Gemerktes stehen weiter in filamente.json und werden nie überschrieben.

    python3 werkzeuge/cockpit/bibliothek_holen.py [--datei filaments.json]
"""
import argparse, json, re, urllib.request
from datetime import date
from pathlib import Path

HIER = Path(__file__).resolve().parent
ZIEL = HIER / "bibliothek" / "spoolmandb.json"
URL = "https://donkie.github.io/SpoolmanDB/filaments.json"


def oberflaeche(x):
    n = (x.get("name") or "").lower()
    m = (x.get("material") or "").upper()
    if x.get("translucent") or re.search(r"\b(clear|transparent|translucent)\b", n):
        return "transparent"
    if "silk" in n or "seide" in n:
        return "seide"
    if re.search(r"-?(CF|GF)\b", m) or "carbon" in n:
        return "cf"
    if x.get("finish") == "matte" or re.search(r"\bmatt?e?\b", n):
        return "matt"
    return "glanz"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datei", help="lokale filaments.json statt Download")
    a = ap.parse_args()
    if a.datei:
        roh = json.loads(Path(a.datei).read_text())
    else:
        with urllib.request.urlopen(URL, timeout=60) as r:
            roh = json.loads(r.read())
    beste = {}
    for x in roh:
        hexe = x.get("color_hexes") or ([x["color_hex"]] if x.get("color_hex") else [])
        if not hexe:
            continue
        schl = (x["manufacturer"], x["name"], x["material"])
        rang = (x.get("diameter") == 1.75, x.get("weight") == 1000)
        if schl in beste and beste[schl][0] >= rang:
            continue
        e = {
            "id": "sdb:" + re.sub(r"_\d+_[\d.]+(_\w+)?$", "", x["id"]),
            "hersteller": x["manufacturer"], "name": x["name"], "material": x["material"],
            "farbe": "#" + hexe[0].upper(), "oberflaeche": oberflaeche(x),
        }
        if len(hexe) > 1:
            e["farbe2"] = "#" + hexe[1].upper()
            if len(hexe) > 2:
                e["farben"] = ["#" + h.upper() for h in hexe]
        if x.get("extruder_temp"):
            e["duese"] = x["extruder_temp"]
        if x.get("bed_temp"):
            e["bett"] = x["bed_temp"]
        if x.get("density"):
            e["dichte"] = x["density"]
        if x.get("glow"):
            e["leuchtet"] = True
        beste[schl] = (rang, e)
    liste = sorted((e for _, e in beste.values()), key=lambda e: (e["hersteller"].lower(), e["material"], e["name"].lower()))
    ids = set()
    for e in liste:  # ids eindeutig halten
        i, k = e["id"], 2
        while e["id"] in ids:
            e["id"] = f"{i}-{k}"; k += 1
        ids.add(e["id"])
    ZIEL.parent.mkdir(exist_ok=True)
    ZIEL.write_text(json.dumps({
        "_quelle": "SpoolmanDB (github.com/Donkie/SpoolmanDB, MIT). Farbcodes aus der Community, nicht geprüft.",
        "stand": date.today().isoformat(), "filamente": liste}, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(liste)} Filamente von {len({e['hersteller'] for e in liste})} Herstellern → {ZIEL} "
          f"({ZIEL.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
