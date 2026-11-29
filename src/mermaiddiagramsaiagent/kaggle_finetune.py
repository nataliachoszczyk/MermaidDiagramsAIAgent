"""Fine-tune and evaluate one experiment inside a Kaggle kernel (design.md §5, KAGGLE.md).

    uv run kaggle-finetune --config jobs/runs/<job>/<codename>.toml --system-python /usr/bin/python3 \
        --out /kaggle/working/<codename>

Steps: install `mmdc` and Ollama; deduplicate the synthetic data against the golden set (`prepare-train`); train
LoRA with PEFT (one checkpoint per epoch) with the system Python; for every checkpoint merge, convert to GGUF
q8_0, register it in Ollama with the chat template of the base model and evaluate it on `val`; evaluate the
checkpoint with the best val `node_f1` on the golden set, zero-shot, exactly like the base model in E1. The run
files, the training log and the best adapter go to `--out`.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

from mermaiddiagramsaiagent.kaggle_eval import gpu_names, install_mmdc, output, run, start_ollama

LLAMA_CPP = "https://github.com/ggml-org/llama.cpp.git"
WORK = Path("/tmp/finetune")
RESULTS_DIR = Path("results")
EMBEDDING_MODEL = "bge-m3:latest"
GOLDEN = "data/golden/golden.jsonl"
# For the system Python; torch comes with the Kaggle image and matches its GPU, so it is not installed here.
TRAIN_PACKAGES = ["transformers", "peft", "accelerate", "safetensors", "sentencepiece", "protobuf"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True, help="experiment config (TOML)")
    parser.add_argument("--system-python", required=True, help="Python with a CUDA torch (the one of the image)")
    parser.add_argument("--out", type=Path, required=True, help="output folder under /kaggle/working")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    started = time.perf_counter()
    config = tomllib.loads(args.config.read_text(encoding="utf-8"))
    codename = args.out.name
    gpu = gpu_names()
    print("GPU:", gpu or "none", flush=True)
    if not gpu:
        raise SystemExit("no GPU: check the phone verification of the account and `enable_gpu` in the metadata")
    args.out.mkdir(parents=True, exist_ok=True)
    work = WORK / codename
    work.mkdir(parents=True, exist_ok=True)

    install_mmdc()
    server = start_ollama()
    timings: dict[str, int] = {}
    try:
        for model in (config["ollama_base"], EMBEDDING_MODEL):
            run(["ollama", "pull", model])
        data_dir = work / "data"
        limit = ["--limit", str(config["train_limit"])] if config.get("train_limit") else []
        run(
            [sys.executable, "-m", "mermaiddiagramsaiagent.train.data", "--train", *config["train"]]
            + ["--val", *config["val"], "--out-dir", str(data_dir), *limit]
        )
        shutil.copy(data_dir / "dedup.json", args.out / "dedup.json")

        clock = time.perf_counter()
        setup_training(args.system_python, work)
        timings["setup_training_s"] = round(time.perf_counter() - clock)
        for model in (config["ollama_base"], EMBEDDING_MODEL):  # free the GPU memory Ollama holds (lora-smoke v2: OOM)
            subprocess.run(["ollama", "stop", model], check=False)
        clock = time.perf_counter()
        checkpoints_dir = work / "checkpoints"
        system_run(args.system_python, "mermaiddiagramsaiagent.train.peft_train", "--config", str(args.config),
                   "--data", str(data_dir / "train_chat.jsonl"), "--out", str(checkpoints_dir))
        timings["training_s"] = round(time.perf_counter() - clock)
        shutil.copy(checkpoints_dir / "training.json", args.out / "training.json")

        template = base_modelfile(config["ollama_base"])
        scores: dict[str, float] = {}
        previous_best = ""
        for epoch, checkpoint in enumerate(checkpoints(checkpoints_dir), start=1):
            clock = time.perf_counter()
            name = f"{config.get('model_prefix', 'qwen3-4b-lora')}-{codename}-e{epoch}:latest"
            register(args.system_python, config, checkpoint, name, template, work)
            val_args = ["--sample", str(config["val_sample"])] if config.get("val_sample") else []
            val_file = evaluate(name, data_dir / "val.jsonl", val_args + think_args(config))
            shutil.copy(val_file, args.out / val_file.name)
            score = summary(val_file)["node_f1"]
            if scores and score <= max(scores.values()):
                run(["ollama", "rm", name])  # keep only the best model: each takes 4 GB of disk
            elif scores:
                run(["ollama", "rm", previous_best])
            if not scores or score > max(scores.values()):
                previous_best = name
            scores[str(checkpoint)] = score
            timings[f"epoch{epoch}_export_and_val_s"] = round(time.perf_counter() - clock)
            print(f"epoch {epoch}: val node_f1 {score:.3f}", flush=True)

        best = Path(max(scores, key=scores.get))  # the first of equal scores, as kept in Ollama above
        best_epoch = checkpoints(checkpoints_dir).index(best) + 1
        best_name = previous_best
        clock = time.perf_counter()
        golden_args = ["--sample", str(config["golden_sample"])] if config.get("golden_sample") else []
        golden_file = evaluate(best_name, Path(GOLDEN), golden_args + think_args(config))
        timings["golden_eval_s"] = round(time.perf_counter() - clock)
        shutil.copy(golden_file, args.out / golden_file.name)
        shutil.copytree(best, args.out / "adapter", ignore=shutil.ignore_patterns("optimizer.pt", "*.pth"))
        environment = {
            "gpu": gpu,
            "ollama": output(["ollama", "--version"]),
            "torch": output([args.system_python, "-c", "import torch, transformers, peft; print(torch.__version__, transformers.__version__, peft.__version__)"]),
            "val_node_f1_per_epoch": {f"e{i}": scores[str(c)] for i, c in enumerate(checkpoints(checkpoints_dir), start=1)},
            "best_epoch": best_epoch,
            "timings": timings,
            "total_seconds": round(time.perf_counter() - started),
        }
        (args.out / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
        print(json.dumps(environment, indent=2), flush=True)
    finally:
        server.terminate()


def setup_training(python: str, work: Path) -> None:
    run([python, "-m", "pip", "install", "-q", "-U", *TRAIN_PACKAGES])
    llama_cpp = work / "llama.cpp"
    if not llama_cpp.exists():
        run(["git", "clone", "--depth", "1", LLAMA_CPP, str(llama_cpp)])
    run([python, "-m", "pip", "install", "-q", str(llama_cpp / "gguf-py")])


def system_run(python: str, module: str, *arguments: str) -> None:
    """Run a module of this package with the system Python (the clone's `src` on its path)."""
    env = {**os.environ, "PYTHONPATH": str(Path("src").resolve()), "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
    print("$", python, "-m", module, *arguments, flush=True)
    subprocess.run([python, "-m", module, *arguments], check=True, env=env)


def checkpoints(folder: Path) -> list[Path]:
    """Checkpoint folders in training order (`checkpoint-<step>`)."""
    found = [path for path in folder.glob("checkpoint-*") if path.is_dir()]
    return sorted(found, key=lambda path: int(path.name.split("-")[1]))


def base_modelfile(model: str) -> str:
    """The Modelfile of the base model in Ollama (chat template, stop words, parameters) without its FROM line."""
    modelfile = output(["ollama", "show", model, "--modelfile"])
    return "\n".join(line for line in modelfile.splitlines() if not line.startswith("FROM "))


def register(python: str, config: dict[str, Any], checkpoint: Path, name: str, template: str, work: Path) -> None:
    gguf = work / f"{checkpoint.name}.gguf"
    system_run(python, "mermaiddiagramsaiagent.train.export", "--base", config["base_model"], "--adapter",
               str(checkpoint), "--llama-cpp", str(work / "llama.cpp"), "--out", str(gguf), "--work-dir", str(work))
    modelfile = work / f"{checkpoint.name}.Modelfile"
    modelfile.write_text(f"FROM {gguf}\n{template}\n", encoding="utf-8")
    run(["ollama", "create", name, "-f", str(modelfile)])
    gguf.unlink()  # Ollama keeps its own copy


def evaluate(model: str, data: Path, extra: list[str]) -> Path:
    """Run `evaluate` as for the base model in E1 (zero-shot, embedding matching) and return its run file."""
    before = set(RESULTS_DIR.glob("*.json"))
    run([sys.executable, "-m", "mermaiddiagramsaiagent.eval.run", "--model", model, "--data", str(data)]
        + ["--embedding-model", EMBEDDING_MODEL, *extra])
    new = sorted(set(RESULTS_DIR.glob("*.json")) - before)
    if len(new) != 1:
        raise RuntimeError(f"expected one new run file, found {len(new)}")
    return new[0]


def think_args(config: dict[str, Any]) -> list[str]:
    """`--no-think` for a hybrid base model (`no_think = true`), as its E1 baseline was evaluated."""
    return ["--no-think"] if config.get("no_think") else []


def summary(run_file: Path) -> dict[str, Any]:
    return json.loads(run_file.read_text(encoding="utf-8"))["summary"]["overall"]


if __name__ == "__main__":
    main()
