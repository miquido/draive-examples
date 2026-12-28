# Chat

A web chat with conversations kept in Postgres. Its frontend is rendered by the server with
[paive](https://github.com/miquido/paive) - typed Python views, without any build step. Shows how to
put a conversation with tools and attachments behind a user interface.

- streamed responses with reasoning, rendered as markdown
- tool calls shown live - the assistant can read the time, calculate and read web pages
- more tools from an MCP server, when one is configured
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
| Tools of an MCP server next to own ones, the chat works on when it fails | `src/chat/mcp.py`, `src/features/chat/tools.py` |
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

## Tools of another service

The chat is also an MCP client: it offers the tools of the server at `MCP_SERVER_URL` to the model
next to its own. The [server](../server) example has some, counting working days. To run both start
the server first:

```
cd ../server
make sidekicks   # and the other commands from its README, each in its own terminal
make migrations
make api
make token       # prints the token for the chat, valid for a day
```

Both examples use the same ports by default, so change those of the chat in its `.env`:

```
CHAT_PORT=8889
POSTGRES_PORT=5433
MCP_SERVER_URL=http://127.0.0.1:8888/mcp
MCP_SERVER_TOKEN=<printed by make token>
```

Then start the chat as above and ask for the date 10 working days from now.

With Docker Compose use `make docker_run` in both directories, the server first, and
`MCP_SERVER_URL=http://host.docker.internal:8888/mcp` - each project has a network of its own, so the
chat goes through the port published by the server. `make token` works the same.

What happens when the server is not available:

- while the chat starts - it does not start, a wrong address or token shows up at once
- before a message - the model gets only the own tools of the chat, a warning is logged. When the
  server is silent instead of refusing the connection, the message waits up to 20 seconds for it
- during an answer - the step of the tool shows Failed and the model answers without its result

The tools of the `server` example are listed again for each message, so they are back as soon as it
is. The token is read only at the start: once it expires the chat is left with its own tools, until
it is started again with a new one.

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

### MCP server

`MCP_SERVER_URL=` - optional address of an MCP server (Streamable HTTP), the chat uses only its own tools without it. The server gets the arguments the model gives to its tools and its results are read by the model - use one you trust, over https unless it is local.

`MCP_SERVER_TOKEN=` - bearer token sent to that address only, never logged or shown.

### Postgres

`POSTGRES_DATABASE=postgres` - name of used postgres database.

`POSTGRES_HOST=localhost` - hostname of postgres service.

`POSTGRES_PORT=5432` - port of postgres service.

`POSTGRES_USER=postgres` - user to access postgres database.

`POSTGRES_PASSWORD=postgres` - password to access postgres database.

`POSTGRES_SSLMODE=disable` - SSL mode, see more at https://www.postgresql.org/docs/current/libpq-ssl.html#LIBPQ-SSL-SSLMODE-STATEMENTS.
