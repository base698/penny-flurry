"""Optional home Wi-Fi provisioning over a physically connected, unpaired stick."""

import argparse
import base64
import getpass
import hashlib
import ssl
from pathlib import Path

import serial

parser = argparse.ArgumentParser()
parser.add_argument("port", help="StickS3 USB CDC port")
parser.add_argument("host", help="Private DNS name of the card-only HTTPS host")
parser.add_argument("ca", type=Path, help="One trusted root certificate in PEM format")
parser.add_argument("leaf", type=Path, help="Verified server certificate in PEM format")
args = parser.parse_args()


def certificate(path):
    source = path.read_text().strip()
    if (
        not source.startswith("-----BEGIN CERTIFICATE-----")
        or source.count("-----BEGIN ") != 1
    ):
        parser.error("Supply a single public certificate.")
    return ssl.PEM_cert_to_DER_cert(source)


def encode(value):
    return base64.b64encode(value.encode()).decode()


root = ssl.DER_cert_to_PEM_cert(certificate(args.ca))
pin = hashlib.sha256(certificate(args.leaf)).hexdigest()
ssid = input("Wi-Fi network name: ")
password = getpass.getpass("Wi-Fi password: ")
line = " ".join(map(encode, [args.host.lower(), ssid, password, root])) + " " + pin
if len(line) > 4000:
    parser.error("Settings exceed the storage limit.")
with serial.Serial(args.port, 115200, timeout=5, write_timeout=5) as port:
    input("Unlock the unpaired stick and press Return. ")
    port.reset_input_buffer()
    port.write(("NET " + line + "\n").encode())
    port.flush()
    if port.read_until(b"NET OK\n", 6000).replace(b"\r", b"").endswith(b"NET OK\n"):
        print("Saved. Pair via USB, then restart the stick to use home Wi-Fi.")
    else:
        raise SystemExit("No confirmation. Check the port, unlock state and settings.")
