"""Charts of the E2 report (`docs/raport_e2.md`), drawn from the run files in `jobs/runs/`.

Run from the repository root: `uv run --group report e2-charts`. Writes PNG files to `docs/img/e2/`.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

RUNS_DIR = Path("jobs/runs")
OUT_DIR = Path("docs/img/e2")

# Golden-set run files: (job folder suffix, output subfolder)
RUN_FILES: dict[str, tuple[str, str]] = {
    "q4-zero": ("eval-full-q4-q17", "full-q4-zero"),
    "q4-few": ("eval-full-q4-q17", "full-q4-few"),
    "q17-zero": ("eval-full-q4-q17", "full-q17-zero"),
    "q17-few": ("eval-full-q4-q17", "full-q17-few"),
    "gemini-zero": ("eval-gemini-zs", "eval-gemini-zs"),
    "gemini-few": ("eval-gemini-fs", "eval-gemini-fs"),
    "q4-500": ("lora-sizes", "lora-n500"),
    "q4-1000": ("lora-sizes", "lora-n1000"),
    "q4-2000": ("lora-2000", "lora-2000"),
    "q17-500": ("lora-q17-sizes", "lora-q17-n500"),
    "q17-1000": ("lora-q17-sizes", "lora-q17-n1000"),
    "q17-2000": ("lora-q17-2000", "lora-q17-2000"),
}

# Validated categorical palette (dataviz reference, slots 1-3, all pairs pass in light mode)
METHOD_COLORS = {"zero": "#257de0", "few": "#f47230", "lora": "#00b894"}
METHOD_NAMES = {"zero": "zero-shot (E1)", "few": "few-shot (E1)", "lora": "LoRA 2000, zero-shot (E2)"}
MODEL_COLORS = {"q4": "#257de0", "q17": "#f47230"}
TEXT = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e5e5e5"
SIZES = (500, 1000, 2000)
# Ordinal blue ramp for the training sizes (validated with --ordinal), sequential blue ramp for the heatmap
SIZE_COLORS = {500: "#84b9f3", 1000: "#257de0", 2000: "#0f4a96"}
BLUE_RAMP = ("#f4f8fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e")

# Every configuration in report order (heatmap rows): (run key, label, method)
CONFIGS: tuple[tuple[str, str, str], ...] = (
    ("q17-zero", "1.7B zero-shot", "zero"),
    ("q17-few", "1.7B few-shot", "few"),
    ("q17-500", "1.7B LoRA 500", "lora"),
    ("q17-1000", "1.7B LoRA 1000", "lora"),
    ("q17-2000", "1.7B LoRA 2000", "lora"),
    ("q4-zero", "4B zero-shot", "zero"),
    ("q4-few", "4B few-shot", "few"),
    ("q4-500", "4B LoRA 500", "lora"),
    ("q4-1000", "4B LoRA 1000", "lora"),
    ("q4-2000", "4B LoRA 2000", "lora"),
    ("gemini-zero", "Gemini zero-shot", "zero"),
    ("gemini-few", "Gemini few-shot", "few"),
)
# Heatmap columns: (label, summary section, group); section None = overall
HEATMAP_COLUMNS: tuple[tuple[str, str | None, str | None], ...] = (
    ("ogółem", None, None),
    ("flowchart", "by_diagram_type", "flowchart"),
    ("sekwencja", "by_diagram_type", "sequenceDiagram"),
    ("brief", "by_description_style", "brief"),
    ("natural", "by_description_style", "natural"),
    ("structured", "by_description_style", "structured"),
    ("easy", "by_difficulty", "easy"),
    ("medium", "by_difficulty", "medium"),
    ("hard", "by_difficulty", "hard"),
)
# LoRA runs: (run key, model, size)
LORA_RUNS = tuple((f"{model}-{size}", model, size) for model in ("q4", "q17") for size in SIZES)
MODEL_NAMES = {"q4": "Qwen3 4B", "q17": "Qwen3 1.7B"}


@dataclass(frozen=True)
class Group:
    label: str
    runs: dict[str, str]  # method -> run key


GROUPS = (
    Group("Qwen3 1.7B", {"zero": "q17-zero", "few": "q17-few", "lora": "q17-2000"}),
    Group("Qwen3 4B", {"zero": "q4-zero", "few": "q4-few", "lora": "q4-2000"}),
    Group("Gemini 3 Flash\n(referencja)", {"zero": "gemini-zero", "few": "gemini-few"}),
)


def run_path(key: str) -> Path:
    job, sub = RUN_FILES[key]
    matches = sorted(RUNS_DIR.glob(f"*_{job}/output/{sub}/*_golden_*.json"))
    if len(matches) != 1:
        raise FileNotFoundError(f"expected one golden run file for {key}, found {len(matches)}")
    return matches[0]


def load_runs() -> dict[str, dict[str, Any]]:
    return {key: json.loads(run_path(key).read_text(encoding="utf-8")) for key in RUN_FILES}


def metric(summary: dict[str, Any], name: str, diagram_type: str | None = None) -> float:
    part = summary["overall"] if diagram_type is None else summary["by_diagram_type"][diagram_type]
    return float(part[name])


def pl(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


COMMA = FuncFormatter(lambda value, _: f"{value:g}".replace(".", ","))


def style_axes(ax: Axes, title: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=TEXT, pad=10)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(TEXT_SECONDARY)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def grouped_bars(
    ax: Axes, summaries: dict[str, dict[str, Any]], name: str, title: str, diagram_type: str | None = None
) -> None:
    width = 0.26
    for index, group in enumerate(GROUPS):
        methods = list(group.runs)
        offsets = [(i - (len(methods) - 1) / 2) * width for i in range(len(methods))]
        for method, offset in zip(methods, offsets):
            value = metric(summaries[group.runs[method]], name, diagram_type)
            ax.bar(index + offset, value, width, color=METHOD_COLORS[method], edgecolor="white", linewidth=2)
            ax.text(index + offset, value + 0.015, pl(value), ha="center", va="bottom", fontsize=8, color=TEXT)
    ax.set_xticks(range(len(GROUPS)), [group.label for group in GROUPS])
    ax.set_ylim(0, 1.08)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0], ["0", "0,25", "0,5", "0,75", "1"])
    style_axes(ax, title)


def method_legend(fig: plt.Figure) -> None:
    handles = [plt.Rectangle((0, 0), 1, 1, color=METHOD_COLORS[m]) for m in METHOD_COLORS]
    fig.legend(handles, METHOD_NAMES.values(), loc="upper center", ncol=3, frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 1.0), labelcolor=TEXT)


def chart_before_after(summaries: dict[str, dict[str, Any]]) -> plt.Figure:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    grouped_bars(axes[0], summaries, "node_f1", "Węzły F1")
    grouped_bars(axes[1], summaries, "edge_f1", "Krawędzie F1")
    method_legend(fig)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    return fig


def chart_by_type(summaries: dict[str, dict[str, Any]]) -> plt.Figure:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.6))
    for col, (diagram_type, type_name) in enumerate((("flowchart", "flowchart (91)"),
                                                      ("sequenceDiagram", "sequenceDiagram (34)"))):
        grouped_bars(axes[0][col], summaries, "node_f1", f"{type_name}: węzły F1", diagram_type)
        grouped_bars(axes[1][col], summaries, "edge_f1", f"{type_name}: krawędzie F1", diagram_type)
    method_legend(fig)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    return fig


def size_panel(ax: Axes, summaries: dict[str, dict[str, Any]], name: str, title: str) -> None:
    xs = range(len(SIZES))
    for model, label in (("q4", "Qwen3 4B"), ("q17", "Qwen3 1.7B")):
        values = [metric(summaries[f"{model}-{size}"], name) for size in SIZES]
        ax.plot(xs, values, color=MODEL_COLORS[model], linewidth=2, marker="o", markersize=7,
                markeredgecolor="white", markeredgewidth=2, label=f"{label} + LoRA")
        for x, value in zip(xs, values):
            below = model == "q17"
            ax.annotate(pl(value), (x, value), textcoords="offset points", xytext=(0, -15 if below else 9),
                        ha="center", fontsize=8, color=TEXT,
                        bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5})
    for key, label, style in (("gemini-few", "Gemini few-shot", "--"), ("gemini-zero", "Gemini zero-shot", ":")):
        value = metric(summaries[key], name)
        ax.hlines(value, -0.3, len(SIZES) - 0.7, color=TEXT_SECONDARY, linewidth=1.2, linestyle=style, zorder=1)
        ax.text(len(SIZES) - 0.62, value, f"{label} {pl(value)}", va="center", ha="left", fontsize=8,
                color=TEXT_SECONDARY)
    ax.set_xticks(list(xs), [str(size) for size in SIZES])
    ax.set_xlim(-0.3, len(SIZES) + 0.45)
    ax.set_xlabel("rekordy treningowe", fontsize=9, color=TEXT_SECONDARY)
    ax.set_ylim(0.6, 1.0)
    ax.set_yticks([0.6, 0.7, 0.8, 0.9, 1.0], ["0,6", "0,7", "0,8", "0,9", "1"])
    style_axes(ax, title)


def chart_data_size(summaries: dict[str, dict[str, Any]]) -> plt.Figure:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    size_panel(axes[0], summaries, "node_f1", "Węzły F1")
    size_panel(axes[1], summaries, "edge_f1", "Krawędzie F1")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=2, frameon=False, fontsize=9,
               bbox_to_anchor=(0.5, 1.0), labelcolor=TEXT)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    return fig


def heatmap_panel(ax: Axes, summaries: dict[str, dict[str, Any]], name: str, title: str) -> None:
    cmap = LinearSegmentedColormap.from_list("blue", BLUE_RAMP)
    values = []
    for key, _, _ in CONFIGS:
        row = []
        for _, section, group in HEATMAP_COLUMNS:
            part = summaries[key]["overall"] if section is None else summaries[key][section][group]
            row.append(float(part[name]))
        values.append(row)
    ax.imshow(values, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    for i, row in enumerate(values):
        for j, value in enumerate(row):
            ax.text(j, i, pl(value), ha="center", va="center", fontsize=8,
                    color="white" if value >= 0.6 else TEXT)
    ax.set_xticks(range(len(HEATMAP_COLUMNS)), [label for label, _, _ in HEATMAP_COLUMNS])
    ax.set_yticks(range(len(CONFIGS)), [label for _, label, _ in CONFIGS])
    ax.tick_params(colors=TEXT, labelsize=8.5, length=0)
    ax.xaxis.tick_top()
    for x in (0.5, 2.5, 5.5):  # between overall | type | style | difficulty
        ax.axvline(x, color="white", linewidth=4)
    for y in (4.5, 9.5):  # between 1.7B | 4B | Gemini
        ax.axhline(y, color="white", linewidth=4)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(title, loc="left", fontsize=11, color=TEXT, pad=28)


def chart_heatmap(summaries: dict[str, dict[str, Any]]) -> plt.Figure:
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6))
    heatmap_panel(axes[0], summaries, "node_f1", "Węzły F1")
    heatmap_panel(axes[1], summaries, "edge_f1", "Krawędzie F1")
    fig.tight_layout()
    return fig


def output_dir(key: str) -> Path:
    return run_path(key).parent


def val_node_f1(key: str) -> list[float]:
    """Val node F1 after each epoch of a LoRA run."""
    values = []
    for epoch in (1, 2, 3):
        match = sorted(output_dir(key).glob(f"*-e{epoch}-*_val_*.json"))
        values.append(float(json.loads(match[0].read_text(encoding="utf-8"))["summary"]["overall"]["node_f1"]))
    return values


def chosen_epoch(key: str) -> int:
    """Epoch whose checkpoint went to golden (picked by val node F1), read from the golden run file name."""
    name = run_path(key).name
    return int(name.split("-latest_")[0].rsplit("-e", 1)[1])


def training_log(key: str) -> list[dict[str, Any]]:
    data = json.loads((output_dir(key) / "training.json").read_text(encoding="utf-8"))
    return [entry for entry in data["log"] if "loss" in entry]


def chart_training() -> plt.Figure:
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.4))
    for col, model in enumerate(("q17", "q4")):
        loss_ax, val_ax = axes[0][col], axes[1][col]
        for key, run_model, size in LORA_RUNS:
            if run_model != model:
                continue
            log = training_log(key)
            loss_ax.plot([e["epoch"] for e in log], [e["loss"] for e in log], color=SIZE_COLORS[size],
                         linewidth=2, label=f"{size} rekordów")
            values = val_node_f1(key)
            val_ax.plot([1, 2, 3], values, color=SIZE_COLORS[size], linewidth=2, marker="o", markersize=7,
                        markeredgecolor="white", markeredgewidth=2)
            best = chosen_epoch(key)
            val_ax.scatter([best], [values[best - 1]], s=170, facecolors="none", edgecolors=SIZE_COLORS[size],
                           linewidths=1.6, zorder=4)
        loss_ax.set_yscale("log")
        loss_ax.yaxis.set_major_formatter(COMMA)
        loss_ax.xaxis.set_major_formatter(COMMA)
        loss_ax.set_xlabel("epoka", fontsize=9, color=TEXT_SECONDARY)
        style_axes(loss_ax, f"{MODEL_NAMES[model]}: loss treningu (skala log.)")
        val_ax.set_xticks([1, 2, 3])
        val_ax.set_ylim(0.8, 1.0)
        val_ax.set_yticks([0.8, 0.85, 0.9, 0.95, 1.0], ["0,8", "0,85", "0,9", "0,95", "1"])
        val_ax.set_xlabel("epoka", fontsize=9, color=TEXT_SECONDARY)
        style_axes(val_ax, f"{MODEL_NAMES[model]}: węzły F1 na val (kółko: epoka użyta na golden)")
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.0),
               labelcolor=TEXT)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    return fig


def main() -> None:
    runs = load_runs()
    summaries = {key: run["summary"] for key, run in runs.items()}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    charts = {
        "przed_po.png": chart_before_after(summaries),
        "rozmiar_danych.png": chart_data_size(summaries),
        "typ_diagramu.png": chart_by_type(summaries),
        "mapa_wynikow.png": chart_heatmap(summaries),
        "trening.png": chart_training(),
    }
    for file_name, fig in charts.items():
        path = OUT_DIR / file_name
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)
        print(path)


if __name__ == "__main__":
    main()
