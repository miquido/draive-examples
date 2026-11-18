# Chat

A chat example built on draive with a lightweight frontend served directly by FastAPI - a single
static page without any build step.

- streamed responses with reasoning, rendered as markdown (tables, code with copy, lists)
- tool calls shown live - the assistant can read the time, calculate and read web pages
- model picker across OpenAI and Gemini, switchable within a conversation
- image, audio, video, PDF and text attachments, sent as base64 and displayed in the conversation
- conversation threads kept in Postgres with history, reopening and deleting
- stop button, password sign in, light and dark theme

The api lives under `/api/chat` (`models`, `threads`, `prepare`, `{thread_id}`) and is documented at
`/swagger` when running in debug mode.

## Setup

To setup the project please use `make venv` command. Make sure to activate virtual environment by using `. ./.venv/bin/activate`. Preparing environment prepares a copy of a .env file where you can fill your configuration including api keys or urls for required services.

## Running

```
make sidekicks   # starts Postgres with docker compose
make migrations  # creates the database schema
make chat        # runs the chat at http://localhost:8888 (CHAT_PORT)
```

`make docker_run` builds and runs the whole setup with Docker Compose instead.

## Environment variables

### General

`PYTHONOPTIMIZE=0` - python interpreter optimization level, ensure running `PYTHONOPTIMIZE=2` in production otherwise application will run in debug mode.

`DEBUG_LOGGING=1` - enable or disable additional debug logging.

### Chat service

`CHAT_PORT=8888` - port used to run chat server.

`CHAT_PASSWORD=password` - optional password protecting the chat api (the page asks for it when set).

### Model providers

A provider is enabled by its key - set at least one. Only the models of enabled providers are offered
in the picker. Gemini models additionally accept audio and video attachments.

`OPENAI_API_KEY=` - API key to access OpenAI services.

`GEMINI_API_KEY=` - API key to access Gemini services.

### Postgres

`POSTGRES_DATABASE=postgres` - name of used postgres database.

`POSTGRES_HOST=localhost` - hostname of postgres service.

`POSTGRES_PORT=5432` - port of postgres service.

`POSTGRES_USER=postgres` - user to access postgres database.

`POSTGRES_PASSWORD=postgres` - password to access postgres database.

`POSTGRES_SSLMODE=disable` - SSL mode, see more at https://www.postgresql.org/docs/current/libpq-ssl.html#LIBPQ-SSL-SSLMODE-STATEMENTS.
