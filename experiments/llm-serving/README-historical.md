# Local LLM serving experiments

The benchmark exercises Gambit's prompt builders with 50 synthetic, legal chess positions and teaching tasks. A separate eight-prompt coding set checks whether a faster model remains useful for coding. No account games or credentials are included.

## Running the benchmark

Generate the chess corpus in a Gambit backend container with `PYTHONPATH=/app python /tmp/make_corpus.py`. Copy `make_corpus.py` and `benchmark.py` into the container first. The generator requires python-chess and Stockfish. Keep generated results and model files outside the repository on the data drive.

Run `python benchmark.py --url http://llm-server:8000 --parallel 12 --output /tmp/results.json` in a container connected to the serving network. Add `--stream --sample-per-task 1 --parallel 1` for first-visible-token latency. Use `--engine vllm` to translate the thinking budget. Copy `coding_corpus.jsonl` into the container and pass `--corpus` for coding tests.

The PowerShell scripts stop the shared LLM server during experiments and restore it in a `finally` block. Run them only when the server is idle. They assume the local Compose container names and D: model location. Adjust those values for another installation. A forced process termination or host restart can bypass restoration, so check `docker ps` afterward.

## Logging gateway

The gateway forwards OpenAI-compatible requests, including streaming responses. It logs `REQUEST INCOMING`, `REQUEST SENT`, and `RESPONSE COMPLETE` with a shared request ID. Each header includes severity and IST date and time in `DD-MM-YY | HH:MM:SS` format, followed by a readable JSON object. Conversation messages retain their original order, including assistant and tool messages. JSON prompt content and tool arguments are decoded for readability. Prose prompts are limited to 100 words per message. Private reasoning text is never logged. When the server omits reasoning-token counts, the gateway estimates them by tokenizing the separated reasoning field. Unknown and null fields are omitted. Gateway errors receive their own error header. Upstream HTTP failures report the status code.

Set `LLM_LOG_PROMPTS=false` or `LLM_LOG_RESPONSES=false` to disable those fields. Logs can contain sensitive code or user text. Store them on a protected data drive and manage retention. Docker stdout logs use a size limit, while the text log file needs separate retention management.

The gateway is a logging proxy. The inference server handles continuous batching. It avoids an additional queue that could delay interactive requests. Set `GAMBIT_LLM_BASE_URL` to the gateway address on the shared Docker network. Host clients can use the gateway's published port.

## Comparing results

`report.py RESULTS_DIRECTORY RUN_NAME ...` prints aggregate tables without copying prompts or responses. The raw result files contain model output and should remain outside Git. Runs use medium reasoning, a requested 512-token thinking budget and a 1,536-token generation limit. Different model quantizations, sampling variation and cache settings affect comparisons. JSON validity alone does not establish chess accuracy.
