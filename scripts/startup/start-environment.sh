#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROJECTS="${ML_ENV_PROJECTS_ROOT:-$HOME/projects}"
mkdir -p "$ROOT/logs"
exec >>"$ROOT/logs/startup.log" 2>&1
echo "=== Startup $(date -Is) ==="

docker_pid=''
tracker_pid=''
cleanup() {
    # Only terminate children launched by this startup process.
    if [[ -n "$tracker_pid" ]] && kill -0 "$tracker_pid" 2>/dev/null; then
        kill "$tracker_pid" 2>/dev/null || true
    fi
    if [[ -n "$docker_pid" ]] && kill -0 "$docker_pid" 2>/dev/null; then
        kill "$docker_pid" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 1' INT TERM

start_docker_services() {
    until docker info >/dev/null 2>&1; do
        echo "$(date -Is) Waiting for Docker."
        sleep 10
    done
    until (cd "$ROOT" && docker compose up -d --no-recreate llm-server llm-gateway core-ml mysql); do
        echo "$(date -Is) ML services failed; retrying."
        sleep 30
    done
    until (cd "$PROJECTS/gambit" && docker compose -f compose.yaml -f compose.maia.yaml -f compose.lan.yaml --profile lan up -d --no-recreate backend frontend lan-web); do
        echo "$(date -Is) Gambit services failed; retrying."
        sleep 30
    done
    echo "$(date -Is) Docker services are up."
}

# Start the tracker independently of Docker readiness.
start_docker_services &
docker_pid=$!
tracker="$PROJECTS/personal-expense-tracker"
if python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:5051/", timeout=3).close()' >/dev/null 2>&1; then
    echo "$(date -Is) Money Tracker is already responding on port 5051."
else
    if [[ ! -x "$tracker/venv/bin/python" ]]; then
        echo "$(date -Is) Missing tracker Python environment: $tracker/venv/bin/python"
        exit 1
    fi
    if python3 -c 'import socket; s=socket.socket(); s.settimeout(1); raise SystemExit(s.connect_ex(("127.0.0.1",5051)))'; then
        echo "$(date -Is) Port 5051 is occupied but Money Tracker did not respond."
        exit 1
    fi
    echo "$(date -Is) Starting Money Tracker."
    (
        cd "$tracker"
        exec venv/bin/python -m flask --app flask_app run --host 127.0.0.1 --port 5051
    ) >>"$ROOT/logs/tracker.log" 2>&1 &
    tracker_pid=$!
fi

if [[ -n "$tracker_pid" ]]; then
    completed_pid=''
    wait -n -p completed_pid "$docker_pid" "$tracker_pid" || true
    if [[ "$completed_pid" == "$tracker_pid" ]]; then
        tracker_pid=''
        echo "$(date -Is) Money Tracker exited; requesting a startup retry."
        exit 1
    fi
fi
wait "$docker_pid"
docker_pid=''
if [[ -n "$tracker_pid" ]]; then
    wait "$tracker_pid" || true
    tracker_pid=''
    echo "$(date -Is) Money Tracker exited; requesting a startup retry."
    exit 1
fi
echo "$(date -Is) Startup complete."
