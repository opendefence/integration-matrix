"""Kanidm REST API client, signed in as idm_admin

TEMPORARY: the operator registers its own OAuth2 client. This module goes once integration-kanidm
registers clients itself and hands this package the client secret.
"""

import logging
from typing import Any, Self

import httpx

LOGGER = logging.getLogger(__name__)

# shortcut: idm_admin, as integration-kanidm's own operator signs in
ADMIN = "idm_admin"


class Kanidm:
    """Async client for Kanidm's REST API. Use as an async context manager.

    It signs in with a privileged session, keeps the token, and signs in again once when Kanidm refuses it.
    """

    def __init__(self, url: str, password: str) -> None:
        self._password = password
        self._token: str | None = None
        self._client = httpx.AsyncClient(base_url=url, timeout=30.0)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()

    async def _auth_step(self, step: dict[str, Any], session: dict[str, str]) -> httpx.Response:
        resp = await self._client.post("/v1/auth", json={"step": step}, headers=session)
        resp.raise_for_status()
        return resp

    async def _sign_in(self) -> str:
        """Return a new token for ADMIN, with write access."""
        resp = await self._auth_step({"init2": {"username": ADMIN, "issue": "token", "privileged": True}}, {})
        session = {"x-kanidm-auth-session-id": resp.headers["x-kanidm-auth-session-id"]}
        await self._auth_step({"begin": "password"}, session)
        resp = await self._auth_step({"cred": {"password": self._password}}, session)
        LOGGER.info("Signed in to Kanidm as %s", ADMIN)
        return str(resp.json()["state"]["success"])

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Send a request as ADMIN and raise on an error status."""
        for attempt in range(2):
            if self._token is None or attempt:
                self._token = await self._sign_in()
            resp = await self._client.request(
                method, path, headers={"authorization": f"Bearer {self._token}"}, **kwargs
            )
            # Tokens expire after a day, and a privileged session turns read-only after 10 minutes
            if resp.status_code not in (401, 403):
                break
        resp.raise_for_status()
        return resp

    async def oauth2_client(self, name: str) -> dict[str, list[str]] | None:
        """Return the OAuth2 client's attributes, or None if there is no such client."""
        entry = (await self.request("GET", f"/v1/oauth2/{name}")).json()
        return dict(entry["attrs"]) if entry else None

    async def create_oauth2_client(self, name: str, displayname: str, landing: str) -> None:
        """Create a confidential client. Kanidm makes its secret."""
        attrs = {
            "name": [name],
            "displayname": [displayname],
            "oauth2_rs_origin_landing": [landing],
            "oauth2_strict_redirect_uri": ["true"],
        }
        await self.request("POST", "/v1/oauth2/_basic", json={"attrs": attrs})
        LOGGER.info("Created Kanidm OAuth2 client %s", name)

    async def set_oauth2_landing(self, name: str, landing: str) -> None:
        await self.request("PATCH", f"/v1/oauth2/{name}", json={"attrs": {"oauth2_rs_origin_landing": [landing]}})

    async def add_oauth2_redirect(self, name: str, url: str) -> None:
        await self.request("POST", f"/v1/oauth2/{name}/_attr/oauth2_rs_origin", json=[url])
        LOGGER.info("Kanidm OAuth2 client %s may redirect to %s", name, url)

    async def set_oauth2_scope_map(self, name: str, group: str, scopes: list[str]) -> None:
        """Let the group's members sign in to the client with these scopes."""
        await self.request("POST", f"/v1/oauth2/{name}/_scopemap/{group}", json=scopes)
        LOGGER.info("Kanidm group %s may sign in to OAuth2 client %s", group, name)

    async def oauth2_secret(self, name: str) -> str:
        return str((await self.request("GET", f"/v1/oauth2/{name}/_basic_secret")).json())
