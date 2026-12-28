import pytest
from draive.starlette import ServerContext
from paive import application
from starlette.middleware import Middleware
from starlette.routing import Route
from starlette.testclient import TestClient

from chat import routes
from chat.access import Access, AccessMiddleware
from chat.views import STYLES


def _client(password: str | None) -> TestClient:
    return TestClient(
        application(
            ServerContext(STYLES, Access.of(password)),
            routes=(
                Route("/", routes.new_conversation),
                Route("/threads/{thread:uuid}", routes.conversation_page),
                Route("/sign-in", routes.sign_in_page),
                Route("/sign-in", routes.sign_in, methods=["POST"]),
                Route("/health", routes.health),
            ),
            middleware=(Middleware(AccessMiddleware),),
        ),
        follow_redirects=False,
    )


def test_open_chat_lets_anyone_in() -> None:
    with _client(None) as client:
        assert client.get("/").headers["location"].startswith("/threads/")


def test_protected_chat_asks_to_sign_in() -> None:
    with _client("secret") as client:
        assert client.get("/").headers["location"] == "/sign-in"
        assert client.get("/health").status_code == 204

        assert client.post("/sign-in", data={"password": "guess"}).status_code == 422
        assert client.get("/").headers["location"] == "/sign-in"

        client.post("/sign-in", data={"password": "secret"})
        assert client.get("/").headers["location"].startswith("/threads/")


@pytest.mark.parametrize("session", ("", "9999999999", "9999999999.forged"))
def test_forged_session_is_refused(session: str) -> None:
    with _client("secret") as client:
        client.cookies.set("chat-session", session)
        assert client.get("/").headers["location"] == "/sign-in"


def test_session_ends_with_the_password_it_was_started_with() -> None:
    with _client("secret") as client:
        client.post("/sign-in", data={"password": "secret"})
        session: str = client.cookies["chat-session"]

    with _client("changed") as client:
        client.cookies.set("chat-session", session)
        assert client.get("/").headers["location"] == "/sign-in"
