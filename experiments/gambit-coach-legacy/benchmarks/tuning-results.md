# Local LLM tuning results

The suite contains 20 prompts, four per category. Each run also measured one isolated request per category. The batch used 12 client workers and unchanged application reasoning and generation budgets. Human-style prompts used saved engine lines as stand-ins for Maia predictions. Results are single runs with variable generated lengths and warm-cache effects. They do not establish statistical significance.

| Configuration | Batch time (s) | Generated tokens/s | Peak GPU MiB | Completed batch |
|---|---:|---:|---:|---:|
| 65K · 12 slots · F16 | 124.59 | 139.3 | 8359 | 20/20 |
| 24K · 12 slots · F16 | 153.02 | 125.7 | 6931 | 19/20 |
| 16K · 8 slots · F16 | 137.58 | 127.1 | 6424 | 20/20 |
| 24K · 8 slots · MTP 2 | 180.34 | 106.2 | 7149 | 19/20 |
| 24K · 8 slots · Q8 KV | 127.39 | 137.7 | 6322 | 20/20 |
| 65K · 12 slots · MTP 2 | 145.58 | 119.9 | 8813 | 20/20 |

## Isolated requests

Seconds per request. A length finish indicates an incomplete answer and should not be interpreted as a speed win.

| Category | 65K · 12 slots · F16 | 24K · 12 slots · F16 | 16K · 8 slots · F16 | 24K · 8 slots · MTP 2 | 24K · 8 slots · Q8 KV | 65K · 12 slots · MTP 2 |
|---|---:|---:|---:|---:|---:|---:|
| analysis | 19.29 | 22.07 | 20.16 | 17.87 | 22.0 | 18.54 |
| exploration | 8.7 | 9.26 | 10.95 | 12.77 | 10.98 | 12.68 |
| puzzle | 8.41 | 11.7 | 11.35 | 12.34 | 12.33 | 12.14 |
| maia | 9.79 | 13.04 | 12.93 | 12.12 | 12.9 | 12.14 |
| lesson | 59.35 (length) | 27.71 | 28.0 | 28.25 | 27.68 | 36.54 |

## Concurrent latency

Cells show average / minimum / maximum seconds, including queue time.

| Category | 65K · 12 slots · F16 | 24K · 12 slots · F16 | 16K · 8 slots · F16 | 24K · 8 slots · MTP 2 | 24K · 8 slots · Q8 KV | 65K · 12 slots · MTP 2 |
|---|---:|---:|---:|---:|---:|---:|
| analysis | 102.1 / 100.4 / 102.8 | 99.4 / 98.6 / 100.7 | 83.2 / 74.9 / 91.5 | 94.9 / 87.1 / 102.5 | 90.1 / 75.6 / 104.1 | 119.6 / 116.9 / 123.2 |
| exploration | 53.5 / 45.0 / 63.8 | 50.4 / 46.5 / 55.9 | 39.0 / 35.6 / 42.2 | 60.9 / 39.4 / 81.1 | 48.3 / 31.1 / 66.3 | 64.5 / 53.6 / 75.9 |
| puzzle | 54.5 / 47.8 / 67.1 | 55.1 / 49.9 / 58.1 | 66.5 / 63.9 / 69.6 | 59.1 / 40.6 / 78.0 | 37.9 / 31.0 / 42.2 | 63.0 / 57.1 / 69.9 |
| maia | 51.1 / 49.7 / 53.8 | 48.3 / 47.5 / 49.2 | 71.3 / 69.6 / 73.3 | 79.0 / 76.8 / 80.9 | 53.6 / 39.1 / 69.2 | 59.1 / 58.1 / 60.4 |
| lesson | 64.2 / 55.6 / 71.5 | 72.5 / 63.0 / 94.8 | 69.4 / 67.5 / 70.7 | 80.2 / 72.9 / 99.1 | 72.8 / 60.7 / 85.0 | 74.9 / 69.2 / 81.2 |

## Interpretation

The deployed 65K/12-slot F16 configuration had the highest measured aggregate throughput. The 24K/8-slot Q8 KV run was close, with materially lower VRAM, but changes slots and KV precision together. The 24K/12-slot run isolates the context-size change more closely. A larger context does not inherently accelerate decoding. It reserves more KV capacity and can retain more cached tokens. These measurements cannot separate cache effects from run-to-run variance.
MTP produced a small isolated analysis improvement in one sample, but reduced aggregate throughput in the matched 65K/12-slot run. No model weights or application token budgets were changed.

## Live requests during background work

Eight background analysis requests were started, followed five seconds later by two streamed live requests. This is one run on the deployed configuration. First visible content excludes hidden reasoning.

| Live category | First visible (s) | Total (s) | Finish |
|---|---:|---:|---|
| exploration | 15.31 | 18.15 | stop |
| puzzle | 15.3 | 17.91 | stop |
