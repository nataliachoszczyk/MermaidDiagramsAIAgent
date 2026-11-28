"""Round-trip check of synthetic records (design.md §3 step 7): keep a record only if the generator, given just the
description, draws a diagram that matches the reference.

    uv run filter-synth --data train.jsonl --runs <run file> [<run file> ...] --out train_verified.jsonl

The run files come from `evaluate` with the generator model on the synthetic file (on Kaggle: `kaggle-verify`).
A description that swaps who sends a message to whom, drops a branch or adds a step makes the redrawn diagram
differ, which the structure checks of `synthesize` cannot see. Thresholds are on the evaluation metrics of
design.md §4.3; the scores of every record go to `<out stem>_verify.json`, so the thresholds can be changed
without asking the model again.
"""

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from mermaiddiagramsaiagent.data.jsonl import read_jsonl, write_jsonl

DEFAULT_MIN_NODE_F1 = 0.7  # [OPEN]; the generator itself redraws a correct description at 0.75-0.95
DEFAULT_MIN_EDGE_F1 = 0.5  # [OPEN]; for a sequence diagram an edge is a message (sender, receiver, text)


def verdict(example: dict[str, Any], min_node: float, min_edge: float) -> str:
    """"kept" or the reason for dropping the record of one evaluated example."""
    score = example["score"]
    if example["diagram_type"] == "none":
        return "kept" if score.get("refusal_ok") else "refusal not recognised"
    if not score["type_ok"]:
        return "redrawn as another diagram type"
    if not score["renders"]:
        return "redrawn diagram does not render"
    if score["node"]["f1"] < min_node:
        return "node_f1 below threshold"
    if score["edge"]["f1"] < min_edge:
        return "edge_f1 below threshold"
    return "kept"


def scores(example: dict[str, Any]) -> dict[str, Any]:
    score = example["score"]
    return {"node_f1": round(score["node"]["f1"], 3), "edge_f1": round(score["edge"]["f1"], 3), "type_ok": score["type_ok"]}


def filter_records(
    records: list[dict[str, Any]], examples: list[dict[str, Any]], min_node: float, min_edge: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(kept records, report). A record without an evaluated example is dropped and reported."""
    by_id = {example["id"]: example for example in examples}
    kept, details, reasons = [], {}, Counter()
    for record in records:
        example = by_id.get(record["id"])
        reason = verdict(example, min_node, min_edge) if example else "not evaluated"
        reasons[reason] += 1
        details[record["id"]] = {"verdict": reason, **(scores(example) if example else {})}
        if reason == "kept":
            kept.append({**record, "notes": f"{record['notes']}; round trip node_f1 {details[record['id']]['node_f1']}, "
                                            f"edge_f1 {details[record['id']]['edge_f1']}"})
    by_type = Counter(r["diagram_type"] for r in records)
    kept_by_type = Counter(r["diagram_type"] for r in kept)
    report = {
        "min_node_f1": min_node,
        "min_edge_f1": min_edge,
        "records": len(records),
        "kept": len(kept),
        "reasons": dict(reasons),
        "kept_by_type": {t: f"{kept_by_type[t]} of {n}" for t, n in by_type.items()},
        "records_detail": details,
    }
    return kept, report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--runs", type=Path, nargs="+", required=True, help="evaluate run files on --data (shards)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-node-f1", type=float, default=DEFAULT_MIN_NODE_F1)
    parser.add_argument("--min-edge-f1", type=float, default=DEFAULT_MIN_EDGE_F1)
    args = parser.parse_args()
    examples = [e for path in args.runs for e in json.loads(path.read_text(encoding="utf-8"))["examples"]]
    kept, report = filter_records(read_jsonl(args.data), examples, args.min_node_f1, args.min_edge_f1)
    report["runs"] = [path.name for path in args.runs]
    write_jsonl(args.out, kept)
    report_path = args.out.with_name(f"{args.out.stem}_verify.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{report['kept']} of {report['records']} kept: {report['reasons']}; by type {report['kept_by_type']}")


if __name__ == "__main__":
    main()
