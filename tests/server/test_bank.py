import base64
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from uuid import UUID

import cbor2
import jsonschema
import pytest
import yaml
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from server import app, cards, manage
from server import identity as auth
from server.ledger import DAY, UNIT, Ledger, Problem, transaction, uid

start = int(datetime.fromisoformat("2026-03-07T23:00:00-05:00").timestamp())
people = [
    dict(name="Maple", spend=4250, grow=1000, give=175),
    dict(name="River", spend=100, grow=250, give=300),
]
origin = "https://test.invalid"
login = "parent@test.invalid"
api = "/api/v1"


@pytest.fixture
def bank(tmp_path, monkeypatch):
    root = tmp_path / "db"
    monkeypatch.setattr(manage.time, "time", lambda: start)
    manage.init(
        root, dict(origin=origin, owner=login, children=people, zone="America/New_York")
    )
    now = [start]
    db = root / "ledger.sqlite"
    with transaction(db) as conn:
        ledger = Ledger(conn, start)
        owner = auth.person(ledger, auth.identity(login))
        session = auth.session(ledger, owner, "phone")
        first, second = ledger.family(owner)["children"]
    gateway = app.create(root, lambda: now[0])

    def request(
        route, body=None, method=None, k=None, access="auto", user=login, more=None
    ):
        headers = {"Tailscale-User-Login": user, "Idempotency-Key": k or uid()}
        if access == "auto":
            access = session["access_token"]
        if access:
            headers["Authorization"] = "Bearer " + access
        headers.update(more or {})
        binary = isinstance(body, bytes)
        with gateway.test_client() as client:
            return client.open(
                route,
                base_url=origin,
                method=method or ("POST" if body is not None else "GET"),
                headers=headers,
                **(
                    dict(data=body, content_type="application/cose")
                    if binary
                    else dict(json=body)
                ),
            )

    def refresh():
        assert request(api + "/family").status_code == 401
        data = request(
            "/token",
            dict(
                client_id=auth.CLIENT,
                grant_type="refresh_token",
                refresh_token=session["refresh_token"],
            ),
            access=None,
        )
        assert data.status_code == 200
        session.update(data.json)

    request.refresh = refresh
    request.now = now
    request.db = db
    request.root = root
    request.cid, request.second = first["childId"], second["childId"]
    request.owner = owner["id"]
    request.key = app.load_key(root, "server.pem")
    return request


def enroll(b, c=None):
    key = ec.generate_private_key(ec.SECP256R1())
    pub = cards.public(key.public_key())
    r = b(
        api + "/cards/enrollments",
        dict(
            childId=c or b.cid,
            publicKey=base64.b64encode(pub).decode(),
            fingerprint=cards.sha(pub).hex(),
        ),
    )
    assert r.status_code == 201, r.data
    grant = r.json["token"]
    signed = key.sign(
        b"PF-1 enrollment\0" + cards.un64(grant), ec.ECDSA(hashes.SHA256())
    )
    proof = cards.b64(
        b"".join(i.to_bytes(32, "big") for i in utils.decode_dss_signature(signed))
    )
    body = dict(token=grant + "." + proof)
    assert b(api + "/cards/enrollments/prove", body).status_code == 204
    assert b(api + "/cards/enrollments/prove", body).status_code >= 400
    card = UUID(bytes=cards.un64(grant)[:16])

    def frame(kind, **kw):
        data = dict(
            v=1, kind=kind, nonce=secrets.token_bytes(16), cardId=str(card), **kw
        )
        return cards.sign(key, card.bytes, data)

    frame.card = str(card)
    return frame


def send(b, frame):
    reply = b(api + "/card/exchange", frame)
    assert reply.status_code == 200, reply.data
    data = cbor2.loads(reply.data)
    headers, empty, payload, sig = data.value
    assert empty == {} and data.tag == 18
    assert cbor2.loads(headers)[1] == -7
    b.key.public_key().verify(
        utils.encode_dss_signature(
            int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        ),
        cards.encode(["Signature1", headers, b"", payload]),
        ec.ECDSA(hashes.SHA256()),
    )
    data = cbor2.loads(payload)
    assert data["nonce"] == cbor2.loads(cbor2.loads(frame).value[2])["nonce"]
    return data


def quote(b, jar="spend", amount=500, action="withdraw", k=None):
    return b(
        api + "/requests",
        dict(account=jar, direction=action, amountCents=amount, childId=b.cid),
        k=k,
    )


def decision(frame, offer, choice="accept"):
    data = cbor2.loads(cbor2.loads(offer).value[2])
    return frame(
        "decide",
        requestId=data["requestId"],
        challenge=data["challenge"],
        digest=cards.sha(offer),
        decision=choice,
    )


def test_rules(bank):
    b = bank
    assert b(api + "/family", user="").status_code == 403
    assert b(api + "/family", access=None).status_code == 401
    assert b(api + "/family", user="other@test.invalid").status_code == 403
    assert quote(b).status_code == 409
    family = b(api + "/family").json
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text())
    jsonschema.validate(
        family,
        {"$ref": "#/components/schemas/Family", "components": spec["components"]},
    )
    for x in [0, -1, False, 3.4, "2", 9999999]:
        assert quote(b, amount=x).status_code >= 400
    b.now[0] += 7 * DAY
    b.refresh()
    for _ in range(2):
        assert (
            b(api + "/family").json["children"][0]["accounts"][1]["balanceCents"]
            == 1001
        )
    with transaction(b.db) as conn:
        assert (
            conn.execute(
                "select count(*) from journal where kind='interest'"
            ).fetchone()[0]
            == 48
        )  # 23:00 EST plus seven days ends at midnight EDT, eight local closes
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("delete from journal")
    rules = b(api + "/children/" + b.cid + "/details").json["rules"]
    rules["accounts"][1]["annualBps"] = 1000
    assert (
        b(api + "/children/" + b.cid + "/rules", rules, method="PUT").status_code == 400
    )
    rules["effectiveDate"] = "2026-03-16"
    assert (
        b(api + "/children/" + b.cid + "/rules", rules, method="PUT").status_code == 200
    )
    assert b(api + "/family").json["children"][0]["accounts"][1]["annualBps"] == 600
    b.now[0] += DAY
    b.refresh()
    assert b(api + "/family").json["children"][0]["accounts"][1]["annualBps"] == 1000


def cash(b, **changes):
    return {
        "childId": b.cid,
        "account": "spend",
        "amountCents": 525,
        "revision": 1,
        "cashReceived": True,
        "note": "Prize",
        **changes,
    }


def test_parent_deposit(bank):
    b, path = bank, api + "/deposits"
    body = cash(b)
    assert b(path, body, access=None).status_code == 401
    assert quote(b).json["code"] == "unpaired"
    for change in (
        {"cashReceived": False},
        {"cashReceived": 1},
        {"direction": "withdraw"},
        {"account": "other"},
        {"note": "x" * 161},
        {"revision": True},
        *({"amountCents": v} for v in (0, -1, 1000000, True, 1.5, "5")),
    ):
        assert b(path, cash(b, **change)).status_code in (400, 422)
    key = uid()
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: b(path, body, k=key), range(4)))
    receipt = responses[0].json
    assert all(r.status_code == 201 and r.json == receipt for r in responses)
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text())
    for data, name in [(body, "Deposit"), (receipt, "Request")]:
        jsonschema.validate(
            data,
            {"$ref": "#/components/schemas/" + name, "components": spec["components"]},
        )
    assert receipt["state"] == "exchanged" and receipt["cardId"] is None
    assert receipt["afterCents"] == 4775 and receipt["revision"] == 2
    assert b(path, cash(b, amountCents=600), k=key).status_code == 409
    assert b(path, body).json["code"] == "stale"
    assert b(api + "/requests/" + receipt["requestId"]).json == receipt
    assert (
        b(
            api + "/requests/" + receipt["requestId"] + "/reverse", {"reason": "test"}
        ).status_code
        == 409
    )
    first, second = b(api + "/family").json["children"]
    assert first["unresolved"] is None and first["accounts"][0]["balanceCents"] == 4775
    assert second["accounts"][0]["balanceCents"] == 100
    with transaction(b.db) as db:
        (row,) = db.execute("SELECT * FROM journal WHERE kind='deposit'")
        assert (
            row["actor"] == b.owner and row["card"] is None and row["reason"] == "Prize"
        )
        assert int(row["units"]) == 525 * UNIT
        ledger = Ledger(db, start + 3600)
        ledger.catch_up()
        ledger.catch_up()
        expected = 4775 * UNIT
        assert ledger.units(b.cid, "spend") == expected + Ledger.interest(expected, 200)


def test_parent_withdrawal_without_card(bank):
    b, path = bank, api + "/withdrawals"

    def given(**changes):
        body = cash(b, **changes)
        del body["cashReceived"]
        return {**body, "cashGiven": True, "note": "Sand timer", **changes}

    for change in (
        {"cashGiven": False},
        {"note": "x" * 161},
        {"amountCents": 0},
        {"amountCents": 4251},
    ):
        assert b(path, given(**change)).status_code in (400, 422)
    assert b(path, cash(b)).status_code == 400
    receipt = b(path, given(amountCents=1000)).json
    spec = yaml.safe_load(Path("docs/openapi.yaml").read_text())
    jsonschema.validate(
        given(amountCents=1000),
        {"$ref": "#/components/schemas/Withdrawal", "components": spec["components"]},
    )
    assert receipt["direction"] == "withdraw" and receipt["state"] == "exchanged"
    assert receipt["cardId"] is None and receipt["afterCents"] == 3250
    first = b(api + "/family").json["children"][0]
    assert first["unresolved"] is None
    assert first["accounts"][0]["balanceCents"] == 3250
    assert first["accounts"][0]["nextWithdrawalAt"] is None
    history = b(api + "/children/" + b.cid + "/details").json["history"]
    assert history[0]["kind"] == "withdraw" and history[0]["reason"] == "Sand timer"
    assert history[0]["cents"] == -1000
    grow = b(path, given(account="grow", amountCents=100, revision=2)).json
    assert grow["afterCents"] == 900
    window = b(path, given(account="grow", amountCents=100, revision=3))
    assert window.json["code"] == "cooldown"
    assert b(path, given(amountCents=500), user="stranger@test.invalid").status_code in (
        401,
        403,
    )


def test_concurrent_parent_confirmations(bank):
    b = bank
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: b(api + "/deposits", cash(b)), range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert b(api + "/family").json["children"][0]["accounts"][0]["balanceCents"] == 4775


def test_deposit_with_card(bank):
    b, path = bank, api + "/deposits"
    f = enroll(b)
    child = b(api + "/family").json["children"][0]
    body = cash(b, revision=child["revision"], account="give")
    assert b(path, body).json["afterCents"] == 700
    assert send(b, f("sync", lastRevision=0))["accounts"][2]["balanceCents"] == 700
    q = quote(b).json
    assert b(path, cash(b, revision=q["revision"])).json["code"] == "unresolved"
    raw = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    send(b, decision(f, raw))
    assert b(path, cash(b, revision=q["revision"] + 1)).json["code"] == "unresolved"


def test_wire(bank):
    b = bank
    f = enroll(b)
    other = enroll(b, b.second)
    sync = f("sync", lastRevision=0)
    assert send(b, sync)["kind"] == "snapshot"
    for invalid in (
        sync + b"x",
        sync[:-2],
        sync[:-1] + bytes([sync[-1] ^ 1]),
        b"\xff",
        b"x" * 4097,
    ):
        assert b(api + "/card/exchange", invalid).status_code >= 400
    k = uid()
    req = quote(b, k=k).json
    assert quote(b, k=k).json == req
    assert quote(b, k=k, amount=200).status_code == 409
    rid = req["requestId"]
    assert send(b, other("sync", lastRevision=0))["kind"] == "snapshot"
    old = b(api + "/card/exchange", sync).data
    new = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    assert b(api + "/card/exchange", decision(f, old)).status_code == 409
    assert b(api + "/card/exchange", decision(other, new)).status_code >= 400
    accept = decision(f, new)
    with ThreadPoolExecutor(4) as pool:
        receipts = list(pool.map(lambda _: send(b, accept), range(4)))
    assert len({r["receiptId"] for r in receipts}) == 1
    assert receipts[0]["afterCents"] == 3750
    assert b(api + "/card/exchange", decision(f, new, "decline")).status_code == 409
    b.now[0] += 100
    assert (
        send(b, accept)["receiptId"]
        == send(b, f("recover", requestId=rid))["receiptId"]
    )
    assert b(api + "/requests/" + rid + "/exchange", {}).json["state"] == "exchanged"
    assert quote(b, amount=123, action="deposit").status_code == 201
    assert (
        b(api + "/cards/" + f.card + "/revoke", {"reason": "lost"}).status_code == 204
    )
    assert b(api + "/card/exchange", sync).status_code == 403
    assert b(api + "/card/exchange", accept).status_code == 403
    assert b(api + "/family").json["children"][0]["unresolved"] is None
    assert (
        send(b, enroll(b)("sync", lastRevision=0))["accounts"][0]["balanceCents"]
        == 3750
    )


def test_cooldown_and_reversal(bank):
    b = bank
    f = enroll(b)
    rid = quote(b, "grow").json["requestId"]
    reply = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    send(b, decision(f, reply))
    b.now[0] += 2 * DAY
    b.refresh()
    assert (
        b(api + "/requests/" + rid + "/reverse", dict(reason="no cash")).status_code
        == 200
    )
    with transaction(b.db) as db:
        bal = 1000 * UNIT
        for _ in range(3):
            bal += Ledger.interest(bal, 600)
        assert Ledger(db, b.now[0]).units(b.cid, "grow") == bal
    rid = quote(b, "grow").json["requestId"]
    reply = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    send(b, decision(f, reply))
    assert b(api + "/requests/" + rid + "/exchange", {}).status_code == 200
    for days in (5, 10, 15, 20, 25):
        b.now[0] = start + (days + 2) * DAY
        with transaction(b.db) as db:
            Ledger(db, b.now[0]).catch_up()
    b.now[0] = start + 32 * DAY - 1
    with transaction(b.db) as db:
        ledger = Ledger(db, b.now[0])
        ledger.catch_up()
        with pytest.raises(Problem):
            ledger.validate(b.cid, "grow", "withdraw", 50)
        ledger.now += 1
        ledger.validate(b.cid, "grow", "withdraw", 50)


def test_timeout_and_race(bank):
    b = bank
    f = enroll(b)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda i: quote(b), range(4)))
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]
    raw = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    b.now[0] += 90
    assert send(b, decision(f, raw))["state"] == "expired"
    assert b(api + "/family").json["children"][0]["accounts"][0]["balanceCents"] == 4250
    rid = quote(b).json["requestId"]
    raw = b(api + "/card/exchange", f("sync", lastRevision=0)).data
    assert b(api + "/requests/" + rid + "/cancel", {}).status_code == 200
    assert send(b, decision(f, raw))["state"] == "cancelled"
    assert b(api + "/family").json["children"][0]["accounts"][0]["balanceCents"] == 4250


def test_two_parents(bank):
    b = bank
    first, second = enroll(b), enroll(b, b.second)
    peer = "other@test.invalid"
    grant = b(api + "/invitations", dict(email=peer)).json["token"]
    for user, expected in [("wrong@test.invalid", 403), (peer, 200)]:
        res = b(
            "/passkey/options",
            dict(invitation=grant),
            user=user,
            access=None,
            more={"Origin": origin},
        )
        assert res.status_code == expected
    with transaction(b.db) as conn:
        ledger = Ledger(conn, start)
        p = auth.person(ledger, auth.identity(peer))
        assert p["role"] == "pending"
        # The browser suite separately exercises real WebAuthn registration.
        ledger.sql(
            "INSERT INTO passkeys VALUES (?,?,?,NULL,0)", p["id"], "test.invalid", b"test"
        )
        s = auth.session(ledger, p, "phone")

    def other(*args, **kwargs):
        return b(*args, **kwargs, user=peer, access=s["access_token"])

    assert other(api + "/family").status_code == 403
    assert other(api + "/deposits", cash(b)).status_code == 403
    assert (
        other(api + "/invitations/accept", dict(token=grant)).json["role"] == "parent"
    )
    assert other(api + "/invitations/accept", dict(token=grant)).status_code == 403
    assert (
        other(api + "/children/" + b.cid + "/rules", {}, method="PUT").status_code
        == 403
    )
    assert (
        other(api + "/invitations", dict(email="third@test.invalid")).status_code == 403
    )

    def deposit(client, c):
        return client(
            api + "/requests",
            dict(childId=c, account="spend", direction="deposit", amountCents=123),
        )

    with ThreadPoolExecutor(3) as pool:
        results = list(
            pool.map(
                lambda pair: deposit(*pair),
                [(b, b.cid), (other, b.cid), (other, b.second)],
            )
        )
    assert sorted(r.status_code for r in results[:2]) == [201, 409]
    assert results[2].status_code == 201
    loser = b if results[0].status_code == 409 else other
    winner = other if loser == b else b
    for f in (first, second):
        offer = b(api + "/card/exchange", f("sync", lastRevision=0)).data
        receipt = send(b, decision(f, offer))
        if f == first:
            assert (
                loser(
                    api + "/requests/" + receipt["requestId"] + "/exchange", {}
                ).status_code
                == 403
            )
            assert (
                winner(
                    api + "/requests/" + receipt["requestId"] + "/exchange", {}
                ).status_code
                == 200
            )
    assert [
        c["accounts"][0]["balanceCents"]
        for c in other(api + "/family").json["children"]
    ] == [4373, 223]
    revision = other(api + "/family").json["children"][0]["revision"]
    assert (
        other(api + "/deposits", cash(b, revision=revision)).json["afterCents"] == 4898
    )
    assert b(api + "/sessions/" + s["sessionId"], method="DELETE").status_code == 204
    assert other(api + "/family").status_code == 401
    assert deposit(other, b.cid).status_code == 401
    assert b(api + "/family").status_code == 200
    with transaction(b.db) as conn:
        conn.execute("update people set disabled=1 where id=?", (b.owner,))
    assert deposit(b, b.cid).status_code == 403


def test_recovery(bank, tmp_path):
    b = bank
    f = enroll(b)
    assert (
        b(api + "/cards/" + f.card + "/revoke", dict(reason="lost")).status_code == 204
    )
    key = manage.rsa.generate_private_key(public_exponent=65537, key_size=3072)
    secret = tmp_path / "secret.pem"
    manage.write_key(secret, key)
    (b.root / "backup.pub").write_bytes(
        key.public_key().public_bytes(
            manage.ser.Encoding.PEM, manage.ser.PublicFormat.SubjectPublicKeyInfo
        )
    )
    out = tmp_path / "backup"
    manage.backup(b.root, out)
    (snap,) = out.glob("*.pfbackup")
    recovered = tmp_path / "restored"
    manage.restore(recovered, snap, secret)
    assert (recovered / "recovery.lock").is_file()
    with transaction(recovered / "ledger.sqlite") as db:
        assert not db.execute(
            "SELECT id FROM sessions WHERE revoked IS NULL"
        ).fetchall()
        assert (
            db.execute("SELECT revoked FROM cards WHERE id=?", (f.card,)).fetchone()[0]
            == start
        )
        with pytest.raises(Problem):
            cards.exchange(Ledger(db, start), b.key, f("sync", lastRevision=0))
    from cryptography.exceptions import InvalidTag

    raw = snap.read_bytes()
    snap.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(InvalidTag):
        manage.restore(tmp_path / "tampered", snap, secret)
    assert not (tmp_path / "tampered").exists()
