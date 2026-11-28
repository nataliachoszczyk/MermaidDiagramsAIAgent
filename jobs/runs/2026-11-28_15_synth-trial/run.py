"""Trial of the synthesis pipeline (design.md §3): Qwen3 30B-A3B Instruct generates 30 training records on the
GPU, to read them and to measure the time per record before larger runs. Not training data yet."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
OUT = "/kaggle/working/synth-trial/trial.jsonl"

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
# The project needs a newer Python than the Kaggle image has; uv installs it together with the locked packages.
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
# A failed kernel loses all its output, so the exit code is only printed.
proc = subprocess.run(
    ["uv", "run", "--no-dev", "kaggle-synth", "--model", MODEL, "--out", OUT, "--", "--count", "30"],
    cwd=CLONE,
)
print("kaggle-synth exit code:", proc.returncode)
