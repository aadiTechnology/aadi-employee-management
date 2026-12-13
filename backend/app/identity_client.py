"""Tells Aadi Identity about the people this product enrols, so they can sign in and switch between products.

Identity decides who may sign in (company, product subscription, seats); the product owns users, departments and roles.

How it proves who it is (both are supported; the first one that is configured wins):
  * an Identity SERVICE TOKEN (preferred): set IDENTITY_SERVICE_CLIENT_ID and IDENTITY_SERVICE_CLIENT_SECRET (a service client for audience "identity" created by a
    platform administrator). The token is short-lived, limited to one company and one action, cached and renewed before it expires. If Identity cannot issue
    one and a product secret is also set, the call falls back to the secret (and says so in the log), so a mistake in the new setting never stops people being added.
  * the product's shared secret (the older way, to be retired): IDENTITY_PRODUCT_SECRET.
Off unless one of them is set. A failure never undoes the change in this product: the person is still added here,
and the message says what Identity said, so the administrator can fix it (for example, no free seats).
Calls go through the shared platform kit (aadi_platform.identity_client, vendored); this module only adds the product's own wording and rules."""
from __future__ import annotations

import logging

import httpx

from aadi_org.router import OrgHooks, Principal
from aadi_platform.identity_client import IdentityClient as KitClient
from app.config import Settings

log = logging.getLogger("employees.identity")
_UNREACHABLE = "Aadi Identity could not be reached. The person was added here; try again later."


class IdentityClient(KitClient):
    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        super().__init__(settings.identity_issuer_url, getattr(settings, "identity_service_client_id", ""), getattr(settings, "identity_service_client_secret", ""),
                         settings.identity_product_secret, http)

    @staticmethod
    def _wording(out: dict) -> dict:
        if out.get("ok"):
            return out
        msg = out.get("message", "")
        if out.get("status") == 422:  # a validation problem: in practice the email address
            msg = "Aadi Identity did not accept this email address. Check it and add the person again."
        elif msg == "Aadi Identity could not be reached.":
            msg = _UNREACHABLE
        return {**out, "message": msg}

    def enrol(self, tenant_id: str, email: str, name: str = "", actor: str = "") -> dict:
        out = self._wording(super().enrol(tenant_id, email, name, actor))
        if out["ok"]:
            out["message"] = "An invitation was sent by email." if out.get("invited") else "Added; they can sign in with their existing account."
        return out

    def remove(self, tenant_id: str, email: str, actor: str = "") -> dict:
        return self._wording(super().remove(tenant_id, email, actor))


class IdentityHooks(OrgHooks):
    def __init__(self, client: IdentityClient):
        self.client = client

    def member_created(self, member: dict, principal: Principal) -> dict | None:
        if not self.client.enabled:
            return None
        return self.client.enrol(principal.tenant_id, member["email"], member.get("name") or "", principal.email)

    def member_status_changed(self, member: dict, principal: Principal) -> dict | None:
        if not self.client.enabled:
            return None
        if member["status"] == "suspended":
            out = self.client.remove(principal.tenant_id, member["email"], principal.email)
            if not out["ok"] and "not registered" in out["message"]:
                return None
            return out
        return self.client.enrol(principal.tenant_id, member["email"], member.get("name") or "", principal.email)
