# Server

A template of an AI server: a chat API with streamed responses, authorization, telemetry and Docker
setup, without a frontend. Shows how to build a service whose prompts and models are changed in the
database, not in the code - templates are cached for up to 10 minutes.

## What it shows

| Feature | Where |
| --- | --- |
| Request context with its resources, put together in one place | `src/api/application.py` |
| Conversation with memory in Postgres, streamed as Server-Sent Events | `src/features/conversation/respond.py` |
| Model configuration and prompt templates loaded from Postgres | `src/features/conversation/respond.py` |
| Migrations - the schema comes with draive, the initial contents are defined here | `src/migrations/postgres` |
| Guardrails masking or refusing unsafe messages | `src/api/application.py`, `src/features/conversation/respond.py` |
| Own replaceable service, without anything of the web | `src/solutions/jwt` |
| Authorized routes, with claims of the token in the context | `src/api/authorization.py` |
| Tools served to other applications over MCP, behind the same tokens | `src/api/routes/mcp.py`, `src/features/calendar` |
| OpenTelemetry, enabled by a single environment variable | `src/api/otel.py` |
| Testing with a stub model and repositories in memory | `tests` |

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`OPENAI_API_KEY`.

## Running

```
make sidekicks   # starts Postgres with docker compose
make migrations  # creates the schema and seeds configuration and templates
make api         # serves the api at http://127.0.0.1:8888 (SERVER_HOST / SERVER_PORT)
make cli         # chats with the running api
```

`SERVER_WORKERS` (default 2) and `SERVER_THREADS` (default 1) tune `make api`; the Docker image runs
granian directly and uses `GRANIAN_WORKERS` instead. The CLI targets `CLI_API_BASE_URL` (defaults to
the server address). `make sidekicks` and `make api` keep running, use a separate terminal for each.

## Make commands

- `make venv` – installs `uv` when it is missing or older than 0.14, clones `.env`, prepares git hooks (when the example is its own repository), and syncs a managed Python 3.15 virtualenv.
- `make sync` / `make update` – syncs or upgrades dependencies using `uv` so the lockfile stays authoritative.
- `make format` – applies Ruff fixes and formatting.
- `make lint` – runs Bandit security checks, Ruff lint, and Pyright type analysis.
- `make test` – runs the tests, without a model or a database.
- `make api` – starts the FastAPI + Granian server (`python -m api`), perfect for local dev.
- `make cli` – launches the sample chat client; accepts `THREAD_ID` to resume conversations.
- `make token` – prints a token for another client of the server, valid for a day.
- `make docker_run` – rebuilds and runs the API service via Docker Compose; `make sidekicks` brings up Postgres helpers.
- `make migrations` – executes `python -m migrations` so schema changes stay in sync with Postgres.

## MCP

`POST /mcp` serves tools counting working days over the
[Model Context Protocol](https://modelcontextprotocol.io) (Streamable HTTP), for any assistant able
to use them. The tools only calculate - tokens are not bound to users here, so nothing stored by the
server is available through them.

- `src/features/calendar/tools.py` defines the tools, the same way as for a model used directly.
- `src/api/routes/mcp.py` makes an `MCPServer` of them and routes to its endpoint.
- `src/api/application.py` lists that server among the resources of the request context, it does not
  answer without it.

The [chat](../chat) example is ready to use them, its README tells how to run both. Any other client
has to speak MCP version `2026-07-28` and send `Authorization: Bearer <token>`, `make token` prints
one.

The endpoint answers only when it is reached by one of the names in `MCP_ALLOWED_HOSTS` (separated
by commas, with an optional port), other ones get 421. The default is the local machine, Docker
Compose adds `host.docker.internal` - set the public name when deploying. Web pages can't call it, a
request with an `Origin` gets 403.

## Authorization

- The conversation routes are wrapped with `JWTAuthorizedAPIRoute` and the MCP endpoint with `JWTAuthorizedEndpoint`, so requests must send `Authorization: Bearer <token>` headers containing RS256 or ES256 JWTs with `iss`, `aud`, and `exp` claims. `/health` is public.
- Tokens have to be issued by `AUTH_TOKEN_ISSUER` for `AUTH_TOKEN_AUDIENCE`, others get 403 even when signed with a known key. The server does not start without both. To demand more, like a role, pass the expected values as `claims` of `JWTVerification.verify` in `src/api/authorization.py`.
- Web pages of any origin may call the API with a token of their own, but not with credentials kept by the browser, like cookies. List your origins in `src/api/application.py` to narrow it.
- Point the server at your signing keys by setting `AUTH_TOKEN_SETS` to a JSON Web Key Set (see `config/.env.example` for the format). Rotating keys is just a matter of updating that env var and restarting.
- The key pair in `config/.env.example` is public and for local use only. Replace it before deploying.
- For the bundled CLI you can either paste a ready-made token into `CLI_API_TOKEN` or let it mint one on the fly by providing `AUTH_TOKEN_PRIVATE_KEY` (PEM string), `AUTH_TOKEN_ISSUER`, and `AUTH_TOKEN_AUDIENCE`.
- Custom clients only need to generate a compatible JWT with all of these claims and include it in the `Authorization` header, making it easy to hook the template into your own IAM or identity provider.
