"""OpenAI-compatible logging proxy. Private reasoning is counted, never logged."""
import dashboard
import throughput
import re
from copy import deepcopy
import http.client
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

UPSTREAM = urlsplit(os.environ.get("LLM_UPSTREAM", "http://llm-server:8000"))
IST = timezone(timedelta(hours=5, minutes=30), "IST")
PRINT_LOCK = threading.Lock()
PROMPT_LOG = os.environ.get("LLM_LOG_PROMPTS", "true").lower() == "true"
RESPONSE_LOG = os.environ.get("LLM_LOG_RESPONSES", "true").lower() == "true"


def readable(value):
    """Decode JSON embedded in chat content before logging it."""
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except ValueError:
        return value.splitlines() if "\n" in value else value


def excerpt(text, limit=100):
    words = str(text).split()
    return " ".join(words[:limit]) + (" …" if len(words) > limit else "")


def prose_lines(text, limit=100):
    lines, remaining = [], limit
    for line in str(text).splitlines():
        words = line.split()
        if len(words) > remaining:
            lines.append(" ".join(words[:remaining]) + " …")
            break
        lines.append(line)
        remaining -= len(words)
        if remaining == 0:
            break
    return lines


def prompt_view(contents):
    """Show a single message directly, keeping lists for multiple messages."""
    views = []
    for content in contents:
        decoded = readable(content)
        if isinstance(decoded, (dict, list)):
            views.append(decoded)
        else:
            lines = prose_lines(content)
            views.append(lines[0] if len(lines) == 1 else lines)
    return views[0] if len(views) == 1 else views


def without_nulls(value):
    if isinstance(value, dict):
        return {k: without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [without_nulls(v) for v in value if v is not None]
    return value


def emit(message, record, level="INFO"):
    now = datetime.now(IST)
    header = f"[LLM-GATEWAY] [{level}] [{now:%d-%m-%y | %H:%M:%S}] {message}"
    separator = "-" * 40 + "\n" if message.startswith("RESPONSE COMPLETE") else ""
    entry = header + "\n" + json.dumps(without_nulls(record), ensure_ascii=False, indent=2) + "\n" + separator + "\n"
    with PRINT_LOCK:
        print(entry, end="", flush=True)


def conversation_view(messages):
    result = []
    for message in messages:
        item = {"role": message.get("role")}
        if message.get("content") is not None:
            content = message["content"]
            item["content"] = prompt_view([content]) if isinstance(content, str) else content
        for key in ("name", "tool_call_id", "tool_calls"):
            if key in message:
                if key == "tool_calls" and isinstance(message[key], list):
                    calls = []
                    for call in message[key]:
                        copy = dict(call)
                        if isinstance(copy.get("function"), dict):
                            copy["function"] = dict(copy["function"])
                            if "arguments" in copy["function"]:
                                copy["function"]["arguments"] = readable(copy["function"]["arguments"])
                        calls.append(copy)
                    item[key] = calls
                else:
                    item[key] = message[key]
        result.append(item)
    return result


def connection():
    cls = http.client.HTTPSConnection if UPSTREAM.scheme == "https" else http.client.HTTPConnection
    return cls(UPSTREAM.hostname, UPSTREAM.port, timeout=1800)


def token_count(text):
    if not text:
        return 0
    conn = connection()
    try:
        conn.request("POST", "/tokenize", json.dumps({"content": text}), {"Content-Type": "application/json"})
        result = conn.getresponse()
        return len(json.loads(result.read())["tokens"]) if result.status == 200 else None
    except Exception:
        return None
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        if not dashboard.handle(self):
            self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        started = time.monotonic()
        request_id = uuid.uuid4().hex[:12]
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            payload = json.loads(body) if body else {}
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        original_payload = deepcopy(payload)
        has_source = "identifier" in payload
        raw_source = payload.pop("identifier", "")
        source = raw_source if isinstance(raw_source, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", raw_source) else "unknown"
        emit(f"REQUEST INCOMING {request_id}", {"request_id": request_id, "source": source, "method": self.command, "path": self.path})
        chat = self.path.split("?")[0].endswith("/chat/completions")
        messages = payload.get("messages", []) if chat else []
        params = {k: v for k, v in payload.items() if k != "messages"} if chat else {}
        if chat and payload.get("stream"):
            payload.setdefault("stream_options", {})["include_usage"] = True
        client_progress = bool(payload.get("return_progress"))
        if chat and payload.get("stream") and os.environ.get("LLM_ENGINE") != "vllm":
            payload["return_progress"] = True
        if chat and os.environ.get("LLM_ENGINE") == "vllm":
            if "reasoning_budget_tokens" in payload:
                payload["thinking_token_budget"] = payload.pop("reasoning_budget_tokens")
        if has_source or (chat and (payload.get("stream") or os.environ.get("LLM_ENGINE") == "vllm")):
            body = json.dumps(payload).encode()
        request_record = {"request_id": request_id}
        if chat:
            request_record["parameters"] = params
            if PROMPT_LOG:
                request_record["conversation"] = conversation_view(messages)
        host = self.headers.get("Host")
        request_url = "http://" + host + self.path if host else None
        record_handle = dashboard.start(request_id, source, self.command, self.path,
                                        original_payload if PROMPT_LOG or not chat else {"logging": "disabled"},
                                        request_url)
        response_json = None
        response_text, reasoning, usage, finish, tool_calls = [], [], {}, None, {}
        timings = {}
        rate = throughput.RequestRate(request_id)
        conn = connection()
        status, error, sent_headers = 502, None, False
        try:
            headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
            if self.headers.get("Authorization"):
                headers["Authorization"] = self.headers["Authorization"]
            conn.request(self.command, self.path, body=body or None, headers=headers)
            emit(f"REQUEST SENT {request_id}", request_record)
            upstream = conn.getresponse()
            status = upstream.status
            self.send_response(status)
            self.send_header("Content-Type", upstream.getheader("Content-Type", "application/json"))
            self.send_header("Connection", "close")
            self.end_headers()
            sent_headers = True
            self.close_connection = True

            def collect(obj):
                nonlocal usage, finish, timings
                if obj.get("usage"):
                    usage = obj["usage"]
                if obj.get("timings"):
                    timings = obj["timings"]
                if isinstance(obj.get("prompt_progress"), dict):
                    rate.progress(obj["prompt_progress"])
                for choice in obj.get("choices", []):
                    part = choice.get("delta") or choice.get("message") or {}
                    if payload.get("stream"):
                        if part.get("reasoning_content") or part.get("reasoning"):
                            rate.output(reasoning=True)
                        if part.get("content") or part.get("tool_calls"):
                            rate.output()
                    for index, call in enumerate(part.get("tool_calls") or []):
                        key = (choice.get("index", 0), call.get("index", index))
                        target = tool_calls.setdefault(key, {"id": "", "type": "", "function": {"name": "", "arguments": ""}})
                        for field in ("id", "type"):
                            if call.get(field):
                                target[field] += call[field]
                        for field in ("name", "arguments"):
                            target["function"][field] += (call.get("function") or {}).get(field) or ""
                    if isinstance(part.get("content"), str):
                        response_text.append(part["content"])
                    thought = part.get("reasoning_content") or part.get("reasoning")
                    if isinstance(thought, str):
                        reasoning.append(thought)
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]

            if chat and payload.get("stream") and status < 400:
                skip_blank = False
                progress_role_sent = False
                while True:
                    line = upstream.readline()
                    if not line:
                        break
                    if skip_blank and not line.strip():
                        skip_blank = False
                        continue
                    skip_blank = False
                    if line.startswith(b"data:"):
                        raw = line[5:].strip()
                        if raw and raw != b"[DONE]":
                            try:
                                chunk = json.loads(raw)
                                collect(chunk)
                                if "prompt_progress" in chunk and not client_progress:
                                    chunk.pop("prompt_progress")
                                    choices = chunk.get("choices") or []
                                    has_output = any(
                                        c.get("finish_reason") or any(
                                            (c.get("delta") or {}).get(k)
                                            for k in ("content", "reasoning_content", "reasoning", "tool_calls")
                                        ) for c in choices
                                    )
                                    if not has_output and not chunk.get("usage"):
                                        if progress_role_sent:
                                            skip_blank = True
                                            continue
                                        progress_role_sent = True
                                    line = b"data: " + json.dumps(chunk, ensure_ascii=False).encode() + b"\n"
                            except ValueError:
                                pass
                    self.wfile.write(line)
                    self.wfile.flush()
            else:
                data = upstream.read()
                if RESPONSE_LOG:
                    try:
                        response_json = json.loads(data)
                    except (ValueError, UnicodeDecodeError):
                        response_json = {"body": data[:1048576].decode("utf-8", errors="replace"), "truncated": len(data) > 1048576}
                self.wfile.write(data)
                self.wfile.flush()
                if chat:
                    try:
                        collect(json.loads(data))
                    except ValueError:
                        pass
        except (OSError, http.client.HTTPException) as exc:
            error = type(exc).__name__
            if not sent_headers:
                status = 502
            elif isinstance(exc, (BrokenPipeError, ConnectionResetError)):
                status = 499
            emit(f"GATEWAY ERROR {request_id}", {"request_id": request_id, "error": error}, "ERROR")
            self.close_connection = True
            if not sent_headers:
                try:
                    self.send_error(502, "Upstream LLM unavailable")
                except OSError:
                    pass
        finally:
            upstream_finished = time.monotonic()
            conn.close()
            elapsed = round(time.monotonic() - started, 3)
            if RESPONSE_LOG and chat and payload.get("stream") and status < 400:
                message = {"role": "assistant", "content": "".join(response_text)}
                if tool_calls:
                    message["tool_calls"] = list(tool_calls.values())
                response_json = {"choices": [{"message": message, "finish_reason": finish}], "usage": usage,
                                 "representation": "assembled from stream"}
            dashboard.finish(record_handle, status, elapsed, response_json if RESPONSE_LOG else None, error)
            if chat:
                details = usage.get("completion_tokens_details") or {}
                reasoning_tokens = details.get("reasoning_tokens", usage.get("reasoning_tokens"))
                if reasoning_tokens is None and reasoning:
                    reasoning_tokens = token_count("".join(reasoning))
                if reasoning_tokens is None and (
                    (payload.get("chat_template_kwargs") or {}).get("enable_thinking") is False
                    or payload.get("reasoning_effort") == "none"
                ):
                    reasoning_tokens = 0
                if reasoning_tokens is None and usage.get("completion_tokens") is not None and not reasoning:
                    reasoning_tokens = 0
                rate.finish(timings, usage.get("completion_tokens"), reasoning_tokens, upstream_finished)
                reasoning_estimated = reasoning_tokens is not None and not details.get("reasoning_tokens") and bool(reasoning)
                record = {
                    "request_id": request_id, "status": status,
                    "input_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "reasoning_tokens": reasoning_tokens,
                    "reasoning_tokens_estimated": reasoning_estimated,
                    "response_tokens": (usage.get("completion_tokens") - reasoning_tokens)
                        if isinstance(usage.get("completion_tokens"), int) and isinstance(reasoning_tokens, int) else None,
                    "seconds": elapsed, "finish_reason": finish, "error": error,
                }
                if status >= 400:
                    record = {"request_id": request_id, "status": status, "seconds": elapsed}
                elif RESPONSE_LOG:
                    if response_text and "".join(response_text):
                        record["response"] = readable("".join(response_text))
                    if tool_calls:
                        calls = []
                        for call in tool_calls.values():
                            call["function"]["arguments"] = readable(call["function"]["arguments"])
                            calls.append(call)
                        record["tool_calls"] = calls
                emit(f"RESPONSE COMPLETE {request_id}", record, "WARNING" if status >= 400 else "INFO")
            else:
                emit(f"RESPONSE COMPLETE {request_id}", {"request_id": request_id, "status": status,
                     "seconds": round(time.monotonic() - started, 3)}, "WARNING" if status >= 400 else "INFO")


if __name__ == "__main__":
    dashboard.init()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), Handler).serve_forever()
