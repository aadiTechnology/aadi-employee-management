"""Database engine and sessions, limited to one company.

Every session of this product is guarded (aadi_org.tenancy): a query on company data adds the company filter by itself, and PostgreSQL row-level security
enforces the same rule. A session with no company chosen raises instead of returning everyone's rows. Requests get their company from the signed-in person
(``get_db``); other code calls ``tenancy.scope(db, tenant_id)``, or ``tenancy.unscoped(db)`` for the few jobs that must cross companies, before the first query."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from aadi_org import tenancy
from app.models import Base

_engine = None
_factory: sessionmaker | None = None


def init_db(url: str) -> None:
    global _engine, _factory
    tenancy.install_guard(Base)
    _engine = create_engine(url, pool_pre_ping=True, future=True)
    _factory = sessionmaker(_engine, expire_on_commit=False)


def get_engine():
    return _engine


def session() -> Session:
    """A session for code that runs outside a request dependency (use as a context manager)."""
    if _factory is None:
        raise RuntimeError("Database is not initialised.")
    return _factory()


def get_db(request: Request) -> Iterator[Session]:
    """The session of a signed-in request, limited to that person's company."""
    from app.auth import principal  # imported here: auth uses this module

    p = principal(request)
    if _factory is None:
        raise RuntimeError("Database is not initialised.")
    with _factory() as db:
        tenancy.scope(db, p.tenant_id)
        yield db
