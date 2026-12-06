import json

import httpx

from opendefence_integration_matrix.kanidm import Kanidm

SESSION = "session-1"


def _kanidm(answers: list[int | httpx.Response]) -> tuple[Kanidm, list[httpx.Request]]:
    """A client whose /v1/auth signs in with tokens token-1, token-2, ... and whose API gives each answer in turn."""
    requests: list[httpx.Request] = []
    tokens = iter(range(1, 100))
    remaining = iter(answers)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path != "/v1/auth":
            answer = next(remaining)
            return answer if isinstance(answer, httpx.Response) else httpx.Response(answer)
        step = json.loads(request.content)["step"]
        if "init2" in step:
            return httpx.Response(200, headers={"x-kanidm-auth-session-id": SESSION}, json={"state": {"choose": []}})
        if "begin" in step:
            return httpx.Response(200, json={"state": {"continue": ["password"]}})
        return httpx.Response(200, json={"state": {"success": f"token-{next(tokens)}"}})

    kanidm = Kanidm("http://kanidm.test", "secret")
    kanidm._client = httpx.AsyncClient(base_url="http://kanidm.test", transport=httpx.MockTransport(handler))
    return kanidm, requests


def _api(requests: list[httpx.Request]) -> list[tuple[str, str, object]]:
    return [
        (request.method, request.url.path, json.loads(request.content) if request.content else None)
        for request in requests
        if request.url.path != "/v1/auth"
    ]


async def test_signs_in_as_privileged_idm_admin() -> None:
    kanidm, requests = _kanidm([200])
    await kanidm.request("GET", "/v1/self")
    steps = [json.loads(request.content)["step"] for request in requests[:3]]
    assert steps == [
        {"init2": {"username": "idm_admin", "issue": "token", "privileged": True}},
        {"begin": "password"},
        {"cred": {"password": "secret"}},  # pragma: allowlist secret
    ]
    assert requests[1].headers["x-kanidm-auth-session-id"] == SESSION
    assert requests[3].headers["authorization"] == "Bearer token-1"


async def test_token_is_kept_and_renewed_once_when_refused() -> None:
    kanidm, requests = _kanidm([200, 403, 200])
    await kanidm.request("GET", "/v1/self")
    await kanidm.request("GET", "/v1/self")
    assert [request.headers["authorization"] for request in requests if request.url.path == "/v1/self"] == [
        "Bearer token-1",
        "Bearer token-1",
        "Bearer token-2",
    ]


async def test_oauth2_client_is_its_attributes_or_none() -> None:
    entry = {"attrs": {"name": ["matrix"], "oauth2_rs_origin": ["https://a.test/callback"]}}
    kanidm, _ = _kanidm([httpx.Response(200, json=entry), httpx.Response(200, content=b"null")])
    assert await kanidm.oauth2_client("matrix") == entry["attrs"]
    assert await kanidm.oauth2_client("matrix") is None


async def test_oauth2_client_writes() -> None:
    kanidm, requests = _kanidm([200, 200, 200, 200, httpx.Response(200, json="s3cret")])
    await kanidm.create_oauth2_client("matrix", "Matrix", "https://a.test/auth/")
    await kanidm.set_oauth2_landing("matrix", "https://b.test/auth/")
    await kanidm.add_oauth2_redirect("matrix", "https://a.test/auth/callback")
    await kanidm.set_oauth2_scope_map("matrix", "role-matrix-user", ["openid"])
    assert await kanidm.oauth2_secret("matrix") == "s3cret"  # pragma: allowlist secret
    assert _api(requests) == [
        (
            "POST",
            "/v1/oauth2/_basic",
            {
                "attrs": {
                    "name": ["matrix"],
                    "displayname": ["Matrix"],
                    "oauth2_rs_origin_landing": ["https://a.test/auth/"],
                    "oauth2_strict_redirect_uri": ["true"],
                }
            },
        ),
        ("PATCH", "/v1/oauth2/matrix", {"attrs": {"oauth2_rs_origin_landing": ["https://b.test/auth/"]}}),
        ("POST", "/v1/oauth2/matrix/_attr/oauth2_rs_origin", ["https://a.test/auth/callback"]),
        ("POST", "/v1/oauth2/matrix/_scopemap/role-matrix-user", ["openid"]),
        ("GET", "/v1/oauth2/matrix/_basic_secret", None),
    ]
