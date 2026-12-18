![Penny Flurry — a little bank for pocket money. A mint-green card holds an orange fox inside a snow globe.](art/penny-flurry.svg)

<p align="center"><strong>Spend a little. Grow a little. Give a little. Shake for snow.</strong></p>
<p align="center"><a href="#try-it-on-a-mac">Run the demo</a> &nbsp; · &nbsp; <a href="docs/review.md">Read the design</a> &nbsp; · &nbsp; <a href="docs/openapi.yaml">OpenAPI</a> &nbsp; · &nbsp; <a href="docs/wire.md">Card protocol</a></p>

<img src="art/phone.png" width="238" align="right" alt="The iPhone demo with Maple's three practice balances and a Bluetooth test button">

## The five-dollar test

You're in a toy aisle. Your kid has $42.50 and wants to spend five dollars. They should be able to answer two questions before cash changes hands.

**What am I taking out? How much will I have left?**

Penny Flurry is an open-source family allowance project. A parent counts the cash. A kid gets a pocket-sized card with two buttons, a little screen and a pet that lives in a snow globe.

**Today you can try the exchange on an iPhone.** The phone stands in for both parent and card. A companion Mac app can play the Bluetooth side of the card. All amounts are pretend and reset when the app restarts.

1. Choose **Maple → Spend → Withdraw → $5**.
2. Tap **Preview on card**. Check **$42.50 → $37.50**.
3. Try a short tap. Nothing happens. Hold for two seconds instead.
4. Check the practice receipt, then tap **Cash exchanged**.

The illustration shows the proposed case. The screenshot shows the running app. The physical card, live ledger, sign-in, TestFlight beta and snow-globe play are still on the drawing board.

<br clear="right">

## Three places for a dollar

| Account | Starting annual rate | A rule kids can explain |
| :-- | --: | :-- |
| 🛍️ **Spend** | 2% | I can take it out whenever I want. |
| 🌱 **Grow** | 6% | I can take money out once every 30 days. |
| 💚 **Give** | 8% | I can set this aside for someone else. |

In the proposed ledger, families choose the rates. Each day earns the annual rate divided by 365. Fractions of a penny count. Leave $10 in Grow and the first spendable penny appears after seven days.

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
    D[Card away from home] <-->|Bluetooth LE| A
    E[Parent dashboard] <-->|Tailscale| B
```

The planned [M5StickS3](https://docs.m5stack.com/en/core/StickS3) sits inside a replaceable 3D-printed shell. Shake it and snow swirls around a pixel pet. Tilt it and the flakes drift downhill. A cash request pauses the game and requires a fresh button hold.

The Pi keeps the balance. Lose a card and a parent can revoke its key, pair a spare and bring back the pet along with the accounts. A replacement never resets the Grow timer.

| Start here | What to look for |
| --- | --- |
| [Design decisions](docs/review.md) | Two parent accounts, a child PIN, the cash handoff and lost cards |
| [Draft HTTP API](docs/openapi.yaml) | Quote a transaction, recover a receipt and prevent double posting |
| [Draft card protocol](docs/wire.md) | The same offer travels over home Wi-Fi or a phone relay |
| [Agreement tests](docs/checks.md) | Two parents racing, a dropped connection and a lost card |

## Help test the awkward bits

Try to spend the same five dollars twice. Cancel right before the hold finishes. Try using the other child's account. If something surprises you, share the steps and the **fictional** starting balance. Leave household data and device identifiers out of screenshots and issues.

Code and original artwork are available under the [MIT license](LICENSE).
