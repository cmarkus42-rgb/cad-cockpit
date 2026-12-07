#!/usr/bin/env python3
"""Druckschlange: Sessions reihen geschnittene Platten ein, der Mensch startet sie am Drucker, wenn die vorige abgeräumt ist.

    uv run werkzeuge/druckschlange/dienst.py [--port 8742]

Drucker (Moonraker), Kamera, Steckdose, Port und erlaubte Netze: einstellungen.toml. Ohne Drucker zeigt der Dienst nur die Liste.

    GET  /                  Seite (Deck, eigener Rechner, Handy aus den Netzen in dienste.netze)
    GET  /hilfe             Anleitung für Sessions (Text)
    GET  /api/stand         Drucker, Fächer, Schlange, Verlauf (JSON)
    GET  /kamera            aktuelles Bild der Druckerkamera
    GET  /bild/<id>         Plattenbild eines Eintrags
    POST /api/neu           {"quelle": "/pfad/x.gcode.3mf", "projekt": …, "notiz": …, "von": …, "filament": {"3": "…"}}  nur eigener Rechner
    POST /api/probe/<id>    alle Prüfungen eines Starts, ohne einzuschalten, hochzuladen oder zu starten
    POST /api/start/<id>    {"bestaetigt": ["platte", "tuer", "hinweise"]}  Start durch den Menschen
    POST /api/fach/<id>     {"3": 1}  Platte aus einem anderen Fach drucken (schreibt die eingereihte Kopie um)
    POST /api/hoch/<id>     eine Stelle nach vorn
    POST /api/entfernen/<id>
    POST /api/nochmal/<id>  eine gedruckte, abgebrochene oder entfernte Platte noch einmal einreihen (aus der Quelle im Projekt,
                            Fach wie geschnitten; auch mehrfach, z. B. dieselbe Platte in mehreren Farben)
    POST /api/faecher       {"3": {"name": "…", "farbe": "#…"}}
    POST /api/notaus        laufenden Druck anhalten und Düsenheizung aus (Knopf in der Seite)
    POST /api/trocknen      {"temp": 45, "stunden": 6}  Filament in der Box trocknen, Licht aus (Makro aus klipper/trocknen.cfg);
                            schaltet den Drucker ein, wenn er aus ist; nicht während eines Drucks oder Starts
    POST /api/trocknen/stopp  Trocknung beenden

Die Druckaufsicht (aufsicht.py) beobachtet jeden laufenden Druck, auch direkt gestartete, meldet Auffälligkeiten
und hält bei klarem Blob-Verdacht selbst an (Not-Aus, abschaltbar in daten/aufsicht.json).

Der Start ist immer derselbe Ablauf: Prüfen -> Dose an, falls aus -> auf Klipper warten -> Fächer prüfen ->
hochladen -> starten -> bestätigen, dass er druckt. Ein Wächter meldet das Ende (coop melden).
Hochladen und Starten löst nur der Startknopf aus – das ist das Go des Menschen je Platte. Sessions reihen nur ein.
"""
import argparse, datetime, hashlib, html, json, pathlib, re, shutil, subprocess, sys, threading, time, uuid, zipfile
import urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import einstellungen as ein
import aufsicht
from ablage import auslagern, loeschen   # große Kopien außerhalb der Cloud-Synchronisation (ablage.ordner)

HIER = pathlib.Path(__file__).resolve().parent
DATEN = HIER / "daten"
SCHLANGE = DATEN / "schlange.json"
FAECHER = DATEN / "faecher.json"
PORT = int(ein.E["druckschlange"]["port"])
MOONRAKER = ein.moonraker()      # leer = kein Drucker eingestellt
KAMERA = ein.kamera()
DOSE = ein.steckdose()
TROCKNEN = DATEN / "trocknen.json"   # Ende der laufenden Trocknung, nur für die Anzeige
BOX_HEIZUNG, BOX_FUEHLER, TROCKEN_MAKRO = "heater_generic heater_box1", "aht20_f heater_box1", "gcode_macro TROCKNEN_LEISE"
SPERRE = threading.RLock()          # schlange.json
STARTSPERRE = threading.Lock()      # ein Start zur Zeit
OFFEN = ("wartet", "startet", "druckt")

FAECHER_VORGABE = {n: {"name": "", "farbe": ""} for n in "1234"}   # in der Seite änderbar; sonst liest der Dienst die Box


def jetzt():
    return datetime.datetime.now().isoformat(timespec="seconds")


# ---------- Ablage ----------

def lesen():
    with SPERRE:
        if SCHLANGE.exists():
            return json.loads(SCHLANGE.read_text(encoding="utf-8"))
        return {"naechste": 1, "eintraege": []}


def schreiben(d):
    with SPERRE:
        tmp = SCHLANGE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(SCHLANGE)


BOX = DATEN / "box.json"                 # zuletzt vom Drucker gelesene Belegung (gilt weiter, wenn er aus ist)
TABELLE = DATEN / "qidi_filamente.json"  # Nummern der Box -> Filament, Farbe, Hersteller (officiall_filas_list.cfg)


def tabelle():
    if TABELLE.exists():
        return json.loads(TABELLE.read_text(encoding="utf-8"))
    with urllib.request.urlopen(f"{MOONRAKER}/server/files/config/officiall_filas_list.cfg", timeout=5) as r:
        text = r.read().decode("utf8", "replace")
    t, abschnitt = {"fila": {}, "farbe": {}, "hersteller": {}}, None
    for zeile in text.splitlines():
        m = re.match(r"\[(\w+)\]", zeile.strip())
        if m:
            abschnitt = m.group(1)
            continue
        if "=" not in zeile or not abschnitt:
            continue
        k, v = (x.strip() for x in zeile.split("=", 1))
        if abschnitt.startswith("fila") and abschnitt[4:].isdigit():
            t["fila"].setdefault(abschnitt[4:], {})[k] = v
        elif abschnitt == "colordict":
            t["farbe"][k] = v
        elif abschnitt == "vendor_list":
            t["hersteller"][k] = v
    TABELLE.write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    return t


def box_auswerten(v):
    """save_variables der Box: filament_slotN / color_slotN / vendor_slotN sind Nummern in der Tabelle, slotN > 0 = belegt.
    Das wird am Drucker eingestellt, wenn eine Spule gewechselt wird (gelesen 25.11.2026)."""
    t, box = tabelle(), {}
    for i in range(4):
        fil, col, ven = (str(v.get(f"{k}_slot{i}", "")) for k in ("filament", "color", "vendor"))
        f = t["fila"].get(fil, {})
        hersteller = t["hersteller"].get(ven, "")
        name = " ".join(x for x in (hersteller if hersteller not in ("", "Generic") else "", f.get("filament", "")) if x)
        box[str(i + 1)] = {"name": name, "typ": f.get("type", ""), "farbe": t["farbe"].get(col, ""),
                           "belegt": int(v.get(f"slot{i}", 0) or 0) > 0, "sig": f"{fil}/{col}/{ven}"}
    return box


def faecher():
    """Belegung vom Drucker; ein eigener Name (z. B. „PolyTerra Sunrise“) gilt nur, solange das Fach am Drucker
    nicht umgestellt wird (gleiche sig)."""
    hand = json.loads(FAECHER.read_text(encoding="utf-8")) if FAECHER.exists() else {}
    box = json.loads(BOX.read_text(encoding="utf-8")) if BOX.exists() else {}
    aus = {}
    for n in ("1", "2", "3", "4"):
        b, h = box.get(n), hand.get(n) or {}
        if not b:
            v = FAECHER_VORGABE[n]
            aus[n] = {"name": h.get("name") or v["name"], "farbe": h.get("farbe") or v["farbe"], "material": "", "eigen": False}
            continue
        eigen = bool(h.get("name")) and h.get("sig") == b["sig"]
        aus[n] = {"name": h["name"] if eigen else b["name"], "farbe": (h.get("farbe") if eigen and h.get("farbe") else b["farbe"]),
                  "material": b["typ"], "drucker": b["name"], "eigen": eigen, "belegt": b["belegt"], "sig": b["sig"]}
    return aus


def aendern(eid, fn):
    """fn(eintrag) unter Sperre; liefert den geänderten Eintrag."""
    with SPERRE:
        d = lesen()
        for e in d["eintraege"]:
            if e["id"] == eid:
                fn(e)
                schreiben(d)
                return e
    return None


def schritt(eid, text):
    aendern(eid, lambda e: e.setdefault("schritte", []).append({"zeit": jetzt(), "text": text}))


def eintrag(eid):
    return next((e for e in lesen()["eintraege"] if e["id"] == eid), None)


def sha(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def kennzahlen(pfad):
    """Alles, was der Eintrag zeigt, aus der .gcode.3mf selbst – nicht aus Angaben der Session."""
    k = {"faecher": [], "warnungen": [], "teile": []}
    with zipfile.ZipFile(pfad) as z:
        info = z.read("Metadata/slice_info.config").decode("utf8", "replace")
        try:
            ps = json.loads(z.read("Metadata/project_settings.config"))
        except Exception:
            ps = {}
        g = z.read("Metadata/plate_1.gcode").decode("utf8", "replace")
        bild = z.read("Metadata/plate_1.png") if "Metadata/plate_1.png" in z.namelist() else None
    m = re.search(r'key="prediction" value="(\d+)"', info)
    k["zeit_s"] = int(m.group(1)) if m else None
    gr = [float(x) for x in re.findall(r'used_g="([\d.]+)"', info)]
    me = [float(x) for x in re.findall(r'used_m="([\d.]+)"', info)]
    k["gramm"] = round(sum(gr), 1) if gr else None
    k["meter"] = round(sum(me), 2) if me else None
    k["material"] = sorted(set(re.findall(r'<filament [^>]*\stype="(\w+)"', info))) or ps.get("filament_type", [])[:1]
    k["stuetzen"] = 'key="support_used" value="true"' in info
    k["teile"] = [re.sub(r"\.stl(_id_\d+_copy_\d+)?$", "", n) for n in re.findall(r'<object [^>]*name="([^"]+)"', info)]
    erklaert = {"bed_temperature_too_high_than_filament": "Bett wärmer als Erweichungstemperatur laut Profil – bei PLA erwartet, Drucker offen lassen"}
    k["warnungen"] = [erklaert.get(w, w) for w in re.findall(r'<warning msg="([^"]+)"', info)]
    k["schicht"] = ps.get("layer_height")
    k["prozess"] = ps.get("print_settings_id")
    k["duese"] = (ps.get("nozzle_temperature") or [None])[0]
    k["bett"] = (ps.get("textured_plate_temp") or [None])[0]
    # Fächer aus dem G-Code: T<n> nach dem Kopf (schneiden.py setzt T<Fach-1>, schneiden_mehr.py mehrere)
    rumpf = g.partition("; EXECUTABLE_BLOCK_START")[2] or g
    k["faecher"] = sorted({int(t) + 1 for t in re.findall(r"^T(\d+)\s*$", rumpf, flags=re.M)}) or [1]
    return k, bild


# Stellen im G-Code, die ein Fach nennen (Werkzeug = Fach − 1); gesetzt von schneiden.py (fach_setzen)
# und schneiden_mehr.py (wechsel, faecher_setzen). Alle gleichzeitig umstellen, damit auch ein Tausch 1<->3 geht.
FACH_STELLEN = [r"^(PRINT_START .*EXTRUDER=)(\d+)\b", r"^(T)(\d+)(?=\s*$)", r"^(UNLOAD_T)(\d+)(?=\s*$)",
                r"^(UNLOAD_FILAMENT T=)(\d+)\b"]


def fach_umstellen(e, zuordnung):
    """zuordnung {altes Fach: neues Fach} – schreibt die eingereihte Kopie um (nicht die Quelle der Session)."""
    zuordnung = {int(a): int(b) for a, b in zuordnung.items() if int(a) != int(b)}
    if not zuordnung:
        return e
    if any(a not in e["faecher"] or not 1 <= b <= 4 for a, b in zuordnung.items()):
        raise ValueError("Fach gibt es auf dieser Platte nicht oder außerhalb 1–4")
    neu_faecher = sorted({zuordnung.get(f, f) for f in e["faecher"]})
    if len(neu_faecher) != len(e["faecher"]):
        raise ValueError("zwei Teile würden dasselbe Fach bekommen – das geht nur mit neuem Schnitt")
    werkzeug = {a - 1: b - 1 for a, b in zuordnung.items()}
    alt = DATEN / e["id"] / e["name"]
    name = e["name"]
    if len(e["faecher"]) == 1:
        name = re.sub(r"fach\d", f"fach{neu_faecher[0]}", name) if re.search(r"fach\d", name) else \
            name.replace(".gcode.3mf", f"-fach{neu_faecher[0]}.gcode.3mf")
    neu = DATEN / e["id"] / (name + ".tmp")
    with zipfile.ZipFile(alt) as z_alt, zipfile.ZipFile(neu, "w", zipfile.ZIP_DEFLATED) as z:
        gcode = None
        for i in z_alt.infolist():
            d = z_alt.read(i.filename)
            if i.filename == "Metadata/plate_1.gcode":
                kopf, sep, rest = d.decode().partition("; EXECUTABLE_BLOCK_START")
                if not sep:
                    raise ValueError("G-Code ohne EXECUTABLE_BLOCK_START – nicht umgestellt")
                for muster in FACH_STELLEN:
                    rest = re.sub(muster, lambda m: m.group(1) + str(werkzeug.get(int(m.group(2)), int(m.group(2)))), rest, flags=re.M)
                d = gcode = (kopf + sep + rest).encode()
            elif i.filename == "Metadata/plate_1.gcode.md5":
                continue
            z.writestr(i, d)
        z.writestr("Metadata/plate_1.gcode.md5", hashlib.md5(gcode).hexdigest().upper())
    rumpf = gcode.decode().partition("; EXECUTABLE_BLOCK_START")[2]
    pruef = sorted({int(t) + 1 for t in re.findall(r"^T(\d+)\s*$", rumpf, flags=re.M)})
    if pruef != neu_faecher:
        neu.unlink()
        raise ValueError(f"Umstellung ergibt Fächer {pruef} statt {neu_faecher} – nichts geändert")
    loeschen(alt)
    neu.rename(DATEN / e["id"] / name)
    auslagern(DATEN / e["id"] / name)
    fa = faecher()

    def setzen(x):
        x.setdefault("faecher_geschnitten", x["faecher"])
        x.update(name=name, faecher=neu_faecher,
                 filament={str(f): fa.get(str(f), {}).get("name", "") for f in neu_faecher},
                 box_sig={str(f): fa.get(str(f), {}).get("sig") for f in neu_faecher})
        x.setdefault("schritte", []).append({"zeit": jetzt(), "text": "Fach umgestellt: " +
                                             ", ".join(f"{a} → {b}" for a, b in zuordnung.items())})
    return aendern(e["id"], setzen)


# ---------- Drucker ----------

def holen(url, timeout=4, daten=None, methode=None):
    req = urllib.request.Request(url, data=daten, method=methode)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def dose():
    if not DOSE:
        return None
    try:
        return bool(holen(f"{DOSE}/Switch.GetStatus?id=0", 3).get("output"))
    except Exception:
        return None


_cache = {"zeit": 0, "wert": None}


def drucker(frisch=False):
    """Zustand für Anzeige und Prüfungen. Fächer: runout_button 0 = Filament da (geprüft 24.11.: 1–3 belegt, 4 leer)."""
    if not frisch and time.time() - _cache["zeit"] < 3 and _cache["wert"]:
        return _cache["wert"]
    z = {"erreichbar": False}
    if not MOONRAKER:
        z["eingestellt"] = False
        _cache.update(zeit=time.time(), wert=z)
        return z
    try:
        info = holen(f"{MOONRAKER}/server/info", 3)["result"]
        z["erreichbar"] = True
        z["klipper"] = info.get("klippy_state")
        if z["klipper"] == "ready":
            q = "print_stats&virtual_sdcard&extruder&heater_bed&" + "&".join(f"box_stepper%20slot{i}" for i in range(4)) + "&save_variables"
            q += "&" + "&".join(urllib.parse.quote(o) for o in (BOX_HEIZUNG, BOX_FUEHLER, TROCKEN_MAKRO))
            s = holen(f"{MOONRAKER}/printer/objects/query?{q}", 4)["result"]["status"]
            if BOX_HEIZUNG in s:
                hz, fu = s[BOX_HEIZUNG], s.get(BOX_FUEHLER) or {}
                z["box"] = {"temp": round(hz.get("temperature", 0)), "ziel": round(hz.get("target", 0)),
                            "feuchte": fu.get("humidity"), "makro": TROCKEN_MAKRO in s, "ende": None}
                TROCKNEN_STAND["makro_bekannt"] = z["box"]["makro"]
                if z["box"]["ziel"] > 0 and TROCKNEN.exists():
                    z["box"]["ende"] = json.loads(TROCKNEN.read_text(encoding="utf-8")).get("ende")
            ps = s.get("print_stats", {})
            z.update(zustand=ps.get("state"), datei=ps.get("filename"), meldung=ps.get("message"),
                     dauer=ps.get("print_duration"), schicht=(ps.get("info") or {}).get("current_layer"),
                     schichten=(ps.get("info") or {}).get("total_layer"),
                     fortschritt=(s.get("virtual_sdcard") or {}).get("progress"),
                     duese=round((s.get("extruder") or {}).get("temperature", 0)),
                     bett=round((s.get("heater_bed") or {}).get("temperature", 0)))
            z["faecher"] = {str(i + 1): (s.get(f"box_stepper slot{i}") or {}).get("runout_button") == 0 for i in range(4)}
            try:
                box = box_auswerten((s.get("save_variables") or {}).get("variables") or {})
                if not BOX.exists() or json.loads(BOX.read_text(encoding="utf-8")) != box:
                    BOX.write_text(json.dumps(box, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as ex:
                print("Box:", ex, flush=True)
    except Exception:
        z["dose"] = dose()
    _cache.update(zeit=time.time(), wert=z)
    return z


def bereit(e, z=None):
    """Sperren (verhindern den Start) und Hinweise (brauchen ein Häkchen) für einen Eintrag."""
    z = z or drucker()
    sperren, hinweise = [], []
    if e["status"] != "wartet":
        sperren.append(f"Eintrag ist {e['status']}")
    datei = DATEN / e["id"] / e["name"]
    if not datei.exists():
        sperren.append("Kopie der Datei fehlt")
    q = pathlib.Path(e["quelle"])
    if not q.exists():
        hinweise.append("Quelldatei gibt es nicht mehr (die eingereihte Kopie wird gedruckt)")
    elif q.stat().st_mtime != e.get("quelle_mtime") and sha(q) != e["sha"]:
        sperren.append("Quelle wurde seit dem Einreihen neu geschnitten – Session soll neu einreihen")
    if z.get("erreichbar") and z.get("klipper") == "ready":
        if z.get("zustand") in ("printing", "paused"):
            sperren.append(f"Drucker {'druckt' if z['zustand'] == 'printing' else 'pausiert'}: {z.get('datei')}")
        for f in e["faecher"]:
            if z.get("faecher", {}).get(str(f)) is False:
                sperren.append(f"Fach {f} ist leer")
    elif z.get("erreichbar"):
        hinweise.append(f"Klipper: {z.get('klipper')}")
    fa = faecher()
    for f in e["faecher"]:
        # Freie Namen der Sessions („PLA blau“) passen nie wörtlich zur Box („PLA Matte“) – maßgeblich ist,
        # ob das Fach seit dem Einreihen am Drucker umgestellt wurde.
        damals = (e.get("box_sig") or {}).get(str(f))
        jetzt_ = fa.get(str(f), {}).get("sig")
        if damals and jetzt_ and damals != jetzt_:
            hinweise.append(f"Fach {f} wurde seit dem Einreihen umgestellt: eingereiht für „{(e.get('filament') or {}).get(str(f), '?')}“, "
                            f"jetzt {fa[str(f)]['name']}")
        mat = fa.get(str(f), {}).get("material")
        if mat and e.get("material") and mat not in e["material"]:
            hinweise.append(f"Fach {f} hat {mat}, die Platte ist für {'/'.join(e['material'])} geschnitten (Temperaturen!)")
    for w in e.get("warnungen", []):
        if not w.startswith("Bett wärmer"):
            hinweise.append(f"Slicer: {w}")
    noetig = ["platte"] + (["tuer"] if "PLA" in e.get("material", []) else []) + (["hinweise"] if hinweise else [])
    return {"sperren": sperren, "hinweise": hinweise, "noetig": noetig}


def warte_auf_klipper(eid, frist=300, protokoll=None):
    """Dose an, falls aus; Fall „Auto-Aus fährt gerade herunter“: Dose geht danach aus, dann wieder an."""
    if not MOONRAKER:
        raise RuntimeError("Kein Drucker eingestellt (drucker.moonraker in einstellungen.toml)")
    ende, eingeschaltet = time.time() + frist, 0
    while time.time() < ende:
        z = drucker(frisch=True)
        if z.get("klipper") == "ready":
            return z
        if not z.get("erreichbar") and z.get("dose") is False:
            if eingeschaltet >= 2:
                raise RuntimeError("Dose geht nach dem Einschalten wieder aus")
            holen(f"{DOSE}/Switch.Set?id=0&on=true", 5)
            eingeschaltet += 1
            (protokoll or (lambda t: schritt(eid, t)))("Drucker war aus – Dose eingeschaltet, warte auf Klipper")
        time.sleep(5)
    raise RuntimeError(f"Klipper nach {frist // 60} min nicht bereit")


def hochladen(pfad, name):
    grenze = uuid.uuid4().hex
    kopf = (f"--{grenze}\r\nContent-Disposition: form-data; name=\"root\"\r\n\r\ngcodes\r\n"
            f"--{grenze}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode()
    koerper = kopf + pathlib.Path(pfad).read_bytes() + f"\r\n--{grenze}--\r\n".encode()
    req = urllib.request.Request(f"{MOONRAKER}/server/files/upload", data=koerper, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={grenze}"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def starten(eid):
    e = eintrag(eid)
    try:
        z = warte_auf_klipper(eid)
        b = bereit(dict(e, status="wartet"), z)
        if b["sperren"]:
            raise RuntimeError("; ".join(b["sperren"]))
        schritt(eid, "Klipper bereit, Fächer " + ", ".join(map(str, e["faecher"])) + " belegt")
        try:   # TROCKNEN_LEISE schaltet das Licht aus; für Druck und Kamerabild der Aufsicht wieder an (7.12.)
            gcode("SET_PIN PIN=caselight VALUE=1")
        except (TimeoutError, OSError, RuntimeError) as ex:
            schritt(eid, f"Licht nicht eingeschaltet ({ex})")
        hochladen(DATEN / eid / e["name"], e["name"])
        schritt(eid, f"hochgeladen als {e['name']}")
        hochgeladen = time.time()
        try:
            holen(f"{MOONRAKER}/printer/print/start?filename={urllib.parse.quote(e['name'])}", 20, b"", "POST")
        except (TimeoutError, OSError) as ex:
            # 24.11.: Der Aufruf antwortete nach 20 s nicht, der Druck lief aber. Nicht abbrechen, sondern nachsehen.
            schritt(eid, f"Startaufruf ohne Antwort ({ex}) – prüfe, ob er druckt")
        ende = time.time() + 180
        while time.time() < ende:
            z = drucker(frisch=True)
            if z.get("zustand") == "printing" and z.get("datei") == e["name"]:
                aendern(eid, lambda x: x.update(status="druckt", gestartet=jetzt(), start_ts=hochgeladen - 60))
                schritt(eid, "druckt")
                return
            time.sleep(3)
        raise RuntimeError(f"Drucker meldet nach dem Start „{z.get('zustand')}“ statt printing")
    except Exception as ex:
        z = drucker(frisch=True)       # letzte Prüfung: läuft er trotz Fehler? Dann nie wieder auf „wartet“ setzen
        if z.get("zustand") in ("printing", "paused") and z.get("datei") == e["name"]:
            aendern(eid, lambda x: x.update(status="druckt", gestartet=jetzt(), start_ts=time.time() - 600))
            schritt(eid, f"druckt (trotz Fehler beim Start: {ex})")
            return
        aendern(eid, lambda x: x.update(status="wartet" if x["status"] == "startet" else x["status"], fehler=str(ex)))
        schritt(eid, f"Start abgebrochen: {ex}")
        melden(f"Druckschlange: Start von {eid} ({e['titel']}) abgebrochen – {ex}")
    finally:
        STARTSPERRE.release()


def gcode(skript, timeout=20):
    return holen(f"{MOONRAKER}/printer/gcode/script?script={urllib.parse.quote(skript, safe='')}", timeout, b"", "POST")


TROCKNEN_STAND = {"laeuft": False, "fehler": None, "makro_bekannt": False}


def trocknen(temp, stunden):
    """Im Hintergrund: Drucker ein, auf Klipper warten, Makro starten. Fehler stehen danach in TROCKNEN_STAND."""
    try:
        z = warte_auf_klipper(None, protokoll=lambda t: print("Trocknen:", t, flush=True))
        if z.get("zustand") in ("printing", "paused"):
            raise RuntimeError("Drucker druckt inzwischen")
        if not (z.get("box") or {}).get("makro"):
            raise RuntimeError("Makro TROCKNEN_LEISE fehlt am Drucker (klipper/trocknen.cfg einbinden)")
        gcode(f"TROCKNEN_LEISE TEMP={temp:g} STUNDEN={stunden:g}")
        ende = (datetime.datetime.now() + datetime.timedelta(hours=stunden)).isoformat(timespec="minutes")
        TROCKNEN.write_text(json.dumps({"temp": temp, "stunden": stunden, "ende": ende}), encoding="utf-8")
        _cache["zeit"] = 0
    except Exception as ex:
        TROCKNEN_STAND["fehler"] = str(ex)
        melden(f"Druckschlange: Trocknen nicht gestartet – {ex}")
    finally:
        TROCKNEN_STAND["laeuft"] = False


def melden(text):
    coop = shutil.which("coop") or next((p for p in ("/usr/local/bin/coop", "/opt/homebrew/bin/coop",
                                                      str(pathlib.Path.home() / ".local/bin/coop")) if pathlib.Path(p).exists()), None)
    if not coop:
        print("melden (kein coop gefunden):", text, flush=True)
        return
    try:
        subprocess.run([coop, "melden", text], cwd=str(HIER.parents[1]), timeout=30, capture_output=True)
    except Exception as ex:
        print("melden fehlgeschlagen:", ex, flush=True)


def dauer(s):
    if s is None:
        return "?"
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d} h"


def waechter():
    """Ende eines Drucks aus dem Verlauf von Moonraker – der bleibt, auch wenn das Auto-Aus den Drucker abschaltet."""
    pausiert_gemeldet = set()
    while True:
        time.sleep(15)
        try:
            laufend = [e for e in lesen()["eintraege"] if e["status"] == "druckt"]
            if not laufend:
                continue
            z = drucker(frisch=True)
            if z.get("zustand") == "paused" and z.get("datei") not in pausiert_gemeldet:
                pausiert_gemeldet.add(z.get("datei"))
                melden(f"Druckschlange: Druck pausiert ({z.get('datei')}): {z.get('meldung') or 'ohne Meldung'}")
            jobs = holen(f"{MOONRAKER}/server/history/list?limit=10&order=desc", 4)["result"]["jobs"]
            for e in laufend:
                job = next((j for j in jobs if j["filename"] == e["name"] and j["start_time"] >= e.get("start_ts", 0)), None)
                if not job or job["status"] == "in_progress":
                    continue
                fertig = job["status"] == "completed"

                def abschluss(x, job=job, fertig=fertig):
                    x.update(status="fertig" if fertig else "abgebrochen", beendet=jetzt(),
                             druckdauer_s=round(job.get("print_duration") or 0), ende_status=job["status"])
                aendern(e["id"], abschluss)
                schritt(e["id"], f"Ende: {job['status']} nach {dauer(job.get('print_duration'))}")
                kopie = DATEN / e["id"] / e["name"]
                if fertig and kopie.exists():
                    loeschen(kopie)            # G-Code liegt im Projekt und am Drucker; Bild und Daten bleiben
                pausiert_gemeldet.discard(e["name"])
                nxt = next((x for x in lesen()["eintraege"] if x["status"] == "wartet"), None)
                weiter = (f" Nächste: {nxt['id']} {nxt['titel']} (Fach {', '.join(map(str, nxt['faecher']))}, {dauer(nxt.get('zeit_s'))})."
                          if nxt else " Schlange leer.")
                melden(f"Druckschlange: {e['id']} {e['titel']} {'fertig' if fertig else 'beendet mit ' + job['status']} "
                       f"nach {dauer(job.get('print_duration'))}.{weiter}")
        except Exception as ex:
            print("Wächter:", ex, flush=True)


# ---------- Einreihen ----------

def einreihen(a, zusaetzlich=False):
    """zusaetzlich: immer ein neuer Eintrag, auch wenn dieselbe Quelle schon wartet (für „Nochmal“)."""
    q = pathlib.Path(str(a.get("quelle", ""))).expanduser().resolve()
    if not q.is_file() or not q.name.endswith(".gcode.3mf"):
        raise ValueError(f"quelle muss eine vorhandene .gcode.3mf sein: {q}")
    if not ein.im_ordner(q):
        raise ValueError("quelle muss unter " + " oder ".join(map(str, ein.ordner())) + " liegen (dienste.ordner in einstellungen.toml)")
    k, bild = kennzahlen(q)
    fa = faecher()
    filament = {str(f): fa.get(str(f), {}).get("name", "") for f in k["faecher"]}
    filament.update({str(f): v for f, v in (a.get("filament") or {}).items()})
    box_sig = {str(f): fa.get(str(f), {}).get("sig") for f in k["faecher"]}
    with SPERRE:
        d = lesen()
        alt = None if zusaetzlich else next((e for e in d["eintraege"] if e["status"] == "wartet" and e["quelle"] == str(q)), None)
        if alt:
            eid = alt["id"]
        else:
            eid = f"P-{d['naechste']}"
            d["naechste"] += 1
        ordner = DATEN / eid
        ordner.mkdir(parents=True, exist_ok=True)
        for f in ordner.glob("*.gcode.3mf"):
            loeschen(f)
        shutil.copy2(q, ordner / q.name)
        auslagern(ordner / q.name)
        if bild:
            (ordner / "platte.png").write_bytes(bild)
        e = {"id": eid, "name": q.name, "titel": a.get("titel") or q.name.removesuffix(".gcode.3mf"),
             "quelle": str(q), "quelle_mtime": q.stat().st_mtime, "sha": sha(q),
             "projekt": a.get("projekt") or (q.parts[q.parts.index("projekte") + 1] if "projekte" in q.parts else ""),
             "notiz": a.get("notiz", ""), "von": a.get("von", ""), "filament": filament, "box_sig": box_sig,
             "eingereiht": jetzt(), "status": "wartet", "schritte": [], **k}
        if alt:
            e["schritte"] = alt.get("schritte", []) + [{"zeit": jetzt(), "text": "neu eingereiht (ersetzt)"}]
            d["eintraege"][d["eintraege"].index(alt)] = e
        else:
            e["schritte"] = [{"zeit": jetzt(), "text": a.get("schritt") or f"eingereiht{' von ' + e['von'] if e['von'] else ''}"}]
            d["eintraege"].append(e)
        schreiben(d)
    return e


def hilfe(port):
    return f"""Druckschlange – Platten für den Drucker einreihen (Dienst auf diesem Rechner, Port {port})

Sessions schneiden wie immer (werkzeuge/schneiden.py oder schneiden_mehr.py) und reihen die .gcode.3mf ein.
Der Mensch startet jede Platte selbst in der Seite, wenn die vorige abgeräumt ist. Das ist sein Go:
Sessions laden nichts hoch und starten nichts, wenn die Platte über die Schlange läuft.

Einreihen:
  uv run werkzeuge/druckschlange/schlange.py neu <datei.gcode.3mf> --titel "…" --notiz "…" --von "<Session>"
      [--filament 3="PolyTerra Sunrise"]
  oder: curl -s http://127.0.0.1:{port}/api/neu -d '{{"quelle": "/voller/pfad.gcode.3mf", "titel": "…", "notiz": "…"}}'
  Fächer, Zeit, Gramm, Material, Schicht, Stützen und Warnungen liest der Dienst aus der Datei.
  Dieselbe Datei noch einmal einreihen ersetzt den wartenden Eintrag (Platz bleibt).
  Wird die Quelle danach neu geschnitten, ist der Start gesperrt, bis sie neu eingereiht ist.

Ansehen:   uv run werkzeuge/druckschlange/schlange.py liste      (oder GET /api/stand)
Probelauf: uv run werkzeuge/druckschlange/schlange.py probe P-3   (alle Prüfungen, nichts wird geschaltet)
Entfernen: uv run werkzeuge/druckschlange/schlange.py entfernen P-3

Notiz: was beim Abräumen oder Starten zu beachten ist (z. B. „Probe vorher auswerten“, „Brim abziehen“).
Ende eines Drucks meldet der Dienst per coop melden mit der nächsten Platte. Seite: http://127.0.0.1:{port}/
"""


# ---------- HTTP ----------

class Bedienung(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def antwort(self, code, koerper, typ="application/json; charset=utf-8"):
        if not isinstance(koerper, bytes):
            koerper = (koerper if isinstance(koerper, str) else json.dumps(koerper, ensure_ascii=False)).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(koerper)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(koerper)

    def eigen(self):
        return self.client_address[0] in ("127.0.0.1", "::1")

    def nah(self):     # Netze aus dienste.netze: Seite und Startknopf; Einreihen nur vom eigenen Rechner
        return self.eigen() or ein.nah(self.client_address[0])

    def do_GET(self):
        if not self.nah():
            return self.antwort(403, {"fehler": "nicht erlaubt"})
        pfad = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if pfad in ("/", "/index.html"):
            return self.antwort(200, (HIER / "web" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if pfad == "/hilfe":
            return self.antwort(200, hilfe(self.server.server_port), "text/plain; charset=utf-8")
        if pfad == "/api/stand":
            z = drucker()
            d = lesen()
            schlange = [dict(e, bereit=bereit(e, z)) for e in d["eintraege"] if e["status"] in OFFEN]
            verlauf = [e for e in d["eintraege"] if e["status"] not in OFFEN][-12:][::-1]
            return self.antwort(200, {"drucker": z, "faecher": faecher(), "schlange": schlange, "verlauf": verlauf,
                                      "aufsicht": aufsicht.STAND, "trocknen": TROCKNEN_STAND})
        if pfad == "/kamera":
            try:
                with urllib.request.urlopen(KAMERA, timeout=5) as r:
                    return self.antwort(200, r.read(), "image/jpeg")
            except Exception:
                return self.antwort(503, {"fehler": "Kamera nicht erreichbar (Drucker aus?)"})
        m = re.fullmatch(r"/bild/(P-\d+)", pfad)
        if m and (DATEN / m.group(1) / "platte.png").is_file():
            return self.antwort(200, (DATEN / m.group(1) / "platte.png").read_bytes(), "image/png")
        self.antwort(404, {"fehler": "nicht gefunden", "hilfe": "/hilfe"})

    def do_POST(self):
        roh = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self.nah():
            return self.antwort(403, {"fehler": "nicht erlaubt"})
        pfad = urllib.parse.urlparse(self.path).path
        try:
            a = json.loads(roh or b"{}")
        except Exception:
            return self.antwort(400, {"fehler": "kein JSON"})
        try:
            if pfad == "/api/neu":
                if not self.eigen():
                    return self.antwort(403, {"fehler": "einreihen nur vom eigenen Rechner"})
                return self.antwort(200, einreihen(a))
            if pfad == "/api/notaus":
                z = drucker(frisch=True)
                if z.get("zustand") != "printing":
                    return self.antwort(409, {"fehler": f"Drucker druckt nicht ({z.get('zustand') or 'nicht erreichbar'})"})
                aufsicht.notaus()
                melden(f"Not-Aus von Hand: {z.get('datei')} angehalten, Düsenheizung aus.")
                return self.antwort(200, {"ok": True})
            if pfad == "/api/trocknen":
                temp, stunden = float(a.get("temp", 45)), float(a.get("stunden", 6))
                if not (30 <= temp <= 55 and 0 < stunden <= 12):
                    raise ValueError("Temperatur 30–55 °C, Dauer bis 12 h")
                z = drucker(frisch=True)
                if z.get("zustand") in ("printing", "paused") or STARTSPERRE.locked() or TROCKNEN_STAND["laeuft"]:
                    return self.antwort(409, {"fehler": "Drucker ist beschäftigt (Druck oder Start läuft)"})
                if z.get("klipper") == "ready" and not (z.get("box") or {}).get("makro"):
                    return self.antwort(409, {"fehler": "Makro TROCKNEN_LEISE fehlt am Drucker (klipper/trocknen.cfg einbinden)"})
                TROCKNEN_STAND.update(laeuft=True, fehler=None)
                threading.Thread(target=trocknen, args=(temp, stunden), daemon=True).start()
                return self.antwort(200, {"ok": True})
            if pfad == "/api/trocknen/stopp":
                gcode("TROCKNEN_STOPP")
                TROCKNEN.unlink(missing_ok=True)
                _cache["zeit"] = 0
                return self.antwort(200, {"ok": True})
            if pfad == "/api/faecher":
                hand = json.loads(FAECHER.read_text(encoding="utf-8")) if FAECHER.exists() else {}
                fa = faecher()
                for f, v in a.items():
                    if f in fa:
                        hand[f] = {"name": str(v.get("name", ""))[:60], "farbe": str(v.get("farbe", ""))[:9],
                                   "sig": fa[f].get("sig")}
                FAECHER.write_text(json.dumps(hand, ensure_ascii=False, indent=1), encoding="utf-8")
                return self.antwort(200, faecher())
            m = re.fullmatch(r"/api/(fach)/(P-\d+)", pfad)
            if m and eintrag(m.group(2)):
                e = eintrag(m.group(2))
                if e["status"] != "wartet":
                    return self.antwort(409, {"fehler": f"Eintrag ist {e['status']}"})
                with SPERRE:
                    return self.antwort(200, fach_umstellen(e, a))
            m = re.fullmatch(r"/api/nochmal/(P-\d+)", pfad)
            if m and eintrag(m.group(1)):
                e = eintrag(m.group(1))
                if e["status"] in OFFEN:
                    return self.antwort(409, {"fehler": f"Eintrag ist {e['status']}"})
                if not pathlib.Path(e["quelle"]).is_file():
                    return self.antwort(409, {"fehler": "Quelle gibt es nicht mehr – neu schneiden und einreihen"})
                geaendert = sha(pathlib.Path(e["quelle"])) != e.get("sha")
                neu = einreihen({"quelle": e["quelle"], "titel": e["titel"], "notiz": e.get("notiz", ""), "von": e.get("von", ""),
                                 "projekt": e.get("projekt"),
                                 "schritt": f"noch einmal eingereiht (wie {e['id']}" + (", Quelle inzwischen neu geschnitten)" if geaendert else ")")},
                                zusaetzlich=True)
                return self.antwort(200, neu)
            m = re.fullmatch(r"/api/(probe|start|hoch|entfernen)/(P-\d+)", pfad)
            if not m or not eintrag(m.group(2)):
                return self.antwort(404, {"fehler": "nicht gefunden"})
            art, eid = m.groups()
            e = eintrag(eid)
            if art == "probe":
                z = drucker(frisch=True)
                b = bereit(e, z)
                plan = []
                if not z.get("erreichbar"):
                    plan.append("Dose einschalten" if z.get("dose") is False else "warten, bis Moonraker antwortet")
                plan += ["auf Klipper warten", f"Fächer {e['faecher']} prüfen", "Licht an", f"{e['name']} hochladen ({(DATEN / eid / e['name']).stat().st_size // 1024} kB)",
                         "Druck starten", "prüfen, dass er druckt"]
                return self.antwort(200, {"id": eid, "drucker": z, **b, "wuerde": plan})
            if art == "start":
                b = bereit(e)
                if b["sperren"]:
                    return self.antwort(409, {"fehler": "; ".join(b["sperren"])})
                fehlt = [n for n in b["noetig"] if n not in (a.get("bestaetigt") or [])]
                if fehlt:
                    return self.antwort(409, {"fehler": "nicht bestätigt: " + ", ".join(fehlt)})
                if not STARTSPERRE.acquire(blocking=False):
                    return self.antwort(409, {"fehler": "ein anderer Start läuft"})
                aendern(eid, lambda x: x.update(status="startet", fehler=None))
                schritt(eid, "Start in der Seite (" + ", ".join(a.get("bestaetigt")) + " bestätigt)")
                threading.Thread(target=starten, args=(eid,), daemon=True).start()
                return self.antwort(200, {"ok": True})
            if art == "hoch":
                with SPERRE:
                    d = lesen()
                    w = [x for x in d["eintraege"] if x["status"] == "wartet"]
                    i = next((n for n, x in enumerate(w) if x["id"] == eid), None)
                    if i:
                        ia, ib = d["eintraege"].index(w[i - 1]), d["eintraege"].index(w[i])
                        d["eintraege"][ia], d["eintraege"][ib] = d["eintraege"][ib], d["eintraege"][ia]
                        schreiben(d)
                return self.antwort(200, {"ok": True})
            if art == "entfernen":
                if e["status"] not in ("wartet",):
                    return self.antwort(409, {"fehler": f"Eintrag ist {e['status']}"})
                aendern(eid, lambda x: x.update(status="entfernt", beendet=jetzt()))
                for f in (DATEN / eid).glob("*.gcode.3mf"):
                    loeschen(f)
                return self.antwort(200, {"ok": True})
        except ValueError as ex:
            return self.antwort(400, {"fehler": str(ex)})
        except Exception as ex:
            return self.antwort(500, {"fehler": f"{type(ex).__name__}: {ex}"})
        self.antwort(404, {"fehler": "nicht gefunden"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    DATEN.mkdir(exist_ok=True)
    with SPERRE:   # ein Start, der beim Neustart des Dienstes hing, steht wieder auf „wartet“
        d = lesen()
        for e in d["eintraege"]:
            if e["status"] == "startet":
                e["status"], e["fehler"] = "wartet", "Dienst wurde während des Starts neu gestartet – Drucker prüfen"
        schreiben(d)
    threading.Thread(target=waechter, daemon=True).start()
    threading.Thread(target=aufsicht.aufsicht, args=(melden,), daemon=True).start()
    print(f"Druckschlange auf Port {a.port}", flush=True)
    ThreadingHTTPServer((a.host, a.port), Bedienung).serve_forever()
