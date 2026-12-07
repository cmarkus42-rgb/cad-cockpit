#!/usr/bin/env python3
"""Druckaufsicht: beobachtet jeden laufenden Druck am Drucker, gleich ob über die Schlange oder direkt gestartet.

Anlass: 28.11.2026 „Blob of Death“ – ein Teil löste sich, Filament wuchs um den Heizblock, niemand sah es.

Läuft als Faden im Dienst der Druckschlange (dienst.py) und schreibt je Druck ein Protokoll:
    daten/aufsicht/<start>-<datei>/werte.jsonl   alle 5 s: Leistung, Temperatur, Ziel, Extruder-Geschwindigkeit, Lüfter
    daten/aufsicht/<start>-<datei>/bilder/       Kamerabild alle 2 min (die letzten 30) und bei jeder Meldung

Signal (Stufe 2, ohne Kamera-Modell): die Heizleistung der Düse. Ein Klumpen am Heizblock ändert, wie viel Wärme
der Block abgibt. In welche Richtung, ist nicht belegt (mehr Masse und Fläche → mehr; Dämmung → weniger), darum
werden beide Richtungen gemeldet. Die Leistung hängt vom Durchsatz und vom Lüfter ab; nach der Lernphase
(ab Schicht 2, 8 min Daten) wird  Leistung ≈ a + b·Extrudergeschwindigkeit + c·Lüfter  angepasst und nur die
Abweichung davon beobachtet (gleitender Median über 3 min). σ ist die Streuung dieses Medians, nicht der
Einzelwerte: die Leistung taktet stark (Einzelwerte 0,1 … 0,45), der Median über 36 Proben schwankt nur um
σ_einzel · 1,25 / √36 (erster echter Druck 06.12.2026: σ_einzel 0,33 → σ 0,06; über den ganzen Druck driftete der Median bis +0,20).

Stufen:
    Meldung  – Abweichung > max(5 σ, 0,10) seit 3 min, oder Düse > 6 °C unter dem Ziel seit 45 s
               → coop melden mit Bild (einmal, wieder scharf nach 10 min ruhig)
    Not-Aus  – Düse > 12 °C unter dem Ziel seit 60 s, oder Heizung ≥ 97 % seit 90 s,
               oder Abweichung nach oben > max(8 σ, 0,25) seit 5 min
               → Druck anhalten (PAUSE), Düsenheizung aus, melden.
               Schalter: daten/aufsicht.json {"notaus": true|false}. Fortsetzen: erst Düse heizen, dann in Fluidd fortsetzen.

Die Schwellen sind geschätzt, nicht an echten Blobs geeicht. Die Protokolle dienen zum Nacheichen:
    uv run werkzeuge/druckschlange/aufsicht.py auswerten daten/aufsicht/<ordner>/werte.jsonl
"""
import json, pathlib, re, shutil, statistics, subprocess, sys, time, urllib.parse, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import einstellungen as ein

HIER = pathlib.Path(__file__).resolve().parent
ABLAGE = HIER / "daten" / "aufsicht"
EINSTELLUNG = HIER / "daten" / "aufsicht.json"
MOONRAKER = ein.moonraker()      # leer = kein Drucker: die Aufsicht ruht
KAMERA = ein.kamera()

TAKT = 5                 # s
LERN_N = 96              # Proben für die Anpassung (8 min)
LERN_AB_SCHICHT = 2      # ab Schicht 2 läuft der Bauteillüfter; in Schicht 1 gelernt fehlt er im Modell (06.12.: Drift bis +0,24)
FENSTER = 36             # 3 min Median
MELD_SIGMA, MELD_MIN = 5, 0.10
NOT_SIGMA, NOT_MIN, NOT_DAUER = 8, 0.25, 60       # 60 Proben = 5 min
UNTER_MELD, UNTER_MELD_S = 6, 45
UNTER_NOT, UNTER_NOT_S = 12, 60
VOLL, VOLL_S = 0.97, 90
RUHE_S = 600
STAND = {"aktiv": False}  # für die Seite: was die Aufsicht gerade tut


def holen(url, timeout=4, daten=None):
    req = urllib.request.Request(url, data=daten, method="POST" if daten is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def einstellung():
    try:
        return json.loads(EINSTELLUNG.read_text(encoding="utf-8"))
    except Exception:
        return {"notaus": True}


def anpassen(proben):
    """Kleinste Quadrate für p = a + b·v + c·f (ohne numpy). Gibt (a, b, c, sigma) zurück."""
    X = [(1.0, s["v"], s["f"]) for s in proben]
    y = [s["p"] for s in proben]
    A = [[sum(x[i] * x[j] for x in X) for j in range(3)] for i in range(3)]
    r = [sum(x[i] * yy for x, yy in zip(X, y)) for i in range(3)]
    for i in range(3):                     # Spalten ohne Streuung (z. B. Lüfter konstant) stabilisieren
        A[i][i] += 1e-6
    for i in range(3):                     # Gauß
        piv = A[i][i]
        for j in range(i + 1, 3):
            k = A[j][i] / piv
            A[j] = [a - k * b for a, b in zip(A[j], A[i])]
            r[j] -= k * r[i]
    k = [0.0, 0.0, 0.0]
    for i in (2, 1, 0):
        k[i] = (r[i] - sum(A[i][j] * k[j] for j in range(i + 1, 3))) / A[i][i]
    res = [yy - (k[0] + k[1] * x[1] + k[2] * x[2]) for x, yy in zip(X, y)]
    med = statistics.median(res)
    sigma_einzel = 1.4826 * statistics.median(abs(e - med) for e in res)
    sigma = max(sigma_einzel * 1.2533 / FENSTER ** 0.5, 0.02)   # Streuung des Medians über FENSTER Proben
    return k[0], k[1], k[2], sigma


class Lauf:
    """Zustand eines Drucks. Rein rechnend – testbar ohne Drucker (siehe auswerten)."""

    def __init__(self):
        self.lern, self.modell, self.res = [], None, []
        self.seit = {}              # Bedingung -> Zeitpunkt, seit dem sie gilt
        self.gemeldet_am = None
        self.notaus = False

    def _dauer(self, name, gilt, t):
        if not gilt:
            self.seit.pop(name, None)
            return 0
        self.seit.setdefault(name, t)
        return t - self.seit[name]

    def schritt(self, s):
        """s: {t, p, T, ziel, v, f, schicht}. Gibt None, ("meldung", grund) oder ("notaus", grund)."""
        t, aktiv = s["t"], s["ziel"] > 150
        unter = s["ziel"] - s["T"] if aktiv else 0
        stabil = aktiv and abs(unter) < 3
        if self.modell is None:
            if stabil and (s.get("schicht") or 0) >= LERN_AB_SCHICHT:
                self.lern.append(s)
                if len(self.lern) >= LERN_N:
                    self.modell = anpassen(self.lern)
        elif aktiv:
            a, b, c, _ = self.modell
            self.res.append(s["p"] - (a + b * s["v"] + c * s["f"]))
            self.res = self.res[-FENSTER:]
        med = statistics.median(self.res) if len(self.res) >= FENSTER else 0.0
        sig = self.modell[3] if self.modell else 1.0
        s["abw"] = round(med, 3)

        # Not-Aus
        if self._dauer("unter_not", aktiv and unter > UNTER_NOT, t) >= UNTER_NOT_S:
            return "notaus", f"Düse {unter:.0f} °C unter dem Ziel seit {UNTER_NOT_S} s"
        if self._dauer("voll", aktiv and s["p"] >= VOLL, t) >= VOLL_S:
            return "notaus", f"Heizung seit {VOLL_S} s auf {s['p'] * 100:.0f} %"
        if self._dauer("hoch_not", self.modell and med > max(NOT_SIGMA * sig, NOT_MIN), t) >= NOT_DAUER * TAKT:
            return "notaus", f"Heizleistung seit 5 min {med * 100:+.0f} %-Punkte über dem Erwarteten"
        # Meldung
        grund = None
        if self._dauer("unter", aktiv and unter > UNTER_MELD, t) >= UNTER_MELD_S:
            grund = f"Düse {unter:.0f} °C unter dem Ziel"
        elif self._dauer("abw", self.modell and abs(med) > max(MELD_SIGMA * sig, MELD_MIN), t) >= FENSTER * TAKT:
            grund = f"Heizleistung {med * 100:+.0f} %-Punkte {'über' if med > 0 else 'unter'} dem Erwarteten (σ {sig * 100:.1f})"
        if grund:
            if self.gemeldet_am is None:
                self.gemeldet_am = t
                return "meldung", grund
            self.gemeldet_am = t   # hält die Ruhezeit offen, solange es anhält
        elif self.gemeldet_am is not None and t - self.gemeldet_am > RUHE_S:
            self.gemeldet_am = None
        return None


def objekte():
    """Lüfter-Objekt des Druckers ermitteln (fan oder fan_generic …)."""
    namen = holen(f"{MOONRAKER}/printer/objects/list")["result"]["objects"]
    for kandidat in ("fan", "fan_generic cooling_fan", "fan_generic fan0"):
        if kandidat in namen:
            return kandidat
    return next((n for n in namen if n.startswith("fan_generic")), None)


def bild(ordner, name):
    if not KAMERA:
        return None
    try:
        with urllib.request.urlopen(KAMERA, timeout=5) as r:
            ziel = ordner / "bilder" / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(r.read())
            return ziel
    except Exception:
        return None


def gegenprobe():
    """Erreicht curl den Drucker, obwohl Python ihn nicht erreicht? Dann ist die Aufsicht blind: meist fehlt diesem
    Python unter macOS die Freigabe „Lokales Netzwerk“ (06.12.2026: 3.12 gesperrt, 3.15 frei; curl ist immer frei)."""
    curl = shutil.which("curl")
    if not curl:
        return False
    try:
        r = subprocess.run([curl, "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "3", f"{MOONRAKER}/server/info"],
                           capture_output=True, text=True, timeout=6)
        return r.stdout.strip() == "200"
    except Exception:
        return False


BLIND_NACH, BLIND_PRUEF_S = 3, 60        # nach 3 Fehlschlägen (15 s), Gegenprobe höchstens einmal je Minute


def notaus():
    holen(f"{MOONRAKER}/printer/print/pause", 15, b"")
    holen(f"{MOONRAKER}/printer/gcode/script?script=M104%20S0", 15, b"")


def aufsicht(melden):
    """Endlosschleife (Faden im Dienst). melden(text) schickt an den Menschen."""
    if not MOONRAKER:
        return
    lauf, ordner, datei, letztes_bild, luefter = None, None, None, 0, None
    fehl, letzte_probe, blind_gemeldet = 0, 0, False
    while True:
        time.sleep(TAKT)
        try:
            if luefter is None:
                luefter = objekte() or ""
            q = "print_stats&extruder&motion_report" + (f"&{urllib.parse.quote(luefter)}" if luefter else "")
            st = holen(f"{MOONRAKER}/printer/objects/query?{q}")["result"]["status"]
        except Exception as e:
            luefter = None if lauf is None else luefter
            fehl += 1
            if fehl >= BLIND_NACH and time.time() - letzte_probe > BLIND_PRUEF_S:
                letzte_probe = time.time()
                if gegenprobe():
                    STAND.update(aktiv=False, blind=f"Drucker antwortet, die Aufsicht erreicht ihn aber nicht ({e}). "
                                 f"Python braucht die Freigabe „Lokales Netzwerk“: {sys.executable}")
                    if not blind_gemeldet:
                        blind_gemeldet = True
                        melden("Druckaufsicht BLIND: Der Drucker antwortet, aber der Dienst der Druckschlange erreicht ihn "
                               f"nicht – Drucke laufen unbewacht. Vermutlich fehlt diesem Python die Freigabe "
                               f"„Lokales Netzwerk“: {sys.executable}")
                else:
                    STAND.pop("blind", None)      # Drucker wirklich aus: kein Fehler
            continue
        if fehl or STAND.get("blind"):
            if blind_gemeldet:
                melden("Druckaufsicht sieht den Drucker wieder.")
            fehl, blind_gemeldet = 0, False
            STAND.pop("blind", None)
        ps, ex = st.get("print_stats", {}), st.get("extruder", {})
        if ps.get("state") != "printing":
            if ps.get("state") != "paused":
                lauf, datei = None, None
            STAND["aktiv"] = False
            continue
        if lauf is None or ps.get("filename") != datei:
            datei, lauf = ps.get("filename"), Lauf()
            stempel = time.strftime("%Y-%m-%d_%H%M")
            ordner = ABLAGE / f"{stempel}-{re.sub(r'[^A-Za-z0-9._-]+', '_', datei or 'unbekannt')[:60]}"
            ordner.mkdir(parents=True, exist_ok=True)
        s = {"t": round(time.time(), 1), "p": ex.get("power", 0.0), "T": ex.get("temperature", 0.0),
             "ziel": ex.get("target", 0.0), "v": (st.get("motion_report") or {}).get("live_extruder_velocity", 0.0),
             "f": (st.get(luefter) or {}).get("speed", 0.0) if luefter else 0.0,
             "schicht": (ps.get("info") or {}).get("current_layer"), "dauer": ps.get("print_duration")}
        urteil = lauf.schritt(s)
        STAND.update(aktiv=True, datei=datei, zeit=s["t"], abw=s.get("abw"),
                     phase="beobachtet" if lauf.modell else f"lernt ({len(lauf.lern)}/{LERN_N})",
                     sigma=round(lauf.modell[3], 3) if lauf.modell else None, notaus_an=einstellung().get("notaus", True))
        with open(ordner / "werte.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(s) + "\n")
        if time.time() - letztes_bild > 120:
            letztes_bild = time.time()
            bild(ordner, time.strftime("%H%M%S") + ".jpg")
            alte = sorted((ordner / "bilder").glob("*.jpg"))
            for a in alte[:-30]:
                if "-" not in a.stem:
                    a.unlink()
        if not urteil:
            continue
        art, grund = urteil
        STAND["letzte"] = f"{time.strftime('%H:%M')} {art}: {grund}"
        b = bild(ordner, time.strftime("%H%M%S") + f"-{art}.jpg")
        bildtext = f" Bild: {b}" if b else ""
        if art == "notaus" and einstellung().get("notaus", True) and not lauf.notaus:
            lauf.notaus = True
            try:
                notaus()
                melden(f"NOT-AUS Druckaufsicht: {datei} angehalten, Düsenheizung aus – {grund}. "
                       f"Bitte nachsehen (Blob?). Fortsetzen nur nach Heizen, sonst abbrechen.{bildtext}")
            except Exception as e:
                melden(f"NOT-AUS Druckaufsicht: {datei} – {grund}. Anhalten FEHLGESCHLAGEN ({e}) – sofort nachsehen!{bildtext}")
        elif art == "notaus" and not lauf.notaus:
            lauf.notaus = True
            melden(f"Druckaufsicht (Not-Aus abgeschaltet): {datei} – {grund}. Sofort nachsehen!{bildtext}")
        elif art == "meldung":
            melden(f"Druckaufsicht: {datei} – {grund}. Bitte Kamera ansehen (Druckschlange).{bildtext}")


def auswerten(pfad):
    """Protokoll noch einmal durchrechnen: was hätte die Aufsicht wann gemeldet?"""
    lauf = Lauf()
    for zeile in open(pfad, encoding="utf-8"):
        s = json.loads(zeile)
        u = lauf.schritt(s)
        if u:
            print(time.strftime("%H:%M:%S", time.localtime(s["t"])), *u)
    if lauf.modell:
        a, b, c, sig = lauf.modell
        print(f"Modell: p = {a:.3f} + {b:.4f}·v + {c:.3f}·f, σ {sig:.3f}")
    else:
        print("Lernphase nicht abgeschlossen")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "auswerten":
        auswerten(sys.argv[2])
    else:
        print(__doc__)
