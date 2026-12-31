# ML Environment

Docker Compose infrastructure for GPU-enabled notebooks, local LLM inference,
an OpenAI-compatible logging gateway, MySQL and MongoDB.

## Layout

- compose.yaml defines the services.
- docker/ contains the ML and gateway images.
- config/ contains optional Compose overrides.
- scripts/startup/ contains Windows sign-in and WSL startup scripts.
- experiments/ contains model-serving benchmarks and historical experiments.
- logs/ and archive/ are local-only and excluded from Git.

## Setup

Use Linux or WSL with Docker Compose and NVIDIA GPU support for the GPU services.

1. Copy .env.example to .env and edit the host paths, ports and credentials.
   Generate unique secrets. The example values are placeholders.
2. Create the host directories referenced by the bind mounts. Place a compatible
   GGUF model under the host Models directory and set LLM_MODEL_PATH to its
   path inside the container.
3. Validate and start the services.

    docker compose config --quiet
    docker compose up -d llm-server llm-gateway core-ml mysql
    docker compose ps

MongoDB can be started separately with docker compose up -d mongo.
The shared inference alias is local-model. Change LLM_MODEL_PATH and
model-specific context, batch and GPU settings when switching models, then run
docker compose up -d --no-deps llm-server. Clients using the shared alias
can continue using the gateway.

## Access

- Gateway dashboard: http://127.0.0.1:8000/dashboard/
- Gateway API: http://127.0.0.1:8000/v1
- Direct inference API: http://127.0.0.1:18001/v1
- JupyterLab: http://127.0.0.1:8888
- MySQL: 127.0.0.1:3306

Ports can be changed in .env where configured. The gateway accepts an optional
top-level identifier in JSON and removes it before forwarding. The dashboard
retains up to 2,000 requests in SQLite in the mounted log directory. Live Logs
reconstructs the latest 100 requests from that history. Prompts and responses
can be sensitive. Set LLM_LOG_PROMPTS=false or LLM_LOG_RESPONSES=false to
disable chat content logging. Restrict access to the gateway and its data;
it does not provide authentication.

The dashboard's token throughput cards show gateway-wide tokens per second
over a rolling five-second window. Input is sampled from llama.cpp's /slots
endpoint while gateway chats are active, excluding cached tokens. Concurrent
direct server requests can contribute to this sampled input rate. Short
prefills may be missed between samples. Total output includes reasoning and actual output,
including tool calls. Streaming deltas are estimated until final usage
arrives. Reasoning counts may use the model tokenizer when the server does
not report them. Non-streaming rates are estimated from server timings.
The live window resets when the gateway restarts.

## Optional Windows sign-in startup

The startup scripts expect WSL, Docker Desktop, and sibling Gambit and Money
Tracker projects under ~/projects. Set ML_ENV_PROJECTS_ROOT in the WSL
environment if the projects live elsewhere. Money Tracker needs its own venv.
Run scripts/startup/install-startup-task.ps1 from PowerShell through the WSL
repository share to register the sign-in task. It starts missing containers
without recreating running ones. Re-run the installer after changing the
Windows launcher, which is copied to a local Windows directory for sign-in.
Windows bootstrap output goes to
%LOCALAPPDATA%\ML-Environment\startup-windows.log. Linux startup and tracker
output go to logs/startup.log and logs/tracker.log.

## Persistence

MySQL and MongoDB use named Docker volumes. Models and ML data use host bind
mounts. Back up databases and local application data separately from Git.
Avoid deleting volumes when stopping services that hold important data.
