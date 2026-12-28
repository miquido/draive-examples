from draive import ctx
from paive import page, read_form, update
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from chat import access, routes, views

__all__ = (
    "sign_in",
    "sign_in_page",
    "sign_out",
)

_FORM_LIMIT: int = 4096


async def sign_in_page(request: Request) -> Response:
    if ctx.state(access.Access).allows(request):
        return RedirectResponse("/", status_code=303)

    return page("Sign in", views.sign_in_form())


async def sign_in(request: Request) -> Response:
    form = await read_form(request, limit=_FORM_LIMIT) or {}
    session: access.Access = ctx.state(access.Access)
    if not await session.accepts(form.get("password", "")):
        return update(views.sign_in_form(error="Incorrect password, try again."), status_code=422)

    response: Response = update(navigate=routes.new_conversation)
    session.start_session(request, response)
    return response


async def sign_out(request: Request) -> Response:
    response: Response = update(navigate=routes.sign_in_page)
    access.Access.end_session(response)
    return response
