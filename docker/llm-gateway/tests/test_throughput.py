import unittest
from unittest.mock import patch

import throughput


class ThroughputTests(unittest.TestCase):
    def setUp(self):
        throughput._events.clear()
        throughput._intervals.clear()
        self.now = 100.0
        throughput._input_available = None
        self.clock = patch("throughput.time.monotonic", side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.addCleanup(throughput._events.clear)
        self.addCleanup(throughput._intervals.clear)

    def test_stream_progress_and_final_counts(self):
        rate = throughput.RequestRate("one", clock=lambda: self.now)
        sampler = throughput.SlotSampler(lambda: [])
        sampler.observe([{"id": 1, "id_task": 10, "is_processing": True,
                          "n_prompt_tokens_processed": 20, "n_prompt_tokens_cache": 10}], self.now)
        sampler.observe([{"id": 1, "id_task": 10, "is_processing": True,
                          "n_prompt_tokens_processed": 40, "n_prompt_tokens_cache": 10}], self.now)
        sampler.observe([{"id": 1, "id_task": 10, "is_processing": True,
                          "n_prompt_tokens_processed": 40, "n_prompt_tokens_cache": 10}], self.now)
        rate.output(reasoning=True)
        rate.output()
        rate.finish({}, 15, 10)
        self.assertEqual(throughput.rates(), {
            "window_seconds": 5.0, "input_available": True, "input": 8.0, "reasoning": 2.0,
            "output": 1.0, "total_output": 3.0,
        })
        self.now += 5
        self.assertEqual(throughput.rates()["total_output"], 0)
        self.assertEqual(throughput.rates()["input"], 0)

    def test_concurrent_requests_are_summed(self):
        for ident in ("one", "two"):
            rate = throughput.RequestRate(ident, clock=lambda: self.now)
            rate.output()
            rate.finish({}, 10, 0)
        self.assertEqual(throughput.rates()["output"], 4.0)

    def test_nonstream_intervals_age_out(self):
        rate = throughput.RequestRate("one", clock=lambda: self.now)
        rate.finish({"prompt_n": 100, "prompt_ms": 2000, "predicted_ms": 4000},
                    40, 10)
        self.assertEqual(throughput.rates()["input"], 0)
        self.assertEqual(throughput.rates()["output"], 6.0)
        self.assertEqual(throughput.rates()["reasoning"], 2.0)
        self.now += 3
        self.assertEqual(throughput.rates()["output"], 3.0)
        self.now += 5
        self.assertEqual(throughput.rates()["total_output"], 0)

    def test_unknown_usage_keeps_stream_estimates(self):
        rate = throughput.RequestRate("one", clock=lambda: self.now)
        rate.output(reasoning=True)
        rate.finish({}, None, None)
        self.assertEqual(throughput.rates()["reasoning"], 0.2)


if __name__ == "__main__":
    unittest.main()
