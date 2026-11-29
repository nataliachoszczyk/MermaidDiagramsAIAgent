"""LoRA training with PEFT on an NVIDIA GPU (design.md §5); one checkpoint (adapter) per epoch.

    python -m mermaiddiagramsaiagent.train.peft_train --config <experiment>.toml --data train_chat.jsonl --out <dir>

Runs with the Python of the GPU machine (on Kaggle the system Python, whose torch matches the GPU), not in the
project environment: torch, transformers and peft are not project dependencies, so that the rest of the project
installs without them. Loss on the assistant tokens only. T4 GPUs have no bfloat16, so the base model is loaded
in float16 and the LoRA weights are trained in float32 with mixed precision. With several GPUs (Kaggle T4 x2) the
layers are split between them: on one T4 the 4B model ran out of memory at the first step (lora-smoke version 2).
"""

import argparse
import json
import math
import tomllib
from pathlib import Path
from typing import Any

from mermaiddiagramsaiagent.data.jsonl import read_jsonl

TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]  # attention + MLP
IGNORE = -100


def load_config(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def encode(
    tokenizer: Any, messages: list[dict[str, str]], max_length: int, no_think: bool = False
) -> dict[str, list[int]] | None:
    """Token ids and labels with the prompt masked; None if the example is longer than `max_length`.

    `no_think` is for hybrid models (Qwen3-1.7B): the template then puts an empty thinking block after the prompt,
    as Ollama does when the model is evaluated with thinking off (`evaluate --no-think`)."""
    template = {"enable_thinking": False} if no_think else {}
    prompt = token_ids(
        tokenizer.apply_chat_template(messages[:-1], add_generation_prompt=True, tokenize=True, **template)
    )
    full = token_ids(tokenizer.apply_chat_template(messages, tokenize=True, **template))
    if full[: len(prompt)] != prompt:
        raise ValueError("the chat template does not extend the prompt with the answer; loss masking would be wrong")
    if len(full) > max_length:
        return None
    return {"input_ids": full, "labels": [IGNORE] * len(prompt) + full[len(prompt) :]}


def token_ids(encoded: Any) -> list[int]:
    """`apply_chat_template` returns a list of ids in older transformers and a dict-like encoding in newer ones."""
    return list(encoded["input_ids"] if hasattr(encoded, "keys") else encoded)


def warmup_steps(examples: int, batch_size: int, grad_accum: int, epochs: int, ratio: float) -> int:
    """Warmup as a number of optimizer steps: newer transformers have no `warmup_ratio` (lora-smoke)."""
    total = math.ceil(examples / (batch_size * grad_accum)) * epochs
    return max(1, round(total * ratio))


def device_map(gpus: int) -> str | dict[str, int]:
    return "auto" if gpus > 1 else {"": 0}


def max_memory(gpus: int) -> dict[int | str, str] | None:
    """Split the layers evenly over several GPUs, leaving room on each for activations and the logits."""
    return {**{gpu: "5GiB" for gpu in range(gpus)}, "cpu": "0GiB"} if gpus > 1 else None


def memory(torch: Any) -> dict[str, float]:
    """GiB allocated and peak per GPU."""
    return {f"cuda:{i}": [round(torch.cuda.memory_allocated(i) / 2**30, 2), round(torch.cuda.max_memory_allocated(i) / 2**30, 2)]
            for i in range(torch.cuda.device_count())}


def main() -> None:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True, help="train_chat.jsonl of prepare-train")
    parser.add_argument("--out", type=Path, required=True, help="folder for the checkpoints")
    args = parser.parse_args()
    config = load_config(args.config)
    lora, training = config["lora"], config["training"]

    tokenizer = AutoTokenizer.from_pretrained(config["base_model"])
    no_think = config.get("no_think", False)
    examples = [encode(tokenizer, row["messages"], training["max_length"], no_think) for row in read_jsonl(args.data)]
    too_long = sum(example is None for example in examples)
    dataset = [example for example in examples if example is not None]
    print(f"{len(dataset)} training examples, {too_long} longer than {training['max_length']} tokens left out", flush=True)

    model = AutoModelForCausalLM.from_pretrained(
        config["base_model"], dtype=torch.float16, device_map=device_map(torch.cuda.device_count()),
        max_memory=max_memory(torch.cuda.device_count()),
    )
    print("devices:", sorted(set(getattr(model, "hf_device_map", {"": 0}).values()), key=str), "| memory after load:",
          memory(torch), flush=True)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            r=lora["r"], lora_alpha=lora["alpha"], lora_dropout=lora["dropout"],
            target_modules=TARGET_MODULES, task_type="CAUSAL_LM",
        ),
    )
    for parameter in model.parameters():  # trainable LoRA weights in float32: float16 weights break the grad scaler
        if parameter.requires_grad:
            parameter.data = parameter.data.float()
    model.print_trainable_parameters()

    pad = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id

    def collate(batch: list[dict[str, list[int]]]) -> dict[str, Any]:
        width = max(len(example["input_ids"]) for example in batch)
        ids = [example["input_ids"] + [pad] * (width - len(example["input_ids"])) for example in batch]
        labels = [example["labels"] + [IGNORE] * (width - len(example["labels"])) for example in batch]
        mask = [[1] * len(example["input_ids"]) + [0] * (width - len(example["input_ids"])) for example in batch]
        return {"input_ids": torch.tensor(ids), "labels": torch.tensor(labels), "attention_mask": torch.tensor(mask)}

    arguments = TrainingArguments(
        output_dir=str(args.out),
        num_train_epochs=training["epochs"],
        learning_rate=training["lr"],
        per_device_train_batch_size=training["batch_size"],
        gradient_accumulation_steps=training["grad_accum"],
        warmup_steps=warmup_steps(len(dataset), training["batch_size"], training["grad_accum"], training["epochs"],
                                  training["warmup_ratio"]),
        lr_scheduler_type="cosine",
        weight_decay=0.0,
        fp16=True,
        logging_steps=10,
        save_strategy="epoch",
        save_only_model=True,
        report_to="none",
        seed=training.get("seed", 0),
        data_seed=training.get("seed", 0),
        remove_unused_columns=False,
        dataloader_num_workers=2,
    )
    trainer = Trainer(model=model, args=arguments, train_dataset=dataset, data_collator=collate)
    result = trainer.train()
    summary = {
        "examples": len(dataset),
        "too_long": too_long,
        "train_runtime_s": round(result.metrics.get("train_runtime", 0)),
        "train_loss": result.metrics.get("train_loss"),
        "gpu_memory_gib_allocated_peak": memory(torch),
        "log": trainer.state.log_history,
    }
    (args.out / "training.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    tokenizer.save_pretrained(args.out / "tokenizer")


if __name__ == "__main__":
    main()
