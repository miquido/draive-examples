# Agents example

Example of AI based agents processing - a press review prepared by a team of agents. The manager
coordinates agents searching the web with Tavily, curating the findings, writing the review and
editing it into the final result.

Setup the project using:
```
make venv
```

Fill `.env` with `TAVILY_API_KEY` and the key of the used provider - `OPENAI_API_KEY` (default) or
`GEMINI_API_KEY`.

Run with an activated venv (`. ./.venv/bin/activate`):
```
python -m example --subject "Your press review subject here"
```

Optional arguments: `--days-back` (default 30), `--language` (default `en-US`), `--country`,
`--articles-target` (default 5), `--model` and `--provider` (default `gpt-5-mini` on `openai`, also
set by `PRESS_REVIEW_MODEL` and `PRESS_REVIEW_MODEL_PROVIDER`).

## Evaluation

`features.agents.evaluation` contains an evaluator suite scoring the press reviews (relevance,
coverage, groundedness, truthfulness, factual accuracy and a derived hallucination check) with LLM
judges, checked against labeled cases from `press_review/cases.json`. It uses `OPENAI_API_KEY`. Run it using:
```
python -m features.agents.evaluation.press_review_evaluator
```
