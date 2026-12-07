#!/usr/bin/env python3
"""Druckschlange von der Kommandozeile (spricht mit dem Dienst, Port aus einstellungen.toml).

  uv run werkzeuge/druckschlange/schlange.py neu <datei.gcode.3mf> [--titel …] [--notiz …] [--von …] [--filament 3="PolyTerra Sunrise"]
  uv run werkzeuge/druckschlange/schlange.py liste
  uv run werkzeuge/druckschlange/schlange.py probe P-3       alle Prüfungen eines Starts, nichts wird geschaltet
  uv run werkzeuge/druckschlange/schlange.py entfernen P-3

Starten gibt es hier absichtlich nicht: das macht der Mensch in der Seite.
"""
import argparse, json, os, pathlib, sys, urllib.error, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import einstellungen as ein

DIENST = os.environ.get("DRUCKSCHLANGE", f"http://127.0.0.1:{ein.E['druckschlange']['port']}")


def rufen(pfad, daten=None):
    req = urllib.request.Request(DIENST + pfad, data=None if daten is None else json.dumps(daten).encode(),
                                 method="GET" if daten is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"Fehler {e.code}: {json.loads(e.read() or b'{}').get('fehler')}")
    except urllib.error.URLError:
        sys.exit("Druckschlange läuft nicht – coop dienst starte Druckschlange")


def h(s):
    return "?" if s is None else f"{int(s) // 3600}:{int(s) % 3600 // 60:02d} h"


def zeile(e):
    return (f"{e['id']:6} {e['status']:8} {e['titel']}  Fach {','.join(map(str, e['faecher']))}  {h(e.get('zeit_s'))}  "
            f"{e.get('gramm')} g  {'/'.join(e.get('material', []))} {e.get('schicht')}  {e.get('projekt', '')}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    u = p.add_subparsers(dest="befehl", required=True)
    n = u.add_parser("neu")
    n.add_argument("datei")
    n.add_argument("--titel")
    n.add_argument("--notiz", default="")
    n.add_argument("--von", default="")
    n.add_argument("--projekt")
    n.add_argument("--filament", action="append", default=[], metavar='FACH="Name"')
    u.add_parser("liste")
    for b in ("probe", "entfernen", "nochmal"):
        u.add_parser(b).add_argument("id")
    a = p.parse_args()
    if a.befehl == "neu":
        fil = dict(kv.split("=", 1) for kv in a.filament)
        e = rufen("/api/neu", {"quelle": os.path.abspath(a.datei), "titel": a.titel, "notiz": a.notiz, "von": a.von,
                               "projekt": a.projekt, "filament": fil})
        print(zeile(e))
        for w in e.get("warnungen", []):
            print("  Warnung:", w)
    elif a.befehl == "liste":
        s = rufen("/api/stand")
        z = s["drucker"]
        print("Drucker:", z.get("zustand") or ("aus" if z.get("dose") is False else "nicht erreichbar"), z.get("datei") or "")
        for e in s["schlange"]:
            print(zeile(e))
            for x in e["bereit"]["sperren"]:
                print("  gesperrt:", x)
        if s["verlauf"]:
            print("zuletzt:")
            for e in s["verlauf"][:5]:
                print(" ", zeile(e))
    elif a.befehl == "probe":
        r = rufen(f"/api/probe/{a.id}", {})
        print(json.dumps({k: r[k] for k in ("sperren", "hinweise", "noetig", "wuerde")}, ensure_ascii=False, indent=1))
    elif a.befehl == "nochmal":
        print(zeile(rufen(f"/api/nochmal/{a.id}", {})))
    else:
        rufen(f"/api/entfernen/{a.id}", {})
        print(a.id, "entfernt")


if __name__ == "__main__":
    main()
