"""Calls the Aadi shared Email and Document services with an Identity service token (audience ``email`` / ``document``, one token per company).

Everything here is best effort: a shared service being down or not yet subscribed must never stop a leave decision or a payroll run. Each call returns
a plain value (True/None/bytes) and logs why it failed; nothing raises. Off when the service URL is blank."""
from __future__ import annotations

import logging

import httpx

from aadi_platform.identity_client import IdentityClient

log = logging.getLogger("employees.shared")
TIMEOUT = 8.0


class SharedServices:
    def __init__(self, email_url: str, document_url: str, identity: IdentityClient, http: httpx.Client | None = None):
        self.email_url, self.document_url, self.identity = email_url, document_url, identity
        self.http = http or httpx.Client(timeout=TIMEOUT)

    @property
    def email_enabled(self) -> bool:
        return bool(self.email_url and self.identity.token_mode)

    @property
    def document_enabled(self) -> bool:
        return bool(self.document_url and self.identity.token_mode)

    def _auth(self, audience: str, scope: str, tenant: str) -> dict | None:
        tok, why = self.identity.token(scope, tenant, audience)
        if not tok:
            log.warning("no %s token for the company: %s", audience, why)
            return None
        return {"Authorization": f"Bearer {tok}"}

    def _call(self, method: str, url: str, headers: dict, what: str, **kw) -> httpx.Response | None:
        try:
            r = self.http.request(method, url, headers=headers, **kw)
        except httpx.HTTPError:
            log.warning("%s: the service could not be reached", what)
            return None
        if r.status_code >= 400:
            log.warning("%s: the service answered %s", what, r.status_code)
            return None
        return r

    # ---- email
    def send_email(self, tenant: str, to: list[str], subject: str, text: str, idempotency_key: str = "") -> bool:
        if not self.email_enabled or not to:
            return False
        h = self._auth("email", "email:send", tenant)
        if h is None:
            return False
        if idempotency_key:
            h["Idempotency-Key"] = idempotency_key[:120]
        return self._call("POST", f"{self.email_url}/v1/emails", h, "email", json={"to": to, "subject": subject, "text": text}) is not None

    # ---- documents
    def find_document(self, tenant: str, reference: str) -> str | None:
        if not self.document_enabled:
            return None
        h = self._auth("document", "document:read", tenant)
        r = self._call("GET", f"{self.document_url}/v1/documents", h, "document list", params={"reference": reference, "limit": 1}) if h else None
        items = r.json().get("items", []) if r is not None else []
        return items[0]["id"] if items else None

    def get_document(self, tenant: str, doc_id: str) -> bytes | None:
        h = self._auth("document", "document:read", tenant) if self.document_enabled else None
        r = self._call("GET", f"{self.document_url}/v1/documents/{doc_id}/content", h, "document get") if h else None
        return r.content if r is not None else None

    def store_document(self, tenant: str, name: str, data: bytes, content_type: str, reference: str) -> str | None:
        """Stores the file, replacing any earlier one with the same reference."""
        if not self.document_enabled:
            return None
        self.delete_documents(tenant, reference)
        h = self._auth("document", "document:write", tenant)
        r = self._call("POST", f"{self.document_url}/v1/documents", h, "document store", files={"file": (name, data, content_type)}, data={"name": name, "reference": reference}) if h else None
        return r.json().get("id") if r is not None else None

    def delete_documents(self, tenant: str, reference: str) -> None:
        old = self.find_document(tenant, reference)
        if old:
            h = self._auth("document", "document:write", tenant)
            if h:
                self._call("DELETE", f"{self.document_url}/v1/documents/{old}", h, "document delete")


current: SharedServices | None = None  # set by create_app; None in tests that do not configure it


def configure(svc: SharedServices | None) -> None:
    global current
    current = svc
