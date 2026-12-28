# Draive Examples

Examples of [draive](https://github.com/miquido/draive) library usage.

Each example is a standalone project with its own `Makefile`, `pyproject.toml` and `uv.lock`.
Run `make venv` inside an example directory to install the pinned `uv`, copy `config/.env.example`
to `.env` and prepare a virtual environment. Examples use draive 0.128 on Python 3.15, except ONNX
which stays on draive 0.118 / Python 3.14 until onnxruntime ships Python 3.15 wheels.

## Agents

Multi-agent press review - agents search the web (Tavily), curate, write and edit a review of
a given subject. Includes an evaluation suite scoring the reviews with LLM judges.

## Chat

Locally running chat with a frontend rendered by the server with paive on Starlette. Allows selecting
from OpenAI and Gemini models, streams responses with tool calls and accepts image, audio, video, PDF
and text attachments. Conversations are kept in Postgres.

## ONNX

Custom embedding model running locally with onnx.

## Processing

Example of multi-stage data pipeline - analysis of a PDF document with Gemini.

## Server

Backend-only AI server template - FastAPI on Granian with a streaming chat endpoint, JWT
authorization, Postgres, OpenTelemetry, Docker setup and a CLI client.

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
