"""Netze aus STL schnell lesen und für das Cockpit indiziert ablegen.

    uv run werkzeuge/netz.py <teil.stl> <ziel.netz> [--winkel 32]      # einmal umwandeln (das macht der Cockpit-Server)
    uv run werkzeuge/netz.py <teil.stl> --info                           # Dreiecke, Eckpunkte, Dauer

Eine STL speichert jedes Dreieck mit drei eigenen Eckpunkten (50 Byte je Dreieck). Der Browser musste daraus früher
die gemeinsamen Eckpunkte über Textschlüssel suchen, bei 10 Mio. Dreiecken 50 s und 2,4 GB. Hier geschieht das einmal
mit numpy, das Ergebnis liegt im Cache und der Browser rechnet nur noch die Normalen (computeVertexNormals).

Echte Kanten bleiben scharf: Eckpunkte werden an Kanten geteilt, deren Flächen mehr als --winkel Grad (32) gegeneinander
geknickt sind (Gewinde, Fugen, Kammerwände). Um einen Eckpunkt herum gehören die Ecken der Dreiecke zusammen, die über
eine glatte Kante benachbart sind; jede solche Gruppe wird ein eigener Eckpunkt.

Format .netz (little endian):  "CNTZ"  u32 Version (1 oder 2)  u32 Eckpunkte  u32 Indizes  f32[6] Hüllquader
                               f32[3·Eckpunkte] Lage  u32[Indizes] Dreiecke
                               Version 2 dazu: u8[Eckpunkte] Stärke der Struktur (aus <teil>.struktur.u8, s. struktur.py)
"""
import argparse, struct, sys, time
from pathlib import Path
import numpy as np

KOPF = struct.Struct("<4sIII6f")
VERSION = 2


def lies_stl(pfad):
    """Dreiecke einer STL als float32-Feld (n, 3, 3). Binär direkt aus der Datei, ASCII über trimesh."""
    pfad = Path(pfad)
    groesse = pfad.stat().st_size
    with open(pfad, "rb") as f:
        kopf = f.read(84)
    if len(kopf) == 84:
        n = struct.unpack_from("<I", kopf, 80)[0]
        if 84 + 50 * n == groesse:
            typ = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            return np.fromfile(pfad, dtype=typ, count=n, offset=84)["v"].copy()
    import trimesh
    m = trimesh.load(pfad, force="mesh")
    return m.triangles.astype(np.float32)


def zaehle_dreiecke(pfad):
    """Dreieckszahl ohne die Datei zu laden (binär: aus dem Kopf; ASCII: None)."""
    pfad = Path(pfad)
    with open(pfad, "rb") as f:
        kopf = f.read(84)
    if len(kopf) == 84:
        n = struct.unpack_from("<I", kopf, 80)[0]
        if 84 + 50 * n == pfad.stat().st_size:
            return n
    return None


def indiziere(tri, winkel=32.0):
    """(n,3,3) Dreiecke -> (Lage (m,3) float32, Dreiecke (n,3) uint32, Ecke je Eckpunkt (m,)), Eckpunkte an scharfen
    Kanten geteilt. „Ecke je Eckpunkt“ ist eine Ecke im Feld der STL (Dreieck·3 + k), aus der der Eckpunkt stammt."""
    n = len(tri)
    ecken = tri.reshape(-1, 3)
    # gleiche Lage = gleicher Eckpunkt (bitgenau, wie in der STL gespeichert)
    _, ecke_v = np.unique(np.ascontiguousarray(ecken).view(np.dtype((np.void, 12))).ravel(), return_inverse=True)
    F = ecke_v.reshape(n, 3).astype(np.int64)
    del ecke_v

    # Flächennormalen
    t64 = tri.astype(np.float64)
    fn = np.cross(t64[:, 1] - t64[:, 0], t64[:, 2] - t64[:, 0])
    del t64
    laenge = np.linalg.norm(fn, axis=1)
    entartet = laenge < 1e-12
    fn /= np.where(entartet, 1, laenge)[:, None]

    # Halbkanten a->b; das Gegenstück im Nachbardreieck läuft b->a
    a = F.ravel()
    b = F[:, [1, 2, 0]].ravel()
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    schl = lo * (F.max() + 1) + hi
    del lo, hi
    ord_ = np.argsort(schl, kind="stable")
    s = schl[ord_]
    del schl
    # nur Kanten mit genau zwei Halbkanten (sauber verbunden); alles andere bleibt getrennt
    gleich = s[1:] == s[:-1]
    paar = np.where(gleich & np.r_[True, ~gleich[:-1]] & np.r_[~gleich[1:], True])[0]
    del s, gleich
    h1, h2 = ord_[paar], ord_[paar + 1]
    del ord_, paar
    gegen = (a[h1] == b[h2]) & (b[h1] == a[h2])          # gleich ausgerichtet = Netz gedreht, nicht glätten
    f1, f2 = h1 // 3, h2 // 3
    glatt = gegen & ((fn[f1] * fn[f2]).sum(axis=1) >= np.cos(np.radians(winkel)))
    glatt |= gegen & (entartet[f1] | entartet[f2])
    h1, h2 = h1[glatt], h2[glatt]
    del f1, f2, glatt, gegen, a, b, fn
    # Ecke von h = (f, k) am Anfang: f*3+k, am Ende: f*3+(k+1)%3
    ende = lambda h: h - h % 3 + (h % 3 + 1) % 3
    von = np.concatenate([h1, ende(h1)])
    nach = np.concatenate([ende(h2), h2])
    del h1, h2

    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    g = coo_matrix((np.ones(len(von), np.int8), (von, nach)), shape=(3 * n, 3 * n)).tocsr()
    del von, nach
    _, gruppe = connected_components(g, directed=False)
    del g
    # Gruppen nach erstem Auftreten nummerieren (hält benachbarte Dreiecke im Speicher nah beieinander)
    _, erste_idx, inv = np.unique(gruppe, return_index=True, return_inverse=True)
    rang = np.empty(len(erste_idx), np.int64)
    rang[np.argsort(erste_idx, kind="stable")] = np.arange(len(erste_idx))
    neu = rang[inv]
    herkunft = erste_idx[np.argsort(rang)]
    return ecken[herkunft].astype(np.float32), neu.reshape(n, 3).astype(np.uint32), herkunft


def schreibe(ziel, lage, dreiecke, staerke=None):
    ziel = Path(ziel)
    lo, hi = lage.min(axis=0), lage.max(axis=0)
    tmp = ziel.with_name(ziel.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(KOPF.pack(b"CNTZ", 2 if staerke is not None else 1, len(lage), dreiecke.size, *lo, *hi))
        f.write(np.ascontiguousarray(lage, "<f4").tobytes())
        f.write(np.ascontiguousarray(dreiecke, "<u4").tobytes())
        if staerke is not None:
            f.write(np.asarray(staerke, np.uint8).tobytes())
    tmp.replace(ziel)


def staerke_datei(stl):
    """<teil>.struktur.u8 neben der STL, wenn es eine Strukturbeschreibung gibt (struktur.py)."""
    import json
    j = Path(stl).with_suffix(".struktur.json")
    if not j.is_file():
        return None
    u8 = j.parent / json.loads(j.read_text()).get("staerke", "")
    return u8 if u8.is_file() else None


def lies(pfad):
    """.netz -> (Lage, Dreiecke)"""
    with open(pfad, "rb") as f:
        magie, ver, nv, ni, *_ = KOPF.unpack(f.read(KOPF.size))
        if magie != b"CNTZ" or ver not in (1, 2):
            raise ValueError(f"{pfad}: kein .netz")
        lage = np.fromfile(f, "<f4", nv * 3).reshape(-1, 3)
        dreiecke = np.fromfile(f, "<u4", ni).reshape(-1, 3)
    return lage, dreiecke


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stl")
    ap.add_argument("ziel", nargs="?")
    ap.add_argument("--winkel", type=float, default=32.0)
    ap.add_argument("--info", action="store_true")
    a = ap.parse_args()
    t = time.time()
    tri = lies_stl(a.stl)
    t1 = time.time()
    lage, dreiecke, herkunft = indiziere(tri, a.winkel)
    t2 = time.time()
    staerke = None
    u8 = staerke_datei(a.stl)
    if u8 is not None:
        s = np.fromfile(u8, np.uint8)
        if len(s) == tri.shape[0] * 3:
            staerke = s[herkunft]
        else:
            print(f"{u8.name}: {len(s)} Werte statt {tri.shape[0] * 3}, Struktur nicht übernommen", file=sys.stderr)
    if a.ziel:
        schreibe(a.ziel, lage, dreiecke, staerke)
    print(f"{Path(a.stl).name}: {len(tri)} Dreiecke, {len(lage)} Eckpunkte "
          f"(lesen {t1 - t:.1f} s, indizieren {t2 - t1:.1f} s, schreiben {time.time() - t2:.1f} s)", file=sys.stderr)


if __name__ == "__main__":
    main()
