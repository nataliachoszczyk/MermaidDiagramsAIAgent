from types import SimpleNamespace
from unittest.mock import MagicMock

from mermaiddiagramsaiagent.app.server import CONTROLLER, FINE_TUNED, drawing_models, missing_models


def fake_client(*names: str) -> MagicMock:
    client = MagicMock()
    client.models.list.return_value = [SimpleNamespace(id=name) for name in names]
    return client


def test_fine_tuned_model_first_then_base_model_and_no_embedding_models():
    client = fake_client("bge-m3:latest", "a-model", CONTROLLER, FINE_TUNED)
    assert drawing_models(client) == [FINE_TUNED, CONTROLLER, "a-model"]


def test_base_model_first_when_the_fine_tuned_one_is_absent():
    assert drawing_models(fake_client("a-model", CONTROLLER)) == [CONTROLLER, "a-model"]


def test_missing_models_keeps_order_and_skips_duplicates_and_pulled_ones():
    client = fake_client(CONTROLLER)
    assert missing_models(client, [FINE_TUNED, CONTROLLER, FINE_TUNED]) == [FINE_TUNED]
    assert missing_models(fake_client(FINE_TUNED, CONTROLLER), [FINE_TUNED, CONTROLLER]) == []
