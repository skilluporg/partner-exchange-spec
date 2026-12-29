# Contract checks

The `spec-checks` workflow runs these on every pull request. You can run them on your machine too.

| Check | What fails it |
|---|---|
| `validate.py` | An invalid OpenAPI 3.1 or GraphQL file |
| Spectral (`../.spectral.yaml`) | A missing `operationId`, an inline enum, and the standard OpenAPI errors |
| `breaking.sh` | A change that breaks the OpenAPI contract, including a removed property |
| `check_enums.py` | An enum that differs between OpenAPI and GraphQL, or exists on one side only (see `enum-check.yaml`) |

`breaking.sh` compares with the latest `v*` tag. When there is no tag, it compares with the branch a pull request targets, or with `origin/main`. To do the same on your machine, set `BASE_BRANCH`, for example `BASE_BRANCH=release/1.0.0`. It does not check the GraphQL schema for breaking changes.

## Run locally

You need [uv](https://docs.astral.sh/uv/), Node.js 22 or later and [oasdiff](https://github.com/oasdiff/oasdiff/releases) 1.46.0 on your `PATH` (or set `OASDIFF` to its location).

Run from the repository root:

```bash
npm ci --prefix ci --ignore-scripts
uv sync --project ci
uv run --project ci python ci/validate.py openapi/events.openapi.yaml graphql/schema.graphql
ci/node_modules/.bin/spectral lint openapi/events.openapi.yaml --ruleset .spectral.yaml
git fetch origin --tags
uv run --project ci bash ci/breaking.sh
uv run --project ci python ci/check_enums.py openapi/events.openapi.yaml graphql/schema.graphql ci/enum-check.yaml
uv run --project ci pytest -q ci/tests
```
