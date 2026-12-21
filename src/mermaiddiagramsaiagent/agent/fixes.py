"""Repairs made by the code, without a model: the two faults of the drafts that have a fixed form (design.md §6.1)."""

import re

from mermaiddiagramsaiagent.agent.lint import check_steps
from mermaiddiagramsaiagent.eval.flowchart import SHAPES, Edge, Flowchart, ParseError, parse_flowchart

# `id[label]` or `id{label}` with a round bracket in the unquoted label; `[(..)]` and `([..])` are shapes of their own
UNQUOTED_RE = re.compile(r'(?<=\w)(\[|\{)(?![(\[{/\\])([^\[\]{}"\n]*[()][^\[\]{}"\n]*)(\]|\})')
DELIMITERS = {shape: (opening, closing) for opening, closings in SHAPES for closing, shape in closings}
STYLING_RE = re.compile(r"^\s*(?:classDef|class|style|linkStyle|click)\b|:::", re.MULTILINE)


def quote_labels(code: str) -> str:
    """Put labels with round brackets in double quotes; Mermaid rejects them unquoted."""
    return UNQUOTED_RE.sub(lambda m: f'{m[1]}"{m[2]}"{m[3]}', code)


def remove_check_steps(code: str) -> str:
    """Drop every "Sprawdź …" step that only repeats the next decision and connect its predecessors to it.

    The diagram is written anew from the parsed graph, so it is left unchanged if the parser cannot keep all of it
    (subgraphs, styling, lines it does not understand, unknown shapes).
    """
    try:
        chart = parse_flowchart(code)
    except ParseError:
        return code
    if chart.warnings or chart.subgraphs or STYLING_RE.search(code):
        return code
    if any(node.shape not in DELIMITERS for node in chart.nodes.values()):
        return code
    removed = False
    while found := check_steps(chart):
        source, target = found[0]
        edges = [
            Edge(edge.src, target.id if edge.dst == source.id else edge.dst, edge.label)
            for edge in chart.edges
            if edge.src != source.id
        ]
        chart.edges = list(dict.fromkeys(edges))
        del chart.nodes[source.id]
        removed = True
    return write_flowchart(chart) if removed else code


def write_flowchart(chart: Flowchart) -> str:
    defined: set[str] = set()

    def node(node_id: str) -> str:
        if node_id in defined or node_id not in chart.nodes:
            return node_id
        defined.add(node_id)
        item = chart.nodes[node_id]
        opening, closing = DELIMITERS[item.shape]
        return f"{node_id}{opening}{quoted(item.label)}{closing}"

    lines = [f"flowchart {chart.direction}"]
    for edge in chart.edges:
        label = f"|{quoted(edge.label)}|" if edge.label else ""
        lines.append(f"    {node(edge.src)} -->{label} {node(edge.dst)}")
    lines += [f"    {node(node_id)}" for node_id in chart.nodes if node_id not in defined]
    return "\n".join(lines)


def quoted(label: str) -> str:
    if not any(char in label for char in '()[]{}|"'):
        return label
    escaped = label.replace('"', "#quot;")
    return f'"{escaped}"'
