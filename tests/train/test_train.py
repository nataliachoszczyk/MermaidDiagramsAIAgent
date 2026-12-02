import pytest

from mermaiddiagramsaiagent.kaggle_finetune import checkpoints
from mermaiddiagramsaiagent.train.data import near_duplicates, prepare, take, to_chat
from mermaiddiagramsaiagent.train.peft_train import IGNORE, device_map, encode, max_memory, token_ids, warmup_steps


def record(record_id: str, description: str, mermaid: str = "", diagram_type: str = "flowchart") -> dict:
    return {
        "id": record_id,
        "diagram_type": diagram_type,
        "description": description,
        "expected_mermaid": mermaid or f"flowchart TD\n    A([Start]) --> B[{record_id}]\n    B --> Z([Koniec])",
    }


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Each distinct first word is its own direction: same first word = similarity 1, otherwise 0."""
    words = [text.split()[0] for text in texts]
    for word in words:
        VOCABULARY.setdefault(word, len(VOCABULARY))
    return [[1.0 if VOCABULARY[word] == i else 0.0 for i in range(64)] for word in words]


VOCABULARY: dict[str, int] = {}


def test_to_chat_follows_design():
    chat = to_chat(record("r1", "Opis."), "SYSTEM")
    assert [m["role"] for m in chat["messages"]] == ["system", "user", "assistant"]
    assert chat["messages"][1]["content"] == "Opis." and chat["messages"][2]["content"].startswith("flowchart")


def test_exact_duplicates_of_golden_are_dropped():
    golden = [record("g1", "Złóż wniosek o urlop.", "flowchart TD\n  A --> B")]
    train = [record("t1", "Inny opis.", "flowchart  td\nA --> B"), record("t2", "złóż wniosek  o urlop."),
             record("t3", "Nowy proces.")]
    reasons = near_duplicates(train, golden, None, 0.9, "golden")
    assert reasons == {"t1": "same diagram as golden g1", "t2": "same description as golden g1"}


def test_refusals_are_not_duplicates_by_diagram():
    golden = [record("g1", "Lubię kawę.", "BRAK_PROCESU", "none")]
    assert near_duplicates([record("t1", "Pada deszcz.", "BRAK_PROCESU", "none")], golden, None, 0.9, "golden") == {}


def test_similar_descriptions_are_dropped_by_embedding():
    golden = [record("g1", "Reklamacja towaru w sklepie.")]
    train = [record("t1", "Reklamacja butów."), record("t2", "Rekrutacja pracownika.")]
    reasons = near_duplicates(train, golden, fake_embed, 0.9, "golden")
    assert list(reasons) == ["t1"] and "similarity 1.000 to golden g1" in reasons["t1"]


def test_take_is_fixed_and_nested():
    records = [record(f"t{i:03d}", f"Opis{i} x") for i in range(50)]
    small, large = take([records], 10), take([records], 30)
    assert small == take([records], 10) and {r["id"] for r in small} <= {r["id"] for r in large}
    assert take([records], None) == records and len(take([records], 50)) == 50


def test_take_keeps_earlier_subsets_when_a_pool_is_added():
    old = [record(f"t{i:03d}", f"Opis{i} x") for i in range(50)]
    new = [record(f"t{i:03d}", f"Opis{i} x") for i in range(50, 90)]
    before = {r["id"] for r in take([old], 30)}
    after = {r["id"] for r in take([old, new], 70)}
    assert before <= after and {r["id"] for r in old} <= after


def test_take_refuses_too_few_records():
    records = [record(f"t{i:03d}", f"Opis{i} x") for i in range(5)]
    with pytest.raises(ValueError, match="only 5"):
        take([records], 6)


def test_prepare_drops_val_records_close_to_train():
    golden = [record("g1", "Golden proces.")]
    train = [record("t1", "Faktura dla klienta."), record("t2", "Golden kopia.")]
    val = [record("v1", "Faktura korygująca."), record("v2", "Urlop pracownika.")]
    kept_train, kept_val, report = prepare([train], val, golden, fake_embed, 0.9, None)
    assert [r["id"] for r in kept_train] == ["t1"] and [r["id"] for r in kept_val] == ["v2"]
    assert "to train t1" in report["val_dropped"]["v1"] and report["train_out"] == 1


class FakeTokenizer:
    """Chat template: every message is `<role>content</role>`; the generation prompt is `<assistant>`. With thinking
    off an empty `<think></think>` follows `<assistant>`, as in the Qwen3 hybrid template."""

    def apply_chat_template(self, messages, add_generation_prompt=False, tokenize=True, enable_thinking=True):
        think = "" if enable_thinking else "<think></think>"
        text = "".join(
            f"<{m['role']}>{think if m['role'] == 'assistant' else ''}{m['content']}</{m['role']}>" for m in messages
        )
        if add_generation_prompt:
            text += f"<assistant>{think}"
        return {"input_ids": [ord(c) for c in text]}


def test_encode_masks_the_prompt():
    messages = to_chat(record("r1", "Opis."), "S")["messages"]
    encoded = encode(FakeTokenizer(), messages, 10_000)
    answer = "".join(chr(i) for i, label in zip(encoded["input_ids"], encoded["labels"]) if label != IGNORE)
    assert answer == messages[2]["content"] + "</assistant>"
    assert encode(FakeTokenizer(), messages, 10) is None


def test_encode_without_thinking_puts_the_empty_think_block_in_the_prompt():
    messages = to_chat(record("r1", "Opis."), "S")["messages"]
    encoded = encode(FakeTokenizer(), messages, 10_000, no_think=True)
    text = "".join(chr(i) for i in encoded["input_ids"])
    answer = "".join(chr(i) for i, label in zip(encoded["input_ids"], encoded["labels"]) if label != IGNORE)
    assert "<assistant><think></think>" in text and answer == messages[2]["content"] + "</assistant>"


def test_token_ids_accepts_lists_and_encodings():
    assert token_ids([1, 2]) == [1, 2] and token_ids({"input_ids": [3]}) == [3]


def test_checkpoints_are_in_training_order(tmp_path):
    for step in (100, 20, 3):
        (tmp_path / f"checkpoint-{step}").mkdir()
    (tmp_path / "training.json").write_text("{}")
    assert [p.name for p in checkpoints(tmp_path)] == ["checkpoint-3", "checkpoint-20", "checkpoint-100"]


def test_warmup_steps():
    assert warmup_steps(1000, 1, 4, 3, 0.03) == 22  # 250 steps per epoch, 750 in total
    assert warmup_steps(16, 1, 4, 2, 0.03) == 1


def test_layers_are_split_over_two_gpus():
    assert device_map(1) == {"": 0} and max_memory(1) is None
    assert device_map(2) == "auto" and max_memory(2) == {0: "5GiB", 1: "5GiB", "cpu": "0GiB"}
