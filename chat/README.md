# Chat

A chat example built on [draive](https://github.com/miquido/draive) with a frontend rendered by the
server with [paive](https://github.com/miquido/paive) - typed Python views, without any build step.

- streamed responses with reasoning, rendered as markdown
- tool calls shown live - the assistant can read the time, calculate and read web pages
- model picker across OpenAI and Gemini, switchable within a conversation
- image, audio, video, PDF and text attachments, limited to what the chosen model accepts
- conversation threads kept in Postgres with history, reopening and deleting
- stop button, password sign in, light and dark theme

## How it works

- `src/features/chat` - the conversation, its tools and threads, without anything of the web
- `src/chat/views.py` - what the pages are made of
- `src/chat/routes` - requests answered with the pages, their fragments and streams
- `src/chat/providers.py` - the available models, each selected by a context preset
- `src/chat/access.py` - the password and signed sessions
- `src/chat/application.py` - puts it all together

The answer is streamed within the response to the message, so stopping it or leaving the page
cancels the model and its tools as well. A message and its answer are stored together once the answer
is complete - after a stopped or failed one the conversation continues as if it was never sent.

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

`CHAT_PASSWORD=password` - optional password protecting the chat, leave it empty to open the chat to anyone. Changing it signs everyone out. The session cookie is marked as secure when the server is reached over https - behind a proxy terminating TLS wrap the application with `granian.utils.proxies.wrap_asgi_with_proxy_headers`, trusting only that proxy.

The assistant reads only web pages with public addresses. An address may still change between the check and the connection (DNS rebinding) - limit the outgoing traffic of the server where its private network matters.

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
