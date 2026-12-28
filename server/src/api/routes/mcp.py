from draive.mcp import MCPServer
from fastapi import APIRouter
from starlette.routing import Route

from api.authorization import JWTAuthorizedEndpoint
from api.config import MCP_ALLOWED_HOSTS, VERSION
from features.calendar import TOOLS

__all__ = ("router", "server")

# entered by the server context of the application, its endpoint is not serving without it
server: MCPServer = MCPServer(
    name="calendar",
    version=VERSION,
    tools=TOOLS,
    # tokens are verified by the route - `authorization` of the server answers all the refused ones
    # with 401, while the other routes tell 401 and 403 apart
    allowed_hosts=MCP_ALLOWED_HOSTS,
    message_limit=64 * 1024,  # calls of these tools are small
)

router = APIRouter(
    # an exact route, a mounted application would redirect to `/mcp/`
    routes=[Route("/mcp", endpoint=JWTAuthorizedEndpoint(server.endpoint))],
)
