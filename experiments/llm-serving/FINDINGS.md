# Serving findings

## Selected configuration

The shared server remains on Qwen 3.5 9B Q4_K_M with llama.cpp. It now uses 24 slots and a 49,152-token context with unified KV cache, flash attention, batch size 4,096 and microbatch size 1,024. Gambit uses the logging gateway. Host port 8000 is the gateway and port 18001 is the direct inference endpoint.

The final gateway verification completed 50 requests in 95.159 seconds with no HTTP errors or length stops. The original 12-slot, 65,536-context configuration took 513.680 seconds on the same corpus. This is approximately 5.4× faster in wall time. The final sampled GPU peak was 8,064 MiB. These are workload measurements, not a guarantee for every request.

The 16K context generated frequent KV-cache preemption warnings. The 32K and 48K trials took approximately 96 seconds each. The 48K configuration leaves more room for concurrent requests. The final streaming sample took roughly 6.5–7.1 seconds to the first visible text and 7–19 seconds total per request. Thinking is still enabled.

## Alternatives

The Qwen 3 8B AWQ vLLM eager-mode run completed in 199 seconds at 12-way client concurrency and approximately 8,300 MiB peak GPU memory. Raising client concurrency to 32 took 290 seconds. The matched Qwen 3 8B GGUF llama.cpp trial at 16K took 110 seconds at 12-way concurrency. Quantizations and runtimes differ, so this is a practical comparison, not a controlled kernel benchmark.

The 8B model also produced a faulty TypeScript deduplication implementation in the coding sample. The original 3.5 model supplied a correct implementation for that example. Eight coding prompts cannot establish overall coding quality, but the sample supports retaining 3.5 for the shared coding workload. The Qwen 3.5 AWQ vLLM trial exceeded the GPU target during loading and was stopped. An earlier vLLM trial coincided with Docker Desktop going offline, so the successful vLLM trials used an 8 GiB host-memory limit and eager execution.

## Method and limitations

The 50 prompts cover review, exploration, hints, opening advice, human-style lines, lessons and formatting. They use synthetic legal positions and the application prompt builders. The same requested settings were used throughout the main runs, with medium reasoning, a 512-token reasoning budget and a 1,536-token generation limit. vLLM uses its corresponding `thinking_token_budget` parameter. The benchmark enables thinking for every task, including formatting, to compare serving settings consistently. Production formatting normally disables thinking.

Outputs are sampled at temperature 0.2, so token counts and text vary. Timings include queueing. The initial sweeps used direct server access; the final run used the gateway. GPU samples are total device memory, collected periodically, and can miss short spikes. The original baseline and some temporary runs have no sampled peak. JSON parsing is only a basic structural check and does not verify chess claims. Raw prompts and responses remain on the data drive. See [RESULTS.md](RESULTS.md) for per-task mean, minimum and maximum times.

## Operations

The gateway writes JSONL to the configured data-drive log directory and pretty-prints request records in Docker logs. It counts separated reasoning tokens when possible and never logs the reasoning text. Counts inferred by tokenization are marked as estimates. The server performs continuous batching, and no extra batching queue was added. Internal clients should use the gateway address to receive logging. Keep logs private and rotate the JSONL file as needed.
