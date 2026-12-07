"""CAD-Cockpit: lokaler Server für den gemeinsamen Blick auf Modelle.

Start (aus dem Ordner "CAD & 3D Printing"):
    uv run werkzeuge/cockpit/server.py            -> http://127.0.0.1:8740 (Port: einstellungen.toml)
    uv run werkzeuge/cockpit/server.py --host 0.0.0.0 --port 8740

Nur Standardbibliothek. Liest projekte/<name>/ausgabe/**.stl, PROJEKT.md,
schreibt Rückmeldungen nach projekte/<name>/cockpit/feedback/.
"""
import argparse, base64, hashlib, json, mimetypes, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parent))
import einstellungen as ein
WURZEL = HIER.parent.parent
PROJEKTE = WURZEL / "projekte"
WEB = HIER / "web"
ANSICHTEN = HIER / "ansichten.json"
FILAMENTE = HIER / "filamente.json"
BIBLIOTHEK = HIER / "bibliothek" / "spoolmandb.json"
DRUCK_CACHE = HIER / "cache" / "druck.json"
SCHNEIDEN = HIER.parent / "schneiden.py"
NETZ = HIER.parent / "netz.py"
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("model/stl", ".stl")


def nat(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


def blatt_pfad(p: Path):
    for n in ("PROJEKT.md",):
        if (p / n).exists():
            return p / n
    md = sorted(p.glob("*.md"))
    return md[0] if md else None


def versionen(p: Path):
    aus = p / "ausgabe"
    if not aus.is_dir():
        return []
    erg = []
    def eintrag(name, d):
        dateien = sorted(d.glob("*.stl"), key=lambda f: nat(f.name))
        if not dateien:
            return
        erg.append({
            "name": name,
            "pfad": str(d.relative_to(p)),
            "mtime": max(f.stat().st_mtime for f in dateien),
            "dateien": [{"name": f.name, "groesse": f.stat().st_size, "mtime": f.stat().st_mtime,
                         **({"struktur": f.name.removesuffix(".stl") + ".struktur.json"}
                            if f.with_name(f.name.removesuffix(".stl") + ".struktur.json").is_file() else {})}
                        for f in dateien],
            "bilder": sorted(f.name for f in d.glob("*.png")),
        })
    for d in sorted((d for d in aus.iterdir() if d.is_dir()), key=lambda d: nat(d.name)):
        eintrag(d.name, d)
        if (d / "druck").is_dir():                 # Druckfassung (echte Struktur, nur zum Schneiden) als eigene Version
            eintrag(f"{d.name}/druck", d / "druck")
    eintrag("(ausgabe)", aus)
    return erg


def feedback_liste(p: Path):
    fd = p / "cockpit" / "feedback"
    if not fd.is_dir():
        return []
    erg = []
    for f in sorted(fd.glob("*.json"), reverse=True):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        erg.append({"id": f.stem, "zeit": d.get("zeit"), "version": d.get("version"),
                    "notiz": d.get("notiz", ""), "bild": d.get("bild")})
    return erg


def messen_liste(p: Path):
    """Messblätter von Claude: cockpit/messen/<id>.json mit Skizze (SVG) und Feldern."""
    md = p / "cockpit" / "messen"
    if not md.is_dir():
        return []
    erg = []
    for f in sorted(md.glob("*.json"), reverse=True):
        d = lies_json(f)
        if d:
            d["id"] = f.stem
            erg.append(d)
    return erg


def erlaubt(f: Path, basis: Path):
    """Liegt f unter basis? Ein Verweis (Symlink) darf in die Ablage für große Dateien zeigen (ein.ablage())."""
    try:
        if not f.absolute().is_relative_to(basis.absolute()) or ".." in f.parts:
            return False
        ziel = f.resolve()
        return ziel.is_relative_to(basis.resolve()) or bool(ein.ablage() and ziel.is_relative_to(ein.ablage().resolve()))
    except Exception:
        return False


def lies_json(f: Path):
    try:
        return json.loads(f.read_text())
    except Exception:
        return None


class Druckwerte(threading.Thread):
    """Schneidet einzelne Teile im Hintergrund (eins nach dem anderen) und merkt sich Zeit und Filament.
    Grundlage: schneiden.py mit Vorgaben (Generic PLA kühl, 0,20 Standard, 15 %, ohne Stützen, Lage wie im STL).
    Schlüssel ist Pfad + Änderungszeit, ein Neubau schneidet also neu."""
    def __init__(self):
        super().__init__(daemon=True)
        self.q, self.sperre, self.laeuft = queue.Queue(), threading.Lock(), set()
        self.werte = lies_json(DRUCK_CACHE) or {}

    def frage(self, stl: Path):
        schl = f"{stl.relative_to(WURZEL)}@{int(stl.stat().st_mtime)}"
        with self.sperre:
            if schl in self.werte:
                return self.werte[schl]
            if schl not in self.laeuft:
                self.laeuft.add(schl); self.q.put((schl, stl))
            return {"status": "laeuft", "warten": self.q.qsize()}

    def run(self):
        while True:
            schl, stl = self.q.get()
            erg = self.schneide(stl)
            with self.sperre:
                self.laeuft.discard(schl); self.werte[schl] = erg
                DRUCK_CACHE.parent.mkdir(exist_ok=True)
                DRUCK_CACHE.write_text(json.dumps(self.werte, ensure_ascii=False, indent=1))
            BEOB.senden({"typ": "druck", "datei": str(stl.relative_to(WURZEL))})

    @staticmethod
    def schneide(stl: Path):
        with tempfile.TemporaryDirectory() as t:
            ziel = str(Path(t) / "teil.gcode.3mf")
            r = subprocess.run([sys.executable, str(SCHNEIDEN), ziel, str(stl)], capture_output=True, text=True, timeout=600)
            if r.returncode or not Path(ziel).exists():
                return {"status": "fehler", "text": (r.stderr or r.stdout)[-300:].strip()}
            with zipfile.ZipFile(ziel) as z:
                info = z.read("Metadata/slice_info.config").decode("utf8", "replace")
        m = re.search(r'key="prediction" value="(\d+)"', info)
        g = re.search(r'used_m="([\d.]+)" used_g="([\d.]+)"', info)
        return {"status": "ok", "sek": int(m.group(1)) if m else None,
                "m": float(g.group(1)) if g else None, "g": float(g.group(2)) if g else None,
                "warnung": bool(re.search(r"<warning ", info)),
                "profil": "Generic PLA, 0,20 Standard, 15 %, ohne Stützen, Lage wie im STL"}


class Beobachter(threading.Thread):
    """Pollt Änderungszeiten (Ordner in einer Cloud-Synchronisation, Dateiereignisse nicht verlässlich) und verteilt Ereignisse."""
    def __init__(self):
        super().__init__(daemon=True)
        self.kunden = []
        self.sperre = threading.Lock()
        self.stand = self.schnappschuss()

    @staticmethod
    def stl_in(ordner, rel, s, proj):
        """STL unter ordner (rekursiv) mit Änderungszeit und Größe; ein stat je Datei (scandir), folgt Verweisen."""
        try:
            it = os.scandir(ordner)
        except OSError:
            return
        with it:
            for e in it:
                try:
                    if e.is_dir():
                        Beobachter.stl_in(e.path, f"{rel}/{e.name}", s, proj)
                    elif e.name.lower().endswith(".stl"):
                        st = e.stat()
                        s[("stl", proj, f"{rel}/{e.name}")] = (st.st_mtime, st.st_size)
                except OSError:
                    pass

    def schnappschuss(self):
        s = {}
        if not PROJEKTE.is_dir():
            return s
        for p in PROJEKTE.iterdir():
            if not p.is_dir():
                continue
            self.stl_in(p / "ausgabe", "ausgabe", s, p.name)
            for f in (p / "cockpit" / "messen").glob("*.json") if (p / "cockpit" / "messen").is_dir() else []:
                s[("messen", p.name, f.name)] = (f.stat().st_mtime, f.stat().st_size)
            for typ, f in (("ansicht", p / "cockpit" / "ansicht.json"), ("blatt", blatt_pfad(p))):
                if f and f.exists():
                    s[(typ, p.name, f.name)] = (f.stat().st_mtime, f.stat().st_size)
        return s

    def run(self):
        while True:
            time.sleep(1.0)
            neu = self.schnappschuss()
            geaendert = {k for k in neu if self.stand.get(k) != neu[k]} | (set(self.stand) - set(neu))
            if geaendert:
                # STL wird noch geschrieben? Einen Takt warten, bis die Größe steht.
                time.sleep(0.6)
                neu2 = self.schnappschuss()
                if any(neu2.get(k) != neu.get(k) for k in geaendert):
                    continue
                self.stand = neu2
                for typ, proj, pfad in geaendert:
                    if typ == "stl" and (typ, proj, pfad) in neu2:
                        NETZE.vorab(PROJEKTE / proj / pfad)     # schon umwandeln, bevor der Browser fragt
                    self.senden({"typ": typ, "projekt": proj, "pfad": pfad})
            else:
                self.stand = neu

    def senden(self, ereignis):
        daten = f"data: {json.dumps(ereignis)}\n\n".encode()
        with self.sperre:
            for q in list(self.kunden):
                q.append(daten)


class Netze:
    """Indizierte Netze (.netz, siehe werkzeuge/netz.py) im Cache außerhalb des Projektordners.
    Schlüssel: Pfad, Änderungszeit und Größe der STL; eine geänderte STL bekommt also eine neue Datei.
    Umgewandelt wird in einem eigenen Prozess (numpy), höchstens zwei gleichzeitig."""
    def __init__(self):
        self.ordner = ein.cache() / "netze"
        self.sperre = threading.Lock()
        self.laeuft = {}                       # ziel -> Event
        self.plaetze = threading.Semaphore(2)

    def ziel(self, stl: Path):
        st = stl.stat()
        u8 = stl.parent / (stl.name.removesuffix(".stl") + ".struktur.u8")     # Struktur gehört zum Netz (struktur.py)
        zus = f"|{u8.stat().st_mtime_ns}" if u8.is_file() else ""
        h = hashlib.sha1(f"{stl.resolve()}|{st.st_mtime_ns}|{st.st_size}{zus}".encode()).hexdigest()[:20]
        return self.ordner / f"{h}.netz", hashlib.sha1(str(stl.resolve()).encode()).hexdigest()[:10]

    def hole(self, stl: Path):
        """Pfad der .netz-Datei zur STL; wandelt bei Bedarf um (wartet darauf). None bei Fehler."""
        ziel, _ = self.ziel(stl)
        if ziel.exists():
            return ziel
        with self.sperre:
            ev = self.laeuft.get(ziel)
            selbst = ev is None
            if selbst:
                ev = self.laeuft[ziel] = threading.Event()
        if not selbst:
            ev.wait(900)
            return ziel if ziel.exists() else None
        try:
            with self.plaetze:
                self.ordner.mkdir(parents=True, exist_ok=True)
                r = subprocess.run([sys.executable, str(NETZ), str(stl), str(ziel)], capture_output=True, text=True, timeout=900)
                if r.returncode:
                    print(f"netz: {stl.name}: {r.stderr[-400:]}", file=sys.stderr, flush=True)
            self.aufraeumen(stl, ziel)
        finally:
            with self.sperre:
                self.laeuft.pop(ziel, None)
            ev.set()
        return ziel if ziel.exists() else None

    def vorab(self, stl: Path):
        threading.Thread(target=lambda: self.hole(stl) if stl.is_file() else None, daemon=True).start()

    def aufraeumen(self, stl, behalten):
        """Ältere Fassungen derselben STL löschen (Merkdatei je Pfad), dazu den Cache auf CACHE_GB begrenzen."""
        _, kennung = self.ziel(stl)
        merk = self.ordner / f"{kennung}.letzte"
        try:
            alt = merk.read_text().strip() if merk.exists() else ""
            if alt and alt != behalten.name:
                (self.ordner / alt).unlink(missing_ok=True)
            merk.write_text(behalten.name)
            dateien = sorted(self.ordner.glob("*.netz"), key=lambda f: f.stat().st_atime, reverse=True)
            summe = 0
            for f in dateien:
                summe += f.stat().st_size
                if summe > float(ein.E["cockpit"].get("cache_gb", 8)) * 1e9 and f != behalten:
                    f.unlink(missing_ok=True)
        except OSError:
            pass


NETZE = Netze()
BEOB = Beobachter()
DRUCK = Druckwerte()


def hilfe(port):
    return f"""CAD-Cockpit – Modelle gemeinsam ansehen, markieren, messen, schneiden (Dienst auf diesem Rechner, Port {port})

Ordner: {WURZEL}
Die ganze Arbeitsweise steht in ARBEITSWEISE.md im Hauptordner (englisch: ARBEITSWEISE.en.md). Hier das Nötigste.
Alle Befehle aus dem Hauptordner; Einstellungen (Slicer, Drucker): uv run werkzeuge/einstellungen.py

Modelle:   projekte/<p>/ausgabe/<version>/*.stl, gebaut von projekte/<p>/skripte/; Vorgaben in projekte/<p>/PROJEKT.md
Ansehen:   uv run werkzeuge/render.py <p> <version> [-a schraeg,hinten] [-m ton,zebra] [--schnitt x:0] [--vergleich v1]
           -> Bilder unter projekte/<p>/cockpit/renders/, Pfade werden ausgegeben
Prüfen:    uv run werkzeuge/pruefen.py <stl> --erwartet N [--zeigen]      dicht, Durchbrüche, Wandstärke
           uv run werkzeuge/pruefen.py <stl> --gegen <nachbar.stl>… [--spalt 0.3]   Durchdringung und Spalt in Einbaulage
Zeigen:    coop zeigen cad-cockpit --ref "modell:<p>/<version>?teile=a,b&blick=schraeg&modus=zebra&schnitt=x:0"
           uv run werkzeuge/zeigen.py <p> <version> --ansicht hinten --notiz "…" --punkt x,y,z:Text [--teile a,b]
Messblatt: projekte/<p>/cockpit/messen/<id>.json anlegen (Aufbau: ARBEITSWEISE.md, Abschnitt 7)
Schneiden: uv run werkzeuge/schneiden.py <ziel> <stl>… [--stuetzen baum] [--rand 5] [--schicht 0.20] [--fach 1…4]
           uv run werkzeuge/schneiden_mehr.py <ziel> <stl>:<fach>[:<prozessprofil>] …
Drucken:   uv run werkzeuge/druckschlange/schlange.py neu <datei.gcode.3mf> --titel "…"   (der Mensch startet in der Seite)

Rückmeldung: Marken und Notizen des Menschen kommen im Coop Deck als Rückmeldung mit Bild und Bezug; ohne Deck in
projekte/<p>/cockpit/feedback/ (uv run werkzeuge/cockpit/neu.py --projekt <p>). Immer das Bild ansehen.
Regeln: vor jeder Übergabe ansehen und prüfen; keine neue Version auf eigene Annahme; ein offenes Messblatt nie
überschreiben; das Volumen des STL ist nicht der Filamentverbrauch; am Drucker nur lesen, alles andere nach dem Go.

Seite: http://127.0.0.1:{port}/   Stand der Projekte: http://127.0.0.1:{port}/api/projekte
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "CADCockpit/1"

    def log_message(self, fmt, *args):
        if "/api/events" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def text(self, s, code=200):
        b = s.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def datei(self, f: Path, basis: Path, typ=None):
        """Liefert f aus, wenn es unter basis liegt (oder über einen Verweis in der Ablage für große Dateien).
        In Blöcken statt ganz in den Speicher; ETag aus Änderungszeit und Größe, der Browser fragt nur nach."""
        if not erlaubt(f, basis):
            return self.json({"fehler": "pfad"}, 403)
        f = f.resolve()
        if not f.is_file():
            return self.json({"fehler": "nicht gefunden"}, 404)
        st = f.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", typ or mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(st.st_size))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", etag)
        self.end_headers()
        try:
            with open(f, "rb") as q:
                shutil.copyfileobj(q, self.wfile, 4 << 20)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def projekt(self, name):
        p = (PROJEKTE / name).resolve()
        if p.parent != PROJEKTE.resolve() or not p.is_dir():
            return None
        return p

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        teile = [urllib.parse.unquote(t) for t in url.path.split("/") if t]
        if not teile:
            return self.datei(WEB / "index.html", WEB)
        if teile == ["hilfe"]:
            return self.text(hilfe(self.server.server_address[1]))
        if teile[0] == "api":
            return self.api_get(teile[1:])
        if teile[0] == "netz" and len(teile) >= 3:
            p = self.projekt(teile[1])
            f = p.joinpath(*teile[2:]) if p else None
            if not f or f.suffix.lower() != ".stl" or not erlaubt(f, p) or not f.is_file():
                return self.json({"fehler": "datei"}, 404)
            z = NETZE.hole(f.resolve())
            if not z:
                return self.json({"fehler": "umwandeln"}, 500)
            return self.datei(z, z.parent, "application/octet-stream")
        if teile[0] == "f" and len(teile) >= 3:
            p = self.projekt(teile[1])
            if not p:
                return self.json({"fehler": "projekt"}, 404)
            return self.datei(p.joinpath(*teile[2:]), p)
        return self.datei(WEB.joinpath(*teile), WEB)

    def api_get(self, t):
        if t == ["projekte"]:
            return self.json([{"name": p.name, "mtime": max([v["mtime"] for v in versionen(p)] or [0])}
                              for p in sorted(PROJEKTE.iterdir()) if p.is_dir()])
        if t == ["ansichten"]:
            return self.json(lies_json(ANSICHTEN) or {})
        if t == ["filamente"]:
            return self.json(lies_json(FILAMENTE) or {"filamente": []})
        if t == ["bibliothek"]:
            return self.datei(BIBLIOTHEK, BIBLIOTHEK.parent) if BIBLIOTHEK.is_file() else self.json({"filamente": []})
        if t == ["verfuegbarkeit"]:
            return self.json(lies_json(BIBLIOTHEK.parent / "verfuegbarkeit.json") or {"hersteller": {}})
        if len(t) == 2 and t[0] == "projektfarben":
            # Filament-Set des Projekts und Farbe je Teil (projekte/<p>/cockpit/filamente.json)
            p = self.projekt(t[1])
            if not p:
                return self.json({"fehler": "projekt"}, 404)
            return self.json(lies_json(p / "cockpit" / "filamente.json") or {"set": [], "teile": {}})
        if len(t) >= 3 and t[0] == "druck":
            # /api/druck/<projekt>/<pfad zur stl im projekt>
            p = self.projekt(t[1])
            f = p.joinpath(*t[2:]) if p else None
            if not f or f.suffix.lower() != ".stl" or not erlaubt(f, p) or not f.is_file():
                return self.json({"status": "fehler", "text": "datei"}, 404)
            return self.json(DRUCK.frage(f))
        if len(t) == 2 and t[0] == "projekt":
            p = self.projekt(t[1])
            if not p:
                return self.json({"fehler": "projekt"}, 404)
            bp = blatt_pfad(p)
            return self.json({
                "name": p.name,
                "blatt": bp.read_text() if bp else "",
                "blatt_datei": bp.name if bp else None,
                "versionen": versionen(p),
                "feedback": feedback_liste(p),
                "messen": messen_liste(p),
                "ansicht": lies_json(p / "cockpit" / "ansicht.json"),
            })
        if t == ["events"]:
            return self.sse()
        return self.json({"fehler": "unbekannt"}, 404)

    def sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q = []
        with BEOB.sperre:
            BEOB.kunden.append(q)
        try:
            self.wfile.write(b": hallo\n\n"); self.wfile.flush()
            n = 0
            while True:
                while q:
                    self.wfile.write(q.pop(0))
                self.wfile.flush()
                time.sleep(0.25)
                n += 1
                if n % 60 == 0:
                    self.wfile.write(b": ping\n\n")
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with BEOB.sperre:
                BEOB.kunden.remove(q)

    def do_POST(self):
        t = [urllib.parse.unquote(x) for x in urllib.parse.urlparse(self.path).path.split("/") if x]
        laenge = int(self.headers.get("Content-Length", 0))
        if laenge > 40_000_000:
            return self.json({"fehler": "zu groß"}, 413)
        try:
            d = json.loads(self.rfile.read(laenge))
        except Exception:
            return self.json({"fehler": "json"}, 400)
        if len(t) == 4 and t[:2] == ["api", "messen"]:
            p = self.projekt(t[2])
            f = (p / "cockpit" / "messen" / f"{t[3]}.json") if p else None
            if not f or not re.fullmatch(r"[\w.-]+", t[3]) or not f.is_file():
                return self.json({"fehler": "messblatt"}, 404)
            blatt = lies_json(f) or {}
            werte = d.get("werte", {})
            for m in blatt.get("masse", []):
                if m.get("key") in werte:
                    m["wert"] = werte[m["key"]]
            blatt["anmerkung"] = d.get("notiz", "")
            blatt.pop("notiz_christian", None)   # alter Name des Feldes (bis 02.12.2026)
            blatt["eingetragen"] = datetime.now().isoformat(timespec="seconds")
            f.write_text(json.dumps(blatt, ensure_ascii=False, indent=1))
            return self.json({"ok": True})
        if len(t) == 3 and t[:2] == ["api", "projektfarben"]:
            p = self.projekt(t[2])
            if not p:
                return self.json({"fehler": "projekt"}, 404)
            menge, teile = d.get("set", []), d.get("teile", {})
            if not isinstance(menge, list) or not isinstance(teile, dict) or len(menge) > 200 or len(teile) > 2000 \
                    or not all(isinstance(x, str) and len(x) <= 120 for x in menge):
                return self.json({"fehler": "daten"}, 400)
            sauber = {}
            for k, w in teile.items():
                if not isinstance(w, dict) or len(k) > 200:
                    return self.json({"fehler": "teil"}, 400)
                if isinstance(w.get("f"), str):
                    sauber[k] = {"f": w["f"][:120]}
                elif re.fullmatch(r"#[0-9a-fA-F]{6}", str(w.get("farbe", ""))):
                    sauber[k] = {"farbe": w["farbe"], "ob": str(w.get("ob", "glanz"))[:20]}
            f = p / "cockpit" / "filamente.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            alt = lies_json(f) or {}
            alt.update({"_hinweis": "Vom Cockpit geschrieben: Filament-Set des Projekts (ids aus werkzeuge/cockpit/filamente.json "
                        "oder bibliothek/spoolmandb.json) und Farbe je Teil (Dateiname ohne Version).",
                        "set": list(dict.fromkeys(menge)), "teile": sauber,
                        "geaendert": datetime.now().isoformat(timespec="seconds")})
            tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(alt, ensure_ascii=False, indent=1)); tmp.replace(f)
            return self.json({"ok": True})
        if t == ["api", "filamente"]:
            # eigene Filamente (Bestand, gemerkt, selbst angelegt) speichern; Oberflächen und Hinweis bleiben
            liste = d.get("filamente")
            if not isinstance(liste, list) or len(liste) > 5000:
                return self.json({"fehler": "liste"}, 400)
            erlaubt = {"id", "hersteller", "name", "material", "farbe", "farbe2", "farben", "oberflaeche", "bestand",
                       "gemerkt", "eigen", "basis", "quelle", "notiz", "unverifiziert", "duese", "bett", "dichte", "fach"}
            sauber, ids = [], set()
            for e in liste:
                if not isinstance(e, dict) or not re.fullmatch(r"[\w:.+-]{1,120}", str(e.get("id", ""))) \
                        or not re.fullmatch(r"#[0-9a-fA-F]{6}", str(e.get("farbe", ""))) or e["id"] in ids:
                    return self.json({"fehler": f"eintrag {e.get('id') if isinstance(e, dict) else '?'}"}, 400)
                ids.add(e["id"])
                sauber.append({k: v for k, v in e.items() if k in erlaubt})
            alt = lies_json(FILAMENTE) or {}
            alt["filamente"] = sauber
            tmp = FILAMENTE.with_suffix(".tmp")
            tmp.write_text(json.dumps(alt, ensure_ascii=False, indent=1))
            tmp.replace(FILAMENTE)
            return self.json({"ok": True, "anzahl": len(sauber)})
        if len(t) == 3 and t[:2] == ["api", "feedback"]:
            p = self.projekt(t[2])
            if not p:
                return self.json({"fehler": "projekt"}, 404)
            fd = p / "cockpit" / "feedback"
            fd.mkdir(parents=True, exist_ok=True)
            jetzt = datetime.now()
            fid = jetzt.strftime("%Y%m%d-%H%M%S")
            bild = d.pop("bild", None)
            if bild and bild.startswith("data:image/png;base64,"):
                (fd / f"{fid}.png").write_bytes(base64.b64decode(bild.split(",", 1)[1]))
                d["bild"] = f"cockpit/feedback/{fid}.png"
            d["zeit"] = jetzt.isoformat(timespec="seconds")
            d["id"] = fid
            (fd / f"{fid}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
            return self.json({"ok": True, "id": fid})
        return self.json({"fehler": "unbekannt"}, 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(ein.E["cockpit"]["port"]))
    a = ap.parse_args()
    BEOB.start()
    DRUCK.start()
    # Der Browser lädt Module, Schriften und Symbole gleichzeitig; mit der Vorgabe (5 wartende Verbindungen)
    # ging gelegentlich eine verloren und die Seite blieb leer (gesehen beim Rendern, 02.12.2026).
    ThreadingHTTPServer.request_queue_size = 128
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print(f"Cockpit: http://{a.host}:{a.port}  (Wurzel {WURZEL})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
