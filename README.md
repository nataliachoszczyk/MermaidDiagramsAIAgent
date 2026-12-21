# Polish process description → Mermaid diagram

A small open model (Qwen3 4B) fine-tuned with LoRA turns a Polish description of a process into Mermaid code
(`flowchart` or `sequenceDiagram`), or answers `BRAK_PROCESU` when the text does not describe a process.

## Results

Golden set: 125 diagrams and 5 out-of-scope texts, never used for training; temperature 0. Node F1 / edge F1:

| Model | Score | Stage |
|---|---|---|
| Qwen3 4B, zero-shot | 0.77 / 0.63 | E1 |
| Qwen3 4B, few-shot (3 examples) | 0.90 / 0.79 | E1 |
| **Qwen3 4B + LoRA (2,000 records), zero-shot** | **0.92 / 0.79** | E2 |
| Qwen3 1.7B, zero-shot → + LoRA (2,000 records) | 0.23 / 0.12 → 0.90 / 0.74 | E1 → E2 |
| Qwen3 4B + LoRA + agent (code fixes only) | 0.93 / 0.80, all diagrams render | E3 |
| Gemini 3 Flash, few-shot (reference) | 0.96 / 0.88 | E1 |

Reports (in Polish): [E1](docs/raport_e1.md) (data, baselines), [E2](docs/raport_e2.md) (fine-tuning),
[E3](docs/raport_e3.md) (agent with tools). Specification: [docs/design.md](docs/design.md).

## Try it

Install once: [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com) (keep it running) and the Mermaid
CLI (`npm install -g @mermaid-js/mermaid-cli`, needs Node.js). Then, in the folder of this repository:

```
uv run demo
```

The first start downloads the two models the page uses, about 4.3 GB each, with progress in the terminal: the
fine-tuned model (from Hugging Face) and the base model (the agent of E3). Then the page opens in the browser
(http://127.0.0.1:8000). Write a Polish description of a process or click an example, then "Generuj diagram".
Later starts download nothing.

If the demo stops with "mmdc cannot render" and "Could not find chrome-headless-shell", install the browser of the
Mermaid CLI once, as in the Setup section of [CLAUDE.md](CLAUDE.md).

## More

**Command line:**

```
ollama run hf.co/mkan1ewski/mermaid-qwen3-4b-lora-2000:Q8_0 "Klient składa zamówienie. Sklep sprawdza, czy towar jest dostępny. Jeśli tak, wysyła paczkę, a jeśli nie, informuje klienta o braku."
```

**Evaluate on the golden set** (needs `ollama pull bge-m3` for the metrics and `cp .env.example .env`, on Windows `copy`;
`--sample 5` takes 5 records of each diagram type, drop it for all 130):

```
uv run evaluate --model hf.co/mkan1ewski/mermaid-qwen3-4b-lora-2000:Q8_0 --data data/golden/golden.jsonl --sample 5
```

The run file with every answer and the scores goes to `results/`.

**Rebuild the model from the LoRA adapter.**

The same Hugging Face repository holds the adapter. This merges it into the base weights and registers the
result in Ollama exactly like the evaluated model (CPU, about 8 GB download and 16 GB of RAM):

```
uv run --group export install-model --adapter mkan1ewski/mermaid-qwen3-4b-lora-2000 --name qwen3-4b-lora-2000
```

## Repository

Commands, layout and rules: [CLAUDE.md](CLAUDE.md). Data sources and licenses: [data/README.md](data/README.md).
Training and the large evaluations ran on Kaggle: [KAGGLE.md](KAGGLE.md), job list in [jobs/JOBS.md](jobs/JOBS.md).
