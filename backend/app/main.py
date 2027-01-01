"""Aadi Employee Management API."""

from __future__ import annotations

import logging
import uuid
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from aadi_org.router import create_org_router
from app import db as database
from app import oidc
from app.auth import CurrentUser, current_user, principal
from app.config import Settings, load_settings
from app import sharedsvc
from app.identity_client import IdentityClient, IdentityHooks
from app.org import CATALOG, M
from app import uiconfig
from app.routers import attendance, attendance_corrections, dashboard, employee_import, employees, devices, holidays, leave, notifications, payroll

logger = logging.getLogger("employees")


def create_app(settings: Settings | None = None, oidc_http=None, identity_http=None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title="Aadi Employee Management", version="0.1.0")
    app.state.settings = settings
    if settings.database_url:
        database.init_db(settings.database_url)
    ident = IdentityClient(settings, identity_http)
    hooks = IdentityHooks(ident)
    sharedsvc.configure(sharedsvc.SharedServices(settings.email_service_url, settings.document_service_url, ident, identity_http) if (settings.email_service_url or settings.document_service_url) else None)
    app.state.org_hooks = hooks

    base_host = urlparse(settings.app_base_url).netloc

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        cid = request.headers.get("x-correlation-id") or uuid.uuid4().hex
        request.state.correlation_id = cid
        # Cross-site request protection for the cookie session: a browser sends Origin on a cross-site POST, so a state-changing request that carries an
        # Origin other than this app's own is refused. Requests with a bearer token (the mobile app) do not use the cookie and are not affected.
        origin = request.headers.get("origin")
        unsafe = request.method in ("POST", "PUT", "PATCH", "DELETE")
        if unsafe and origin and not request.headers.get("authorization") and (origin == "null" or urlparse(origin).netloc != base_host):
            return JSONResponse({"detail": "This request did not come from the app.", "correlation_id": cid}, status_code=403, headers={"X-Correlation-Id": cid})
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = cid
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith(("/api/", "/auth/")):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        logger.exception("unhandled error corr=%s", getattr(request.state, "correlation_id", "-"))
        return JSONResponse({"detail": "Something went wrong.", "correlation_id": getattr(request.state, "correlation_id", "")}, status_code=500)

    @app.get("/api/me")
    def me(user: CurrentUser = Depends(current_user)):
        return {"user_id": user.user_id, "member_id": user.member_id, "tenant_id": user.tenant_id, "email": user.email, "name": user.name, "caps": sorted(user.caps),
                "hub_url": settings.identity_issuer_url + "/" if settings.auth_mode == "oidc" and settings.identity_issuer_url else ""}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            with database.get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            return JSONResponse({"status": "database unavailable"}, status_code=503)
        return {"status": "ready"}

    if settings.auth_mode == "oidc":
        if not (settings.session_secret and settings.identity_issuer_url and settings.identity_client_id):
            logger.warning("OIDC sign-in is not configured: set SESSION_SECRET and the IDENTITY_* variables.")
        else:
            app.state.oidc = oidc.OIDCClient(settings, oidc_http)
            app.include_router(oidc.create_router(settings, app.state.oidc))
    org_router = create_org_router(get_db=database.get_db, principal=principal, M=M, catalog=CATALOG, hooks=hooks)
    for router in (employee_import.router, employees.router, dashboard.router, devices.router, holidays.router, attendance_corrections.router, attendance.router, leave.router, payroll.router, notifications.router, uiconfig.router, org_router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
