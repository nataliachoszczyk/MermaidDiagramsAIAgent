"""Round trip of the E2 data of synth-full (design.md §3 step 7): Qwen3 30B-A3B draws every diagram from its
description, `evaluate` scores it, 4 shards at the same time. Input: the output of the kernel synth-full.
`filter-synth` is run locally on the run files afterwards."""

import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"

data = [next(Path("/kaggle/input").rglob(name)) for name in ("val.jsonl", "train.jsonl")]
print("data", data, flush=True)
subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
proc = subprocess.run(
    ["uv", "run", "--no-dev", "kaggle-verify", "--model", MODEL, "--data", *map(str, data)]
    + ["--out", "/kaggle/working/synth-verify-full"],
    cwd=CLONE,
)
print("kaggle-verify exit code:", proc.returncode)
