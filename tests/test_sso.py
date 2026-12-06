import base64
import hashlib
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import yaml
from cloudcoil.apimachinery import ObjectMeta
from cloudcoil.errors import ResourceNotFound
from cloudcoil.models.kubernetes.apps.v1 import Deployment, DeploymentSpec
from cloudcoil.models.kubernetes.core.v1 import PodTemplateSpec, Secret

from opendefence_integration_matrix import sso
from opendefence_integration_matrix.kanidm import Kanidm

MAS_URL = "https://matrix.test/integrations/matrix/auth/"
REDIRECT = f"{MAS_URL}upstream/callback/0000000000PENDEFENCEKAN1DM"
GROUPS = ["role-matrix-admin", "role-matrix-user", "role-superadmin"]
REGISTERED = {
    "oauth2_rs_origin_landing": [MAS_URL],
    "oauth2_rs_origin": [REDIRECT],
    "oauth2_rs_scope_map": [f'{group}@matrix.test: {{"openid"}}' for group in GROUPS],
}


def kanidm(client: dict[str, list[str]] | None) -> AsyncMock:
    mock = AsyncMock(spec=Kanidm)
    mock.oauth2_client.return_value = client
    mock.oauth2_secret.return_value = "s3cret"
    return mock


def writes(mock: AsyncMock) -> list[str]:
    return [call[0] for call in mock.mock_calls if call[0] not in ("oauth2_client", "oauth2_secret")]


async def test_missing_client_is_created_with_its_redirect_and_groups() -> None:
    mock = kanidm(None)
    assert await sso.register(mock, MAS_URL) == "s3cret"  # pragma: allowlist secret
    mock.create_oauth2_client.assert_awaited_once_with("matrix", "Matrix", MAS_URL)
    mock.add_oauth2_redirect.assert_awaited_once_with("matrix", REDIRECT)
    assert [call.args for call in mock.set_oauth2_scope_map.await_args_list] == [
        ("matrix", group, ["openid"]) for group in GROUPS
    ]


async def test_registered_client_is_left_alone() -> None:
    mock = kanidm(REGISTERED)
    assert await sso.register(mock, MAS_URL) == "s3cret"  # pragma: allowlist secret
    assert writes(mock) == []


async def test_client_of_another_address_is_moved() -> None:
    mock = kanidm(REGISTERED)
    await sso.register(mock, "https://other.test/auth/")
    assert writes(mock) == ["set_oauth2_landing", "add_oauth2_redirect"]
    mock.set_oauth2_landing.assert_awaited_once_with("matrix", "https://other.test/auth/")


async def test_group_kanidm_does_not_have_yet_is_skipped() -> None:
    mock = kanidm({**REGISTERED, "oauth2_rs_scope_map": REGISTERED["oauth2_rs_scope_map"][:2]})
    request = httpx.Request("POST", "http://kanidm.test")
    mock.set_oauth2_scope_map.side_effect = httpx.HTTPStatusError(
        "missing", request=request, response=httpx.Response(404, request=request)
    )
    assert await sso.register(mock, MAS_URL) == "s3cret"  # pragma: allowlist secret
    mock.set_oauth2_scope_map.assert_awaited_once_with("matrix", "role-superadmin", ["openid"])


def test_mas_reaches_kanidm_in_the_cluster_and_the_browser_at_its_origin() -> None:
    [provider] = yaml.safe_load(sso.mas_config("https://matrix.test:8443", "s3cret"))["upstream_oauth2"]["providers"]
    assert provider == {
        "id": "0000000000PENDEFENCEKAN1DM",
        "human_name": "Kanidm",
        "issuer": "https://matrix.test:8443/oauth2/openid/matrix",
        "discovery_mode": "disabled",
        "authorization_endpoint": "https://matrix.test:8443/ui/oauth2",
        "token_endpoint": "http://kanidm.kanidm.svc/oauth2/token",
        "jwks_uri": "http://kanidm.kanidm.svc/oauth2/openid/matrix/public_key.jwk",
        "client_id": "matrix",
        "client_secret": "s3cret",  # pragma: allowlist secret
        "token_endpoint_auth_method": "client_secret_basic",
        "id_token_signed_response_alg": "ES256",
        "pkce_method": "always",
        "scope": "openid",
        "registration_token_required": True,
        "claims_imports": {
            "localpart": {"action": "ignore"},
            "displayname": {"action": "ignore"},
            "email": {"action": "ignore"},
        },
    }


CONFIG = "upstream_oauth2: {}\n"
DATA = {"mas-config.yaml": base64.b64encode(CONFIG.encode()).decode()}
DIGEST = hashlib.sha256(CONFIG.encode()).hexdigest()


def deployment(annotations: dict[str, str] | None) -> Deployment:
    return Deployment(
        metadata=ObjectMeta(name=sso.MAS_DEPLOYMENT, namespace="matrix"),
        spec=DeploymentSpec.model_construct(template=PodTemplateSpec(metadata=ObjectMeta(annotations=annotations))),
    )


@pytest.fixture
def cluster(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Record the Secret and Deployment calls. By default neither is in the cluster."""
    recorded = Mock()
    for name in ("get_secret", "get_deployment"):
        setattr(recorded, name, AsyncMock(side_effect=ResourceNotFound(name)))
    for name in ("create", "update", "patch"):
        setattr(recorded, name, AsyncMock())

    async def create(self: Secret, **_: Any) -> None:
        await recorded.create(self)

    async def update(self: Secret, **_: Any) -> None:
        await recorded.update(self)

    async def patch(self: Deployment, operations: list[dict[str, Any]], **_: Any) -> None:
        await recorded.patch(operations)

    monkeypatch.setattr(Secret, "async_get", recorded.get_secret)
    monkeypatch.setattr(Secret, "async_create", create)
    monkeypatch.setattr(Secret, "async_update", update)
    monkeypatch.setattr(Deployment, "async_get", recorded.get_deployment)
    monkeypatch.setattr(Deployment, "async_patch", patch)
    return recorded


async def test_first_deploy_writes_the_secret_before_mas_exists(cluster: Mock) -> None:
    await sso.publish(CONFIG)
    created: Secret = cluster.create.await_args.args[0]
    assert (created.name, created.namespace, created.data) == ("matrix-kanidm-mas", "matrix", DATA)
    cluster.patch.assert_not_awaited()


async def test_changed_configuration_updates_the_secret_and_restarts_mas(cluster: Mock) -> None:
    cluster.get_secret.side_effect = None
    cluster.get_secret.return_value = Secret(metadata=ObjectMeta(name="matrix-kanidm-mas"), data={"old": "b2xk"})
    cluster.get_deployment.side_effect = None
    cluster.get_deployment.return_value = deployment({"kept": "1", sso.CONFIG_ANNOTATION: "old"})
    await sso.publish(CONFIG)
    assert cluster.update.await_args.args[0].data == DATA
    cluster.patch.assert_awaited_once_with(
        [
            {
                "op": "add",
                "path": "/spec/template/metadata/annotations",
                "value": {"kept": "1", sso.CONFIG_ANNOTATION: DIGEST},
            }
        ]
    )


async def test_mas_without_the_annotation_is_restarted(cluster: Mock) -> None:
    cluster.get_secret.side_effect = None
    cluster.get_secret.return_value = Secret(metadata=ObjectMeta(name="matrix-kanidm-mas"), data=DATA)
    cluster.get_deployment.side_effect = None
    cluster.get_deployment.return_value = deployment(None)
    await sso.publish(CONFIG)
    cluster.update.assert_not_awaited()
    assert cluster.patch.await_args.args[0][0]["value"] == {sso.CONFIG_ANNOTATION: DIGEST}


async def test_current_configuration_changes_nothing(cluster: Mock) -> None:
    cluster.get_secret.side_effect = None
    cluster.get_secret.return_value = Secret(metadata=ObjectMeta(name="matrix-kanidm-mas"), data=DATA)
    cluster.get_deployment.side_effect = None
    cluster.get_deployment.return_value = deployment({sso.CONFIG_ANNOTATION: DIGEST})
    await sso.publish(CONFIG)
    assert [call[0] for call in cluster.mock_calls] == ["get_secret", "get_deployment"]


async def test_admin_password_is_read_from_the_kanidm_namespace(cluster: Mock) -> None:
    cluster.get_secret.side_effect = None
    cluster.get_secret.return_value = Secret(data={"password": base64.b64encode(b"hunter2").decode()})
    assert await sso.admin_password() == "hunter2"  # pragma: allowlist secret
    cluster.get_secret.assert_awaited_once_with("kanidm-idm-admin", "kanidm")
