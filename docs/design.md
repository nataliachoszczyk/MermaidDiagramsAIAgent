# Design: Polish process description → Mermaid

Technical specification for the project. Items marked **[OPEN]** are not decided yet; the value given is the
proposed default. When a decision is made, update this file and the decision log at the end.

## 1. Task

- **Input:** a Polish description of a process (typically 2–15 sentences).
- **Output:** bare Mermaid code, nothing else.
- **In scope:** `flowchart` (any direction) and `sequenceDiagram`.
- **Out of scope inputs** (text that does not describe a process): the model must answer with the exact
  refusal string `BRAK_PROCESU` (confirmed by the team, 2026-11-13).
- **Model under test:** a small open model (~4B, optionally 9B) served through an OpenAI-compatible API (Ollama).
  Base model: `Qwen3-4B-Instruct-2507` (Ollama `qwen3:4b-instruct-2507-q8_0`, HF `Qwen/Qwen3-4B-Instruct-2507`).

## 2. Data

### 2.1 Splits

| Split | Size | Source | Use |
|---|---|---|---|
| train | 2,049 (runs use 500 / 1,000 / 2,000) | local synthesis (§3) | training |
| val | 100–200 | held-out part of synthesis | checkpoint and hyperparameter selection, few-shot examples |
| golden | ~150 | public datasets + hand-written, all human-verified (§2.3) | final before/after numbers only |
| pilot | 22 | RonnieAllen `test` split, unverified (`data/pilot/`, three files, see below) | checking the evaluation pipeline and metrics; numbers are not reported |

Pilot files (all with the same 22 diagrams; details in `data/README.md`):

- `pilot_en.jsonl` (`uv run build-pilot`): descriptions are the original one-line prompts ("Create a flowchart
  for: password reset via email link"). The model has to guess the steps and their names, so `node_f1` /
  `edge_f1` measure guessing; only `mermaid_only`, `render_rate` and `type_acc` are meaningful.
- `pilot_en_described.jsonl`: English step-by-step descriptions that keep the label wording.
- `pilot_pl.jsonl`: labels translated to Polish (structure unchanged, every diagram renders), Polish descriptions
  in own words, closer to the target task. The main pilot until the golden set exists.

The descriptions of the last two were written by Claude, not by a local model, and are committed as the source
of truth (the script is not in the repository). Allowed because the pilot is never used for training.

Base model results (2026-11-13, zero-shot, embedding matching, τ = 0.7):

| File | render_rate | mermaid_only | node_f1 | edge_f1 | shape_acc |
|---|---|---|---|---|---|
| `pilot_en.jsonl` (exact matching, 2026-11-11) | 0.82 | 0.00 | 0.03 | 0.00 | – |
| `pilot_en_described.jsonl` | 1.00 | 1.00 | 0.91 | 0.85 | 0.84 |
| `pilot_pl.jsonl` | 1.00 | 1.00 | 0.87 | 0.75 | 0.73 |

The pilot descriptions are short, ordered like the diagram and state every branch explicitly, so these numbers
are an upper bound for the target task. Errors seen in the Polish run: sentences copied into labels
(`Najpierw klonujemy repozytorium`), decisions drawn as rectangles, no `Start` node, several end nodes.
**[OPEN]** how much harder the golden descriptions must be (chaotic, casual, longer) for fine-tuning to show a
clear effect; next step: a chaotic-description variant of `pilot_pl.jsonl`.

The golden set never feeds training, validation or few-shot prompts. Train/val are deduplicated against it
(embedding cosine similarity of descriptions ≥ 0.9 → drop). **[OPEN]** threshold.

### 2.2 Record format (JSONL, all splits)

```json
{
  "id": "golden-flow-0001",
  "split": "golden",
  "source": "ronnieallen | mermaidseqbench | handwritten | claude-drafted | synthetic",
  "source_ref": "original id or URL, null for handwritten and claude-drafted",
  "license": "CC-BY-4.0 | Apache-2.0 | own",
  "diagram_type": "flowchart | sequenceDiagram | none",
  "difficulty": "easy | medium | hard",
  "description": "Polish description",
  "description_style": "structured | natural | brief | null",
  "expected_mermaid": "flowchart TD\n    A[...] --> B[...]",
  "notes": "free text, e.g. what was fixed during verification"
}
```

Out-of-scope examples use `diagram_type: "none"`, `expected_mermaid: "BRAK_PROCESU"` and
`description_style: null`.

### 2.2.1 Description styles (golden)

Every golden record with a diagram has one description, written in one of three styles. The style is stored in
`description_style`, and the styles are spread evenly over the records (about a third each, within every
`diagram_type`).

| Style | What the description looks like |
|---|---|
| `structured` | Step by step, in the order of the diagram, with wording close to the labels. |
| `natural` | The way a user would say it: casual wording, steps in another order, digressions. |
| `brief` | Short, but every step and every branch can still be read from it. |

In every style the description must contain all steps and all branches of the reference diagram. A
description that only names the process ("draw the complaint process") is not allowed, because the model would
have to guess the steps (the problem of the English pilot, §2.1). Hand-written records (§2.3) use `natural`.
Records outside golden (pilot, train, val) may leave the field out; the styles of synthetic descriptions are
defined in §3.

### 2.3 Golden set sources

| Part | Source | Count | Processing |
|---|---|---|---|
| flowchart | `RonnieAllen/mermaid-flowchart-dataset` (CC-BY-4.0) | ~100 | prompts there are underspecified, so regenerate a step-by-step description from the diagram; translate description and labels to Polish; human check |
| sequenceDiagram | `ibm-research/MermaidSeqBench` (Apache-2.0) | ~30 | one variant per scenario (the set is ~30 scenarios augmented ~4×); translate; human check |
| handwritten | team | 20–30 | written "in user words", includes ~5 out-of-scope texts |
| claude-drafted | written by Claude without a source diagram | 16 | 11 easy records (7 flowcharts, 4 sequence diagrams), because the public sources have almost none: styles in turn; parse, difficulty rule and `mmdc` render checked. 5 out-of-scope texts (`golden-none-*`, `difficulty: null`). Human check |

**Status: not built yet — open task.** Needs Polish descriptions and translated labels, an `mmdc` check of
every diagram, and a human pass over every record. Until then the evaluation pipeline runs on the pilot (§2.1).
**Status (2026-11-14): `data/golden/golden.jsonl` has 130 records: 114 generated with `uv run build-golden`
(`data/golden.py`, prompt `prompts/golden.txt`) and 16 `claude-drafted` (11 easy diagrams, 5 out-of-scope texts); none read by a human yet.** For each chosen source diagram one model call translates the texts
to Polish and writes the description in the style assigned to the record. The command then checks that the
translation has the structure of the source (same ids, shapes, edges; same participants and messages), that
texts were translated, and that the diagram renders with `mmdc`; a failed record is retried twice with the
problems named, then skipped. Every record still needs a human read. Hand-written records are added by the team.

Which source diagrams are used:

- RonnieAllen (174 diagrams outside the pilot): only **84 are usable** as references. The others have a logic
  defect: a decision with a single branch (71 diagrams), a labelled branch that leaves a plain step, not exactly
  one start and one end, or a shape that does not render. The 84 cover **41 topics** (the dataset has several
  diagrams per topic; some topics also occur in the pilot, with other diagrams). The command orders them so
  that the first 41 are one per topic. None of them is `easy`: 77 `medium`, 7 `hard`.
- MermaidSeqBench: the scenario and variant are the end of `nl_task_title` (`Read water meter 4/II`): 30
  scenarios, 2 to 32 variants each. The command takes the first variant of each scenario in which every
  participant sends or receives a message (3 of the 132 diagrams have an idle participant).

Generator model: a hosted model through the Kaggle Model Proxy (`KAGGLE.md` §9), `anthropic/claude-sonnet-5@default`
in the trial. The rule about a local open model applies to training data, not to the golden set. The model
rejects `temperature`, so a rerun gives different texts; the generated file is the record, not the command.

Description generator: `uv run describe` (`data/describe.py`, prompt `prompts/describe.txt`), output language
as a parameter, temperature 0. For each record it prints the share of node labels found verbatim in the
description, as a hint for which descriptions to read first. Results are written after every record. Tried on
3 pilot records only (`qwen3:30b-a3b`, `--no-think`): descriptions were faithful but paraphrased most labels;
the pilot descriptions were then written by Claude instead (§2.1). Not implemented yet: label translation and a
description style parameter (§3 step 4). **[OPEN]** generator model (default `qwen3:30b-a3b` without thinking).

Difficulty (flowchart, as implemented in `data/pilot.py`): `easy` ≤ 6 nodes and no decision; `medium`
≤ 12 nodes and ≤ 2 decisions; `hard` otherwise. Sequence diagram (as implemented in `data/golden.py`, proposed):
`easy` ≤ 8 messages and no block (`alt`, `loop`, `opt`, `par`, ...); `medium` ≤ 14 messages and ≤ 1 block;
`hard` otherwise (the 30 chosen diagrams: 1 easy, 22 medium, 7 hard). **[OPEN]** all thresholds; whether loops,
parallel paths and subgraphs also make a flowchart `hard` (not implemented).

Rejected: `Celiadraw/text-to-mermaid` (LLM-generated, contains diagrams that do not render).

## 3. Synthesis pipeline (train/val)

Generator: a local open model (~30B) whose license allows training on its outputs, served by Ollama (never the
Kaggle Model Proxy). **[OPEN]** model choice; proposed `qwen3:30b-a3b-instruct-2507-q4_K_M` (Apache-2.0).

Implemented in `synth/` (`uv run synthesize`, prompts `prompts/synth_*.txt`; on Kaggle `uv run kaggle-synth`).

1. **Specification** (`synth/spec.py`), drawn from the record index and the seed only (a longer run starts with
   the same records; val uses another seed): type (flowchart 60 %, sequenceDiagram 35 %, out-of-scope text 5 %),
   domain (35 Polish domains), difficulty (easy 20 %, medium 50 %, hard 30 %), description style and voice
   (ja / my / bezosobowo / tryb rozkazujący / trzecia osoba). Sizes are ranges, not exact numbers:
   - flowchart: easy 4–6 nodes, no decision; medium 5–12 nodes, 1–2 decisions; hard 10–22 nodes, 3–5 decisions.
     Start and Koniec are counted. A return to an earlier step is required in 30 % of medium and 50 % of hard
     records and allowed in all others.
   - sequenceDiagram: easy 2–3 participants, 3–8 messages, no block; medium 2–4 participants, 5–14 messages,
     1 block; hard 3–5 participants, 12–24 messages, 2–4 blocks. A `loop` block is required in 30 % of medium and
     50 % of hard records.
   - The ranges are chosen so that the difficulty rules of §2.3 give back the requested difficulty.
2. **Diagram:** the generator invents a concrete process of the domain (a title and the Mermaid code with Polish
   labels). The last 30 processes of the same domain are listed in the request so that it picks another one.
3. **Filters (all must pass):** the type matches; parses without warnings; exactly one start and one end; every
   decision has exactly two branches labelled Tak and Nie; labelled edges only leave decisions; every step leads
   somewhere; every node reachable from Start; the counts inside the ranges; a required return or `loop` present;
   no empty labels, no `end` id, no subgraphs; every participant takes part; the golden reference checks of §2.3;
   not the same title or diagram as an earlier record; renders with `mmdc`. The problems name the nodes. One
   common slip is repaired without asking the generator: `C --Tak| --> D` becomes `C -->|Tak| D`.
4. **Description:** the generator describes the finished diagram in the style and voice of the specification.
   The styles are the three golden styles (§2.2.1), so that training matches the test set. The request lists the
   texts the description must mention. Plain prose, no lists, no mention of Mermaid (the golden rules). The
   description must state as many conditions as the diagram has (decisions, `alt` / `opt` blocks), counted by
   condition words (`jeśli`, `gdy`, `czy`, `w przeciwnym razie`, ...), and say that steps repeat when the diagram
   has a return or a `loop` (`ponownie`, `wraca`, `dopóki`, ...); a diagram without conditions must not get
   `jeśli`, `w przeciwnym razie`, ... An invented branch would teach the model to drop branches, a lost one to
   draw a condition as a plain step. In sequence diagrams the voice is the third person.
5. **Coverage check:** every node label (Start, Koniec, Tak, Nie left out) or every participant and message text
   must appear verbatim, or with every word in some inflected form (the first three letters of each word of three
   or more letters), or have a description sentence or clause with bge-m3 cosine similarity ≥ τ_cov. **[OPEN]**
   τ_cov = 0.6.
6. **Out-of-scope texts** (5 %): 2–6 Polish sentences about the domain that describe no process (an opinion, a
   definition, a review, ...); `expected_mermaid` is `BRAK_PROCESU`, so that training keeps the refusal.

7. **Round trip** (`kaggle-verify`, then `filter-synth`, `synth/verify.py`): the generator draws a diagram from
   the description alone with `prompts/system.txt`, `evaluate` scores it against the reference, and a record is
   kept only if the type matches, it renders, node F1 ≥ 0.7 and edge F1 ≥ 0.5 (an out-of-scope text: the
   refusal is given). It catches what steps 3–5 cannot see, mainly sequence descriptions that swap sender and
   receiver. On the 34 records of synth-trial2 (job synth-verify-trial): 27 kept; with 0.85 / 0.75 only 14,
   because the generator redraws correct flowchart descriptions at node F1 0.75–0.95 (it adds its own steps).
   3 of 9 sequence descriptions in the first person were redrawn as flowcharts; sequence voices are now in the
   third person only (records generated before keep the first-person voices and lose more in this step). **[OPEN]** thresholds; they are applied to saved scores, so changing them needs no
   new run.

A failed diagram, description or text is sent back to the generator in the same conversation with the problems
named, so that it repairs its answer instead of starting again (four answers in all); then the record is skipped
and written with its problems and last answer to `<out stem>_rejected.jsonl`. Several records are generated at
the same time (`--workers`, 4 on Kaggle with `OLLAMA_NUM_PARALLEL=4`). Generation uses temperature 0.7 for
variety and a seed per record. Every record keeps the generator model, the prompt hashes and the specification
in `notes`, and two fields outside §2.2: `domain` and `process` (the title).

Trial 1 (job `synth-trial`, 2026-11-28, exact counts, a new diagram on every retry): 16 of 30 records kept,
19 s per planned record; 5 flowcharts rejected only for a return that was not requested, 5 sequence descriptions
for missing labels; 2 kept easy descriptions invented a condition. The ranges, repairs and checks above are the
answer to it.

Trial 2 on the CPU (job `synth-trial-cpu`, the code above without the last changes): 8 of 10 kept, 223 s
per planned record on 4 CPU cores. Rejected: a flowchart with `--Tak| -->` four times (now repaired), a
description that wrote `zgłaszam` for `Zgłoś` (now three-letter stems and clauses). Of the 22 diagram records of
both trials the condition check rejects the 5 that were wrong when read: 2 invented conditions, 1 lost `opt`,
2 repetitions not told.

Not done yet: deduplication against the golden set (§2.1), a human read of a trial sample.

## 4. Evaluation

### 4.1 Prompting

- Same system prompt for every model and stage (stored in `prompts/system.txt`).
- `zero-shot`: system prompt + description.
- `few-shot`: system prompt + k = 3 fixed examples taken from `val` (never golden) + description; each example is
  a user turn (description) and an assistant turn (diagram). The examples were fixed before `val` existed, and
  every reported few-shot run uses them: `data/shots/shots_pl.jsonl`: two flowcharts from RonnieAllen `validation` lines 7 and 9 (not used by the golden
  set; texts translated, a missing branch added to each) and one hand-written sequence diagram on a topic absent
  from golden, one per description style (`brief`, `natural`, `structured`). Description embedding similarity to
  every golden record (bge-m3) is at most 0.84, below the 0.9 dedup threshold. `evaluate` refuses examples that
  share a diagram, description or `source_ref` with the evaluation data or the golden set. No refusal example:
  it could push the model towards refusing.
- Temperature 0, seed 0, fixed max tokens. **[OPEN]** max tokens = 1024.
- Thinking is off for every model. The base model is an instruct model without thinking; a hybrid model
  (`qwen3:1.7b`, `qwen3:0.6b`) is run with `--no-think` (`reasoning_effort: none`), and the run file keeps the
  length of any reasoning text per example (`reasoning_chars`), which must be 0. A hosted model reports only a
  count (`reasoning_tokens`), which must be empty or 0; Gemini 3 Flash is run with `--no-think` too.
- Reference model (upper bound): `google/gemini-3-flash-preview` through the Kaggle Model Proxy
  (`evaluate --kaggle-proxy`), zero-shot and few-shot, same prompts, temperature, seed and max tokens. The answers
  are fetched locally and scored in a Kaggle kernel with `evaluate --replay`, because a kernel cannot reach the
  proxy (`KAGGLE.md` §9).

### 4.2 Per-example pipeline

1. **Normalize output:** trim whitespace; if wrapped in ```` ``` ```` / ```` ```mermaid ```` fences, strip them and set
   `fenced = true`; text around the fences or before the diagram header sets `extra_text = true`. Text after an
   unfenced diagram is not detected here; it makes rendering fail instead.
2. **Render:** `mmdc` on the normalized code → `renders: bool`.
3. **Parse** to a graph:
   - flowchart: nodes = (id, label, shape), edges = (src, dst, label).
   - sequenceDiagram: nodes = participants (id, display name); edges = messages (from, to, text), in order.
   - Parser: own Python parser for the supported subset (`src/<package>/eval/`). Unknown lines are skipped and
     reported as warnings instead of failing the parse; parsing fails only when the header is missing or wrong.
     Validity is still decided by `mmdc` (step 2).
   - **Status:** flowchart parser implemented; checked once against what Mermaid itself draws, on the
     flowchart examples from the Mermaid docs. sequenceDiagram parser implemented (`eval/sequence.py`); checked
     once (2026-11-13, mermaid 12.3.0) against the participant labels and message texts that `mmdc` draws, on the
     38 sequence examples from the Mermaid docs and all 132 MermaidSeqBench diagrams. A participant named only in
     a note counts as a participant, as in Mermaid: `Note over User` after `participant U as User` adds a second
     lifeline. Notes, activations and blocks (`alt`, `loop`, ...) are skipped; messages inside blocks are kept.
4. **Match nodes** between prediction and reference:
   - exact match after normalization (lowercase, strip punctuation and whitespace) first;
   - remaining labels: embedding cosine similarity matrix (bge-m3), one-to-one assignment with the Hungarian
     algorithm (`scipy.optimize.linear_sum_assignment`), keep pairs with similarity ≥ τ. **[OPEN]** τ = 0.7
     (preliminary, see status); to be calibrated on ~20 manually judged examples in E1.
   - **Status:** implemented (`--matching embedding`, the default; `--matching exact` skips the embedding step).
     Embeddings come from the same OpenAI-compatible server (`bge-m3:latest` in Ollama). Every assigned pair is
     saved with its similarity in the run file (`score.node_pairs`), also below τ, so τ can be calibrated
     without rerunning the model.
   - **τ = 0.7, preliminary** (2026-11-13, base model on the two pilots, pairs read by hand). Polish: all pairs
     ≥ 0.8 were correct, about 45 correct pairs fell in 0.70–0.80 (`Zapisujemy miniatury` / `Zapisz miniatury`
     0.797, `Kończymy` / `Koniec` 0.751), wrong pairs started at 0.677 (`End` / `Start`); two correct pairs were
     below 0.70. Node / edge F1 at τ = 0.8, 0.75, 0.7, 0.65: PL 0.64 / 0.44, 0.76 / 0.60, 0.87 / 0.75, 0.89 / 0.77;
     EN 0.90 / 0.84, 0.91 / 0.84, 0.91 / 0.85, 0.92 / 0.85. Chosen on the same 22 records it was judged on, with
     descriptions not written by users: repeat on the golden set.
5. **Score.**

### 4.3 Metrics

| Metric | Definition |
|---|---|
| `render_rate` | share of outputs with `renders = true` |
| `mermaid_only` | share of outputs with `fenced = false` and `extra_text = false` |
| `type_acc` | predicted diagram type equals reference type |
| `node_f1` | P = matched / predicted nodes, R = matched / reference nodes, F1 = 2PR / (P + R) |
| `edge_f1` | flowchart: a predicted edge counts if (match(src), match(dst)) is a reference edge; P, R, F1 as above; edge labels ignored. sequenceDiagram: see below |
| `shape_acc` | flowcharts only: share of matched nodes whose shape equals the reference shape (e.g. decision drawn as a rhombus); examples with no matched node are left out of the average |
| `refusal_acc` | out-of-scope examples only: output equals the refusal string (surrounding whitespace ignored; fences or any other text make it wrong) |
| `judge_score` | optional: LLM judge, rubric 1–5 for logic, completeness, extra elements |

- Output that does not render or does not parse gets `node_f1 = edge_f1 = 0`. Also report F1 averaged over
  rendering outputs only.
- Aggregation: macro average over examples, reported overall and per `diagram_type`, `difficulty` and
  `description_style` (§2.2.1). An example without a value for a grouping key is left out of that grouping.
- Out-of-scope examples (reference = refusal string) are not rendered or parsed and count only in `refusal_acc`;
  all other metrics are averaged over the examples with a diagram reference. A refusal given for a process
  description is a normal failure: it does not render, so `node_f1 = edge_f1 = 0`.
- Sequence diagrams: `node_f1` is computed on participants, matched by label as in §4.2 step 4. For `edge_f1`
  a predicted message counts if its sender and receiver are matched participants and its text matches the text
  of a reference message between the same two participants in the same direction (exact after normalization,
  then embeddings with the same τ, one-to-one). Every message counts once, so P = matched / predicted messages
  and R = matched / reference messages. The text is part of the match because (sender, receiver) pairs alone
  barely tell diagrams apart: with 3–4 participants almost every diagram has the same pairs. The arrow type is
  not scored. Message pairs are saved with their similarity in `score.message_pairs`.
- **[OPEN]** sequence diagrams: whether message order and `alt`/`loop` blocks count in v1 (default: no, and
  not implemented).
- **Status:** implemented: `render_rate`, `mermaid_only`, `type_acc`, `node_f1`, `edge_f1` for flowcharts and
  sequence diagrams, `shape_acc`, `refusal_acc`; grouping per `description_style`. Not yet: `judge_score`.
  Sequence scoring is tested with unit tests only; τ = 0.7 was never checked on message texts (no model run yet).

### 4.4 Run record

Each run (`uv run evaluate --model <name> --data <jsonl>`) writes
`results/<date>_<time>_<model>_<setting>_<data>_<matching>.json` with: model name and Ollama digest, setting
(zero-shot / few-shot / fine-tuned checkpoint), system prompt text and hash, temperature, seed, max tokens,
data file hash, matching method, embedding model and digest, τ, mmdc version, git commit, per-example results (raw output, render error,
scores) and aggregated metrics. Few-shot runs also record the shots file, its hash and the example ids.
Runs through the Kaggle Model Proxy record `kaggle_proxy`, the embedding server, and per example and in total the
price (`cost_usd`) and the thinking token count (`reasoning_tokens`). A `--replay` run records the replayed file,
its hash, date and git commit (`replay`), and the server of the run that asked the model.

## 5. Training

- Format: chat JSONL, `{"messages": [{"role": "system"}, {"role": "user"}, {"role": "assistant"}]}`,
  assistant content = `expected_mermaid`.
- Loss on assistant tokens only.
- LoRA (used in every E2 run): rank 16, alpha 32, dropout 0.05, target attention and MLP projections, lr 2e-4,
  3 epochs, effective batch 8, warmup 3 %, max length 2048, seed 0. Not tuned: E2 changes only the data size and
  the base model.
- Data size: `train_limit` takes a fixed random subset; train files are drawn in order (each shuffled on its own),
  so smaller subsets stay inside larger ones when a file is added (500 ⊂ 1000 ⊂ 2000). A `train_limit` larger than
  the deduplicated data is an error.
- Hybrid base models (Qwen3-1.7B): `no_think = true` trains with the empty thinking block of the chat template
  (`enable_thinking=False`) and evaluates with `--no-think`, as the E1 baseline of that model.
- Backends: MLX (`mlx-lm`) on Apple Silicon, PEFT/Unsloth on NVIDIA. Same data files and config for both.
- Checkpoint selection: best `node_f1` on `val`, not lowest val loss.
- Export: merge adapter, convert to GGUF, register in Ollama, evaluate with the same script as the base model.
- Local install: `uv run --group export install-model` does the same export on any machine (CPU), from a Hugging
  Face repo of the adapter or a local adapter folder, so that the evaluated model can be run in `uv run demo`
  without Kaggle. Same `train.export` code and quantization as in `kaggle-finetune`; tested end to end on a tiny
  random Qwen3 and on lora-2000 (2026-12-21). The Modelfile also sets `prompts/system.txt` as the default system
  prompt, so a bare `ollama run` answers with Mermaid; a system message in the request replaces it (checked
  2026-12-21), so `evaluate` and the demo send exactly what they sent before.

## 6. Planned experiments

- E1: base model zero-shot and few-shot; large model as upper bound.
- E2: fine-tuned model; data size 500 / 1,000 / 2,000, for Qwen3 4B and Qwen3 1.7B (results: `docs/raport_e2.md`).
- E3: agent with tools — the model chooses how to check and repair its diagram (§6.1); compare with E2 (results:
  `docs/raport_e3.md`).

### 6.1 E3: agent with tools

A repair of render errors alone cannot gain much: 4B LoRA 2000 fails to render 1 of 125 golden diagrams.

- The drawing model (LoRA) drafts a diagram; a **controller** (base Qwen3 4B instruct, native tool calling) chooses
  one tool per turn: `render`, `lint`, `compare`, `edit(instruction)`, `finish`; at most 4 calls. `compare` and
  `edit` are answered by the **editor** (default: the controller). Prompts: `prompts/agent_*.txt`.
- Temperature 0, seed 0. A refusal is not repaired. If the final diagram does not render, the last version that
  did is returned.
- Compared: E2 (the draft), `--agent fixed` (the code runs `render` and `lint`, and one `edit` if they report
  something) and `--agent model`. The run file keeps the draft, its score and every tool call.
- `lint` has a rule for a "Sprawdź …" step before a decision (E2 report §5.3). The habit was found by looking at
  golden results, so results are also reported with `--no-check-step`.
- Agent prompts were not tuned: `val` is too easy for it (see the [OPEN] item below), and golden is never used
  for tuning.
- Options added after the first full run (off by default, so that it can be repeated):
  - `--agent code`: no model; quote labels of a diagram that does not render, then drop repeated "Sprawdź …" steps
    (not with `--no-check-step`). `--code-fixes` does the same before the tools of `fixed` or `model`.
  - `--edit-gate`: refuse an edit that changes the diagram type, removes a node or connection the instruction does
    not name, or adds lint problems.
  - `--compare steps`: the editor lists the steps of the description (`prompts/agent_steps.txt`, it does not see the
    diagram) and the code matches them to labels by embeddings; missing and extra labels only.
- Result (E3 report §8): no variant with a model in the loop clearly beats the draft. The proposed final version is
  `--agent code --no-check-step` (labels quoted when the diagram does not render): render 1.000, node / edge F1
  0.930 / 0.800, against 0.992, 0.922 / 0.792 for the draft.
- **[OPEN]** `val` is too easy to tune the agent on (LoRA node F1 0.996 there); a separate development set with
  harder descriptions is needed.

Ideas, not decided (**[OPEN]**):

- **Description difficulty.** The pilot descriptions follow the diagram step by step, so the base model mostly
  copies sentences into nodes (§2.1). Measure how much the base model drops on the same 22 diagrams with
  descriptions written the way people talk:
  - steps told out of order ("a, zanim to zrobimy, trzeba jeszcze…");
  - decisions hidden inside a sentence ("chyba że gałąź jest chroniona, wtedy czekamy na akceptację");
  - several steps in one sentence, pronouns instead of names ("potem to wysyłamy");
  - digressions that are not steps ("u nas to zwykle trwa dzień");
  - no "start" / "koniec", casual style, typos, bullet lists, long rambling text.
  If the drop is large, the golden set and the §3 style parameter use these styles; the `describe` prompt gets a
  style parameter.
- **Smaller base model.** If the 4B model stays high on harder descriptions, compare a ~1–2B model as a second
  base, so fine-tuning has more room to show an effect. Candidates to check for license, a non-thinking instruct
  variant in Ollama and HF weights for MLX/PEFT: Qwen3 1.7B / 0.6B, Gemma 3 1B. Keep the 4B model as the main
  one unless the course allows changing it.

## 7. Decision log

| Date | Decision | Reason |
|---|---|---|
| 2026-11-10 | Synthesis is the main training source; GitHub mining optional | GitHub diagrams are mostly architecture, heavy filtering needed |
| 2026-11-10 | Golden set from RonnieAllen + MermaidSeqBench + handwritten | Different source than training data, permissive licenses |
| 2026-11-10 | Celiadraw dataset rejected | Contains non-rendering diagrams |
| 2026-11-11 | Base model Qwen3-4B-Instruct-2507, q8_0 in Ollama | Apache-2.0; instruct (non-thinking) variant outputs code directly — plain `qwen3:4b` in Ollama is the thinking variant; same weights on HF for MLX/PEFT; q8_0 is close to the weights we fine-tune, and the fine-tuned model is exported with the same quantization |
| 2026-11-11 | English pilot from RonnieAllen `test` before the Polish golden set | Run the pipeline end to end now; Polish descriptions are an open task |
| 2026-11-11 | Own Python parser for flowchart / sequenceDiagram instead of Mermaid's JS parser | Small subset, no Node dependency in eval, easy to test; existing Python wrappers (`mermaid-parser-py`) are immature and rely on a deprecated Mermaid API |
| 2026-11-13 | Node matching with embeddings is the default in `evaluate` | On the Polish pilot exact matching gave node F1 0.10 for structurally correct diagrams: Polish inflection changes almost every label |
| 2026-11-13 | τ = 0.7 for embedding matching (preliminary) | At 0.8 about 45 correct Polish pairs were rejected; wrong pairs start at 0.677 |
| 2026-11-13 | Added `shape_acc` | Embedding matching forgives a decision drawn as a rectangle, a frequent base-model error that F1 does not see |
| 2026-11-13 | Pilot descriptions written by Claude; Polish pilot `pilot_pl.jsonl` added | Test the metrics on meaningful descriptions now; allowed because the pilot is never used for training; the local generator was tried on 3 records only |
| 2026-11-13 | Three description styles in golden (`structured`, `natural`, `brief`), stored in `description_style`, results reported per style | The base model already scores high on step-by-step descriptions (PL pilot node F1 0.87); the harder styles are closer to real use and are where fine-tuning can show a gain |
| 2026-11-13 | System prompt stays unchanged | Team decision; the prompt is shared by all stages, so it is fixed before the first golden run |
| 2026-11-13 | Sequence diagrams: participants are nodes, messages are edges; a message matches by sender, receiver and text | (sender, receiver) pairs alone are nearly the same for any diagram with 3–4 participants; order and blocks stay unscored in v1 |
| 2026-11-14 | System prompt: the rule for choosing the diagram type rewritten (who sends what to whom -> `sequenceDiagram`, with the message syntax); everything else unchanged | In the first smoke test on golden the base model drew 4 of 4 sequence records as `flowchart TD`: the old rule ("flowchart for processes with steps and decisions") fits every description. Changed before the first full golden run, so no reported number used the old prompt |
| 2026-11-14 | System prompt, third version of the type rule: both types described side by side by what the description follows (steps of one procedure / exchange between several participants), no default type, message syntax without backticks | The second version fixed the sequence records (3 of 3) but 2 of 6 flowcharts were drawn as sequence diagrams and 3 came in code fences. In golden, conditions do not tell the types apart (84 of 91 flowchart descriptions and 22 of 34 sequence descriptions have one); who passes what to whom does |
| 2026-11-14 | System prompt, fourth version of the type rule: the type follows from who acts (one person or nobody named / several named participants that pass things to one another, also with conditions) | The third version gave the best flowcharts (6 of 6) but only 1 of 3 sequence records; the two missed ones are long `natural` descriptions, one with a condition, which read like one procedure |
| 2026-11-14 | Golden texts (translation, descriptions) are generated with a hosted model through the Kaggle Model Proxy | No local GPU; a strong model writes better Polish, so fewer manual fixes; the local-open-model rule is about training data |
| 2026-11-14 | Only RonnieAllen diagrams without logic defects go into golden (84 of 174) | 71 source diagrams have a decision with one branch; a broken reference would be unfair to the model |
| 2026-11-14 | A golden record whose source diagram has a logic defect is corrected by hand (diagram and description); `notes` says what and why | The human read found 14 such diagrams among the 84; an illogical reference makes the description unnatural. These records no longer have the structure of the source |
| 2026-11-15 | Upper-bound reference model: `google/gemini-3-flash-preview` through the Kaggle Model Proxy, thinking off | No Claude Opus on the proxy. `claude-sonnet-5` wrote the golden descriptions, so it would be scored on its own texts, and it rejects `temperature`; Gemini accepts temperature 0. Thinking off as for every other model, so the model is the only change; with thinking on it used 842 of 1024 max tokens on one golden record |
| 2026-11-29 | New synthetic records go to their own file (`train_more2.jsonl`), drawn after `train.jsonl` | Keeps 500 ⊂ 1,000 ⊂ 2,000, so a size step adds records and does not swap them |
| 2026-11-29 | Qwen3-1.7B fine-tuned too, with thinking off | Weakest base model in E1 (0.23 / 0.12 zero-shot on GPU), so the effect of fine-tuning is largest; evaluated exactly as its E1 baseline |
| 2026-11-29 | No review of synthetic records by a hosted model | Team decision; the automatic filters and the round trip are the quality check |
| 2026-12-21 | The fine-tuned 4B LoRA 2000 is published on Hugging Face (`mkan1ewski/mermaid-qwen3-4b-lora-2000`: adapter and GGUF q8_0); `uv run demo` pulls it | Anyone can run the evaluated model with one command, without Kaggle or a GPU; the GGUF is exported by the code of `kaggle-finetune` |
