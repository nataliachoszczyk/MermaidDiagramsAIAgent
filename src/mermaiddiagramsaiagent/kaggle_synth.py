"""Run `synthesize` inside a Kaggle kernel: install `mmdc` and Ollama, pull the models, generate into `--out`.

    uv run kaggle-synth --model qwen3:30b-a3b-instruct-2507-q4_K_M --out /kaggle/working/x/trial.jsonl -- --count 30

Arguments after `--` go to `synthesize` unchanged. The records are written to `--out` after every record, so the
output folder keeps what was generated even when the session ends early. Written for the Kaggle image, like
`kaggle-eval`.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from mermaiddiagramsaiagent.kaggle_eval import DEFAULT_EMBEDDING_MODEL, gpu_names, install_mmdc, output, run, start_ollama

PARALLEL = 4
PARALLEL_CONTEXT = 8192  # a diagram, its description and three repairs fit; 4 x 8192 = the 32k of the trial


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="Ollama generator model")
    parser.add_argument("--out", type=Path, required=True, help="output JSONL, under /kaggle/working")
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--parallel", type=int, default=PARALLEL, help="records generated at the same time")
    parser.add_argument("--allow-cpu", action="store_true", help="do not stop when the session has no GPU")
    parser.add_argument("synthesize_args", nargs="*", help="after `--`: extra arguments for `synthesize`")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    started = time.perf_counter()
    gpu = gpu_names()
    print("GPU:", gpu or "none", flush=True)
    if not gpu and not args.allow_cpu:
        raise SystemExit("no GPU: check the phone verification of the account and `enable_gpu` in the metadata")

    install_mmdc()
    # Several records at the same time (`synthesize --workers`); each request gets PARALLEL_CONTEXT tokens.
    os.environ["OLLAMA_NUM_PARALLEL"] = str(args.parallel)
    os.environ["OLLAMA_CONTEXT_LENGTH"] = str(PARALLEL_CONTEXT)
    server = start_ollama()
    try:
        for model in (args.model, args.embedding_model):
            run(["ollama", "pull", model])
        args.out.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [sys.executable, "-m", "mermaiddiagramsaiagent.synth.generate", "--model", args.model]
            + ["--out", str(args.out), "--embedding-model", args.embedding_model, "--workers", str(args.parallel)]
            + args.synthesize_args
        )
        loaded = output(["ollama", "ps"])
        print(loaded, flush=True)  # the PROCESSOR column shows whether the model ran on the GPU
        environment = {
            "gpu": gpu,
            "ollama_ps": loaded,
            "ollama": output(["ollama", "--version"]),
            "synthesize_exit_code": proc.returncode,
            "total_seconds": round(time.perf_counter() - started),
        }
        (args.out.parent / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
