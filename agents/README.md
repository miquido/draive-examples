# Agents

A press review prepared by a team of agents: the manager asks the curator for sources, hands each
group of them to a writer and all of the drafts to the chief editor, who picks the final articles.
Shows how to split work between agents and how to put them together with deterministic steps. Run it
in a terminal or in a browser, where the team is drawn as a live graph of who called whom.

## What it shows

| Feature | Where |
| --- | --- |
| Agents used as tools of other agents, called concurrently | `src/features/agents/manager.py`, `curator.py` |
| Handing over the output - the chief editor answers in place of the manager | `src/features/agents/manager.py` |
| An agent made of steps - sources are fetched first, the model is not asked without them | `src/features/agents/writer.py` |
| A tool, with its result going straight to the output | `src/features/tools/news.py` |
| Integration of a service, replaceable in tests - `State` with functions and a configuration | `src/integrations/tavily` |
| Decoding responses of a third party into a `State` | `src/integrations/tavily/types.py`, `client.py` |
| Reading tagged output of a model | `src/features/agents/render.py`, `reading.py` |
| Agents telling what they do with typed events, without knowing who listens | `src/features/agents/activity.py` |
| Observing what a model is asked and what it answers by wrapping its state | `src/features/agents/activity.py` |
| Choosing the model provider when everything is put together | `src/integrations/providers.py`, `src/example/__main__.py` |
| Work which outlives the request that started it - watched, stopped and closed with the application | `src/web/runs.py` |
| A live graph rendered with [paive](https://github.com/miquido/paive) - typed Python views, no JavaScript of our own | `src/web/team.py`, `src/web/routes.py` |
| The exchange of an agent with its model as a live chat, tool calls included | `src/web/exchange.py` |
| Evaluation with LLM judges, compared with human labels | `src/features/agents/evaluation` |
| Testing the whole team with a scripted model | `tests/test_press_review.py`, `tests/test_web.py` |

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`TAVILY_API_KEY` and the key of the used provider - `OPENAI_API_KEY` (default) or `GEMINI_API_KEY`.

## Running

```
make example SUBJECT="Your press review subject here"
```

or with more options:

```
python -m example --subject "Your press review subject here" --days-back 7 --language en-GB
```

Optional arguments: `--days-back` (default 30), `--language` (default `en-US`), `--country` (default
`global`), `--articles-target` (default 5), `--model` and `--provider` (default `gpt-5.4-mini` on
`openai`, also set by `PRESS_REVIEW_MODEL` and `PRESS_REVIEW_MODEL_PROVIDER`). Choose both together, a
model belongs to its provider.

## Watching the agents

```
make web   # runs the web page at http://127.0.0.1:8890 (WEB_PORT)
```

Each box of the graph is one call of an agent, it appears when the call starts. Pick one to read its
whole exchange as a chat, also while it works: what it was asked, the tools it called and what it
answered. "Show raw" gives the exact text. "Read the press review" takes the place of "Stop" when the
run is done.

A run goes on when its page is closed. The start page lists the latest ones - open one you do not need
and stop it there. The language, the country and the model are not a part of the form: the first two can
be set only in the terminal, the model and its provider also with `PRESS_REVIEW_MODEL` and
`PRESS_REVIEW_MODEL_PROVIDER`.

There is no sign in and each run costs money on your keys, so the server listens on this computer only
and refuses requests of other sites which would change something. Add a sign in, like the
[chat](../chat) has, before letting anyone else reach it - then change `--host` of `make web` in the
`Makefile` and `allowed_hosts` in `src/web/application.py`. At most two runs work at once. The latest
ten runs are kept in the memory of the server and are gone when it stops.

## Evaluation

The suite scores press reviews (relevance, coverage, groundedness, truthfulness, factual accuracy and
a derived hallucination check) with LLM judges and checks the scores against labeled cases from
`press_review/cases.json`. It uses `OPENAI_API_KEY`:

```
python -m features.agents.evaluation.press_review_evaluator
```
