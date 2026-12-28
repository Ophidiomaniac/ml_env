# LLM tuning results

## Method

Twenty prompts, four each for saved analysis, exploration, puzzles, human-style lines and lessons. Human-style prompts used saved engine lines as stand-ins for Maia predictions. Each configuration ran one isolated request per category, followed by a batch with eight client workers. Times are wall-clock seconds, including queueing. Existing reasoning and output budgets were unchanged. Outputs were checked for successful completion, not independently evaluated for chess quality.

## Single requests

| Category | 4 slots / 24K | 8 slots / 48K | 12 slots / 64K |
|---|---:|---:|---:|
| analysis | 20.67 | 22.70 | 22.57 |
| exploration | 9.13 | 13.91 | 12.49 |
| puzzle | 10.92 | 12.94 | 12.42 |
| maia | 16.52 | 13.29 | 13.45 |
| lesson | 34.33 | 28.82 | 29.18 |

One observation per category is insufficient to establish a reliable single-request speedup.

## Concurrent requests

Each cell is average / minimum / maximum seconds. The 12-slot run stopped at the experiment cutoff after 12 of 20 requests, so its missing categories and total throughput are unknown.

| Category | 4 slots / 24K | 8 slots / 48K | 12 slots / 64K |
|---|---:|---:|---:|
| analysis | 104.35 / 76.15 / 132.10 (n=4) | 110.08 / 101.78 / 121.12 (n=4) | 90.20 / 84.92 / 96.30 (n=4) |
| exploration | 52.98 / 36.71 / 68.35 (n=4) | 46.11 / 38.05 / 56.09 (n=4) | 37.67 / 35.66 / 38.48 (n=4) |
| puzzle | 69.58 / 65.09 / 74.01 (n=4) | 45.50 / 39.65 / 52.12 (n=4) | 36.61 / 31.61 / 41.30 (n=4) |
| maia | 76.52 / 67.70 / 85.88 (n=4) | 52.73 / 50.56 / 54.65 (n=4) | not completed |
| lesson | 88.20 / 80.97 / 94.76 (n=4) | 58.17 / 48.21 / 65.13 (n=4) | not completed |

## Configuration and deployment

| Setting | 4 slots | 8 slots | 12 slots |
|---|---:|---:|---:|
| Context | 24576 | 49152 | 65536 |
| Batch / microbatch | 2048 / 512 | 2048 / 512 | 4096 / 1024 |
| Peak GPU memory (MiB) | 6606 | 7483 | 8290 |
| Full batch elapsed (s) | 223.74 | 169.36 | incomplete |
| Full batch generated tokens/s | 78.7 | 102.8 | unavailable |

The 8-slot configuration reduced full-batch time by 24.3% and increased aggregate throughput by 30.6% against the baseline. The 12-slot configuration improved average latency for the three completed categories versus eight slots and is deployed provisionally. It has not been shown to win the full suite or consistently improve live latency. GPU utilization and power varied during testing. Repeat complete mixed batches before treating this as a definitive optimum.

Saved coaching uses eight concurrent workers by default. Twelve server slots leave capacity for other requests, though GPU contention can still affect live latency. Set GAMBIT_COACH_WORKERS to adjust. The 8-slot configuration is a lower-memory fallback.
