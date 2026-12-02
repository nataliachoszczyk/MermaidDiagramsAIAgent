"""Filters for a synthetic record (design.md §3 steps 3 and 5). Each returns a list of problems; empty = passed.

The `mmdc` render is checked separately (it is slow), after these checks pass.
"""

import re
from collections import Counter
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
WORD_RE = re.compile(r"\w+")
STEM_LENGTH = 3  # "zgłoś" ~ "zgłaszam": Polish alternations change the fourth letter
CONDITION_RE = re.compile(
    r"\b(?:jeśli|jeżeli|gdyby|gdy|kiedy|o ile|chyba że|w przeciwnym razie|w razie|czy|zależnie od|w zależności od)\b",
    re.IGNORECASE,
)
# Words that only state a condition; "czy", "gdy" and "kiedy" also occur in plain steps ("sprawdzam, czy ...",
# "kiedy to zrobię, ..."), so they count for a diagram with conditions but do not reject one without them.
INVENTED_RE = re.compile(r"\b(?:jeśli|jeżeli|gdyby|o ile|chyba że|w przeciwnym razie|w razie)\b", re.IGNORECASE)
REPEAT_RE = re.compile(
    r"\b(?:ponown\w*|wraca\w*|wróc\w*|powr\w*|powtarz\w*|powtórz\w*|dopóki|aż|znowu|jeszcze raz|z powrotem|"
    r"co \d+|wielokrotn\w*|kolejn\w*|każd\w*|cykliczn\w*|w pętli)\b",
    re.IGNORECASE,
)
CONDITION_BLOCK_RE = re.compile(r"^\s*(?:alt|opt|break|critical)\b", re.MULTILINE)
CLAUSE_SPLIT_RE = re.compile(r",\s+|\s+[–—-]\s+")
# Common slips of the generator that are safe to repair without asking it: `C --Tak| --> D`, `C -- |Tak| --> D`.
BRANCH_SLIP_RE = re.compile(r"--\s*\|?\s*(Tak|Nie)\s*\|\s*-->")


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
    """Problems name the nodes, so that the generator can repair its diagram instead of drawing a new one."""
    problems = [f"line not understood: {warning}" for warning in chart.warnings]
    nodes = list(chart.nodes.values())
    outgoing = Counter(edge.src for edge in chart.edges)
    terminals = [node.id for node in nodes if node.shape == "stadium"]
    decisions = [node.id for node in nodes if node.shape == "rhombus"]
    if len(terminals) != 2:
        problems.append(f"{len(terminals)} stadium nodes ({', '.join(terminals)}); use exactly one ([Start]) and one ([Koniec])")
    if bad := [d for d in decisions if outgoing[d] != 2]:
        problems.append(f"decisions without exactly two branches (Tak and Nie): {', '.join(bad)}")
    if bad := sorted({e.src for e in chart.edges if e.label and e.src in chart.nodes and chart.nodes[e.src].shape != "rhombus"}):
        problems.append(f"labelled edges leave steps that are not decisions: {', '.join(bad)}; remove the labels or make them decisions")
    if bad := [d for d in decisions if sorted(normalize(e.label) for e in chart.edges if e.src == d) != ["nie", "tak"]]:
        if not any("exactly two branches" in p for p in problems):
            problems.append(f"the branches of a decision must be labelled |Tak| and |Nie|: {', '.join(bad)}")
    if bad := [n.id for n in nodes if n.shape != "stadium" and outgoing[n.id] == 0]:
        problems.append(f"steps that lead nowhere (add an edge to the next step or to Koniec): {', '.join(bad)}")
    low, high = spec.nodes
    if not low <= len(nodes) <= high:
        problems.append(f"{len(nodes)} nodes, expected {low} to {high} (Start and Koniec included)")
    low, high = spec.decisions
    if not low <= len(decisions) <= high:
        problems.append(f"{len(decisions)} decisions, expected {low} to {high}")
    if spec.loop and not has_cycle(chart):
        problems.append("a return to an earlier step is required: add a decision branch that goes back")
    if bad := [n.id for n in nodes if not n.label.strip()]:
        problems.append(f"nodes with an empty label: {', '.join(bad)}")
    if any(node.id.lower() == "end" for node in nodes):
        problems.append("`end` used as a node id")
    if chart.subgraphs:
        problems.append("subgraphs are not allowed")
    if bad := unreachable(chart):
        problems.append(f"nodes not reachable from Start: {', '.join(sorted(bad))}")
    if not problems and reference_problems(chart):  # the golden reference checks, as a last safety net
        problems += reference_problems(chart)
    if not problems and flowchart_difficulty(chart) != spec.difficulty:
        problems.append(f"difficulty is {flowchart_difficulty(chart)}, expected {spec.difficulty}")
    return problems


def normalize(text: str) -> str:
    return text.strip().strip('"').strip().lower()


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
    low, high = spec.participants
    if not low <= participants <= high:
        problems.append(f"{participants} participants, expected {low} to {high}")
    if idle := idle_participants(diagram):
        problems.append(f"participants that send and receive nothing (remove them or add messages): {', '.join(sorted(idle))}")
    low, high = spec.messages
    if not low <= messages <= high:
        problems.append(f"{messages} messages, expected {low} to {high}")
    low, high = spec.blocks
    if not low <= blocks <= high:
        problems.append(f"{blocks} blocks (alt, opt, loop, ...), expected {low} to {high}")
    if spec.loop and not LOOP_BLOCK_RE.search(code):
        problems.append("a `loop` block is required")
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
    """Sentences and their clauses: a `brief` description is often one long sentence joined with commas, and a
    short label compared with the whole of it gets a low similarity."""
    parts = [part.strip() for part in SENTENCE_SPLIT_RE.split(description) if part.strip()]
    clauses = [c.strip() for part in parts for c in CLAUSE_SPLIT_RE.split(part) if c.strip() and c.strip() != part]
    return list(dict.fromkeys(parts + clauses))


def fix_slips(code: str) -> str:
    """Repair the branch label slips of BRANCH_SLIP_RE; everything else is left to the checks."""
    return BRANCH_SLIP_RE.sub(r"-->|\1|", code)


def stems(text: str) -> set[str]:
    """Crude Polish stems: the first STEM_LENGTH letters of every word of at least three letters."""
    return {word[:STEM_LENGTH] for word in WORD_RE.findall(text.lower()) if len(word) >= 3}


def mentioned_by_words(label: str, description: str) -> bool:
    """Every word of the label appears in the description in some inflected form ("Zapisz dane" ~ "zapisuje
    dane"); embeddings of short labels such as "Zapisano" are too unreliable on their own."""
    wanted = stems(label)
    return bool(wanted) and wanted <= stems(description)


def coverage(labels: list[str], description: str, embed: Embedder) -> dict[str, float]:
    """For every label: 1.0 if it appears verbatim or word by word (inflection allowed), otherwise the highest
    cosine similarity to a sentence of the description."""
    scores = {label: 1.0 for label in labels if label.lower() in description.lower() or mentioned_by_words(label, description)}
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


def branch_counts(code: str) -> tuple[int, bool]:
    """(number of conditions, has a repetition): decisions and returns of a flowchart, alt / opt blocks and
    loop blocks of a sequence diagram."""
    if diagram_type(code) == "flowchart":
        chart = parse_flowchart(code)
        return sum(node.shape == "rhombus" for node in chart.nodes.values()), has_cycle(chart)
    return len(CONDITION_BLOCK_RE.findall(code)), bool(LOOP_BLOCK_RE.search(code))


def condition_problems(code: str, description: str) -> list[str]:
    """The description has as many conditions as the diagram: none invented (the trained model would learn to
    drop branches), none lost (it would learn to draw a branch as a plain step), and repetitions are told."""
    conditions, repeats = branch_counts(code)
    found = CONDITION_RE.findall(description)
    if not conditions and (invented := INVENTED_RE.search(description)):
        return [f"the diagram has no conditions, but the description has one ({invented.group(0)!r}); describe only what the diagram shows"]
    if len(found) < conditions:
        return [
            f"the diagram has {conditions} conditions but the description states only {len(found)} "
            "(with words such as jeśli, gdy, czy, w przeciwnym razie); say for every condition what happens in each case"
        ]
    if repeats and not REPEAT_RE.search(description):
        return ["the diagram repeats steps, but the description does not say so (ponownie, wraca, powtarza, dopóki, ...)"]
    return []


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
