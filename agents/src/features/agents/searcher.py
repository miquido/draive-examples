from draive import Agent, Toolbox

from features.agents.activity import observed
from features.tools import search_news

__all__ = ("searcher_agent",)

SEARCHER_INSTRUCTIONS = """
<goal>
Search for recent news sources for the assigned task.
</goal>

<rules>
- Use `search_news` tool to find news sources.
- Provide all `search_news` arguments according to the task description.
- Preserve the requested topic, time range, language, and country as closely as the tool allows.
- If the topic is broad, prefer one focused search per concrete subtopic instead of one vague search.
- Request all searches, at most four, in a single turn. Their results are returned directly as your\
 output, there is no other turn to search again or to comment on them.
- Optimize for diverse raw material to form distinct topic groups.
</rules>
""".strip()  # noqa: E501

searcher_agent = observed(
    Agent.generative(
        "searcher",
        description="Finds relevant leads and sources given the topic, locale and time period.",
        instructions=SEARCHER_INSTRUCTIONS,
        tools=Toolbox.of(
            search_news,
            suggesting=True,
        ),
    )
)
