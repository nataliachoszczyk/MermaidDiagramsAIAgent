"""Filters for a synthetic record (design.md §3 steps 3 and 5). Each returns a list of problems; empty = passed.

The `mmdc` render is checked separately (it is slow), after these checks pass.
"""

import re
from collections.abc import Callable

import numpy as np

from mermaiddiagramsaiagent.data.golden import BLOCK_RE, idle_participants, reference_problems, sequence_difficulty
from mermaiddiagramsaiagent.data.pilot import difficulty as flowchart_difficulty
from mermaiddiagramsaiagent.eval.flowchart import Flowchart, ParseError, parse_flowchart
from mermaiddiagramsaiagent.eval.output import diagram_type
from mermaiddiagramsaiagent.eval.sequence import parse_sequence
from mermaiddiagramsaiagent.synth.spec import Spec

Embedder = Callable[[list[str]], list[list[float]]]

DEFAULT_COVERAGE_THRESHOLD = 0.6  # τ_cov, design.md §3 step 5 [OPEN]
LOOP_BLOCK_RE = re.compile(r"^\s*loop\b", re.MULTILINE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;:])\s+|\n+")
BRANCH_WORDS = {"tak", "nie"}  # edge labels of decisions: every description has them, nothing to check
MARKERS = {"start", "koniec"}  # not mentioned in descriptions on purpose (prompts/synth_describe.txt)


# --- the diagram ------------------------------------------------------------------------------------


def diagram_problems(code: str, spec: Spec) -> list[str]:
    """Does the generated diagram parse, have a sound structure and match the requested parameters?"""
    found = diagram_type(code)
    if found != spec.diagram_type:
        return [f"the diagram starts with {found!r}, expected {spec.diagram_type}"]
    try:
        if spec.diagram_type == "flowchart":
            return flowchart_problems(parse_flowchart(code), spec)
        return sequence_problems(code, spec)
    except ParseError as error:
        return [f"the diagram does not parse: {error}"]


def flowchart_problems(chart: Flowchart, spec: Spec) -> list[str]:
    problems = [f"line not understood: {warning}" for warning in chart.warnings]
    problems += reference_problems(chart)  # the same logic checks as the golden references
    nodes = list(chart.nodes.values())
    decisions = sum(node.shape == "rhombus" for node in nodes)
    low, high = spec.nodes
    if not low <= len(nodes) <= high:
        problems.append(f"{len(nodes)} nodes, expected {low} to {high} (Start and Koniec included)")
    if decisions != spec.decisions:
        problems.append(f"{decisions} decisions, expected exactly {spec.decisions}")
    if has_cycle(chart) != spec.loop:
        problems.append("a return to an earlier step was expected" if spec.loop else "unexpected return to an earlier step")
    if any(not node.label.strip() for node in nodes):
        problems.append("a node has an empty label")
    if any(node.id.lower() == "end" for node in nodes):
        problems.append("`end` used as a node id")
    if chart.subgraphs:
        problems.append("subgraphs are not allowed")
    if unreachable(chart):
        problems.append(f"nodes not reachable from Start: {', '.join(sorted(unreachable(chart)))}")
    if not problems and flowchart_difficulty(chart) != spec.difficulty:
        problems.append(f"difficulty is {flowchart_difficulty(chart)}, expected {spec.difficulty}")
    return problems


def start_nodes(chart: Flowchart) -> list[str]:
    incoming = {edge.dst for edge in chart.edges}
    return [node.id for node in chart.nodes.values() if node.shape == "stadium" and node.id not in incoming]


def successors(chart: Flowchart) -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {node_id: [] for node_id in chart.nodes}
    for edge in chart.edges:
        graph.setdefault(edge.src, []).append(edge.dst)
    return graph


def unreachable(chart: Flowchart) -> set[str]:
    graph = successors(chart)
    seen: set[str] = set()
    stack = start_nodes(chart)
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, []))
    return set(chart.nodes) - seen


def has_cycle(chart: Flowchart) -> bool:
    graph = successors(chart)
    state: dict[str, int] = {}  # 1 = on the current path, 2 = finished

    def visit(node: str) -> bool:
        state[node] = 1
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1 or (nxt not in state and visit(nxt)):
                return True
        state[node] = 2
        return False

    return any(node not in state and visit(node) for node in graph)


def sequence_problems(code: str, spec: Spec) -> list[str]:
    diagram = parse_sequence(code)
    problems = [f"line not understood: {warning}" for warning in diagram.warnings]
    participants, messages = len(diagram.participants), len(diagram.messages)
    blocks = len(BLOCK_RE.findall(code))
    if participants != spec.participants:
        problems.append(f"{participants} participants, expected exactly {spec.participants}")
    if idle := idle_participants(diagram):
        problems.append(f"participants that send and receive nothing: {', '.join(sorted(idle))}")
    low, high = spec.messages
    if not low <= messages <= high:
        problems.append(f"{messages} messages, expected {low} to {high}")
    if blocks != spec.blocks:
        problems.append(f"{blocks} blocks (alt, opt, loop, ...), expected exactly {spec.blocks}")
    if spec.loop and not LOOP_BLOCK_RE.search(code):
        problems.append("a `loop` block was expected")
    if any(not message.text.strip() for message in diagram.messages):
        problems.append("a message has no text")
    if not problems and sequence_difficulty(code) != spec.difficulty:
        problems.append(f"difficulty is {sequence_difficulty(code)}, expected {spec.difficulty}")
    return problems


def normalized_diagram(code: str) -> str:
    """Key for exact duplicates: whitespace and case do not count."""
    return " ".join(code.lower().split())


# --- the description --------------------------------------------------------------------------------


def labels_to_cover(code: str) -> list[str]:
    """Texts the description has to mention: flowchart node labels; participants and message texts."""
    if diagram_type(code) == "flowchart":
        texts = [node.label for node in parse_flowchart(code).nodes.values()]
    else:
        diagram = parse_sequence(code)
        texts = [p.label for p in diagram.participants.values()] + [m.text for m in diagram.messages]
    wanted = [text.strip() for text in texts if text.strip().lower() not in MARKERS | BRANCH_WORDS]
    return list(dict.fromkeys(text for text in wanted if text))


def sentences(description: str) -> list[str]:
    return [part.strip() for part in SENTENCE_SPLIT_RE.split(description) if part.strip()]


def coverage(labels: list[str], description: str, embed: Embedder) -> dict[str, float]:
    """For every label: the highest cosine similarity to a sentence of the description (1.0 if it appears
    verbatim, ignoring case)."""
    scores = {label: 1.0 for label in labels if label.lower() in description.lower()}
    rest = [label for label in labels if label not in scores]
    parts = sentences(description)
    if rest and parts:
        vectors = np.asarray(embed(rest + parts), dtype=float)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        similarity = vectors[: len(rest)] @ vectors[len(rest) :].T
        scores.update({label: float(row.max()) for label, row in zip(rest, similarity)})
    scores.update({label: 0.0 for label in rest if label not in scores})
    return scores


def coverage_problems(scores: dict[str, float], threshold: float) -> list[str]:
    missing = [label for label, score in scores.items() if score < threshold]
    return [f"the description does not mention: {'; '.join(missing)}"] if missing else []


def text_problems(text: str) -> list[str]:
    """For descriptions and refusal texts: not empty, no Mermaid, no lists (as in the golden set)."""
    problems = []
    if not text.strip():
        problems.append("the text is empty")
    if re.search(r"mermaid|flowchart|sequenceDiagram|BRAK_PROCESU", text, re.IGNORECASE):
        problems.append("the text mentions Mermaid or the refusal string")
    if re.search(r"^\s*(?:[-*•]|\d+[.)])\s", text, re.MULTILINE):
        problems.append("the text contains a list")
    return problems
