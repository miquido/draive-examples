# Agents

A press review prepared by a team of agents: the manager asks the curator for sources, hands each
group of them to a writer and all of the drafts to the chief editor, who picks the final articles.
Shows how to split work between agents and how to put them together with deterministic steps.

## What it shows

| Feature | Where |
| --- | --- |
| Agents used as tools of other agents, called concurrently | `src/features/agents/manager.py`, `curator.py` |
| Handing over the output - the chief editor answers in place of the manager | `src/features/agents/manager.py` |
| An agent made of steps - sources are fetched first, the model is not asked without them | `src/features/agents/writer.py` |
| A tool, with its result going straight to the output | `src/features/tools/news.py` |
| Integration of a service, replaceable in tests - `State` with functions and a configuration | `src/integrations/tavily` |
| Decoding responses of a third party into a `State` | `src/integrations/tavily/types.py`, `client.py` |
| Reading tagged output of a model | `src/features/agents/render.py` |
| Choosing the model provider when everything is put together | `src/example/__main__.py` |
| Evaluation with LLM judges, compared with human labels | `src/features/agents/evaluation` |
| Testing the whole team with a scripted model | `tests/test_press_review.py` |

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

## Evaluation

The suite scores press reviews (relevance, coverage, groundedness, truthfulness, factual accuracy and
a derived hallucination check) with LLM judges and checks the scores against labeled cases from
`press_review/cases.json`. It uses `OPENAI_API_KEY`:

```
python -m features.agents.evaluation.press_review_evaluator
```
