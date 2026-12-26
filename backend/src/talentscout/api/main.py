from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from talentscout.api.guests import router as guests_router
from talentscout.api.routes.health import router as health_router
from talentscout.config.settings import get_settings
from talentscout.documents.processors.guest import MAX_UPLOAD
from talentscout.jobs.api.documents import router as documents_router
from talentscout.jobs.api.interviews import router as interviews_router
from talentscout.jobs.api.routes import router as jobs_router


class RequestSizeLimit:
    """Bound actual request bytes, including chunked bodies, before multipart spooling."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        upload = scope["path"].rstrip("/").endswith("/additional-interview-guidance")
        remaining = MAX_UPLOAD + 16384 if upload else 256 * 1024

        async def bounded_receive() -> Message:
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Request too large.")
            return message

        await self.app(scope, bounded_receive, send)


def create_app() -> FastAPI:
    # Load the validated application configuration.
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Agentic AI platform for adaptive technical screening.",
        debug=settings.debug,
    )

    app.add_middleware(RequestSizeLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.include_router(health_router)
    app.include_router(guests_router)
    app.include_router(jobs_router)
    app.include_router(documents_router)
    app.include_router(interviews_router)

    @app.middleware("http")
    async def suppress_api_caching(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    return app


app = create_app()
