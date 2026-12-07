"""Prüft ein STL vor der Übergabe: dicht, Körper, Durchbrüche (Genus), dünne Wände, Passung zu Nachbarteilen.

    uv run werkzeuge/pruefen.py projekte/beispiel-kabelhalter/ausgabe/v2/kabelhalter.stl
        --erwartet 3        # so viele gewollte Durchbrüche (Ladeschlitz, Stiftlöcher …); mehr = Alarm
        --wand 1.2          # Mindestwand in mm
        --zeigen            # dünne und enge Stellen als Claude-Markierungen ins Cockpit (cockpit/ansicht.json)
        --gegen deckel.stl  # Passung zu Nachbarteilen (eines oder mehrere), beide in Einbaulage gebaut
        --spalt 0.3         # Mindestspalt in mm: engere Stellen = Alarm (ohne --spalt nur Bericht)
        --nah 1.0           # bis zu diesem Abstand zählt Fläche zur Passzone

Genus = Anzahl der Henkel/Durchgänge im Körper. Ein Kanal, der die Außenhaut durchstößt, erhöht ihn.
Wandstärke: von Oberflächenpunkten nach innen gestrahlt, Abstand bis zur nächsten Fläche, höchstens --strahl mm (30);
dickere Stellen zählen als „über 30“. Gestrahlt wird abschnittweise (je --schritt mm), so bleibt die Zahl der geprüften
Dreiecke je Strahl klein und der Speicher begrenzt, auch bei großen Netzen.

Große Netze: über 5 Mio. Dreiecken bricht die Prüfung ab, außer mit --gross. Ein Wächter beendet den Lauf, wenn der
Prozess mehr als --speicher GB (12) belegt; der Rechner wird von mehreren Sitzungen geteilt.
Passung (--gegen): Durchdringung als Schnittkörper (Volumen, Tiefe; immer Alarm), Spalt als genauer Abstand von
Punkten der einen Oberfläche zur anderen, in beide Richtungen. Flächen, die aufliegen (Abstand unter 0,01 mm),
zählen als Auflage und nicht als zu enger Spalt; gezählt wird nur Fläche, die dem anderen Teil zugewandt ist. Gemessen werden die Netze: an grob geteilten Rundungen ist der
Spalt kleiner als das Nennmaß (Sehnenfehler), die Rundung also fein genug teilen.
"""
import argparse, json, os, resource, sys, threading, time
from datetime import datetime
from pathlib import Path
import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from netz import zaehle_dreiecke

GROSS = 5_000_000   # Dreiecke: darüber nur mit --gross (4,6 Mio. ~27 s, 5 GB; 07.12.)
PAARE = 3_000_000   # Strahl-Dreieck-Paare je Rechenschritt (~0,5 GB)
AUFLAGE = 0.01      # mm: darunter liegen Flächen aufeinander
EINDRINGEN = 0.01   # mm: tiefer gilt als Durchdringung


def waechter(grenze_gb):
    """Beendet den Prozess, sobald sein Speicher die Grenze überschreitet (macOS kennt kein wirksames ulimit -v)."""
    grenze = grenze_gb * 1e9
    teiler = 1 if sys.platform == "darwin" else 1024      # ru_maxrss: macOS Byte, Linux KiB

    def lauf():
        while True:
            if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * teiler > grenze:
                print(f"ABBRUCH: Speicher über {grenze_gb:g} GB (--speicher). Netz zu groß für diese Prüfung: "
                      f"gröbere Fassung oder Ausschnitt prüfen.", flush=True)
                os._exit(3)
            time.sleep(0.1)
    threading.Thread(target=lauf, daemon=True).start()


def wanddicke(m, start, richtung, laenge=30.0, schritt=3.0):
    """Abstand von start entlang richtung bis zur ersten Fläche von m, höchstens laenge (sonst inf).
    Abschnittweise: je Abschnitt nur die Dreiecke, deren Hüllquader den Hüllquader des Abschnitts schneidet."""
    tree, tri = m.triangles_tree, m.triangles
    v0 = tri[:, 0]
    e1, e2 = tri[:, 1] - v0, tri[:, 2] - v0
    t_best = np.full(len(start), np.inf)
    offen = np.arange(len(start))

    def treffe(r, f, b):
        """Möller–Trumbore für die Paare (Strahl r aus offen, Dreieck f); kürzester Treffer bis b."""
        o, d = start[offen[r]], richtung[offen[r]]
        pv = np.cross(d, e2[f])
        det = (e1[f] * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.divide(1.0, det, out=np.zeros_like(det), where=ok)
        tv = o - v0[f]
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, e1[f])
        v = (d * qv).sum(1) * inv
        t = (e2[f] * qv).sum(1) * inv
        hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9) & (t <= b)
        if hit.any():
            np.minimum.at(t_best, offen[r[hit]], t[hit])

    a = 0.0
    while len(offen) and a < laenge:
        b = min(a + schritt, laenge)
        p0, p1 = start[offen] + richtung[offen] * a, start[offen] + richtung[offen] * b
        lo, hi = np.minimum(p0, p1) - 1e-4, np.maximum(p0, p1) + 1e-4
        for g0 in range(0, len(offen), 5000):        # Strahlen in Gruppen, damit die Kandidatenliste klein bleibt
            ids, cnt = tree.intersection_v(lo[g0:g0 + 5000], hi[g0:g0 + 5000])
            strahl = np.repeat(np.arange(g0, g0 + len(cnt)), cnt.astype(np.int64))
            ids = ids.astype(np.int64)
            for s0 in range(0, len(ids), PAARE):
                treffe(strahl[s0:s0 + PAARE], ids[s0:s0 + PAARE], b)
        offen = offen[~np.isfinite(t_best[offen])]
        a = b
    return t_best


def buendeln(pts, wert, idx, abstand=8.0):
    """Fasst auffällige Proben zu Stellen zusammen: je Stelle die mit dem kleinsten Wert, dazu die Zahl der Proben."""
    stellen = []
    for i in sorted(idx, key=lambda i: wert[i]):
        if all(np.linalg.norm(pts[i] - pts[j]) > abstand for j, _ in stellen):
            stellen.append((i, int((np.linalg.norm(pts[idx] - pts[i], axis=1) < abstand).sum())))
    return stellen


def ausschnitt(m, lo, hi):
    """Dreiecke von m, deren Hüllquader den Quader lo..hi schneidet."""
    t = m.triangles
    f = np.where((t.min(axis=1) <= hi).all(axis=1) & (t.max(axis=1) >= lo).all(axis=1))[0]
    return m.submesh([f], append=True, repair=False) if len(f) else None


def abstand(pts, m, normalen=None):
    """Genauer Abstand der Punkte zum Netz m. Mit Normalen dazu, ob die Fläche am Punkt dem Netz zugewandt ist."""
    d = np.empty(len(pts))
    zu = np.ones(len(pts), bool)
    for s0 in range(0, len(pts), 2000):
        sl = slice(s0, s0 + 2000)
        nah, d[sl], _ = trimesh.proximity.closest_point(m, pts[sl])
        if normalen is not None:
            cos = np.abs(((nah - pts[sl]) * normalen[sl]).sum(axis=1)) / np.maximum(d[sl], 1e-9)
            zu[sl] = cos > 0.5
    return d if normalen is None else (d, zu)


def proben(m, anzahl):
    p, f = trimesh.sample.sample_surface(m, anzahl, seed=1)
    return np.vstack([p, m.vertices]), np.vstack([m.face_normals[f], m.vertex_normals])


def passung(a, b, name, nah, spalt, anzahl):
    """Durchdringung und Spalt zwischen den Netzen a und b. Gibt (Alarme, Punkte fürs Cockpit) zurück."""
    alarm, punkte = [], []
    print(f"  Passung zu {name}:")
    if (a.bounds[0] > b.bounds[1] + nah).any() or (b.bounds[0] > a.bounds[1] + nah).any():
        print(f"    weiter als {nah} mm auseinander")
        return alarm, punkte

    # Durchdringung
    if a.is_watertight and b.is_watertight:
        try:
            schnitt = trimesh.boolean.intersection([a, b], engine="manifold")
        except Exception as e:
            schnitt = None
            print(f"    Durchdringung nicht berechenbar: {e}")
        with np.errstate(all="ignore"):
            vol = float(schnitt.volume) if schnitt is not None and len(schnitt.faces) else 0.0
        if vol > 1e-6:
            tief = 0.0
            for k in schnitt.split(only_watertight=False):
                t = np.maximum(abstand(k.vertices, a), abstand(k.vertices, b))
                i = int(t.argmax())
                if t[i] > EINDRINGEN:
                    punkte.append((k.vertices[i], f"-{t[i]:.2f}", float(t[i]), abs(float(k.volume))))
                tief = max(tief, float(t[i]))
            if tief > EINDRINGEN:
                punkte.sort(key=lambda p: -p[2])
                print(f"    DURCHDRINGUNG: {vol:.2f} mm³, bis {tief:.2f} mm tief, {len(punkte)} Stellen:")
                for pos, _, t, vol in punkte[:12]:
                    print(f"      {t:.2f} mm tief  bei x {pos[0]:.1f}  y {pos[1]:.1f}  z {pos[2]:.1f}   ({vol:.2f} mm³)")
                alarm.append(f"durchdringt {name} bis {tief:.2f} mm")
            else:
                print("    Durchdringung: keine")
        else:
            print("    Durchdringung: keine")
    else:
        print("    Durchdringung nicht geprüft (ein Teil ist nicht dicht)")
    punkte = [(p[0], p[1]) for p in punkte[:10]]

    # Spalt: Punkte jeder Oberfläche im Bereich des anderen Teils, genauer Abstand zu dessen Netz
    lo, hi = np.maximum(a.bounds[0], b.bounds[0]) - nah, np.minimum(a.bounds[1], b.bounds[1]) + nah
    sa, sb = ausschnitt(a, lo, hi), ausschnitt(b, lo, hi)
    if sa is None or sb is None:
        print(f"    weiter als {nah} mm auseinander")
        return alarm, punkte
    (pa, na), (pb, nb) = proben(sa, anzahl), proben(sb, anzahl)
    pts = np.vstack([pa, pb])
    (da, za), (db, zb) = abstand(pa, sb, na), abstand(pb, sa, nb)
    d, zu = np.concatenate([da, db]), np.concatenate([za, zb])
    # Neben einer Auflage liegt Fläche schräg zur Kante des anderen Teils: das ist kein Spalt
    zone = (d <= nah) & (zu | (d < AUFLAGE))
    if not zone.any():
        print(f"    weiter als {nah} mm auseinander (kleinster Abstand {d.min():.2f} mm)")
        return alarm, punkte
    auf = zone & (d < AUFLAGE)
    luft = zone & ~auf
    print(f"    Passzone (bis {nah} mm): {zone.sum()} Proben, davon Auflage {100 * auf.sum() / zone.sum():.0f} %")
    if luft.any():
        q = np.percentile(d[luft], [5, 50])
        print(f"    Spalt: min {d[luft].min():.2f}  5% {q[0]:.2f}  Median {q[1]:.2f} mm")
    if spalt is not None:
        eng = np.where(luft & (d < spalt))[0]
        if len(eng):
            stellen = buendeln(pts, d, eng, abstand=5.0)
            print(f"    enger als {spalt} mm: {len(eng)} Proben, {len(stellen)} Stellen:")
            for i, anz in stellen[:12]:
                x, y, z = pts[i]
                print(f"      {d[i]:.2f} mm  bei x {x:.1f}  y {y:.1f}  z {z:.1f}   ({anz} Proben)")
            punkte += [(pts[i], f"{d[i]:.2f}") for i, _ in stellen[:10]]
            alarm.append(f"Spalt zu {name} {d[eng].min():.2f} mm, kleiner als {spalt}")
    return alarm, punkte


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stl")
    ap.add_argument("--erwartet", type=int)
    ap.add_argument("--wand", type=float, default=1.2)
    ap.add_argument("--proben", type=int, default=30000)
    ap.add_argument("--zeigen", action="store_true")
    ap.add_argument("--gegen", nargs="+", default=[], metavar="STL")
    ap.add_argument("--spalt", type=float)
    ap.add_argument("--nah", type=float, default=1.0)
    ap.add_argument("--strahl", type=float, default=30.0, help="Wandstärke höchstens so weit messen (mm)")
    ap.add_argument("--gross", action="store_true", help=f"auch Netze über {GROSS:,} Dreiecken prüfen".replace(",", "."))
    ap.add_argument("--speicher", type=float, default=12.0, help="Abbruch über so viel GB Speicher")
    a = ap.parse_args()
    waechter(a.speicher)
    pfad = Path(a.stl).resolve()
    for f in [pfad] + [Path(g) if Path(g).exists() else pfad.parent / g for g in a.gegen]:
        n = zaehle_dreiecke(f) if f.exists() else None
        if n and n > GROSS and not a.gross:
            tsd = lambda z: f"{z:,}".replace(",", ".")
            sys.exit(f"{f.name}: {tsd(n)} Dreiecke, über {tsd(GROSS)}. Ohne Feinstruktur prüfen (glatte Fassung) oder "
                     f"bewusst mit --gross (braucht viel Zeit und Speicher, Grenze --speicher {a.speicher:g} GB).")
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
    dicke = wanddicke(m, pts - n * 0.02, -n, a.strahl) + 0.02
    ok = np.isfinite(dicke)
    q = np.percentile(dicke[ok], [1, 5, 50])
    weit = (~ok).sum()
    print(f"  Wand: min {dicke[ok].min():.2f}  1% {q[0]:.2f}  5% {q[1]:.2f}  Median {q[2]:.2f} mm"
          + (f"   (über {a.strahl:g} mm oder offen: {100 * weit / len(dicke):.0f} % der Proben)" if weit else ""))
    duenn = np.where(ok & (dicke < a.wand))[0]
    stellen = []
    if len(duenn):
        stellen = buendeln(pts, dicke, duenn)
        print(f"  dünner als {a.wand} mm: {len(duenn)} Proben, {len(stellen)} Stellen:")
        for i, anz in stellen[:12]:
            x, y, z = pts[i]
            print(f"    {dicke[i]:.2f} mm  bei x {x:.1f}  y {y:.1f}  z {z:.1f}   ({anz} Proben)")
        alarm.append(f"{len(stellen)} Stellen dünner als {a.wand} mm")

    marken = [(pts[i], f"{dicke[i]:.1f}") for i, _ in stellen[:20]]
    for g in a.gegen:
        gp = Path(g) if Path(g).exists() else pfad.parent / g
        b = trimesh.load(gp, force="mesh")
        b.merge_vertices()
        al, pu = passung(m, b, gp.name, a.nah, a.spalt, a.proben)
        alarm += al
        marken += pu

    if a.zeigen:
        projekt = next((p for p in pfad.parents if p.parent.name == "projekte"), None)
        if projekt:
            version = pfad.parent.name
            ziel = projekt / "cockpit" / "ansicht.json"
            ziel.parent.mkdir(parents=True, exist_ok=True)
            json.dump({
                "zeit": datetime.now().isoformat(timespec="seconds"),
                "version": version, "teile": [pfad.name] + [Path(g).name for g in a.gegen], "modus": "ton", "ansicht": "schraeg",
                "notiz": f"Prüfung {pfad.name}: " + ("; ".join(alarm) if alarm else "ohne Befund"),
                "punkte": [{"pos": [round(float(c), 2) for c in pos], "text": text} for pos, text in marken],
            }, open(ziel, "w"), ensure_ascii=False, indent=1)
            print(f"  -> {ziel}")
    print("BEFUND: " + ("; ".join(alarm) if alarm else "ok"))
    sys.exit(1 if alarm else 0)


if __name__ == "__main__":
    main()
