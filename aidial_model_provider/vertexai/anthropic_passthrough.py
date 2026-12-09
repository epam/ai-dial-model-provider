from fastapi import Request

from aidial_model_provider.utils.log_config import logger as log
from aidial_model_provider.vertexai.upstream_config import (
    AnthropicClient,
    parse_upstream_config,
)
from aidial_model_provider.vertexai.utils.gcp_labels import (
    GCP_LABELS,
    resolve_labels,
    to_labels_header,
)

_API_KEY_HEADER_NAME = "Api-Key"


async def _get_model(request: Request) -> str | None:
    try:
        body = await request.json()
        model = body["model"]
    except Exception as exc:
        log.warning(
            f"Skipping the model GCP label; failed to read the model "
            f"of the request: {type(exc).__name__}: {exc}"
        )
        return None

    return model if isinstance(model, str) else None


async def get_anthropic_client(request: Request) -> AnthropicClient:
    upstream_config = parse_upstream_config(request)
    client = await upstream_config.get_anthropic_client()
    if not (GCP_LABELS and upstream_config.supports_labels()):
        return client

    labels = await resolve_labels(
        request.headers.get(_API_KEY_HEADER_NAME), await _get_model(request)
    )

    if headers := to_labels_header(labels):
        client = client.with_options(default_headers=headers)
    return client
