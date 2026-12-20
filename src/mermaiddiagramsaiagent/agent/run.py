"""Connect the agent to the model server: what `evaluate --agent` adds to one answer."""

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import InternalServerError, OpenAI

from mermaiddiagramsaiagent.agent.fixes import quote_labels, remove_check_steps
from mermaiddiagramsaiagent.agent.loop import Chat, run_fixed, run_model
from mermaiddiagramsaiagent.agent.steps import compare_steps
from mermaiddiagramsaiagent.agent.tools import TOOL_SCHEMAS, Ask, Render, Toolbox
from mermaiddiagramsaiagent.eval.metrics import Embedder
from mermaiddiagramsaiagent.eval.output import is_refusal, normalize_output
from mermaiddiagramsaiagent.eval.render import render

PROMPTS = {name: Path(f"prompts/agent_{name}.txt") for name in ("control", "compare", "edit", "steps")}
NO_THINK_BODY = {"reasoning_effort": "none"}


@dataclass(frozen=True)
class AgentSettings:
    mode: str  # "model", "fixed" or "code" (code fixes only, no model)
    controller: str  # chooses the tools
    editor: str  # answers `compare` and `edit`
    max_calls: int
    max_tokens: int
    check_step: bool
    no_think: bool  # for the controller and the editor
    code_fixes: bool = False  # repair by code before the tools
    edit_gate: bool = False
    compare: str = "judge"  # "judge": the editor compares; "steps": it lists steps and the code matches them


def repair(
    client: OpenAI | None,
    settings: AgentSettings,
    prompts: dict[str, str],
    description: str,
    raw_output: str,
    work_dir: Path,
    name: str,
    embed: Embedder | None = None,
) -> dict[str, Any]:
    """Run the agent on a drafted answer. Returns {"code", "trace", "latency_s"}; a refusal is left alone."""
    code = normalize_output(raw_output).code
    if is_refusal(code):
        return {"code": raw_output, "trace": [], "latency_s": 0.0}
    started = time.perf_counter()

    def render_code(diagram: str) -> str:
        rendered = render(diagram, work_dir, f"{name}-agent")
        return "" if rendered.ok else rendered.error[:500]

    fixed_code, trace = code, []
    if settings.code_fixes or settings.mode == "code":
        fixed_code, trace = fix_by_code(code, settings.check_step, render_code)
    steps = settings.compare == "steps"
    toolbox = Toolbox(
        description=description,
        code=fixed_code,
        render_code=render_code,
        ask=make_ask(client, settings),
        compare_prompt=prompts.get("steps" if steps else "compare", ""),
        edit_prompt=prompts.get("edit", ""),
        check_step=settings.check_step,
        edit_gate=settings.edit_gate,
        steps_check=(lambda diagram, listed: compare_steps(diagram, listed, embed)) if steps else None,
    )
    if settings.mode == "fixed":
        trace += run_fixed(toolbox)
    elif settings.mode == "model":
        trace += run_model(toolbox, make_chat(client, settings), prompts["control"], settings.max_calls)
    result = toolbox.result()
    return {
        "code": raw_output if result == code else result,  # unchanged: keep the fences of the draft in the score
        "trace": trace,
        "latency_s": round(time.perf_counter() - started, 2),
    }


def fix_by_code(code: str, check_step: bool, render_code: Render) -> tuple[str, list[dict[str, str]]]:
    """Quote labels if the diagram does not render, then drop repeated check steps (unless `check_step` is off).
    A change that does not render is not kept."""
    trace = []
    if render_code(code) and not render_code(quoted := quote_labels(code)):
        code = quoted
        trace.append({"tool": "quote_labels", "arguments": "", "result": code})
    if check_step and (shorter := remove_check_steps(code)) != code and not render_code(shorter):
        code = shorter
        trace.append({"tool": "remove_check_steps", "arguments": "", "result": code})
    return code, trace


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
        try:
            response = client.chat.completions.create(
                **request(settings, settings.controller, messages), tools=TOOL_SCHEMAS
            )
        except InternalServerError as error:
            if "invalid tool call" not in str(error):
                raise
            # Ollama answers 500 if the arguments of a call are cut off: end the loop, keep the diagram
            return {"content": str(error), "tool_calls": []}
        message = response.choices[0].message
        calls = [
            {"id": call.id, "name": call.function.name, "arguments": call.function.arguments}
            for call in message.tool_calls or []
        ]
        return {"content": message.content or "", "tool_calls": calls}

    return chat
