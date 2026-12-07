"""E2 data size for Qwen3-1.7B (thinking off, as its E1 baseline): the settings of the 4B runs with 500 and then 1000
of the training records of train.jsonl, the same subsets as lora-n500 and lora-n1000. A failed run is reported and the
next one still starts."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
JOB = "jobs/runs/2026-11-29_31_lora-q17-sizes"
CODENAMES = ["lora-q17-n500", "lora-q17-n1000"]

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
print("system python", sys.version, flush=True)
# The project needs a newer Python than the Kaggle image has; uv installs it together with the locked packages.
# Training itself runs with this (system) Python, whose torch matches the GPU.
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
failed = []
for codename in CODENAMES:
    proc = subprocess.run(
        ["uv", "run", "--no-dev", "kaggle-finetune", "--config", f"{JOB}/{codename}.toml"]
        + ["--system-python", sys.executable, "--out", f"/kaggle/working/{codename}"],
        cwd=CLONE,
    )
    if proc.returncode != 0:
        failed.append(codename)
print("failed runs:", failed or "none")
