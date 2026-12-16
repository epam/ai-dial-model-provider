import os
from collections.abc import Mapping
from enum import StrEnum
from http import HTTPStatus
from typing import Literal, assert_never, get_args

from aidial_sdk.exceptions import HTTPException, InternalServerError
from pydantic import BaseModel, ValidationError

_UPSTREAM_EXTRA_DATA_HEADER = "X-UPSTREAM-EXTRA-DATA"


class UpstreamVendor(StrEnum):
    ALIBABA_CLOUD = "alibaba-cloud"
    AWS = "aws"


AWSEndpoint = Literal["bedrock-runtime", "bedrock-mantle"]

# The OpenAI API endpoints, relative to the API base URL
Endpoint = Literal["chat/completions", "responses", "decisions", "embeddings"]


class UpstreamExtraData(BaseModel):
    """
    The upstream `extra_data` field of the DIAL Core config, delivered to
    the adapter in the `X-UPSTREAM-EXTRA-DATA` header.
    """

    headers_to_proxy: list[str] = []

    vendor: UpstreamVendor | None = None

    # Used to build the upstream endpoint of the `aws` vendor,
    # when the endpoint isn't configured explicitly.
    region: str | None = None
    endpoint: AWSEndpoint | None = None

    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_session_token: str | None = None
    aws_assume_role_arn: str | None = None

    def _get_aws_region(self) -> str:
        if region := self.region or os.getenv("AWS_DEFAULT_REGION"):
            return region
        raise InternalServerError(
            "AWS region is not configured: set 'region' in the upstream "
            "extra_data or AWS_DEFAULT_REGION env variable."
        )

    def _get_aws_endpoint(self) -> AWSEndpoint:
        if self.endpoint is not None:
            return self.endpoint

        endpoint = os.getenv("AWS_DEFAULT_ENDPOINT", "bedrock-runtime")
        allowed = get_args(AWSEndpoint)
        if endpoint not in allowed:
            raise InternalServerError(
                f"AWS_DEFAULT_ENDPOINT env variable must be one of: {allowed}"
            )
        return endpoint  # type: ignore[return-value]

    def get_aws_upstream_base_url(self) -> str | None:
        """
        The OpenAI API base URL of the upstreams configured
        with the `aws` vendor.
        """
        if self.vendor != UpstreamVendor.AWS:
            return None

        region = self._get_aws_region()
        match endpoint := self._get_aws_endpoint():
            case "bedrock-runtime":
                return (
                    f"https://bedrock-runtime.{region}.amazonaws.com/openai/v1"
                )
            case "bedrock-mantle":
                return f"https://bedrock-mantle.{region}.api.aws/v1"
            case _:
                assert_never(endpoint)


def get_upstream_extra_data(
    request_headers: Mapping[str, str],
) -> UpstreamExtraData:
    extra_data_header = request_headers.get(_UPSTREAM_EXTRA_DATA_HEADER, "{}")

    try:
        return UpstreamExtraData.model_validate_json(extra_data_header)
    except ValidationError as e:
        # `include_url=False` omits the link to the Pydantic docs
        error = e.errors(include_url=False)[0]
        path = ".".join(map(str, error["loc"]))
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            type="internal_server_error",
            message=f"Invalid {_UPSTREAM_EXTRA_DATA_HEADER} header: "
            + (f"'{path}' - " if path else "")
            + error["msg"],
        ) from e


def get_upstream_extra_headers(
    request_headers: Mapping[str, str],
) -> dict[str, str]:
    extra_data = get_upstream_extra_data(request_headers)

    result: dict[str, str] = {}
    for header_name in extra_data.headers_to_proxy:
        header_value = request_headers.get(header_name)
        if header_value is not None:
            result[header_name] = header_value

    return result


def get_aws_upstream_endpoint(
    request_headers: Mapping[str, str], endpoint: Endpoint
) -> str | None:
    """
    Builds the upstream endpoint of the given OpenAI API endpoint
    for the upstreams configured with the `aws` vendor.
    """
    extra_data = get_upstream_extra_data(request_headers)
    if (base_url := extra_data.get_aws_upstream_base_url()) is None:
        return None
    return f"{base_url}/{endpoint}"
