from collections.abc import Sequence

from draive import ToolsProvider, getenv_str
from draive.mcp import MCPClient

__all__ = ("mcp_clients",)


def mcp_clients() -> Sequence[MCPClient]:
    """Client of the MCP server from `MCP_SERVER_URL`, none when it is not configured.

    The server context connects it when the application starts, which fails when the server can't
    be reached. From then on each request stands for itself, so the server may come and go.
    """
    url: str | None = getenv_str("MCP_SERVER_URL")
    if not url:
        return ()

    token: str | None = getenv_str("MCP_SERVER_TOKEN")
    return (
        MCPClient.streamable_http(
            "server",
            url=url,
            # sent only there, redirects are not followed. Values of headers are not logged, unless
            # they are malformed - like with the line end of a file the token was read from
            headers={"Authorization": f"Bearer {token.strip()}"} if token else {},
            request_timeout=20,  # an answer waits for it
            features=(ToolsProvider,),
        ),
    )
