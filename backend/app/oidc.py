"""Sign-in through Aadi Identity: OpenID Connect authorization code flow with PKCE (S256), confidential client.

The session is a signed, HttpOnly cookie holding the Identity user id, company id and display data. Identity decides
who may sign in (company membership plus an active subscription to this product); roles live in this product's tables.
"""

from __future__ import annotations

import base64
import hashlib
import json
import html
import logging
import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from fastapi.responses import JSONResponse, RedirectResponse, HTMLResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import select

from aadi_org import tenancy
from app import db as database
from app.config import Settings
from app.models import AppUser, utcnow
from app.ratelimit import Limiter, client_ip

logger = logging.getLogger("employees")

SESSION_COOKIE = "employees_session"
TX_COOKIE = "employees_oidc"
SESSION_SECONDS = 8 * 3600
TX_SECONDS = 600
MOBILE_SESSION_SECONDS = 7 * 24 * 3600
MOBILE_CODE_SECONDS = 120
MOBILE_SCHEMES = ('aadiemployees',)  # the app's own address scheme; Expo Go's exp:// is accepted only outside production
JWKS_TTL = 600


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class OIDCClient:
    """Talks to Identity. ``http`` can be replaced in tests with an httpx client that uses a MockTransport."""

    def __init__(self, settings: Settings, http: httpx.Client | None = None) -> None:
        self.s = settings
        self.http = http or httpx.Client(timeout=10)
        self._jwks: tuple[float, dict] | None = None

    @property
    def redirect_uri(self) -> str:
        return f"{self.s.app_base_url}/auth/callback"

    def authorize_url(self, state: str, nonce: str, verifier: str, tenant: str | None) -> str:
        params = {
            "response_type": "code", "client_id": self.s.identity_client_id, "redirect_uri": self.redirect_uri,
            "scope": "openid profile email", "state": state, "nonce": nonce,
            "code_challenge": _b64u(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
        }
        if tenant:
            params["tenant"] = tenant
        return f"{self.s.identity_issuer_url}/authorize?{urlencode(params)}"

    def exchange(self, code: str, verifier: str) -> dict:
        resp = self.http.post(f"{self.s.identity_issuer_url}/token", data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri,
            "client_id": self.s.identity_client_id, "client_secret": self.s.identity_client_secret, "code_verifier": verifier})
        if resp.status_code != 200:
            raise HTTPException(401, "Sign-in was refused by Aadi Identity.")
        return resp.json()

    def product_count(self, access_token: str) -> int | None:
        """How many different Aadi products this person can open (None when Identity cannot say). Used only to decide where Logout lands."""
        if not access_token:
            return None
        try:
            resp = self.http.get(f"{self.s.identity_issuer_url}/api/me/products", headers={"Authorization": f"Bearer {access_token}"})
            if resp.status_code != 200:
                return None
            return len({i.get("product") for i in resp.json().get("items", []) if i.get("product")})
        except Exception:  # noqa: BLE001 - a hint only: sign-in must never fail because of it
            return None

    def _keys(self) -> dict:
        now = time.time()
        if self._jwks is None or now - self._jwks[0] > JWKS_TTL:
            resp = self.http.get(f"{self.s.identity_issuer_url}/.well-known/jwks.json")
            resp.raise_for_status()
            self._jwks = (now, {k["kid"]: k for k in resp.json()["keys"]})
        return self._jwks[1]

    def verify_id_token(self, token: str, nonce: str) -> dict:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            jwk = self._keys().get(kid)
            if jwk is None:
                self._jwks = None  # key rotation: refetch once
                jwk = self._keys().get(kid)
            if jwk is None:
                raise HTTPException(401, "Unknown signing key.")
            claims = jwt.decode(token, RSAAlgorithm.from_jwk(json.dumps(jwk)), algorithms=["RS256"],
                                audience=self.s.identity_client_id, issuer=[self.s.identity_issuer_url, *self.s.identity_issuer_also_accept],
                                options={"require": ["exp", "iss", "aud", "sub"]})
        except jwt.PyJWTError as exc:
            raise HTTPException(401, "The sign-in token is not valid.") from exc
        if claims.get("nonce") != nonce:
            raise HTTPException(401, "The sign-in token does not match this request.")
        if claims.get("product") not in (None, self.s.identity_product_key) or not claims.get("tid"):
            raise HTTPException(401, "The sign-in token is not for this product.")
        return claims

    def verify_access_token(self, token: str) -> dict | None:
        """The claims of an access token Identity gave the mobile app for this product, or None when it is not valid (bad signature, expired, wrong product)."""
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            jwk = self._keys().get(kid)
            if jwk is None:
                self._jwks = None
                jwk = self._keys().get(kid)
            if jwk is None:
                return None
            claims = jwt.decode(token, RSAAlgorithm.from_jwk(json.dumps(jwk)), algorithms=["RS256"], audience=self.s.identity_product_key,
                                issuer=[self.s.identity_issuer_url, *self.s.identity_issuer_also_accept], options={"require": ["exp", "iss", "aud", "sub"]})
        except Exception:  # noqa: BLE001 - any failure means "not a valid token"
            return None
        return claims if claims.get("tid") and claims.get("product") in (None, self.s.identity_product_key) else None


_identity_accepted: dict[tuple[str, str], float] = {}
IDENTITY_RECHECK_SECONDS = 300


def _session_from_identity_token(request: Request, token: str) -> dict | None:
    """The mobile app's own sign-in: the bearer is an access token signed by Identity (short-lived; the app renews it with its refresh token).
    The person must also have an account here; that lookup is remembered for a few minutes."""
    oidc = getattr(request.app.state, "oidc", None)
    claims = oidc.verify_access_token(token) if oidc else None
    if not claims:
        return None
    key, now = (claims["tid"], claims["sub"]), time.time()
    if now - _identity_accepted.get(key, 0) > IDENTITY_RECHECK_SECONDS:
        if record_login(claims):
            return None
        for k in [k for k, t in _identity_accepted.items() if now - t > IDENTITY_RECHECK_SECONDS * 4]:
            _identity_accepted.pop(k, None)
        _identity_accepted[key] = now
    return {"sub": claims["sub"], "tid": claims["tid"], "email": claims.get("email", ""), "name": claims.get("name", ""), "slug": claims.get("tenant_slug", "")}


def _serializer(settings: Settings, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt=salt)


NO_ACCOUNT_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>No account yet</title><style>body{{font-family:system-ui,sans-serif;max-width:520px;margin:15vh auto;padding:0 20px;color:#1c2540}}a{{color:#2457d6}}</style></head>
<body><h2>No account in this product yet</h2><p>{message}</p><p><a href="/auth/logout">Sign out and use another account</a></p><p><a href="{hub}">Back to your Aadi products</a></p></body></html>"""


def read_session(request: Request) -> dict | None:
    """The signed-in person: from the browser's cookie, or from a bearer token (the mobile app, which has no cookie)."""
    settings = request.app.state.settings
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        bearer = auth[7:].strip()
        try:
            return _serializer(settings, "mobile-session").loads(bearer, max_age=MOBILE_SESSION_SECONDS)
        except BadSignature:
            return _session_from_identity_token(request, bearer)
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    try:
        return _serializer(settings, "session").loads(raw, max_age=SESSION_SECONDS)
    except BadSignature:
        return None


def _set_cookie(resp, name: str, value: str, settings: Settings, max_age: int) -> None:
    resp.set_cookie(name, value, max_age=max_age, httponly=True, secure=settings.app_base_url.startswith("https"), samesite="lax", path="/")


def record_login(claims: dict) -> str | None:
    """Remember the person and find their account. Returns None when they have one, else the reason they cannot enter.
    The first person of a company becomes its administrator; everyone else needs an account an administrator created."""
    from aadi_org.service import OrgError, OrgService
    from app.org import CATALOG, M
    tid, sub = claims["tid"], claims["sub"]
    with database.session() as db:
        tenancy.scope(db, tid)
        user = db.scalar(select(AppUser).where(AppUser.tenant_id == tid, AppUser.user_id == sub))
        if user is None:
            db.add(AppUser(tenant_id=tid, user_id=sub, email=claims.get("email", ""), name=claims.get("name", "")))
        else:
            user.email, user.name, user.last_login_at = claims.get("email", user.email), claims.get("name", user.name), utcnow()
        try:
            member = OrgService(db, M, CATALOG).resolve(tid, sub, claims.get("email", ""), claims.get("name", ""), identity_id=sub)
        except OrgError as e:
            db.commit()
            return e.message
        db.commit()
        return None if member is not None else "You do not have an account in Employee Management yet. Ask your administrator to add you, then sign in again."


class MobileExchange(BaseModel):
    code: str
    verifier: str


_exchange_limit = Limiter(10, 60)
_used_codes: dict[str, float] = {}


def _use_once(jti: str) -> bool:
    """True the first time a code is presented. Remembered for as long as a code is valid."""
    now = time.time()
    for k in [k for k, t in _used_codes.items() if now - t > MOBILE_CODE_SECONDS + 5]:
        _used_codes.pop(k, None)
    if jti in _used_codes:
        return False
    _used_codes[jti] = now
    return True


def _mobile_redirect_ok(settings: Settings, redirect: str) -> bool:
    scheme = redirect.split("://", 1)[0].lower() if "://" in redirect else ""
    return scheme in MOBILE_SCHEMES or (scheme == "exp" and not settings.is_production)


def create_router(settings: Settings, oidc: OIDCClient) -> APIRouter:
    router = APIRouter()

    @router.get("/auth/login")
    def login(tenant: str | None = None, mobile_redirect: str = "", challenge: str = ""):
        """Browser sign-in. For the mobile app: mobile_redirect (the app's own address) and challenge (the SHA-256 of a secret only the app knows, base64url)
        say where to hand the result back; the browser flow is otherwise the same."""
        state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        tx = {"s": state, "n": nonce, "v": verifier}
        if mobile_redirect:
            if not _mobile_redirect_ok(settings, mobile_redirect) or not 20 <= len(challenge) <= 100:
                raise HTTPException(400, "This app address is not allowed.")
            tx.update(mr=mobile_redirect, ch=challenge)
        resp = RedirectResponse(oidc.authorize_url(state, nonce, verifier, tenant), 303)
        _set_cookie(resp, TX_COOKIE, _serializer(settings, "tx").dumps(tx), settings, TX_SECONDS)
        return resp

    @router.get("/auth/callback")
    def callback(request: Request, code: str = "", state: str = "", error: str = ""):
        if error:
            raise HTTPException(401, "Sign-in was cancelled or refused.")
        try:
            tx = _serializer(settings, "tx").loads(request.cookies.get(TX_COOKIE, ""), max_age=TX_SECONDS)
        except BadSignature as exc:
            raise HTTPException(400, "The sign-in request expired. Please try again.") from exc
        if not code or not secrets.compare_digest(tx["s"], state):
            raise HTTPException(400, "The sign-in response does not match the request.")
        step = "token exchange"
        try:
            tokens = oidc.exchange(code, tx["v"])
            step = "token check"
            claims = oidc.verify_id_token(tokens.get("id_token", ""), tx["n"])
            step = "account lookup"
            refusal = record_login(claims)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - say which step failed; the full error goes to the log
            logger.exception("sign-in failed at %s", step)
            raise HTTPException(502, f"Sign-in failed at the {step} step ({type(exc).__name__}). Please tell your administrator.") from exc
        if refusal:
            return HTMLResponse(NO_ACCOUNT_PAGE.format(message=html.escape(refusal), hub=html.escape(settings.identity_issuer_url + "/")), 403)
        session = {"sub": claims["sub"], "tid": claims["tid"], "email": claims.get("email", ""), "name": claims.get("name", ""),
                   "slug": claims.get("tenant_slug", "")}
        products = oidc.product_count(tokens.get("access_token", ""))
        if products is not None:
            session["np"] = products  # 1 = this is their only product: Logout then goes straight to the Identity sign-in page
        if tx.get("mr"):  # the mobile app: hand it a short-lived one-time code instead of a cookie
            code = _serializer(settings, "mobile-code").dumps({"session": session, "ch": tx["ch"], "jti": secrets.token_urlsafe(12)})
            resp = RedirectResponse(f"{tx['mr']}{'&' if '?' in tx['mr'] else '?'}{urlencode({'code': code})}", 303)
            resp.delete_cookie(TX_COOKIE, path="/")
            return resp
        resp = RedirectResponse("/", 303)
        _set_cookie(resp, SESSION_COOKIE, _serializer(settings, "session").dumps(session), settings, SESSION_SECONDS)
        resp.delete_cookie(TX_COOKIE, path="/")
        return resp

    @router.post("/auth/mobile/exchange")
    def mobile_exchange(body: MobileExchange, request: Request):
        """The app swaps the one-time code (plus the secret whose SHA-256 it gave at sign-in) for a bearer token it keeps."""
        _exchange_limit.check(client_ip(request))
        try:
            data = _serializer(settings, "mobile-code").loads(body.code, max_age=MOBILE_CODE_SECONDS)
        except BadSignature:
            raise HTTPException(400, "The sign-in code is not valid or has expired. Sign in again.") from None
        expected = _b64u(hashlib.sha256(body.verifier.encode()).digest())
        if not secrets.compare_digest(expected, data["ch"]):
            raise HTTPException(400, "The sign-in code is not valid or has expired. Sign in again.")
        if not _use_once(data["jti"]):
            raise HTTPException(400, "The sign-in code has already been used. Sign in again.")
        token = _serializer(settings, "mobile-session").dumps(data["session"])
        return {"token": token, "expires_in": MOBILE_SESSION_SECONDS}

    @router.get("/auth/logout")
    def logout(request: Request):
        """Ends the Identity session too. Someone whose only product is this one lands on the Identity sign-in page (no return address: Identity then shows
        its own sign-in); someone with several products comes back here, as before."""
        session = read_session(request) or {}
        params = {"client_id": settings.identity_client_id}
        if session.get("np") != 1:
            params["post_logout_redirect_uri"] = settings.app_base_url + "/"
        target = f"{settings.identity_issuer_url}/logout?" + urlencode(params)
        resp = RedirectResponse(target, 303)
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    return router
