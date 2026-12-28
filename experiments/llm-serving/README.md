# LLM serving experiments

The active server and gateway live in the root Compose file and
`docker/llm-gateway/`. This directory contains the benchmark harness, synthetic
coding corpus, experiment scripts and recorded results.

- [FINDINGS.md](FINDINGS.md) explains the selection and limitations.
- [RESULTS.md](RESULTS.md) contains per-run and per-task timings.
- `benchmark.py`, `report.py`, and `make_corpus.py` support benchmark runs.
- `run_*.ps1` and `verify_deployment.ps1` are historical scripts. They refer to
  the Gambit backend container and can stop or replace the shared model server.
  Review and adapt their container names, model paths, and network before use.
- `compose.llm-gateway.yaml` and `README-historical.md` are historical copies.
  Use the root `compose.yaml` and root `readme.md` for current operation.

Keep raw benchmark outputs and model files on the configured data drive.
Synthetic corpora may be stored here. Avoid committing prompts containing private
code or credentials.
