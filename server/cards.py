"""PF-1 signed mailbox. No endpoint can manufacture a child's approval."""

import base64
import hashlib
import json
import secrets
from datetime import datetime
from uuid import UUID

import cbor2
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

from .ledger import Problem, check, dump, fields, iso, number, text, uid


def sha(data):
    return hashlib.sha256(data).digest()


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def un64(s):
    return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)


def encode(data):
    return cbor2.dumps(data, canonical=True)


def decode(raw):
    data = cbor2.loads(raw)
    check(encode(data) == raw)
    return data


def public(key):
    return key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def sign(key, kid, data):
    headers = encode({1: -7, 4: kid})
    payload = encode(data)
    sig = key.sign(
        encode(["Signature1", headers, b"", payload]), ec.ECDSA(hashes.SHA256())
    )
    r, s = utils.decode_dss_signature(sig)
    frame = encode(
        cbor2.CBORTag(18, [headers, {}, payload, r.to_bytes(32) + s.to_bytes(32)])
    )
    check(len(frame) <= 4096)
    return frame


def verify(frame, lookup):
    try:
        check(0 < len(frame) <= 4096)
        item = decode(frame)
        check(type(item) is cbor2.CBORTag and item.tag == 18)
        headers, empty, payload, sig = item.value
        check(
            type(empty) is dict
            and not empty
            and type(headers) is bytes
            and type(payload) is bytes
        )
        protected = decode(headers)
        kid = protected[4]
        check(
            type(kid) is bytes and len(kid) == 16 and headers == encode({1: -7, 4: kid})
        )
        check(type(sig) is bytes and len(sig) == 64)
        key = lookup(kid)
        der = utils.encode_dss_signature(
            int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        )
        key.verify(
            der,
            encode(["Signature1", headers, b"", payload]),
            ec.ECDSA(hashes.SHA256()),
        )
        data = decode(payload)
        check(type(data) is dict and type(data["v"]) is int and data["v"] == 1)
        check(
            UUID(data["cardId"]).bytes == kid
            and str(UUID(data["cardId"])) == data["cardId"]
        )
        check(type(data["nonce"]) is bytes and len(data["nonce"]) == 16)
        return data
    except (
        Problem,
        InvalidSignature,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
        cbor2.CBORDecodeError,
    ):
        raise Problem(403, "frame", "Invalid or unrecognized card message.") from None


def p256(raw):
    key = serialization.load_der_public_key(raw)
    check(
        isinstance(key, ec.EllipticCurvePublicKey)
        and isinstance(key.curve, ec.SECP256R1)
    )
    check(public(key) == raw)
    return key


def prepare(ledger, actor, body):
    fields(body, "childId", "publicKey", "fingerprint")
    child = body["childId"]
    check(
        ledger.details(child)["cardId"] is None,
        "Revoke the old card first.",
        "active",
        409,
    )
    raw = base64.b64decode(body["publicKey"], validate=True)
    p256(raw)
    check(sha(raw).hex() == body["fingerprint"], "Fingerprint mismatch.")
    check(
        not ledger.sql("SELECT 1 FROM cards WHERE pub=?", raw).fetchone(),
        "Key already used.",
        "key",
        409,
    )
    card = uid()
    token = b64(UUID(card).bytes + secrets.token_bytes(32))
    ledger.sql(
        "INSERT INTO tickets VALUES(?,?,?,?,?)",
        sha(token.encode()),
        "pair",
        actor,
        ledger.now + 300,
        dump(dict(body, cardId=card)),
    )
    return dict(token=token, expiresAt=iso(ledger.now + 300))


def pair(ledger, actor, body):
    fields(body, "token")
    grant, proof = body["token"].split(".")
    row = ledger.one(
        "SELECT * FROM tickets WHERE hash=? AND kind='pair' AND login=?",
        sha(grant.encode()),
        actor,
    )
    check(row["expires"] > ledger.now, "Enrollment expired.", "expired", 410)
    data = json.loads(row["data"])
    raw = base64.b64decode(data["publicKey"])
    signature = un64(proof)
    check(len(signature) == 64)
    try:
        p256(raw).verify(
            utils.encode_dss_signature(
                int.from_bytes(signature[:32], "big"),
                int.from_bytes(signature[32:], "big"),
            ),
            b"PF-1 enrollment\0" + un64(grant),
            ec.ECDSA(hashes.SHA256()),
        )
    except InvalidSignature:
        raise Problem(403, "proof", "Invalid proof of possession.") from None
    c = data["childId"]
    ledger.sql(
        "INSERT INTO cards(id,child,pub,created) VALUES(?,?,?,?)",
        data["cardId"],
        c,
        raw,
        ledger.now,
    )
    ledger.sql(
        "DELETE FROM tickets WHERE kind='pair' AND json_extract(data,'$.childId')=?", c
    )
    ledger.bump(c)
    ledger.event(actor, "pair", data["cardId"])


def revoke(ledger, actor, card, body):
    fields(body, "reason")
    reason = text(body["reason"], 250)
    row = ledger.one("SELECT * FROM cards WHERE id=? AND revoked IS NULL", card)
    ledger.sql(
        "UPDATE cards SET revoked=?,reason=? WHERE id=?", ledger.now, reason, card
    )
    ledger.sql(
        "UPDATE requests SET state='cancelled' WHERE card=? AND state='requested'", card
    )
    ledger.bump(row["child"])
    ledger.event(actor, "revoke", card, reason)


def exchange(ledger, key, frame):
    def lookup(kid):
        return p256(
            ledger.one(
                "SELECT pub FROM cards WHERE id=? AND revoked IS NULL",
                str(UUID(bytes=kid)),
            )[0]
        )

    data = verify(frame, lookup)
    card = data["cardId"]
    c = ledger.one("SELECT child FROM cards WHERE id=? AND revoked IS NULL", card)[0]
    child = ledger.child(c)
    base = dict(v=1, cardId=card, nonce=data["nonce"])
    base_keys = list(base) + ["kind"]

    def reply(kind, **kw):
        return sign(
            key,
            sha(public(key.public_key()))[:16],
            dict(base, kind=kind, serverTime=ledger.now, **kw),
        )

    if data["kind"] == "sync":
        fields(data, *base_keys, "lastRevision")
        check(
            number(data["lastRevision"]) <= child["revision"],
            "Server revision behind card.",
            "revision",
            409,
        )
        q = child["unresolved"]
        if q and q["state"] == "requested" and q["cardId"] == card:
            challenge = secrets.token_bytes(16)
            offer = {
                k: q[k]
                for k in (
                    "childId",
                    "requestId",
                    "account",
                    "direction",
                    "amountCents",
                    "beforeCents",
                    "afterCents",
                    "revision",
                )
            }
            expires = ledger.one(
                "SELECT expiry FROM requests WHERE id=?", q["requestId"]
            )[0]
            signed = reply(
                "offer",
                **offer,
                challenge=challenge,
                policyVersion=child["revision"],
                expiresAt=expires,
            )
            ledger.sql(
                "UPDATE requests SET offer=?,challenge=? WHERE id=?",
                signed,
                challenge,
                q["requestId"],
            )
            return signed
        if q and q["cardId"] == card:
            return reply(
                "status", requestId=q["requestId"], state="posted", code="recover"
            )
        profile = json.loads(
            ledger.one("SELECT profile FROM children WHERE id=?", c)[0]
        )
        external = profile.pop("external")
        accounts = []
        for a in child["accounts"]:
            nxt = a["nextWithdrawalAt"]
            accounts.append(
                dict(
                    account=a["account"],
                    annualBps=a["annualBps"],
                    balanceCents=a["balanceCents"],
                    nextWithdrawalAt=int(datetime.fromisoformat(nxt).timestamp())
                    if nxt
                    else None,
                )
            )
        return reply(
            "snapshot",
            childId=c,
            accounts=accounts,
            revision=child["revision"],
            pet=profile,
            **({"external": external} if external else {}),
        )
    check(data["kind"] in ("decide", "recover"))
    rid = data["requestId"]
    r = ledger.one(
        "SELECT * FROM requests WHERE id=? AND card=? AND child=?", rid, card, c
    )
    if data["kind"] == "decide":
        fields(data, *base_keys, "requestId", "decision", "challenge", "digest")
        check(
            data["decision"] in ("accept", "decline")
            and r["offer"]
            and r["challenge"] == data["challenge"]
            and sha(r["offer"]) == data["digest"],
            "Offer mismatch.",
            "mismatch",
            409,
        )
        digest = sha(encode(data))
        if r["decision"]:
            check(
                r["decision"] == digest,
                "Conflicting decision. Recover by ID.",
                "conflict",
                409,
            )
        elif r["state"] == "requested":
            ledger.decide(r, data["decision"] == "accept", digest)
            r = ledger.one("SELECT * FROM requests WHERE id=?", rid)
    else:
        fields(data, *base_keys, "requestId")
    if r["receipt"]:
        return reply(
            "receipt",
            requestId=rid,
            receiptId=r["receipt"],
            childId=c,
            account=r["jar"],
            direction=r["direction"],
            amountCents=r["amount"],
            afterCents=r["after"],
            revision=r["posted_rev"],
            postedAt=r["posted"],
            state=r["state"],
        )
    return reply("status", requestId=rid, state=r["state"], code=r["state"])
