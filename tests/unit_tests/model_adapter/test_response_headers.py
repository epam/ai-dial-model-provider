"""Upstream headers that describe the upstream hop never reach the client.

The adapters relay the upstream's headers with error responses. A relayed
"Transfer-Encoding: chunked" next to the "Content-Length" the server computes
for the rebuilt body makes a message DIAL Core rejects, so it reads the error
as a 502 and never shows the client the real status.
"""

import httpx
import pytest
import respx

from aidial_model_provider.app import app

_UPSTREAM = "http://upstream/openai/deployments/gpt-4/chat/completions"


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as c:
        yield c


@pytest.mark.parametrize(
    "content_type, content",
    [
        ("application/json", b'{"error":{"message":"Deployment not found"}}'),
        ("text/plain", b"Deployment not found"),
    ],
    ids=["json", "text"],
)
@respx.mock
async def test_error_response_drops_upstream_hop_headers(
    client: httpx.AsyncClient, content_type: str, content: bytes
):
    respx.post(f"{_UPSTREAM}?api-version=2024-10-21").respond(
        status_code=404,
        # A stream, so that httpx adds no Content-Length: a chunked upstream
        stream=httpx.ByteStream(content),
        headers={
            "Content-Type": content_type,
            "Transfer-Encoding": "chunked",
            "Connection": "keep-alive",
            "Date": "Mon, 14 Dec 2026 00:00:00 GMT",
            "Server": "upstream",
            "apim-request-id": "req-123",
        },
    )

    response = await client.post(
        "/compat/openai/openai/deployments/gpt-4/chat/completions"
        "?api-version=2024-10-21",
        json={"messages": [{"role": "user", "content": "hi"}]},
        headers={"X-UPSTREAM-KEY": "key", "X-UPSTREAM-ENDPOINT": _UPSTREAM},
    )

    assert response.status_code == 404
    for header in ("transfer-encoding", "connection", "date", "server"):
        assert header not in response.headers
    assert response.headers["content-length"] == str(len(response.content))
    assert response.headers["apim-request-id"] == "req-123"
