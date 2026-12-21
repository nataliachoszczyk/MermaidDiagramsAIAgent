"""The two ways of using the tools: the model chooses them (`model`), or the code does (`fixed`)."""

import json
from collections.abc import Callable
from typing import Any

from mermaiddiagramsaiagent.agent.tools import Toolbox

DEFAULT_MAX_CALLS = 4

# messages -> assistant message as a dict: {"content": str, "tool_calls": [{"id", "name", "arguments"}]}
Chat = Callable[[list[dict[str, Any]]], dict[str, Any]]


def run_model(toolbox: Toolbox, chat: Chat, system_prompt: str, max_calls: int = DEFAULT_MAX_CALLS) -> list[dict[str, str]]:
    """The model chooses the tools until it calls `finish`, answers without a call or uses up `max_calls`.
    Returns the trace of calls; the diagram is in the toolbox."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Description:\n{toolbox.description}\n\nDiagram:\n{toolbox.code}"},
    ]
    trace: list[dict[str, str]] = []
    while len(trace) < max_calls:
        reply = chat(messages)
        calls = reply.get("tool_calls") or []
        if not calls:
            trace.append({"tool": "", "arguments": "", "result": reply.get("content") or ""})
            break
        call = calls[0]  # one call at a time, so that the next choice sees its result
        arguments = parse_arguments(call["arguments"])
        if call["name"] == "finish":
            trace.append({"tool": "finish", "arguments": "", "result": ""})
            break
        result = toolbox.call(call["name"], arguments)
        trace.append({"tool": call["name"], "arguments": call["arguments"], "result": result})
        messages.append({
            "role": "assistant",
            "content": reply.get("content") or "",
            "tool_calls": [{
                "id": call["id"],
                "type": "function",
                "function": {"name": call["name"], "arguments": call["arguments"]},
            }],
        })
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
    return trace


def run_fixed(toolbox: Toolbox) -> list[dict[str, str]]:
    """The baseline without any choice by a model: render, lint, and one edit if they report a problem."""
    rendered, problems = toolbox.render(), toolbox.lint()
    trace = [
        {"tool": "render", "arguments": "", "result": rendered},
        {"tool": "lint", "arguments": "", "result": problems},
    ]
    found = [text for text in (rendered, problems) if not text.startswith("OK")]
    if found:
        instruction = "Fix these problems:\n" + "\n".join(found)
        arguments = json.dumps({"instruction": instruction}, ensure_ascii=False)
        trace.append({"tool": "edit", "arguments": arguments, "result": toolbox.edit(instruction)})
    return trace


def parse_arguments(raw: str) -> dict[str, Any]:
    try:
        arguments = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return arguments if isinstance(arguments, dict) else {}
