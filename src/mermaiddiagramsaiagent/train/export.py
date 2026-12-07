"""Merge a LoRA checkpoint into the base model and convert it to GGUF for Ollama (design.md §5).

    python -m mermaiddiagramsaiagent.train.export --base Qwen/Qwen3-4B-Instruct-2507 --adapter <checkpoint> \
        --llama-cpp <llama.cpp clone> --out model.gguf

Like `peft_train`, it runs with the Python of the GPU machine. The GGUF is written as q8_0, the quantization of
the base model in Ollama (`qwen3:4b-instruct-2507-q8_0`), so that the fine-tuned and the base model differ only
in the weights.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OUTTYPE = "q8_0"


def main() -> None:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--llama-cpp", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=Path(tempfile.gettempdir()))
    args = parser.parse_args()

    merged_dir = args.work_dir / f"merged-{args.adapter.name}"
    model = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.float16, device_map={"": "cpu"})
    model = PeftModel.from_pretrained(model, args.adapter).merge_and_unload()
    model.save_pretrained(merged_dir, safe_serialization=True)
    AutoTokenizer.from_pretrained(args.base).save_pretrained(merged_dir)
    del model
    try:
        subprocess.run(
            [sys.executable, str(args.llama_cpp / "convert_hf_to_gguf.py"), str(merged_dir)]
            + ["--outfile", str(args.out), "--outtype", OUTTYPE],
            check=True,
        )
    finally:
        shutil.rmtree(merged_dir, ignore_errors=True)  # 8 GB per checkpoint
    print(f"GGUF written to {args.out}", flush=True)


if __name__ == "__main__":
    main()
