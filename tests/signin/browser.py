import base64
import json
import secrets
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from playwright.sync_api import expect, sync_playwright

from server import app, cards, manage

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    root = Path(tmp) / "test"
    cfg = dict(
        origin="https://test.invalid",
        zone="America/New_York",
        owner="example@test.invalid",
        children=[
            dict(name=n, spend=1250, grow=2250, give=250) for n in ["Maple", "River"]
        ],
    )
    manage.init(root, cfg)
    callbacks = []
    user = cfg["owner"]
    gateway = app.create(root)
    client = gateway.test_client(use_cookies=False)
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1210, "height": 900})

    def handle(req):
        r = req.request
        path = r.url.split("test.invalid")[-1]
        resp = client.open(
            path,
            method=r.method,
            base_url=cfg["origin"],
            data=r.post_data_buffer,
            headers={**r.all_headers(), "Tailscale-User-Login": user},
        )
        if path == "/bank/passkey/finish" and resp.json.get("redirect"):
            callbacks.append(resp.json["redirect"])
        req.fulfill(status=resp.status_code, body=resp.data, headers=dict(resp.headers))

    page.route("**/*", handle)
    page.on("pageerror", lambda err: print("ERROR", err))
    cdps = page.context.new_cdp_session(page)
    cdps.send("WebAuthn.enable")
    cdps.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "transport": "internal",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )
    page.set_default_timeout(5000)
    # Emulate a USB serial stream. The rest of the passkey and card gateway is real.
    page.add_init_script("""
        window.writes = [];
        const port = {
          open: async () => {}, close: async () => {},
          readable: new ReadableStream({start(c) {
            window.fromStick = text => c.enqueue(new TextEncoder().encode(text));
          }}),
          writable: new WritableStream({write(chunk) {
            const line=new TextDecoder().decode(chunk).trim();
            if (line==="USB" || line==="END") return;
            writes.push(line);
            document.body.dataset.written = writes.length;
          }})
        };
        Object.defineProperty(navigator, "serial", {value: {requestPort: async () => port}});
    """)
    page.goto(cfg["origin"] + "/bank/")
    page.get_by_text("Create parent passkey").wait_for()
    page.click("#login")
    page.wait_for_selector("#book")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator("article").count() == 2
    page.locator("[data-act=withdraw]").first.click()
    assert "$7.50" in page.inner_text("#preview")
    page.click(".close")
    page.locator("[data-act=edit]").first.click()
    page.fill("input[name=nickname]", "Hazel")
    page.click("button[type=submit]")
    page.wait_for_selector("dialog", state="hidden")
    page.click("#out")
    page.get_by_text("Sign in with passkey").click()
    page.wait_for_selector("#book")
    page.locator("[data-act=edit]").first.click()
    assert page.input_value("input[name=nickname]") == "Hazel"
    print("browser OK")
    page.click(".close")
    page.click("#stick")
    page.get_by_text("Disconnect USB stick").wait_for()
    page.locator("[data-act=edit]").first.click()
    page.click("#pair")
    page.click("#readkey")
    page.wait_for_selector('body[data-written="1"]')
    assert page.evaluate("writes[0]") == "KEY"
    signing = ec.generate_private_key(ec.SECP256R1())
    der = cards.public(signing.public_key())
    fingerprint = cards.sha(der).hex()
    key_line = "KEY " + base64.b64encode(der).decode() + " " + fingerprint + "\n"
    for data in [key_line[:20], key_line[20:]]:
        page.evaluate("s => fromStick(s)", data)
    expect(page.locator("input[name=fingerprint]")).to_have_value(fingerprint)
    page.click("button[type=submit]")
    page.click("#sendgrant")
    page.wait_for_selector('body[data-written="2"]')
    op, key, grant = page.evaluate("writes[1]").split()
    assert op == "PAIR"
    server = app.load_key(root, "server.pem")
    assert cards.un64(key) == cards.public(server.public_key())
    raw_grant = cards.un64(grant)
    sig = signing.sign(b"PF-1 enrollment\0" + raw_grant, ec.ECDSA(hashes.SHA256()))
    proof = cards.b64(
        b"".join(n.to_bytes(32, "big") for n in utils.decode_dss_signature(sig))
    )
    page.evaluate("s => fromStick(s)", "PROOF " + proof + "\n")
    expect(page.locator("textarea[name=signature]")).to_have_value(proof)
    page.click("button[type=submit]")
    page.get_by_text("Card paired").wait_for()
    packet = cards.sign(
        signing,
        raw_grant[:16],
        {
            "v": 1,
            "kind": "sync",
            "lastRevision": 0,
            "nonce": secrets.token_bytes(16),
            "cardId": str(UUID(bytes=raw_grant[:16])),
        },
    )
    page.evaluate("s => fromStick(s)", "Q " + cards.b64(packet) + "\n")
    page.wait_for_selector('body[data-written="3"]')
    op, reply = page.evaluate("writes[2]").split()
    assert op == "R" and cards.un64(reply)[0] == 0xD2
    page.click("#stick")
    page.get_by_text("Connect USB stick", exact=True).wait_for()
    page.locator("[data-act=edit]").first.click()
    page.once("dialog", lambda d: d.accept())
    page.click("#lost")
    page.get_by_text("Card paired").wait_for(state="hidden")
    print("Browser USB pairing, signed exchange and revocation OK")
    page.click("#settings")
    page.fill("input[name=email]", "second@test.invalid")
    page.get_by_text("Create code").click()
    invite = page.locator("textarea").input_value()
    page.click(".close")
    page.click("#out")
    page.get_by_text("Sign in with passkey").wait_for()
    with subprocess.Popen(
        [".build/signin-client"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as swift:

        def give(value):
            swift.stdin.write(json.dumps(value) + "\n")
            swift.stdin.flush()

        def receive():
            value = swift.stdout.readline().strip()
            assert value
            return value

        give(manage.phone(root))
        authorize = receive()
        assert authorize.startswith(cfg["origin"] + "/bank/authorize?")
        page.goto(authorize)
        with page.expect_response("**/passkey/finish"):
            page.get_by_text("Sign in with passkey").click()
        give(callbacks.pop())
        grant = json.loads(receive())

        def call(path, body=None, token=None):
            h = {"Tailscale-User-Login": cfg["owner"]}
            if body and token:
                h["Idempotency-Key"] = str(uuid4())
            if token:
                h["Authorization"] = "Bearer " + token
            return client.open(
                "/bank/" + path,
                base_url=cfg["origin"],
                method="POST" if body else "GET",
                headers=h,
                json=body,
            )

        assert call("token", {**grant, "code_verifier": "wrong"}).status_code == 403
        result = call("token", grant)
        assert result.status_code == 200
        assert call("token", grant).status_code == 401
        give(result.json)
        token = result.json["access_token"]
        f = call("api/v1/family", token=token)
        give(f.json)
        for c in f.json["children"]:
            give(call("api/v1/children/" + c["childId"] + "/details", token=token).json)
        deposit = call("api/v1/deposits", json.loads(receive()), token)
        assert deposit.status_code == 201 and deposit.json["cardId"] is None
        assert deposit.json["account"] == "grow" and deposit.json["afterCents"] == 2375
        give(deposit.json)
        assert receive() == "ok"
        print("Swift deposit body and receipt verified without a card")
        refresh = dict(
            client_id=grant["client_id"],
            grant_type="refresh_token",
            refresh_token=result.json["refresh_token"],
        )
        renewed = call("token", refresh)
        assert renewed.status_code == 200
        assert call("api/v1/family", token=token).status_code == 401
        new = renewed.json["access_token"]
        assert call("api/v1/family", token=new).status_code == 200
        assert call("token", refresh).status_code == 401
        assert call("api/v1/family", token=new).status_code == 401
        assert swift.wait(timeout=5) == 0
    user = "second@test.invalid"
    page.goto(cfg["origin"] + "/bank/")
    page.fill("input[name=invite]", invite)
    page.get_by_text("Accept invitation").click()
    page.get_by_text("Create parent passkey").click()
    page.wait_for_selector("#book")
    assert page.locator("article").count() == 2
    page.click("#settings")
    assert page.get_by_text("Create code").count() == 0
    print("Second parent acceptance OK")
    page.click(".close")
    page.locator("[data-act=deposit]").first.click()
    page.fill("input[name=amount]", "4.25")
    page.fill("input[name=note]", "Game prize")
    assert "$16.75" in page.inner_text("#preview")
    page.once("dialog", lambda prompt: prompt.dismiss())
    page.get_by_text("Confirm deposit").click()
    assert page.locator("dialog").is_visible()
    page.once("dialog", lambda prompt: prompt.accept())
    page.get_by_text("Confirm deposit").click()
    page.locator("#activity").get_by_text("Game prize").wait_for()
    assert "$16.75" in page.locator("article").first.inner_text()
    assert page.locator("[data-act=deposit]").count() == 2
    print("Parent cash deposit and cancel without a card OK")
    browser.close()
    print(
        "Swift parent login, PKCE, signed identity, account decoding and replay checks passed"
    )
