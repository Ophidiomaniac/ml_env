"""Rolling gateway-wide token rates. No prompt or reasoning text is stored."""
from collections import deque
from threading import Condition, Lock, Thread
import time

WINDOW = 5.0
_lock = Lock()
_events = deque()
_intervals = []
_input_available = None


def _prune(now):
    while _events and _events[0][0] <= now - WINDOW:
        _events.popleft()
    _intervals[:] = [item for item in _intervals if item[1] > now - WINDOW]


def _add(now, request_id, kind, count):
    if count > 0:
        _events.append([now, request_id, kind, count])


class SlotSampler:
    """Sample llama.cpp's live prompt counters while gateway chats are active."""

    def __init__(self, fetch, interval=0.15):
        self.fetch = fetch
        self.interval = interval
        self.condition = Condition()
        self.active = 0
        self.thread = None
        self.seen = {}

    def begin(self):
        with self.condition:
            self.active += 1
            if self.thread is None:
                self.thread = Thread(target=self._run, daemon=True, name="prompt-sampler")
                self.thread.start()
            self.condition.notify_all()

    def end(self):
        with self.condition:
            self.active = max(0, self.active - 1)
            self.condition.notify_all()

    def observe(self, slots, now):
        global _input_available
        current = {}
        with _lock:
            _input_available = True
            _prune(now)
            for slot in slots:
                if not isinstance(slot, dict) or not slot.get("is_processing"):
                    continue
                task = slot.get("id_task")
                processed = slot.get("n_prompt_tokens_processed")
                if not isinstance(task, int) or not isinstance(processed, int) or processed < 0:
                    continue
                key = (slot.get("id"), task)
                previous = self.seen.get(key, 0)
                # This counter excludes cached tokens and stays fixed during decoding.
                _add(now, str(key), "input", max(0, processed - previous))
                current[key] = max(previous, processed)
            self.seen = current

    def _run(self):
        global _input_available
        while True:
            with self.condition:
                if not self.active:
                    self.seen.clear()
                self.condition.wait_for(lambda: self.active > 0)
            try:
                slots = self.fetch()
                if not isinstance(slots, list):
                    raise ValueError("Invalid slot response")
                self.observe(slots, time.monotonic())
            except (OSError, ValueError):
                with _lock:
                    _input_available = False
            with self.condition:
                if self.active:
                    self.condition.wait(timeout=self.interval)


class RequestRate:
    """Track progress and reconcile streamed estimates with final usage."""

    def __init__(self, request_id, clock=time.monotonic):
        self.id = request_id
        self.clock = clock
        self.reasoning_chunks = 0
        self.output_chunks = 0

    def output(self, reasoning=False):
        # SSE deltas can contain multiple tokens. Reconcile with usage at finish.
        now = self.clock()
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
    return {"window_seconds": WINDOW, "input_available": _input_available,
            **{kind: round(count / WINDOW, 1) for kind, count in totals.items()},
            "total_output": round((totals["reasoning"] + totals["output"]) / WINDOW, 1)}
