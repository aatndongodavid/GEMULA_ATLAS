"""Application web locale d'Atlas : API sous /api, interface statique pour le reste."""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from config import AtlasConfig
from database import AtlasDatabase
from server.routes import admin, analytics, auth, customers, dashboard, invoices, stock

WEB_DIR = os.path.join(AtlasConfig.BASE_DIR, "web")
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def create_app() -> FastAPI:
    AtlasDatabase().close()  # crée ou met à jour la base une fois, au démarrage

    app = FastAPI(title=AtlasConfig.APP_NAME, version=AtlasConfig.APP_VERSION, docs_url=None, redoc_url=None,
                  openapi_url=None)
    # Un site web ne doit pas pouvoir viser Atlas sous un autre nom de domaine
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        if (request.method not in ("GET", "HEAD") and origin
                and urlsplit(origin).netloc != request.headers.get("host")):
            return JSONResponse({"detail": "Origine refusée"}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return response

    @app.exception_handler(ValueError)
    async def business_error(_: Request, error: ValueError):
        return JSONResponse({"detail": str(error)}, 400)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_: Request, error: RequestValidationError):
        fields = sorted({str(e["loc"][-1]) for e in error.errors()})
        return JSONResponse({"detail": "Certaines informations sont manquantes ou incorrectes", "fields": fields}, 422)

    for module in (auth, dashboard, stock, customers, invoices, analytics, admin):
        app.include_router(module.router, prefix="/api")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/")
    def index():
        return FileResponse(os.path.join(WEB_DIR, "index.html"))

    return app
