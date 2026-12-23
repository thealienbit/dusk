"""The login side of upstream_mcp_server.py: allows every login at once. Not a test itself.

It writes what happens to the file EVENTS. DENY refuses logins, NO_SIGN_UP refuses new apps,
TTL is the seconds a token lasts, and STEP_UP makes the server ask for the scope "write".
"""

from __future__ import annotations

import os
import secrets
import time
from typing import Any

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizeError,
    RefreshToken,
    construct_redirect_uri,
)
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthToken


def note(event: str) -> None:
    with open(os.environ["EVENTS"], "a", encoding="utf-8") as log:
        log.write(event + "\n")


class Logins:
    def __init__(self) -> None:
        self.clients: dict[str, Any] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        self.access: dict[str, AccessToken] = {}
        self.refresh: dict[str, RefreshToken] = {}

    async def get_client(self, client_id: str) -> Any:
        return self.clients.get(client_id)

    async def register_client(self, client: Any) -> None:
        note(f"register {client.client_name}")
        self.clients[client.client_id] = client

    async def authorize(self, client: Any, params: Any) -> str:
        scopes = params.scopes or []
        note(f"login {' '.join(sorted(scopes))}")
        if os.environ.get("DENY"):
            raise AuthorizeError(error="access_denied", error_description="no")
        code = secrets.token_urlsafe(24)
        self.codes[code] = AuthorizationCode(
            code=code,
            scopes=scopes,
            expires_at=time.time() + 60,
            client_id=client.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
        )
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    async def load_authorization_code(self, client: Any, code: str) -> AuthorizationCode | None:
        return self.codes.get(code)

    async def exchange_authorization_code(self, client: Any, code: AuthorizationCode) -> OAuthToken:
        del self.codes[code.code]
        return self._issue(client, code.scopes, code.resource)

    async def load_refresh_token(self, client: Any, token: str) -> RefreshToken | None:
        return self.refresh.get(token)

    async def exchange_refresh_token(self, client: Any, token: RefreshToken, scopes: list[str]) -> OAuthToken:
        note("refresh")
        del self.refresh[token.token]
        return self._issue(client, scopes or token.scopes, None)

    async def load_access_token(self, token: str) -> AccessToken | None:
        found = self.access.get(token)
        return found if found and (found.expires_at or 0) > time.time() else None

    async def revoke_token(self, token: Any) -> None:
        note("revoke")
        self.access.clear()
        self.refresh.clear()

    def _issue(self, client: Any, scopes: list[str], resource: str | None) -> OAuthToken:
        ttl = int(os.environ.get("TTL", "600"))
        access, refresh = f"access-{secrets.token_hex(8)}", f"refresh-{secrets.token_hex(8)}"
        self.access[access] = AccessToken(
            token=access,
            client_id=client.client_id,
            scopes=scopes,
            expires_at=int(time.time()) + ttl,
            resource=resource,
        )
        self.refresh[refresh] = RefreshToken(token=refresh, client_id=client.client_id, scopes=scopes)
        return OAuthToken(
            access_token=access, token_type="Bearer", expires_in=ttl, refresh_token=refresh, scope=" ".join(scopes)
        )


def options(port: int) -> dict[str, Any]:
    address = f"http://127.0.0.1:{port}"
    return {
        "auth_server_provider": Logins(),
        "auth": AuthSettings(
            issuer_url=address,
            resource_server_url=f"{address}/mcp",
            validate_token_resource=False,
            required_scopes=["read"],
            client_registration_options=ClientRegistrationOptions(
                enabled=not os.environ.get("NO_SIGN_UP"),
                valid_scopes=["read", "write"],
                default_scopes=["read", "write"],
            ),
            revocation_options=RevocationOptions(enabled=True),
        ),
    }
