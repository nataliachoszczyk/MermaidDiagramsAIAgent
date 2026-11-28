from collections import Counter
from dataclasses import replace

import pytest

from mermaiddiagramsaiagent.synth.checks import (
    coverage,
    coverage_problems,
    diagram_problems,
    has_cycle,
    labels_to_cover,
    normalized_diagram,
    text_problems,
)
from mermaiddiagramsaiagent.eval.flowchart import parse_flowchart
from mermaiddiagramsaiagent.synth.generate import diagram_request, tag
from mermaiddiagramsaiagent.synth.spec import Spec, make_spec, plan_specs

FLOW = """flowchart TD
    A([Start]) --> B[Przyjmij zgłoszenie]
    B --> C{Czy dane są kompletne?}
    C -->|Tak| D[Zarejestruj zgłoszenie]
    C -->|Nie| E[Poproś o uzupełnienie]
    E --> B
    D --> F[Wyślij potwierdzenie]
    F --> Z([Koniec])"""
FLOW_SPEC = Spec("synth-train-flow-00001", "flowchart", "medium", "urząd gminy", "natural",
                 nodes=(7, 12), decisions=1, loop=True)

SEQ = """sequenceDiagram
    actor K as Klient
    participant S as Sklep
    participant P as Płatności
    K->>S: Złóż zamówienie
    S->>P: Pobierz opłatę
    alt Płatność przyjęta
        P-->>S: Potwierdzenie
        S-->>K: Zamówienie przyjęte
    else Płatność odrzucona
        P-->>S: Odmowa
        S-->>K: Prośba o inną kartę
    end
    S->>K: Wyślij fakturę
    K->>S: Potwierdź odbiór
    S-->>K: Dziękujemy"""
SEQ_SPEC = Spec("synth-train-seq-00002", "sequenceDiagram", "medium", "sklep internetowy", "brief",
                participants=3, messages=(9, 14), blocks=1)


# --- specifications ---------------------------------------------------------------------------------


def test_spec_depends_only_on_index_and_seed():
    assert make_spec(7, 0, "train") == make_spec(7, 0, "train")
    assert plan_specs(10, 0, "train") == plan_specs(20, 0, "train")[:10]  # a longer run starts the same


def test_specs_cover_all_types_and_ids_are_unique():
    specs = plan_specs(400, 0, "train")
    types = Counter(spec.diagram_type for spec in specs)
    assert set(types) == {"flowchart", "sequenceDiagram", "none"}
    assert types["flowchart"] > types["sequenceDiagram"] > types["none"] > 0
    assert len({spec.id for spec in specs}) == len(specs)
    assert all(spec.style is None for spec in specs if spec.diagram_type == "none")


def test_val_and_train_ids_differ():
    assert make_spec(1, 1, "val").id.startswith("synth-val-")


# --- diagram checks ---------------------------------------------------------------------------------


def test_good_flowchart_passes():
    assert diagram_problems(FLOW, FLOW_SPEC) == []


def test_flowchart_size_and_decisions_are_checked():
    problems = diagram_problems(FLOW, replace(FLOW_SPEC, decisions=2, nodes=(9, 12)))
    assert any("7 nodes" in p for p in problems)
    assert any("1 decisions" in p for p in problems)


def test_flowchart_loop_is_checked():
    assert has_cycle(parse_flowchart(FLOW))
    assert any("unexpected return" in p for p in diagram_problems(FLOW, replace(FLOW_SPEC, loop=False)))


def test_flowchart_logic_defects_are_rejected():
    one_branch = FLOW.replace("    C -->|Nie| E[Poproś o uzupełnienie]\n    E --> B\n", "")
    assert any("fewer than two branches" in p for p in diagram_problems(one_branch, FLOW_SPEC))
    unreachable = FLOW + "\n    X[Zapomniany krok] --> Z"
    assert any("not reachable" in p for p in diagram_problems(unreachable, FLOW_SPEC))


def test_wrong_type_is_rejected():
    assert diagram_problems(SEQ, FLOW_SPEC) == ["the diagram starts with 'sequenceDiagram', expected flowchart"]


def test_good_sequence_passes():
    assert diagram_problems(SEQ, SEQ_SPEC) == []


def test_sequence_counts_are_checked():
    problems = diagram_problems(SEQ, replace(SEQ_SPEC, participants=4, blocks=2, loop=True))
    assert any("3 participants" in p for p in problems)
    assert any("1 blocks" in p for p in problems)
    assert any("`loop` block" in p for p in problems)


def test_idle_participant_is_rejected():
    code = SEQ.replace("participant P as Płatności", "participant P as Płatności\n    participant B as Bank")
    assert any("send and receive nothing" in p for p in diagram_problems(code, replace(SEQ_SPEC, participants=4)))


def test_normalized_diagram_ignores_spacing_and_case():
    assert normalized_diagram("flowchart TD\n  A-->B") == normalized_diagram("FLOWCHART td\nA-->B  ")


# --- description checks -----------------------------------------------------------------------------


def test_labels_to_cover_skip_markers_and_branch_words():
    labels = labels_to_cover(FLOW)
    assert "Start" not in labels and "Koniec" not in labels
    assert labels[0] == "Przyjmij zgłoszenie"
    seq_labels = labels_to_cover(SEQ)
    assert "Klient" in seq_labels and "Złóż zamówienie" in seq_labels


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Vectors by shared words: enough to tell a mentioned label from a missing one."""
    vocabulary = sorted({word for text in texts for word in text.lower().split()})
    return [[1.0 if word in text.lower().split() else 0.0 for word in vocabulary] + [1e-6] for text in texts]


def test_coverage_verbatim_and_by_embedding():
    description = "Najpierw przyjmij zgłoszenie. Potem zarejestruj je w systemie."
    scores = coverage(["Przyjmij zgłoszenie", "Zarejestruj zgłoszenie", "Wyślij potwierdzenie"], description, fake_embed)
    assert scores["Przyjmij zgłoszenie"] == 1.0
    assert 0 < scores["Zarejestruj zgłoszenie"] < 1
    assert scores["Wyślij potwierdzenie"] == pytest.approx(0.0, abs=1e-3)
    assert coverage_problems(scores, 0.3) == ["the description does not mention: Wyślij potwierdzenie"]


def test_text_problems():
    assert text_problems("Zwykły opis procesu.") == []
    assert text_problems("- krok pierwszy") == ["the text contains a list"]
    assert text_problems("Narysuj flowchart") == ["the text mentions Mermaid or the refusal string"]
    assert text_problems("  ") == ["the text is empty"]


# --- prompts ----------------------------------------------------------------------------------------


def test_diagram_request_lists_parameters_and_used_titles():
    request = diagram_request(FLOW_SPEC, ["Wydanie dowodu"])
    assert "Decisions: exactly 1" in request and "exactly one" in request and "- Wydanie dowodu" in request
    assert "Participants: exactly 3" in diagram_request(SEQ_SPEC, [])


def test_tag():
    assert tag("x <title> Nazwa </title> y", "title") == "Nazwa"
    assert tag("no tags", "title") == ""
