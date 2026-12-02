"""Kabelhalter für die Tischkante, v1: Klammer mit einer Öse für ein Kabel.

Die Klammer wird von vorn auf die Tischplatte geschoben, das Kabel von oben in die Öse gedrückt.
Gebaut wird liegend, so wie gedruckt wird: das Profil liegt in x/y, die Breite geht nach z. Ohne Stützen.

Aufruf (aus projekte/beispiel-kabelhalter): uv run skripte/kabelhalter_v1.py ausgabe/v1
"""
import sys
from pathlib import Path
import cadquery as cq

TISCH = 25.0      # Dicke der Tischplatte (Annahme, siehe Messblatt „tisch“)
KABEL = 6.0       # Durchmesser des Kabels (Annahme)
WAND = 3.0
TIEFE = 30.0      # so weit greift die Klammer auf die Platte
BREITE = 20.0


def klammer():
    hoehe = TISCH + 2 * WAND
    aussen = cq.Workplane("XY").rect(TIEFE + WAND, hoehe, centered=False).extrude(BREITE)
    maul = cq.Workplane("XY").moveTo(WAND, WAND).rect(TIEFE, TISCH, centered=False).extrude(BREITE)
    return aussen.cut(maul), hoehe


def oese(x, sockel, kabel):
    """Ring auf der Oberseite, oben offen; der Spalt ist 1,5 mm enger als das Kabel, es rastet ein."""
    r = kabel / 2 + 0.4
    R = r + WAND
    mitte = (x + R, sockel + r)
    ring = cq.Workplane("XY").moveTo(*mitte).circle(R).extrude(BREITE)
    loch = cq.Workplane("XY").moveTo(*mitte).circle(r).extrude(BREITE)
    spalt = cq.Workplane("XY").moveTo(mitte[0] - (kabel - 1.5) / 2, mitte[1]).rect(kabel - 1.5, R + 1, centered=False).extrude(BREITE)
    return ring.cut(loch).cut(spalt), 2 * R


def main(ziel):
    koerper, hoehe = klammer()
    ring, _ = oese(0, hoehe, KABEL)
    teil = koerper.union(ring)
    ziel = Path(ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(teil, str(ziel / "kabelhalter.stl"), tolerance=0.02, angularTolerance=0.1)
    print(f"ok {ziel / 'kabelhalter.stl'}  Tisch {TISCH}  Kabel {KABEL}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ausgabe/v1")
