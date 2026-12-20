"""E3 on CPU: --agent code with and without the check-step rule, whole golden set. Drafts, controller and editor of job 34."""

import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "feat/e3"
CLONE = "/tmp/repo"
MODEL = "qwen3-4b-lora-lora-2000-e3:latest"  # only its saved answers are used
CONTROLLER = "qwen3:4b-instruct-2507-q8_0"
DRAFTS = "jobs/runs/2026-11-29_29_lora-2000/output/lora-2000/2026-11-29_2357_qwen3-4b-lora-lora-2000-e3-latest_zero-shot_golden_embedding.json"


subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync"], cwd=CLONE, check=True)
subprocess.run(["uv", "run", "pytest", "-q", "tests/agent"], cwd=CLONE, check=True)


def evaluate(codename: str, arguments: list[str]) -> bool:
    command = ["uv", "run", "kaggle-eval", "--model", MODEL, "--replay", DRAFTS, "--data", "data/golden/golden.jsonl"]
    command += ["--out", f"/kaggle/working/{codename}", "--allow-cpu", "--", "--controller", CONTROLLER, *arguments]
    ok = subprocess.run(command, cwd=CLONE).returncode == 0
    print("finished", codename, "OK" if ok else "FAILED", flush=True)
    return ok


failed = []
if not evaluate('code', [*['--agent', 'code']]):
    failed.append('code')
if not evaluate('code-nocheck', [*['--agent', 'code', '--no-check-step']]):
    failed.append('code-nocheck')
print("failed runs:", failed or "none")
