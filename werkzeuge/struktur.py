"""Feine Oberflächenstruktur als Formel: einmal für das Druckteil (Punkte verschieben), einmal für das Cockpit (Shader).

Ein Netz mit feiner Struktur hat schnell zehn Millionen Dreiecke. Für Ansicht und Prüfung genügt der glatte Körper; die
Struktur steht daneben als kleine Beschreibung, und das Cockpit zeichnet sie als Normalenstörung aus derselben Formel.
Das Druckteil mit echter Struktur entsteht nur, wenn es geschnitten werden soll.

Dateien neben <teil>.stl (glatt):
  <teil>.struktur.json   Art und Parameter (hier: Wellen = Summe von Sinuswellen in Weltkoordinaten), Versatz
  <teil>.struktur.u8     Stärke 0…255 je Dreiecksecke, in der Reihenfolge der Dreiecke im STL (Maske, Ränder weich)

Formel „wellen“ (wellige, organische Haut):
  q = p − versatz;  s_i = sin(k_i·q·f_i + φ_i);  h = amp/√(n/2) · Σ (1 − 2·√(s_i² + ε²))
  Oberfläche liegt um h·Stärke entlang der Normalen nach innen.  Gegenstück im Shader: werkzeuge/cockpit/web/app.js
  (strukturShader); Vergleich der beiden im Bild: uv run werkzeuge/struktur.py vergleich (siehe dort).
"""
import json
from pathlib import Path
import numpy as np


def wellen_parameter(anzahl, l0, l1, amp, saat, eps=0.15):
    """Zufällige Richtungen, Wellenlängen l0…l1 und Phasen, fest durch saat."""
    rng = np.random.default_rng(saat)
    k = rng.normal(size=(anzahl, 3)); k /= np.linalg.norm(k, axis=1)[:, None]
    f = 2 * np.pi / rng.uniform(l0, l1, anzahl)
    ph = rng.uniform(0, 2 * np.pi, anzahl)
    return {"art": "wellen", "k": k.tolist(), "f": f.tolist(), "ph": ph.tolist(), "amp": amp, "eps": eps,
            "quelle": {"anzahl": anzahl, "l0": l0, "l1": l1, "amp": amp, "saat": saat}}


def wellen_wert(p, par, versatz=(0, 0, 0)):
    """h(p) in mm; positiv = Oberfläche nach innen."""
    k, f, ph = np.asarray(par["k"]), np.asarray(par["f"]), np.asarray(par["ph"])
    kf = (k * f[:, None]).T
    eps, norm = par["eps"], par["amp"] / np.sqrt(len(f) / 2)
    q = np.asarray(p, float) - np.asarray(versatz, float)
    out = np.empty(len(q))
    for i in range(0, len(q), 500_000):                  # stückweise, sonst Millionen × n im Speicher
        w = np.sin(q[i:i + 500_000] @ kf + ph)
        out[i:i + 500_000] = (1 - 2 * np.sqrt(w * w + eps ** 2)).sum(1) * norm
    return out


def schreibe(stl, par, staerke_ecke, versatz=(0, 0, 0)):
    """Beschreibung und Stärke je Ecke neben die (glatte) STL legen."""
    stl = Path(stl)
    d = dict(par, versatz=[float(v) for v in versatz], staerke=stl.name.removesuffix(".stl") + ".struktur.u8")
    stl.with_suffix(".struktur.json").write_text(json.dumps(d, indent=1))
    (stl.parent / d["staerke"]).write_bytes(np.clip(np.round(np.asarray(staerke_ecke) * 255), 0, 255).astype(np.uint8).tobytes())


def lies(stl):
    """(Beschreibung, Stärke je Ecke 0…1) oder None."""
    stl = Path(stl)
    j = stl.with_suffix(".struktur.json")
    if not j.is_file():
        return None
    d = json.loads(j.read_text())
    u8 = stl.parent / d.get("staerke", "")
    s = np.fromfile(u8, np.uint8).astype(np.float32) / 255 if u8.is_file() else None
    return d, s


def vergleich():
    """Druckteil (echte Struktur) und glattes Teil mit Shader aus derselben Nahansicht rendern und die Helligkeit
    vergleichen. Aufruf: uv run werkzeuge/struktur.py vergleich <projekt> <version> <teil> <druck-version>"""
    import sys, subprocess
    _, _, projekt, version, teil, druck = sys.argv[:6]
    wurzel = Path(__file__).resolve().parent.parent
    bilder = []
    for v in (version, druck):
        r = subprocess.run([sys.executable, str(wurzel / "werkzeuge/render.py"), projekt, v, "-a", "schraeg", "-m", "ton",
                            "--teile", teil, "--kein-bogen", *sys.argv[6:]], capture_output=True, text=True)
        bilder.append(r.stdout.strip().splitlines()[-1])
    from PIL import Image
    a, b = (np.asarray(Image.open(x).convert("L"), float) for x in bilder)
    h, w = a.shape
    a, b = a[h // 4: 3 * h // 4, w // 4: 3 * w // 4], b[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
    hp = lambda x: x - np.asarray(Image.fromarray(x.astype(np.uint8)).resize((x.shape[1] // 8, x.shape[0] // 8)).resize(x.shape[::-1]), float)
    ka, kb = hp(a), hp(b)
    r = (ka * kb).sum() / np.sqrt((ka * ka).sum() * (kb * kb).sum())
    print(f"Feinstruktur-Korrelation (Mitte, Hochpass): {r:.2f}  (1 = gleich, 0 = unabhängig)")
    print("\n".join(bilder))


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["vergleich"]:
        vergleich()
    else:
        print(__doc__)
