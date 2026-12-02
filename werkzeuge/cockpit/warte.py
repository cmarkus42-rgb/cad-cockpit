"""Push für Claude: blockiert, bis im Cockpit neues Feedback ankommt, gibt es aus (wie neu.py) und endet.
Claude startet das im Hintergrund (Bash run_in_background); das Ende weckt Claude. Danach neu starten.
    uv run werkzeuge/cockpit/warte.py --projekt <p>
--projekt (mehrfach möglich) wird an neu.py durchgereicht: nur diese Projekte melden und als gelesen
markieren. Laufen mehrere CAD-Sessions, immer mit --projekt starten, sonst fängt der Wächter fremdes Feedback ab.
"""
import subprocess, sys, time
from pathlib import Path
NEU = Path(__file__).with_name("neu.py")
while True:
    r = subprocess.run([sys.executable, str(NEU), *sys.argv[1:]], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr.strip())
    aus = r.stdout.strip()
    if aus:
        print(aus, flush=True)
        break
    time.sleep(1.5)
