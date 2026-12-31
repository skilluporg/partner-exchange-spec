# Conformance suite

Check your webhook receiver against the rules of the contract. You get a pass or fail for each rule.

**Run it against a test environment only**, with a test secret and synthetic data: your receiver may store what the suite sends.

## Run

From the repository root, with [uv](https://docs.astral.sh/uv/):

Put the secret in a variable first. Type the first command, press Enter, then paste the secret: it does not show and stays out of your shell history.

```bash
read -rs CONFORMANCE_SECRET && export CONFORMANCE_SECRET
```

```bash
uv run --project conformance pytest conformance --base-url https://your-test-receiver.example
```

To try it on the [mock](../mock/README.md), start it with `docker compose up --build`, then:

```bash
uv run --project conformance pytest conformance --base-url http://localhost:8000 --secret whsec_testOnlyNotValidAnywhere00000000
```

| Option | Default | Meaning |
|---|---|---|
| `--base-url` | required | Your receiver |
| `--secret` | `CONFORMANCE_SECRET` | The test signing secret, `whsec_` and base64. Prefer the variable: pytest repeats a mistyped command line in its error, secret included |
| `--path` | `/v1/examples/ex_0001/status` | The event route to call |
| `--event` | `examples/example.status_changed.json` | A JSON object that your route accepts |

The defaults use the placeholder contract. For your receiver, give a route and an event it accepts, with IDs that exist there.

## Rules

| Test | Your receiver must |
|---|---|
| `valid_signature_is_accepted` | answer 2xx |
| `bad_signature_is_401` | answer 401 |
| `timestamp_outside_the_window_is_401` | answer 401 to a timestamp 10 minutes old or ahead (the limit is 5) |
| `repeat_returns_the_original_response` | answer a repeated `webhook-id` and body with the same status and body |
| `reused_id_with_another_body_is_409` | answer 409 |
| `unknown_field_is_ignored` | answer 2xx |
| `body_id_that_differs_from_the_path_is_400` | answer 400 |
| `errors_are_problem_details` | answer errors as `application/problem+json` with `code` and `retryable` |

The ID rule uses the fields of the event, inside `data` or at the top level, that are named `id` or end in `Id` or `_id` and whose value is a segment of `--path`. It sends one request for each of those IDs, with one character changed so that the format stays valid. If there is none, the test is skipped.

The 401 for an out-of-window timestamp is a proposal until the contract is final.

## Limits

One route per run. Tests for each event type will follow the final contract.
