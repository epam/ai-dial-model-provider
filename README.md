<h1 align="center">
  DIAL Model Provider
</h1>
<p align="center">
  <p align="center">
  <a href="https://dialx.ai/">
    <img src="https://dialx.ai/logo/dialx_logo.svg" alt="About DIALX">
  </a>
</p>
<h4 align="center">
  <a href="https://discord.gg/ukzj9U9tEe">
    <img src="https://img.shields.io/static/v1?label=DIALX%20Community%20on&message=Discord&color=blue&logo=Discord&style=flat-square" alt="Discord">
  </a>
</h4>

- [Overview](#overview)
  - [Served paths](#served-paths)
    - [Compatibility mode](#compatibility-mode)
  - [Configuration](#configuration)
    - [Keep-alive timeout](#keep-alive-timeout)
  - [Migration](#migration)
  - [Development](#development)
    - [Development Environment](#development-environment)
    - [Setup](#setup)
    - [IDE configuration](#ide-configuration)
    - [Make on Windows](#make-on-windows)
    - [Run](#run)
    - [Lint](#lint)
    - [Test](#test)
    - [Git hooks](#git-hooks)

---

# Overview

LLM Adapters unify the APIs of respective LLMs to align with the Unified Protocol of DIAL Core. Multi-modality allows supporting non-textual communications such as image-to-text, text-to-image, file transfers and more.

This project serves four DIAL adapters from **one image and one process**, each mounted under its own path prefix. The adapters themselves are unchanged: their sources are vendored here from the upstream repositories, so the models they support and the [AI DIAL API](https://dialx.ai/dial_api) they implement are exactly the ones documented there.

> [!WARNING]
> The component is still at the stage of the active development and testing.

## Served paths

| Path prefix | Adapter | Models |
| ----------- | ------- | ------ |
| `/compat/openai/…` | [ai-dial-adapter-openai](https://github.com/epam/ai-dial-adapter-openai) | Azure OpenAI, the OpenAI platform and any OpenAI-compatible upstream |
| `/compat/vertexai/…` | [ai-dial-adapter-vertexai](https://github.com/epam/ai-dial-adapter-vertexai) | Google Cloud Vertex AI |
| `/compat/bedrock/…` | [ai-dial-adapter-bedrock](https://github.com/epam/ai-dial-adapter-bedrock) | AWS Bedrock |
| `/compat/dial/…` | [ai-dial-adapter-dial](https://github.com/epam/ai-dial-adapter-dial) | another DIAL Core instance |
| `/health` | this process | liveness of the whole container |

### Compatibility mode

One process serves all four adapters, so the adapter is named by a segment of the base URL: `/compat/<adapter>/…`. The tail of each path is the adapter's own DIAL API surface, unchanged — only the prefix is new. A DIAL Core upstream endpoint that pointed at `http://adapter-bedrock:5000/openai/deployments/{id}/chat/completions` becomes `http://model-provider:5000/compat/bedrock/openai/deployments/{id}/chat/completions`.

The prefix names the **adapter**, not the cloud: OpenAI models hosted on AWS Bedrock are served by `/compat/openai`, and Claude arrives through both `/compat/vertexai` and `/compat/bedrock`.

## Configuration

Every adapter reads the same environment variables it reads upstream, in one shared process environment. **See the respective adapter's README for its variables, supported models and per-deployment settings** — the table above links to all four.

See [`.env.example`](.env.example) for the shape of a local configuration.

The process itself reads one more:

|Variable|Default|Description|
|---|---|---|
|DIAL_URL||**Required.** URL of the DIAL Core instance that calls the model provider, e.g. `http://core:8080`. The adapters use it to reach the DIAL file storage for attachments and to fetch the user info for session tags and GCP labels. The DIAL adapter also uses it to tell a local upstream from a remote one|
|TIMEOUT_KEEP_ALIVE|70|How long in seconds the server keeps an idle HTTP keep-alive connection open before closing it. Must be greater than the caller's pooled-connection timeout — see [Keep-alive timeout](#keep-alive-timeout)|

### Keep-alive timeout

`TIMEOUT_KEEP_ALIVE` is passed to uvicorn as [`--timeout-keep-alive`](https://www.uvicorn.org/settings/#timeouts). It sets how long, in seconds, the model provider keeps an idle HTTP keep-alive connection open before closing it.

The caller must give up on an idle connection *before* the model provider closes it. On the DIAL Core side the matching setting is `client.keepAliveTimeout` — the [Vert.x HTTP client option](https://vertx.io/docs/apidocs/io/vertx/core/http/HttpClientOptions.html) that controls how long Core keeps an idle connection in its pool. It is also expressed in seconds and defaults to **60**.

**Keep `TIMEOUT_KEEP_ALIVE` at DIAL Core's `client.keepAliveTimeout` plus 10 seconds:**

|DIAL Core `client.keepAliveTimeout`|`TIMEOUT_KEEP_ALIVE`|
|---|---|
|60 *(default)*|70 *(default)*|

The default of 70 already covers an unmodified DIAL Core, so change it only if you have changed `client.keepAliveTimeout`.

Note that uvicorn's own default of 5 seconds is **not** safe here. The model provider would close idle connections long before Core expires them; Core would eventually hand a request to a connection the model provider had already closed; and that request — written into a half-closed socket and never read — would fail with `Connection was closed`. The 10 second margin keeps Core the side that always closes first, which removes the race.

## Migration

Migrating a DIAL Core configuration is a find-and-replace over every endpoint that points at one of the four adapters: the adapter's origin becomes the model provider's, with the adapter's `/compat` prefix in front of the path.

```text
http://adapter-openai:5000/…    →  http://model-provider:5000/compat/openai/…
http://adapter-vertexai:5000/…  →  http://model-provider:5000/compat/vertexai/…
http://adapter-bedrock:5000/…   →  http://model-provider:5000/compat/bedrock/…
http://adapter-dial:5000/…      →  http://model-provider:5000/compat/dial/…
```

Nothing else changes: the path after the origin, the `upstreams` and the keys stay as they are.

<details>
<summary>Before migration</summary>

```json
{
  "models": {
    "gpt-4o": {
      "type": "chat",
      "endpoint": "http://adapter-openai:5000/openai/deployments/gpt-4o/chat/completions",
      "upstreams": [
        {
          "endpoint": "https://contoso.openai.azure.com/openai/deployments/gpt-4o/chat/completions",
          "key": "AZURE_OPENAI_KEY"
        }
      ]
    },
    "gemini-2.5-pro": {
      "type": "chat",
      "endpoint": "http://adapter-vertexai:5000/openai/deployments/gemini-2.5-pro/chat/completions"
    },
    "anthropic.claude-sonnet-4-5": {
      "type": "chat",
      "endpoint": "http://adapter-bedrock:5000/openai/deployments/anthropic.claude-sonnet-4-5-20250929-v1:0/chat/completions"
    }
  }
}
```

</details>

<details>
<summary>After migration</summary>

```json
{
  "models": {
    "gpt-4o": {
      "type": "chat",
      "endpoint": "http://model-provider:5000/compat/openai/openai/deployments/gpt-4o/chat/completions",
      "upstreams": [
        {
          "endpoint": "https://contoso.openai.azure.com/openai/deployments/gpt-4o/chat/completions",
          "key": "AZURE_OPENAI_KEY"
        }
      ]
    },
    "gemini-2.5-pro": {
      "type": "chat",
      "endpoint": "http://model-provider:5000/compat/vertexai/openai/deployments/gemini-2.5-pro/chat/completions"
    },
    "anthropic.claude-sonnet-4-5": {
      "type": "chat",
      "endpoint": "http://model-provider:5000/compat/bedrock/openai/deployments/anthropic.claude-sonnet-4-5-20250929-v1:0/chat/completions"
    }
  }
}
```

</details>

## Development

### Development Environment

This project requires [Python ≥3.11](https://www.python.org/downloads/) and [Poetry ≥2.1.1](https://python-poetry.org/) for dependency management.

### Setup

1. Install Poetry. See the official [installation guide](https://python-poetry.org/docs/#installation).

2. *(Optional)* Specify a custom Poetry executable in `.env.dev`. This is useful if multiple versions are installed. By default, `poetry` is used.

   ```sh
   POETRY=path-to-poetry-exe
   ```

3. Install the project dependencies (including linting, formatting and test tools). The virtual environment is created in `.venv` by the `virtualenvs.in-project` setting:

   ```sh
   make install
   source .venv/bin/activate
   ```

4. Copy [`.env.example`](.env.example) to `.env` and fill in the provider credentials. `make serve` passes it to the server and `pytest` loads it by itself; `make lint` and `make test` do not need it.

### IDE configuration

The recommended IDE is [VS Code](https://code.visualstudio.com/).
Open the project in VS Code and install the recommended extensions.
VS Code is configured to use the [Ruff formatter](https://docs.astral.sh/ruff/formatter/).

Alternatively you can use [PyCharm](https://www.jetbrains.com/pycharm/) that has built-in [Ruff support](https://www.jetbrains.com/help/pycharm/lsp-tools.html#ruff).

### Make on Windows

As of now, Windows distributions do not include the make tool. To run make commands, the tool can be installed using
the following command (since [Windows 10](https://learn.microsoft.com/en-us/windows/package-manager/winget/)):

```sh
winget install GnuWin32.Make
```

For convenience, the tool folder can be added to the PATH environment variable as `C:\Program Files (x86)\GnuWin32\bin`.
The command definitions inside Makefile should be cross-platform to keep the development environment setup simple.

### Run

Run the development server locally:

```sh
make serve
```

Build the image and run the server from a Docker container:

```sh
make docker
```

### Lint

Don't forget to run the linting before committing:

```sh
make lint
```

To auto-fix formatting issues run:

```sh
make format
```

### Test

To run the unit tests locally — every adapter's suite in one pytest process:

```sh
make test
```

The integration tests call live providers and need credentials in `.env`. One arithmetic question per model, across all three live adapters:

```sh
make integration_tests_smoke
```

The full live suites:

```sh
make integration_tests
```

Both accept extra pytest arguments, e.g. `make integration_tests ARGS='-k bedrock -n 16'`.

### Git hooks

You may optionally install Git hooks that will automatically run the linting step on Git push. You only need to do it once for the given repository.

```sh
make install_git_hooks
```

> [!IMPORTANT]
> This command doesn't work if you have already installed Git hooks locally or globally.
