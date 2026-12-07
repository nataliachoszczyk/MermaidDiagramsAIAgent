"""CPU session: round-trip check of the 34 records of synth-trial2 (design.md §3 step 7). Qwen3 30B-A3B draws a
diagram from each description, `evaluate` scores it against the reference; `filter-synth` is run locally
afterwards. To see whether the check catches the descriptions read as wrong (seq-00009: sender and receiver
swapped) and how many records it drops, before it is used on the full data."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
DATA = "jobs/runs/2026-11-28_16_synth-trial2/output/synth-trial2/trial2.jsonl"

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
proc = subprocess.run(
    ["uv", "run", "--no-dev", "kaggle-verify", "--model", MODEL, "--data", DATA, "--out", "/kaggle/working/synth-verify-trial"]
    + ["--allow-cpu", "--shards", "2"],
    cwd=CLONE,
)
print("kaggle-verify exit code:", proc.returncode)
