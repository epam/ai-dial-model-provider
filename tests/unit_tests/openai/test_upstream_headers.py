import json

import pytest
from aidial_sdk.exceptions import HTTPException as DialException

from aidial_model_provider.openai.dial_api.request import get_upstream_endpoint
from aidial_model_provider.openai.utils.upstream_headers import (
    Endpoint,
    get_upstream_extra_headers,
)


def test_get_upstream_extra_headers_valid_json():
    request_headers = {
        "X-UPSTREAM-EXTRA-DATA": '{"headers_to_proxy": ["x-user-id", "x-session-id"]}',
        "x-user-id": "user-1",
        "x-session-id": "session-1",
        "x-other": "not-forwarded",
    }

    result = get_upstream_extra_headers(request_headers)

    assert result == {
        "x-user-id": "user-1",
        "x-session-id": "session-1",
    }


def test_get_upstream_extra_headers_invalid_json():
    request_headers = {
        "X-UPSTREAM-EXTRA-DATA": "{invalid-json",
        "x-user-id": "user-1",
    }

    with pytest.raises(DialException) as exc:
        get_upstream_extra_headers(request_headers)

    assert exc.value.status_code == 502


def _aws_headers(**extra_data: str) -> dict[str, str]:
    return {
        "X-UPSTREAM-EXTRA-DATA": json.dumps({"vendor": "aws", **extra_data})
    }


@pytest.mark.parametrize(
    "extra_data, env, endpoint, expected",
    [
        (
            {},
            {"AWS_DEFAULT_REGION": "us-east-1"},
            "chat/completions",
            "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/chat/completions",
        ),
        (
            {},
            {
                "AWS_DEFAULT_REGION": "us-east-1",
                "AWS_DEFAULT_ENDPOINT": "bedrock-mantle",
            },
            "responses",
            "https://bedrock-mantle.us-east-1.api.aws/v1/responses",
        ),
        (
            {"region": "eu-west-1", "endpoint": "bedrock-mantle"},
            {
                "AWS_DEFAULT_REGION": "us-east-1",
                "AWS_DEFAULT_ENDPOINT": "bedrock-runtime",
            },
            "chat/completions",
            "https://bedrock-mantle.eu-west-1.api.aws/v1/chat/completions",
        ),
    ],
)
def test_get_upstream_endpoint_aws(
    monkeypatch: pytest.MonkeyPatch,
    extra_data: dict[str, str],
    env: dict[str, str],
    endpoint: Endpoint,
    expected: str,
):
    monkeypatch.delenv("AWS_DEFAULT_ENDPOINT", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    assert (
        get_upstream_endpoint(_aws_headers(**extra_data), endpoint) == expected
    )


def test_get_upstream_endpoint_explicit_header_wins(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    headers = {
        **_aws_headers(),
        "X-UPSTREAM-ENDPOINT": "https://bedrock-runtime.eu-west-1.amazonaws.com/openai/v1/chat/completions",
    }

    assert (
        get_upstream_endpoint(headers, "chat/completions")
        == headers["X-UPSTREAM-ENDPOINT"]
    )


def test_get_upstream_endpoint_aws_without_region(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)

    with pytest.raises(DialException) as exc:
        get_upstream_endpoint(_aws_headers(), "chat/completions")

    assert exc.value.status_code == 500
    assert "AWS region is not configured" in exc.value.message


def test_get_upstream_endpoint_aws_invalid_env_endpoint(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_DEFAULT_ENDPOINT", "foobar")

    with pytest.raises(DialException) as exc:
        get_upstream_endpoint(_aws_headers(), "chat/completions")

    assert exc.value.status_code == 500
    assert "AWS_DEFAULT_ENDPOINT" in exc.value.message


def test_get_upstream_endpoint_aws_invalid_extra_data_endpoint():
    with pytest.raises(DialException) as exc:
        get_upstream_endpoint(
            _aws_headers(endpoint="foobar"), "chat/completions"
        )

    assert exc.value.status_code == 502


def test_get_upstream_endpoint_missing_without_aws_vendor():
    with pytest.raises(DialException) as exc:
        get_upstream_endpoint({}, "chat/completions")

    assert (
        exc.value.message
        == "X-UPSTREAM-ENDPOINT header is missing in the request and the "
        "upstream endpoint can't be built from the upstream extra_data."
    )


def test_get_upstream_endpoint_skips_aws_for_non_openai_api(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")

    with pytest.raises(DialException) as exc:
        get_upstream_endpoint(_aws_headers(), None)

    assert exc.value.status_code == 500
