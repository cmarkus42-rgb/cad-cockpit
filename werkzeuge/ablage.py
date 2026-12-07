"""Große Ausgaben außerhalb der Cloud-Synchronisation ablegen; im Projekt bleibt ein Verweis (Symlink).

    uv run werkzeuge/ablage.py                       # zeigt, was über ablage.ab_mb (100 MB) liegt und was schon ausgelagert ist
    uv run werkzeuge/ablage.py --auslagern           # verschiebt diese Dateien in die Ablage, Verweis bleibt im Projekt
    uv run werkzeuge/ablage.py --auslagern <datei>…  # nur diese (beliebige Größe)
    uv run werkzeuge/ablage.py --zurueck <datei>…    # holt Dateien zurück ins Projekt

Die Ablage (ablage.ordner in einstellungen.toml) spiegelt die Pfade unter dem Hauptordner. Ein Verweis wird von allen
Werkzeugen wie die Datei selbst gelesen und beschrieben: Ein Neubau überschreibt die Datei in der Ablage, nicht den Verweis.
Viele Sync-Programme übertragen Verweise nicht; die Datei gibt es dann nur auf diesem Rechner.
Durchsucht werden projekte/*/ausgabe (STL, 3MF, G-Code) und die Kopien der Druckschlange.
"""
import argparse, os, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import einstellungen as ein

WURZEL = ein.WURZEL
ENDUNGEN = (".stl", ".3mf", ".gcode")


def ziel_in_ablage(pfad: Path):
    return ein.ablage() / pfad.absolute().relative_to(WURZEL)


def auslagern(pfad, immer=False):
    """Verschiebt pfad in die Ablage und lässt einen Verweis zurück. Ohne Ablage, bei Verweisen und (ohne immer)
    unter ablage.ab_mb geschieht nichts. Gibt den neuen Ort zurück oder None."""
    pfad = Path(pfad).absolute()
    if not ein.ablage() or pfad.is_symlink() or not pfad.is_file():
        return None
    if not immer and pfad.stat().st_size < ein.ablage_ab():
        return None
    try:
        ziel = ziel_in_ablage(pfad)
    except ValueError:
        return None                         # liegt nicht unter dem Hauptordner
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".tmp")
    shutil.copy2(pfad, tmp)                 # erst kopieren, dann ersetzen: bricht nichts halb ab
    tmp.replace(ziel)
    verweis = pfad.with_name(pfad.name + ".verweis.tmp")
    verweis.unlink(missing_ok=True)
    verweis.symlink_to(ziel)
    verweis.replace(pfad)                   # tauscht die Datei atomar gegen den Verweis
    return ziel


def zurueck(pfad):
    pfad = Path(pfad).absolute()
    if not pfad.is_symlink():
        return None
    ziel = pfad.resolve()
    tmp = pfad.with_name(pfad.name + ".zurueck.tmp")
    shutil.copy2(ziel, tmp)
    tmp.replace(pfad)
    ziel.unlink()
    return pfad


def loeschen(pfad):
    """Datei oder Verweis samt Ziel in der Ablage entfernen."""
    pfad = Path(pfad)
    if pfad.is_symlink():
        z = pfad.resolve()
        if ein.ablage() and z.is_relative_to(ein.ablage().resolve()):
            z.unlink(missing_ok=True)
    pfad.unlink(missing_ok=True)


def kandidaten():
    orte = [p / "ausgabe" for p in (WURZEL / "projekte").iterdir() if (p / "ausgabe").is_dir()]
    orte.append(WURZEL / "werkzeuge" / "druckschlange" / "daten")
    for o in orte:
        for wurzel, ordner, dateien in os.walk(o):
            for d in dateien:
                if d.lower().endswith(ENDUNGEN):
                    yield Path(wurzel) / d


def mb(n):
    return f"{n / 1e6:,.0f} MB".replace(",", ".")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dateien", nargs="*")
    ap.add_argument("--auslagern", action="store_true")
    ap.add_argument("--zurueck", action="store_true")
    a = ap.parse_args()
    if not ein.ablage():
        sys.exit("Keine Ablage eingestellt: ablage.ordner in einstellungen.toml (Vorlage: einstellungen.vorlage.toml)")
    if a.zurueck:
        for d in a.dateien:
            print(("zurück: " if zurueck(d) else "kein Verweis: ") + d)
        return
    if a.dateien:
        liste = [Path(d) for d in a.dateien]
    else:
        liste = [f for f in kandidaten() if f.is_symlink() or f.stat().st_size >= ein.ablage_ab()]
    summe = 0
    for f in liste:
        rel = f.absolute().relative_to(WURZEL)
        if f.is_symlink():
            print(f"  ausgelagert  {mb(f.stat().st_size):>8}  {rel}")
            continue
        summe += f.stat().st_size
        if a.auslagern:
            z = auslagern(f, immer=bool(a.dateien))
            print(f"  -> Ablage    {mb(f.stat().st_size):>8}  {rel}" if z else f"  bleibt      {rel}")
        else:
            print(f"  im Projekt   {mb(f.stat().st_size):>8}  {rel}")
    if not a.auslagern and summe:
        print(f"{mb(summe)} im Projekt über {mb(ein.ablage_ab())}. Verschieben: uv run werkzeuge/ablage.py --auslagern")
    print(f"Ablage: {ein.ablage()}")


if __name__ == "__main__":
    main()
