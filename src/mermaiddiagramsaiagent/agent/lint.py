"""Structural problems of a drawn diagram, found without the reference (the `lint` tool).

Unlike `synth/checks.py`, which compares a diagram with a requested specification, these rules are only those
that hold for any well-formed diagram, plus the optional "check step" rule (design.md §6.1).
"""

from collections import Counter

from mermaiddiagramsaiagent.data.golden import idle_participants
from mermaiddiagramsaiagent.eval.flowchart import Flowchart, Node, ParseError, parse_flowchart
from mermaiddiagramsaiagent.eval.output import diagram_type
from mermaiddiagramsaiagent.eval.sequence import parse_sequence
from mermaiddiagramsaiagent.report.patterns import CHECK_PREFIX
from mermaiddiagramsaiagent.synth.checks import start_nodes, unreachable


def lint(code: str, check_step: bool = True) -> list[str]:
    """Problems as sentences that name the nodes; empty = nothing found."""
    try:
        if diagram_type(code) == "sequenceDiagram":
            return sequence_lint(code)
        return flowchart_lint(parse_flowchart(code), check_step)
    except ParseError as error:
        return [f"the diagram does not parse: {error}"]


def flowchart_lint(chart: Flowchart, check_step: bool) -> list[str]:
    problems = [f"line not understood: {warning}" for warning in chart.warnings]
    outgoing = Counter(edge.src for edge in chart.edges)
    incoming = Counter(edge.dst for edge in chart.edges)
    for node in chart.nodes.values():
        name = f"{node.id} ({node.label!r})"
        if node.shape == "rhombus" and outgoing[node.id] < 2:
            problems.append(f"decision {name} has fewer than two branches")
        if node.shape not in ("rhombus", "stadium") and outgoing[node.id] == 0:
            problems.append(f"step {name} leads nowhere")
        if not outgoing[node.id] and not incoming[node.id]:
            problems.append(f"node {name} has no edges")
    if bad := sorted({e.src for e in chart.edges if e.label and e.src in chart.nodes and chart.nodes[e.src].shape != "rhombus"}):
        problems.append(f"labelled edges leave steps that are not decisions (they should be rhombuses): {', '.join(bad)}")
    if not chart.subgraphs and start_nodes(chart):
        if missing := unreachable(chart):
            problems.append(f"nodes not reachable from the start: {', '.join(sorted(missing))}")
    if check_step:
        problems += check_step_lint(chart)
    return problems


def check_step_lint(chart: Flowchart) -> list[str]:
    return [
        f"step {source.id} ({source.label!r}) only repeats the decision {target.id} ({target.label!r}): "
        f"remove {source.id} and connect its predecessors to {target.id}"
        for source, target in check_steps(chart)
    ]


def check_steps(chart: Flowchart) -> list[tuple[Node, Node]]:
    """(step, decision) pairs: a step "Sprawdź …" whose only edge goes into a decision usually repeats it."""
    outgoing = Counter(edge.src for edge in chart.edges)
    links = {(edge.src, edge.dst) for edge in chart.edges}
    found = []
    for edge in chart.edges:
        source, target = chart.nodes.get(edge.src), chart.nodes.get(edge.dst)
        if not (source and target and target.shape == "rhombus" and outgoing[source.id] == 1):
            continue
        if (target.id, source.id) in links:  # the decision returns to the step: removing it would leave a self-loop
            continue
        if source.label.lower().startswith(CHECK_PREFIX):
            found.append((source, target))
    return found


def sequence_lint(code: str) -> list[str]:
    diagram = parse_sequence(code)
    problems = [f"line not understood: {warning}" for warning in diagram.warnings]
    if not diagram.messages:
        problems.append("the diagram has no messages")
    elif idle := idle_participants(diagram):
        problems.append(f"participants that send and receive nothing: {', '.join(sorted(idle))}")
    if any(not message.text.strip() for message in diagram.messages):
        problems.append("a message has no text")
    return problems
