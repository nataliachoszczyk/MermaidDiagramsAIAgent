"""Generate synthetic training or validation records (design.md §3).

    uv run synthesize --model qwen3:30b-a3b-instruct-2507-q4_K_M --count 30 --out data/synthetic/trial.jsonl

For every record: a specification (domain, type, size, style) → the generator draws a diagram with Polish
labels → structure filters and `mmdc` render → the generator describes the diagram in the chosen style →
coverage check (every label is mentioned in the description). A record that fails a check is retried with the
problems named, then skipped and written to `<out stem>_rejected.jsonl`. Records already in the output file are
kept, so an interrupted run continues where it stopped. Inference goes through the server in .env (Ollama):
training data must come from a local open model (CLAUDE.md), never from the Kaggle Model Proxy.
"""

import argparse
import hashlib
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI

from mermaiddiagramsaiagent.data.jsonl import read_jsonl, write_jsonl
from mermaiddiagramsaiagent.eval.output import REFUSAL
from mermaiddiagramsaiagent.eval.render import check_mmdc_works, render
from mermaiddiagramsaiagent.eval.run import DEFAULT_EMBEDDING_MODEL, NO_THINK_BODY, make_embedder
from mermaiddiagramsaiagent.llm import check_model_available, make_client
from mermaiddiagramsaiagent.synth.checks import (
    DEFAULT_COVERAGE_THRESHOLD,
    Embedder,
    coverage,
    coverage_problems,
    diagram_problems,
    labels_to_cover,
    normalized_diagram,
    text_problems,
)
from mermaiddiagramsaiagent.synth.spec import Spec, plan_specs

PROMPTS = {
    "diagram": Path("prompts/synth_diagram.txt"),
    "describe": Path("prompts/synth_describe.txt"),
    "refusal": Path("prompts/synth_refusal.txt"),
}
TEMPERATURE = 0.7  # variety between records; the seed per record keeps a rerun the same on Ollama
MAX_TOKENS = 4096
ATTEMPTS = 3
TITLES_SHOWN = 30  # processes already used in a domain, shown to the generator to avoid repeats


@dataclass
class Generator:
    client: OpenAI
    model: str
    no_think: bool
    prompts: dict[str, str]

    def ask(self, prompt: str, message: str, seed: int) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": self.prompts[prompt]}, {"role": "user", "content": message}],
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
            seed=seed,
            extra_body=NO_THINK_BODY if self.no_think else None,
        )
        return (response.choices[0].message.content or "") if response.choices else ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="generator model as the Ollama server knows it")
    parser.add_argument("--count", type=int, required=True, help="number of planned records (rejected ones included)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "val"), default="train")
    parser.add_argument("--seed", type=int, default=0, help="use another seed for val than for train")
    parser.add_argument("--license", default="Apache-2.0", help="license of the generator model")
    parser.add_argument("--no-think", action="store_true", help="turn thinking off (hybrid models)")
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--coverage", type=float, default=DEFAULT_COVERAGE_THRESHOLD, help="τ_cov")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    client = make_client()
    check_model_available(client, args.model)
    check_model_available(client, args.embedding_model)
    check_mmdc_works()
    prompts = {name: path.read_text(encoding="utf-8") for name, path in PROMPTS.items()}
    generator = Generator(client, args.model, args.no_think, prompts)
    embed = make_embedder(client, args.embedding_model)
    note = generation_note(args, prompts)

    records = {r["id"]: r for r in read_jsonl(args.out)} if args.out.exists() else {}
    rejected_path = args.out.with_name(f"{args.out.stem}_rejected.jsonl")
    rejected = {r["id"]: r for r in read_jsonl(rejected_path)} if rejected_path.exists() else {}
    counts = Counter[str]()
    used: dict[str, list[str]] = {}  # domain -> processes already drawn in it
    for record in records.values():
        if record["diagram_type"] != "none":
            used.setdefault(record["domain"], []).append(record["process"])
    seen = {normalized_diagram(r["expected_mermaid"]) for r in records.values() if r["diagram_type"] != "none"}
    specs = plan_specs(args.count, args.seed, args.split)

    with tempfile.TemporaryDirectory() as tmp:
        for i, spec in enumerate(specs, start=1):
            prefix = f"[{i:>4}/{len(specs)}] {spec.id:<26}"
            if spec.id in records or spec.id in rejected:
                continue
            record, problems = make_record(generator, embed, spec, used, seen, Path(tmp), args.coverage)
            if record is None:
                rejected[spec.id] = {"id": spec.id, "spec": spec.describe(), "problems": problems}
                write_jsonl(rejected_path, [rejected[key] for key in sorted(rejected)])
                counts["rejected"] += 1
                print(f"{prefix} REJECTED: {'; '.join(problems)[:150]}", flush=True)
                continue
            record.update(split=args.split, license=args.license)
            record["notes"] = f"{note}; {spec.describe()}; {record['notes']}"
            records[spec.id] = record
            write_jsonl(args.out, [records[key] for key in sorted(records)])  # after every record: keeps progress
            counts["kept"] += 1
            print(f"{prefix} {record['difficulty'] or '-':<6} {record['process'][:60]}", flush=True)

    print(f"\nThis run: {counts['kept']} kept, {counts['rejected']} rejected")
    print(f"{len(records)} records in {args.out}, {len(rejected)} rejected in {rejected_path}")
    print("Read a sample of the records before training on them.")


def generation_note(args: argparse.Namespace, prompts: dict[str, str]) -> str:
    hashes = ", ".join(f"{name} {hashlib.sha256(text.encode()).hexdigest()[:12]}" for name, text in prompts.items())
    return (
        f"generated by {args.model} (temperature {TEMPERATURE}, seed {args.seed}, prompts {hashes}); "
        f"coverage τ={args.coverage} with {args.embedding_model}"
    )


# --- one record -------------------------------------------------------------------------------------


def make_record(
    generator: Generator,
    embed: Embedder,
    spec: Spec,
    used: dict[str, list[str]],
    seen: set[str],
    work_dir: Path,
    threshold: float,
) -> tuple[dict[str, Any] | None, list[str]]:
    """(record, []) or (None, problems of the last attempt). Updates `used` and `seen` on success."""
    seed = record_seed(spec.id)
    if spec.diagram_type == "none":
        text, problems = refusal_text(generator, spec, seed)
        if text is None:
            return None, problems
        return build_record(spec, spec.refusal_kind or "", text, REFUSAL, "refusal text checked"), []

    diagram, problems = checked_diagram(generator, spec, used.get(spec.domain, []), seen, work_dir, seed)
    if diagram is None:
        return None, problems
    title, code = diagram
    description, scores, problems = checked_description(generator, spec, code, embed, threshold, seed)
    if description is None:
        return None, problems
    used.setdefault(spec.domain, []).append(title)
    seen.add(normalized_diagram(code))
    lowest = min(scores.values(), default=1.0)
    return build_record(spec, title, description, code, f"structure, mmdc render and coverage (min {lowest:.2f}) checked"), []


def record_seed(record_id: str) -> int:
    return int(hashlib.sha256(record_id.encode()).hexdigest()[:8], 16)


def diagram_request(spec: Spec, used_titles: list[str]) -> str:
    if spec.diagram_type == "flowchart":
        size = (
            f"Type: flowchart\nNodes: {spec.nodes[0]} to {spec.nodes[1]}, Start and Koniec included\n"
            f"Decisions: exactly {spec.decisions}\n"
            f"Return to an earlier step: {'exactly one' if spec.loop else 'none'}"
        )
    else:
        loop = "one of them must be a `loop`" if spec.loop else "no `loop`"
        size = (
            f"Type: sequenceDiagram\nParticipants: exactly {spec.participants}\n"
            f"Messages: {spec.messages[0]} to {spec.messages[1]}\n"
            f"Blocks (alt, opt, loop): exactly {spec.blocks}" + (f", {loop}" if spec.blocks else "")
        )
    shown = used_titles[-TITLES_SHOWN:]
    already = "\n".join(f"- {title}" for title in shown) if shown else "(none)"
    return f"Domain: {spec.domain}\n{size}\n\nProcesses already used in this domain:\n{already}"


def with_feedback(message: str, problems: list[str]) -> str:
    if not problems:
        return message
    return message + "\n\nYour previous answer was rejected: " + "; ".join(problems) + ". Fix this."


def checked_diagram(
    generator: Generator, spec: Spec, used_titles: list[str], seen: set[str], work_dir: Path, seed: int
) -> tuple[tuple[str, str] | None, list[str]]:
    problems: list[str] = []
    request = diagram_request(spec, used_titles)
    for attempt in range(ATTEMPTS):
        answer = generator.ask("diagram", with_feedback(request, problems), seed + attempt)
        title, code = tag(answer, "title"), tag(answer, "mermaid")
        if not title or not code:
            problems = ["the answer did not have the <title> and <mermaid> blocks"]
            continue
        problems = diagram_problems(code, spec)
        if title.lower() in (t.lower() for t in used_titles):
            problems.append(f"the process {title!r} is already used; choose another one")
        if normalized_diagram(code) in seen:
            problems.append("the same diagram already exists")
        if not problems:
            rendered = render(code, work_dir, "synth")
            if rendered.ok:
                return (title, code), []
            problems = [f"the diagram does not render with mmdc: {rendered.error[:300]}"]
    return None, problems


def checked_description(
    generator: Generator, spec: Spec, code: str, embed: Embedder, threshold: float, seed: int
) -> tuple[str | None, dict[str, float], list[str]]:
    problems: list[str] = []
    request = f"Style: {spec.style}\n\n{code}"
    labels = labels_to_cover(code)
    scores: dict[str, float] = {}
    for attempt in range(ATTEMPTS):
        description = tag(generator.ask("describe", with_feedback(request, problems), seed + 100 + attempt), "description")
        problems = text_problems(description)
        if not problems:
            scores = coverage(labels, description, embed)
            problems = coverage_problems(scores, threshold)
        if not problems:
            return description, scores, []
    return None, scores, problems


def refusal_text(generator: Generator, spec: Spec, seed: int) -> tuple[str | None, list[str]]:
    problems: list[str] = []
    request = f"Domain: {spec.domain}\nKind of text: {spec.refusal_kind}"
    for attempt in range(ATTEMPTS):
        text = tag(generator.ask("refusal", with_feedback(request, problems), seed + attempt), "text")
        problems = text_problems(text)
        if not problems:
            return text, []
    return None, problems


def tag(text: str, name: str) -> str:
    """Content of <name>...</name>, stripped; empty if missing."""
    match = re.search(rf"<{name}>\s*(.*?)\s*</{name}>", text, re.DOTALL)
    return match.group(1).strip() if match else ""


def build_record(spec: Spec, process: str, description: str, mermaid: str, checks: str) -> dict[str, Any]:
    return {
        "id": spec.id,
        "split": "",  # set by the caller
        "source": "synthetic",
        "source_ref": None,
        "license": "",  # set by the caller
        "diagram_type": spec.diagram_type,
        "difficulty": spec.difficulty,
        "description": description,
        "description_style": spec.style,
        "expected_mermaid": mermaid,
        "domain": spec.domain,
        "process": process,
        "notes": checks,
    }


if __name__ == "__main__":
    main()
