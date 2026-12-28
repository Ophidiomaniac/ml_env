"""Concurrent OpenAI-compatible benchmark. Writes raw results outside the repository."""
import argparse
import concurrent.futures
import json
import statistics
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone


def summarize(rows):
    ok = [r for r in rows if r.get("error") is None]
    times = sorted(r["seconds"] for r in ok)
    def percentile(p):
        return round(times[min(len(times)-1, int((len(times)-1)*p))], 3) if times else None
    return {"requests": len(rows), "ok": len(ok), "errors": len(rows)-len(ok),
            "mean_s": round(statistics.mean(times), 3) if times else None,
            "min_s": percentile(0), "max_s": percentile(1), "p50_s": percentile(.5), "p95_s": percentile(.95),
            "completion_tokens": sum(r.get("completion_tokens") or 0 for r in ok),
            "length_stops": sum(r.get("finish_reason") == "length" for r in ok),
            "empty_answers": sum(not r.get("content", "").strip() for r in ok)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--corpus", default="/tmp/gambit-corpus.jsonl")
    p.add_argument("--output", required=True)
    p.add_argument("--parallel", type=int, default=12)
    p.add_argument("--model", default="local-model")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--sample-per-task", type=int, default=0)
    p.add_argument("--stream", action="store_true")
    p.add_argument("--engine", choices=("llama", "vllm"), default="llama")
    args = p.parse_args()
    with open(args.corpus, encoding="utf-8-sig") as f:
        corpus = [json.loads(line) for line in f if line.strip()]
    if args.limit:
        corpus = corpus[:args.limit]
    if args.sample_per_task:
        counts = defaultdict(int)
        selected = []
        for row in corpus:
            if counts[row["task"]] < args.sample_per_task:
                selected.append(row)
                counts[row["task"]] += 1
        corpus = selected

    def run(row):
        payload = {"model": args.model, "messages": row["messages"], "temperature": .2,
            "max_tokens": 1536, "reasoning_budget_tokens": 512, "reasoning_effort": "medium",
            "chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "medium"}, "stream": args.stream}
        if args.engine == "vllm":
            # vLLM uses a different parameter name from llama.cpp.
            payload["thinking_token_budget"] = 512
        if args.stream:
            payload["stream_options"] = {"include_usage": True}
        req = urllib.request.Request(args.url.rstrip("/") + "/v1/chat/completions",
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        start = time.monotonic()
        out = {"id": row["id"], "task": row["task"], "error": None}
        try:
            with urllib.request.urlopen(req, timeout=1800) as response:
                if args.stream:
                    chunks, usage, finish = [], {}, None
                    for line in response:
                        if not line.startswith(b"data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == b"[DONE]":
                            continue
                        obj = json.loads(data)
                        usage = obj.get("usage") or usage
                        for choice in obj.get("choices", []):
                            delta = choice.get("delta") or {}
                            if delta.get("content"):
                                out.setdefault("first_visible_s", round(time.monotonic()-start, 3))
                                chunks.append(delta["content"])
                            finish = choice.get("finish_reason") or finish
                    content = "".join(chunks)
                else:
                    obj = json.load(response)
                    choice = obj["choices"][0]
                    content = choice["message"].get("content") or ""
                    usage, finish = obj.get("usage") or {}, choice.get("finish_reason")
                detail = usage.get("completion_tokens_details") or {}
                out.update(content=content, finish_reason=finish, input_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"), reasoning_tokens=detail.get("reasoning_tokens"))
        except Exception as exc:
            out["error"] = f"{type(exc).__name__}: {exc}"
            if isinstance(exc, urllib.error.HTTPError):
                out["error"] += " " + exc.read(800).decode(errors="replace")
        out["seconds"] = round(time.monotonic()-start, 3)
        return out

    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as pool:
        rows = list(pool.map(run, corpus))
    wall = time.monotonic()-start
    groups = defaultdict(list)
    for row in rows:
        groups[row["task"]].append(row)
    result = {"timestamp_ist": datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat(),
        "engine": args.engine, "parallel": args.parallel, "stream": args.stream, "max_tokens": 1536, "reasoning_budget": 512,
        "reasoning_effort": "medium", "wall_s": round(wall, 3),
        "requests_per_s": round(len(rows)/wall, 3), "overall": summarize(rows),
        "by_task": {key: summarize(value) for key, value in groups.items()}, "requests": rows}
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "requests"}, indent=2))


if __name__ == "__main__":
    main()
