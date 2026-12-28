from logging import getLogger

from draive import getenv_bool, getenv_str, setup_logging
from draive.httpx import HTTPXClient
from draive.postgres import PostgresConnectionPool
from draive.starlette import ServerContext
from paive import application
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Route

from chat import routes
from chat.access import Access, AccessMiddleware
from chat.mcp import mcp_clients
from chat.providers import disposables, presets
from chat.views import STYLES

__all__ = ("app",)

# configured before the request context is declared - `setup_logging` disables the
# loggers predating it (unless told otherwise), which would silence the one recording the
# requests and that of granian, telling why the application did not start
setup_logging(
    "server",
    # given explicitly, the default is read before `.env` is loaded
    debug=getenv_bool("DEBUG_LOGGING", default=__debug__),
    disable_existing_loggers=False,
)

app: Starlette = application(
    # declares what the context of each request carries and owns the resources it is
    # built from - `application` installs its lifespan and the context middleware,
    # which enters a scope per request and answers with its trace headers
    ServerContext(
        STYLES,
        # the password is optional - when not configured the chat is open
        Access.of(getenv_str("CHAT_PASSWORD")),
        # each available model is a preset - conversations select one by its name
        presets=presets(),
        disposables=(
            *disposables(),
            HTTPXClient(),  # for the tool reading web pages
            PostgresConnectionPool(),
            *mcp_clients(),  # tools of another service, when configured
        ),
        observability=getLogger("server"),
    ),
    routes=(
        Route("/", routes.new_conversation),
        Route("/sign-in", routes.sign_in_page),
        Route("/sign-in", routes.sign_in, methods=["POST"]),
        Route("/sign-out", routes.sign_out, methods=["POST"]),
        Route("/threads", routes.threads),
        Route("/threads/{thread:uuid}", routes.conversation_page),
        Route("/threads/{thread:uuid}", routes.remove_thread, methods=["DELETE"]),
        Route("/threads/{thread:uuid}/earlier", routes.earlier_messages),
        Route("/threads/{thread:uuid}/messages", routes.send_message, methods=["POST"]),
        Route("/threads/{thread:uuid}/files/{turn:uuid}/{index:int}", routes.conversation_file),
        Route("/health", routes.health),
    ),
    middleware=(Middleware(AccessMiddleware),),
)
