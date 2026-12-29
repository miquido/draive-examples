ARG PYTHON_TAG=3.15

# CHAT SERVER #

# the chat server runs under granian - the same way `make chat` runs it locally
FROM python:${PYTHON_TAG}-slim AS chat_builder
# copy only the parts needed for production
COPY ./src/features ./src/features
COPY ./src/chat ./src/chat
# install dependencies and packages
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT="/usr/local/"
ENV PYTHONPATH="/src"

RUN --mount=type=bind,source=./uv.lock,target=./uv.lock \
  --mount=type=bind,source=./pyproject.toml,target=./pyproject.toml \
  uv sync --locked --no-dev --link-mode copy --compile-bytecode --project ./ --extra chat

FROM chat_builder AS chat

RUN apt-get update \
  && apt-get upgrade -y \
  && apt-get -y autoremove \
  && apt-get clean \
  && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# serve as an unprivileged user
RUN useradd --system --create-home --home-dir /home/chat chat

# asyncpg reads connection defaults out of the home directory
ENV HOME=/home/chat

USER chat

# unprivileged port - the server does not run as root
EXPOSE 8080

CMD ["granian", "--interface", "asgi", "--host", "0.0.0.0", "--port", "8080", "chat:app"]

# Migrations service #

FROM python:${PYTHON_TAG} AS migrations_builder

# copy only the parts needed for production
COPY ./src/features ./src/features
COPY ./src/migrations ./src/migrations
# install dependencies and packages
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT="/usr/local/"

RUN --mount=type=bind,source=./uv.lock,target=./uv.lock \
  --mount=type=bind,source=./pyproject.toml,target=./pyproject.toml \
  uv sync --locked --no-dev --link-mode copy --compile-bytecode --project ./ --extra migrations

FROM migrations_builder AS migrations

RUN apt-get update \
  && apt-get upgrade -y \
  && apt-get -y autoremove \
  && apt-get clean \
  && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# run as an unprivileged user
RUN useradd --system --create-home --home-dir /home/chat chat

# asyncpg reads connection defaults out of the home directory
ENV HOME=/home/chat

USER chat

CMD ["python", "-m", "migrations"]
