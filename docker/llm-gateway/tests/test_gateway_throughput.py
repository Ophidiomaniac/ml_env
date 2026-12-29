import json
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import dashboard
import gateway
import throughput


class FakeModel(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        self.server.payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        chunks = [
            {"choices": [{"delta": {"role": "assistant"}}],
             "prompt_progress": {"processed": 0, "cache": 0}},
            {"choices": [{"delta": {"role": "assistant"}}],
             "prompt_progress": {"processed": 20, "cache": 5}},
            {"choices": [{"delta": {"reasoning_content": "private"}}]},
            {"choices": [{"delta": {"content": "answer"}}]},
            {"choices": [], "usage": {"prompt_tokens": 20, "completion_tokens": 6},
             "timings": {"prompt_n": 15, "prompt_ms": 10, "predicted_ms": 100}},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


@contextmanager
def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class GatewayThroughputTests(unittest.TestCase):
    def test_stream_progress_is_internal_and_rates_are_split(self):
        throughput._events.clear()
        throughput._intervals.clear()
        with serve(FakeModel) as (model, model_url), serve(gateway.Handler) as (_, gateway_url):
            with patch.object(gateway, "UPSTREAM", urlsplit(model_url)), \
                 patch.object(gateway, "emit"), patch.object(gateway, "token_count", return_value=2):
                body = json.dumps({"model": "local-model", "identifier": "test",
                                   "messages": [{"role": "user", "content": "test"}],
                                   "stream": True}).encode()
                req = Request(gateway_url + "/v1/chat/completions", data=body,
                              headers={"Content-Type": "application/json"})
                with urlopen(req, timeout=5) as response:
                    data = response.read().decode()
                self.assertNotIn("prompt_progress", data)
                self.assertIn("answer", data)
                self.assertIn("data: [DONE]", data)
                self.assertTrue(model.payload["return_progress"])
                self.assertNotIn("identifier", model.payload)
        rates = throughput.rates()
        self.assertEqual(rates["input"], 3.0)
        self.assertEqual(rates["reasoning"], 0.4)
        self.assertEqual(rates["output"], 0.8)
        self.assertEqual(rates["total_output"], 1.2)
        self.assertFalse(any("private" in json.dumps(r) for r in dashboard.HISTORY.values()))


if __name__ == "__main__":
    unittest.main()
