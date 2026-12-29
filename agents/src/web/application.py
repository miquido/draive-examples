from logging import getLogger

from draive import getenv_bool, setup_logging
from draive.starlette import ServerContext
from paive import application
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.routing import Route

from integrations.providers import agents_scope, default_model, default_provider, model_provider
from web import routes
from web.runs import RunsMemory
from web.views import STYLES

__all__ = (
    "app",
    "web_application",
)


def app() -> Starlette:
    """The application working with the services and keys set in the environment."""
    # before the request context is declared - `setup_logging` disables the loggers predating it
    # (unless told otherwise), also that of granian telling why the server did not start
    setup_logging(
        "server",
        # given explicitly, the default is read before `.env` is loaded
        debug=getenv_bool("DEBUG_LOGGING", default=__debug__),
        disable_existing_loggers=False,
    )
    state, disposables = agents_scope(*model_provider(default_provider(), model=default_model()))
    return web_application(
        ServerContext(
            STYLES,
            *state,
            # the runs are first, so they are told to stop before what they use closes
            disposables=(RunsMemory(), *disposables),
            observability=getLogger("server"),
        )
    )


def web_application(context: ServerContext) -> Starlette:
    # paive refuses requests which change anything when they come from other sites
    return application(
        context,
        routes=(
            Route("/", routes.start_page),
            Route("/runs", routes.start_run, methods=["POST"]),
            Route("/runs/{run:uuid}", routes.run_page),
            Route("/runs/{run:uuid}/updates", routes.run_updates),
            Route("/runs/{run:uuid}/changes", routes.run_changes),
            Route("/runs/{run:uuid}/stop", routes.stop_run, methods=["POST"]),
        ),
        # there is no sign in, so a site can't be let to pose as this one by pointing its own name
        # at this computer (DNS rebinding)
        middleware=(Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),),
    )
