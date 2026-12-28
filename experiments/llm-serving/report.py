"""Render aggregate benchmark results only. Never copies prompts or responses."""
import argparse
import csv
import json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("directory", type=Path)
p.add_argument("names", nargs="+")
a = p.parse_args()
print("| Run | Wall s | Mean s | Min s | Max s | Tokens | Length stops | Errors | Peak GPU MiB |")
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
results = []
for name in a.names:
    data = json.loads((a.directory / f"{name}.json").read_text(encoding="utf-8-sig"))
    peak = "—"
    gpu = a.directory / f"{name}-gpu.csv"
    if gpu.exists():
        with gpu.open(encoding="utf-8-sig", newline="") as f:
            values = [int(row[1].strip()) for row in list(csv.reader(f))[1:] if len(row) >= 2]
        if values:
            peak = max(values)
    m = data["overall"]
    print(f"| {name} | {data['wall_s']} | {m['mean_s']} | {m['min_s']} | {m['max_s']} | "
          f"{m['completion_tokens']} | {m['length_stops']} | {m['errors']} | {peak} |")
    results.append((name, data))
for name, data in results:
    print(f"\n### {name}\n")
    print("| Task | Count | Mean s | Min s | Max s | Errors |")
    print("|---|---:|---:|---:|---:|---:|")
    for task, m in data["by_task"].items():
        print(f"| {task} | {m['requests']} | {m['mean_s']} | {m['min_s']} | {m['max_s']} | {m['errors']} |")
