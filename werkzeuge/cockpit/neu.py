"""Hook (UserPromptSubmit): meldet der Session ungelesenes Cockpit-Feedback aller Projekte.
Gibt nur etwas aus, wenn es Neues gibt. Gelesen = Name steht in cockpit/feedback/.gelesen.
    uv run werkzeuge/cockpit/neu.py [--projekt <p> [--projekt ...]]
Mit --projekt nur diese Projekte melden und als gelesen markieren (eine Session je Projekt,
damit Wächter paralleler Sessions sich nichts wegnehmen). Ohne: alle Projekte.
"""
import json, sys
from pathlib import Path

PROJEKTE = Path(__file__).resolve().parent.parent.parent / "projekte"
NUR = {sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--projekt"}
unbekannt = NUR - {p.name for p in PROJEKTE.iterdir() if p.is_dir()}
if unbekannt:
    sys.exit(f"neu.py: unbekanntes Projekt {', '.join(sorted(unbekannt))}")
def gewollt(d):  # d = projekte/<p>/cockpit/<feedback|messen>
    return not NUR or d.parent.parent.name in NUR
zeilen = []
for fd in filter(gewollt, sorted(PROJEKTE.glob("*/cockpit/feedback"))):
    gel_datei = fd / ".gelesen"
    gelesen = set(gel_datei.read_text().split()) if gel_datei.exists() else set()
    neu = [f for f in sorted(fd.glob("*.json")) if f.stem not in gelesen]
    for f in neu:
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        marken = []
        for i, m in enumerate(d.get("marken", []), 1):
            if m["typ"] == "punkt":
                marken.append(f"  {i}. Punkt {m['pos']} auf {m.get('teil')}: {m.get('text') or '-'}")
            elif m["typ"] == "mass":
                marken.append(f"  {i}. Maß {m.get('d')} mm von {m['a']} nach {m.get('b')}: {m.get('text') or '-'}")
            elif m["typ"] == "linie":
                pk = m["punkte"]
                marken.append(f"  {i}. Linie, {len(pk)} Punkte, {int(m.get('aufModell', 0)*100)} % auf dem Modell, "
                              f"von {pk[0]} bis {pk[-1]}: {m.get('text') or '-'}")
        k = d.get("kamera", {})
        zeilen.append(
            f"[Cockpit-Feedback {fd.parent.parent.name} {f.stem}] Version {d.get('version')}"
            + (f" vs {d.get('vergleich')}" if d.get("vergleich") else "")
            + f", Ansicht {d.get('ansicht') or 'frei'}, Modus {d.get('modus')}, Schnitt {d.get('schnitt')}\n"
            + f"  Notiz: {d.get('notiz') or '-'}\n"
            + ("\n".join(marken) + "\n" if marken else "")
            + f"  Bild: {fd.parent.parent / d['bild'] if d.get('bild') else '-'}  (mit Read ansehen)\n"
            + f"  Kamera: {json.dumps(k)}"
        )
    if neu:
        with open(gel_datei, "a") as g:
            g.write("".join(f.stem + "\n" for f in neu))
# Messblätter: Werte sind eingetragen
for md in filter(gewollt, sorted(PROJEKTE.glob("*/cockpit/messen"))):
    gel_datei = md / ".gelesen"
    gelesen = set(gel_datei.read_text().split()) if gel_datei.exists() else set()
    neu = []
    for f in sorted(md.glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if not d.get("eingetragen") or f"{f.stem}@{d['eingetragen']}" in gelesen:
            continue
        neu.append(f"{f.stem}@{d['eingetragen']}")
        werte = "\n".join(f"  {m['key'].upper()}  {m.get('label')}: {m.get('wert') if m.get('wert') not in (None, '') else '-'} {m.get('einheit', 'mm')}"
                          + (f"   (Annahme war {m['annahme']})" if m.get("annahme") is not None else "")
                          for m in d.get("masse", []))
        zeilen.append(f"[Messblatt {md.parent.parent.name} {f.stem}] {d.get('titel')}\n{werte}\n"
                      f"  Notiz: {d.get('anmerkung') or d.get('notiz_christian') or '-'}\n  Datei: {f}")
    if neu:
        with open(gel_datei, "a") as g:
            g.write("".join(n + "\n" for n in neu))
if zeilen:
    print("Im CAD-Cockpit sind Ansichten oder Maße angekommen. Bilder ansehen, bevor du antwortest:\n" + "\n\n".join(zeilen))
