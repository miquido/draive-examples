# Memory

An agent taking care of a warehouse, with its memory in Postgres. It does work of many steps, which
continues where it stopped after the process was killed, and answers questions about what it did in
earlier runs. All of the persistence comes from draive.

## What it shows

| Feature | Where |
| --- | --- |
| Agent with a persistent memory | `src/features/stocktaking.py`, `src/example/__main__.py` |
| Resuming interrupted work with `Agent.resume` | `src/example/__main__.py` |
| A tool safe to run again after an interruption, and one which is not | `src/features/stocktaking.py` |
| Tools telling about their progress with events | `src/features/stocktaking.py` |
| Schema of the memory created by its own migration | `src/migrations/__main__.py` |
| Testing interruptions with a scripted model and an in-process memory | `tests/test_stocktaking.py` |

The memory stores each answer of the model and each result of a tool as soon as it is there, so
only the call which was running is lost. When the agent resumes, `count_shelf` runs again because it
uses `retry`, while an interrupted `order_product` is reported to the model - it may have been done.

This is about agents. draive has hooks for storing the state of a `Step` pipeline
(`Step.preserving_state`, `Step.restoring_state`), but no storage for them.

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`OPENAI_API_KEY`.

## Running

```
make sidekicks   # starts Postgres with docker compose, keeps running - use a separate terminal
make migrations  # creates the database schema
make example     # starts the stocktaking
```

Interrupt it while it counts with ctrl+c, or kill it with `pkill -9 -f "m example"`, and run
`make example` again. Shelves which were already counted are not counted again. Once it is done ask
about it:

```
make example MESSAGE="What did you order the last time?"
```

All runs share a single conversation. To start from the beginning remove the database with
`docker compose down --volumes`, then run `make sidekicks` and `make migrations` again.

Set `DEBUG_LOGGING=1` in `.env` to see what happens inside.
