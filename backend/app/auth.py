"""Current user and permission checks.

Production: the signed session cookie set by the Identity sign-in (app.oidc). Identity decides whether a person may enter this product (their company has
it, they are an active member); this product decides who they are inside it: every person needs an account (a member record in the organization kit),
created by an administrator or, for the first person of a company, on first sign-in. What a person may do comes from the capabilities of their role.

AUTH_MODE=dev is for local development and tests only and is refused when APP_ENV=production. Headers: X-Dev-User, X-Dev-Tenant, X-Dev-Email and
X-Dev-Role (a role key; the person is created or moved to that role, so a test can act as any role).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from aadi_org import tenancy
from aadi_org.caps import Access
from aadi_org.router import Principal
from aadi_org.service import OrgError, OrgService
from app import db as database
from app.org import CATALOG, M


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    tenant_id: str
    member_id: str
    email: str = ""
    name: str = ""
    caps: frozenset = field(default_factory=frozenset)

    @property
    def access(self) -> Access:
        return Access(self.caps)

    def can(self, cap: str) -> bool:
        return self.access.has(cap)


def principal(request: Request) -> Principal:
    """Who is signed in, before any account check."""
    settings = request.app.state.settings
    if settings.auth_mode == "dev":
        h = request.headers
        uid = h.get("x-dev-user", "dev-user")
        return Principal(user_id=uid, tenant_id=h.get("x-dev-tenant", os.environ.get("DEV_TENANT_ID", "dev-tenant")),
                         email=h.get("x-dev-email", f"{uid}@example.test"), name=h.get("x-dev-name", "Developer"), identity_id=uid)
    from app.oidc import read_session
    session = read_session(request)
    if not session:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return Principal(user_id=session["sub"], tenant_id=session["tid"], email=session.get("email", ""), name=session.get("name", ""), identity_id=session["sub"])


def current_user(request: Request, p: Principal = Depends(principal)) -> CurrentUser:
    dev_role = request.headers.get("x-dev-role", "") if request.app.state.settings.auth_mode == "dev" else ""
    with database.session() as db:
        tenancy.scope(db, p.tenant_id)
        svc = OrgService(db, M, CATALOG)
        try:
            member = svc.resolve(p.tenant_id, p.user_id, p.email, p.name, p.identity_id)
            if dev_role:
                role = db.scalar(select(M.Role).where(M.Role.tenant_id == p.tenant_id, M.Role.key == dev_role))
                if role is None:
                    raise HTTPException(400, f"Unknown dev role {dev_role}.")
                if member is None:
                    member = M.Member(tenant_id=p.tenant_id, user_id=p.user_id, identity_id=p.user_id, email=p.email.lower(), name=p.name, role_id=role.id, status="active")
                    db.add(member)
                else:
                    member.role_id = role.id
                db.flush()
        except OrgError as e:
            raise HTTPException(e.status, e.message) from None
        if member is None:
            raise HTTPException(403, "You do not have an account in this product. Ask your administrator to add you.")
        caps = svc.access_for(member).caps
        member_id = member.id
        name = p.name or member.name
        db.commit()
    return CurrentUser(user_id=p.user_id, tenant_id=p.tenant_id, member_id=member_id, email=p.email, name=name, caps=frozenset(caps))


def require_cap(cap: str):
    """Dependency: the person's role must hold this capability."""

    def check(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if not user.can(cap):
            raise HTTPException(status_code=403, detail="Your role does not allow this action.")
        return user

    return check
