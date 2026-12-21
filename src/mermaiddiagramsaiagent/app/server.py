"""Demo page on this computer: write a description, choose a model, see the diagram and the agent's steps.

    uv run demo                 # then open http://127.0.0.1:8000

The page talks to the models of the server in .env (without .env: the local Ollama) and renders with `mmdc`, like
`evaluate`. The first start pulls what the page needs (the fine-tuned model of E2, offered first, and the base model,
which is the agent's controller and editor) with progress in the terminal, then opens the page in the browser.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import tempfile
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import APIConnectionError, OpenAI, OpenAIError

from mermaiddiagramsaiagent.agent.loop import DEFAULT_MAX_CALLS
from mermaiddiagramsaiagent.agent.run import PROMPTS, AgentSettings, repair
from mermaiddiagramsaiagent.eval.output import is_refusal, normalize_output
from mermaiddiagramsaiagent.eval.render import check_mmdc_works, render
from mermaiddiagramsaiagent.eval.run import DEFAULT_MAX_TOKENS, SYSTEM_PROMPT_PATH, ask_model
from mermaiddiagramsaiagent.llm import make_client

PAGE = Path(__file__).with_name("index.html")
CONTROLLER = "qwen3:4b-instruct-2507-q8_0"
FINE_TUNED = "hf.co/mkan1ewski/mermaid-qwen3-4b-lora-2000:Q8_0"  # 4B LoRA 2000 of E2 (README.md)
LOCAL_OLLAMA = {"OPENAI_BASE_URL": "http://localhost:11434/v1", "OPENAI_API_KEY": "ollama"}
HYBRID_MODELS = ("qwen3:1.7b", "qwen3:0.6b", "qwen3-1.7b")  # thinking is turned off for them (design.md §4.1)
MAX_REQUEST_BYTES = 20_000


def drawing_models(client: OpenAI, first: str = FINE_TUNED) -> list[str]:
    """The server's models without the embedding ones: `first` (the fine-tuned model), then the base model."""
    names = sorted(model.id for model in client.models.list() if "bge" not in model.id and "embed" not in model.id)
    return sorted(names, key=lambda name: (name != first, name != CONTROLLER))


def missing_models(client: OpenAI, needed: list[str]) -> list[str]:
    try:
        available = {m.id for m in client.models.list()}
    except APIConnectionError:
        raise SystemExit(f"No model server at {client.base_url}: start Ollama (https://ollama.com) and try again.") from None
    return [model for model in dict.fromkeys(needed) if model not in available]


def pull_models(models: list[str]) -> None:
    """Pull with the Ollama CLI, which shows its own progress bar."""
    ollama = shutil.which("ollama")
    if not ollama:
        raise SystemExit("Models are missing and the ollama command is not on PATH: " + ", ".join(models))
    print(f"First start: downloading {len(models)} model(s), about 4.3 GB each. This happens only once;"
          " the page opens when it is done.", flush=True)
    for number, model in enumerate(models, start=1):
        print(f"\n[{number}/{len(models)}] {model}", flush=True)
        subprocess.run([ollama, "pull", model], check=True)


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


def make_handler(client: OpenAI, first: str = FINE_TUNED) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/":
                self.reply(HTTPStatus.OK, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/models":
                self.reply_json(HTTPStatus.OK, drawing_models(client, first))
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
    parser.add_argument("--model", default=FINE_TUNED, help="drawing model offered first; pulled if missing")
    parser.add_argument("--no-browser", action="store_true", help="do not open the page in the browser")
    args = parser.parse_args()
    load_dotenv()
    for key, value in LOCAL_OLLAMA.items():
        os.environ.setdefault(key, value)
    client = make_client()
    check_mmdc_works()
    if missing := missing_models(client, [args.model, CONTROLLER]):
        pull_models(missing)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(client, args.model))
    url = f"http://127.0.0.1:{args.port}"
    print(f"\nReady: {url}  (Ctrl+C stops)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)  # the socket is bound, so the request waits for serve_forever
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
