"""Optional signed-card listener. Use a private Unix socket behind a LAN TLS proxy."""

import argparse
import os
import time
from pathlib import Path

from flask import Flask, Response, request

from . import cards, ledger
from .app import load_key


def create(root, clock=time.time):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 4096
    key = load_key(root, "server.pem")

    @app.post("/v1/card/exchange", provide_automatic_options=False)
    def exchange():
        if (root / "recovery.lock").exists():
            return "", 503
        if request.mimetype != "application/cose":
            return "", 415
        if request.headers.get("Authorization") or request.headers.get("Cookie"):
            return "", 403
        raw = request.get_data()
        if not raw:
            return "", 400
        try:
            with ledger.transaction(root / "ledger.sqlite") as db:
                bank = ledger.Ledger(db, int(clock()))
                bank.catch_up()
                signed = cards.exchange(bank, key, raw)
            return Response(
                signed,
                content_type="application/cose",
                headers={"Cache-Control": "no-store"},
            )
        except (ledger.Problem, ValueError, KeyError, TypeError, OverflowError):
            return "", 403

    return app


if __name__ == "__main__":
    from waitress import serve

    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--socket", type=Path, required=True)
    args = parser.parse_args()
    if not args.socket.is_absolute():
        parser.error("Specify a private, absolute Unix socket path.")
    serve(
        create(args.root.resolve()),
        unix_socket=str(args.socket),
        unix_socket_perms="600",
        threads=2,
        max_request_body_size=4097,
        clear_untrusted_proxy_headers=True,
    )
