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


# Who speaks in the description, drawn per record so that descriptions do not all start the same way.
VOICES = (
    "pierwsza osoba liczby pojedynczej (ja: sprawdzam, wysyłam)",
    "pierwsza osoba liczby mnogiej (my w zespole: sprawdzamy, wysyłamy)",
    "forma bezosobowa (sprawdza się, należy wysłać)",
    "tryb rozkazujący, jak instrukcja dla nowej osoby (sprawdź, wyślij)",
    "trzecia osoba: opis tego, co robi pracownik, klient lub system",
)
# In a sequence diagram the description is in the third person: told by "ja" or "my", it reads like the process of
# one person and the generator redraws it as a flowchart (3 of 9 in synth-verify-trial). Three entries, as before,
# so that the other draws of a specification stay the same.
SEQUENCE_VOICES = (
    "trzecia osoba: każdy uczestnik nazwany, kto komu co wysyła",
    "trzecia osoba, od uczestnika, który zaczyna: kto komu co wysyła i co dostaje w odpowiedzi",
    "trzecia osoba z perspektywy systemu: który system lub osoba wysyła co do kogo",
)


@dataclass(frozen=True)
class Spec:
    """Parameters of one record. Counts are inclusive ranges; unused ones are (0, 0)."""

    id: str
    diagram_type: str  # "flowchart", "sequenceDiagram" or "none"
    difficulty: str | None  # None for "none"
    domain: str
    style: str | None  # None for "none"
    voice: str | None = None  # None for "none"
    nodes: tuple[int, int] = (0, 0)  # flowchart: number of nodes, Start and Koniec included
    decisions: tuple[int, int] = (0, 0)  # flowchart: number of decisions
    loop: bool = False  # required: flowchart a return to an earlier step, sequence a `loop` block (else optional)
    participants: tuple[int, int] = (0, 0)  # sequence diagram only
    messages: tuple[int, int] = (0, 0)  # sequence diagram only
    blocks: tuple[int, int] = (0, 0)  # sequence diagram: number of `alt` / `opt` / `loop` blocks
    refusal_kind: str | None = None  # "none" only

    def describe(self) -> str:
        """The parameters as one line for the record notes."""
        loop = "required" if self.loop else "optional"
        if self.diagram_type == "flowchart":
            return f"domain={self.domain}; nodes={span(self.nodes)}; decisions={span(self.decisions)}; loop={loop}"
        if self.diagram_type == "sequenceDiagram":
            return (
                f"domain={self.domain}; participants={span(self.participants)}; messages={span(self.messages)}; "
                f"blocks={span(self.blocks)}; loop={loop}"
            )
        return f"domain={self.domain}; kind={self.refusal_kind}"


def span(bounds: tuple[int, int]) -> str:
    return str(bounds[0]) if bounds[0] == bounds[1] else f"{bounds[0]}-{bounds[1]}"


ID_PREFIX = {"flowchart": "flow", "sequenceDiagram": "seq", "none": "none"}

# Ranges per difficulty. They are chosen so that the difficulty rules of design.md §2.3 give back the requested
# difficulty for any diagram inside them: flowchart easy = ≤6 nodes and no decision, medium = ≤12 nodes and
# ≤2 decisions; sequence easy = ≤8 messages and no block, medium = ≤14 messages and ≤1 block.
FLOWCHART_SIZES = {
    "easy": {"nodes": (4, 6), "decisions": (0, 0)},
    "medium": {"nodes": (5, 12), "decisions": (1, 2)},
    "hard": {"nodes": (10, 22), "decisions": (3, 5)},
}
SEQUENCE_SIZES = {
    "easy": {"participants": (2, 3), "messages": (3, 8), "blocks": (0, 0)},
    "medium": {"participants": (2, 4), "messages": (5, 14), "blocks": (1, 1)},
    "hard": {"participants": (3, 5), "messages": (12, 24), "blocks": (2, 4)},
}
LOOP_SHARE = {"easy": 0.0, "medium": 0.3, "hard": 0.5}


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
    voice = rng.choice(VOICES if diagram_type == "flowchart" else SEQUENCE_VOICES)
    loop = rng.random() < LOOP_SHARE[difficulty]
    sizes = FLOWCHART_SIZES if diagram_type == "flowchart" else SEQUENCE_SIZES
    return Spec(record_id, diagram_type, difficulty, domain, style, voice, loop=loop, **sizes[difficulty])


def weighted(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def plan_specs(count: int, seed: int, split: str) -> list[Spec]:
    return [make_spec(index, seed, split) for index in range(1, count + 1)]
