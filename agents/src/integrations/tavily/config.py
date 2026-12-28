from typing import Annotated, Literal

from draive import DefaultEnv, Sensitive, State

__all__ = ("TavilyConfig",)


class TavilyConfig(State):
    api_key: Annotated[str, Sensitive()] = DefaultEnv("TAVILY_API_KEY", required=True)
    search_url: str = "https://api.tavily.com/search"
    extract_url: str = "https://api.tavily.com/extract"
    max_results: int = 30
    search_topic: Literal["general", "news"] = "news"
    extract_depth: Literal["basic", "advanced"] = "basic"
    timeout: float = 20.0
