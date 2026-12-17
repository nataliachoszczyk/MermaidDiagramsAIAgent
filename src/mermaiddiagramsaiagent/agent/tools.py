"""The tools of the agent: their schemas for the model and their Python implementation."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from mermaiddiagramsaiagent.agent.gate import rejection
from mermaiddiagramsaiagent.agent.lint import lint
from mermaiddiagramsaiagent.eval.output import normalize_output

# (system prompt, user message) -> answer text
Ask = Callable[[str, str], str]
# code -> error message, "" if it renders
Render = Callable[[str], str]


def schema(name: str, description: str, parameters: dict[str, str] | None = None) -> dict[str, Any]:
    """An OpenAI tool definition; every parameter is a required string."""
    properties = {key: {"type": "string", "description": text} for key, text in (parameters or {}).items()}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(properties)},
        },
    }


TOOL_SCHEMAS = [
    schema("render", "Check that the current diagram renders; returns the syntax error if not."),
    schema("lint", "Find structural problems of the current diagram."),
    schema("compare", "Compare the current diagram with the description; lists what is missing or wrong."),
    schema("edit", "Change the current diagram.", {"instruction": "what to change, naming the nodes"}),
    schema("finish", "Return the current diagram and stop."),
]


@dataclass
class Toolbox:
    """The state of one repair: the description, the current diagram and the last version that rendered."""

    description: str
    code: str
    render_code: Render
    ask: Ask
    compare_prompt: str
    edit_prompt: str
    check_step: bool = True
    edit_gate: bool = False
    steps_check: Callable[[str, str], str] | None = None  # (code, listed steps) -> report; replaces the judge
    rendering_code: str | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.render()

    def render(self) -> str:
        error = self.render_code(self.code)
        if not error:
            self.rendering_code = self.code
        return f"render error: {error}" if error else "OK, the diagram renders."

    def lint(self) -> str:
        return "\n".join(lint(self.code, self.check_step)) or "OK, no structural problems."

    def compare(self) -> str:
        if self.steps_check:  # the model sees only the description, so the diagram cannot lead its list
            return self.steps_check(self.code, self.ask(self.compare_prompt, self.description))
        return self.ask(self.compare_prompt, self._context()).strip()

    def edit(self, instruction: str) -> str:
        answer = normalize_output(self.ask(self.edit_prompt, f"{self._context()}\n\nInstruction:\n{instruction}")).code
        if not answer or answer == self.code:
            return "The diagram did not change."
        if self.edit_gate and (reason := rejection(self.code, answer, instruction, self.check_step)):
            return f"The edit was rejected: {reason}. The diagram did not change."
        self.code = answer
        status = self.render()
        return f"{status}\nThe diagram is now:\n{self.code}"

    def result(self) -> str:
        """The current diagram, or the last one that rendered if the current one does not."""
        return self.code if self.code == self.rendering_code else self.rendering_code or self.code

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        """Run a tool chosen by the model; a wrong call is answered with a message, not an exception."""
        if name == "edit":
            instruction = arguments.get("instruction")
            if not isinstance(instruction, str) or not instruction.strip():
                return "edit needs a non-empty string argument `instruction`."
            return self.edit(instruction)
        if name in ("render", "lint", "compare"):
            return getattr(self, name)()
        return f"unknown tool {name!r}"

    def _context(self) -> str:
        return f"Description:\n{self.description}\n\nDiagram:\n{self.code}"
