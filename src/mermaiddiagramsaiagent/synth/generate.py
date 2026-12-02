"""Generate synthetic training or validation records (design.md §3).

    uv run synthesize --model qwen3:30b-a3b-instruct-2507-q4_K_M --count 30 --out data/synthetic/trial.jsonl

For every record: a specification (domain, type, size, style, voice) → the generator draws a diagram with Polish
labels → structure filters and `mmdc` render → the generator describes the diagram → checks of the description
(every label mentioned, no invented conditions). A failed check is sent back to the generator in the same
conversation, so it repairs its answer instead of starting again; after the last attempt the record is written,
with the problems and the last answer, to `<out stem>_rejected.jsonl`. Several records are generated at the same
time (`--workers`; the server must allow parallel requests, `OLLAMA_NUM_PARALLEL`). Records already in the output
files are kept, so an interrupted run continues where it stopped. Inference goes through the server in .env
(Ollama): training data must come from a local open model (CLAUDE.md), never from the Kaggle Model Proxy.
"""

import argparse
import hashlib
import re
import tempfile
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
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
    fix_slips,
    condition_problems,
    labels_to_cover,
    normalized_diagram,
    text_problems,
)
from mermaiddiagramsaiagent.synth.spec import Spec, plan_specs, span

PROMPTS = {
    "diagram": Path("prompts/synth_diagram.txt"),
    "describe": Path("prompts/synth_describe.txt"),
    "refusal": Path("prompts/synth_refusal.txt"),
}
TEMPERATURE = 0.7  # variety between records; the seed per record keeps a rerun the same on Ollama
MAX_TOKENS = 4096
ATTEMPTS = 4  # first answer + three repairs
DEFAULT_WORKERS = 4
TITLES_SHOWN = 30  # processes already used in a domain, shown to the generator to avoid repeats

Messages = list[dict[str, str]]


@dataclass
class Generator:
    client: OpenAI
    model: str
    no_think: bool
    prompts: dict[str, str]

    def ask(self, prompt: str, messages: Messages, seed: int) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": self.prompts[prompt]}, *messages],
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
            seed=seed,
            extra_body=NO_THINK_BODY if self.no_think else None,
        )
        return (response.choices[0].message.content or "") if response.choices else ""


@dataclass
class Outcome:
    """The result of one record: a record, or the problems and the last answer of a rejected one."""

    spec: Spec
    record: dict[str, Any] | None
    problems: list[str]
    last_answer: str
    attempts: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="generator model as the Ollama server knows it")
    parser.add_argument("--count", type=int, required=True, help="number of planned records (rejected ones included)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "val"), default="train")
    parser.add_argument("--seed", type=int, default=0, help="use another seed for val than for train")
    parser.add_argument("--license", default="Apache-2.0", help="license of the generator model")
    parser.add_argument("--no-think", action="store_true", help="turn thinking off (hybrid models)")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="records generated at the same time")
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--coverage", type=float, default=DEFAULT_COVERAGE_THRESHOLD, help="τ_cov")
    parser.add_argument(
        "--max-minutes", type=float, help="start no new record after this time (a Kaggle session ends after 12 h)"
    )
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
    used: dict[str, list[str]] = {}  # domain -> processes already drawn in it
    for record in records.values():
        if record["diagram_type"] != "none":
            used.setdefault(record["domain"], []).append(record["process"])
    seen = {normalized_diagram(r["expected_mermaid"]) for r in records.values() if r["diagram_type"] != "none"}
    todo = [spec for spec in plan_specs(args.count, args.seed, args.split) if spec.id not in records | rejected]
    counts: Counter[str] = Counter()
    started = time.perf_counter()

    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=args.workers) as pool:
        def submit(spec: Spec) -> Future[Outcome]:
            # `used` is read when the record starts; records running at the same time may still pick one title
            return pool.submit(make_record, generator, embed, spec, list(used.get(spec.domain, [])), Path(tmp), args.coverage)

        futures = [submit(spec) for spec in todo]
        for done, future in enumerate(futures, start=1):
            if args.max_minutes is not None and time.perf_counter() - started > args.max_minutes * 60 and not counts["stopped"]:
                counts["stopped"] = sum(f.cancel() for f in futures)  # records not started yet; running ones finish
                print(f"Time limit of {args.max_minutes} min reached: {counts['stopped']} records not started", flush=True)
            if future.cancelled():
                continue
            outcome = future.result()
            spec = outcome.spec
            prefix = f"[{done:>4}/{len(todo)}] {spec.id:<26}"
            record = outcome.record
            if record is not None and record["diagram_type"] != "none":
                if normalized_diagram(record["expected_mermaid"]) in seen:
                    record, outcome.problems = None, ["the same diagram as an earlier record"]
            if record is None:
                rejected[spec.id] = {
                    "id": spec.id, "spec": spec.describe(), "problems": outcome.problems,
                    "attempts": outcome.attempts, "last_answer": outcome.last_answer,
                }
                write_jsonl(rejected_path, [rejected[key] for key in sorted(rejected)])
                counts["rejected"] += 1
                print(f"{prefix} REJECTED: {'; '.join(outcome.problems)[:150]}", flush=True)
                continue
            record.update(split=args.split, license=args.license)
            record["notes"] = f"{note}; {spec.describe()}; {record['notes']}"
            records[spec.id] = record
            if record["diagram_type"] != "none":
                used.setdefault(spec.domain, []).append(record["process"])
                seen.add(normalized_diagram(record["expected_mermaid"]))
            write_jsonl(args.out, [records[key] for key in sorted(records)])  # after every record: keeps progress
            counts["kept"] += 1
            counts[f"attempts {outcome.attempts}"] += 1
            print(f"{prefix} {record['difficulty'] or '-':<6} {record['process'][:60]}", flush=True)

    elapsed = time.perf_counter() - started
    finished = counts["kept"] + counts["rejected"]
    print(f"\nThis run: {counts['kept']} kept, {counts['rejected']} rejected, {counts['stopped']} not started, "
          f"{elapsed:.0f} s ({elapsed / max(finished, 1):.1f} s per finished record)")
    print("Calls per kept record:", ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()) if k.startswith("attempts")))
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
    generator: Generator, embed: Embedder, spec: Spec, used_titles: list[str], work_dir: Path, threshold: float
) -> Outcome:
    seed = record_seed(spec.id)
    try:
        if spec.diagram_type == "none":
            text, problems, answer, attempts = refusal_text(generator, spec, seed)
            if text is None:
                return Outcome(spec, None, problems, answer, attempts)
            return Outcome(spec, build_record(spec, spec.refusal_kind or "", text, REFUSAL, "refusal text checked"), [], "", attempts)

        diagram, problems, answer, attempts = checked_diagram(generator, spec, used_titles, work_dir, seed)
        if diagram is None:
            return Outcome(spec, None, problems, answer, attempts)
        title, code = diagram
        description, scores, problems, answer, described = checked_description(generator, spec, code, embed, threshold, seed)
        if description is None:
            return Outcome(spec, None, ["description: " + p for p in problems], f"{code}\n\n{answer}", attempts + described)
    except Exception as error:  # a server error costs this record only, not the run
        return Outcome(spec, None, [f"error: {error!r}"[:300]], "", 0)
    lowest = min(scores.values(), default=1.0)
    checks = f"structure, mmdc render, coverage (min {lowest:.2f}) and conditions checked"
    return Outcome(spec, build_record(spec, title, description, code, checks), [], "", attempts + described)


def record_seed(record_id: str) -> int:
    return int(hashlib.sha256(record_id.encode()).hexdigest()[:8], 16)


def diagram_request(spec: Spec, used_titles: list[str]) -> str:
    if spec.diagram_type == "flowchart":
        loop = "at least one (required)" if spec.loop else "allowed, not required"
        size = (
            f"Type: flowchart\nNodes: {span(spec.nodes)}, Start and Koniec included\n"
            f"Decisions: {span(spec.decisions)}\nReturn to an earlier step: {loop}"
        )
    else:
        size = (
            f"Type: sequenceDiagram\nParticipants: {span(spec.participants)}\nMessages: {span(spec.messages)}\n"
            f"Blocks (alt, opt, loop): {span(spec.blocks)}" + ("; one of them must be a `loop`" if spec.loop else "")
        )
    shown = used_titles[-TITLES_SHOWN:]
    already = "\n".join(f"- {title}" for title in shown) if shown else "(none)"
    return f"Domain: {spec.domain}\n{size}\n\nProcesses already used in this domain:\n{already}"


def description_request(spec: Spec, code: str, labels: list[str]) -> str:
    checklist = "\n".join(f"- {label}" for label in labels)
    return (
        f"Style: {spec.style}\nVoice: {spec.voice}\n\n{code}\n\n"
        f"Texts that the description must mention (in any inflected form):\n{checklist}"
    )


def repair_request(problems: list[str]) -> str:
    return (
        "Your answer was rejected: " + "; ".join(problems) + ".\n"
        "Fix only these problems and keep everything else as it is. Answer in the same format."
    )


def converse(
    generator: Generator, prompt: str, request: str, seed: int, check: Any
) -> tuple[Any, list[str], str, int]:
    """Ask, check, and send the problems back in the same conversation until the answer passes.

    `check(answer)` returns (result, problems); returns (result or None, problems, last answer, number of calls).
    """
    messages: Messages = [{"role": "user", "content": request}]
    problems: list[str] = []
    answer = ""
    for attempt in range(1, ATTEMPTS + 1):
        answer = generator.ask(prompt, messages, seed + attempt)
        result, problems = check(answer)
        if not problems:
            return result, [], answer, attempt
        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": repair_request(problems)}]
    return None, problems, answer, ATTEMPTS


def checked_diagram(
    generator: Generator, spec: Spec, used_titles: list[str], work_dir: Path, seed: int
) -> tuple[tuple[str, str] | None, list[str], str, int]:
    used = {title.lower() for title in used_titles}

    def check(answer: str) -> tuple[tuple[str, str] | None, list[str]]:
        title, code = tag(answer, "title"), fix_slips(tag(answer, "mermaid"))
        if not title or not code:
            return None, ["the answer must have a <title> block and a <mermaid> block"]
        problems = diagram_problems(code, spec)
        if title.lower() in used:
            problems.append(f"the process {title!r} is already used in this domain; choose another one")
        if not problems:
            rendered = render(code, work_dir, spec.id)
            if not rendered.ok:
                problems = [f"the diagram does not render with mmdc: {rendered.error[:300]}"]
        return (title, code), problems

    return converse(generator, "diagram", diagram_request(spec, used_titles), seed, check)


def checked_description(
    generator: Generator, spec: Spec, code: str, embed: Embedder, threshold: float, seed: int
) -> tuple[str | None, dict[str, float], list[str], str, int]:
    labels = labels_to_cover(code)
    scores: dict[str, float] = {}

    def check(answer: str) -> tuple[str | None, list[str]]:
        description = tag(answer, "description")
        problems = text_problems(description) or condition_problems(code, description)
        if not problems:
            scores.clear()
            scores.update(coverage(labels, description, embed))
            problems = coverage_problems(scores, threshold)
        return description, problems

    description, problems, answer, calls = converse(
        generator, "describe", description_request(spec, code, labels), seed + 100, check
    )
    return description, scores, problems, answer, calls


def refusal_text(generator: Generator, spec: Spec, seed: int) -> tuple[str | None, list[str], str, int]:
    def check(answer: str) -> tuple[str | None, list[str]]:
        text = tag(answer, "text")
        return text, text_problems(text)

    request = f"Domain: {spec.domain}\nKind of text: {spec.refusal_kind}"
    return converse(generator, "refusal", request, seed, check)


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
