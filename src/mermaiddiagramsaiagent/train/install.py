"""Install a fine-tuned LoRA model of this project into the local Ollama, the same build that was evaluated.

    uv run --group export install-model --adapter <Hugging Face repo id or local adapter folder> --name <ollama name>

Steps, as in `kaggle-finetune` (design.md §5): get the adapter (Hugging Face Hub or a folder); merge it into its
base model and convert the result to GGUF q8_0 with `train.export`; register the GGUF in Ollama with the chat
template of the base model's Ollama build and `prompts/system.txt` as its default system prompt (a plain
`ollama run` then answers with Mermaid; `evaluate` and the demo send the same prompt themselves). The base model is read from the adapter's `adapter_config.json`.
Needs `ollama` on PATH with the Ollama base model pulled, git, about 8 GB of disk for the base weights of the 4B
model (Hugging Face cache) and about 16 GB of RAM for the merge (CPU only).
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from mermaiddiagramsaiagent.eval.run import SYSTEM_PROMPT_PATH

LLAMA_CPP = "https://github.com/ggml-org/llama.cpp.git"
CACHE_DIR = Path.home() / ".cache" / "mermaiddiagramsaiagent"
# HF base weights → their Ollama build in E1: same chat template and quantization (design.md §5).
OLLAMA_BASES = {
    "Qwen/Qwen3-4B-Instruct-2507": "qwen3:4b-instruct-2507-q8_0",
    "Qwen/Qwen3-1.7B": "qwen3:1.7b-q8_0",
}
# Name prefixes for which `evaluate --no-think` / the demo turn thinking off (design.md §4.1).
HYBRID_PREFIXES = ("qwen3-1.7b", "qwen3:1.7b")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--adapter", required=True,
                        help="Hugging Face repo id (user/repo) or a local folder with adapter_config.json")
    parser.add_argument("--name", required=True, help="model name in Ollama, e.g. qwen3-4b-lora-2000")
    parser.add_argument("--revision", help="branch, tag or commit of the Hugging Face repo (default: main)")
    parser.add_argument("--ollama-base", help="Ollama base model for the chat template (default: from the base model)")
    parser.add_argument("--llama-cpp", type=Path, help="existing llama.cpp clone (default: cloned into the cache)")
    parser.add_argument("--work-dir", type=Path, default=None, help="folder for the GGUF (default: a temporary one)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    ollama = require_tool("ollama", "install Ollama: https://ollama.com")
    require_tool("git", "install git")
    adapter = resolve_adapter(args.adapter, args.revision)
    base = base_model(adapter)
    ollama_base = args.ollama_base or OLLAMA_BASES.get(base)
    if not ollama_base:
        raise SystemExit(f"unknown base model {base!r}; pass --ollama-base")
    check_name(args.name, ollama_base)
    template = base_modelfile(ollama, ollama_base)
    llama_cpp = args.llama_cpp or clone_llama_cpp(CACHE_DIR / "llama.cpp")
    print(f"adapter {adapter}\nbase {base} (Ollama {ollama_base})\nllama.cpp {git_commit(llama_cpp)}", flush=True)
    with tempfile.TemporaryDirectory(dir=args.work_dir) as tmp:
        work = Path(tmp)
        gguf = work / "model.gguf"
        run([sys.executable, "-m", "mermaiddiagramsaiagent.train.export", "--base", base, "--adapter", str(adapter),
             "--llama-cpp", str(llama_cpp), "--out", str(gguf), "--work-dir", str(work)])
        modelfile = work / "Modelfile"
        system = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
        modelfile.write_text(modelfile_text(gguf, template, system), encoding="utf-8")
        run([ollama, "create", args.name, "-f", str(modelfile)])  # Ollama keeps its own copy of the GGUF
    print(f"\nInstalled {args.name}. Try it: uv run demo, or uv run evaluate --model {args.name} ...", flush=True)


def require_tool(name: str, hint: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"{name} not found on PATH; {hint}")
    return path


def resolve_adapter(source: str, revision: str | None = None) -> Path:
    """A local adapter folder as it is, otherwise a Hugging Face repo downloaded into the HF cache."""
    local = Path(source).expanduser()
    if local.exists():
        if not (local / "adapter_config.json").is_file():
            raise SystemExit(f"{local} has no adapter_config.json")
        return local
    from huggingface_hub import snapshot_download

    return Path(snapshot_download(repo_id=source, revision=revision))


def base_model(adapter: Path) -> str:
    """The base weights the adapter was trained on, as PEFT recorded them."""
    config = json.loads((adapter / "adapter_config.json").read_text(encoding="utf-8"))
    base = config.get("base_model_name_or_path")
    if not base:
        raise SystemExit(f"{adapter / 'adapter_config.json'} does not name its base model")
    return base


def check_name(name: str, ollama_base: str) -> None:
    """A model on a hybrid base needs a name the demo recognizes, or it would answer with thinking on."""
    if ollama_base.startswith(HYBRID_PREFIXES) and not name.startswith(HYBRID_PREFIXES):
        raise SystemExit(f"name a model on {ollama_base} with a {HYBRID_PREFIXES[0]!r} prefix, e.g. "
                         f"{HYBRID_PREFIXES[0]}-lora-2000, so that thinking is turned off for it")


def base_modelfile(ollama: str, model: str) -> str:
    """The Modelfile of the Ollama base model (chat template, stop words, parameters) without its FROM line."""
    proc = subprocess.run([ollama, "show", model, "--modelfile"], capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise SystemExit(f"Ollama base model {model} not found; run: ollama pull {model}")
    return "\n".join(line for line in proc.stdout.splitlines() if not line.startswith("FROM "))


def modelfile_text(gguf: Path, template: str, system: str) -> str:
    """The project's system prompt as the model's default, so that a bare `ollama run` answers with Mermaid.

    A system message in the request replaces it (checked 2026-12-21), so `evaluate` and the demo are unchanged.
    """
    if '"""' in system:
        raise ValueError('the system prompt contains """, which ends a Modelfile string')
    if any(line.startswith("SYSTEM") for line in template.splitlines()):
        raise ValueError("the base Modelfile has a SYSTEM line already")
    return f'FROM {gguf}\n{template}\nSYSTEM """{system.strip()}"""\n'


def clone_llama_cpp(folder: Path) -> Path:
    """llama.cpp's converter is not on PyPI; it is cloned once and reused."""
    if not (folder / "convert_hf_to_gguf.py").is_file():
        folder.parent.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--depth", "1", LLAMA_CPP, str(folder)])
    return folder


def git_commit(folder: Path) -> str:
    proc = subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"], capture_output=True, text=True)
    return proc.stdout.strip() or "unknown"


def run(command: list[str]) -> None:
    print("$", " ".join(command), flush=True)
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
