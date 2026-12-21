"""Build an offline simulator with no CDN, local web server or ledger access."""

import base64
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root.parent / ".build/stick"
out.mkdir(exist_ok=True, parents=True)
wasm = out / "card.wasm"
exports = [
    "__wasm_call_ctors",
    "reset",
    "frame",
    "request",
    "state",
    "balance",
    "tries",
    "pending",
    "chime",
    "digit",
    "pet",
    "settled",
]
subprocess.run(
    [
        sys.executable,
        "-m",
        "ziglang",
        "c++",
        "-target",
        "wasm32-freestanding",
        "-std=c++11",
        "-Oz",
        "-fno-exceptions",
        "-fno-rtti",
        "-nostdlib",
        "-Wl,--no-entry",
        *("-Wl,--export=" + fn for fn in exports),
        "-Isrc",
        "src/Card.cpp",
        "src/Screen.cpp",
        "sim/Simulator.cpp",
        "-o",
        str(wasm),
    ],
    cwd=root,
    check=True,
)
page = (root / "sim/index.html").read_text()
html = out / "Penny-Flurry.html"
html.write_text(
    page.replace("__CARD_MODULE__", base64.b64encode(wasm.read_bytes()).decode())
)
print(html)
