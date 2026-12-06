from contextlib import asynccontextmanager
from typing import Any, Self, override
from unittest.mock import AsyncMock

import httpx
import pytest

from opendefence_integration_matrix import app, rooms, sso, users


async def test_leader_writes_the_sign_in_secret_before_it_needs_mas(monkeypatch: pytest.MonkeyPatch) -> None:
    """MAS does not start before the Secret is there, so nothing may wait for MAS first."""
    order: list[str] = []

    class Client:
        def __init__(self, *_: Any) -> None:
            pass

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

    class Synapse(Client):
        @override
        async def __aenter__(self) -> Self:
            order.append("sign the bot in")
            if order.count("sign the bot in") == 1:
                raise httpx.ConnectError("MAS is not deployed yet")
            return self

    async def ensure(*_: Any) -> None:
        order.append("write the secret")

    async def ensure_rooms(_: Any) -> dict[str, str]:
        order.append("make the rooms")
        return {"space": "!space"}

    for name in ("KANIDM_ORIGIN", "MAS_PUBLIC_URL", "MAS_ADMIN_CLIENT_ID", "MAS_ADMIN_CLIENT_SECRET"):
        monkeypatch.setenv(name, "value")
    monkeypatch.setattr(app, "RETRY_INTERVAL", 0)
    monkeypatch.setattr(app, "Kanidm", Client)
    monkeypatch.setattr(app, "MasAdmin", Client)
    monkeypatch.setattr(app, "SynapseAdmin", Synapse)
    monkeypatch.setattr(sso, "admin_password", AsyncMock(return_value="password"))
    monkeypatch.setattr(sso, "ensure", ensure)
    monkeypatch.setattr(sso, "keep", AsyncMock())
    monkeypatch.setattr(rooms, "ensure_rooms", ensure_rooms)
    monkeypatch.setattr(users, "room_ids", {})

    async with asynccontextmanager(app.matrix)():
        assert users.room_ids == {"space": "!space"}
    assert order == ["write the secret", "sign the bot in", "sign the bot in", "make the rooms"]
