# PF-1 · Agreement tests

This is the release checklist for future live components. The automated tests cover the Swift demo and diagnostic packets, simulated cash UI, server, browser passkeys and the Swift login flow. Hardware and real cash remain outside the tested scope.

| Test | Expected behavior |
| --- | --- |
| Approve the example in the API | The card shows Spend, withdraw $5.00, $42.50 → $37.50. One two-second hold produces a single receipt. The initiator sees “Give $5.00”. |
| Parent confirms 123 cents received on a $10 balance | $11.23 with one completed receipt, even without a paired card. Reject an unconfirmed deposit, stale revision, float, zero, negative amount or unknown account. A retry with the same key returns the original receipt. |
| Other parent starts at the same time | Exactly one request for this child. The loser gets 409 and the current request ID. Neither parent can claim that the other handed out cash. |
| Other child or card | A substituted card ID, request ID, amount, direction, decision digest, expired nonce, signature or key must never post. |
| Disconnect after hold | Recover the same ID from either route. Return the same receipt or status, even after a restart. Do not direct a second cash payment. |
| Decline, cancel or expire | The first terminal transition wins. No balance change or withdrawal slot used. An approval at exactly the expiry instant is too late. |
| Missed closes | $10 in Grow becomes 1,001 available cents after seven complete daily closes. Re-run after crash and DST change. Verify one posting per day, including zero whole-cent days. |
| Rolling limit | Deny Grow at 2,591,999 seconds and allow at 2,592,000. A deposit or new device does not restart it. An audited no-cash reversal restores the slot. |
| Two bonds, two parents | A bonded but revoked phone cannot fetch a quote. An uninvited TestFlight install gets only synthetic data. Revoking one parent preserves the other’s sessions. |
| Recovery | Pair a spare with a different key, invalidate pending offers, restore pet and history and charge at most one fee. A restored server still rejects the old device. |
| PIN and pet | Five failed three-digit PIN attempts survive a power cycle. A parent can replace the PIN using the shared recovery code. Check that the balance and enrollment survive. Shake to scatter snow and wait for the flakes to settle. Shaking while locked shows no balance. Interrupt the snow globe, release both buttons and require a new hold. |
| Bluetooth fragmentation | Exercise 20-byte writes, maximum length, timeout, wrong order, duplicate and truncated fragments. Reject the lab UUID on production and the production UUID in the lab. |

## Local checks

Use a Mac with Xcode, XcodeGen and Python 3. Run the practice and probe checks with `make check`. Run the iOS flow with `make ui SIM="iPhone 17"` or choose a simulator in Xcode and run Product → Test. The UI test intentionally uses the bundled synthetic profiles by default.

Validate the contract in an isolated environment with `uv run --with openapi-spec-validator --with jsonschema --with pyyaml python tests/contract.py`.

See [Pi and parent login tests](home.md#checks) for the server and cross-platform checks.
