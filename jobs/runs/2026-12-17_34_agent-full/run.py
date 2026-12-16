"""E3: the agent on all 130 golden records with the drafts of the E2 run of 4B LoRA 2000: `fixed` and `model`,
each with and without the lint rule about "Sprawdź" steps (design.md §6.1)."""

import subprocess
import sys

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "feat/e3"
CLONE = "/tmp/repo"
MODEL = "qwen3-4b-lora-lora-2000-e3:latest"  # only its saved answers are used
CONTROLLER = "qwen3:4b-instruct-2507-q8_0"
DRAFTS = "jobs/runs/2026-11-29_29_lora-2000/output/lora-2000/2026-11-29_2357_qwen3-4b-lora-lora-2000-e3-latest_zero-shot_golden_embedding.json"

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
failed = []
for codename, mode, extra in (
    ("agent-fixed", "fixed", []),
    ("agent-model", "model", []),
    ("agent-fixed-nocheck", "fixed", ["--no-check-step"]),
    ("agent-model-nocheck", "model", ["--no-check-step"]),
):
    proc = subprocess.run(
        ["uv", "run", "--no-dev", "kaggle-eval", "--model", MODEL, "--replay", DRAFTS]
        + ["--data", "data/golden/golden.jsonl", "--out", f"/kaggle/working/{codename}"]
        + ["--", "--agent", mode, "--controller", CONTROLLER, *extra],
        cwd=CLONE,
    )
    if proc.returncode != 0:
        failed.append(codename)
    print("finished", codename, flush=True)
print("failed runs:", failed or "none")
