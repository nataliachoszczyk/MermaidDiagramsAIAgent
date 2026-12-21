import json
from unittest.mock import MagicMock

from openai import InternalServerError

from mermaiddiagramsaiagent.agent.fixes import quote_labels, remove_check_steps
from mermaiddiagramsaiagent.agent.gate import rejection
from mermaiddiagramsaiagent.agent.lint import lint
from mermaiddiagramsaiagent.agent.loop import run_fixed, run_model
from mermaiddiagramsaiagent.agent.run import AgentSettings, make_chat
from mermaiddiagramsaiagent.agent.steps import compare_steps
from mermaiddiagramsaiagent.agent.tools import Toolbox
from mermaiddiagramsaiagent.eval.flowchart import parse_flowchart

CHECK = """flowchart TD
    S([Start]) --> B[Sprawdź e-mail]
    B --> C{Czy e-mail dotarł?}
    C -->|Tak| K([Koniec])
    C -->|Nie| S"""
CLEAN = """flowchart TD
    S([Start]) --> C{Czy e-mail dotarł?}
    C -->|Tak| K([Koniec])
    C -->|Nie| S"""


def toolbox(code: str = CHECK, answer: str = CLEAN) -> Toolbox:
    return Toolbox(
        description="opis",
        code=code,
        render_code=lambda diagram: "parse error" if "BROKEN" in diagram else "",
        ask=lambda system, user: answer,
        compare_prompt="compare",
        edit_prompt="edit",
    )


def chat_of(*calls: tuple[str, dict]):
    replies = iter(calls)

    def chat(messages):
        name, arguments = next(replies)
        return {"content": "", "tool_calls": [{"id": "1", "name": name, "arguments": json.dumps(arguments)}]}

    return chat


def test_lint_reports_check_step_only_when_asked():
    assert "B" in lint(CHECK)[0]
    assert lint(CHECK, check_step=False) == []
    assert lint(CLEAN) == []


def test_lint_keeps_check_step_that_the_decision_returns_to():
    assert lint(CHECK.replace("C -->|Nie| S", "C -->|Nie| B")) == []


def test_lint_finds_dead_end_and_one_branch():
    problems = " ".join(lint("flowchart TD\n    S([Start]) --> C{Czy?}\n    C -->|Tak| D[Krok]"))
    assert "fewer than two branches" in problems
    assert "leads nowhere" in problems


def test_lint_sequence_idle_participant():
    code = "sequenceDiagram\n    participant A\n    participant B\n    participant C\n    A->>B: cześć"
    assert "C" in lint(code)[0]


def test_model_chooses_tools_until_finish():
    box = toolbox()
    trace = run_model(box, chat_of(("lint", {}), ("edit", {"instruction": "usuń B"}), ("finish", {})), "control")
    assert [call["tool"] for call in trace] == ["lint", "edit", "finish"]
    assert box.result() == CLEAN


def test_wrong_calls_are_answered_and_limited():
    box = toolbox()
    trace = run_model(box, chat_of(("draw", {}), ("edit", {})), "control", max_calls=2)
    assert "unknown tool" in trace[0]["result"]
    assert "instruction" in trace[1]["result"]
    assert box.result() == CHECK


def test_answer_without_call_ends_the_loop():
    trace = run_model(toolbox(), lambda messages: {"content": "gotowe", "tool_calls": []}, "control")
    assert trace == [{"tool": "", "arguments": "", "result": "gotowe"}]


def test_broken_edit_falls_back_to_last_rendering_diagram():
    box = toolbox(answer="flowchart TD\n    BROKEN")
    box.edit("popsuj")
    assert box.result() == CHECK


def test_fixed_edits_only_when_there_is_a_problem():
    assert [c["tool"] for c in run_fixed(toolbox())] == ["render", "lint", "edit"]
    assert [c["tool"] for c in run_fixed(toolbox(code=CLEAN))] == ["render", "lint"]


def test_kaggle_eval_finds_the_agent_models():
    from mermaiddiagramsaiagent.kaggle_eval import agent_models

    assert agent_models(["--agent", "model", "--controller", "a", "--editor", "b"]) == ["a", "b"]
    assert agent_models(["--sample", "5"]) == []


def test_quote_labels_only_touches_labels_with_brackets():
    code = "flowchart TD\n    A([Start]) --> D[Zmień plan (upgrade)]\n    D --> E[(Baza)]"
    assert quote_labels(code) == 'flowchart TD\n    A([Start]) --> D["Zmień plan (upgrade)"]\n    D --> E[(Baza)]'


def test_remove_check_steps_reconnects_predecessors():
    chart = parse_flowchart(remove_check_steps(CHECK))
    assert list(chart.nodes) == ["S", "C", "K"]
    assert {(e.src, e.dst, e.label) for e in chart.edges} == {("S", "C", ""), ("C", "K", "Tak"), ("C", "S", "Nie")}
    assert remove_check_steps(CLEAN) == CLEAN


def test_gate_refuses_removals_that_were_not_named():
    assert rejection(CHECK, CLEAN, "remove node B and connect S to C") == ""
    assert "B" in rejection(CHECK, CLEAN, "rename node K")
    lost_edge = CHECK.replace("\n    C -->|Nie| S", "")
    assert "C -> S" in rejection(CHECK, lost_edge, "rename node K")


def test_rejected_edit_keeps_the_diagram():
    box = toolbox()
    box.edit_gate = True
    assert "rejected" in box.edit("rename node K")
    assert box.code == CHECK


def test_compare_steps_reports_missing_and_extra():
    def embed(texts):
        return [[1.0, 0.0, 0.0] if "e-mail" in text else [0.0, 1.0, 0.0] if "Zapł" in text else [0.0, 0.0, 1.0]
                for text in texts]

    report = compare_steps(CLEAN, "- Czy e-mail dotarł?\n- Zapłać", embed)
    assert report == "missing from the diagram: Zapłać"


def test_cut_off_tool_call_ends_the_loop():
    client = MagicMock()
    error = InternalServerError("invalid tool call arguments", response=MagicMock(), body=None)
    client.chat.completions.create.side_effect = error
    settings = AgentSettings("model", "c", "e", 4, 100, True, False)
    assert make_chat(client, settings)([]) == {"content": "invalid tool call arguments", "tool_calls": []}
