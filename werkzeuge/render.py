"""Bilder aus dem Cockpit-Viewer per Headless-Chrome: die Session sieht, was der Mensch sieht.

    uv run werkzeuge/render.py beispiel-kabelhalter v1                      # schraeg,vorne,links,hinten -> Kontaktbogen
    uv run werkzeuge/render.py beispiel-kabelhalter v1 -a hinten,oben -m zebra
    uv run werkzeuge/render.py beispiel-kabelhalter v1 --schnitt x:0 -a links
    uv run werkzeuge/render.py beispiel-kabelhalter v2 --vergleich v1 -a schraeg
    uv run werkzeuge/render.py beispiel-kabelhalter --feedback 20261110-193012   # einen gesendeten Blick nachstellen
    uv run werkzeuge/render.py beispiel-kabelhalter --claude                     # eigene ansicht.json prüfen

Ausgabe: projekte/<p>/cockpit/renders/<version>-<ansicht>-<modus>.png und ein Kontaktbogen (Pfad wird gedruckt).
Startet den Cockpit-Server bei Bedarf selbst. Browser und Port: einstellungen.toml.
"""
import argparse, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import einstellungen as ein

WURZEL = Path(__file__).resolve().parent.parent
PORT = int(ein.E["cockpit"]["port"])


def server_laeuft():
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ansichten", timeout=1)
        return True
    except Exception:
        return False


def sorge_fuer_server():
    if server_laeuft():
        return None
    p = subprocess.Popen([sys.executable, str(WURZEL / "werkzeuge/cockpit/server.py"), "--port", str(PORT)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if server_laeuft():
            return p
        time.sleep(0.15)
    raise SystemExit("Server startet nicht")


def aufnahme(params, ziel: Path, b, h):
    q = urllib.parse.urlencode({**params, "nurbild": 1})
    url = f"http://127.0.0.1:{PORT}/?{q}"
    profil = ein.temp() / f"cockpit-chrome-{PORT}"
    cmd = [str(ein.browser()), "--headless=new", "--disable-gpu-sandbox", *(["--use-angle=metal"] if sys.platform == "darwin" else []),
           "--enable-unsafe-swiftshader",
           "--hide-scrollbars", f"--user-data-dir={profil}", f"--window-size={b},{h}", "--force-device-scale-factor=1",
           "--virtual-time-budget=25000", "--run-all-compositor-stages-before-draw",
           f"--screenshot={ziel}", url]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not ziel.exists():
        raise SystemExit(f"Kein Bild: {r.stderr[-800:]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("projekt")
    ap.add_argument("version", nargs="?")
    ap.add_argument("-a", "--ansichten", default="schraeg,vorne,links,hinten")
    ap.add_argument("-m", "--modus", default="ton", help="ton | zebra | kanten (Komma: mehrere)")
    ap.add_argument("--teile", help="Dateinamen, Komma")
    ap.add_argument("--schnitt", help="achse:wert, z.B. x:0")
    ap.add_argument("--vergleich")
    ap.add_argument("--art", default="neben")
    ap.add_argument("--ortho", action="store_true")
    ap.add_argument("--feedback")
    ap.add_argument("--claude", action="store_true")
    ap.add_argument("--groesse", default="900x760")
    ap.add_argument("--kein-bogen", action="store_true")
    ap.add_argument("--kamera", help='JSON wie in einer Rückmeldung: {"position":[…],"target":[…]}')
    ap.add_argument("--port", type=int, help="anderer Cockpit-Server (Vorgabe: einstellungen.toml)")
    a = ap.parse_args()
    if a.port:
        global PORT
        PORT = a.port
    b, h = map(int, a.groesse.split("x"))
    srv = sorge_fuer_server()
    aus = WURZEL / "projekte" / a.projekt / "cockpit" / "renders"
    aus.mkdir(parents=True, exist_ok=True)
    bilder = []
    try:
        basis = {"projekt": a.projekt}
        if a.version: basis["version"] = a.version
        if a.teile: basis["teile"] = a.teile
        if a.schnitt: basis["schnitt"] = a.schnitt
        if a.vergleich: basis.update(vergleich=a.vergleich, art=a.art)
        if a.ortho: basis["ortho"] = 1
        if a.kamera: basis["kamera"] = a.kamera
        if a.feedback or a.claude:
            p = dict(basis, **({"feedback": a.feedback} if a.feedback else {"claude": 1}))
            ziel = aus / f"{a.feedback or 'claude-ansicht'}.png"
            aufnahme(p, ziel, b, h); bilder.append(ziel)
        else:
            for modus in a.modus.split(","):
                for ans in a.ansichten.split(","):
                    tag = "-".join(x for x in [a.version or "neu", ans, modus, a.schnitt and "schnitt" + a.schnitt.replace(":", ""),
                                               a.vergleich and "vs-" + a.vergleich] if x)
                    ziel = aus / f"{tag.replace("/", "-")}.png"
                    aufnahme(dict(basis, ansicht=ans, modus=modus), ziel, b * (2 if a.vergleich and a.art == "neben" else 1), h)
                    bilder.append(ziel)
    finally:
        if srv:
            srv.terminate()
    if len(bilder) > 1 and not a.kein_bogen:
        try:
            from PIL import Image
            ims = [Image.open(p) for p in bilder]
            sp = min(len(ims), 2 if ims[0].width > b else 3)
            zl = (len(ims) + sp - 1) // sp
            W, H = ims[0].size
            bogen = Image.new("RGB", (W * sp, H * zl), (23, 23, 26))
            for i, im in enumerate(ims):
                bogen.paste(im, ((i % sp) * W, (i // sp) * H))
            ziel = aus / f"bogen-{(a.version or "neu").replace("/", "-")}-{a.modus.replace(',', '+')}.png"
            bogen.save(ziel); print(ziel)
        except ImportError:
            pass
    for p in bilder:
        print(p)


if __name__ == "__main__":
    main()
