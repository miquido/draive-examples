import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final, cast

import numpy as np
from draive import DisposableState, Embedded, State, TextEmbedding, asynchronous, ctx
from onnxruntime import InferenceSession
from tokenizers import CompiledTokenizer, Padding, Tokenizer, Truncation

__all__ = (
    "ONNXEmbeddingConfig",
    "ONNXException",
    "onnx_embedding",
)


class ONNXException(Exception):
    """Raised when loading or running a model fails."""


class ONNXEmbeddingConfig(State):
    batch_size: int = 32


def onnx_embedding(
    model_path: Path | str,
    /,
    *,
    execution_provider: str = "CPUExecutionProvider",
) -> DisposableState:
    """Text embedding with a model running within this process.

    Used as a disposable of a scope it provides `TextEmbedding` there, the same way as clients of
    remote services do. Files of the tokenizer are expected next to the model.
    """

    async def preparing() -> TextEmbedding:
        ctx.log_info(f"Loading onnx model from {model_path}")
        return _embedding(
            await _load_session(Path(model_path), execution_provider),
            await _load_tokenizer(Path(model_path).parent),
        )

    # loads the model when the scope opens, there is nothing to close with it
    return DisposableState.of(preparing)


def _embedding(session: InferenceSession, tokenizer: CompiledTokenizer, /) -> TextEmbedding:
    async def embedding(
        values: Sequence[Any],
        /,
        attribute: Callable[[Any], str] | None = None,
        *,
        config: ONNXEmbeddingConfig | None = None,
        **extra: Any,
    ) -> Sequence[Embedded[Any]]:
        # values are texts, unless there is an attribute to take a text from
        texts: Sequence[str] = [attribute(value) for value in values] if attribute else values
        batch_size: int = (config or ctx.state(ONNXEmbeddingConfig)).batch_size
        vectors: list[Sequence[float]] = []
        for start in range(0, len(texts), batch_size):
            vectors.extend(await _embed(session, tokenizer, texts[start : start + batch_size]))

        return [
            Embedded[Any](value=value, vector=vector)
            for value, vector in zip(values, vectors, strict=True)
        ]

    return TextEmbedding(embedding=embedding)


@asynchronous
def _load_session(path: Path, execution_provider: str) -> InferenceSession:
    try:
        return InferenceSession(path, providers=[execution_provider])

    except Exception as exc:  # errors of onnxruntime have no common base
        raise ONNXException(f"Loading model {path} failed: {exc}") from exc


@asynchronous
def _load_tokenizer(directory: Path) -> CompiledTokenizer:
    config: Mapping[str, Any] = json.loads((directory / "tokenizer_config.json").read_text())
    model_config: Mapping[str, Any] = json.loads((directory / "config.json").read_text())
    tokenizer: Tokenizer = Tokenizer.from_file(directory / "tokenizer.json")
    tokenizer.truncation = Truncation(
        max_length=min(
            config[limit] for limit in ("model_max_length", "max_length") if limit in config
        ),
    )
    tokenizer.padding = Padding(
        pad_id=model_config.get("pad_token_id", 0),
        pad_token=config["pad_token"],
    )
    # encoding is available only on the compiled tokenizer, which ignores any later edits
    return tokenizer.compile()


_TOKENS_OUTPUT_DIMENSIONS: Final[int] = 3  # text, token, vector


@asynchronous  # both the tokenizer and the session may be used by many threads at once
def _embed(
    session: InferenceSession,
    tokenizer: CompiledTokenizer,
    texts: Sequence[str],
    /,
) -> Sequence[Sequence[float]]:
    try:
        encodings = tokenizer.encode_batch(texts)
        inputs: Mapping[str, Sequence[Sequence[int]]] = {
            "input_ids": [encoding.ids for encoding in encodings],
            "attention_mask": [encoding.attention_mask for encoding in encodings],
            "token_type_ids": [encoding.type_ids for encoding in encodings],
        }
        # models take only some of the inputs, onnxruntime has no types
        outputs: Sequence[Any] = session.run(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            None,
            {
                accepted.name: np.array(inputs[accepted.name], dtype=np.int64)
                for accepted in cast(Sequence[Any], session.get_inputs())  # pyright: ignore[reportUnknownMemberType]
            },
        )

    except Exception as exc:
        raise ONNXException(f"Text embedding failed: {exc}") from exc

    vectors: np.ndarray[Any, np.dtype[np.float32]] = outputs[0]
    if vectors.ndim == _TOKENS_OUTPUT_DIMENSIONS:
        vectors = vectors[:, 0]  # CLS pooling - the first token stands for the whole text

    return vectors.tolist()
