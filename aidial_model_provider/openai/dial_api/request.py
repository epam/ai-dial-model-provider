from collections.abc import Iterable, Mapping
from typing import Annotated, TypeVar

from aidial_sdk.exceptions import (
    InternalServerError,
    InvalidRequestError,
)
from fastapi import Depends, Header, Request
from pydantic import BaseModel

from aidial_model_provider.openai.utils.upstream_headers import (
    Endpoint,
    get_aws_upstream_endpoint,
)
from aidial_model_provider.openai.utils.validation import RequestValue
from aidial_model_provider.utils.log_config import logger

_T = TypeVar("_T", bound=BaseModel)


def parse_configuration(cls: type[_T], data: RequestValue) -> _T | None:
    if (cf := data.get("custom_fields")) is None:
        return None

    if (conf := cf.get("configuration")) is None:
        return None

    return conf.to_model(cls)


def collect_message_text_content(message: RequestValue) -> str:
    text = ""
    if content := message.get("content"):
        content = content.to_str_or_list()
        if isinstance(content, str):
            text += content
        else:
            for item in content:
                if item.get("type") == "text":
                    text += item["text"].to_str()
    return text


def collect_system_messages(messages: Iterable[RequestValue]) -> str | None:
    ret = ""
    for message in messages:
        if message.get("role") in ("system", "developer"):
            ret += collect_message_text_content(message)
    return ret.strip() or None


def extract_max_prompt_tokens(request: RequestValue) -> int | None:
    if (max_prompt_tokens := request.pop_int("max_prompt_tokens")) is None:
        return None

    if max_prompt_tokens < 1:
        raise InvalidRequestError(
            f"'{max_prompt_tokens}' is less than the minimum of 1",
            param="max_prompt_tokens",
        )

    return max_prompt_tokens


def _resolve_deployment_id(
    request: Request,
    override_name: Annotated[
        str | None, Header(alias="X-DIAL-OVERRIDE-NAME")
    ] = None,
) -> str:
    # Resolving upstream deployment ID via a series of fallbacks.
    # The key principle - is not to trust whatever came in the request model field,
    # since it isn't something that could be controlled in the DIAL Core config.
    upstream_deployment_id = (
        override_name
        or request.path_params.get("deployment_id")
        or _get_dial_deployment_id(request.headers)
    )
    logger.debug(f"Upstream deployment ID: {upstream_deployment_id}")
    return upstream_deployment_id


# The deployment id path parameter of an Azure-style endpoint,
# with the override name applied.
DeploymentId = Annotated[str, Depends(_resolve_deployment_id)]


def _get_dial_deployment_id(request_headers: Mapping[str, str]) -> str:
    name = "X-DIAL-DEPLOYMENT-ID"
    if (deployment_id := request_headers.get(name)) is None:
        raise InternalServerError(f"{name} header is missing in the request.")

    logger.debug(f"DIAL deployment ID: {deployment_id}")
    return deployment_id


def get_upstream_endpoint(
    request_headers: Mapping[str, str], endpoint: Endpoint | None
) -> str:
    name = "X-UPSTREAM-ENDPOINT"
    upstream_endpoint = request_headers.get(name)
    if upstream_endpoint is None and endpoint is not None:
        upstream_endpoint = get_aws_upstream_endpoint(request_headers, endpoint)

    if upstream_endpoint is None:
        raise InternalServerError(
            f"{name} header is missing in the request and the upstream "
            "endpoint can't be built from the upstream extra_data."
        )

    logger.debug(f"upstream endpoint: {upstream_endpoint}")
    return upstream_endpoint
