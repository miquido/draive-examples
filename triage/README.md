# Triage

Support tickets turned from text into a typed outcome: a reply, a request for missing details or an
escalation to a person. Shows how to get types and decisions out of a model, let them choose the
path of the flow, and what to do when an answer is not valid.

## What it shows

| Feature | Where |
| --- | --- |
| Types a model fills in - descriptions, a pattern, verified constraints | `src/features/ticket.py` |
| A missing value told by the model instead of made up | `src/features/ticket.py` |
| Generating a typed `State` with `ModelGeneration` | `src/features/triage.py` |
| Rating on a scale with `DecisionGeneration`, each level carrying data of your own | `src/features/triage.py` |
| The model choosing one of the steps with `Step.route` | `src/features/triage.py` |
| Asking again after an invalid answer, then falling back to a person | `src/features/triage.py` |
| Decisions made by a general purpose model | `src/example/__main__.py` |
| Testing each path and invalid answers with a scripted model | `tests/test_triage.py` |

## When the answer is invalid

OpenAI gets the type as a strict schema, so the category, the pattern of the order number and the
presence of each field are enforced there. Rules missing in the strict
schema, like the length of the summary, are told in the description and verified on our side.

An answer breaking any of them fails to decode, and a decision out of its options is refused as
well. The step asks once more, repeating only its own work, and when that does not help the ticket
goes to a person, with the urgency when it is already known. Failures of the provider, like a rate
limit, are not about the answer - those are raised.

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`OPENAI_API_KEY`.

## Running

```
make example                                                # a sample ticket
make example TICKET="How do I return shoes I have not worn?"
make example TICKET="I was charged twice for ORD-123456, give me my money back!"
```

Set `DEBUG_LOGGING=1` in `.env` to see what happens inside.
