# Shared llama.cpp server

The shared Compose service is configured in the environment directory containing its `.env` and `compose.yaml`. Set `ML_ENV_DIR` to that directory. Configure `LLM_CONTEXT_SIZE`, `LLM_PARALLEL_SLOTS`, `LLM_FLASH_ATTENTION`, `LLM_BATCH_SIZE` and `LLM_UBATCH_SIZE` there. Keep the model path and alias aligned with the client.

The selected configuration uses 65536 context tokens, 12 slots, Flash Attention, unified KV storage and batch sizes 4096 / 1024. See the [full tuning results](benchmarks/tuning-results.md) for six tested configurations, latency and GPU memory. Larger contexts and more slots do not necessarily improve single-request latency.

Restart only the LLM service after changing its configuration. This interrupts active requests.

```bash
docker compose -p ml_env --project-directory "$ML_ENV_DIR" -f "$ML_ENV_DIR/compose.yaml" up -d --no-deps --force-recreate llm-server
```

Check container health and GPU memory after startup. The optional override in this repository reads the same tuning variables for older shared Compose files that lack these settings. Saved coaching concurrency is configured separately with `GAMBIT_COACH_WORKERS`.
