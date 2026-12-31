# Mock receiver and sender

Test your side of the contract on a laptop. The mock keeps everything in memory and is not for production.

## Run the receiver

From the repository root:

```bash
docker compose up --build
```

It listens on `http://localhost:8000` and signs with the example secret in [`docker-compose.yml`](../docker-compose.yml). Set `MOCK_SECRET` to use your own.

| Route | Signed | What it answers |
|---|---|---|
| `GET /ping` | no | 200. **Mock only**, not part of the contract |
| `POST /v1/ping` | yes | 202 when the signature, secret and timestamp are right. **Mock only** |
| `POST /v1/{any path}` | yes | 202, or an error |
| `GET /v1/capabilities` | no | A canned `schemaVersion` and `supportedEvents` |

## Send a signed event

To the running mock:

```bash
docker compose run --rm mock python -m mock.send \
  --url http://mock:8000/v1/ping \
  --secret whsec_testOnlyNotValidAnywhere00000000 \
  --event examples/ping.json
```

To your own receiver on your machine, use `http://host.docker.internal:<port>/...` as the URL. On Linux without Docker Desktop, also pass `--add-host host.docker.internal:host-gateway` to a `docker run` of the image, and listen on all interfaces.

With [uv](https://docs.astral.sh/uv/) instead of Docker: `uv run --project mock python -m mock.send ...` and `localhost` in the URL.

Use `--id` to send the same `webhook-id` twice.

## Errors

Errors are `application/problem+json` with `code` and `retryable`.

| Status | `code` | Cause |
|---|---|---|
| 400 | `INVALID_BODY` | The body is not a JSON object |
| 400 | `ID_MISMATCH` | An ID in the path differs from the same field in `data`, or at the top level |
| 401 | `INVALID_SIGNATURE` | Bad or missing signature, or a timestamp more than 5 minutes off |
| 409 | `DUPLICATE_ID_DIFFERENT_BODY` | The `webhook-id` was used with another body |
| 429, 503 | `UNAVAILABLE` | Simulated failure |

The `code` values are the mock's own and may change with v1.0.0.

## Test your retries

```bash
MOCK_FAIL_STATUS=503 MOCK_FAIL_COUNT=2 MOCK_RETRY_AFTER=5 docker compose up --build
```

The first two signed requests get 503, then they succeed. `MOCK_FAIL_COUNT=0` fails every time.

`MOCK_FAIL_STATUS` accepts only `429` or `503`; with any other value the mock does not start.

## Secrets

A secret is `whsec_` followed by base64: letters, digits, `+` and `/`. The mock refuses anything else, because some libraries can't read it.

## Settings

`MOCK_LOG_BODIES=1` logs request bodies. They are not logged by default.

## Tests

```bash
uv run --project mock pytest mock/tests
```
