"""Noise check (KAGGLE.md §8): lora-500 of the job lora-size again with training seed 1 (LoRA init, data order,
dropout); the same 500 records of the 880 of synth-full. The difference to lora-500 shows the random spread."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
JOB = "jobs/runs/2026-11-29_25_lora-500-seed1"
CODENAMES = ["lora-500-seed1"]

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
