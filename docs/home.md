# A private practice ledger

Use a Linux Pi with Python 3.13, systemd user services and Tailscale Serve. The iPhone and dashboard talk to the same SQLite journal. The phone needs Tailscale for the configured Pi, including away from home. The stick has no tailnet credentials.

Keep this installation in practice mode. Opening entries, interest, reversals and receipts persist. The ledger records practice amounts. It has no bank integration or scheduled allowance. Keep private configuration, signing keys, the database and backups outside the checkout.

## Set up the Pi

Use a dedicated user with a private home directory. For a first install, run these commands from the repo on the Pi. Use a new release directory for later updates. Preserve the data directory and keys.

~~~sh
umask 077
pf="$HOME/.local/share/penny-flurry"
mkdir -p "$pf/releases/first" "$HOME/.config/systemd/user"
cp -R server "$pf/releases/first/"
ln -s releases/first "$pf/current"
python3 -m venv "$pf/venv"
"$pf/venv/bin/python" -m pip install -r server/requirements.txt
install -m 600 server/deploy/penny-flurry* "$HOME/.config/systemd/user/"
~~~

Prepare a private JSON file outside Git. Substitute the actual Tailscale HTTPS origin without a trailing slash, the owner's Tailscale login email and the desired fictional opening amounts in **cents**. This command initializes an empty directory and refuses to replace any existing ledger.

~~~json
{
  "origin": "https://pi.example.invalid",
  "owner": "owner@example.invalid",
  "zone": "America/New_York",
  "children": [
    {"name":"Maple","spend":4250,"grow":8000,"give":750},
    {"name":"River","spend":1825,"grow":6500,"give":1000}
  ]
}
~~~

~~~sh
"$pf/venv/bin/python" -m server.manage init "$pf/data" < "$HOME/household-private.json"
loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now penny-flurry.service penny-flurry-close.timer
sock="/run/user/$(id -u)/penny-flurry/parent.sock"
curl --unix-socket "$sock" http://localhost/health
tailscale serve status
~~~

Check that the private HTTPS service has no existing /bank mount and is not using Funnel. Use a trusted origin. Apps sharing that origin also share the browser security boundary. Limit the tailnet ACL to the intended parents. The parent gateway trusts Serve's identity headers over its private Unix socket. Never forward untrusted client headers or expose the socket to another account.

~~~sh
sudo tailscale serve --bg --https=443 --set-path=/bank "unix:$sock"
tailscale serve status
~~~

Link the dashboard to **/bank/** and use **/bank/health** for its status. Check that **/bank/api/v1/family** rejects signed-out reads. First access from the configured owner's tailnet login registers their passkey. Complete this promptly from a trusted device. Family settings lets the owner revoke a session or issue one ten-minute invite to a second Tailscale login. Share that code privately. Both adults need their own passkeys.

## Connect a private iPhone build

From the Mac checkout, substitute your SSH alias for **my-pi**. The configuration contains the private URL and the public signing key. It carries no credentials. Regenerate the project after creating or removing this file.

~~~sh
ssh my-pi 'pf="$HOME/.local/share/penny-flurry"; cd "$pf/current" && "$pf/venv/bin/python" -m server.manage phone "$pf/data"' > iphone/PrivateEndpoint.json
make project
open PocketBank.xcodeproj
~~~

Select PocketBank, your development team, a unique private bundle identifier and a physical iPhone. Run and tap **Sign in with passkey**. Pull to refresh. Backgrounding locks the ledger. The device passcode or Face ID unlocks a saved session. The Bluetooth demo is independent. With no endpoint file a clean build starts the offline demo. Use a clean checkout for distribution.

## What works today

- Each account compounds on every closed family date at its dated annual rate divided by 365. The midnight timer and the next API read catch up missed dates. Internal balances retain twelve fractional places per cent. The app displays whole spendable cents. The Grow withdrawal clock counts exactly 30 days by default.
- Use **Manage account** to set a pet, enter an optional dated external balance or edit future rates and withdrawal windows. The external balance is display-only. The default replacement fee is zero. Reporting a lost card revokes its key and cancels pending offers.
- **Record a deposit** on the iPhone or dashboard. Select the child, tap **Deposit**, pick Spend, Grow or Give, enter the amount and add an optional note. Check the new balance, then confirm receipt of the cash. Either signed-in parent can do this without the child or a paired card. A completed receipt and journal entry appear immediately. If the connection drops, refresh and check **Recent activity** before starting another deposit. Finish outstanding exchanges first.
- **Record a cash withdrawal** the same way when the card isn't with you. Tap **Withdraw**, pick the account, enter the amount and what it was for, then confirm you handed over the cash. The note shows in **Recent activity**. The account's withdrawal window and balance still apply, and Grow starts a new 30-day window.
- **Card withdrawals** require a paired card to sign a current offer. When the ledger posts an approved card withdrawal, the stick plays a short jingle. Both screens can preview a withdrawal before pairing. Use **Connect USB stick** and follow the [StickS3 pairing guide](../firmware/README.md). A card publishes its P-256 public key as base64 DER SubjectPublicKeyInfo. Compare the lowercase SHA-256 hex fingerprint of the DER bytes. The card signs the ASCII bytes of **PF-1 enrollment**, a zero byte and the decoded grant using ES256. Return the unpadded base64url signature (32-byte r followed by 32-byte s). The first 16 grant bytes are the assigned UUID. Verify the Pi signing key separately at provisioning.
- The dashboard and phone use a first-party passkey issuer on the Pi. The mobile flow uses the system browser, a one-use authorization code with PKCE S256, state, nonce and a pinned ES256 ID token. It uses a small JSON token endpoint, without external provider discovery. Access expires after ten minutes. Device-only refresh credentials rotate and expire after 30 idle days. The browser cookie is named **__Secure-pf**, scoped to **/bank**, with Secure, HttpOnly and SameSite Strict. This differs from the root-scoped cookie in the reviewed draft because other apps share the host. Browser writes require origin and CSRF checks.
- The dashboard relays signed COSE frames over USB using the authenticated parent API. The separate card-only LAN listener is opt-in and requires a private TLS proxy. The phone's diagnostic BLE echo cannot carry a ledger approval. Test the firmware on both physical devices before relying on the practice flow.

## Back up and restore

On the trusted recovery Mac, install the server dependencies in a virtual environment. Generate the 3072-bit recovery key once. Keep the private PEM on the Mac with an independent secure copy. The Pi receives only the public key.

~~~sh
python -m server.manage recovery-key "$HOME/.config/penny-flurry"
scp "$HOME/.config/penny-flurry/backup.pub" my-pi:.local/share/penny-flurry/data/
~~~

On the Pi, set the destination to an existing private CIFS mount. The timer checks the filesystem type so a missing mount cannot silently fill local storage. Adapt the mount check to your storage if needed.

~~~sh
mkdir -p "$HOME/.config/penny-flurry"
printf 'PF_BACKUPS=/mnt/private/Backups\n' > "$HOME/.config/penny-flurry/backup.env"
systemctl --user enable --now penny-flurry-backup.timer
systemctl --user start penny-flurry-backup.service
systemctl --user list-timers 'penny-flurry*'
~~~

The daily job runs at 00:10 America/New_York and catches up after downtime. After a failure it retries twice at ten-minute intervals. Check the last result with `systemctl --user show penny-flurry-backup.service -p Result -p ExecMainExitTimestamp`.

The service takes a consistent SQLite snapshot and encrypts it with the Pi keys and configuration in an authenticated AES-GCM envelope. Snapshots accumulate in the PennyFlurry directory. Monitor capacity and set retention for the share.

Test restore on a trusted machine into a **new private directory**. The restored directory contains signing keys and household data.

~~~sh
python -m server.manage restore "$HOME/pf-restore-check" --file /path/to/snapshot.pfbackup --key "$HOME/.config/penny-flurry/recovery.pem"
~~~

Restore checks integrity, revokes sessions, drops outstanding credentials for pairing and sign-in, and creates **recovery.lock**. Keep the service stopped while reconciling later receipts, missing card and parent revocations, and recently registered credentials against independent records. Keep the lock in place if anything is uncertain. Only after reconciliation should the operator promote a restored directory and remove that lock. Never overwrite a running ledger.

## Checks

~~~sh
python3 -m venv .build/bank
.build/bank/bin/python -m pip install -r server/requirements.txt pytest pyyaml jsonschema playwright
make bank-test PYTHON=.build/bank/bin/python
make signin-test PYTHON=.build/bank/bin/python
~~~

The sign-in test needs macOS, Swift and Chrome. It uses a virtual authenticator with intercepted requests for a disposable household. It exercises the real Swift verifier, code replay rejection, token rotation, login, invitations, account decoding, a profile edit, Swift deposit receipts and mobile dashboard deposits. Run the [other checks](checks.md) separately.
