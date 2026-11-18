from collections.abc import Sequence
from typing import Final

from draive import ContextPresets, GenerativeModel, getenv_str
from draive.gemini import Gemini, GeminiConfig
from draive.openai import OpenAI, OpenAIResponsesConfig

from chat.config import available_models

__all__ = (
    "disposables",
    "presets",
)

# clients of the providers with api keys - prepared by the server context, which keeps them
# open for the whole application lifetime. They do not set the generative model themselves
# (`features=()`) - the model is selected by a preset, see `presets`
_OPENAI: Final[OpenAI | None] = OpenAI(features=()) if getenv_str("OPENAI_API_KEY") else None
_GEMINI: Final[Gemini | None] = Gemini(features=()) if getenv_str("GEMINI_API_KEY") else None


def disposables() -> Sequence[OpenAI | Gemini]:
    return tuple(client for client in (_OPENAI, _GEMINI) if client is not None)


def presets() -> Sequence[ContextPresets]:
    """Presets selecting each available model, named after the model identifier.

    A conversation enters `ctx.scope("<model identifier>")` to respond using the model.
    """
    prepared: list[ContextPresets] = []
    for model in available_models():
        if model.provider == "openai" and _OPENAI is not None:
            prepared.append(
                ContextPresets.of(
                    model.identifier,
                    GenerativeModel(generating=_OPENAI.completion),
                    OpenAIResponsesConfig(model=model.identifier),
                )
            )

        elif model.provider == "gemini" and _GEMINI is not None:
            prepared.append(
                ContextPresets.of(
                    model.identifier,
                    GenerativeModel(generating=_GEMINI.completion),
                    GeminiConfig(model=model.identifier),
                )
            )

    return tuple(prepared)
