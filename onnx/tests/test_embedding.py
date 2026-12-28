import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from draive import State, TextEmbedding, ctx
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from integrations import onnx


class Session:
    """Stands for a loaded model - the vector of each token is its id and its position."""

    def __init__(self, path: Path, providers: Sequence[str]) -> None:
        self.batches: list[Mapping[str, Any]] = []

    def get_inputs(self) -> Sequence[Any]:
        return (SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask"))

    def run(self, outputs: None, inputs: Mapping[str, Any]) -> Sequence[Any]:
        self.batches.append(inputs)
        ids = inputs["input_ids"]
        return (np.stack((ids, np.broadcast_to(np.arange(ids.shape[1]), ids.shape)), axis=-1),)


@pytest.fixture
def model(tmp_path: Path) -> Path:
    tokenizer = Tokenizer(WordLevel({"[PAD]": 0, "[UNK]": 1, "one": 2, "two": 3}, "[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    tokenizer.save(tmp_path / "tokenizer.json")
    (tmp_path / "config.json").write_text(json.dumps({"pad_token_id": 0}))
    (tmp_path / "tokenizer_config.json").write_text(
        json.dumps({"model_max_length": 3, "pad_token": "[PAD]"})
    )
    return tmp_path / "model.onnx"


class Note(State):
    content: str


@pytest.mark.asyncio
async def test_texts_and_states_are_embedded_in_batches(
    model: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = Session(model, ())
    monkeypatch.setattr(onnx, "InferenceSession", lambda *_, **__: session)

    async with ctx.scope(
        "test",
        onnx.ONNXEmbeddingConfig(batch_size=2),
        disposables=(onnx.onnx_embedding(model),),
    ):
        texts = await TextEmbedding.embed_many(("one", "two one two one", "unknown"))
        note = await TextEmbedding.embed(Note(content="two"), attribute=Note._.content)

    # the first token stands for the whole text
    assert [element.vector for element in texts] == [(2, 0), (3, 0), (1, 0)]
    assert (note.value, note.vector) == (Note(content="two"), (3, 0))
    # padded up to the longest text of a batch, truncated to what the model takes
    assert session.batches[0]["input_ids"].tolist() == [[2, 0, 0], [3, 2, 3]]
    assert session.batches[0]["attention_mask"].tolist() == [[1, 0, 0], [1, 1, 1]]
    assert len(session.batches) == 3


@pytest.mark.asyncio
async def test_failure_of_the_model_is_translated(
    model: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing(outputs: None, inputs: Mapping[str, Any]) -> Sequence[Any]:
        raise RuntimeError("Invalid input")

    session = Session(model, ())
    session.run = failing
    monkeypatch.setattr(onnx, "InferenceSession", lambda *_, **__: session)

    async with ctx.scope("test", disposables=(onnx.onnx_embedding(model),)):
        with pytest.raises(onnx.ONNXException, match="Invalid input"):
            await TextEmbedding.embed("one")


@pytest.mark.asyncio
async def test_missing_model_is_reported(model: Path) -> None:
    with pytest.raises(onnx.ONNXException, match="Loading model"):
        async with ctx.scope("test", disposables=(onnx.onnx_embedding(model),)):
            pass
