"""E3 on CPU: variant model-steps of agent-fixes2, half 2 of golden (every second record). Drafts, controller and editor of job 34."""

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


IDS = 'golden-flow-0002,golden-flow-0004,golden-flow-0006,golden-flow-0008,golden-flow-0010,golden-flow-0012,golden-flow-0014,golden-flow-0016,golden-flow-0018,golden-flow-0020,golden-flow-0022,golden-flow-0024,golden-flow-0026,golden-flow-0028,golden-flow-0030,golden-flow-0032,golden-flow-0034,golden-flow-0036,golden-flow-0038,golden-flow-0040,golden-flow-0042,golden-flow-0044,golden-flow-0046,golden-flow-0048,golden-flow-0050,golden-flow-0052,golden-flow-0054,golden-flow-0056,golden-flow-0058,golden-flow-0060,golden-flow-0062,golden-flow-0064,golden-flow-0066,golden-flow-0068,golden-flow-0070,golden-flow-0072,golden-flow-0074,golden-flow-0076,golden-flow-0078,golden-flow-0080,golden-flow-0082,golden-flow-0084,golden-seq-0002,golden-seq-0004,golden-seq-0006,golden-seq-0008,golden-seq-0010,golden-seq-0012,golden-seq-0014,golden-seq-0016,golden-seq-0018,golden-seq-0020,golden-seq-0022,golden-seq-0024,golden-seq-0026,golden-seq-0028,golden-seq-0030,golden-flow-0086,golden-flow-0088,golden-flow-0090,golden-seq-0031,golden-seq-0033,golden-none-0001,golden-none-0003,golden-none-0005'
assert evaluate("smoke", [*['--agent', 'model', '--no-check-step', '--compare', 'steps'], "--ids", "golden-flow-0008,golden-flow-0026,golden-seq-0031"]), "smoke test failed"
failed = []
if not evaluate('model-steps-2', [*['--agent', 'model', '--no-check-step', '--compare', 'steps'], "--ids", IDS]):
    failed.append('model-steps-2')
print("failed runs:", failed or "none")
