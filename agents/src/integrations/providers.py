from collections.abc import Sequence

from draive import Disposable, State, getenv_str
from draive.gemini import Gemini, GeminiConfig
from draive.httpx import HTTPXClient
from draive.openai import OpenAI, OpenAIResponsesConfig

from integrations.tavily import TavilyConfig, tavily

__all__ = (
    "agents_scope",
    "default_model",
    "default_provider",
    "model_provider",
)


def default_model() -> str:
    # prompts are tuned to a model - GPT-6 ones follow the review rules of the chief editor so
    # strictly that no article is left
    return getenv_str("PRESS_REVIEW_MODEL", default="gpt-5.4-mini")


def default_provider() -> str:
    return getenv_str("PRESS_REVIEW_MODEL_PROVIDER", default="openai")


def model_provider(
    provider: str,
    *,
    model: str,
) -> tuple[OpenAI, OpenAIResponsesConfig] | tuple[Gemini, GeminiConfig]:
    """Client of the provider and the configuration choosing its model, both to put in a scope."""
    match provider.lower():
        case "openai":
            return OpenAI(), OpenAIResponsesConfig(model=model)

        case "gemini":
            return Gemini(), GeminiConfig(model=model)

        case _:
            raise ValueError("The provider must be 'openai' or 'gemini'")


def agents_scope(
    provider: Disposable,
    model: State,
) -> tuple[Sequence[State], Sequence[Disposable]]:
    """What the agents find in the scope they work in - its state and disposables."""
    return (model, tavily(), TavilyConfig()), (provider, HTTPXClient())
