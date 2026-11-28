"""Smoke test of the fine-tuning pipeline (design.md §5): dedup, LoRA training with PEFT for 2 epochs on the 16
records of synth-trial, export of each checkpoint to GGUF q8_0 and Ollama, checkpoint selection on 6 records of
synth-trial-cpu, evaluation on 5 golden records. Only checks that every step works; numbers are meaningless."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
JOB = "jobs/runs/2026-11-28_19_lora-smoke"
CODENAMES = ["lora-smoke"]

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
