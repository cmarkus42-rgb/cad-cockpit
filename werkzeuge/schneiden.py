#!/usr/bin/env python3
"""Schneidet STL mit dem Slicer auf der Kommandozeile (QIDIStudio) und meldet Zeit und Filament.

  uv run werkzeuge/schneiden.py <ziel.3mf> <stl> [<stl> ...] [--schicht 0.20] [--filament "QIDI PLA Rapido"]
      [--stuetzen aus|baum|normal] [--nur-bett] [--rand 5] [--fuellung 15] [--waende 3] [-s schluessel=wert]

Ergebnis: <ziel>.gcode.3mf (druckfertig) und eine Zeile je Kennzahl. Slicer, Profile und Drucker stehen in
einstellungen.toml (Vorlage: einstellungen.vorlage.toml). Die Systemprofile des Slicers erben voneinander; die Kommandozeile löst das nicht auf, deshalb
werden sie hier flachgerechnet. Nichts wird an den Drucker geschickt.
"""
import argparse, glob, json, os, re, subprocess, sys, tempfile, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import einstellungen as ein
from ablage import auslagern

ES = ein.E["slicer"]
DRUCKER = ES["drucker"]


def programm():
    return str(ein.slicer())


def lade_alle(art):
    return {d["name"]: d for d in (json.load(open(f)) for f in glob.glob(f"{ein.profile()}/{art}/**/*.json", recursive=True)) if "name" in d}


def flach(art, name):
    alle = lade_alle(art)
    if name not in alle:
        sys.exit(f"Profil nicht gefunden: {art}/{name}")
    kette, n = [], name
    while n:
        kette.append(alle[n])
        n = alle[n].get("inherits")
    aus = {}
    for d in reversed(kette):
        aus.update(d)
    aus.pop("inherits", None)
    aus.update(name=name, type=art, **{"from": "system"})
    return aus


def kennzahlen(pfad):
    """Zeit, Filament und Warnungen aus Metadata/slice_info.config; legt das Plattenbild neben die Datei."""
    with zipfile.ZipFile(pfad) as z:
        info = z.read("Metadata/slice_info.config").decode("utf8", "replace")
        if "Metadata/plate_1.png" in z.namelist():
            open(pfad.replace(".gcode.3mf", ".png"), "wb").write(z.read("Metadata/plate_1.png"))
    aus = {}
    m = re.search(r'key="prediction" value="(\d+)"', info)
    if m:
        sek = int(m.group(1))
        aus["zeit"] = f"{sek // 3600} h {sek % 3600 // 60:02d} min"
    m = re.search(r'used_m="([\d.]+)" used_g="([\d.]+)"', info)
    if m:
        aus["filament"] = f"{m.group(1)} m, {m.group(2)} g, {float(m.group(1)) * 2.405:.1f} cm3"
    m = re.search(r'key="support_used" value="(\w+)"', info)
    if m:
        aus["stuetzen"] = "ja" if m.group(1) == "true" else "nein"
    warn = re.findall(r'<warning msg="([^"]+)"', info)
    if warn:
        # Bekannte Meldung erklären: jedes PLA-Profil trägt 45 °C als Erweichungstemperatur (temperature_vitrification),
        # das Bett läuft mit 55–60 °C. Die Meldung heißt nur: Drucker offen lassen. Kein Fehler im Schnitt.
        erklaert = {"bed_temperature_too_high_than_filament":
                    "Bett wärmer als die Erweichungstemperatur des Filaments laut Profil (PLA: 45 °C) – erwartet, Tür und Deckel offen lassen"}
        aus["warnung"] = ", ".join(erklaert.get(w, w) for w in warn)
    return aus


def fach_setzen(ziel, fach):
    """Druck aus einem anderen Fach der Box: im G-Code EXTRUDER=<n> beim PRINT_START und T<n> statt T0 (n = Fach − 1).
    Der Weg über den Slicer (mehrere Filamente laden, --load-filament-ids) schneidet in QIDIStudio 2.07 ein leeres Teil.
    Die Makros des Druckers (gelesen 19.11.2026): PRINT_START reicht EXTRUDER an BOX_PRINT_START weiter,
    T<n> lädt das Fach aus save_variables value_t<n> (Vorgabe slot<n>)."""
    import hashlib, shutil
    n = fach - 1
    neu = ziel + ".tmp"
    with zipfile.ZipFile(ziel) as alt, zipfile.ZipFile(neu, "w", zipfile.ZIP_DEFLATED) as z:
        gcode = None
        for i in alt.infolist():
            d = alt.read(i.filename)
            if i.filename == "Metadata/plate_1.gcode":
                t = d.decode()
                kopf, sep, rest = t.partition("; EXECUTABLE_BLOCK_START")
                rest, z1 = re.subn(r"^(PRINT_START .*EXTRUDER=)0\b", rf"\g<1>{n}", rest, flags=re.M)
                rest, z2 = re.subn(r"^T0$", f"T{n}", rest, flags=re.M)
                # Ende: UNLOAD_FILAMENT T=0 würde Fach 1 entladen wollen -> Fehler QDE_004_008, Druck bleibt in Pause (Platte 4, 19.11.)
                rest, z3 = re.subn(r"^(UNLOAD_FILAMENT T=)0\b", rf"\g<1>{n}", rest, flags=re.M)
                if not sep or z1 != 1 or z2 != 1 or z3 != 1 or re.search(r"^T\d+$", rest, flags=re.M).group() != f"T{n}":
                    os.remove(neu)
                    sys.exit(f"Fachwahl: G-Code anders als erwartet (PRINT_START {z1}×, T0 {z2}×) – nichts geändert")
                d = gcode = (kopf + sep + rest).encode()
            elif i.filename == "Metadata/plate_1.gcode.md5":
                continue
            z.writestr(i, d)
        z.writestr("Metadata/plate_1.gcode.md5", hashlib.md5(gcode).hexdigest().upper())
    shutil.move(neu, ziel)


# PLA nicht mit den Höchstwerten des Profils drucken (Vorgabe seit 20.11.2026, gilt schon beim Prototyp):
# 220 °C / Bett 60 / geschlossene Kammer (41–43 °C) gaben raue, verzogene Außenwände; mit diesen Werten und offenem
# Drucker (Tür + Abdeckung, Kammer ~29 °C) wurde dasselbe Teil einwandfrei.
PLA_KUEHL = {"nozzle_temperature": "210", "nozzle_temperature_initial_layer": "215", "textured_plate_temp": "55",
             "textured_plate_temp_initial_layer": "55", "filament_max_volumetric_speed": "10"}


def filament_laden(name, ueberschreiben=()):
    """Filamentprofil laden; PLA bekommt PLA_KUEHL, -f schluessel=wert geht vor."""
    filament = flach("filament", ES["filament_profil"].format(filament=name, drucker=DRUCKER))
    werte = dict(PLA_KUEHL) if "PLA" in name.upper() else {}
    for kv in ueberschreiben:
        k, v = kv.split("=", 1)
        werte[k] = v
    for k, v in werte.items():
        if k not in filament:
            sys.exit(f"Filamentwert {k} gibt es im Profil nicht")
        filament[k] = [v] * len(filament[k]) if isinstance(filament[k], list) else v
    return filament


def main():
    p = argparse.ArgumentParser()
    p.add_argument("ziel")
    p.add_argument("stl", nargs="+")
    p.add_argument("--schicht", default="0.20")
    p.add_argument("--prozess", help="Prozessprofil, sonst slicer.prozess aus den Einstellungen ('" + ES["prozess"] + "')")
    p.add_argument("--filament", default=ES["filament"])
    p.add_argument("--fach", type=int, default=1, choices=[1, 2, 3, 4],
                   help="Fach der QIDI Box, aus dem gedruckt wird (1 = links); alle Teile der Platte aus diesem Fach")
    p.add_argument("--platte", default=ES["platte"], help="Druckplatte; bestimmt die Betttemperatur")
    p.add_argument("--stuetzen", choices=["aus", "baum", "normal"], default="aus")
    p.add_argument("--nur-bett", action="store_true")
    p.add_argument("--rand", type=float, help="Brim-Breite in mm")
    p.add_argument("--fuellung", type=int)
    p.add_argument("--waende", type=int)
    p.add_argument("--ausrichten", action="store_true", help="Slicer darf die Lage selbst wählen (sonst wie im STL)")
    p.add_argument("-s", action="append", default=[], metavar="schluessel=wert")
    p.add_argument("-f", action="append", default=[], metavar="schluessel=wert",
                   help="Filamentwert überschreiben, z. B. -f nozzle_temperature=205 (PLA hat schon die kühlen Vorgaben PLA_KUEHL)")
    a = p.parse_args()

    prozess = flach("process", a.prozess or ES["prozess"].format(schicht=a.schicht))
    prozess["curr_bed_type"] = a.platte
    if a.stuetzen != "aus":
        prozess.update(enable_support="1", support_type="tree(auto)" if a.stuetzen == "baum" else "normal(auto)")
        if a.nur_bett:
            prozess["support_on_build_plate_only"] = "1"
    if a.rand is not None:
        prozess.update(brim_type="outer_only", brim_width=str(a.rand))
    if a.fuellung is not None:
        prozess["sparse_infill_density"] = f"{a.fuellung}%"
    if a.waende is not None:
        prozess["wall_loops"] = str(a.waende)
    for kv in a.s:
        k, v = kv.split("=", 1)
        prozess[k] = v

    ziel = os.path.abspath(a.ziel)
    if not ziel.endswith(".gcode.3mf"):
        ziel = re.sub(r"(\.3mf)?$", ".gcode.3mf", ziel, count=1)
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    maschine = flach("machine", DRUCKER)
    # Das Profil von QIDIStudio 2.07 ruft am Ende PRINT_END auf. Auf der Firmware des Druckers (Stand 18.11.2026)
    # endet dieses Makro mit SDCARD_RESET_FILE, das Klipper aus einer laufenden Datei ablehnt: Der fertige Druck
    # steht dann als "error" im Verlauf und das Auto-Aus greift nicht. Qidis eigene Testdateien haben die Zeile nicht.
    maschine["machine_end_gcode"] = re.sub(r"\\n?PRINT_END\s*$|\n?PRINT_END\s*$", "", maschine["machine_end_gcode"])
    with tempfile.TemporaryDirectory() as t:
        dateien = {}
        filament = filament_laden(a.filament, a.f)
        for art, d in (("machine", maschine), ("process", prozess), ("filament", filament)):
            dateien[art] = f"{t}/{art}.json"
            json.dump(d, open(dateien[art], "w"))
        befehl = [programm(), "--debug", "2", "--load-settings", f"{dateien['machine']};{dateien['process']}",
                  "--load-filaments", dateien["filament"], "--arrange", "1", "--orient", "1" if a.ausrichten else "0",
                  "--slice", "0", "--export-3mf", ziel, *[os.path.abspath(s) for s in a.stl]]
        r = subprocess.run(befehl, capture_output=True, text=True)
    if r.returncode or not os.path.exists(ziel):
        sys.stderr.write((r.stdout + r.stderr)[-3000:])
        sys.exit(f"Schneiden fehlgeschlagen (Code {r.returncode})")
    if a.fach > 1:
        fach_setzen(ziel, a.fach)
    k = kennzahlen(ziel)
    k["fach"] = a.fach
    if auslagern(ziel):
        k["ablage"] = str(ein.ablage())      # groß: liegt dort, im Projekt ein Verweis
    print(os.path.relpath(ziel))
    for schl, wert in k.items():
        print(f"  {schl}: {wert}")


if __name__ == "__main__":
    main()
