# Contributing

Partners propose changes to the contract by pull request. SkillUp reviews and approves every change (see `.github/CODEOWNERS`).

## Before you open a pull request

- Open an issue first for a new event type or a change to an existing payload, so the use case can be discussed.
- Keep each pull request to one change.
- Update `CHANGELOG.md` under **Unreleased**.
- Use synthetic data only in examples. Never include real names, emails, phone numbers, IDs or secrets.

## Rules for changing the contract

These rules let every party upgrade on its own schedule.

1. **Receivers ignore fields they don't recognize.** Never reject a payload because of an extra field.
2. **New fields are always optional.** A field never becomes required.
3. **Nothing is removed, renamed or retyped within a major version.**
4. **New enum values are checked against the receiver's version.** A sender reads the receiver's `schemaVersion` from `GET /v1/capabilities` before sending a value added in a later minor version. A receiver that gets a value it doesn't know returns `422 UNSUPPORTED_VALUE`.
5. **New event types are new routes.** A sender checks `supportedEvents` in capabilities before sending. A receiver that doesn't support one returns `404 UNSUPPORTED_EVENT`.
6. **Deprecate before removing.** Mark the field `deprecated: true` and keep it for at least 90 days.
7. **A breaking change gets a new major path** (`/v2/...`). Both versions run side by side for at least 90 days.

CI enforces rule 3 with [`oasdiff breaking`](https://github.com/oasdiff/oasdiff) on every pull request.

## Releases

SkillUp tags releases as `vMAJOR.MINOR.PATCH`:

- **Patch:** documentation, examples and test fixes. No contract change.
- **Minor:** new optional fields, enum values, event types or queries.
- **Major:** anything that breaks rule 3.
