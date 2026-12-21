"""Build the PF-1 harness against the ESP32 core's mbed TLS version on macOS."""

import hashlib
import os
import subprocess
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = root / ".build/stick"
tls = out / "tls"
out.mkdir(exist_ok=True, parents=True)
if not (tls / "library/libmbedcrypto.a").exists():
    archive = out / "tls.tar.gz"
    urllib.request.urlretrieve(
        "https://github.com/Mbed-TLS/mbedtls/archive/refs/tags/mbedtls-2.28.7.tar.gz",
        archive,
    )
    expected = "4390bc4ab1ea9a1ddf3725f540d0f80838c656d1d7987a1cee8b4da43e4571de"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise SystemExit("Unexpected mbed TLS download")
    tls.mkdir(exist_ok=True)
    subprocess.run(
        ["tar", "xzf", archive, "-C", tls, "--strip-components", "1"], check=True
    )
    subprocess.run(
        ["make", "-j4", "-C", tls / "library", "libmbedcrypto.a"], check=True
    )
subprocess.run(
    [
        os.environ.get("CXX", "c++"),
        "-std=c++11",
        "-O1",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Ifirmware/src",
        "-I.build/stick/tls/include",
        "firmware/src/Card.cpp",
        "firmware/src/CardWire.cpp",
        "firmware/src/Session.cpp",
        "firmware/tests/protocol.cpp",
        tls / "library/libmbedcrypto.a",
        "-o",
        out / "protocol",
    ],
    cwd=root,
    check=True,
)
