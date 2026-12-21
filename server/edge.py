"""Cloudflare Access front door, used only by the listener behind cloudflared.

Every request through the tunnel carries a Cf-Access-Jwt-Assertion signed by
the team's Access keys. A person's browser carries their email; the iPhone app
carries the app's service token, so the person is found from the app's own
passkey-issued credential instead. Tailscale identity headers are never read
here: the tunnel passes whatever a client sends.
"""

import jwt

from .ledger import Problem, check

HEADER = "Cf-Access-Jwt-Assertion"


class Edge:
    def __init__(self, cfg, keys=None):
        self.origin = cfg["origin"]
        self.issuer = "https://" + cfg["team"] + ".cloudflareaccess.com"
        self.audience = cfg["aud"]
        self.services = set(cfg.get("service_tokens", []))
        self.aliases = {
            k.lower().strip(): v.lower().strip()
            for k, v in cfg.get("aliases", {}).items()
        }
        self.keys = keys or jwt.PyJWKClient(
            self.issuer + "/cdn-cgi/access/certs", cache_keys=True, lifespan=3600
        )

    def claims(self, request):
        token = request.headers.get(HEADER, "")
        check(token, "Sign in through Cloudflare Access.", "access", 403)
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            return jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                leeway=30,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
        except (jwt.PyJWTError, KeyError, ValueError):
            raise Problem(403, "access", "Sign in through Cloudflare Access.") from None

    def email(self, claims):
        """The household email for a person, or None for the app's service token."""
        email = str(claims.get("email") or "").lower().strip()
        if email:
            return self.aliases.get(email, email)
        check(
            claims.get("common_name") in self.services,
            "Sign in through Cloudflare Access.",
            "access",
            403,
        )
        return None
