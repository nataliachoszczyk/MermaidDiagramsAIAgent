"""Training data shared by every backend (design.md §5): deduplication against the golden set, chat format.

    uv run prepare-train --train data/synthetic/train.jsonl --val data/synthetic/val.jsonl --out-dir <dir> [--limit N]

Writes to `<dir>`: `train_chat.jsonl` (chat messages for the trainer), `val.jsonl` (records in the §2.2 format,
for checkpoint selection with `evaluate`) and `dedup.json` (what was dropped and why). A record is dropped when
its diagram or description equals one of the golden set, or when the bge-m3 cosine similarity of its
description to a golden description is at least the threshold (design.md §2.1). Val records that are too close
to a train record are dropped too, so that checkpoint selection does not reward memorising train.
"""

import argparse
import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from mermaiddiagramsaiagent.data.jsonl import read_jsonl, write_jsonl

Embedder = Callable[[list[str]], list[list[float]]]

GOLDEN_PATH = Path("data/golden/golden.jsonl")
SYSTEM_PROMPT_PATH = Path("prompts/system.txt")
DEFAULT_THRESHOLD = 0.9  # design.md §2.1 [OPEN]
DEFAULT_EMBEDDING_MODEL = "bge-m3:latest"
LIMIT_SEED = 0
BATCH = 64  # texts per embeddings request


def to_chat(record: dict[str, Any], system_prompt: str) -> dict[str, Any]:
    """design.md §5: system prompt, description, and the expected diagram as the answer."""
    return {
        "id": record["id"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": record["description"]},
            {"role": "assistant", "content": record["expected_mermaid"]},
        ],
    }


def normalized(text: str) -> str:
    return " ".join(text.lower().split())


def unit_vectors(texts: list[str], embed: Embedder) -> np.ndarray:
    if not texts:
        return np.zeros((0, 1))
    vectors = np.concatenate([np.asarray(embed(texts[i : i + BATCH]), dtype=float) for i in range(0, len(texts), BATCH)])
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def near_duplicates(
    records: list[dict[str, Any]], against: list[dict[str, Any]], embed: Embedder | None, threshold: float, name: str
) -> dict[str, str]:
    """Record id -> reason, for every record that repeats a record of `against` (named `name` in the reason)."""
    diagrams = {normalized(r["expected_mermaid"]): r["id"] for r in against if r["diagram_type"] != "none"}
    descriptions = {normalized(r["description"]): r["id"] for r in against}
    reasons: dict[str, str] = {}
    for record in records:
        if record["diagram_type"] != "none" and (match := diagrams.get(normalized(record["expected_mermaid"]))):
            reasons[record["id"]] = f"same diagram as {name} {match}"
        elif match := descriptions.get(normalized(record["description"])):
            reasons[record["id"]] = f"same description as {name} {match}"
    if embed is not None and against:
        rest = [r for r in records if r["id"] not in reasons]
        similarity = unit_vectors([r["description"] for r in rest], embed) @ unit_vectors(
            [r["description"] for r in against], embed
        ).T
        for record, row in zip(rest, similarity):
            best = int(row.argmax())
            if row[best] >= threshold:
                reasons[record["id"]] = f"description similarity {row[best]:.3f} to {name} {against[best]['id']}"
    return reasons


def take(pools: list[list[dict[str, Any]]], limit: int | None) -> list[dict[str, Any]]:
    """A fixed random subset of `limit` records (all when None); smaller subsets are part of larger ones.

    The pools (one per train file) are used in order: each is shuffled on its own and the subset takes from a pool
    only once the earlier ones are used up. So adding a file of new records keeps every earlier subset inside the
    new one (500 and 1000 of train.jsonl inside 2000 of train.jsonl + train_more2.jsonl). Fewer records than
    `limit` is an error: a data size run must train on exactly the size it is named after."""
    records = [r for pool in pools for r in pool]
    if limit is None:
        return records
    if limit > len(records):
        raise ValueError(f"train_limit {limit} but only {len(records)} training records after deduplication")
    order = []
    for pool in pools:
        shuffled = sorted(pool, key=lambda r: r["id"])
        random.Random(LIMIT_SEED).shuffle(shuffled)
        order += shuffled
    return sorted(order[:limit], key=lambda r: r["id"])


def prepare(
    train_pools: list[list[dict[str, Any]]],
    val: list[dict[str, Any]],
    golden: list[dict[str, Any]],
    embed: Embedder | None,
    threshold: float,
    limit: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """(train records, val records, report) after deduplication; `limit` is applied after it (see `take`)."""
    train = [r for pool in train_pools for r in pool]
    dropped_train = near_duplicates(train, golden, embed, threshold, "golden")
    kept_train = take([[r for r in pool if r["id"] not in dropped_train] for pool in train_pools], limit)
    dropped_val = near_duplicates(val, golden, embed, threshold, "golden")
    dropped_val |= near_duplicates([r for r in val if r["id"] not in dropped_val], kept_train, embed, threshold, "train")
    kept_val = [r for r in val if r["id"] not in dropped_val]
    report = {
        "threshold": threshold,
        "train_in": len(train),
        "train_dropped": dropped_train,
        "train_out": len(kept_train),
        "limit": limit,
        "val_in": len(val),
        "val_dropped": dropped_val,
        "val_out": len(kept_val),
    }
    return kept_train, kept_val, report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train", type=Path, nargs="+", required=True, help="synthetic train JSONL file(s)")
    parser.add_argument("--val", type=Path, nargs="+", required=True, help="synthetic val JSONL file(s)")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="keep this many train records (fixed random subset)")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    return parser.parse_args()


def main() -> None:
    from mermaiddiagramsaiagent.eval.run import make_embedder
    from mermaiddiagramsaiagent.llm import check_model_available, make_client

    args = parse_args()
    client = make_client()
    check_model_available(client, args.embedding_model)
    train_pools = [read_jsonl(path) for path in args.train]
    val = [r for path in args.val for r in read_jsonl(path)]
    kept_train, kept_val, report = prepare(
        train_pools, val, read_jsonl(GOLDEN_PATH), make_embedder(client, args.embedding_model), args.threshold, args.limit
    )
    system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    write_jsonl(args.out_dir / "train_chat.jsonl", [to_chat(r, system_prompt) for r in kept_train])
    write_jsonl(args.out_dir / "val.jsonl", kept_val)
    (args.out_dir / "dedup.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"train: {report['train_in']} in, {len(report['train_dropped'])} dropped, {report['train_out']} kept; "
        f"val: {report['val_in']} in, {len(report['val_dropped'])} dropped, {report['val_out']} kept"
    )


if __name__ == "__main__":
    main()
