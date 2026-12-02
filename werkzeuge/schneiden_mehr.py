"""Platte mit mehreren Fächern der Box und eigener Qualitätsstufe je Teil schneiden (19.11.2026).

  uv run werkzeuge/schneiden_mehr.py <ziel> <stl>:<fach>[:<prozessprofil>] ... [--stuetzen baum] [--nur-bett] [--rand 5]
                                      [--reihenfolge objekt|schicht] [-s schluessel=wert]

QIDIStudio 2.07 schneidet auf der Kommandozeile kein Teil, das nicht auf Filament 1 liegt ("print is empty" /
"levitating objects", egal ob über --load-filament-ids oder über den Eintrag im Projekt). Deshalb:
1. alle Teile einfarbig schneiden, Teil für Teil (print_sequence by object),
2. im Projekt je Teil die Abweichungen seines Prozessprofils eintragen (Schichthöhe usw.), neu schneiden,
3. im G-Code das Startfach setzen und an jeder Teilgrenze, an der das Fach wechselt, den Filamentwechsel einsetzen –
   ausgeschrieben nach change_filament_gcode des Druckerprofils (schneiden, entladen, laden, in den Auswurf spülen).
Die Druckreihenfolge legt der Slicer fest; sie wird ausgegeben. Ohne Reinigungsturm.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import schneiden as s

BASIS = s.ES["prozess"].format(schicht="0.20")


def wechsel(von, nach, spuelen, temp, temp_hoch, vorschub, rueckzug, z):
    """change_filament_gcode des Profils „Q2 0.4 nozzle" (QIDIStudio 2.07) ausgeschrieben; von/nach = Fach − 1."""
    l1, l2 = spuelen * 0.6, spuelen * 0.4
    b = [f"; === Filamentwechsel Fach {von + 1} -> Fach {nach + 1}, eingesetzt von schneiden_mehr.py ===",
         f"G1 Z{z:.1f} F1200", f"TOOL_CHANGE_START F={von} T={nach}", "BUFFER_MONITORING ENABLE=0", "DISABLE_ALL_SENSOR", "M106 S255",
         "MOVE_TO_TRASH", f"G1 E-10 F{vorschub}", "M400", f"CUT_FILAMENT T={von}", "MOVE_TO_TRASH", "M106 P2 S0",
         f"UNLOAD_T{von}", f"T{nach}", f"M104 S{temp_hoch}", "; FLUSH_START", "M106 S25", "G1 E30 F300", "; FLUSH_END",
         "; FLUSH_START", f"G1 E23.7 F{vorschub}"]
    for _ in range(4):
        b += [f"G1 E{(l1 - 23.7) * 0.02:.3f} F50", f"G1 E{(l1 - 23.7) * 0.23:.3f} F{vorschub}"]
    b += [f"G1 E-{rueckzug:g} F1800", "; FLUSH_END", "; FLUSH_START", "G1 X92 F9000", f"G1 E{rueckzug:g} F300"]
    for _ in range(5):
        b += [f"G1 E{l2 * 0.18:.3f} F{vorschub}", f"G1 E{l2 * 0.02:.3f} F50"]
    b += [f"G1 E-{rueckzug:g} F1800", "; FLUSH_END", "M400", "M106 S255", f"M104 S{temp}", "INIT_SYNC_BUFFER_STATE",
          "BUFFER_MONITORING ENABLE=1", "G1 E10 F25", f"M109 S{temp}", "G1 E-5 F1800", "CLEAR_OOZE", "TOOL_CHANGE_END",
          "G1 Y270 F8000", "M106 S0", "G1 E2 F1800", "ENABLE_ALL_SENSOR", "; === Ende Filamentwechsel ==="]
    return b


def faecher_setzen(ziel, fach_je_teil, spuelen, temp, temp_hoch, vorschub, rueckzug, hoehe):
    import hashlib
    with zipfile.ZipFile(ziel) as z:
        inhalt = {i: z.read(i.filename) for i in z.infolist()}
    schluessel = next(i for i in inhalt if i.filename == "Metadata/plate_1.gcode")
    zeilen = inhalt[schluessel].decode().split("\n")
    folge = []                                            # (Zeile des ersten START, Teil)
    for n, l in enumerate(zeilen):
        m = re.match(r"EXCLUDE_OBJECT_START NAME=(.+?)_id_\d+_copy_\d+$", l)
        if m and (not folge or folge[-1][1] != m.group(1)):
            folge.append((n, m.group(1)))
    namen = [f[1] for f in folge]
    if len(set(namen)) != len(namen) or set(namen) != set(fach_je_teil):
        sys.exit(f"Teile werden nicht nacheinander gedruckt oder fehlen: {namen}")
    start = fach_je_teil[namen[0]] - 1
    einsatz = []
    for (n, name), (_, davor) in zip(folge[1:], folge[:-1]):
        if fach_je_teil[name] != fach_je_teil[davor]:
            stelle = max(i for i in range(n) if zeilen[i].startswith("; stop printing object"))
            # danach in sicherer Höhe über das nächste Teil fahren, erst dort absenken (sonst Fahrt knapp über fertige Teile)
            ziel_xy = next(re.match(r"G1 (X\S+ Y\S+) Z\S+", zeilen[i]) for i in range(stelle, n) if re.match(r"G1 X\S+ Y\S+ Z\S+", zeilen[i])).group(1)
            einsatz.append((stelle + 1, wechsel(fach_je_teil[davor] - 1, fach_je_teil[name] - 1, spuelen, temp, temp_hoch, vorschub, rueckzug, hoehe - 10) + [f"G1 {ziel_xy} F30000"]))
    for stelle, block in reversed(einsatz):
        zeilen[stelle:stelle] = block
    t = "\n".join(zeilen)
    kopf, sep, rest = t.partition("; EXECUTABLE_BLOCK_START")
    rest, z1 = re.subn(r"^(PRINT_START .*EXTRUDER=)0\b", rf"\g<1>{start}", rest, flags=re.M)
    rest, z2 = re.subn(r"^T0$", f"T{start}", rest, count=1, flags=re.M)
    # Ende: das zuletzt geladene Fach entladen, nicht Fach 1 (sonst Fehler QDE_004_008 und Pause am Druckende, Platte 4, 19.11.)
    rest, z3 = re.subn(r"^(UNLOAD_FILAMENT T=)0\b", rf"\g<1>{fach_je_teil[namen[-1]] - 1}", rest, flags=re.M)
    if not sep or z1 != 1 or z2 != 1 or z3 != 1:
        sys.exit("G-Code-Anfang anders als erwartet – nichts geschrieben")
    gcode = (kopf + sep + rest).encode()
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
        for i, d in inhalt.items():
            if i.filename == "Metadata/plate_1.gcode":
                d = gcode
            elif i.filename == "Metadata/plate_1.gcode.md5":
                d = hashlib.md5(gcode).hexdigest().upper().encode()
            z.writestr(i, d)
    print("  druckfolge:", " → ".join(f"{n} (Fach {fach_je_teil[n]})" for n in namen))
    print("  filamentwechsel:", len(einsatz), f"je {30 + spuelen:.0f} mm gespült")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("ziel")
    p.add_argument("teil", nargs="+", help="<stl>:<fach>[:<prozessprofil>]")
    p.add_argument("--filament", default=s.ES["filament"])
    p.add_argument("--platte", default=s.ES["platte"])
    p.add_argument("--stuetzen", choices=["aus", "baum", "normal"], default="aus")
    p.add_argument("--nur-bett", action="store_true")
    p.add_argument("--rand", type=float)
    p.add_argument("--spuelen", type=float, default=200.0, help="Spüllänge je Wechsel in mm Filament (zusätzlich zu 30 mm Vorlauf)")
    p.add_argument("-s", action="append", default=[])
    p.add_argument("-f", action="append", default=[], metavar="schluessel=wert", help="Filamentwert überschreiben (wie schneiden.py)")
    a = p.parse_args()
    if "qidi" not in os.path.basename(s.programm()).lower():
        # Der Filamentwechsel wird von Hand in den G-Code gesetzt, nach den Marken und Makros von QIDI Studio und der QIDI Box.
        # OrcaSlicer schreibt die Teilgrenzen anders (geprüft 02.12.2026 mit 2.5.3); ungeprüft geht hier nichts an den Drucker.
        sys.exit("schneiden_mehr.py geht nur mit QIDI Studio (slicer.programm in einstellungen.toml). "
                 "Mit anderen Slicern: je Fach eine Platte mit schneiden.py --fach N.")
    teile = []
    for t in a.teil:
        f = t.split(":")
        teile.append((os.path.abspath(f[0]), int(f[1]), f[2] if len(f) > 2 else BASIS))

    basis = s.flach("process", BASIS)
    prozess = dict(basis)
    prozess.update(curr_bed_type=a.platte, enable_prime_tower="0",
                   print_sequence="by object")
    if a.stuetzen != "aus":
        prozess.update(enable_support="1", support_type="tree(auto)" if a.stuetzen == "baum" else "normal(auto)")
        if a.nur_bett:
            prozess["support_on_build_plate_only"] = "1"
    if a.rand is not None:
        prozess.update(brim_type="outer_only", brim_width=str(a.rand))
    for kv in a.s:
        k, v = kv.split("=", 1)
        prozess[k] = v
    filament = s.filament_laden(a.filament, a.f)
    maschine = s.flach("machine", s.DRUCKER)
    maschine["machine_end_gcode"] = re.sub(r"\\n?PRINT_END\s*$|\n?PRINT_END\s*$", "", maschine["machine_end_gcode"])

    ziel = os.path.abspath(a.ziel)
    if not ziel.endswith(".gcode.3mf"):
        ziel += ".gcode.3mf"
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    qs = s.programm()
    with tempfile.TemporaryDirectory() as t:
        for n, d in (("machine", maschine), ("process", prozess), ("filament", filament)):
            json.dump(d, open(f"{t}/{n}.json", "w"))
        r = subprocess.run([qs, "--debug", "2", "--load-settings", f"{t}/machine.json;{t}/process.json",
                            "--load-filaments", f"{t}/filament.json", "--arrange", "1", "--orient", "0",
                            "--slice", "0", "--export-3mf", f"{t}/eins.3mf", *[x[0] for x in teile]], capture_output=True, text=True)
        if not os.path.exists(f"{t}/eins.3mf"):
            sys.stderr.write((r.stdout + r.stderr)[-2500:]); sys.exit("Durchgang 1 fehlgeschlagen")
        with zipfile.ZipFile(f"{t}/eins.3mf") as z:
            z.extractall(f"{t}/x")
        for f in os.listdir(f"{t}/x/Metadata"):
            if ".gcode" in f:
                os.remove(f"{t}/x/Metadata/{f}")
        ms = open(f"{t}/x/Metadata/model_settings.config").read()
        for stl, fach, profil in teile:
            name = os.path.basename(stl)
            eigen = {k: v for k, v in s.flach("process", profil).items()
                     if basis.get(k) != v and k not in ("name", "type", "from", "setting_id", "print_settings_id", "description", "compatible_printers", "filename_format")}
            zus = "".join(f'\n    <metadata key="{k}" value="{v if not isinstance(v, list) else v[0]}"/>' for k, v in eigen.items())
            muster = re.compile(r'(<object id="\d+"[^>]*>\s*<metadata key="name" value="' + re.escape(name) + r'"/>\s*<metadata key="extruder" value=")1("/>)')
            if len(muster.findall(ms)) != 1:
                sys.exit(f"Teil {name} nicht eindeutig im Projekt")
            ms = muster.sub(lambda m: m.group(1) + "1" + m.group(2) + zus, ms)
        open(f"{t}/x/Metadata/model_settings.config", "w").write(ms)
        shutil.make_archive(f"{t}/zwei", "zip", f"{t}/x")
        os.rename(f"{t}/zwei.zip", f"{t}/zwei.3mf")
        if os.path.exists(ziel):
            os.remove(ziel)
        r = subprocess.run([qs, "--debug", "2", "--slice", "0", "--export-3mf", ziel, f"{t}/zwei.3mf"], capture_output=True, text=True)
        if os.environ.get("SCHNEIDEN_LOG"):
            open(os.environ["SCHNEIDEN_LOG"], "w").write(r.stdout + r.stderr)
    if r.returncode or not os.path.exists(ziel):
        sys.stderr.write((r.stdout + r.stderr)[-2500:]); sys.exit(f"Durchgang 2 fehlgeschlagen (Code {r.returncode})")
    faecher_setzen(ziel, {os.path.basename(x[0]): x[1] for x in teile}, a.spuelen,
                   temp=int(filament["nozzle_temperature"][0]), temp_hoch=int(filament["nozzle_temperature_range_high"][0]),
                   vorschub=round(float(filament["filament_max_volumetric_speed"][0]) / 2.405 * 60),
                   rueckzug=float(maschine["retract_length_toolchange"][0]), hoehe=float(maschine["extruder_clearance_height_to_rod"]))
    print(os.path.relpath(ziel))
    for k, v in s.kennzahlen(ziel).items():
        print(f"  {k}: {v}")
    with zipfile.ZipFile(ziel) as z:
        platten = [n for n in z.namelist() if re.search(r"plate_\d+\.gcode$", n)]
        g = z.read("Metadata/plate_1.gcode").decode()
    print("  platten:", len(platten))
    for zeile in re.findall(r"^(?:PRINT_START.*|T\d+|UNLOAD_T\d+|TOOL_CHANGE_START.*|PRINT_END.*|EXCLUDE_OBJECT_DEFINE NAME=\S+ CENTER=[\d.,]+)", g, flags=re.M):
        print("  ", zeile)
    print("  schichthöhen:", sorted({round(float(x), 2) for x in re.findall(r"^; LAYER_HEIGHT: (\S+)$", g, flags=re.M)}))


if __name__ == "__main__":
    main()
