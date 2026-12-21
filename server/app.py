"""Parent gateway, served behind Tailscale Serve or, with an Edge, behind Cloudflare Access."""

import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from flask import Flask, Response, jsonify, make_response, request
from werkzeug.exceptions import HTTPException

from . import cards
from . import identity as auth
from .ledger import Ledger, Problem, check, dump, fields, iso, migrate, transaction


def load_key(root, name):
    return serialization.load_pem_private_key((root / name).read_bytes(), None)


def create(root, clock=time.time, *, private_socket=False, edge=None):
    root = Path(root)
    path = root / "ledger.sqlite"
    config = json.loads((root / "config.json").read_text())
    migrate(path, urlsplit(config["origin"]).hostname)
    origin = edge.origin if edge else config["origin"]
    issuer = origin + "/bank"
    host = urlsplit(origin).netloc
    key = load_key(root, "server.pem")
    signer = load_key(root, "issuer.pem")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 24576

    @app.after_request
    def secure(resp):
        resp.headers["Cache-Control"] = "private, no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return resp

    @app.errorhandler(Problem)
    def problem(e):
        return Response(
            dump(e.body),
            status=e.body["status"],
            content_type="application/problem+json",
        )

    @app.errorhandler(Exception)
    def fail(e):
        if isinstance(e, HTTPException):
            return problem(Problem(e.code, "http", e.name))
        if isinstance(e, sqlite3.IntegrityError):
            return problem(
                Problem(
                    409, "conflict", "Refresh the ledger and check the current state."
                )
            )
        if isinstance(
            e, (KeyError, ValueError, TypeError, OverflowError, AttributeError)
        ):
            return problem(Problem(400, "invalid", "Check the request and try again."))
        app.logger.error("Unhandled error class %s", type(e).__name__)
        return problem(
            Problem(
                503,
                "unavailable",
                "Service unavailable. Check the receipt before retrying.",
            )
        )

    @app.route("/", defaults={"route": ""}, methods=["GET", "POST", "PUT", "DELETE"])
    @app.route("/<path:route>", methods=["GET", "POST", "PUT", "DELETE"])
    def gateway(route):
        if route == "bank" or (edge and route != "health" and not route.startswith("bank/")):
            return Response(status=308, headers={"Location": "/bank/"})
        route = "/" + route.removeprefix("bank/")
        method = request.method
        if (root / "recovery.lock").exists():
            raise Problem(
                503,
                "restore",
                "Reconcile receipts and revoked cards before unlocking recovery.",
            )
        if route == "/health" and method == "GET":
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
                check(db.execute("SELECT rehearsal FROM household").fetchone() == (1,))
            return jsonify(service="penny-flurry", mode="practice", protocol="PF-1")
        # Serve targets localhost over its owner-only Unix socket.
        check(
            request.host == host or (private_socket and request.host == "localhost"),
            "Unknown host.",
            "host",
            403,
        )
        if edge:
            # A person's email from Access, or None for the app's service token.
            email = edge.email(edge.claims(request))
            login = auth.identity(email) if email else None
        else:
            login = auth.identity(request.headers.get("Tailscale-User-Login", ""))
            check(login != auth.identity(""), "Use the private network.", "tailnet", 403)
        if method == "GET" and route in ("/", "/authorize", "/app.js", "/style.css"):
            check(login, "Sign in through Cloudflare Access.", "access", 403)
            name = {"/": "index.html", "/authorize": "index.html"}.get(route, route[1:])
            return send_asset(name)
        if method not in ("GET", "HEAD"):
            # Browser requests (Origin, or our own session cookie) must come from
            # this site. Cloudflare Access adds its own CF_Authorization cookie to
            # every proxied request, so only our cookie counts here.
            if "Origin" in request.headers or auth.COOKIE in request.cookies:
                check(
                    request.headers.get("Origin") == origin,
                    "Origin mismatch.",
                    "origin",
                    403,
                )
            check(
                not request.content_length
                or request.is_json
                or request.mimetype == "application/cose"
            )
        body = request.get_json() if request.is_json else {}
        check(type(body) is dict)
        now = int(clock())
        with transaction(path) as db:
            ledger = Ledger(db, now)
            ledger.sql("DELETE FROM tickets WHERE expires<=?", now)
            if login is None:
                # The app's service token: only its token and API calls, as the person
                # whose passkey-issued credential the request carries.
                check(
                    route == "/token" or route.startswith("/api/v1/"),
                    "Sign in through Cloudflare Access.",
                    "access",
                    403,
                )
                login = auth.login_for_token(ledger, route, body, request)
            if route == "/passkey/options" and method == "POST":
                check(request.headers.get("Origin") == origin)
                return jsonify(
                    auth.options(
                        ledger, origin, login, body.get("app"), body.get("invitation")
                    )
                )
            if route == "/passkey/finish" and method == "POST":
                check(request.headers.get("Origin") == origin)
                result = auth.complete(ledger, origin, login, body)
                if "redirect" in result:
                    return jsonify(result)
                resp = make_response(jsonify(ok=True))
                resp.set_cookie(
                    auth.COOKIE,
                    result["access_token"],
                    secure=True,
                    httponly=True,
                    samesite="Strict",
                    path="/bank",
                    max_age=600,
                )
                return resp
            if route == "/token" and method == "POST":
                result = auth.exchange(ledger, login, body, signer, issuer)
                if not result:
                    return problem(Problem(401, "refresh", "Sign in again."))
                return jsonify(result)
            p, s = auth.authenticated(ledger, login, request)
            if route == "/session" and method == "GET":
                return jsonify(
                    csrf=s["csrf"],
                    sessionId=s["id"],
                    expiresAt=iso(s["expires"]),
                    mode="practice",
                    serverKey=cards.b64(cards.public(key.public_key())),
                )
            check(route.startswith("/api/v1/"), "Unknown route.", "unknown", 404)
            route = route[len("/api/v1") :]
            ledger.catch_up()
            if p["role"] == "pending":
                check(
                    route == "/invitations/accept" and method == "POST",
                    "Accept the invitation first.",
                    "invitation",
                    403,
                )
            if route == "/card/exchange" and method == "POST":
                check(request.mimetype == "application/cose")
                return Response(
                    cards.exchange(ledger, key, request.get_data()),
                    content_type="application/cose",
                )
            parts = route[1:].split("/")
            if method == "GET":
                if parts == ["family"]:
                    return jsonify(ledger.family(p))
                if parts == ["sessions"]:
                    return jsonify(
                        sessions=[
                            dict(
                                sessionId=r["id"],
                                actorId=r["actor"],
                                kind=r["kind"],
                                createdAt=iso(r["created"]),
                                current=r["id"] == s["id"],
                            )
                            for r in ledger.sql(
                                "SELECT * FROM sessions WHERE revoked IS NULL AND (expires>? OR (refresh IS NOT NULL AND idle>?)) AND (actor=? OR ?='owner')",
                                now,
                                now,
                                p["id"],
                                p["role"],
                            )
                        ]
                    )
                if len(parts) == 2 and parts[0] == "requests":
                    return jsonify(ledger.request(parts[1]))
                if (
                    len(parts) == 3
                    and parts[0] == "children"
                    and parts[2] in ("profile", "details")
                ):
                    result = ledger.details(parts[1])
                    return jsonify(
                        result["profile"] if parts[2] == "profile" else result
                    )
                raise Problem(404, "missing", "Unknown route.")
            k = request.headers.get("Idempotency-Key", "")
            check(str(UUID(k)) == k, "Use a UUID idempotency key.")
            fingerprint = auth.hashed(dump([method, route, body]))
            previous = ledger.sql(
                "SELECT * FROM operations WHERE actor=? AND key=?", p["id"], k
            ).fetchone()
            if previous:
                check(
                    previous["input"] == fingerprint,
                    "This key was already used.",
                    "conflict",
                    409,
                )
                result, status = json.loads(previous["result"]), previous["status"]
                if isinstance(result, dict) and "requestId" in result:
                    result = ledger.request(result["requestId"])
            else:
                result, status = change(ledger, p, method, parts, body)
                ledger.sql(
                    "INSERT INTO operations VALUES(?,?,?,?,?)",
                    p["id"],
                    k,
                    fingerprint,
                    dump(result),
                    status,
                )
            resp = make_response(jsonify(result), status)
            if (
                method == "DELETE"
                and parts == ["sessions", s["id"]]
                and s["kind"] == "web"
            ):
                resp.delete_cookie(
                    auth.COOKIE, path="/bank", secure=True, samesite="Strict"
                )
            return resp

    def send_asset(name):
        from flask import send_from_directory

        return send_from_directory(Path(__file__).parent / "static", name)

    return app


def change(ledger, p, method, parts, body):
    actor = p["id"]
    owner = p["role"] == "owner"

    def restrict():
        check(owner, "Owner access required.", "role", 403)

    match method, parts:
        case "POST", ["deposits"]:
            check(
                p["role"] in ("owner", "parent"), "Parent access required.", "role", 403
            )
            return ledger.deposit(actor, body), 201
        case "POST", ["withdrawals"]:
            check(
                p["role"] in ("owner", "parent"), "Parent access required.", "role", 403
            )
            return ledger.withdraw(actor, body), 201
        case "POST", ["requests"]:
            return ledger.quote(actor, body), 201
        case "POST", ["requests", rid, action] if action in (
            "reverse",
            "cancel",
            "exchange",
        ):
            return ledger.finish(rid, action, p, body), 200
        case "PUT", ["children", cid, "rules"]:
            restrict()
            return ledger.rules(cid, body, actor), 200
        case "PUT", ["children", cid, "profile"]:
            return ledger.profile(cid, body, actor), 200
        case "POST", ["invitations", "accept"]:
            fields(body, "token")
            return auth.accept(ledger, body["token"], p), 200
        case "POST", ["invitations"]:
            restrict()
            fields(body, "email")
            return auth.invite(ledger, body["email"], actor), 201
        case "DELETE", ["sessions", sid]:
            session = ledger.one("SELECT * FROM sessions WHERE id=?", sid)
            check(owner or session["actor"] == actor, "Access denied.", "role", 403)
            ledger.sql("UPDATE sessions SET revoked=? WHERE id=?", ledger.now, sid)
            ledger.event(actor, "logout", sid)
            return None, 204
        case "POST", ["cards", "enrollments"]:
            restrict()
            return cards.prepare(ledger, actor, body), 201
        case "POST", ["cards", "enrollments", "prove"]:
            restrict()
            cards.pair(ledger, actor, body)
            return None, 204
        case "POST", ["cards", card, "revoke"]:
            cards.revoke(ledger, actor, card, body)
            return None, 204
        case _:
            raise Problem(404, "missing", "Unknown operation.")
