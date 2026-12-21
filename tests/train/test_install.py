import json
import tomllib
from pathlib import Path

import pytest

from mermaiddiagramsaiagent.train.install import (
    OLLAMA_BASES,
    base_model,
    check_name,
    modelfile_text,
    resolve_adapter,
)

JOBS = Path(__file__).parents[2] / "jobs" / "runs"


def adapter_folder(tmp_path: Path, config: dict) -> Path:
    folder = tmp_path / "adapter"
    folder.mkdir()
    (folder / "adapter_config.json").write_text(json.dumps(config), encoding="utf-8")
    return folder


def test_local_adapter_is_used_as_it_is(tmp_path):
    folder = adapter_folder(tmp_path, {"base_model_name_or_path": "Qwen/Qwen3-4B-Instruct-2507"})
    assert resolve_adapter(str(folder)) == folder


def test_local_folder_without_adapter_config_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="adapter_config.json"):
        resolve_adapter(str(tmp_path))


def test_base_model_comes_from_the_adapter_config(tmp_path):
    folder = adapter_folder(tmp_path, {"base_model_name_or_path": "Qwen/Qwen3-1.7B"})
    assert base_model(folder) == "Qwen/Qwen3-1.7B"


def test_adapter_config_without_base_model_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="base model"):
        base_model(adapter_folder(tmp_path, {}))


def test_ollama_bases_match_the_training_configs():
    """Every E2 config pairs its HF weights with the Ollama build that install-model uses for them."""
    configs = [tomllib.loads(path.read_text(encoding="utf-8")) for path in JOBS.glob("*lora*/*.toml")]
    assert configs
    for config in configs:
        assert OLLAMA_BASES[config["base_model"]] == config["ollama_base"]


def test_hybrid_base_needs_a_name_with_its_prefix():
    check_name("qwen3-1.7b-lora-2000", "qwen3:1.7b-q8_0")
    check_name("qwen3-4b-lora-2000", "qwen3:4b-instruct-2507-q8_0")
    with pytest.raises(SystemExit, match="qwen3-1.7b"):
        check_name("lora-2000", "qwen3:1.7b-q8_0")


TEMPLATE = 'TEMPLATE """{{ .Prompt }}"""\nPARAMETER stop <|im_end|>'


def test_modelfile_points_at_the_gguf_keeps_the_template_and_sets_the_system_prompt():
    text = modelfile_text(Path("/tmp/model.gguf"), TEMPLATE, "Odpowiadaj kodem Mermaid.\n")
    assert text.splitlines()[0] == f"FROM {Path('/tmp/model.gguf')}"
    assert 'TEMPLATE """{{ .Prompt }}"""' in text and "PARAMETER stop <|im_end|>" in text
    assert text.endswith('SYSTEM """Odpowiadaj kodem Mermaid."""\n')


def test_project_system_prompt_fits_into_a_modelfile():
    system = (Path(__file__).parents[2] / "prompts" / "system.txt").read_text(encoding="utf-8")
    assert system.strip() in modelfile_text(Path("model.gguf"), TEMPLATE, system)


def test_modelfile_refuses_a_second_system_prompt_or_broken_quotes():
    with pytest.raises(ValueError, match="SYSTEM"):
        modelfile_text(Path("model.gguf"), TEMPLATE + '\nSYSTEM """x"""', "y")
    with pytest.raises(ValueError, match='"""'):
        modelfile_text(Path("model.gguf"), TEMPLATE, 'a """ b')
