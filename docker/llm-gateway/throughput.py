"""Rolling gateway-wide token rates. No prompt or reasoning text is stored."""
from collections import deque
from threading import Lock
import time

WINDOW = 5.0
_lock = Lock()
_events = deque()
_intervals = []


def _prune(now):
    while _events and _events[0][0] <= now - WINDOW:
        _events.popleft()
    _intervals[:] = [item for item in _intervals if item[1] > now - WINDOW]


def _add(now, request_id, kind, count):
    if count > 0:
        _events.append([now, request_id, kind, count])


class RequestRate:
    """Track progress and reconcile streamed estimates with final usage."""

    def __init__(self, request_id, clock=time.monotonic):
        self.id = request_id
        self.clock = clock
        self.input_seen = 0
        self.reasoning_chunks = 0
        self.output_chunks = 0
        self.first_output = None

    def progress(self, progress):
        processed = progress.get("processed")
        cached = progress.get("cache", 0)
        if not isinstance(processed, int) or not isinstance(cached, int):
            return
        count = max(0, processed - cached)
        now = self.clock()
        with _lock:
            _prune(now)
            _add(now, self.id, "input", max(0, count - self.input_seen))
        self.input_seen = max(self.input_seen, count)

    def output(self, reasoning=False):
        # SSE deltas can contain multiple tokens. Reconcile with usage at finish.
        now = self.clock()
        if self.first_output is None:
            self.first_output = now
        kind = "reasoning" if reasoning else "output"
        if reasoning:
            self.reasoning_chunks += 1
        else:
            self.output_chunks += 1
        with _lock:
            _prune(now)
            _add(now, self.id, kind, 1)

    def finish(self, timings, completion_tokens, reasoning_tokens, ended=None):
        now = self.clock()
        ended = now if ended is None else ended
        timings = timings if isinstance(timings, dict) else {}
        with _lock:
            _prune(now)
            predicted_ms = timings.get("predicted_ms", 0)
            predicted_s = predicted_ms / 1000 if isinstance(predicted_ms, (int, float)) else 0
            # Non-streaming requests have no progress events. Approximate the
            # prefill interval using the server's measured prompt duration.
            if not self.input_seen:
                count = timings.get("prompt_n")
                ms = timings.get("prompt_ms")
                if isinstance(count, int) and count > 0 and isinstance(ms, (int, float)) and ms > 0:
                    end = self.first_output if self.first_output is not None else ended - predicted_s
                    _intervals.append([end - ms / 1000, end, "input", count])
            if not isinstance(completion_tokens, int) or not isinstance(reasoning_tokens, int):
                return
            reasoning_tokens = min(max(0, reasoning_tokens), max(0, completion_tokens))
            targets = {"reasoning": reasoning_tokens, "output": max(0, completion_tokens - reasoning_tokens)}
            chunks = {"reasoning": self.reasoning_chunks, "output": self.output_chunks}
            for kind, target in targets.items():
                if chunks[kind]:
                    for event in _events:
                        if event[1] == self.id and event[2] == kind:
                            event[3] *= target / chunks[kind]
                elif target:
                    if predicted_s > 0:
                        _intervals.append([ended - predicted_s, ended, kind, target])
                    else:
                        _add(ended, self.id, kind, target)


def rates():
    now = time.monotonic()
    with _lock:
        _prune(now)
        totals = {"input": 0.0, "reasoning": 0.0, "output": 0.0}
        for _, _, kind, count in _events:
            totals[kind] += count
        for start, end, kind, count in _intervals:
            overlap = max(0, min(now, end) - max(now - WINDOW, start))
            if end > start:
                totals[kind] += count * overlap / (end - start)
    return {"window_seconds": WINDOW,
            **{kind: round(count / WINDOW, 1) for kind, count in totals.items()},
            "total_output": round((totals["reasoning"] + totals["output"]) / WINDOW, 1)}
