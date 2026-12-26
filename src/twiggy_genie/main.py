from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from twiggy_genie import api, auth
from twiggy_genie.config import Settings, get_settings
from twiggy_genie.core.errors import CommerceError
from twiggy_genie.core.events import Events
from twiggy_genie.core.simulator import Simulator
from twiggy_genie.db import Database
from twiggy_genie.genie import routes as genie_routes
from twiggy_genie.genie.llm import GeminiLLM
from twiggy_genie.mcp_server import build_mcp, mcp_app
from twiggy_genie.seed import seed
from twiggy_genie.services import Services

STATUS = {"not_found": 404, "bad_quantity": 422}


class McpTrailingSlash:
    # some clients add the slash, and the static files mounted at "/" would otherwise take it
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/mcp/":
            scope = scope | {"path": "/mcp", "raw_path": b"/mcp"}
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None, db: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    db = db or Database(settings.database_url)
    events = Events()
    services = Services(settings, db, events, Simulator(db, events, settings.sim_step_seconds))

    mcp = build_mcp(services)
    mcp_endpoint = mcp_app(mcp)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await db.create_all()
        await seed(db, settings.data_dir)
        await services.simulator.resume()
        async with mcp.session_manager.run():
            yield
        await services.simulator.stop()
        await db.dispose()

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
    app.state.services = services
    app.state.login_limit = auth.RateLimit(10, 300)
    app.state.eval_limit = auth.RateLimit(120, 60)
    key = settings.gemini_api_key
    app.state.llm = GeminiLLM(key, settings.gemini_model) if key else None
    app.state.conversations = {}
    app.include_router(api.router)
    app.include_router(genie_routes.router)
    app.router.routes.append(Route("/mcp", endpoint=mcp_endpoint))
    app.add_middleware(McpTrailingSlash)
    if settings.web_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")

    @app.exception_handler(CommerceError)
    async def commerce_error(_: Request, error: CommerceError) -> JSONResponse:
        return JSONResponse({"code": error.code, "message": error.message}, STATUS.get(error.code, 409))

    return app
