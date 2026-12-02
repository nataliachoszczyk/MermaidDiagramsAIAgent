"""CPU session while synth-trial2 waits for a GPU: the same code and model, 10 planned records (the first 10 of
synth-trial2, same seed), 2 at the same time. To see whether the repairs and checks keep more records. Not
training data."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
OUT = "/kaggle/working/synth-trial-cpu/trial_cpu.jsonl"

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
# The project needs a newer Python than the Kaggle image has; uv installs it together with the locked packages.
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
# A failed kernel loses all its output, so the exit code is only printed.
proc = subprocess.run(
    ["uv", "run", "--no-dev", "kaggle-synth", "--model", MODEL, "--out", OUT, "--allow-cpu", "--parallel", "2"]
    + ["--", "--count", "10"],
    cwd=CLONE,
)
print("kaggle-synth exit code:", proc.returncode)
