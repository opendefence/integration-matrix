"""The operator: the UserBinding controller, and the Kanidm, MAS and Synapse clients of the elected leader"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack

import httpx
from cloudcoil.application import Application, RBACRule
from cloudcoil.controller import HealthServer
from cloudcoil.models.kubernetes.apps.v1 import Deployment
from cloudcoil.models.kubernetes.core.v1 import Secret
from lib_opendefence_core.models.v1alpha1 import UserBinding

from . import rooms, sso, users
from .kanidm import Kanidm
from .mas_admin import MasAdmin
from .synapse_admin import SynapseAdmin

LOGGER = logging.getLogger(__name__)

NAME = "matrix-operator"
HEALTH_PORT = 8080
RETRY_INTERVAL = 5.0

app = Application(
    NAME,
    users.bindings,
    namespace=users.NAMESPACE,
    leader_election=True,
    health=HealthServer(host="0.0.0.0", port=HEALTH_PORT),  # nosec B104
    rules=(
        RBACRule(UserBinding, verbs=("create", "delete")),
        # TEMPORARY: goes with kanidm.py
        RBACRule(
            Secret,
            verbs=("get",),
            plural="secrets",
            scope="Namespaced",
            namespace=sso.KANIDM_NAMESPACE,
            resource_names=(sso.ADMIN_SECRET,),
        ),
        RBACRule(Secret, verbs=("create",), plural="secrets", scope="Namespaced"),
        RBACRule(
            Secret, verbs=("get", "update"), plural="secrets", scope="Namespaced", resource_names=(sso.CONFIG_SECRET,)
        ),
        RBACRule(
            Deployment,
            verbs=("get", "patch"),
            plural="deployments",
            scope="Namespaced",
            resource_names=(sso.MAS_DEPLOYMENT,),
        ),
    ),
)


async def when_up[T](call: Callable[[], Awaitable[T]]) -> T:
    """Return what the call returns, trying until MAS and Synapse answer: the package deploys them after the operator."""
    while True:
        try:
            return await call()
        except httpx.HTTPError as error:
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500:
                raise
            LOGGER.info("Waiting for MAS and Synapse: %s", error)
            await asyncio.sleep(RETRY_INTERVAL)


@app.lifespan(scope="leader")
async def matrix() -> AsyncIterator[None]:
    origin, mas_url = os.environ["KANIDM_ORIGIN"], os.environ["MAS_PUBLIC_URL"]
    async with AsyncExitStack() as stack:
        kanidm = await stack.enter_async_context(Kanidm(sso.KANIDM_URL, await sso.admin_password()))
        # First, and without MAS: MAS does not start before the Secret this writes
        await sso.ensure(kanidm, origin, mas_url)
        stack.callback(asyncio.create_task(sso.keep(kanidm, origin, mas_url)).cancel)
        mas = await stack.enter_async_context(
            MasAdmin(
                "http://matrix-matrix-authentication-service:8080",
                os.environ["MAS_ADMIN_CLIENT_ID"],
                os.environ["MAS_ADMIN_CLIENT_SECRET"],
            )
        )
        # Entering signs the bot in, which needs MAS and Synapse
        synapse = SynapseAdmin("http://matrix-synapse:8008", mas)
        await when_up(lambda: stack.enter_async_context(synapse))
        users.mas = mas
        users.synapse = synapse
        users.room_ids = await when_up(lambda: rooms.ensure_rooms(synapse))
        yield


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # httpx logs one line for each request, the lease renewals included
    logging.getLogger("httpx").setLevel(logging.WARNING)
    app.main()
