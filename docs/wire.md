# PF-1 · Card exchange protocol

**Practice implementation.** The [StickS3 firmware](../firmware/README.md) implements the signed mailbox over USB and optional home Wi-Fi. The Bluetooth relay below remains a design. Server and card are the signing endpoints. The phone forwards messages during away mode. A signed decision is specific to one offer. All example accounts and keys must be fictitious.

## Setup and keys

Use the parent dashboard to start a single-use, five-minute enrollment for one child. With the new card attached by USB, provision the private LAN endpoint, Wi-Fi and verified server public key and certificate pin. Generate a unique P-256 signing key on the card. Complete enrollment only after the card proves possession by signing the enrollment challenge and the parent verifies the on-screen fingerprint against the USB utility. Bind the new random card ID and public key to one child. Enforce one active card per child. Revoke first on loss. Treat key replacement as a new enrollment.

For the future Bluetooth relay, use authenticated BLE LE Secure Connections pairing with numeric comparison and bonding. Explicitly open a short pairing window after local unlock for each parent phone. Test two bonds on actual hardware. Block downgrade to Just Works. Forget a lost phone's bond at the card, revoke its app session immediately and require re-pairing after reset. The BLE link carries private information. Signatures prevent modification, they do not conceal data from a paired relay. Never broadcast names, balances or stable child IDs.

## Exchange

At home the card posts binary messages to the card-only TLS listener, `POST /v1/card/exchange`. Away the phone posts the same bytes at the parent gateway with an authenticated parent session. The gateway also checks household membership. Both require a valid card signature. The method returns one signed binary reply. No polling while asleep. Poll roughly every two seconds while awake, with jittered backoff on failure.

| Card → Pi | Pi → card | Behavior |
| --- | --- | --- |
| sync with fresh random nonce | snapshot or offer | Verify the echoed nonce and card. Include balance revision, server time, accounts, next withdrawal, pet settings and optional external snapshot. |
| decide with exact offer digest | receipt or status | Verify unlock, ownership, nonce, expiry, decision, balance, policy version and unconsumed offer. Journal and receipt are atomic. |
| recover with request ID and new nonce | receipt or status | Query a previous attempt. Never generate a second transaction to recover a missing reply. |

Persist the request ID before transmitting a decision. On restart recover by ID. A repeat of the same signed approval for a posted request returns the original receipt, even after expiry. Reject contradictory decisions or a new payload for that request. A revoked identity has no recovery access. Use the parent dashboard instead. Validate active identity before returning any cached response. An interrupted cash exchange remains visible to both parents.

## Wire format

`Content-Type: application/cose`. Tagged COSE_Sign1 (tag 18) with deterministic CBOR, protected headers `{1:-7, 4:kid}`, empty unprotected map and empty external AAD. ES256, SHA-256, 64-byte raw R || S. Key ID is an opaque byte string, looked up in the expected sender's trust store. Sign the encoded payload as specified in [RFC 9052](https://www.rfc-editor.org/rfc/rfc9052.html) and [RFC 9053](https://www.rfc-editor.org/rfc/rfc9053.html). Reject unknown versions, algorithms, duplicate keys, indefinite lengths, oversized frames or messages from the wrong role. Use [deterministic CBOR](https://www.rfc-editor.org/rfc/rfc8949.html#section-4.2). Keep the exact received signed offer bytes to hash.

Every payload is a text-keyed map with `v: 1`, `kind`, `cardId` (UUID text), and `nonce` (16 fresh random bytes chosen by the card per exchange and echoed in the response). All times on this wire are Unix seconds UTC. All other IDs are UUID text. Signed server replies also include `serverTime`. Only one outstanding exchange per connection. Never display a response for a different nonce.

| Kind | Additional fields |
| --- | --- |
| sync | lastRevision (unsigned integer, initially zero) |
| snapshot | revision, childId, accounts (three maps), pet (species, color, accessory, nickname), optional external (balanceCents and asOf date) |
| offer | requestId, childId, account, direction, amountCents, beforeCents, afterCents, revision, policyVersion, expiresAt, challenge (16 server-random bytes) |
| decide | requestId, challenge, digest (32 bytes of SHA-256 over complete signed offer), decision (accept or decline) |
| recover | requestId |
| receipt | requestId, receiptId, childId, account, direction, amountCents, afterCents, revision, postedAt, state |
| status | requestId when applicable, state, code |

Accounts use `spend`, `grow`, `give` and fields account, balanceCents, annualBps, nextWithdrawalAt (nullable). Directions use `deposit` or `withdraw`. Check the displayed arithmetic locally. The Pi pins the exact offer bytes and challenge for the active quote, replacing them on a new sync. Pause polling during review. Never extend the original 90-second request lifetime. A new sync after disconnect invalidates the previous challenge. Reject late decisions using server time, even if the card clock is wrong. Ignore lower revisions. Reject unsigned errors as proof of success. Show “Check receipt” on uncertainty.

## Bluetooth LE

The iPhone is the central. The stick is the peripheral. Use the same payload over Wi-Fi and Bluetooth. These production UUIDs are reserved for review.

| UUID | Direction | Purpose |
| --- | --- | --- |
| 84633fb1-7fc6-4b20-a187-1ae623daae00 | Service | PF-1 family card |
| 84633fb1-7fc6-4b20-a187-1ae623daae01 | Phone writes with response | Server reply to card, or a zero-length wake request after subscription |
| 84633fb1-7fc6-4b20-a187-1ae623daae02 | Card indicates | Signed card message to phone |

The phone subscribes before requesting a sync. A wake only requests a fresh signed sync. Never treat a BLE write acknowledgement as a cash receipt. Use an 8-byte fragment header of four unsigned big-endian 16-bit fields (version 1, message number, byte offset, total payload size). Start offset at zero. Cap total at 4096 bytes. Start with 20-byte characteristic values including header and use larger values only when the negotiated limits allow them. Serialize chunks in order, one active message per direction. Drop incomplete data after five seconds idle or disconnect. Reject gaps, overlaps, wrong totals, overflow and unknown versions. Reassemble and verify before processing. Retries start at offset zero with a fresh message number. Use only the signed request ID for deduplication.

## Running test service

The isolated [probe](../shared/Probe.swift) has its own service ending in 8101 and write/notify characteristic ending in 8102. The 20-byte probe begins with hex `50 42 01 01` and a 16-byte random UUID. The Mac returns `50 42 01 02` and those same bytes. It tests Core Bluetooth discovery, subscription, writes and notifications only. It does not implement the family service, attest identity or access a ledger.
