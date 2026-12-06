from datetime import UTC, datetime
from typing import cast
from unittest.mock import AsyncMock, Mock, call

import pytest
from cloudcoil.apimachinery import ObjectMeta
from cloudcoil.controller import Request
from lib_opendefence_core.models.v1alpha1 import (
    API_VERSION,
    ObjectRef,
    ResolvedRef,
    User,
    UserBinding,
    UserBindingSpec,
    UserSpec,
    UserStatus,
)

from opendefence_integration_matrix import users
from opendefence_integration_matrix.mas_admin import MasAdmin
from opendefence_integration_matrix.synapse_admin import SynapseAdmin

NOW = datetime(2026, 1, 1, tzinfo=UTC)
BINDING = UserBinding(
    api_version=API_VERSION,
    kind="UserBinding",
    metadata=ObjectMeta(name="user-alpha", namespace="matrix"),
    spec=UserBindingSpec(user_ref=ObjectRef(name="user-alpha")),
)


def user(*, roles: tuple[str, ...] = ("matrix-user",), approved: bool = True, revoked: bool = False) -> User:
    return User(
        api_version=API_VERSION,
        kind="User",
        metadata=ObjectMeta(name="user-alpha", uid="uid-alpha"),
        spec=UserSpec(
            callsign="Lokki",
            approved_at=NOW if approved else None,
            revoked_at=NOW if revoked else None,
        ),
        status=UserStatus(effective_roles=[ResolvedRef(name=name, uid=name) for name in roles]),
    )


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Record the MAS, Synapse and UserBinding client calls in order."""
    recorded = Mock()
    recorded.mas = AsyncMock(spec=MasAdmin)
    recorded.bindings = AsyncMock()
    recorded.synapse = AsyncMock(spec=SynapseAdmin)
    recorded.synapse.joined_rooms.return_value = {"!general", "!other"}
    monkeypatch.setattr(users, "mas", recorded.mas)
    monkeypatch.setattr(users, "synapse", recorded.synapse)
    monkeypatch.setattr(users, "room_ids", {"space": "!space", "general": "!general", "admin": "!admin"})
    return recorded


def request_for(calls: Mock, found: User | None, binding: UserBinding | None) -> Request[UserBinding]:
    request = Mock(spec=Request)
    request.name = "user-alpha"
    request.namespace = "matrix"
    request.resource = binding
    request.cached.return_value.get.return_value = found
    request.client = AsyncMock(return_value=calls.bindings)
    calls.attach_mock(request.condition, "condition")
    return cast(Request[UserBinding], request)


def names(calls: Mock) -> list[str]:
    return [call[0] for call in calls.mock_calls]


async def test_wanted_user_without_a_binding_gets_one(calls: Mock) -> None:
    await users.reconcile(request_for(calls, user(), None))
    assert names(calls) == ["bindings.create"]
    created: UserBinding = calls.bindings.create.await_args.args[0]
    assert (created.name, created.namespace, created.spec.user_ref.name) == ("user-alpha", "matrix", "user-alpha")


@pytest.mark.parametrize("role", ["matrix-user", "matrix-admin", "superadmin"])
async def test_wanted_user_with_a_binding_is_provisioned(calls: Mock, role: str) -> None:
    await users.reconcile(request_for(calls, user(roles=(role,)), BINDING))
    calls.mas.ensure_user.assert_awaited_once_with("user-alpha")
    calls.mas.ensure_upstream_link.assert_awaited_once_with(calls.mas.ensure_user.return_value, "uid-alpha")
    calls.condition.assert_called_once_with("Synced", True, reason="Provisioned")


async def test_provisioned_user_is_named_and_joined_to_the_missing_rooms(calls: Mock) -> None:
    await users.reconcile(request_for(calls, user(), BINDING))
    calls.synapse.set_displayname.assert_awaited_once_with("user-alpha", "Lokki")
    calls.synapse.force_join.assert_awaited_once_with("!space", "user-alpha")
    calls.synapse.kick.assert_not_awaited()


@pytest.mark.parametrize("role", ["matrix-admin", "superadmin"])
async def test_admin_is_joined_to_the_admin_room(calls: Mock, role: str) -> None:
    await users.reconcile(request_for(calls, user(roles=(role,)), BINDING))
    assert {call.args[0] for call in calls.synapse.force_join.await_args_list} == {"!space", "!admin"}


@pytest.mark.parametrize(("role", "level"), [("matrix-user", 0), ("matrix-admin", 100), ("superadmin", 100)])
async def test_power_level_follows_the_role_outside_the_admin_room(calls: Mock, role: str, level: int) -> None:
    await users.reconcile(request_for(calls, user(roles=(role,)), BINDING))
    assert calls.synapse.set_power_level.await_args_list == [
        call("!space", "user-alpha", level),
        call("!general", "user-alpha", level),
    ]


async def test_former_admin_is_kicked_from_the_admin_room(calls: Mock) -> None:
    calls.synapse.joined_rooms.return_value = {"!space", "!general", "!admin", "!other"}
    await users.reconcile(request_for(calls, user(), BINDING))
    calls.synapse.kick.assert_awaited_once_with("!admin", "user-alpha")
    calls.synapse.force_join.assert_not_awaited()


async def test_failed_provision_is_reported_and_raised(calls: Mock) -> None:
    calls.mas.ensure_user.side_effect = RuntimeError("MAS is down")
    with pytest.raises(RuntimeError):
        await users.reconcile(request_for(calls, user(), BINDING))
    calls.condition.assert_called_once_with("Synced", False, reason="ProvisionFailed", message="MAS is down")


async def test_user_without_a_uid_is_not_provisioned(calls: Mock) -> None:
    found = user()
    found.metadata = ObjectMeta(name="user-alpha")
    with pytest.raises(ValueError, match="no UID"):
        await users.reconcile(request_for(calls, found, BINDING))
    calls.mas.ensure_user.assert_not_awaited()


@pytest.mark.parametrize("found", [user(roles=("tak-user",)), user(approved=False), user(revoked=True), None])
async def test_unwanted_user_is_deactivated_before_the_binding_goes(calls: Mock, found: User | None) -> None:
    await users.reconcile(request_for(calls, found, BINDING))
    assert names(calls) == ["mas.deactivate_user", "bindings.delete"]
    calls.mas.deactivate_user.assert_awaited_once_with("user-alpha")
    calls.bindings.delete.assert_awaited_once_with("user-alpha")


@pytest.mark.parametrize("found", [user(roles=()), None])
async def test_unwanted_user_without_a_binding_is_left_alone(calls: Mock, found: User | None) -> None:
    await users.reconcile(request_for(calls, found, None))
    assert names(calls) == []


def test_user_key() -> None:
    assert users.user_key(user()) == [users.ResourceKey("user-alpha", "matrix")]
