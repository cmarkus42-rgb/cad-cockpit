#!/bin/zsh
# SessionStart-Hook: Cockpit-Server starten, falls er nicht schon läuft.
curl -sf -o /dev/null --max-time 1 http://127.0.0.1:8740/api/ansichten && exit 0
cd "${0:A:h}/../.." && nohup uv run werkzeuge/cockpit/server.py > "${TMPDIR:-/tmp}/cad-cockpit.log" 2>&1 &
echo "CAD-Cockpit gestartet: http://127.0.0.1:8740"
