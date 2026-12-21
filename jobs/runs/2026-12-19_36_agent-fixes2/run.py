"""E3: the fixes of the agent (design.md §6.1) on the golden set, with the drafts, controller and editor of job
34 (no new models). The same runs as job 35, which stayed queued and was deleted; the code is now in the branch."""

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
    command += ["--out", f"/kaggle/working/{codename}", "--", "--controller", CONTROLLER, *arguments]
    ok = subprocess.run(command, cwd=CLONE).returncode == 0
    print("finished", codename, "OK" if ok else "FAILED", flush=True)
    return ok


ALL = ["--agent", "model", "--no-check-step", "--code-fixes", "--edit-gate", "--compare", "steps"]
# every new code path on a few records first: an error stops the job before the long runs
assert evaluate("smoke", [*ALL, "--ids", "golden-flow-0008,golden-flow-0026,golden-seq-0031"]), "smoke test failed"
failed = [
    codename
    for codename, arguments in (
        ("code", ["--agent", "code"]),
        ("code-nocheck", ["--agent", "code", "--no-check-step"]),
        # against agent-model-nocheck of job 34: one change each, then all of them
        ("model-gate", ["--agent", "model", "--no-check-step", "--edit-gate"]),
        ("model-steps", ["--agent", "model", "--no-check-step", "--compare", "steps"]),
        ("model-all", ALL),
    )
    if not evaluate(codename, arguments)
]
print("failed runs:", failed or "none")
