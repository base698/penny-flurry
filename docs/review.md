# Penny Flurry · v1 review

**PF-1 design baseline.** The [reviewed revision](https://github.com/base698/penny-flurry/tree/e63b75b/docs) covers this design, the API, card protocol and test cases. See [the Pi guide](home.md) for the current practice build and differences from that design. Changes to money, identity or wire semantics need a fresh review before use with real cash.

## Five decisions

| Decision | Proposed default | Reason |
| --- | --- | --- |
| Who can move money? | Either signed-in parent may record cash received for either child. A withdrawal requires the assigned card. | The parent can accept cash without the child carrying a device. A found card alone cannot debit an account. |
| How do we sign in? | Each parent has their own passkey. Invite the second parent once. Face ID or device passcode unlocks an existing phone session. | A lost phone can be revoked independently. |
| What does the child's PIN protect? | Three digits set on the stick. Both parents share a separate eight-digit recovery code per card. | Hides the balance on a lost card. The two-button interaction may feel slow. |
| When does money move? | Deposits post when the parent confirms cash received. For withdrawals, wait for the signed receipt, give the cash and acknowledge the exchange. | A dropped connection cannot trigger a second debit. |
| How does it connect? | Direct Wi-Fi at home. Bluetooth via an authenticated parent phone and Tailscale away. Offline reads and play only. | No tailnet credential on a card and one consistent ledger. |

## Walk through a $5 withdrawal

1. A parent signs in, picks Maple → Spend → Withdraw → $5.00. The server quotes **$42.50 → $37.50** and reserves the request slot for 90 seconds. It does not debit yet.
2. The assigned card verifies the server offer. Wake and unlock it. It shows **Take out $5?**, Spend, before and after. Release all buttons. Hold Confirm for two seconds or press Next to decline.
3. The card signs its decision. The Pi checks identity, ownership, validity, limits and balance again inside one write transaction. One journal entry and one durable receipt are committed together. Both parents see the same receipt and which parent initiated it.
4. Only the initiating parent sees **Give $5**. The other sees **Cash with the other parent**. The initiator marks **Cash exchanged** once. Test only with pretend dollars first.
5. If a response disappears, recover the existing request by ID. A posted receipt can be recovered after 90 seconds. Neither phone should display a fresh cash instruction if physical handoff is uncertain. Show “Check whether cash changed hands” and reconcile with the initiating parent first.

## Record cash received

On the phone and dashboard, the parent checks the child, account and amount before confirming. A **POST /deposits** records a positive credit with an optional note and returns a completed receipt. It has no card ID and no pending handoff. The server rejects stale balance revisions and unresolved exchanges. An identical retry with the same idempotency key returns the same receipt. The signed card protocol remains available for existing clients.

## What the ledger promises

- **One child, one unresolved exchange.** A second parent's request returns 409 and the existing ID. Different children can transact simultaneously. State changes are conditional writes. Cancel and confirm races have one winner.
- **Requested → declined / expired / cancelled / stale / posted → exchanged or reversed.** Terminal requests cannot be revived. Only posted requests need cash reconciliation. An owner may reverse an unresolved, verified no-cash handoff with a reason. Keep an offsetting entry, undo the withdrawal slot and recompute any affected daily interest via journal adjustments. Never edit history. If correction would overdraw, require manual reconciliation.
- **Spend 2%, Grow 6%, Give 8%.** Integer USD cents for cash. Keep fractional interest in fixed decimal precision to at least 12 decimal places of a cent. At the close of each family-local date use the pre-interest closing balance including carried fractions × dated annual basis points ÷ 10,000 ÷ 365. Compound that daily and expose only whole available cents. One entry per account and date. Catch up missed closes before new operations, including DST and leap days. Settings are dated, never silently retroactive.
- Grow is Investment / Savings. The next withdrawal is available at the last successful, unreversed posting plus 2,592,000 seconds. Spend anytime. Give withdrawals are for donations by default. No transfers in v1. Rate and rule changes invalidate outstanding affected quotes. A dated external account snapshot is read-only, excluded from family totals and never receives family interest.
- Every entry records actor, card when applicable, request ID, reason and time. An encrypted daily backup off the Pi includes identities, limits and revocations. Reconcile the latest revocation log before accepting cards after restore. Block writes until recent receipts are reconciled.

## Trust boundaries

- **Existing Raspberry Pi** runs the private ledger. Add a dashboard tile under a private Tailscale HTTPS origin. The host and reverse proxy mapping are deployment settings. Keep the database off the web root. Bind the parent service behind the authenticated gateway. On home Wi-Fi expose only the signed card exchange endpoint with pinned TLS. No public tunnel or router port.
- **Two parents.** Bootstrap the owner locally on the Pi, then issue a one-use 10-minute invite bound to the second adult's verified identity. Give each parent only the required tailnet service access. Require a separately authenticated passkey-capable identity provider and an allowlisted issuer + subject. Invite acceptance requires a matching verified address and authenticated subject. Never use a child's PIN, display name or TestFlight email as authentication. Both parents can transact. Only the owner can invite, revoke parent access or change family rules by default.
- **Native sign-in.** Use the system authentication session, authorization code + PKCE S256, exact redirect allowlist, state and OIDC nonce. Require issuer, audience, subject, expiry and signature validation. No client secret in the app. Keep short-lived access tokens in memory, rotating refresh credentials in device-only Keychain. Revoke the phone session on logout or loss. Check live membership and session revocation on every money request. A local biometric check never creates a session. The dashboard uses secure HttpOnly SameSite cookies plus CSRF checks for writes. Proposed access lifetime 10 minutes, idle sign-in renewal 30 days. Choose the provider and verify passkey support on both phones before launch.
- **Card unlock.** Next cycles a digit, Confirm advances, long Next goes back. Mask finished digits, lock on sleep, persist failed attempts and lock after five failures until a parent resets in person. Hold B for three seconds on the locked screen and enter the card’s shared recovery code, then choose and confirm a replacement PIN. No default PIN. Keep a separate salted, device-bound verifier for each code. Never send a PIN to the server or log it. Treat it as a privacy screen, not evidence for authorizing funds. Use production flash protection and signed firmware before enabling real balances. The pet and snow globe may be shown while locked without identity or balances. Motion can never confirm. A request interrupts play.
- **Lost card.** Revoke immediately, cancel open offers and preserve posted receipts and the withdrawal clock. Enroll a replacement with new keys, re-sync balances and pet, set a new local PIN. One optional, waivable fee per replacement from Spend. Never create debt. A lost offline card cannot be remotely erased.

## Distribution

Use separate bundle IDs, keys and services for the lab and family beta. Build the beta from a clean checkout with synthetic demo mode accessible without joining the household. Never bundle names, PINs, network configuration or secrets. Give Apple review a working demo, accurate Bluetooth and privacy explanations, and instructions for the real sign-in boundary. Verify encryption/export answers and signing in App Store Connect. Start with an internal group, then submit the first external beta for review and privately invite the second parent after approval. TestFlight access and the family invitation are separate. No public beta link.

Design references include [transaction authorization](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html), [native OAuth](https://www.rfc-editor.org/rfc/rfc8252.html), [OAuth security](https://www.rfc-editor.org/rfc/rfc9700.html), [Apple authentication sessions](https://developer.apple.com/documentation/authenticationservices/aswebauthenticationsession), [Apple external testing](https://developer.apple.com/help/app-store-connect/test-a-beta-version/invite-external-testers/), [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) and [ESP32-S3 security](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/security/security.html).
