from logging import getLogger
from pathlib import Path

from draive import setup_logging
from draive.fastapi import ServerContext, application
from draive.postgres import PostgresConnectionPool
from fastapi import FastAPI
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles

from chat.providers import disposables, presets
from chat.routes import conversation_router, technical_router

__all__ = [
    "app",
]

STATIC_PATH: Path = Path(__file__).parent / "static"

# configured before the request context is declared - `setup_logging` disables the
# loggers predating it, which would silence the one recording the requests
setup_logging("server")

app: FastAPI = application(
    # declares what the context of each request carries and owns the resources it is
    # built from - `application` installs its lifespan and the context middleware,
    # which enters a scope per request and answers with its trace headers
    ServerContext(
        # each available model is a preset - conversations select one by its name
        presets=presets(),
        disposables=(
            *disposables(),
            PostgresConnectionPool(),
        ),
        observability=getLogger("server"),
    ),
    routers=(
        conversation_router,
        technical_router,
    ),
    title="Chat",
    description="Chat example with a lightweight frontend served directly by FastAPI",
    version="0.1.0",
    openapi_url="/openapi.json" if __debug__ else None,
    docs_url="/swagger" if __debug__ else None,
    redoc_url="/redoc" if __debug__ else None,
)


# the whole frontend is a single static page talking to the api above
@app.get("/", include_in_schema=False)
async def index() -> Response:
    return FileResponse(STATIC_PATH / "index.html", media_type="text/html")


# markdown rendering libraries used by the page, vendored to work without a CDN
app.mount("/static", StaticFiles(directory=STATIC_PATH), name="static")
