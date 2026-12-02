from collections import Counter
from dataclasses import replace

import pytest

from mermaiddiagramsaiagent.synth.checks import (
    coverage,
    coverage_problems,
    condition_problems,
    diagram_problems,
    fix_slips,
    has_cycle,
    sentences,
    labels_to_cover,
    normalized_diagram,
    text_problems,
)
from mermaiddiagramsaiagent.eval.flowchart import parse_flowchart
from mermaiddiagramsaiagent.synth.generate import converse, description_request, diagram_request, tag
from mermaiddiagramsaiagent.synth.spec import Spec, make_spec, plan_specs

FLOW = """flowchart TD
    A([Start]) --> B[Przyjmij zgłoszenie]
    B --> C{Czy dane są kompletne?}
    C -->|Tak| D[Zarejestruj zgłoszenie]
    C -->|Nie| E[Poproś o uzupełnienie]
    E --> B
    D --> F[Wyślij potwierdzenie]
    F --> Z([Koniec])"""
FLOW_SPEC = Spec("synth-train-flow-00001", "flowchart", "medium", "urząd gminy", "natural", "ja",
                 nodes=(5, 12), decisions=(1, 2), loop=True)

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
SEQ_SPEC = Spec("synth-train-seq-00002", "sequenceDiagram", "medium", "sklep internetowy", "brief", "my",
                participants=(2, 4), messages=(5, 14), blocks=(1, 1))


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
    problems = diagram_problems(FLOW, replace(FLOW_SPEC, decisions=(2, 2), nodes=(9, 12)))
    assert any("7 nodes" in p for p in problems)
    assert any("1 decisions" in p for p in problems)


def test_flowchart_loop_is_required_only_when_asked():
    assert has_cycle(parse_flowchart(FLOW))
    assert diagram_problems(FLOW, replace(FLOW_SPEC, loop=False)) == []
    straight = FLOW.replace("    E --> B\n", "    E --> Z\n")
    assert any("return to an earlier step is required" in p for p in diagram_problems(straight, FLOW_SPEC))


def test_flowchart_logic_defects_are_rejected():
    one_branch = FLOW.replace("    C -->|Nie| E[Poproś o uzupełnienie]\n    E --> B\n", "")
    assert any("without exactly two branches (Tak and Nie): C" in p for p in diagram_problems(one_branch, FLOW_SPEC))
    dead_end = FLOW.replace("    E --> B\n", "")
    assert any("lead nowhere" in p and p.endswith(": E") for p in diagram_problems(dead_end, FLOW_SPEC))
    wrong_labels = FLOW.replace("|Nie|", "|Brak|")
    assert any("|Tak| and |Nie|: C" in p for p in diagram_problems(wrong_labels, FLOW_SPEC))
    unreachable = FLOW + "\n    X[Zapomniany krok] --> Z"
    assert any("not reachable" in p for p in diagram_problems(unreachable, FLOW_SPEC))


def test_wrong_type_is_rejected():
    assert diagram_problems(SEQ, FLOW_SPEC) == ["the diagram starts with 'sequenceDiagram', expected flowchart"]


def test_good_sequence_passes():
    assert diagram_problems(SEQ, SEQ_SPEC) == []


def test_sequence_counts_are_checked():
    problems = diagram_problems(SEQ, replace(SEQ_SPEC, participants=(4, 5), blocks=(2, 3), loop=True))
    assert any("3 participants" in p for p in problems)
    assert any("1 blocks" in p for p in problems)
    assert any("`loop` block" in p for p in problems)


def test_idle_participant_is_rejected():
    code = SEQ.replace("participant P as Płatności", "participant P as Płatności\n    participant B as Bank")
    assert any("send and receive nothing" in p for p in diagram_problems(code, replace(SEQ_SPEC, participants=(4, 4))))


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
    scores = coverage(["Przyjmij zgłoszenie", "Zarejestruj wniosek", "Wyślij potwierdzenie"], description, fake_embed)
    assert scores["Przyjmij zgłoszenie"] == 1.0
    assert 0 < scores["Zarejestruj wniosek"] < 1
    assert scores["Wyślij potwierdzenie"] == pytest.approx(0.0, abs=1e-3)
    assert coverage_problems(scores, 0.3) == ["the description does not mention: Wyślij potwierdzenie"]


def test_coverage_accepts_inflected_words():
    scores = coverage(["Zapisz dane przesyłki"], "Kurier zapisuje dane tej przesyłki.", fake_embed)
    assert scores["Zapisz dane przesyłki"] == 1.0


def test_invented_condition_is_rejected():
    linear = "flowchart TD\n    A([Start]) --> B[Sprawdź paczkomat]\n    B --> Z([Koniec])"
    assert condition_problems(linear, "Sprawdzam, czy paczkomat działa.") == []  # "czy" alone is a plain step
    assert condition_problems(linear, "Jeśli paczkomat jest wolny, sprawdzam go.")


def test_lost_condition_and_repetition_are_rejected():
    assert condition_problems(FLOW, "Jeśli dane są kompletne, rejestruję; jeśli nie, wracam.") == []
    assert "states only 0" in condition_problems(FLOW, "Przyjmuję, rejestruję i wysyłam.")[0]
    assert "repeats steps" in condition_problems(FLOW, "Jeśli dane są kompletne, rejestruję.")[0]
    assert condition_problems(SEQ, "Jeśli płatność przyjęta, sklep potwierdza.") == []
    assert condition_problems(SEQ, "Sklep pobiera opłatę i potwierdza.")


def test_fix_slips_repairs_branch_labels():
    assert fix_slips("    C --Tak| --> D\n    C -- |Nie| --> B") == "    C -->|Tak| D\n    C -->|Nie| B"
    assert fix_slips(FLOW) == FLOW


def test_coverage_uses_clauses_and_short_stems():
    one_sentence = "Ja zgłaszam potrzebę wdrożenia, menadżer przygotowuje środowisko, system odpowiada."
    assert coverage(["Zgłoś potrzebę wdrożenia"], one_sentence, fake_embed)["Zgłoś potrzebę wdrożenia"] == 1.0
    assert "menadżer przygotowuje środowisko" in sentences(one_sentence)


def test_text_problems():
    assert text_problems("Zwykły opis procesu.") == []
    assert text_problems("- krok pierwszy") == ["the text contains a list"]
    assert text_problems("Narysuj flowchart") == ["the text mentions Mermaid or the refusal string"]
    assert text_problems("  ") == ["the text is empty"]


# --- prompts ----------------------------------------------------------------------------------------


def test_diagram_request_lists_parameters_and_used_titles():
    request = diagram_request(FLOW_SPEC, ["Wydanie dowodu"])
    assert "Decisions: 1-2" in request and "required" in request and "- Wydanie dowodu" in request
    assert "Participants: 2-4" in diagram_request(SEQ_SPEC, [])


def test_description_request_lists_texts_to_mention():
    request = description_request(FLOW_SPEC, FLOW, labels_to_cover(FLOW))
    assert "Voice: ja" in request and "- Poproś o uzupełnienie" in request


class FakeGenerator:
    """Answers from a list; records the conversations it was sent."""

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def ask(self, prompt, messages, seed):
        self.calls.append(list(messages))
        return self.answers.pop(0)


def test_converse_sends_problems_back_in_the_same_conversation():
    generator = FakeGenerator(["<t>zły</t>", "<t>dobry</t>"])
    check = lambda answer: (tag(answer, "t"), [] if tag(answer, "t") == "dobry" else ["za zły"])
    result, problems, _, calls = converse(generator, "x", "prośba", 0, check)
    assert (result, problems, calls) == ("dobry", [], 2)
    second = generator.calls[1]
    assert [m["role"] for m in second] == ["user", "assistant", "user"] and "za zły" in second[2]["content"]


def test_converse_gives_up_after_the_last_attempt():
    generator = FakeGenerator(["<t>zły</t>"] * 10)
    result, problems, answer, calls = converse(generator, "x", "prośba", 0, lambda a: (None, ["nadal źle"]))
    assert result is None and problems == ["nadal źle"] and calls == len(generator.calls) == 4


def test_tag():
    assert tag("x <title> Nazwa </title> y", "title") == "Nazwa"
    assert tag("no tags", "title") == ""


def test_main_stops_starting_records_after_the_time_limit(tmp_path, monkeypatch):
    """With a time limit of zero only the records already running finish; the output files stay valid."""
    import sys
    import time as time_module

    from mermaiddiagramsaiagent.data.jsonl import read_jsonl
    from mermaiddiagramsaiagent.synth import generate

    def slow_record(generator, embed, spec, used, work_dir, threshold):
        time_module.sleep(0.05)
        record = generate.build_record(spec, f"Proces {spec.id}", "Opis.", FLOW.replace("Koniec", spec.id), "checked")
        return generate.Outcome(spec, record, [], "", 1)

    monkeypatch.setattr(generate, "make_client", lambda: None)
    monkeypatch.setattr(generate, "check_model_available", lambda client, model: None)
    monkeypatch.setattr(generate, "check_mmdc_works", lambda: None)
    monkeypatch.setattr(generate, "make_embedder", lambda client, model: None)
    monkeypatch.setattr(generate, "make_record", slow_record)
    out = tmp_path / "train.jsonl"
    argv = ["synthesize", "--model", "m", "--count", "40", "--out", str(out), "--workers", "2", "--max-minutes", "0"]
    monkeypatch.setattr(sys, "argv", argv)
    generate.main()
    kept = read_jsonl(out)
    assert 1 <= len(kept) <= 3  # the first result arrives after the limit; at most the running ones finish
    assert all(record["split"] == "train" and record["license"] == "Apache-2.0" for record in kept)


def example(record_id: str, diagram_type: str = "flowchart", node: float = 1.0, edge: float = 1.0, **score) -> dict:
    base = {"type_ok": True, "renders": True, "refusal_ok": None, "node": {"f1": node}, "edge": {"f1": edge}}
    return {"id": record_id, "diagram_type": diagram_type, "score": {**base, **score}}


def test_round_trip_filter():
    from mermaiddiagramsaiagent.synth.verify import filter_records

    records = [
        {"id": i, "diagram_type": t, "notes": "n"}
        for i, t in [("a", "flowchart"), ("b", "flowchart"), ("c", "sequenceDiagram"), ("d", "none"), ("e", "flowchart"),
                     ("f", "flowchart")]
    ]
    examples = [
        example("a"),
        example("b", edge=0.5),
        example("c", "sequenceDiagram", type_ok=False),
        example("d", "none", refusal_ok=True),
        example("e", renders=False),
    ]
    kept, report = filter_records(records, examples, 0.85, 0.75)
    assert [r["id"] for r in kept] == ["a", "d"]
    assert report["records_detail"]["b"]["verdict"] == "edge_f1 below threshold"
    assert report["records_detail"]["c"]["verdict"] == "redrawn as another diagram type"
    assert report["records_detail"]["e"]["verdict"] == "redrawn diagram does not render"
    assert report["records_detail"]["f"]["verdict"] == "not evaluated"
    assert "round trip node_f1 1.0" in kept[0]["notes"]
