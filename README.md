# Draive Examples

Examples of building with [draive](https://github.com/miquido/draive) - each one a small project of
its own, made to be read and copied from.

| Example | What it is | Start reading at |
| --- | --- | --- |
| [agents](agents) | press review written by a team of agents, shown at work as a live graph | `agents/src/features/agents/manager.py` |
| [chat](chat) | web chat with tools and attachments, rendered with [paive](https://github.com/miquido/paive) | `chat/src/features/chat/conversation.py` |
| [processing](processing) | analysis of a PDF document in steps | `processing/src/example/__main__.py` |
| [triage](triage) | support tickets turned into typed outcomes | `triage/src/features/triage.py` |
| [memory](memory) | agent which remembers and resumes interrupted work | `memory/src/example/__main__.py` |
| [server](server) | template of a chat API with a CLI client | `server/src/api/application.py` |
| [onnx](onnx) | text embedding with a local model | `onnx/src/integrations/onnx.py` |

## Where to find

| Feature | Example |
| --- | --- |
| Agents calling agents, handing over the output | [agents](agents) - `features/agents` |
| Observing agents with typed events, a live graph of their calls | [agents](agents) - `features/agents/activity.py`, `web` |
| Tools, telling the model about errors | [chat](chat) - `features/chat/tools.py`, [processing](processing) - `features/analysis.py` |
| Steps - sequences, loops, conditions, artifacts | [processing](processing) - `features`, [agents](agents) - `features/agents/writer.py` |
| Typed output - descriptions, constraints, invalid answers | [triage](triage) - `features/ticket.py`, `features/triage.py` |
| Decisions, routing to a step | [triage](triage) - `features/triage.py` |
| Agent with memory in Postgres, resuming interrupted work | [memory](memory) - `example/__main__.py`, `features/stocktaking.py` |
| Serving tools over MCP, behind the authorization of the application | [server](server) - `api/routes/mcp.py`, `features/calendar` |
| Using tools of an MCP server next to own ones | [chat](chat) - `chat/mcp.py`, `features/chat/tools.py` |
| Conversation with memory in Postgres | [chat](chat), [server](server) - `features` |
| Choosing a model at runtime with context presets | [chat](chat) - `chat/providers.py` |
| Images, documents and other media in messages | [chat](chat) - `chat/routes/conversation.py`, [processing](processing) - `features/transcription.py` |
| Evaluation with LLM judges and labeled cases | [agents](agents) - `features/agents/evaluation` |
| Guardrails on messages of users | [server](server) - `features/conversation/respond.py` |
| Prompts and model configuration kept in Postgres | [server](server) - `migrations/postgres`, `features/conversation/respond.py` |
| Integrating a service of your own | [agents](agents) - `integrations/tavily`, [server](server) - `solutions/jwt` |
| Providing a model of your own | [onnx](onnx) - `integrations/onnx.py` |
| Starlette and FastAPI applications, streamed responses | [chat](chat) - `chat/application.py`, [agents](agents) - `web`, [server](server) - `api` |
| OpenTelemetry | [server](server) - `api/otel.py` |
| Tests without a real model, web or database | `tests` of each example |

Paths are relative to `src` of the example.

## Running

Each example has its own `Makefile`, `pyproject.toml` and `uv.lock`. Run `make venv` inside of its
directory to install `uv` when it is missing or older than 0.14, copy `config/.env.example` to `.env` and prepare a virtual
environment, then activate it with `. ./.venv/bin/activate`. In all of them `make format`, `make lint`
and `make test` do what they say.

Examples use draive 0.128 on Python 3.15, except ONNX which stays on draive 0.118 and Python 3.14
until onnxruntime ships Python 3.15 wheels.

## License

MIT License

Copyright (c) 2024-2026 Miquido

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
