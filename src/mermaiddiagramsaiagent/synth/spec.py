"""What to generate: one specification per synthetic record (design.md §3 step 1).

A specification is drawn from the record index and the seed alone, so a longer run starts with the same
specifications as a shorter one, and an interrupted run can continue where it stopped.
"""

import random
from dataclasses import dataclass

STYLES = ("structured", "natural", "brief")  # the same three styles as the golden set (design.md §2.2.1)

# Share of each kind of record; "none" are texts that do not describe a process (answer BRAK_PROCESU).
TYPE_WEIGHTS = {"flowchart": 0.60, "sequenceDiagram": 0.35, "none": 0.05}
DIFFICULTY_WEIGHTS = {"easy": 0.2, "medium": 0.5, "hard": 0.3}

DOMAINS = (
    "bankowość",
    "sklep internetowy",
    "szpital i przychodnia",
    "uczelnia",
    "urząd gminy",
    "magazyn i logistyka",
    "rekrutacja i kadry",
    "zakład produkcyjny",
    "wdrażanie oprogramowania",
    "obsługa klienta",
    "ubezpieczenia",
    "transport publiczny",
    "restauracja",
    "hotel",
    "budowa domu",
    "wynajem mieszkań",
    "księgowość",
    "kancelaria prawna",
    "szkoła podstawowa",
    "biblioteka",
    "siłownia i klub sportowy",
    "organizacja konferencji",
    "biuro podróży",
    "gospodarstwo rolne",
    "dostawy energii",
    "operator telekomunikacyjny",
    "warsztat samochodowy",
    "apteka",
    "wydawnictwo",
    "fundacja charytatywna",
    "kurier i paczkomaty",
    "aplikacja mobilna",
    "płatności online",
    "laboratorium badawcze",
    "serwis sprzętu elektronicznego",
)

# Texts for "none" records: they talk about a domain but describe no process.
REFUSAL_KINDS = (
    "opinia o czymś",
    "opis miejsca",
    "definicja pojęcia",
    "krótka wiadomość prywatna",
    "pytanie bez opisu kroków",
    "lista luźnych faktów zapisana prozą",
    "fragment recenzji",
    "notatka o pogodzie lub nastroju",
)


@dataclass(frozen=True)
class Spec:
    """Parameters of one record. Counts are ranges (inclusive); unused ones are (0, 0)."""

    id: str
    diagram_type: str  # "flowchart", "sequenceDiagram" or "none"
    difficulty: str | None  # None for "none"
    domain: str
    style: str | None  # None for "none"
    nodes: tuple[int, int] = (0, 0)  # flowchart: number of nodes, Start and Koniec included
    decisions: int = 0  # flowchart: number of decisions
    loop: bool = False  # flowchart: an edge back to an earlier step; sequence: a `loop` block
    participants: int = 0  # sequence diagram only
    messages: tuple[int, int] = (0, 0)  # sequence diagram only
    blocks: int = 0  # sequence diagram: number of `alt` / `opt` / `loop` blocks
    refusal_kind: str | None = None  # "none" only

    def describe(self) -> str:
        """The parameters as one line for the record notes."""
        if self.diagram_type == "flowchart":
            loop = "yes" if self.loop else "no"
            return f"domain={self.domain}; nodes={self.nodes[0]}-{self.nodes[1]}; decisions={self.decisions}; loop={loop}"
        if self.diagram_type == "sequenceDiagram":
            loop = "yes" if self.loop else "no"
            return (
                f"domain={self.domain}; participants={self.participants}; "
                f"messages={self.messages[0]}-{self.messages[1]}; blocks={self.blocks}; loop={loop}"
            )
        return f"domain={self.domain}; kind={self.refusal_kind}"


ID_PREFIX = {"flowchart": "flow", "sequenceDiagram": "seq", "none": "none"}


def make_spec(index: int, seed: int, split: str) -> Spec:
    """The specification of record `index`; depends only on (index, seed)."""
    rng = random.Random(f"{seed}-{index}")
    diagram_type = weighted(rng, TYPE_WEIGHTS)
    record_id = f"synth-{split}-{ID_PREFIX[diagram_type]}-{index:05d}"
    domain = rng.choice(DOMAINS)
    if diagram_type == "none":
        return Spec(record_id, "none", None, domain, None, refusal_kind=rng.choice(REFUSAL_KINDS))
    difficulty = weighted(rng, DIFFICULTY_WEIGHTS)
    style = rng.choice(STYLES)
    if diagram_type == "flowchart":
        return flowchart_spec(rng, record_id, difficulty, domain, style)
    return sequence_spec(rng, record_id, difficulty, domain, style)


def flowchart_spec(rng: random.Random, record_id: str, difficulty: str, domain: str, style: str) -> Spec:
    """Ranges chosen so that the difficulty rule of design.md §2.3 gives back `difficulty`."""
    if difficulty == "easy":  # ≤ 6 nodes, no decision
        return Spec(record_id, "flowchart", difficulty, domain, style, nodes=(4, 6))
    if difficulty == "medium":  # ≤ 12 nodes, ≤ 2 decisions
        decisions = rng.choice((1, 2))
        return Spec(record_id, "flowchart", difficulty, domain, style, nodes=(7, 12), decisions=decisions,
                    loop=rng.random() < 0.3)
    decisions = rng.choice((3, 4))
    return Spec(record_id, "flowchart", difficulty, domain, style, nodes=(13, 20), decisions=decisions,
                loop=rng.random() < 0.5)


def sequence_spec(rng: random.Random, record_id: str, difficulty: str, domain: str, style: str) -> Spec:
    """Ranges chosen so that the proposed sequence difficulty rule (design.md §2.3) gives back `difficulty`."""
    if difficulty == "easy":  # ≤ 8 messages, no block
        return Spec(record_id, "sequenceDiagram", difficulty, domain, style, participants=rng.choice((2, 3)),
                    messages=(4, 8))
    if difficulty == "medium":  # ≤ 14 messages, ≤ 1 block
        loop = rng.random() < 0.3
        return Spec(record_id, "sequenceDiagram", difficulty, domain, style, participants=rng.choice((3, 4)),
                    messages=(9, 14), blocks=1, loop=loop)
    return Spec(record_id, "sequenceDiagram", difficulty, domain, style, participants=rng.choice((3, 4, 5)),
                messages=(15, 22), blocks=rng.choice((2, 3)), loop=rng.random() < 0.5)


def weighted(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def plan_specs(count: int, seed: int, split: str) -> list[Spec]:
    return [make_spec(index, seed, split) for index in range(1, count + 1)]
