"""Einstellungen des CAD-Cockpits: Slicer, Profile, Drucker, Ports, Browser.

Gelesen wird `einstellungen.toml` im Hauptordner (von git ausgenommen), darunter liegen die Vorgaben von hier.
Die Vorlage mit Erklärung ist `einstellungen.vorlage.toml`. Ein anderer Ort: Umgebungsvariable CAD_EINSTELLUNGEN.

    from einstellungen import E          # E["drucker"]["moonraker"]
    uv run werkzeuge/einstellungen.py    # zeigt, was gilt und was gefunden wurde

Nur Standardbibliothek, damit auch die Dienste ohne Umgebung damit laufen.
"""
import ipaddress, json, os, shutil, sys, tempfile, tomllib
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
DATEI = Path(os.environ.get("CAD_EINSTELLUNGEN") or WURZEL / "einstellungen.toml")

VORGABE = {
    "slicer": {
        "programm": "",                              # leer = suchen (QIDIStudio, OrcaSlicer)
        "profile": "",                               # leer = aus dem Programm abgeleitet
        "drucker": "Q2 0.4 nozzle",
        "prozess": "{schicht}mm Standard @Q2",
        "filament": "Generic PLA",
        "filament_profil": "{filament} @Qidi {drucker}",
        "platte": "Textured PEI Plate",
    },
    "drucker": {"moonraker": "", "kamera": "", "steckdose": ""},
    "cockpit": {"port": 8740, "cache_gb": 8},
    "ablage": {"ordner": "", "ab_mb": 100, "cache": ""},
    "druckschlange": {"port": 8742},
    "dienste": {"ordner": [], "netze": []},
    "render": {"browser": ""},
}

SLICER = ("QIDIStudio", "OrcaSlicer")
BROWSER_MAC = ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser")
BROWSER_PFAD = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge")


def laden():
    e = {k: dict(v) for k, v in VORGABE.items()}
    if DATEI.is_file():
        try:
            eigen = tomllib.loads(DATEI.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as ex:
            sys.exit(f"{DATEI}: {ex}")
        for abschnitt, werte in eigen.items():
            if not isinstance(werte, dict):
                sys.exit(f"{DATEI}: „{abschnitt}“ steht außerhalb eines Abschnitts")
            e.setdefault(abschnitt, {}).update(werte)
    return e


E = laden()


def _programmordner():
    return [Path.home() / "Applications", Path("/Applications")]


def slicer():
    """Pfad zum Slicer-Programm. Eingestellt, sonst gesucht; bricht mit Erklärung ab, wenn keiner da ist."""
    p = E["slicer"]["programm"]
    if p:
        p = Path(p).expanduser()
        if p.suffix == ".app":
            p = p / "Contents" / "MacOS" / p.stem
        if not p.is_file():
            sys.exit(f"Slicer nicht gefunden: {p}  (slicer.programm in {DATEI.name})")
        return p
    for name in SLICER:
        for o in _programmordner():
            k = o / f"{name}.app" / "Contents" / "MacOS" / name
            if k.is_file():
                return k
        for n in (name, name.lower(), name.lower().replace("slicer", "-slicer")):
            w = shutil.which(n)
            if w:
                return Path(w).resolve()
    sys.exit(f"Kein Slicer gefunden ({' oder '.join(SLICER)}). Pfad in {DATEI.name} unter [slicer] programm eintragen; "
             f"Vorlage: einstellungen.vorlage.toml")


def profile():
    """Ordner mit machine/, process/, filament/ des Herstellers."""
    p = E["slicer"]["profile"]
    if p:
        p = Path(p).expanduser()
        if not (p / "machine").is_dir():
            sys.exit(f"Profile nicht gefunden: {p}/machine  (slicer.profile in {DATEI.name})")
        return p
    prog = slicer()
    basis = [prog.parent.parent / "Resources" / "profiles",      # macOS: X.app/Contents/Resources/profiles
             prog.parent / "resources" / "profiles", prog.parent.parent / "resources" / "profiles",
             prog.parent.parent / "share" / prog.name / "profiles"]
    hersteller = ("Q Series", "Qidi", "QIDI")
    for b in basis:
        for h in hersteller:
            if (b / h / "machine").is_dir():
                return b / h
    sys.exit(f"Profilordner zu {prog} nicht gefunden. In {DATEI.name} unter [slicer] profile eintragen "
             f"(der Ordner, in dem machine/, process/ und filament/ liegen). OrcaSlicer packt seine Profile: "
             f"siehe einstellungen.vorlage.toml.")


def browser():
    """Chrome oder ein anderer Chromium-Browser für render.py."""
    p = E["render"]["browser"]
    if p:
        p = Path(p).expanduser()
        if p.suffix == ".app":
            p = p / "Contents" / "MacOS" / p.stem
        if not p.is_file():
            sys.exit(f"Browser nicht gefunden: {p}  (render.browser in {DATEI.name})")
        return p
    for name in BROWSER_MAC:
        for o in _programmordner():
            k = o / f"{name}.app" / "Contents" / "MacOS" / name
            if k.is_file():
                return k
    for n in BROWSER_PFAD:
        w = shutil.which(n)
        if w:
            return Path(w)
    sys.exit(f"Kein Chrome/Chromium gefunden. Pfad in {DATEI.name} unter [render] browser eintragen.")


def moonraker():
    return E["drucker"]["moonraker"].rstrip("/")


def kamera():
    return E["drucker"]["kamera"]


def steckdose():
    return E["drucker"]["steckdose"].rstrip("/")


def ordner():
    """Ordner, aus denen die Dienste Dateien annehmen: immer der Hauptordner, dazu dienste.ordner."""
    return [WURZEL] + [Path(o).expanduser().resolve() for o in E["dienste"]["ordner"]] \
        + ([ablage().resolve()] if ablage() else [])


def im_ordner(pfad):
    pfad = Path(pfad).resolve()
    return any(o == pfad or o in pfad.parents for o in ordner())


def nah(ip):
    """Darf diese Adresse die Seiten der Dienste öffnen? Der eigene Rechner immer, sonst dienste.netze."""
    ip = ip.removeprefix("::ffff:")
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_loopback or any(a in ipaddress.ip_network(n, strict=False) for n in E["dienste"]["netze"])


def temp():
    return Path(tempfile.gettempdir())


def ablage():
    """Ordner für große Ausgaben außerhalb der Cloud-Synchronisation (ablage.ordner). Leer: keiner, alles bleibt im Projekt."""
    o = E["ablage"]["ordner"]
    return Path(o).expanduser() if o else None


def ablage_ab():
    """Ab dieser Größe (Byte) kommt eine Ausgabe in die Ablage."""
    return float(E["ablage"]["ab_mb"]) * 1e6


def cache():
    """Zwischenspeicher (umgewandelte Netze): ablage.cache, sonst der Cache-Ordner des Benutzers."""
    o = E["ablage"]["cache"]
    if o:
        return Path(o).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "cad-cockpit"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "cad-cockpit"


if __name__ == "__main__":
    def versuch(f):
        try:
            return str(f())
        except SystemExit as ex:
            return f"– {ex}"
    print(f"Datei: {DATEI}" + ("" if DATEI.is_file() else "  (fehlt, es gelten die Vorgaben)"))
    print(json.dumps(E, ensure_ascii=False, indent=2))
    print("Slicer:  ", versuch(slicer))
    print("Profile: ", versuch(profile))
    print("Browser: ", versuch(browser))
    print("Drucker: ", moonraker() or "– keiner eingestellt (Druckschlange zeigt nur die Liste)")
    print("Ablage:  ", ablage() if ablage() else "– keine (große Ausgaben bleiben im Projekt)")
    print("Cache:   ", cache())
