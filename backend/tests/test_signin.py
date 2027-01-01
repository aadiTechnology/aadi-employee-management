"""Sign-in through Identity (web and mobile), against a fake Identity. Also the cross-site request guard and the response headers."""
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from app.main import create_app
from tests.conftest import make_settings

ISSUER = "https://id.test.example"
TENANT = "tenant-signin"


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_client(key, claims_over=None, token_status=200):
    """An app wired to a fake Identity whose token endpoint returns an id_token for the nonce it was last asked to sign."""
    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="k1", alg="RS256", use="sig")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jwks.json"):
            return httpx.Response(200, json={"keys": [jwk]})
        if request.url.path.endswith("/token"):
            if token_status != 200:
                return httpx.Response(token_status, json={"error": "invalid_grant"})
            claims = {"iss": ISSUER, "aud": "employees-web", "sub": "user-1", "tid": TENANT, "tenant_slug": "acme", "email": "first@acme.test", "name": "First Person",
                      "product": "employees", "nonce": seen["nonce"], "exp": int(time.time()) + 300, "iat": int(time.time()), **(claims_over or {})}
            return httpx.Response(200, json={"id_token": jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"}), "access_token": "x"})
        return httpx.Response(404)

    settings = make_settings(app_env="test", auth_mode="oidc", app_base_url="https://employees.test.example", session_secret="s" * 32, identity_issuer_url=ISSUER,
                             identity_client_id="employees-web", identity_client_secret="secret")
    app = create_app(settings, oidc_http=httpx.Client(transport=httpx.MockTransport(handler)))
    return TestClient(app, base_url="https://employees.test.example"), seen


def start(client, seen, **params):
    """Begin sign-in: returns the state, and teaches the fake Identity the nonce."""
    r = client.get("/auth/login", params=params, follow_redirects=False)
    assert r.status_code == 303, r.text
    q = parse_qs(urlparse(r.headers["location"]).query)
    seen["nonce"] = q["nonce"][0]
    return q["state"][0]


def test_web_sign_in_sets_a_cookie_session_and_the_first_person_becomes_admin(client, key):
    c, seen = make_client(key)
    state = start(c, seen)
    r = c.get("/auth/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    me = c.get("/api/me")
    assert me.status_code == 200 and me.json()["email"] == "first@acme.test" and "employees.manage" in me.json()["caps"]  # the first person is the administrator


def test_a_second_person_needs_an_account_first(client, key):
    c, seen = make_client(key)
    c.get("/auth/callback", params={"code": "c", "state": start(c, seen)})  # the first person becomes admin
    c2, seen2 = make_client(key, {"sub": "user-2", "email": "second@acme.test"})
    r = c2.get("/auth/callback", params={"code": "c", "state": start(c2, seen2)})
    assert r.status_code == 403 and "No account in this product" in r.text and 'href="/auth/logout"' in r.text


def test_state_mismatch_bad_token_and_identity_refusal(client, key):
    c, seen = make_client(key)
    start(c, seen)
    assert c.get("/auth/callback", params={"code": "c", "state": "wrong"}).status_code == 400
    c, seen = make_client(key, {"aud": "another-client"})
    assert c.get("/auth/callback", params={"code": "c", "state": start(c, seen)}).status_code == 401
    c, seen = make_client(key, {"product": "academics"})
    assert c.get("/auth/callback", params={"code": "c", "state": start(c, seen)}).status_code == 401
    c, seen = make_client(key, {"exp": int(time.time()) - 10})
    assert c.get("/auth/callback", params={"code": "c", "state": start(c, seen)}).status_code == 401
    c, seen = make_client(key, token_status=400)
    assert c.get("/auth/callback", params={"code": "c", "state": start(c, seen)}).status_code == 401
    c, seen = make_client(key)
    assert c.get("/auth/callback", params={"error": "access_denied"}).status_code == 401
    assert c.get("/auth/callback", params={"code": "c", "state": "x"}).status_code == 400  # no sign-in in progress


def test_the_wrong_signing_key_is_refused(client, key):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    c, seen = make_client(key)
    state = start(c, seen)
    c.app.state.settings  # the fake Identity signs with `key`; a token signed with another key must fail
    forged = jwt.encode({"iss": ISSUER, "aud": "employees-web", "sub": "u", "tid": TENANT, "nonce": seen["nonce"], "exp": int(time.time()) + 60}, other, algorithm="RS256", headers={"kid": "k1"})
    from app.oidc import OIDCClient
    oc = OIDCClient(c.app.state.settings, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [{**json.loads(RSAAlgorithm.to_jwk(key.public_key())), "kid": "k1"}]}))))
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        oc.verify_id_token(forged, seen["nonce"])
    assert e.value.status_code == 401 and state


# ---- mobile --------------------------------------------------------------------------------------------------------------------

def mobile_login(client, seen, verifier="v" * 43, redirect="aadiemployees://auth"):
    challenge = b64u(hashlib.sha256(verifier.encode()).digest())
    state = start(client, seen, mobile_redirect=redirect, challenge=challenge)
    r = client.get("/auth/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert loc.startswith(redirect + "?code=")
    return parse_qs(urlparse(loc).query)["code"][0], verifier


def test_mobile_sign_in_gives_a_bearer_token(client, key):
    c, seen = make_client(key)
    code, verifier = mobile_login(c, seen)
    assert "employees_session" not in c.cookies  # no cookie for the app
    r = c.post("/auth/mobile/exchange", json={"code": code, "verifier": verifier})
    assert r.status_code == 200
    token = r.json()["token"]
    me = TestClient(c.app, base_url="https://employees.test.example").get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "first@acme.test"
    assert TestClient(c.app).get("/api/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert TestClient(c.app).get("/api/me").status_code == 401


def test_a_mobile_code_works_once_and_only_with_the_matching_secret(client, key):
    c, seen = make_client(key)
    code, verifier = mobile_login(c, seen)
    assert c.post("/auth/mobile/exchange", json={"code": code, "verifier": "x" * 43}).status_code == 400  # someone who intercepted the code, without the secret
    assert c.post("/auth/mobile/exchange", json={"code": code, "verifier": verifier}).status_code == 200
    assert c.post("/auth/mobile/exchange", json={"code": code, "verifier": verifier}).status_code == 400  # already used
    assert c.post("/auth/mobile/exchange", json={"code": "garbage", "verifier": verifier}).status_code == 400


def test_a_cookie_session_is_not_a_bearer_token_and_the_reverse(client, key):
    c, seen = make_client(key)
    c.get("/auth/callback", params={"code": "c", "state": start(c, seen)})
    cookie = c.cookies.get("employees_session")
    assert TestClient(c.app).get("/api/me", headers={"Authorization": f"Bearer {cookie}"}).status_code == 401  # different signing purpose


def test_only_the_apps_own_address_may_receive_the_result(client, key):
    c, seen = make_client(key)
    ch = b64u(hashlib.sha256(b"v").digest())
    for bad in ("https://evil.example/cb", "javascript:alert(1)", "http://localhost", ""):
        if bad:
            assert c.get("/auth/login", params={"mobile_redirect": bad, "challenge": ch}, follow_redirects=False).status_code == 400, bad
    assert c.get("/auth/login", params={"mobile_redirect": "aadiemployees://auth", "challenge": "short"}, follow_redirects=False).status_code == 400


def test_exp_scheme_is_allowed_outside_production_only(client, key):
    ch = b64u(hashlib.sha256(b"v").digest())
    c, _ = make_client(key)  # app_env is "test"
    assert c.get("/auth/login", params={"mobile_redirect": "exp://192.168.0.5:8081/--/auth", "challenge": ch}, follow_redirects=False).status_code == 303
    from app.oidc import _mobile_redirect_ok
    prod = make_settings(app_env="production", auth_mode="oidc", session_secret="s", identity_issuer_url=ISSUER, identity_client_id="c")
    assert not _mobile_redirect_ok(prod, "exp://192.168.0.5:8081/--/auth") and _mobile_redirect_ok(prod, "aadiemployees://auth")


def test_exchange_is_rate_limited(client, key):
    from app import oidc
    oidc._exchange_limit.hits.clear()
    c, _ = make_client(key)
    codes = [c.post("/auth/mobile/exchange", json={"code": "x", "verifier": "y"}).status_code for _ in range(12)]
    assert codes[:10] == [400] * 10 and codes[10:] == [429, 429]
    oidc._exchange_limit.hits.clear()


# ---- guards and headers ---------------------------------------------------------------------------------------------------------

def test_a_cross_site_post_with_the_cookie_is_refused(client):
    h = {"X-Dev-User": "hr1", "X-Dev-Tenant": "t1", "X-Dev-Role": "hr_admin"}
    body = {"name": "Analyst"}
    assert client.post("/api/designations", json=body, headers={**h, "Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/designations", json=body, headers={**h, "Origin": "null"}).status_code == 403
    assert client.post("/api/designations", json=body, headers={**h, "Origin": "http://testserver"}).status_code == 201  # the app's own origin
    assert client.post("/api/designations", json={"name": "Clerk"}, headers=h).status_code == 201  # no Origin: not a browser cross-site request
    assert client.get("/api/designations", headers={**h, "Origin": "https://evil.example"}).status_code == 200  # reads are unaffected


def test_responses_carry_safe_headers(client):
    r = client.get("/api/me", headers={"X-Dev-User": "u", "X-Dev-Tenant": "t1"})
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    assert client.get("/health").headers["x-content-type-options"] == "nosniff"


def test_oversized_text_is_refused(client):
    hr = {"X-Dev-User": "hr1", "X-Dev-Tenant": "t1", "X-Dev-Role": "hr_admin"}
    pay = {"X-Dev-User": "pay1", "X-Dev-Tenant": "t1", "X-Dev-Role": "payroll"}
    long = "x" * 1000
    assert client.post("/api/designations", json={"name": long}, headers=hr).status_code == 422
    assert client.post("/api/employees", json={"email": "a@b.test", "name": long}, headers=hr).status_code == 422
    assert client.post("/api/holidays", json={"date": "2026-01-26", "name": long}, headers=hr).status_code == 422
    assert client.put("/api/payroll/settings", json={"company_name": long}, headers=pay).status_code == 422
    assert client.post("/api/leave/types", json={"name": long, "paid": False}, headers=hr).status_code == 422


def test_logout_goes_to_the_identity_sign_in_page_when_this_is_the_only_product(client, key):
    for items, expect_return in (([{"product": "employees"}], False), ([{"product": "employees"}, {"product": "tracker"}], True), (None, True)):
        jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
        jwk.update(kid="k1", alg="RS256", use="sig")
        seen = {}

        def handler(request: httpx.Request, items=items, jwk=jwk, seen=seen) -> httpx.Response:
            if request.url.path.endswith("/jwks.json"):
                return httpx.Response(200, json={"keys": [jwk]})
            if request.url.path.endswith("/token"):
                claims = {"iss": ISSUER, "aud": "employees-web", "sub": "user-1", "tid": TENANT, "email": "first@acme.test", "name": "First", "nonce": seen["nonce"],
                          "exp": int(time.time()) + 300, "iat": int(time.time())}
                return httpx.Response(200, json={"id_token": jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"}), "access_token": "tok"})
            if request.url.path.endswith("/api/me/products"):
                return httpx.Response(200, json={"items": items}) if items is not None else httpx.Response(500)
            return httpx.Response(404)

        settings = make_settings(app_env="test", auth_mode="oidc", app_base_url="https://employees.test.example", session_secret="s" * 32, identity_issuer_url=ISSUER,
                                 identity_client_id="employees-web", identity_client_secret="secret")
        c = TestClient(create_app(settings, oidc_http=httpx.Client(transport=httpx.MockTransport(handler))), base_url="https://employees.test.example")
        c.get("/auth/callback", params={"code": "c", "state": start(c, seen)})
        r = c.get("/auth/logout", follow_redirects=False)
        q = parse_qs(urlparse(r.headers["location"]).query)
        assert r.status_code == 303 and r.headers["location"].startswith(ISSUER + "/logout?") and q["client_id"] == ["employees-web"]
        assert ("post_logout_redirect_uri" in q) is expect_return, (items, r.headers["location"])


# ---- the mobile app's own sign-in: a bearer that Identity signed ---------------------------------------------------------------------

def identity_access_token(key, **over):
    claims = {"iss": ISSUER, "aud": "employees", "sub": "user-1", "tid": TENANT, "tenant_slug": "acme", "email": "first@acme.test", "name": "First Person",
              "product": "employees", "exp": int(time.time()) + 300, "iat": int(time.time()), **over}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def test_an_access_token_signed_by_identity_opens_the_api(client, key):
    c, _ = make_client(key)
    me = c.get("/api/me", headers={"Authorization": f"Bearer {identity_access_token(key)}"})
    assert me.status_code == 200 and me.json()["email"] == "first@acme.test"


def test_identity_tokens_that_are_wrong_are_refused(client, key):
    c, _ = make_client(key)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad = {
        "forged": identity_access_token(other),
        "expired": identity_access_token(key, exp=int(time.time()) - 10),
        "other product": identity_access_token(key, aud="tracker", product="tracker"),
        "other issuer": identity_access_token(key, iss="https://evil.example"),
        "no company": identity_access_token(key, tid=""),
    }
    for why, t in bad.items():
        assert c.get("/api/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401, why


def test_a_person_without_an_account_here_is_refused_even_with_a_good_token(client, key):
    c, _ = make_client(key)
    assert c.get("/api/me", headers={"Authorization": f"Bearer {identity_access_token(key)}"}).status_code == 200  # first person: administrator
    stranger = identity_access_token(key, sub="user-9", email="stranger@acme.test")
    assert c.get("/api/me", headers={"Authorization": f"Bearer {stranger}"}).status_code == 401
