#!/usr/bin/env python3
"""Export für die Veröffentlichung: legt den öffentlichen Stand des CAD-Cockpits in einen leeren Ordner.

    uv run werkzeuge/export.py <zielordner> [--ohne-lock]

Der Arbeitsordner bleibt, wie er ist. In den Export kommen nur die Werkzeuge des Add-ons, die Beschreibung und das
Beispielprojekt; eigene Projekte, Einstellungen, Bestand, Druckstand und Messfoto bleiben hier. Einige Dateien schreibt
der Export neu (.gitignore, CLAUDE.md, .coop/, leere filamente.json, ansichten.json ohne eigene Blicke, pyproject.toml
ohne die Gruppen des Arbeitsordners, uv.lock).

Danach durchsucht das Skript den Export nach Persönlichem: Benutzername, Heimatverzeichnis und Rechnername dieser
Maschine, Adressen aus privaten Netzen, feste Pfade, dazu jede Zeile aus `.export-sperrliste` (liegt nur lokal, eine
Wendung je Zeile; `+wort` erlaubt ein zusammengesetztes Wort überall, `!wort` nur in der Oberfläche unter werkzeuge/cockpit/web/, wo Logo und Designsystem liegen).
Findet es etwas, endet es mit Fehler. Ein Repository daraus zu machen und zu veröffentlichen bleibt ein Schritt von Hand.
"""
import argparse, getpass, json, os, re, shutil, socket, subprocess, sys, zipfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
BEISPIEL = "projekte/beispiel-kabelhalter"

# Dateien und Ordner, die unverändert mitgehen
EIN = ["LICENSE", "NOTICE", "README.md", "README.de.md", "ARBEITSWEISE.md", "ARBEITSWEISE.en.md", "AGENTS.md",
       "einstellungen.vorlage.toml", ".python-version", "doku",
       "werkzeuge/einstellungen.py", "werkzeuge/pruefen.py", "werkzeuge/netz.py", "werkzeuge/ablage.py", "werkzeuge/struktur.py", "werkzeuge/render.py", "werkzeuge/zeigen.py",
       "werkzeuge/schneiden.py", "werkzeuge/schneiden_mehr.py", "werkzeuge/export.py", "werkzeuge/lizenzen",
       "werkzeuge/cockpit", "werkzeuge/druckschlange", "werkzeuge/extern/support-fins",
       f"{BEISPIEL}/PROJEKT.md", f"{BEISPIEL}/skripte", f"{BEISPIEL}/ausgabe", f"{BEISPIEL}/cockpit/messen"]
# … und was davon hierbleibt
AUS = [r"(^|/)__pycache__(/|$)", r"(^|/)\.DS_Store$", r"\.pyc$", r"(^|/)\.gelesen$",
       r"^werkzeuge/cockpit/cache/", r"^werkzeuge/cockpit/filamente\.json$", r"^werkzeuge/cockpit/ansichten\.json$",
       r"^werkzeuge/druckschlange/daten/"]

GITIGNORE = """# Eigene Einstellungen und Umgebung
einstellungen.toml
.venv/
__pycache__/
*.pyc
.DS_Store

# Eigene Projekte; nur das Beispiel gehört zum Repository
projekte/*
!projekte/beispiel-kabelhalter/
projekte/beispiel-kabelhalter/cockpit/*
!projekte/beispiel-kabelhalter/cockpit/messen/
projekte/beispiel-kabelhalter/ausgabe/*
!projekte/beispiel-kabelhalter/ausgabe/v1/
!projekte/beispiel-kabelhalter/ausgabe/v2/

# Laufzeitstand der Dienste
werkzeuge/cockpit/cache/
werkzeuge/druckschlange/daten/

# Laufzeitstand des Coop Deck
.coop/ablage/
.coop/ansichten/
.coop/hinweise/
.coop/fragen/
.coop/anfragen/
.coop/rueckmeldungen/
"""

CLAUDE_MD = """# CAD-Cockpit

Lies `ARBEITSWEISE.md` im Hauptordner, bevor du an einem Modell arbeitest (English: `ARBEITSWEISE.en.md`).
Kurzfassung der Befehle, wenn das Cockpit läuft: `curl -s http://127.0.0.1:8740/hilfe`.
Vorgaben je Projekt stehen in `projekte/<name>/PROJEKT.md` und sind verbindlich.
"""

PROJEKT_JSON = {"format": 1, "dienste": [
    {"name": "CAD-Cockpit", "start": "uv run werkzeuge/cockpit/server.py", "url": "http://127.0.0.1:8740",
     "zweck": "Modelle gemeinsam ansehen, markieren, messen, schneiden.", "hilfe": "http://127.0.0.1:8740/hilfe"},
    {"name": "Druckschlange", "start": "uv run werkzeuge/druckschlange/dienst.py", "url": "http://127.0.0.1:8742",
     "zweck": "Geschnittene Platten einreihen; der Mensch startet sie in der Seite. Braucht einen Drucker mit Moonraker.",
     "hilfe": "http://127.0.0.1:8742/hilfe"}]}
ARTEFAKTE = {
    "cad-cockpit": {"format": 1, "id": "cad-cockpit", "titel": "CAD-Cockpit", "typ": "web", "typVersion": 1,
                    "url": "http://127.0.0.1:8740", "konnektor": {"version": 1, "refs": "modell:"}},
    "druckschlange": {"format": 1, "id": "druckschlange", "titel": "Druckschlange", "typ": "web", "typVersion": 1,
                      "url": "http://127.0.0.1:8742/"}}
EIGENE_BLICKE = ("flur", "blick")     # Ansichten aus eigenen Projekten


def dateien(wurzel, eintrag):
    p = wurzel / eintrag
    if p.is_file():
        return [eintrag]
    return [str(f.relative_to(wurzel)) for f in sorted(p.rglob("*")) if f.is_file() and not f.is_symlink()]


def schreibe(ziel, rel, inhalt):
    f = ziel / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rel


def kopieren(ziel):
    liste = []
    for e in EIN:
        if not (WURZEL / e).exists():
            sys.exit(f"fehlt im Arbeitsordner: {e}")
        for rel in dateien(WURZEL, e):
            if any(re.search(a, rel) for a in AUS):
                continue
            (ziel / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(WURZEL / rel, ziel / rel)
            liste.append(rel)
    return liste


def erzeugen(ziel, mit_lock):
    neu = [schreibe(ziel, ".gitignore", GITIGNORE), schreibe(ziel, "CLAUDE.md", CLAUDE_MD),
           schreibe(ziel, ".coop/project.json", PROJEKT_JSON)]
    for name, a in ARTEFAKTE.items():
        neu.append(schreibe(ziel, f".coop/artefakte/{name}/artefakt.json", a))
    # Filamente: leerer Bestand, die Oberflächen bleiben
    eigen = json.loads((WURZEL / "werkzeuge/cockpit/filamente.json").read_text(encoding="utf-8"))
    neu.append(schreibe(ziel, "werkzeuge/cockpit/filamente.json", {
        "_hinweis": "Eigene Filamente: Bestand, Gemerktes, selbst Angelegtes. Das Cockpit schreibt hier hinein; "
                    "`basis` blendet den gleichen Eintrag der Bibliothek aus.",
        "oberflaechen": eigen["oberflaechen"], "filamente": []}))
    blicke = json.loads((WURZEL / "werkzeuge/cockpit/ansichten.json").read_text(encoding="utf-8"))
    blicke = {k: v for k, v in blicke.items() if k not in EIGENE_BLICKE}
    blicke["_hinweis"] = "Richtung vom Modellmittelpunkt zur Kamera. z oben, vorne = -y. Gilt für Cockpit und Renders. Eigene Blicke einfach ergänzen."
    neu.append(schreibe(ziel, "werkzeuge/cockpit/ansichten.json", blicke))
    # pyproject ohne die Gruppen des Arbeitsordners
    py = (WURZEL / "pyproject.toml").read_text(encoding="utf-8")
    marke = "# Ab hier nur im Arbeitsordner"
    if marke not in py:
        sys.exit("pyproject.toml: die Marke „Ab hier nur im Arbeitsordner“ fehlt")
    py = re.sub(r"^default-groups = .*\n", "", py.split(marke)[0], flags=re.M).rstrip() + "\n"
    neu.append(schreibe(ziel, "pyproject.toml", py))
    if mit_lock:
        r = subprocess.run(["uv", "lock"], cwd=ziel, capture_output=True, text=True)
        if r.returncode:
            sys.exit("uv lock im Export fehlgeschlagen:\n" + r.stderr[-1500:])
        neu.append("uv.lock")
    return neu


def wendungen():
    eigen, plus, marke = [getpass.getuser(), str(Path.home()), socket.gethostname().split(".")[0]], [], []
    for liste in (WURZEL / ".export-sperrliste", ):
        if liste.is_file():
            for z in liste.read_text(encoding="utf-8").splitlines():
                z = z.strip()
                if not z or z.startswith("#"):
                    continue
                (plus if z.startswith("+") else marke if z.startswith("!") else eigen).append(z.lstrip("+!").strip())
    return [w.lower() for w in eigen if len(w) >= 2], [w.lower() for w in plus], [w.lower() for w in marke]


MUSTER = [(re.compile(r"\b(192\.168|10\.\d{1,3}|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\.\d{1,3}\.\d{1,3}\b"), "Adresse aus einem privaten Netz"),
          (re.compile(r"/Users/[A-Za-z]|/home/[a-z]"), "fester Pfad")]
# Gewollt: Beispiele in Vorlage und Beschreibung, der alte Feldname beim Lesen alter Messblätter
ERLAUBT_ZEILE = [re.compile(r"192\.168\.1\.0/24"), re.compile(r"100\.64\.0\.0/10")]
ERLAUBT_WORT = ["notiz_christian"]
FREMD = ("werkzeuge/cockpit/web/vendor/", "werkzeuge/extern/", "werkzeuge/cockpit/bibliothek/spoolmandb.json")


def texte(ziel, rel):
    """(Bezeichnung, Text) je durchsuchbarem Inhalt; .3mf wird ausgepackt, andere Binärdateien übersprungen."""
    f = ziel / rel
    if rel.endswith(".3mf"):
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                roh = z.read(n)
                if b"\0" not in roh[:8000]:
                    yield f"{rel}!{n}", roh.decode("utf-8", "replace")
        return
    roh = f.read_bytes()
    if b"\0" not in roh[:8000]:
        yield rel, roh.decode("utf-8", "replace")


def pruefen(ziel, liste):
    eigen, plus, marke = wendungen()
    maschine = eigen[:3]      # Benutzername, Heimatverzeichnis, Rechnername
    funde = []
    for rel in liste:
        if rel in ("LICENSE", "NOTICE") or rel.startswith("werkzeuge/lizenzen/") or rel == "uv.lock":
            continue      # Urheberangaben sind gewollt; die Lock-Datei nennt nur Pakete
        fremd = any(rel.startswith(f) for f in FREMD)      # fremder Code und fremde Daten: nur auf diese Maschine prüfen
        for name, text in texte(ziel, rel):
            for nr, zeile in enumerate(text.split("\n"), 1):
                if len(zeile) > 4000 and not any(w in zeile.lower() for w in eigen):
                    continue      # gepackte Bibliotheken: nur auf die eigenen Wendungen
                klein = zeile.lower()
                for w in ERLAUBT_WORT + plus + (marke if rel.startswith("werkzeuge/cockpit/web/") else []):
                    klein = klein.replace(w, "")
                for w in (maschine if fremd else eigen):
                    treffer = re.search(rf"(^|[^a-z0-9]){re.escape(w)}([^a-z0-9]|$)", klein) if len(w) < 3 else w in klein
                    if treffer:
                        funde.append(f"{name}:{nr}: „{w}“ in: {zeile.strip()[:120]}")
                if not fremd and not any(e.search(zeile) for e in ERLAUBT_ZEILE):
                    for m, was in MUSTER:
                        if m.search(zeile):
                            funde.append(f"{name}:{nr}: {was} in: {zeile.strip()[:120]}")
    return funde, len(eigen)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ziel")
    ap.add_argument("--ohne-lock", action="store_true", help="uv.lock nicht erzeugen (kein Netz)")
    a = ap.parse_args()
    ziel = Path(a.ziel).resolve()
    if ziel.exists() and any(ziel.iterdir()):
        sys.exit(f"{ziel} ist nicht leer. Der Export schreibt nur in einen neuen oder leeren Ordner.")
    if WURZEL == ziel or WURZEL in ziel.parents:
        sys.exit("Das Ziel liegt im Arbeitsordner. Nimm einen Ordner außerhalb.")
    ziel.mkdir(parents=True, exist_ok=True)
    liste = kopieren(ziel) + erzeugen(ziel, not a.ohne_lock)
    funde, n = pruefen(ziel, liste)
    print(f"{len(liste)} Dateien nach {ziel} gelegt, geprüft auf {n} Wendungen, private Adressen und feste Pfade.")
    if funde:
        print(f"\n{len(funde)} Fundstellen mit Persönlichem. Erst bereinigen, dann veröffentlichen:\n", file=sys.stderr)
        for f in funde[:200]:
            print("  " + f, file=sys.stderr)
        sys.exit(1)
    print("Nichts Persönliches gefunden. Was die Sperrliste nicht kennt, findet das Skript nicht.")


if __name__ == "__main__":
    main()
