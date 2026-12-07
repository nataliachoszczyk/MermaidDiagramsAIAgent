"""Synthetic training and validation data for E2 (design.md §3): Qwen3 30B-A3B Instruct on the GPU. First val
(200 planned records, seed 1, at most 90 min), then train (1500 planned records, seed 0, at most 540 min), so that
the session stays below the 12 h limit of Kaggle (a session stopped by Kaggle loses its whole output). Records
are written after every record. Deduplication against the golden set comes afterwards."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
RUNS = [
    ("synth-val", "val.jsonl", ["--split", "val", "--seed", "1", "--count", "200", "--max-minutes", "90"]),
    ("synth-train", "train.jsonl", ["--split", "train", "--seed", "0", "--count", "1500", "--max-minutes", "540"]),
]

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
# The project needs a newer Python than the Kaggle image has; uv installs it together with the locked packages.
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
# A failed kernel loses all its output, so a failed run is only reported and the next one still starts.
failed = []
for codename, name, synthesize_args in RUNS:
    proc = subprocess.run(
        ["uv", "run", "--no-dev", "kaggle-synth", "--model", MODEL, "--out", f"/kaggle/working/{codename}/{name}"]
        + ["--", *synthesize_args],
        cwd=CLONE,
    )
    if proc.returncode != 0:
        failed.append(codename)
print("failed runs:", failed or "none")
