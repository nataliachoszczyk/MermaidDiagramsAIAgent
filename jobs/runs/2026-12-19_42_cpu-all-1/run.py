"""E3 on CPU: variant model-all of agent-fixes2, half 1 of golden (every second record). Drafts, controller and editor of job 34."""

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


IDS = 'golden-flow-0001,golden-flow-0003,golden-flow-0005,golden-flow-0007,golden-flow-0009,golden-flow-0011,golden-flow-0013,golden-flow-0015,golden-flow-0017,golden-flow-0019,golden-flow-0021,golden-flow-0023,golden-flow-0025,golden-flow-0027,golden-flow-0029,golden-flow-0031,golden-flow-0033,golden-flow-0035,golden-flow-0037,golden-flow-0039,golden-flow-0041,golden-flow-0043,golden-flow-0045,golden-flow-0047,golden-flow-0049,golden-flow-0051,golden-flow-0053,golden-flow-0055,golden-flow-0057,golden-flow-0059,golden-flow-0061,golden-flow-0063,golden-flow-0065,golden-flow-0067,golden-flow-0069,golden-flow-0071,golden-flow-0073,golden-flow-0075,golden-flow-0077,golden-flow-0079,golden-flow-0081,golden-flow-0083,golden-seq-0001,golden-seq-0003,golden-seq-0005,golden-seq-0007,golden-seq-0009,golden-seq-0011,golden-seq-0013,golden-seq-0015,golden-seq-0017,golden-seq-0019,golden-seq-0021,golden-seq-0023,golden-seq-0025,golden-seq-0027,golden-seq-0029,golden-flow-0085,golden-flow-0087,golden-flow-0089,golden-flow-0091,golden-seq-0032,golden-seq-0034,golden-none-0002,golden-none-0004'
assert evaluate("smoke", [*['--agent', 'model', '--no-check-step', '--code-fixes', '--edit-gate', '--compare', 'steps'], "--ids", "golden-flow-0008,golden-flow-0026,golden-seq-0031"]), "smoke test failed"
failed = []
if not evaluate('model-all-1', [*['--agent', 'model', '--no-check-step', '--code-fixes', '--edit-gate', '--compare', 'steps'], "--ids", IDS]):
    failed.append('model-all-1')
print("failed runs:", failed or "none")
