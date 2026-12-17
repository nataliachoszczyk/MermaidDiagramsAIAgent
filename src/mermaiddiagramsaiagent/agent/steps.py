"""The `compare` tool in two parts: the model lists the steps of the description, the code finds them in the
diagram by label embeddings (design.md §6.1). It sees missing and extra labels, not wrong branches or order."""

from mermaiddiagramsaiagent.eval.flowchart import ParseError, parse_flowchart
from mermaiddiagramsaiagent.eval.metrics import DEFAULT_THRESHOLD, Embedder, Item, pair_items
from mermaiddiagramsaiagent.eval.output import diagram_type
from mermaiddiagramsaiagent.eval.sequence import parse_sequence

MAX_REPORTED = 3
BOUNDARY_LABELS = {"start", "koniec"}


def compare_steps(code: str, listed: str, embed: Embedder, threshold: float = DEFAULT_THRESHOLD) -> str:
    steps = [line.strip().lstrip("-*0123456789.) ").strip() for line in listed.splitlines()]
    steps = [step for step in steps if step]
    try:
        labels = diagram_labels(code)
    except ParseError as error:
        return f"the diagram does not parse: {error}"
    if not steps:
        return "OK"
    pairs = [
        pair
        for pair in pair_items(
            [Item(str(i), label) for i, label in enumerate(labels)],
            [Item(str(i), step) for i, step in enumerate(steps)],
            embed,
            threshold,
        )
        if pair.matched
    ]
    found = {pair.reference_id for pair in pairs}
    used = {pair.predicted_id for pair in pairs}
    missing = [f"missing from the diagram: {step}" for i, step in enumerate(steps) if str(i) not in found]
    extra = [f"not in the description: {label}" for i, label in enumerate(labels) if str(i) not in used]
    return "\n".join(missing[:MAX_REPORTED] + extra[:MAX_REPORTED]) or "OK"


def diagram_labels(code: str) -> list[str]:
    if diagram_type(code) == "sequenceDiagram":
        return [message.text for message in parse_sequence(code).messages if message.text]
    nodes = parse_flowchart(code).nodes.values()
    return [node.label for node in nodes if node.label.lower() not in BOUNDARY_LABELS]
