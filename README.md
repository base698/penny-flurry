![Penny Flurry — a little bank for pocket money. A mint-green card holds an orange fox inside a snow globe.](art/penny-flurry.svg)

<p align="center"><strong>Spend a little. Grow a little. Give a little. Shake for snow.</strong></p>
<p align="center"><a href="#try-it-on-a-mac">Run the demo</a> &nbsp; · &nbsp; <a href="docs/home.md">Connect a Pi</a> &nbsp; · &nbsp; <a href="docs/review.md">Read the design</a> &nbsp; · &nbsp; <a href="docs/openapi.yaml">OpenAPI</a> &nbsp; · &nbsp; <a href="docs/wire.md">Card protocol</a></p>

<img src="art/phone.png" width="238" align="right" alt="The iPhone demo with Maple's three practice balances and a Bluetooth test button">

## The five-dollar test

You're in a toy aisle. Your kid has $42.50 and wants to spend five dollars. They should be able to answer two questions before cash changes hands.

**What am I taking out? How much will I have left?**

Penny Flurry is an open-source family allowance project. A parent counts the cash. A kid gets a pocket-sized card with two buttons, a little screen and a pet that lives in a snow globe.

**[Download the StickS3 simulator](https://github.com/base698/penny-flurry/raw/refs/heads/main/docs/Penny-Flurry.html)** and open it in a browser. Shake the snow globe, unlock with demo PIN **123**, then request a withdrawal. Hold A for two seconds to approve. The simulator runs the device’s C++ screen and button logic as WebAssembly with fictional accounts. [Build the firmware and pair a stick](firmware/README.md).

**Try the iPhone demo.** The phone plays both parent and card. A companion Mac app can echo a Bluetooth packet. The demo resets when the app restarts.

1. Choose **Maple → Spend → Withdraw → $5**.
2. Tap **Preview on card**. Check **$42.50 → $37.50**.
3. Try a short tap. Nothing happens. Hold for two seconds instead.
4. Check the practice receipt, then tap **Cash exchanged**.

For a deposit, pick the account, enter the amount and tap **Review deposit**. Only the parent confirms receipt. The offline demo never touches your home ledger. All screenshots use fictional accounts.

<br clear="right">

## Bring the practice accounts home

<p align="center">
<img src="art/dashboard.png" width="69%" alt="The Pi dashboard shows Maple and River with their own balances, rules and pixel pets">
<img src="art/family.png" width="22%" alt="Native iPhone practice ledger showing Maple's accounts">
</p>

[Set up a private Raspberry Pi](docs/home.md) to keep a journal across restarts. Sign in with a passkey on the dashboard or in the iPhone app. A second parent can join with a private invitation. Edit a pet, schedule a rate change or preview a withdrawal while you wait for the sticks.

**Practice only.** No real money moves. The server checks signatures from simulated PF-1 cards in tests. A signed-in parent can record a cash deposit or a cash withdrawal, with a note, from the phone or dashboard. Card withdrawals need the card's signature, and the stick plays a jingle once both sides have approved. The StickS3 firmware includes USB and optional home Wi-Fi. Physical validation, the signed Bluetooth relay, automatic replacement fees and TestFlight are still ahead.

## Three places for a dollar

| Account | Starting annual rate | A rule kids can explain |
| :-- | --: | :-- |
| 🛍️ **Spend** | 2% | I can take it out whenever I want. |
| 🌱 **Grow** | 6% | I can take money out once every 30 days. |
| 💚 **Give** | 8% | I can set this aside for someone else. |

The owner can set future rates for each child. Each day earns the annual rate divided by 365. Fractions of a penny count. Leave $10 in Grow and the first spendable penny appears after seven days.

## Try it on a Mac

Use Xcode with an iOS 17 or newer simulator and [XcodeGen](https://github.com/yonaskolb/XcodeGen). The Mac Bluetooth helper targets macOS 14 or newer.

```sh
git clone https://github.com/base698/penny-flurry.git
cd penny-flurry
brew install xcodegen
make check
make project
open PocketBank.xcodeproj
```

Select **PocketBank**, choose an iPhone simulator and press **Run**. To try real Bluetooth, select your own development team and unique bundle ID, then run on a physical iPhone.

### Turn your Mac into a test card

Run `make beacon`. Allow Bluetooth when prompted. On the phone, open **Bluetooth test → Send test** and compare the six-character tags on both screens. Close PocketBeacon when finished to stop advertising.

The phone sends a random challenge in a 20-byte packet. The Mac replies with a different message type and the same challenge. No accounts, names, PINs or dollar amounts cross the radio. This checks the radio path only. The [proposed production service](docs/wire.md) uses different UUIDs and signed messages.

## Where the project is heading

```mermaid
flowchart LR
    A[Parent on iPhone] <-->|Private HTTPS| B[Home ledger on Pi]
    C[Card at home] <-->|Signed messages over Wi-Fi| B
    D[Card away from home] <-.->|Planned Bluetooth LE| A
    E[Parent dashboard] <-->|Tailscale| B
    C <-->|USB| E
```

The [M5StickS3](https://docs.m5stack.com/en/core/StickS3) is designed for a replaceable 3D-printed shell. Shake it and snow swirls around a pixel pet. Tilt it and the flakes drift, fall and settle. A cash request pauses the game and requires a fresh button hold.

The Pi keeps the balance. Lose a card and a parent can revoke its key, pair a spare and bring back the pet along with the accounts. A replacement never resets the Grow timer.

| Start here | What to look for |
| --- | --- |
| [Design decisions](docs/review.md) | Two parent accounts, a child PIN, the cash handoff and lost cards |
| [PF-1 HTTP API](docs/openapi.yaml) | Quote a transaction, recover a receipt and prevent double posting |
| [PF-1 card protocol](docs/wire.md) | The same offer travels over home Wi-Fi or a phone relay |
| [Agreement tests](docs/checks.md) | Two parents racing, a dropped connection and a lost card |

## Help test the awkward bits

Try to spend the same five dollars twice. Cancel right before the hold finishes. Try using the other child's account. If something surprises you, share the steps and the **fictional** starting balance. Leave household data and device identifiers out of screenshots and issues.

Code and original artwork are available under the [MIT license](LICENSE).
