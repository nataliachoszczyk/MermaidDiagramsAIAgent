"""Connect the agent to the model server: what `evaluate --agent` adds to one answer."""

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI

from mermaiddiagramsaiagent.agent.loop import Chat, run_fixed, run_model
from mermaiddiagramsaiagent.agent.tools import TOOL_SCHEMAS, Ask, Toolbox
from mermaiddiagramsaiagent.eval.output import is_refusal, normalize_output
from mermaiddiagramsaiagent.eval.render import render

PROMPTS = {name: Path(f"prompts/agent_{name}.txt") for name in ("control", "compare", "edit")}
NO_THINK_BODY = {"reasoning_effort": "none"}


@dataclass(frozen=True)
class AgentSettings:
    mode: str  # "model" or "fixed"
    controller: str  # chooses the tools
    editor: str  # answers `compare` and `edit`
    max_calls: int
    max_tokens: int
    check_step: bool
    no_think: bool  # for the controller and the editor


def repair(
    client: OpenAI,
    settings: AgentSettings,
    prompts: dict[str, str],
    description: str,
    raw_output: str,
    work_dir: Path,
    name: str,
) -> dict[str, Any]:
    """Run the agent on a drafted answer. Returns {"code", "trace", "latency_s"}; a refusal is left alone."""
    code = normalize_output(raw_output).code
    if is_refusal(code):
        return {"code": raw_output, "trace": [], "latency_s": 0.0}
    started = time.perf_counter()
    toolbox = Toolbox(
        description=description,
        code=code,
        render_code=lambda diagram: "" if (r := render(diagram, work_dir, f"{name}-agent")).ok else r.error[:500],
        ask=make_ask(client, settings),
        compare_prompt=prompts["compare"],
        edit_prompt=prompts["edit"],
        check_step=settings.check_step,
    )
    if settings.mode == "fixed":
        trace = run_fixed(toolbox)
    else:
        trace = run_model(toolbox, make_chat(client, settings), prompts["control"], settings.max_calls)
    result = toolbox.result()
    return {
        "code": raw_output if result == code else result,  # unchanged: keep the fences of the draft in the score
        "trace": trace,
        "latency_s": round(time.perf_counter() - started, 2),
    }


def request(settings: AgentSettings, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "model": model,
        "messages": messages,
        "max_tokens": settings.max_tokens,
        "temperature": 0.0,
        "seed": 0,
        "extra_body": NO_THINK_BODY if settings.no_think else None,
    }


def make_ask(client: OpenAI, settings: AgentSettings) -> Ask:
    def ask(system_prompt: str, user: str) -> str:
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}]
        response = client.chat.completions.create(**request(settings, settings.editor, messages))
        return response.choices[0].message.content or ""

    return ask


def make_chat(client: OpenAI, settings: AgentSettings) -> Chat:
    def chat(messages: list[dict[str, Any]]) -> dict[str, Any]:
        response = client.chat.completions.create(
            **request(settings, settings.controller, messages), tools=TOOL_SCHEMAS
        )
        message = response.choices[0].message
        calls = [
            {"id": call.id, "name": call.function.name, "arguments": call.function.arguments}
            for call in message.tool_calls or []
        ]
        return {"content": message.content or "", "tool_calls": calls}

    return chat
