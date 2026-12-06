"""Sign-in through Kanidm: the OAuth2 client in Kanidm, and the provider in MAS's configuration"""

import asyncio
import base64
import hashlib
import logging

import httpx
import yaml
from cloudcoil.apimachinery import ObjectMeta
from cloudcoil.errors import ResourceNotFound
from cloudcoil.models.kubernetes.apps.v1 import Deployment
from cloudcoil.models.kubernetes.core.v1 import Secret

from .kanidm import Kanidm
from .mas_admin import UPSTREAM_PROVIDER_ID
from .users import MATRIX_ROLES, NAMESPACE

LOGGER = logging.getLogger(__name__)

# In the cluster, over the mesh: the public name need not resolve from a pod, nor its certificate be trusted
KANIDM_URL = "http://kanidm.kanidm.svc"
KANIDM_NAMESPACE = "kanidm"
ADMIN_SECRET = "kanidm-idm-admin"  # nosec B105  # pragma: allowlist secret
CLIENT = "matrix"
# integration-kanidm mirrors each core Role as the group role-<name>
GROUPS = sorted(f"role-{role}" for role in MATRIX_ROLES)

CONFIG_SECRET = "matrix-kanidm-mas"  # nosec B105  # pragma: allowlist secret
CONFIG_KEY = "mas-config.yaml"
MAS_DEPLOYMENT = "matrix-matrix-authentication-service"
# MAS reads its configuration at start only: a new value of this annotation restarts it
CONFIG_ANNOTATION = "matrix.opendefence.fi/sso-config"
KEEP_INTERVAL = 60.0


async def admin_password() -> str:
    """Return Kanidm's idm_admin password, which integration-kanidm keeps in its namespace."""
    # TEMPORARY: goes with kanidm.py
    secret = await Secret.async_get(ADMIN_SECRET, KANIDM_NAMESPACE)
    return base64.b64decode((secret.data or {})["password"]).decode()


async def register(kanidm: Kanidm, mas_url: str) -> str:
    """Make the OAuth2 client in Kanidm match, and return its secret."""
    # TEMPORARY: goes with kanidm.py
    redirect = f"{mas_url}upstream/callback/{UPSTREAM_PROVIDER_ID}"
    found = await kanidm.oauth2_client(CLIENT)
    client: dict[str, list[str]] = found or {}
    if found is None:
        await kanidm.create_oauth2_client(CLIENT, "Matrix", mas_url)
    elif client.get("oauth2_rs_origin_landing") != [mas_url]:
        await kanidm.set_oauth2_landing(CLIENT, mas_url)
    if redirect not in client.get("oauth2_rs_origin", []):
        await kanidm.add_oauth2_redirect(CLIENT, redirect)
    # Kanidm gives each map as <group>@<domain>: {<scopes>}
    mapped = client.get("oauth2_rs_scope_map", [])
    for group in GROUPS:
        if any(value.startswith(f"{group}@") for value in mapped):
            continue
        try:
            await kanidm.set_oauth2_scope_map(CLIENT, group, ["openid"])
        except httpx.HTTPStatusError as error:
            # keep() tries again: integration-kanidm makes the group once core has the role
            LOGGER.warning("Kanidm group %s cannot sign in to Matrix yet: %s", group, error)
    return await kanidm.oauth2_secret(CLIENT)


def mas_config(origin: str, client_secret: str) -> str:
    """Return the MAS configuration of Kanidm as the upstream provider, for Kanidm's public origin."""
    provider = {
        "id": UPSTREAM_PROVIDER_ID,
        "human_name": "Kanidm",
        "issuer": f"{origin}/oauth2/openid/{CLIENT}",
        # The browser goes to the public origin; MAS itself calls Kanidm in the cluster
        "discovery_mode": "disabled",
        "authorization_endpoint": f"{origin}/ui/oauth2",
        "token_endpoint": f"{KANIDM_URL}/oauth2/token",
        "jwks_uri": f"{KANIDM_URL}/oauth2/openid/{CLIENT}/public_key.jwk",
        "client_id": CLIENT,
        "client_secret": client_secret,
        "token_endpoint_auth_method": "client_secret_basic",
        "id_token_signed_response_alg": "ES256",
        "pkce_method": "always",
        "scope": "openid",
        # The operator makes each account and links it to its Kanidm person: nobody registers here, and there are
        # no tokens to register with
        "registration_token_required": True,
        "claims_imports": {name: {"action": "ignore"} for name in ("localpart", "displayname", "email")},
    }
    return yaml.safe_dump({"upstream_oauth2": {"providers": [provider]}}, sort_keys=False)


async def publish(config: str) -> None:
    """Keep the configuration in the Secret that MAS mounts, and restart MAS when it runs another one."""
    data = {CONFIG_KEY: base64.b64encode(config.encode()).decode()}
    try:
        secret = await Secret.async_get(CONFIG_SECRET, NAMESPACE)
    except ResourceNotFound:
        await Secret(metadata=ObjectMeta(name=CONFIG_SECRET, namespace=NAMESPACE), data=data).async_create()
        LOGGER.info("Created Secret %s", CONFIG_SECRET)
    else:
        if secret.data != data:
            secret.data = data
            await secret.async_update()
            LOGGER.info("Updated Secret %s", CONFIG_SECRET)
    try:
        deployment = await Deployment.async_get(MAS_DEPLOYMENT, NAMESPACE)
    except ResourceNotFound:
        # The first deploy: MAS starts once this Secret is there
        return
    digest = hashlib.sha256(config.encode()).hexdigest()
    template = deployment.spec.template.metadata if deployment.spec else None
    annotations = (template.annotations if template else None) or {}
    if annotations.get(CONFIG_ANNOTATION) == digest:
        return
    await deployment.async_patch(
        [
            {
                "op": "add",
                "path": "/spec/template/metadata/annotations",
                "value": {**annotations, CONFIG_ANNOTATION: digest},
            }
        ]
    )
    LOGGER.info("Restarted MAS with the current sign-in configuration")


async def ensure(kanidm: Kanidm, origin: str, mas_url: str) -> None:
    await publish(mas_config(origin, await register(kanidm, mas_url)))


async def keep(kanidm: Kanidm, origin: str, mas_url: str) -> None:
    """Run ensure() again and again: a rebuilt Kanidm has a new client secret, and a group may come late."""
    while True:
        await asyncio.sleep(KEEP_INTERVAL)
        try:
            await ensure(kanidm, origin, mas_url)
        except Exception:
            LOGGER.exception("Could not keep sign-in through Kanidm set up")
