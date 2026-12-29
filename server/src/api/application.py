from logging import Logger, getLogger

from draive import GuardrailsSafety, getenv_bool, setup_logging
from draive.fastapi import ServerContext, application
from draive.openai import OpenAI
from draive.opentelemetry import OpenTelemetry
from draive.postgres import (
    PostgresConfigurationRepository,
    PostgresConnectionPool,
    PostgresTemplatesRepository,
)
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware import Middleware

from api.config import VERSION
from api.otel import setup_telemetry
from api.routes import conversation_router, mcp_router, mcp_server, technical_router
from solutions.jwt import local_jwt_verification

__all__ = ("app",)

# configured before the request context is declared - `setup_logging` disables the
# loggers predating it (unless told otherwise), which would silence the ones used below
setup_logging(
    "api",
    # given explicitly, the default is read before `.env` is loaded
    debug=getenv_bool("DEBUG_LOGGING", default=__debug__),
    disable_existing_loggers=False,
)

logger: Logger = getLogger("api")
if __debug__:
    logger.warning("Starting DEBUG api...")

else:
    logger.info("Starting api...")

app: FastAPI = application(
    # declares what the context of each request carries and owns the resources it is
    # built from - `application` installs its lifespan and the context middleware,
    # which enters a scope per request and answers with its trace headers
    ServerContext(
        local_jwt_verification(),
        PostgresConfigurationRepository.prepare(),
        PostgresTemplatesRepository.prepare(),
        # mask what the default rules can mask, block the rest
        GuardrailsSafety("redacting"),
        disposables=(
            OpenAI(),
            PostgresConnectionPool(),
            mcp_server,
        ),
        # continue incoming traces when exporting is configured, log otherwise
        observability=OpenTelemetry.observability if setup_telemetry() else logger,
    ),
    routers=(
        conversation_router,
        mcp_router,
        technical_router,
    ),
    middleware=(
        Middleware(
            CORSMiddleware,
            # any page may call the api with a token it has got. Credentials are not allowed,
            # a page could use the cookies of its visitors and nothing here needs them
            allow_origins=("*",),
            allow_methods=("*",),
            allow_headers=("*",),
        ),
    ),
    title="AI API",
    version=VERSION,
    openapi_url="/openapi.json" if __debug__ else None,
    docs_url="/swagger" if __debug__ else None,
    redoc_url="/redoc" if __debug__ else None,
)
