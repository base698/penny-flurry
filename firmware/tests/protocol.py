"""Exercise the C++ card with the actual PF-1 server, using a temporary family."""

import base64
import subprocess
import tempfile
from pathlib import Path

from server import card_only, cards, manage
from server.app import load_key
from server.ledger import Ledger, transaction

with (
    tempfile.TemporaryDirectory() as temp,
    subprocess.Popen(
        [".build/stick/protocol"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc,
):

    def send(raw):
        proc.stdin.write(raw.hex() + "\n")
        proc.stdin.flush()

    def read():
        line = proc.stdout.readline().strip()
        assert line, "card stopped"
        return bytes.fromhex(line)

    root = Path(temp) / "bank"
    manage.init(
        root,
        {
            "origin": "https://demo.invalid",
            "owner": "owner@demo.invalid",
            "children": [{"name": "Maple", "spend": 4250, "grow": 8000, "give": 750}],
            "zone": "America/New_York",
        },
    )
    key = load_key(root, "server.pem")
    with transaction(root / "ledger.sqlite") as db:
        now = db.execute("select min(at) from journal").fetchone()[0]
        ledger = Ledger(db, now)
        owner = db.execute("select * from people").fetchone()
        child = ledger.family(owner)["children"][0]["childId"]
        public = read()
        token = cards.prepare(
            ledger,
            owner["id"],
            {
                "childId": child,
                "publicKey": base64.b64encode(public).decode(),
                "fingerprint": cards.sha(public).hex(),
            },
        )["token"]
        send(cards.public(key.public_key()))
        send(cards.un64(token))
        cards.pair(ledger, owner["id"], {"token": token + "." + cards.b64(read())})

    client = card_only.create(root, lambda: now).test_client()
    url = "/v1/card/exchange"

    def exchange():
        response = client.post(url, data=read(), content_type="application/cose")
        assert response.status_code == 200 and response.mimetype == "application/cose"
        return response.data

    def quote():
        with transaction(root / "ledger.sqlite") as db:
            return Ledger(db, now).quote(
                owner["id"],
                {
                    "childId": child,
                    "account": "spend",
                    "amountCents": 500,
                    "direction": "withdraw",
                },
            )["requestId"]

    assert client.get("/api/v1/family").status_code == 404
    assert client.post(url, json={}).status_code == 415
    assert (
        client.post(url, data=b"unsigned", content_type="application/cose").status_code
        == 403
    )
    assert (
        client.post(url, data=b"0" * 4097, content_type="application/cose").status_code
        == 413
    )
    send(exchange())
    rid = quote()
    send(exchange())
    lost = exchange()
    with transaction(root / "ledger.sqlite") as db:
        assert lost and Ledger(db, now).request(rid)["state"] == "posted"
    now += 120
    send(exchange())
    with transaction(root / "ledger.sqlite") as db:
        Ledger(db, now).finish(rid, "exchange", owner, {})
    send(exchange())
    other = quote()
    send(exchange())
    send(exchange())
    assert proc.stdout.readline().strip() == "ok"
    assert proc.wait(timeout=4) == 0
    with transaction(root / "ledger.sqlite") as db:
        assert Ledger(db, now).request(other)["state"] == "declined"
        assert (
            db.execute("select count(*) from journal where kind='withdraw'").fetchone()[
                0
            ]
            == 1
        )
    (root / "recovery.lock").touch()
    assert (
        client.post(url, data=b"x", content_type="application/cose").status_code == 503
    )
    print(
        "PASS PF-1: enrollment, snapshot, signed hold, reboot recovery, single debit, decline."
    )
