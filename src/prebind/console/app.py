"""The human's view: read a thread, check the sources, and make the final decision.

It has no login, so it must only listen on this machine. See `__main__.py`.
"""

import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from prebind.console.store import Store
from prebind.protocol.controls import find_instructions, stated
from prebind.protocol.thread import InvalidTransition, Thread
from prebind.schemas.messages import HumanActionPayload
from prebind.schemas.risk import FieldName

TEMPLATES = Jinja2Templates(Path(__file__).parent / "templates")
HEADERS = {
    # No scripts at all, and no other site may put this page in a frame and trick a click.
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="Pre-Bind Desk", docs_url=None, redoc_url=None, openapi_url=None)
    # Refusing unknown host names stops another site from pointing its own name at this machine.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def add_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    def load(thread_id: str) -> Thread:
        try:
            return store.load(thread_id)
        except KeyError:
            raise HTTPException(404, "No such thread") from None

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> Response:
        threads = [_summary(store.load(i)) for i in store.ids()]
        return TEMPLATES.TemplateResponse(request, "index.html", {"threads": threads})

    @app.get("/threads/{thread_id}", response_class=HTMLResponse)
    def show(request: Request, thread_id: str) -> Response:
        thread = load(thread_id)
        return TEMPLATES.TemplateResponse(request, "thread.html", _summary(thread) | _page(thread))

    @app.post("/threads/{thread_id}/action")
    def act(
        request: Request,
        thread_id: str,
        action: Annotated[str, Form()],
        target_message_id: Annotated[str, Form()],
        outcome: Annotated[str, Form()] = "",
        note: Annotated[str, Form()] = "",
    ) -> Response:
        # Browsers send Origin with every form post, so a missing one is refused as well.
        if urlsplit(request.headers.get("origin", "")).netloc != request.headers["host"]:
            raise HTTPException(403, "This form was not sent from the console")
        thread = load(thread_id)
        try:
            decision = HumanActionPayload.model_validate(
                {
                    "action": action,
                    "target_message_id": target_message_id,
                    "outcome": (outcome or None) if action == "edit" else None,
                    "note": note,
                }
            )
        except ValidationError:
            raise HTTPException(422, "To change the decision, choose quote or decline") from None
        try:
            thread.send("human", decision)
            store.save(thread)
        except (InvalidTransition, sqlite3.IntegrityError) as error:
            raise HTTPException(409, f"Not recorded: {error}") from None
        return RedirectResponse(f"/threads/{thread_id}", 303)

    return app


def _summary(thread: Thread) -> dict[str, Any]:
    values = stated(thread.messages)
    names = values.get(FieldName.INSURED_NAME, ())
    decision = thread.messages[-1] if thread.state == "closed" else None
    return {
        "thread": thread,
        "insured": names[0].value if names else "Name not established",
        "recommendation": next(
            (m for m in thread.messages if m.type in ("QuoteReady", "Decline", "Referral")), None
        ),
        "decision": decision,
    }


def _page(thread: Thread) -> dict[str, Any]:
    texts = {d.doc_id: d.text for d in thread.documents or []}
    values = stated(thread.messages)
    rows = [
        {
            "field": field,
            "found": [
                {"a": a, "quote": texts[a.citation.doc_id][slice(*a.citation.span)]}
                for a in values.get(field, ())
            ],
        }
        for field in FieldName
    ]
    documents = []
    for d in thread.documents or []:
        marks = [
            (*a.citation.span, a.field.value)
            for found in values.values()
            for a in found
            if a.citation.doc_id == d.doc_id
        ]
        marks += [(*span, "instruction") for span in find_instructions(d.text)]
        documents.append({"info": d, "pieces": pieces(d.text, marks)})
    return {"rows": rows, "documents": documents}


def pieces(text: str, marks: list[tuple[int, int, str]]) -> list[tuple[str, list[str]]]:
    """Cuts text wherever a mark starts or ends, so that overlapping marks can all be shown."""
    cuts = sorted({0, len(text), *(point for start, end, _ in marks for point in (start, end))})
    return [
        (text[a:b], sorted({label for start, end, label in marks if start <= a and b <= end}))
        for a, b in zip(cuts, cuts[1:], strict=False)
    ]
