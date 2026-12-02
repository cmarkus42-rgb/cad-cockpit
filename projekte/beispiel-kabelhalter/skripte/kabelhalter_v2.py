"""Kabelhalter für die Tischkante, v2: klemmt, hat zwei Ösen und liest die Maße aus dem Messblatt.

Gegenüber v1 (Rückmeldung zu v1, siehe PROJEKT.md):
- Der untere Schenkel steigt zur Spitze um 0,8 mm an: die Klammer klemmt, statt lose zu sitzen (V2).
- Einlaufschrägen an beiden Spitzen, die Klammer lässt sich aufschieben.
- Zwei Ösen: eine für das dicke, eine für das dünne Kabel (V3).
- Außenkanten am Rücken gerundet.
- Tischdicke und Kabeldurchmesser kommen aus cockpit/messen/tisch.json; ohne eingetragenen Wert gilt die Annahme.

Aufruf (aus projekte/beispiel-kabelhalter): uv run skripte/kabelhalter_v2.py ausgabe/v2
"""
import json, sys
from pathlib import Path
import cadquery as cq

PROJEKT = Path(__file__).resolve().parent.parent
WAND = 3.0
TIEFE = 30.0
BREITE = 20.0
VORSPANNUNG = 0.8     # so viel enger ist das Maul an der Spitze
SPIEL = 0.3           # Luft am Rücken des Mauls


def masse():
    """Werte aus dem Messblatt; 'wert' wenn eingetragen, sonst 'annahme'."""
    blatt = json.loads((PROJEKT / "cockpit/messen/tisch.json").read_text(encoding="utf-8"))
    aus = {}
    for m in blatt["masse"]:
        wert = m.get("wert")
        aus[m["key"]] = float(wert) if wert not in (None, "") else float(m["annahme"])
    return aus


def klammer(tisch):
    t = tisch + SPIEL
    hoehe = t + 2 * WAND
    ende = TIEFE + WAND
    profil = [(0, 0), (ende, 0), (ende, WAND + VORSPANNUNG - 1.0), (ende - 2, WAND + VORSPANNUNG), (WAND, WAND),
              (WAND, WAND + t), (ende - 2, WAND + t), (ende, WAND + t + 1.0), (ende, hoehe), (0, hoehe)]
    koerper = cq.Workplane("XY").polyline(profil).close().extrude(BREITE)
    return koerper.edges("|Z").edges("<X").fillet(2.0), hoehe


def oese(x, sockel, kabel):
    """Ring auf der Oberseite, oben offen; der Spalt ist 1,5 mm enger als das Kabel, die Kanten des Spalts sind gebrochen."""
    r = kabel / 2 + 0.4
    R = r + WAND
    mitte = (x + R, sockel + r)
    spalt = kabel - 1.5
    ring = cq.Workplane("XY").moveTo(*mitte).circle(R).extrude(BREITE)
    loch = cq.Workplane("XY").moveTo(*mitte).circle(r).extrude(BREITE)
    schlitz = cq.Workplane("XY").moveTo(mitte[0] - spalt / 2, mitte[1]).rect(spalt, R + 1, centered=False).extrude(BREITE)
    trichter = (cq.Workplane("XY").polyline([(mitte[0] - spalt / 2, mitte[1] + R - 1.5), (mitte[0] + spalt / 2, mitte[1] + R - 1.5),
                                             (mitte[0] + spalt / 2 + 1.5, mitte[1] + R + 0.1), (mitte[0] - spalt / 2 - 1.5, mitte[1] + R + 0.1)])
                .close().extrude(BREITE))
    return ring.cut(loch).cut(schlitz).cut(trichter), 2 * R


def main(ziel):
    m = masse()
    koerper, hoehe = klammer(m["a"])
    dick, breite_dick = oese(1.0, hoehe, m["b"])
    duenn, _ = oese(1.0 + breite_dick - WAND, hoehe, m["c"])      # die Ösen teilen sich eine Wand
    teil = koerper.union(dick).union(duenn)
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(teil, str(ziel / "kabelhalter.stl"), tolerance=0.02, angularTolerance=0.1)
    print(f"ok {ziel / 'kabelhalter.stl'}  Tisch {m['a']}  Kabel {m['b']} und {m['c']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ausgabe/v2")
