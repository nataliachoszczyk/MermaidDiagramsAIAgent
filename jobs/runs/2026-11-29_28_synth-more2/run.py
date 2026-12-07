"""More E2 training records for the 2000 run (design.md §3): records 1951-3350 of the train plan (seed 0), so that
about 2000 remain after the round trip and the dedup (train has 1175; synth-more kept 66 % of its planned records).
Same code as synth-more. Its output (records 1-1950, kept and rejected) is copied into the output file first, so
`synthesize` skips them and generates only the new indices. The new records then get the round trip in the same
session; `filter-synth` runs locally afterwards."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = "https://github.com/nataliachoszczyk/MermaidDiagramsAIAgent.git"
BRANCH = "e2-finetuning"
CLONE = "/tmp/repo"
MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
PREVIOUS = Path(CLONE) / "jobs/runs/2026-11-29_24_synth-more/output/synth-train"
OUT = Path("/kaggle/working/synth-train")
COUNT = 3350  # planned records in total; 1-1950 are in synth-full and synth-more
FIRST_NEW = 1951

subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH, REPO, CLONE], check=True)
print("commit", subprocess.run(["git", "-C", CLONE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "sync", "--no-dev"], cwd=CLONE, check=True)
OUT.mkdir(parents=True, exist_ok=True)
for name in ("train.jsonl", "train_rejected.jsonl"):
    shutil.copy(PREVIOUS / name, OUT / name)
proc = subprocess.run(
    ["uv", "run", "--no-dev", "kaggle-synth", "--model", MODEL, "--out", str(OUT / "train.jsonl")]
    + ["--", "--split", "train", "--seed", "0", "--count", str(COUNT), "--max-minutes", "420"],
    cwd=CLONE,
)
print("synthesize exit code", proc.returncode, flush=True)
# A failed kernel loses all its output, so nothing below raises.
new = [line for line in (OUT / "train.jsonl").read_text(encoding="utf-8").splitlines()
       if line.strip() and int(json.loads(line)["id"][-5:]) >= FIRST_NEW]
new_path = OUT / "train_new.jsonl"
new_path.write_text("".join(line + "\n" for line in new), encoding="utf-8")
print(len(new), "new records in", new_path, flush=True)
if new:
    proc = subprocess.run(
        ["uv", "run", "--no-dev", "kaggle-verify", "--model", MODEL, "--data", str(new_path)]
        + ["--out", "/kaggle/working/synth-verify"],
        cwd=CLONE,
    )
    print("verify exit code", proc.returncode, flush=True)
