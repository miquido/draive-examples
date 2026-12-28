from collections.abc import Sequence
from typing import Final, Literal

from draive import State, getenv_str

__all__ = (
    "MAX_FILE_SIZE",
    "MAX_MESSAGE_LENGTH",
    "MAX_REQUEST_SIZE",
    "MODELS",
    "ChatModel",
    "available_models",
    "model_for",
)

Provider = Literal["openai", "gemini"]


class ChatModel(State):
    identifier: str
    label: str
    provider: Provider
    # attachments the model is able to process - anything else is rejected upfront
    accepts: Sequence[str]

    def supports(self, mime_type: str, /) -> bool:
        return mime_type.startswith(tuple(self.accepts))


_OPENAI_MEDIA: Final[Sequence[str]] = ("image/", "application/pdf", "text/")
_GEMINI_MEDIA: Final[Sequence[str]] = ("image/", "audio/", "video/", "application/pdf", "text/")

MODELS: Final[Sequence[ChatModel]] = (
    ChatModel(
        identifier="gpt-6.1-terra", label="GPT-6.1 Terra", provider="openai", accepts=_OPENAI_MEDIA
    ),
    ChatModel(
        identifier="gpt-5.4-mini", label="GPT-5.4 mini", provider="openai", accepts=_OPENAI_MEDIA
    ),
    ChatModel(identifier="gpt-5.5", label="GPT-5.5", provider="openai", accepts=_OPENAI_MEDIA),
    ChatModel(
        identifier="gemini-3.8-flash",
        label="Gemini 3.8 Flash",
        provider="gemini",
        accepts=_GEMINI_MEDIA,
    ),
)

# providers are enabled by their api keys - models of the others are not offered
_KEYS: Final[dict[str, str]] = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}


def available_models() -> Sequence[ChatModel]:
    return tuple(model for model in MODELS if getenv_str(_KEYS[model.provider]))


def model_for(identifier: str | None) -> ChatModel:
    models: Sequence[ChatModel] = available_models()
    if not models:
        raise ValueError("No model provider configured - set OPENAI_API_KEY and/or GEMINI_API_KEY")

    if identifier is None:
        return models[0]

    for model in models:
        if model.identifier == identifier:
            return model

    raise ValueError(f"Unknown or unavailable model: {identifier}")


# limits of a message - all of its request is held in memory while it is read
MAX_MESSAGE_LENGTH: Final[int] = 100_000
MAX_FILE_SIZE: Final[int] = 20 * 1024 * 1024
MAX_REQUEST_SIZE: Final[int] = 50 * 1024 * 1024
