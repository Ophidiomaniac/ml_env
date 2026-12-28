#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROJECTS="${ML_ENV_PROJECTS_ROOT:-$HOME/projects}"
mkdir -p "$ROOT/logs"
exec >>"$ROOT/logs/startup.log" 2>&1
echo "=== Startup $(date -Is) ==="
for attempt in $(seq 1 120); do
    if docker info >/dev/null 2>&1; then break; fi
    sleep 5
done
docker info >/dev/null
cd "$ROOT"
docker compose up -d --no-recreate llm-server llm-gateway core-ml mysql
cd "$PROJECTS/gambit"
docker compose -f compose.yaml -f compose.maia.yaml -f compose.lan.yaml --profile lan up -d --no-recreate backend frontend lan-web
cd "$PROJECTS/personal-expense-tracker"
while python3 -c 'import socket; s=socket.socket(); s.settimeout(1); raise SystemExit(s.connect_ex(("127.0.0.1",5051)))'; do
    sleep 15
done
echo "Starting Money Tracker $(date -Is)"
exec >>"$ROOT/logs/tracker.log" 2>&1
exec venv/bin/python -m flask --app flask_app run --host 127.0.0.1 --port 5051
