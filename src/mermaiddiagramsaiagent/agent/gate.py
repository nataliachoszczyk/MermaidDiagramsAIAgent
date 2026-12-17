"""Whether to keep an edit of the model: it may only remove what its instruction names (design.md §6.1)."""

import re

from mermaiddiagramsaiagent.agent.lint import lint
from mermaiddiagramsaiagent.eval.flowchart import ParseError, parse_flowchart
from mermaiddiagramsaiagent.eval.output import diagram_type
from mermaiddiagramsaiagent.eval.sequence import parse_sequence

# node or participant id -> label, and the connections between ids
Parts = tuple[dict[str, str], set[tuple[str, ...]]]


def rejection(old: str, new: str, instruction: str, check_step: bool = True) -> str:
    """Why the edit is refused; "" if it is kept. An old diagram that does not parse is not compared."""
    if diagram_type(old) != diagram_type(new):
        return "it changes the diagram type"
    try:
        old_labels, old_links = parts(old)
    except ParseError:
        return ""
    try:
        new_labels, new_links = parts(new)
    except ParseError:
        return "the new diagram does not parse"

    def named(node_id: str) -> bool:
        label = old_labels.get(node_id, "")
        return bool(re.search(rf"\b{re.escape(node_id)}\b", instruction)) or bool(label) and label in instruction

    kept = set(new_labels.values())
    if lost := sorted(i for i, label in old_labels.items() if label not in kept and not named(i)):
        return f"it removes {', '.join(lost)}, which the instruction does not name"
    # connections are compared by label, so that renumbered ids do not count as a change
    new_pairs = {(new_labels.get(a, a), new_labels.get(b, b), *rest) for a, b, *rest in new_links}
    for a, b, *rest in sorted(old_links):
        if (old_labels.get(a, a), old_labels.get(b, b), *rest) not in new_pairs and not (named(a) or named(b)):
            return f"it removes the connection {a} -> {b}, which the instruction does not name"
    if len(lint(new, check_step)) > len(lint(old, check_step)):
        return "it adds structural problems"
    return ""


def parts(code: str) -> Parts:
    if diagram_type(code) == "sequenceDiagram":
        diagram = parse_sequence(code)
        labels = {key: participant.label for key, participant in diagram.participants.items()}
        return labels, {(m.src, m.dst, m.text) for m in diagram.messages}
    chart = parse_flowchart(code)
    labels = {key: node.label for key, node in chart.nodes.items()}
    return labels, {(edge.src, edge.dst) for edge in chart.edges}
