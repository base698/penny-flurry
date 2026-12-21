"""Cloudflare Access front door: identity only from a verified Access JWT."""

import time
from urllib.parse import urlsplit
from datetime import datetime
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from server import app, manage
from server import identity as auth
from server.edge import Edge
from server.ledger import Ledger, transaction, uid

start = int(datetime.fromisoformat("2026-03-07T23:00:00-05:00").timestamp())
home = "https://home.test.invalid"
edge_origin = "https://penny.test.invalid"
owner = "owner@test.invalid"
alias = "owner@work.test.invalid"
team, aud, service = "family", "aud-tag", "app-client.access"
issuer = "https://family.cloudflareaccess.com"
api = "/bank/api/v1"
wall = time.time  # the bank fixture fakes time.time; Access tokens use the real clock
signing = rsa.generate_private_key(public_exponent=65537, key_size=2048)
stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Keys:
    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=signing.public_key())


def assertion(key=signing, **claims):
    now = int(wall())
    body = dict(iss=issuer, aud=[aud], iat=now, exp=now + 300) | claims
    return jwt.encode({k: v for k, v in body.items() if v is not None}, key, "RS256")


@pytest.fixture
def bank(tmp_path, monkeypatch):
    root = tmp_path / "db"
    monkeypatch.setattr(manage.time, "time", lambda: start)
    manage.init(
        root,
        dict(origin=home, owner=owner, children=[dict(name="Maple", spend=100, grow=0, give=0)], zone="America/New_York"),
    )
    edge = Edge(
        dict(origin=edge_origin, team=team, aud=aud, service_tokens=[service], aliases={alias: owner}),
        keys=Keys(),
    )
    gateway = app.create(root, lambda: start, edge=edge)
    with transaction(root / "ledger.sqlite") as conn:
        ledger = Ledger(conn, start)
        session = auth.session(ledger, auth.person(ledger, auth.identity(owner)), "phone")

    def request(route, token=None, method="GET", body=None, bearer=None, more=None, cookies=None):
        headers = dict(more or {})
        if token:
            headers["Cf-Access-Jwt-Assertion"] = token
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        with gateway.test_client() as client:
            for name, value in (cookies or {}).items():
                client.set_cookie(name, value, domain=urlsplit(edge_origin).hostname)
            return client.open(route, base_url=edge_origin, method=method, headers=headers, json=body)

    request.session = session
    request.root = root
    return request


def test_tailscale_header_is_ignored(bank):
    r = bank("/bank/", more={"Tailscale-User-Login": owner})
    assert r.status_code == 403
    r = bank(api + "/family", bearer=bank.session["access_token"], more={"Tailscale-User-Login": owner})
    assert r.status_code == 403


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        assertion(key=stranger, email=owner),
        assertion(email=owner, aud=["other-app"]),
        assertion(email=owner, iss="https://evil.cloudflareaccess.com"),
        assertion(email=owner, iat=start, exp=int(wall()) - 120),
        assertion(email=owner, exp=None),
        assertion(common_name="someone-else.access"),
    ],
    ids=["garbage", "wrong-key", "wrong-audience", "wrong-issuer", "expired", "no-expiry", "unknown-service"],
)
def test_rejects_bad_assertions(bank, token):
    assert bank("/bank/", token).status_code == 403
    assert bank(api + "/family", token, bearer=bank.session["access_token"]).status_code == 403


def test_person_signs_in_by_email_and_alias(bank):
    assert bank("/bank/", assertion(email=alias)).status_code == 200
    r = bank(api + "/family", assertion(email=alias.upper()), bearer=bank.session["access_token"])
    assert r.status_code == 200, r.data
    # A verified email still needs its own session token for the API.
    assert bank(api + "/family", assertion(email=owner)).status_code == 401
    assert bank("/bank/", assertion(email="stranger@test.invalid")).status_code == 200
    r = bank(api + "/family", assertion(email="stranger@test.invalid"), bearer=bank.session["access_token"])
    assert r.status_code == 403


def test_passkey_options_use_the_edge_site(bank):
    r = bank("/bank/passkey/options", assertion(email=alias), method="POST", body={}, more={"Origin": edge_origin})
    assert r.status_code == 200, r.data
    assert r.json["op"] == "create"
    assert r.json["options"]["rp"]["id"] == "penny.test.invalid"
    r = bank("/bank/passkey/options", assertion(email=alias), method="POST", body={}, more={"Origin": home})
    assert r.status_code in (400, 403)


def test_service_token_reaches_only_the_api_as_the_session_owner(bank):
    app_token = assertion(common_name=service)
    r = bank(api + "/family", app_token, bearer=bank.session["access_token"])
    assert r.status_code == 200, r.data
    assert bank(api + "/family", app_token).status_code == 401
    assert bank(api + "/family", app_token, bearer="forged").status_code == 401
    assert bank("/bank/", app_token).status_code == 403
    r = bank("/bank/passkey/options", app_token, method="POST", body={}, more={"Origin": edge_origin})
    assert r.status_code == 403
    # Access forwards its own CF_Authorization cookie with every request; the
    # native app sends no Origin. That must not count as a browser request.
    r = bank(
        "/bank/token",
        app_token,
        method="POST",
        body=dict(client_id=auth.CLIENT, grant_type="refresh_token", refresh_token=bank.session["refresh_token"]),
        cookies={"CF_Authorization": app_token},
    )
    assert r.status_code == 200, r.data
    assert r.json["access_token"] != bank.session["access_token"]
    r = bank(
        "/bank/token",
        app_token,
        method="POST",
        body=dict(client_id=auth.CLIENT, grant_type="authorization_code", code="unknown", redirect_uri=auth.CALLBACK, code_verifier="x"),
    )
    assert r.status_code == 401


def test_edge_redirects_everything_outside_bank(bank):
    r = bank("/", assertion(email=owner))
    assert r.status_code == 308 and r.headers["Location"] == "/bank/"


def test_existing_passkeys_stay_on_the_home_site(bank):
    with transaction(bank.root / "ledger.sqlite") as conn:
        p = conn.execute("SELECT id FROM people").fetchone()["id"]
        conn.execute("UPDATE people SET credential=?,pub=?,counter=0 WHERE id=?", (b"cred", b"pub", p))
    from server.ledger import migrate

    migrate(bank.root / "ledger.sqlite", "home.test.invalid")
    migrate(bank.root / "ledger.sqlite", "home.test.invalid")
    with transaction(bank.root / "ledger.sqlite") as conn:
        rows = conn.execute("SELECT rp, credential FROM passkeys").fetchall()
    assert [(r["rp"], r["credential"]) for r in rows] == [("home.test.invalid", b"cred")]
