"""First-party passkey issuer for one household. No password or demo login."""

import hashlib
import hmac
import json
import re
import secrets
from urllib.parse import urlsplit

import jwt
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .cards import b64, sha, un64
from .ledger import DAY, Problem, check, dump, fields, iso, text, uid

CALLBACK = "org.pennyflurry.mobile:/signed-in"
CLIENT = "penny-flurry-ios"
COOKIE = "__Secure-pf"
UV = UserVerificationRequirement.REQUIRED


def token():
    return secrets.token_urlsafe(32)


def hashed(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def identity(email):
    return hashlib.sha256(email.lower().strip().encode()).hexdigest()


def ticket(ledger, kind, login, data, seconds):
    k = token()
    ledger.sql(
        "INSERT INTO tickets VALUES(?,?,?,?,?)",
        hashed(k),
        kind,
        login,
        ledger.now + seconds,
        dump(data),
    )
    return k


def redeem(ledger, k, kind, login):
    row = ledger.sql(
        "SELECT * FROM tickets WHERE hash=? AND kind=? AND login=? AND expires>?",
        hashed(k),
        kind,
        login,
        ledger.now,
    ).fetchone()
    check(row, "This sign-in or invitation expired. Start again.", "expired", 401)
    ledger.sql("DELETE FROM tickets WHERE hash=?", hashed(k))
    return json.loads(row["data"])


def invite(ledger, email, actor):
    check(re.fullmatch(r"[^@\s]+@[^@\s]+", text(email, 254)))
    login = identity(email)
    check(
        not ledger.sql(
            "SELECT 1 FROM people WHERE login=? AND role!='pending'", login
        ).fetchone(),
        "Already a member.",
        "member",
        409,
    )
    check(
        ledger.one("SELECT count(*) FROM people WHERE disabled=0 AND role!='pending'")[
            0
        ]
        < 2,
        "Two parents already enrolled.",
        "full",
        409,
    )
    ledger.sql("DELETE FROM tickets WHERE kind='invite'")
    ledger.event(actor, "invite", login)
    return dict(
        token=ticket(ledger, "invite", login, {}, 600), expiresAt=iso(ledger.now + 600)
    )


def reserve(ledger, k, login):
    # Reserve only a passkey subject. Membership requires successful user verification.
    check(
        ledger.sql(
            "SELECT 1 FROM tickets WHERE hash=? AND kind='invite' AND login=? AND expires>?",
            hashed(k),
            login,
            ledger.now,
        ).fetchone(),
        "Invitation invalid or expired.",
        "invitation",
        403,
    )
    ledger.sql(
        "INSERT INTO people(id,role,login) VALUES (?,'pending',?) ON CONFLICT(login) DO NOTHING",
        uid(),
        login,
    )


def accept(ledger, k, p):
    check(
        p["role"] == "pending" and passkeys(ledger, p),
        "Verify the invited passkey.",
        "invitation",
        403,
    )
    redeem(ledger, k, "invite", p["login"])
    check(
        ledger.one("SELECT count(*) FROM people WHERE disabled=0 AND role!='pending'")[
            0
        ]
        < 2,
        "Member limit reached.",
        "full",
        409,
    )
    ledger.sql("UPDATE people SET role='parent' WHERE id=?", p["id"])
    ledger.event(p["id"], "join", p["id"])
    return ledger.family(person(ledger, p["login"]))


def passkeys(ledger, p, rp=None):
    if rp is None:
        return ledger.sql("SELECT * FROM passkeys WHERE actor=?", p["id"]).fetchone()
    return ledger.sql(
        "SELECT * FROM passkeys WHERE actor=? AND rp=?", p["id"], rp
    ).fetchone()


def login_for_token(ledger, route, body, req):
    """The person a native request belongs to, found from the credential it carries.

    Used only behind Cloudflare Access with the app's service token, where the
    edge proves the request came from the app but not who is using it.
    """
    row = None
    if route == "/token":
        grant = body.get("grant_type")
        if grant == "authorization_code":
            row = ledger.sql(
                "SELECT login FROM tickets WHERE hash=? AND kind='code' AND expires>?",
                hashed(str(body.get("code", ""))),
                ledger.now,
            ).fetchone()
        elif grant == "refresh_token":
            h = hashed(str(body.get("refresh_token", "")))
            row = ledger.sql(
                """SELECT p.login FROM people p JOIN sessions s ON s.actor=p.id
                WHERE s.kind='phone' AND (s.refresh=? OR s.id IN (SELECT session FROM used_refresh WHERE hash=?))""",
                h,
                h,
            ).fetchone()
    else:
        method, _, access = req.headers.get("Authorization", "").partition(" ")
        if method == "Bearer" and access:
            row = ledger.sql(
                "SELECT p.login FROM people p JOIN sessions s ON s.actor=p.id WHERE s.kind='phone' AND s.access=?",
                hashed(access),
            ).fetchone()
    check(row, "Sign in with your passkey.", "auth", 401)
    return row["login"]


def person(ledger, login):
    p = ledger.sql(
        "SELECT * FROM people WHERE login=? AND disabled=0", login
    ).fetchone()
    check(p, "This account needs an invitation.", "invitation", 403)
    return p


def options(ledger, origin, login, app, invitation=None):
    if invitation:
        reserve(ledger, invitation, login)
    p = person(ledger, login)
    check(
        p["role"] != "pending" or invitation,
        "Enter your invitation code.",
        "invitation",
        403,
    )
    if app:
        fields(
            app,
            "state",
            "nonce",
            "code_challenge",
            "client_id",
            "redirect_uri",
            "code_challenge_method",
            "scope",
            "response_type",
        )
        check(
            app["client_id"] == CLIENT
            and app["redirect_uri"] == CALLBACK
            and app["scope"] == "openid"
            and app["response_type"] == "code"
            and app["code_challenge_method"] == "S256"
        )
        for k in ("state", "nonce", "code_challenge"):
            check(re.fullmatch(r"[a-zA-Z0-9_-]{43}", app[k]))
    rp = urlsplit(origin).hostname
    known = passkeys(ledger, p, rp)
    if known:
        op = "get"
        value = generate_authentication_options(
            rp_id=rp,
            user_verification=UV,
            allow_credentials=[PublicKeyCredentialDescriptor(id=known["credential"])],
        )
    else:
        op = "create"
        value = generate_registration_options(
            rp_id=rp,
            rp_name="Penny Flurry",
            user_id=p["id"].encode(),
            user_name="Household " + ("owner" if p["role"] == "owner" else "parent"),
            authenticator_selection=AuthenticatorSelectionCriteria(
                user_verification=UV, resident_key=ResidentKeyRequirement.REQUIRED
            ),
        )
    data = json.loads(options_to_json(value))
    k = ticket(
        ledger,
        "passkey",
        login,
        dict(challenge=data["challenge"], op=op, app=app, invitation=invitation),
        180,
    )
    return dict(flow=k, op=op, options=data)


def complete(ledger, origin, login, body):
    p = person(ledger, login)
    flow = redeem(ledger, body["flow"], "passkey", login)
    cred = body["credential"]
    rp = urlsplit(origin).hostname
    known = passkeys(ledger, p, rp)
    args = dict(
        credential=cred,
        expected_challenge=un64(flow["challenge"]),
        expected_origin=origin,
        expected_rp_id=rp,
        require_user_verification=True,
    )
    try:
        if flow["op"] == "create":
            check(known is None)
            reg = verify_registration_response(**args)
            ledger.sql(
                "INSERT INTO passkeys VALUES (?,?,?,?,?)",
                p["id"],
                rp,
                reg.credential_id,
                reg.credential_public_key,
                reg.sign_count,
            )
            ledger.event(p["id"], "passkey registered", rp)
        else:
            check(known and known["credential"] == un64(cred["id"]))
            auth = verify_authentication_response(
                **args,
                credential_public_key=known["pub"],
                credential_current_sign_count=known["counter"],
            )
            check(auth.credential_id == known["credential"])
            ledger.sql(
                "UPDATE passkeys SET counter=? WHERE actor=? AND rp=?",
                auth.new_sign_count,
                p["id"],
                rp,
            )
    except WebAuthnException:
        raise Problem(403, "passkey", "Passkey verification failed.") from None
    if flow["app"]:
        if p["role"] == "pending":
            # The system browser can complete the invite before returning the native code.
            accept(ledger, flow["invitation"], person(ledger, login))
        code = ticket(ledger, "code", login, flow["app"], 60)
        return dict(
            redirect=CALLBACK + "?code=" + code + "&state=" + flow["app"]["state"]
        )
    return session(ledger, p, "web")


def session(ledger, p, kind, sid=None):
    access = token()
    refresh = token() if kind == "phone" else None
    csrf = token() if kind == "web" else None
    if sid:
        ledger.sql(
            "UPDATE sessions SET access=?,refresh=?,expires=?,idle=? WHERE id=?",
            hashed(access),
            hashed(refresh),
            ledger.now + 600,
            ledger.now + 30 * DAY,
            sid,
        )
    else:
        sid = uid()
        ledger.sql(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,NULL)",
            sid,
            p["id"],
            hashed(access),
            ledger.now + 600,
            hashed(refresh) if refresh else None,
            ledger.now + 30 * DAY,
            csrf,
            kind,
            ledger.now,
        )
        ledger.event(p["id"], "sign in", sid, kind)
    return dict(
        sessionId=sid,
        access_token=access,
        refresh_token=refresh,
        token_type="Bearer",
        expires_in=600,
        csrf=csrf,
    )


def exchange(ledger, login, body, key, issuer):
    p = person(ledger, login)
    check(body["client_id"] == CLIENT)
    if body["grant_type"] == "refresh_token":
        h = hashed(body["refresh_token"])
        s = ledger.sql(
            """SELECT * FROM sessions WHERE actor=? AND refresh=? AND revoked IS NULL AND idle>?""",
            p["id"],
            h,
            ledger.now,
        ).fetchone()
        if s is None:
            # Commit the revocation even when the response is an error.
            ledger.sql(
                "UPDATE sessions SET revoked=? WHERE actor=? AND id IN (SELECT session FROM used_refresh WHERE hash=?)",
                ledger.now,
                p["id"],
                h,
            )
            return None
        ledger.sql("INSERT INTO used_refresh VALUES (?,?)", h, s["id"])
        return session(ledger, p, "phone", s["id"])
    check(
        body["grant_type"] == "authorization_code" and body["redirect_uri"] == CALLBACK
    )
    app = redeem(ledger, body["code"], "code", login)
    check(
        hmac.compare_digest(
            app["code_challenge"], b64(sha(body["code_verifier"].encode("ascii")))
        ),
        "Invalid verifier.",
        "pkce",
        403,
    )
    result = session(ledger, p, "phone")
    result["id_token"] = jwt.encode(
        dict(
            iss=issuer,
            sub=p["id"],
            aud=CLIENT,
            exp=ledger.now + 120,
            iat=ledger.now,
            nonce=app["nonce"],
            sid=result["sessionId"],
            at_hash=b64(sha(result["access_token"].encode())[:16]),
        ),
        key,
        algorithm="ES256",
    )
    return result


def authenticated(ledger, login, req):
    p = person(ledger, login)
    if "Authorization" in req.headers:
        method, _, access = req.headers["Authorization"].partition(" ")
        check(method == "Bearer", "Sign in required.", "auth", 401)
        kind = "phone"
    else:
        access = req.cookies.get(COOKIE, "")
        kind = "web"
    s = ledger.sql(
        """SELECT * FROM sessions WHERE actor=? AND kind=? AND access=? AND expires>? AND revoked IS NULL""",
        p["id"],
        kind,
        hashed(access),
        ledger.now,
    ).fetchone()
    check(s, "Sign in with your passkey.", "auth", 401)
    if kind == "web" and req.method != "GET":
        check(
            hmac.compare_digest(s["csrf"], req.headers.get("X-CSRF-Token", "")),
            "Refresh the page.",
            "csrf",
            403,
        )
    return p, s
