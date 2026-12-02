"""Prüft ein STL vor der Übergabe: dicht, Körper, Durchbrüche (Genus), dünne Wände.

    uv run werkzeuge/pruefen.py projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl
        --erwartet 3        # so viele gewollte Durchbrüche (Ladeschlitz, Stiftlöcher …); mehr = Alarm
        --wand 1.2          # Mindestwand in mm
        --zeigen            # dünne Stellen als Claude-Markierungen ins Cockpit (cockpit/ansicht.json)

Genus = Anzahl der Henkel/Durchgänge im Körper. Ein Kanal, der die Außenhaut durchstößt, erhöht ihn.
Wandstärke: von Oberflächenpunkten nach innen gestrahlt, Abstand bis zur nächsten Fläche.
"""
import argparse, json, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import trimesh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--erwartet", type=int)
    ap.add_argument("--wand", type=float, default=1.2)
    ap.add_argument("--proben", type=int, default=30000)
    ap.add_argument("--zeigen", action="store_true")
    a = ap.parse_args()
    pfad = Path(a.stl).resolve()
    m = trimesh.load(pfad, force="mesh")
    m.merge_vertices()
    alarm = []
    print(f"{pfad.name}: {len(m.faces)} Dreiecke, {' x '.join(f'{v:.1f}' for v in m.extents)} mm")
    print(f"  dicht: {'ja' if m.is_watertight else 'NEIN'}   Volumen: {m.volume/1000:.1f} cm³" if m.is_watertight else "  dicht: NEIN")
    if not m.is_watertight:
        alarm.append("nicht wasserdicht")
    koerper = m.split(only_watertight=False)
    gen = []
    for k in koerper:
        gen.append(int(round((2 - k.euler_number) / 2)))
    print(f"  Körper: {len(koerper)}   Genus je Körper: {gen}")
    if a.erwartet is not None and sum(gen) != a.erwartet:
        alarm.append(f"Durchbrüche {sum(gen)} statt erwartet {a.erwartet}")

    # Wandstärke
    pts, fi = trimesh.sample.sample_surface_even(m, a.proben, seed=1) if hasattr(trimesh.sample, "sample_surface_even") else trimesh.sample.sample_surface(m, a.proben)
    n = m.face_normals[fi]
    start = pts - n * 0.02
    dicke = np.full(len(pts), np.inf)
    for s0 in range(0, len(pts), 1500):          # stapelweise, sonst läuft der Speicher voll
        sl = slice(s0, s0 + 1500)
        loc, ri, ti = m.ray.intersects_location(start[sl], -n[sl], multiple_hits=False)
        dicke[s0 + ri] = np.linalg.norm(loc - start[sl][ri], axis=1) + 0.02
    ok = np.isfinite(dicke)
    q = np.percentile(dicke[ok], [1, 5, 50])
    print(f"  Wand: min {dicke[ok].min():.2f}  1% {q[0]:.2f}  5% {q[1]:.2f}  Median {q[2]:.2f} mm")
    duenn = np.where(ok & (dicke < a.wand))[0]
    stellen = []
    if len(duenn):
        # grob bündeln (5-mm-Raster), dünnste Stelle je Bündel
        schluessel = np.floor(pts[duenn] / 5).astype(int)
        buendel = {}
        for i, s in zip(duenn, map(tuple, schluessel)):
            if s not in buendel or dicke[i] < dicke[buendel[s]]:
                buendel[s] = i
        # benachbarte Raster zusammenfassen
        sortiert = sorted(buendel.values(), key=lambda i: dicke[i])
        for i in sortiert:
            if all(np.linalg.norm(pts[i] - pts[j]) > 8 for j, _ in stellen):
                stellen.append((i, int((np.linalg.norm(pts[duenn] - pts[i], axis=1) < 8).sum())))
        print(f"  dünner als {a.wand} mm: {len(duenn)} Proben, {len(stellen)} Stellen:")
        for i, anz in stellen[:12]:
            x, y, z = pts[i]
            print(f"    {dicke[i]:.2f} mm  bei x {x:.1f}  y {y:.1f}  z {z:.1f}   ({anz} Proben)")
        alarm.append(f"{len(stellen)} Stellen dünner als {a.wand} mm")

    if a.zeigen:
        projekt = next((p for p in pfad.parents if p.parent.name == "projekte"), None)
        if projekt:
            version = pfad.parent.name
            ziel = projekt / "cockpit" / "ansicht.json"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            json.dump({
                "zeit": datetime.now().isoformat(timespec="seconds"),
                "version": version, "teile": [pfad.name], "modus": "ton", "ansicht": "schraeg",
                "notiz": f"Prüfung {pfad.name}: " + ("; ".join(alarm) if alarm else "ohne Befund"),
                "punkte": [{"pos": [round(float(c), 2) for c in pts[i]], "text": f"{dicke[i]:.1f}"} for i, _ in stellen[:20]],
            }, open(ziel, "w"), ensure_ascii=False, indent=1)
            print(f"  -> {ziel}")
    print("BEFUND: " + ("; ".join(alarm) if alarm else "ok"))
    sys.exit(1 if alarm else 0)


if __name__ == "__main__":
    main()
