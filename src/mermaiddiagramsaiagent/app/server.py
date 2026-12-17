"""Demo page on this computer: write a description, choose a model, see the diagram and the agent's steps.

    uv run demo                 # then open http://127.0.0.1:8000

The page talks to the models of the server in .env and renders with `mmdc`, like `evaluate`.
"""

import argparse
import base64
import json
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from openai import OpenAI, OpenAIError

from mermaiddiagramsaiagent.agent.loop import DEFAULT_MAX_CALLS
from mermaiddiagramsaiagent.agent.run import PROMPTS, AgentSettings, repair
from mermaiddiagramsaiagent.eval.output import is_refusal, normalize_output
from mermaiddiagramsaiagent.eval.render import check_mmdc_works, render
from mermaiddiagramsaiagent.eval.run import DEFAULT_MAX_TOKENS, SYSTEM_PROMPT_PATH, ask_model
from mermaiddiagramsaiagent.llm import make_client

PAGE = Path(__file__).with_name("index.html")
CONTROLLER = "qwen3:4b-instruct-2507-q8_0"
HYBRID_MODELS = ("qwen3:1.7b", "qwen3:0.6b", "qwen3-1.7b")  # thinking is turned off for them (design.md §4.1)
MAX_REQUEST_BYTES = 20_000


def drawing_models(client: OpenAI) -> list[str]:
    """The server's models without the embedding ones; the controller, the usual base model, comes first."""
    names = sorted(model.id for model in client.models.list() if "bge" not in model.id and "embed" not in model.id)
    return sorted(names, key=lambda name: name != CONTROLLER)


def generate(client: OpenAI, description: str, model: str, mode: str) -> dict[str, Any]:
    """Draw with `model`, optionally repair with the agent, and render the result to SVG."""
    no_think = model.startswith(HYBRID_MODELS)
    system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    raw = ask_model(client, model, system_prompt, DEFAULT_MAX_TOKENS, description, no_think)["raw_output"]
    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        trace: list[dict[str, str]] = []
        if mode != "none":
            settings = AgentSettings(
                mode=mode,
                controller=CONTROLLER,
                editor=CONTROLLER,
                max_calls=DEFAULT_MAX_CALLS,
                max_tokens=DEFAULT_MAX_TOKENS,
                check_step=True,
                no_think=False,
            )
            prompts = {name: path.read_text(encoding="utf-8") for name, path in PROMPTS.items()}
            repaired = repair(client, settings, prompts, description, raw, work_dir, "demo")
            raw, trace = repaired["code"], repaired["trace"]
        code = normalize_output(raw).code
        if is_refusal(code):
            return {"code": code, "refusal": True, "svg": None, "error": "", "trace": trace}
        result = render(code, work_dir, "final")
        svg = base64.b64encode((work_dir / "final.svg").read_bytes()).decode("ascii") if result.ok else None
    return {"code": code, "refusal": False, "svg": svg, "error": result.error, "trace": trace}


def make_handler(client: OpenAI) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/":
                self.reply(HTTPStatus.OK, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/models":
                self.reply_json(HTTPStatus.OK, drawing_models(client))
            else:
                self.reply_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_POST(self) -> None:
            # Only JSON: another web page cannot send it here without a preflight request, which is not answered.
            length = int(self.headers.get("Content-Length") or 0)
            if self.path != "/generate" or self.headers.get_content_type() != "application/json":
                return self.reply_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            if length > MAX_REQUEST_BYTES:
                return self.reply_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "opis jest za długi"})
            try:
                body = json.loads(self.rfile.read(length))
                description, model, mode = body["description"].strip(), body["model"], body["mode"]
                if not description or mode not in ("none", "fixed", "model") or model not in drawing_models(client):
                    raise ValueError
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.reply_json(HTTPStatus.BAD_REQUEST, {"error": "brak opisu albo zły model"})
            try:
                self.reply_json(HTTPStatus.OK, generate(client, description, model, mode))
            except OpenAIError as error:
                self.reply_json(HTTPStatus.BAD_GATEWAY, {"error": f"serwer modeli: {error}"})

        def reply_json(self, status: HTTPStatus, data: Any) -> None:
            self.reply(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

        def reply(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    client = make_client()
    check_mmdc_works()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(client))
    print(f"Open http://127.0.0.1:{args.port}  (Ctrl+C stops)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
