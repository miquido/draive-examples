# Chat

A web chat with conversations kept in Postgres. Its frontend is rendered by the server with
[paive](https://github.com/miquido/paive) - typed Python views, without any build step. Shows how to
put a conversation with tools and attachments behind a user interface.

- streamed responses with reasoning, rendered as markdown
- tool calls shown live - the assistant can read the time, calculate and read web pages
- model picker across OpenAI and Gemini, switchable within a conversation
- image, audio, video, PDF and text attachments, limited to what the chosen model accepts
- history of conversations, reopening and deleting
- stop button, password sign in, light and dark theme

## What it shows

| Feature | Where |
| --- | --- |
| Conversation with tools and memory in Postgres | `src/features/chat/conversation.py` |
| Changing what a memory does - a thread deleted while it is answered stays deleted | `src/features/chat/conversation.py` |
| Tools reporting errors to the model, one safely reading pages it asks for | `src/features/chat/tools.py` |
| Turning streamed chunks and stored turns into the same content | `src/features/chat/content.py` |
| Models of many providers, each selected by a context preset | `src/chat/providers.py` |
| Files sent to the model with a message | `src/chat/routes/conversation.py` |
| Views, their parts updated in place, streaming into a page | `src/chat/views.py`, `src/chat/routes` |
| Password and signed sessions without a server side store | `src/chat/access.py` |
| Putting it all together as a Starlette application | `src/chat/application.py` |
| Testing with a stub model, web and memory | `tests` |

The answer is streamed within the response to the message, so stopping it or leaving the page
cancels the model and its tools as well. A message and its answer are stored together once the answer
is complete - after a stopped or failed one the conversation continues as if it was never sent.

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`OPENAI_API_KEY`, `GEMINI_API_KEY` or both.

## Running

```
make sidekicks   # starts Postgres with docker compose
make migrations  # creates the database schema
make chat        # runs the chat at http://localhost:8888 (CHAT_PORT)
```

`make sidekicks` and `make chat` keep running, use a separate terminal for each. `make docker_run` builds and runs the whole setup with Docker Compose instead.

## Environment variables

### General

`PYTHONOPTIMIZE=0` - python interpreter optimization level, ensure running `PYTHONOPTIMIZE=2` in production otherwise application will run in debug mode. In `.env` it applies to `make docker_run` only, export it in the shell for `make chat`.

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
