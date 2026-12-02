"""Round-trip evaluation of synthetic data inside a Kaggle kernel (design.md §3 step 7).

    uv run kaggle-verify --model qwen3:30b-a3b-instruct-2507-q4_K_M --data <jsonl> [<jsonl> ...] --out /kaggle/working/x

Installs `mmdc` and Ollama, splits every data file into shards and runs one `evaluate` per shard at the same time
(the model answers several requests in parallel), then copies the run files to `--out`. Filtering is done
afterwards with `filter-synth`, so that its thresholds can be changed without a new run.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from mermaiddiagramsaiagent.data.jsonl import read_jsonl, write_jsonl
from mermaiddiagramsaiagent.kaggle_eval import DEFAULT_EMBEDDING_MODEL, gpu_names, install_mmdc, run, start_ollama

RESULTS_DIR = Path("results")
SHARDS = 4
CONTEXT = 4096  # system prompt, description and a diagram of up to 1024 tokens


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shards", type=int, default=SHARDS)
    parser.add_argument("--allow-cpu", action="store_true", help="do not stop when the session has no GPU")
    args = parser.parse_args()
    started = time.perf_counter()
    if not gpu_names() and not args.allow_cpu:
        raise SystemExit("no GPU: check the phone verification of the account and `enable_gpu` in the metadata")
    install_mmdc()
    os.environ["OLLAMA_NUM_PARALLEL"] = str(args.shards)
    os.environ["OLLAMA_CONTEXT_LENGTH"] = str(CONTEXT)
    server = start_ollama()
    try:
        for model in (args.model, DEFAULT_EMBEDDING_MODEL):
            run(["ollama", "pull", model])
        shard_dir = Path("/tmp/verify-shards")
        before = set(RESULTS_DIR.glob("*.json"))
        processes = []
        for data in args.data:
            for index, shard in enumerate(split(read_jsonl(data), args.shards), start=1):
                path = shard_dir / f"{data.stem}_shard{index}.jsonl"
                write_jsonl(path, shard)
                command = [sys.executable, "-m", "mermaiddiagramsaiagent.eval.run", "--model", args.model,
                           "--data", str(path), "--embedding-model", DEFAULT_EMBEDDING_MODEL]
                processes.append(subprocess.Popen(command))
            for process in processes:  # one data file at a time: its shards run together
                process.wait()
            processes = []
        args.out.mkdir(parents=True, exist_ok=True)
        for path in sorted(set(RESULTS_DIR.glob("*.json")) - before):
            shutil.copy(path, args.out / path.name)
        print(f"total {time.perf_counter() - started:.0f} s", flush=True)
    finally:
        server.terminate()


def split(records: list, shards: int) -> list[list]:
    """Records i, i + shards, i + 2 shards, ...: every shard gets a mix of the diagram types."""
    return [records[i::shards] for i in range(shards) if records[i::shards]]


if __name__ == "__main__":
    main()
