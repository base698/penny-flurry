# Penny Flurry on StickS3

The device target is the [M5Stack StickS3 K150](https://docs.m5stack.com/en/core/StickS3). This is a practice build. The ESP32-S3 image cross-compiles and the C++ protocol runs against the Python ledger in tests. The screen, buttons, IMU, USB, power consumption and Wi-Fi still need physical tests.

## Play with a card

[Download the offline simulator](https://github.com/base698/penny-flurry/raw/refs/heads/main/docs/Penny-Flurry.html) and open the saved HTML file in a browser. No installation, passkey, network or actual account is needed.

1. Shake the globe, then watch the flakes fall and collect on the snowbank. Drag the LCD to tilt it. Pick a fox, frog or dragon.
2. Click **Enter demo PIN**, or press A to begin. B cycles the current digit and A accepts it. The browser starts with **123**. Hold B to go back one digit.
3. Press B to browse accounts. Choose an account on the parent panel, then **Request withdrawal**. Review the amount and balances. Release both buttons first. Hold A continuously for two seconds to accept or press B to decline. Motion has no authority over an offer.
4. Try **Simulate a lost receipt**. The demo applies the debit once and shows a delayed result. **Record parent deposit** increases the practice balance without a card decision.
5. Press A from the wallet to lock. Open **Parent PIN reset** to try recovery. The example parent code exists only in the simulator. **Reset demo** restores the fictional family.

The browser compiles the same `Card.cpp` and `Screen.cpp` as the device using WebAssembly. It copies the 240 × 135 RGB565 framebuffer directly to a canvas. The browser replaces the IMU, buttons, clock, PIN storage and server with test inputs. It has no access to a real card or the family ledger. The protocol harness separately exercises the real signing code and server.

## Build from the repository root

Use Python 3.12+, Node, a C++ compiler and Make. The first build downloads pinned tools and board packages.

~~~sh
python3 -m venv .build/stick/tools
.build/stick/tools/bin/python -m pip install -r firmware/requirements.txt
make simulator
open .build/stick/Penny-Flurry.html
make stick
~~~

The application image is `firmware/.pio/build/sticks3/firmware.bin`. Use PlatformIO to upload the matching bootloader, partition table and application together. Attach one StickS3 by a USB data cable. Follow the manufacturer's [download mode instructions](https://docs.m5stack.com/en/core/StickS3) if automatic reset fails. Substitute the USB port for the example below.

~~~sh
export PLATFORMIO_CORE_DIR="$PWD/.build/stick/pio"
.build/stick/tools/bin/python -m platformio device list
.build/stick/tools/bin/python -m platformio run -d firmware -t upload --upload-port /dev/cu.usbmodemEXAMPLE
~~~

## First setup and parent recovery

Set up each stick privately before handing it over.

- Press A at the globe. The stick generates its own eight-digit parent code using a hardware-seeded random generator. Save all eight digits, including initial zeros, in a password manager shared by the two parents. Hold A for two seconds to acknowledge. If the screen times out before you acknowledge, start again and save the newly displayed code.
- Choose and repeat a three-digit child PIN. There is no factory PIN. Five failed attempts lock the card even across restarts.
- To reset, hold B for three seconds on the globe or lockout screen. Enter the shared parent code with B and A. Choose and repeat the replacement PIN. An incorrect parent code starts a 30-second cooldown. Rebooting during that cooldown starts another full wait. Neither code crosses the USB or Wi-Fi link.
- Changing the child PIN preserves enrollment, balances and outstanding receipts. The old PIN stays in effect until the new one is confirmed. If both parents lose the recovery code, revoke the card in the owner dashboard before erasing and re-enrolling it. Reconcile any outstanding handoff first.

This is local privacy protection. Each verifier uses a random salt, the board identifier and PBKDF2-HMAC-SHA256. Development flash can be read or erased with physical access. Use synthetic amounts, isolate the practice network and keep the card under supervision. The default build does not provision secure boot, encrypted flash or production firmware signing.

## Battery

The 250 mAh cell charges over USB-C; the wallet's battery gauge turns lime with a bolt while charging. After ten idle minutes on the locked globe or PIN-lockout screen, the stick switches itself off. Press the power button once to turn it back on. Pairing, PIN and progress are kept.

## Pair over USB

Use the [private parent dashboard](../docs/home.md) from this revision in a desktop browser with [Web Serial](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API). Close other serial monitors. Configure optional Wi-Fi **before** pairing.

1. Sign in as the owner and choose **Connect USB stick**. Select the physical StickS3. Unlock its wallet.
2. Under the intended child, choose **Manage account → Pair a card via USB → Read from stick**. Compare all four rows of the card fingerprint to the dashboard. Continue only if they agree.
3. Choose **Send to stick**, compare the complete Pi fingerprint on both screens and press A on the stick. B cancels. Complete **Finish pairing** within the grant window. Unlock the card again to sync. If the stick timed out, unlock it before sending the challenge.
4. Leave the dashboard open and the cable attached for USB sync. Select **Disconnect USB stick** when done. If pairing was interrupted after approval, check the dashboard first. Revoke an existing binding before erasing and starting over.

The serial protocol uses 115200 baud and newline-delimited messages. `KEY` returns the DER public key in base64 plus its SHA-256 fingerprint. `PAIR <serverKey> <grant>` returns `PROOF <signature>` after physical approval. `USB` and `END` start and stop the USB relay. `Q` and `R` carry base64url [PF-1](../docs/wire.md) messages. Only the relay uses the parent session. The stick generates and retains its signing key locally.

## Optional home Wi-Fi

USB works independently. The opt-in listener exposes only the signed card exchange route. Start it on the Pi from the server release directory using its existing private data directory.

~~~sh
pf="$HOME/.local/share/penny-flurry"
cd "$pf/current"
"$pf/venv/bin/python" -m server.card_only "$pf/data" --socket "$XDG_RUNTIME_DIR/pf-card.sock"
~~~

Use a private LAN TLS reverse proxy with access to the owner-only Unix socket. Forward only `POST /v1/card/exchange` with a 4096-byte limit. Keep the parent service and its identity headers completely separate. Use a dedicated DNS hostname on port 443, a valid server certificate and an isolated trust root. Keep the listener off public networks. Return HTTP/1.1 with Content-Length and application/cose, without redirects, compression or chunked transfer.

On a trusted Mac, obtain the public root and leaf certificates directly from the administrator. The helper prompts locally for the network and passphrase. Use a trusted cable and an unlocked unpaired card. Close the dashboard port first.

~~~sh
.build/stick/tools/bin/python firmware/network.py /dev/cu.usbmodemEXAMPLE card.home.example /private/root.pem /private/leaf.pem
~~~

Pair the stick, disconnect USB and restart. The network task waits for clock sync, checks the CA and hostname and pins the leaf certificate's SHA-256 fingerprint. The card also checks the separate Pi signing key, the echoed nonce and the active request. The network settings are stored in development NVS. Plan to reprovision after a certificate or Wi-Fi change. USB remains usable when home Wi-Fi is unavailable.

## iPhone Bluetooth relay

A paired stick advertises a Penny Flurry GATT service only while it is unlocked, and drops any phone link when it locks. The signed-in parent app relays its PF-1 envelopes to `/api/v1/card/exchange` with the parent's session, as the dashboard does over USB. In the app, choose **Card sync → Start** and unlock the card nearby. The phone sees only signed envelopes; it cannot forge or alter a decision.

Service `5D876C63-4158-4D09-A872-CE7EEF523EF7` has two characteristics. The stick notifies requests on `8A78793E-…-7A07D80360B1`; the phone writes replies, with response, to `5E9B8532-…-A3C4A11EEF72`. Each value is one chunk: a flags byte (first = 1, last = 2), then up to MTU − 4 bytes. A lone chunk with both flags and no payload means the relay failed, and the stick backs off. USB takes priority over Bluetooth, and Bluetooth over home Wi-Fi. Pairing stays on USB.

## Verify before use

Install the server test dependencies from [the Pi guide](../docs/home.md), then run these commands on the Mac. The first host harness build fetches the checksum-pinned mbed TLS source matching the ESP32 framework.

~~~sh
make stick-test PYTHON=.build/bank/bin/python
make bank-test signin-test PYTHON=.build/bank/bin/python
~~~

Check both actual sticks for orientation, button mapping, power draw, IMU direction and sleep. Test a short hold, timeout, failed PIN attempts across reboot, parent recovery, a dropped reply and a second parent attempting a conflicting request. Check that a wrong certificate blocks the exchange. Verify revocation on the Pi. Confirm that only a single journal entry appears when power is interrupted. The browser runs no radio, flash or physical button tests.
