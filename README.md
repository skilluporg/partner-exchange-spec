# Partner Exchange Spec

The open contract SkillUp uses to exchange data with partner organizations: handoffs to a partner's staff, messages, conversation status, takeaways, consent and deletion.

**Status:** draft. Nothing here is stable until `v1.0.0` is tagged.

## What's in the contract

The contract has two parts.

| | Events | Reads |
|---|---|---|
| What | Something happened: a handoff was requested, a message was sent, a conversation closed | A partner looks something up: a handoff's state, a user's progress, outcomes |
| Style | Signed JSON webhooks (HTTPS POST), one route per event type | GraphQL queries |
| Contract | OpenAPI 3.1 | GraphQL SDL |
| Who hosts | Every party hosts the routes for the events it receives | SkillUp |

Webhooks are signed with the [Standard Webhooks](https://www.standardwebhooks.com) spec.

## Planned layout

```
openapi/      Events contract (OpenAPI 3.1). Source of truth for every payload type.
graphql/      Partner Read API schema (GraphQL SDL)
examples/     Sample payloads for every event, with synthetic data only
conformance/  Tests a partner runs against its own receiver
mock/         A mock receiver and sender for local testing
docs/         Integration guide
```

## Try the mock

```bash
docker compose up --build
```

Then see [mock/README.md](mock/README.md) to send it signed events.

## Test your receiver

The [conformance suite](conformance/README.md) checks your receiver against the rules of the contract.

## Versioning

Releases are tagged with [semantic versions](https://semver.org) (`v1.2.0`). Within a major version nothing is removed, renamed or retyped, and new fields are always optional. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full rules.

## License

Apache 2.0. See [LICENSE](LICENSE).
