"""Bounded request history and dashboard HTTP endpoints."""
import json
import os
import sqlite3
import threading
import hashlib
import throughput
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LOCK = threading.RLock()
HISTORY = {}
LIMIT = 2000
DB = None
STATIC = Path(__file__).with_name("dashboard.html")
PRIVATE = {"reasoning", "reasoning_content", "reasoning_details", "authorization",
           "api_key", "password", "access_token", "refresh_token", "secret"}


def clean(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if k.lower() in PRIVATE else clean(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def init():
    global DB
    log_path = os.environ.get("LLM_LOG_PATH")
    path = os.environ.get("LLM_DASHBOARD_DB") or (str(Path(log_path).with_name("dashboard.sqlite3")) if log_path else "")
    if not path:
        return
    try:
        db = sqlite3.connect(path, check_same_thread=False)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        for ident, data in db.execute("SELECT id, data FROM requests ORDER BY rowid DESC LIMIT ?", (LIMIT,)):
            HISTORY[ident] = json.loads(data)
        DB = db
    except (OSError, sqlite3.Error, ValueError) as exc:
        print("Dashboard persistence unavailable:", type(exc).__name__, flush=True)


def save(record):
    with LOCK:
        ident = record["id"]
        HISTORY[ident] = record
        while len(HISTORY) > LIMIT:
            oldest = min(HISTORY, key=lambda k: HISTORY[k]["timestamp"])
            del HISTORY[oldest]
        if DB:
            try:
                DB.execute("INSERT OR REPLACE INTO requests VALUES (?, ?)", (ident, json.dumps(record, ensure_ascii=False)))
                DB.execute("DELETE FROM requests WHERE rowid NOT IN (SELECT rowid FROM requests ORDER BY rowid DESC LIMIT ?)", (LIMIT,))
                DB.commit()
            except sqlite3.Error as exc:
                print("Dashboard persistence failed:", type(exc).__name__, flush=True)


def history_logs(rows):
    """Render the latest requests from the same records used by Network."""
    zone = timezone(timedelta(hours=5, minutes=30))
    entries = []
    for r in reversed(rows[:100]):
        started = datetime.fromisoformat(r["timestamp"]).astimezone(zone)
        ident = r["id"]
        def entry(label, data, when=started, level="INFO"):
            header = f"[LLM-GATEWAY] [{level}] [{when:%d-%m-%y | %H:%M:%S}] {label} {ident}"
            separator = "-" * 40 + "\n" if label == "RESPONSE COMPLETE" else ""
            return header + "\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n" + separator
        parts = [entry("REQUEST INCOMING", {"request_id": ident, "source": r["source"],
                                            "method": r["method"], "path": r["path"]})]
        request = r.get("request")
        sent = {"request_id": ident}
        if isinstance(request, dict) and "messages" in request:
            sent["parameters"] = {k: v for k, v in request.items() if k not in ("messages", "identifier")}
            sent["conversation"] = request["messages"]
        elif request is not None:
            sent["request"] = request
        if not r.get("error"):
            parts.append(entry("REQUEST SENT", sent))
        if r.get("state") == "complete":
            ended = started + timedelta(seconds=r.get("seconds", 0))
            if r.get("error"):
                parts.append(entry("GATEWAY ERROR", {"request_id": ident, "error": r["error"]}, ended, "ERROR"))
            result = {"request_id": ident, "status": r.get("status"), "seconds": r.get("seconds")}
            response = r.get("response")
            if response is not None:
                result["response"] = response
            parts.append(entry("RESPONSE COMPLETE", result, ended, "WARNING" if r.get("status", 200) >= 400 else "INFO"))
        entries.append({"id": ident, "entry": "\n".join(parts)})
    return entries


def start(ident, source, method, path, payload, url=None):
    record = {"id": ident, "source": source, "method": method, "path": path,
              "timestamp": datetime.now(timezone.utc).isoformat(), "state": "pending", "url": url,
              "request": clean(payload)}
    save(record)
    return record


def finish(record, status, seconds, response=None, error=None):
    with LOCK:
        record.update(status=status, seconds=seconds, state="complete", response=clean(response))
        if error:
            record["error"] = error
        save(record)


def handle(handler):
    url = urlsplit(handler.path)
    if url.path in ("/favicon.ico", "/dashboard/favicon.ico"):
        handler.send_response(204)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    if url.path == "/dashboard":
        handler.send_response(302)
        handler.send_header("Location", "/dashboard/")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    if url.path not in ("/dashboard/", "/dashboard/api/requests", "/dashboard/api/logs", "/dashboard/api/stats"):
        return False
    if url.path == "/dashboard/":
        body = STATIC.read_bytes()
        content_type = "text/html; charset=utf-8"
    else:
        query = parse_qs(url.query)
        with LOCK:
            rows = sorted(HISTORY.values(), key=lambda r: r["timestamp"], reverse=True)
            if url.path.endswith("/logs"):
                recent = rows[:100]
                signature = "|".join(f'{r["id"]}:{r["state"]}:{r.get("status", "")}' for r in recent)
                revision = hashlib.sha256(signature.encode()).hexdigest()
                previous = query.get("revision", [""])[0]
                result = {"revision": revision, "entries": None if previous == revision else history_logs(recent)}
            elif url.path.endswith("/requests"):
                ident = query.get("id", [None])[0]
                if ident:
                    result = HISTORY.get(ident)
                else:
                    result = [{k: v for k, v in r.items() if k not in ("request", "response")} for r in rows]
            else:
                result = {"total": len(rows), "pending": 0, "success": 0, "errors": {},
                          "sources": {}, "minutes": {}, "statuses": {}, "throughput": throughput.rates()}
                for r in rows:
                    source = r["source"]
                    result["sources"][source] = result["sources"].get(source, 0) + 1
                    minute = r["timestamp"][:16] + "Z"
                    status = r.get("status")
                    if status is None:
                        result["pending"] += 1
                    elif status < 400:
                        result["success"] += 1
                    else:
                        code = str(status)
                        result["errors"][code] = result["errors"].get(code, 0) + 1
                    bucket = result["minutes"].setdefault(minute, {"total": 0, "done": 0, "success": 0, "errors": {}, "statuses": {}})
                    bucket["total"] += 1
                    if status is not None:
                        status_code = str(status)
                        result["statuses"][status_code] = result["statuses"].get(status_code, 0) + 1
                        bucket["statuses"][status_code] = bucket["statuses"].get(status_code, 0) + 1
                        bucket["done"] += 1
                        if status < 400:
                            bucket["success"] += 1
                        else:
                            bucket["errors"][code] = bucket["errors"].get(code, 0) + 1
            body = json.dumps(result, ensure_ascii=False).encode()
        content_type = "application/json; charset=utf-8"
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    return True
