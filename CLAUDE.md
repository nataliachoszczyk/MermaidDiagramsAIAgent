# Polish process description → Mermaid diagram (LoRA fine-tuning)

Semester project for the LLM engineering course. We fine-tune a small open model (~4B, optionally 9B) with LoRA
so that it turns a Polish description of a process into valid Mermaid code (`flowchart`, `sequenceDiagram`).
Improvement is measured against the same base model with zero-shot and few-shot prompting.

Specification (data formats, metrics, training setup, open decisions): `docs/design.md`. Read it before
changing data, evaluation or training code, and update it when a decision changes.

## Repository layout
Package: `src/mermaiddiagramsaiagent/`. Items marked *(planned)* do not exist yet.
- `data/README.md` – sources, licenses, attribution and how each data file was made
- `data/raw/` – public source datasets, downloaded at pinned revisions (gitignored)
- `data/pilot/` – 22 diagrams from the RonnieAllen `test` split for checking the pipeline; not for reported numbers:
  - `pilot_en.jsonl` – one-line prompts as descriptions, so node/edge F1 on it is meaningless
  - `pilot_en_described.jsonl` – English step-by-step descriptions
  - `pilot_pl.jsonl` – Polish labels and descriptions; the main pilot until the golden set exists
- `data/golden/` – test set, JSONL in the `docs/design.md` §2.2 format *(planned)*
- `data/shots/shots_pl.jsonl` – 3 few-shot examples outside the golden set (temporary, until `val` exists; §4.1)
- `data/synthetic/` – generated training and validation data *(planned)*
- `prompts/system.txt` – system prompt shared by every model and stage
- `prompts/describe.txt` – prompt for generating descriptions from diagrams (`uv run describe`)
- `prompts/golden.txt` – prompt for translating a source diagram and describing it (`uv run build-golden`)
- `src/mermaiddiagramsaiagent/data/` – dataset definitions (`sources.py`), download, raw-data report, pilot builder,
  golden builder, JSONL I/O
- `src/mermaiddiagramsaiagent/eval/` – output normalization, rendering (`mmdc`), flowchart parser, metrics, evaluation runner
- `prompts/synth_diagram.txt`, `synth_describe.txt`, `synth_refusal.txt` – prompts of `uv run synthesize`
- `src/mermaiddiagramsaiagent/synth/` – data synthesis: specification → diagram → filters → description → coverage check
- `src/mermaiddiagramsaiagent/train/` – LoRA training and export
- `src/mermaiddiagramsaiagent/agent/` – E3 agent: tools, lint rules and the tool loop (`docs/design.md` §6.1);
  prompts in `prompts/agent_*.txt`
- `src/mermaiddiagramsaiagent/report/` – charts of the stage reports, drawn from run files (`docs/img/`)
- `src/mermaiddiagramsaiagent/app/` – local demo page (`uv run demo`)
- `tests/` – pytest; tests that need `data/raw/` are skipped when it has not been downloaded
- `results/` – one file per evaluation run, including the full config
- `jobs/` – Kaggle jobs: `JOBS.md` (list and status) and one folder per job in `runs/` (see `KAGGLE.md`)

## Setup (once)
- `uv sync`
- Mermaid CLI (`mmdc`) on `PATH`. If it fails with "Could not find chrome-headless-shell", install the browser
  with the Puppeteer bundled in mermaid-cli: run `node install.mjs` in
  `<mermaid-cli install dir>/node_modules/puppeteer`. `report-raw` and `evaluate` check `mmdc` before running.
  In a container (root) Chromium needs `--no-sandbox`: put `{"args": ["--no-sandbox"]}` in a JSON file and set
  `MMDC_PUPPETEER_CONFIG` to its path.
- Copy `.env.example` to `.env` (inference server URL; the API key is a dummy for Ollama).
- Base model: `ollama pull qwen3:4b-instruct-2507-q8_0`
- Embedding model for node matching in `evaluate`: `ollama pull bge-m3`

## Commands
- Run anything: `uv run <command>` (entry points defined in `pyproject.toml`)
- `uv run download-raw` – download the raw datasets into `data/raw/`
- `uv run report-raw` – record counts, fields, diagram types and `mmdc` render check → `data/raw/report.json`
- `uv run build-pilot` – build `data/pilot/pilot_en.jsonl`
- `uv run describe --data <jsonl> --model <name> --language <lang> [--no-think]` – replace descriptions with
  step-by-step ones generated from `expected_mermaid` → `<stem>_described.jsonl`; read every one afterwards
- `uv run build-golden --model <name> [--kaggle-proxy] [--flowcharts N] [--sequences N] [--out <jsonl>]` – generated
  part of the golden set: Polish texts and a description for chosen source diagrams, structure and `mmdc` checked;
  keeps records already in the output file; read every record afterwards. `--kaggle-proxy`: see `KAGGLE.md` §9
- `uv run evaluate --model <name> --data <jsonl> [--limit N] [--sample N] [--ids a,b] [--matching exact] [--no-think]
  [--setting few-shot --shots <jsonl> [--k 3]] [--kaggle-proxy] [--replay <run file>]` –
  evaluate a model, save the run to `results/`; nodes are matched by label embeddings unless `--matching exact`; `--sample N`
  takes N records from every diagram type (fixed seed) and `--ids` the named records, for smoke tests; `--no-think` turns thinking off
  (needed for hybrid models such as `qwen3:1.7b`, so that they answer like the instruct base model); `--kaggle-proxy`
  evaluates a hosted model of the Kaggle Model Proxy, embeddings stay in Ollama; `--replay` scores the answers of an earlier
  run file instead of calling the model (`KAGGLE.md` §9)
  `--agent model|fixed [--controller <name>] [--editor <name>] [--max-calls N] [--no-check-step]` repairs every answer
  with tools before scoring it (E3); with `--replay` the drafts come from that run and the drawing model is not needed.
  `--agent code` repairs by code only (no model); `--code-fixes`, `--edit-gate`, `--compare steps` are the options of
  `docs/design.md` §6.1
- `uv run kaggle-eval --model <name> --data <jsonl> --out <dir> [--replay <run file>] [-- <evaluate arguments>]` – only inside
  a Kaggle kernel: installs Node, `mmdc` and Ollama, pulls the models, runs `evaluate`, copies the run file to `<dir>`
- `uv run synthesize --model <name> --count N --out <jsonl> [--split train|val] [--seed S] [--workers W] [--no-think]` – synthetic
  training or validation records (`docs/design.md` §3); Ollama only, never the Kaggle proxy; rejected records go to
  `<stem>_rejected.jsonl`; keeps records already in the output file; read a sample afterwards
- `uv run --group report e2-charts` – charts of `docs/raport_e2.md` from the run files in `jobs/runs/` → `docs/img/e2/`
- `uv run demo [--port 8000] [--model <name>] [--no-browser]` – local page: description, model, optional agent →
  rendered diagram and agent steps; first pulls whatever Ollama lacks of the fine-tuned model
  (`hf.co/mkan1ewski/mermaid-qwen3-4b-lora-2000:Q8_0`, offered first) and the base model (agent), then opens the
  browser; without `.env` it uses the local Ollama
- `uv run --group export install-model --adapter <HF repo id | adapter folder> --name <ollama name> [--revision R]` –
  install a fine-tuned LoRA model into the local Ollama exactly as it was evaluated: merge into the base weights
  named in `adapter_config.json`, GGUF q8_0, chat template of the Ollama base (`docs/design.md` §5);
  `prompts/system.txt` becomes the model's default system prompt, so a bare `ollama run` answers with Mermaid. CPU only, about
  8 GB download and 16 GB RAM for the 4B model; the Ollama base model must be pulled. 1.7B names start with `qwen3-1.7b`
- `uv run pytest` – tests
- Render a single diagram: `mmdc -i diagram.mmd -o out.svg`

## Rules
- **The golden set never goes into training or validation data.** Synthetic data is deduplicated against it.
- **Never change expected outputs in the golden set to match model output.** Fix an entry only if the reference
  itself is wrong, and explain why in the commit message.
- Evaluation always runs at temperature 0; every result is saved with model name/version, prompt and date.
- Change one thing at a time when comparing runs; all stages use the same golden set.
- Every diagram (reference or training example) must render with `mmdc`.
- Training data is generated with a local open model whose license allows training on its outputs.
- No personal data anywhere in the data.

## Code conventions
- Python, managed with `uv`. Type hints, small functions, tests for the metric code.
- **Platform-agnostic:** must run on macOS, Linux and Windows. Use `pathlib`, no shell-specific scripts
  (entry points via `pyproject.toml` instead of Makefiles or bash), no hard-coded paths.
- Inference goes through the OpenAI-compatible API (Ollama locally, `base_url` from `.env`), never a vendor-specific SDK in core code.
- Training backend is selectable in config: MLX (`mlx-lm`) on Apple Silicon, PEFT/Unsloth on NVIDIA GPUs (e.g. Colab).
  Shared code (data loading, formatting, evaluation) must not depend on either backend.
- Code, comments and docs in English; data content (descriptions, diagram labels) in Polish. The only exceptions
  are the English pilot files in `data/pilot/`.

## Mermaid conventions
- Model output must be bare Mermaid code. If it arrives wrapped in ```mermaid fences, strip them and record it
  in the "Mermaid only" metric.
- Keywords are lowercase (`flowchart`, `class`); labels with special characters go in double quotes;
  never use `end` as a node id.
