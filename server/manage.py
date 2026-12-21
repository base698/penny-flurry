"""Local operator commands. Run as python -m server.manage on a private host."""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import cards, identity, ledger
from .app import create, load_key


def write_key(path, key):
    with path.open("xb") as f:
        f.write(
            key.private_bytes(
                ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
            )
        )


def init(root, cfg):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if any(root.iterdir()):
        raise SystemExit("Use a new, empty directory.")
    url = urlsplit(cfg["origin"])
    if not (
        url.scheme == "https" and url.hostname and not url.path and not url.username
    ):
        raise ValueError("Invalid configuration or failed integrity check.")
    if not (cfg["owner"] and "@" in cfg["owner"]):
        raise ValueError("Invalid configuration or failed integrity check.")
    for name in ("server", "issuer"):
        write_key(root / (name + ".pem"), ec.generate_private_key(ec.SECP256R1()))
    ledger.setup(
        root / "ledger.sqlite",
        cfg["zone"],
        cfg["children"],
        identity.identity(cfg["owner"]),
        int(time.time()),
    )
    (root / "config.json").write_text(ledger.dump({"origin": cfg["origin"]}))


def phone(root):
    origin = json.loads((root / "config.json").read_text())["origin"]
    key = load_key(root, "issuer.pem").public_key()
    return dict(
        base=origin + "/bank",
        issuerKey=cards.b64(
            key.public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
        ),
    )


def maintenance(root):
    if (root / "recovery.lock").exists():
        raise SystemExit("Recovery hold in effect.")
    with ledger.transaction(root / "ledger.sqlite") as db:
        ledger.Ledger(db, int(time.time())).catch_up()
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise SystemExit("SQLite check failed.")


OAEP = padding.OAEP(
    mgf=padding.MGF1(hashes.SHA256()),
    algorithm=hashes.SHA256(),
    label=b"Penny Flurry v1",
)


def backup(root, out):
    maintenance(root)
    public = ser.load_pem_public_key((root / "backup.pub").read_bytes())
    if not (public.key_size == 3072):
        raise ValueError("Invalid configuration or failed integrity check.")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        snap = Path(tmp) / "ledger.sqlite"
        with (
            sqlite3.connect(root / "ledger.sqlite") as src,
            sqlite3.connect(snap) as dst,
        ):
            src.backup(dst)
        data = {"ledger.sqlite": cards.b64(snap.read_bytes())}
        for name in ("issuer.pem", "server.pem", "backup.pub", "config.json"):
            data[name] = cards.b64((root / name).read_bytes())
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    header = b"PF01" + public.encrypt(key, OAEP) + nonce
    encrypted = header + AESGCM(key).encrypt(nonce, ledger.dump(data).encode(), header)
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = out / (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + ".pfbackup")
    with dest.with_suffix(".tmp").open("xb") as f:
        f.write(encrypted)
        f.flush()
        os.fsync(f.fileno())
    dest.with_suffix(".tmp").replace(dest)
    if not (dest.read_bytes() == encrypted):
        raise ValueError("Invalid configuration or failed integrity check.")
    print(dest.name)


def restore(root, src, secret):
    raw = src.read_bytes()
    if not (raw[:4] == b"PF01"):
        raise ValueError("Invalid configuration or failed integrity check.")
    private = ser.load_pem_private_key(secret.read_bytes(), None)
    key = private.decrypt(raw[4:388], OAEP)
    data = json.loads(AESGCM(key).decrypt(raw[388:400], raw[400:], raw[:400]))
    root.mkdir(mode=0o700)
    (root / "recovery.lock").touch()
    for name in (
        "issuer.pem",
        "server.pem",
        "backup.pub",
        "config.json",
        "ledger.sqlite",
    ):
        (root / name).write_bytes(cards.un64(data[name]))
    with ledger.transaction(root / "ledger.sqlite") as db:
        if not (db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"):
            raise ValueError("Invalid configuration or failed integrity check.")
        db.execute(
            "UPDATE sessions SET revoked=? WHERE revoked IS NULL", (int(time.time()),)
        )
        db.execute("DELETE FROM tickets")
    print("Restored with all sessions revoked and recovery locked.")


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument(
        "action",
        choices=[
            "init",
            "phone",
            "serve",
            "serve-edge",
            "close",
            "backup",
            "restore",
            "recovery-key",
        ],
    )
    p.add_argument("root", type=Path)
    p.add_argument("--file", type=Path)
    p.add_argument("--key", type=Path)
    p.add_argument("--socket")
    args = p.parse_args()
    root = args.root.resolve()
    match args.action:
        case "init":
            init(root, json.load(sys.stdin))
        case "phone":
            print(ledger.dump(phone(root)))
        case "serve":
            from waitress import serve

            if not args.socket or not Path(args.socket).is_absolute():
                p.error("A private Unix socket is required.")
            serve(
                create(root, private_socket=True),
                unix_socket=args.socket,
                unix_socket_perms="600",
                threads=5,
                max_request_body_size=32768,
                channel_timeout=30,
                clear_untrusted_proxy_headers=True,
            )
        case "serve-edge":
            from waitress import serve

            from .edge import Edge

            if not args.socket or not Path(args.socket).is_absolute():
                p.error("A private Unix socket is required.")
            serve(
                create(root, edge=Edge(json.loads((root / "edge.json").read_text()))),
                unix_socket=args.socket,
                unix_socket_perms="600",
                threads=5,
                max_request_body_size=32768,
                channel_timeout=30,
                clear_untrusted_proxy_headers=True,
            )
        case "close":
            maintenance(root)
        case "backup":
            backup(root, args.file)
        case "restore":
            restore(root, args.file, args.key)
        case "recovery-key":
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            write_key(root / "recovery.pem", key)
            (root / "backup.pub").write_bytes(
                key.public_key().public_bytes(
                    ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
                )
            )
