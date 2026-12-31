"""Signs events and sends them to the receiver under test."""

import base64
import copy
import json
import secrets
import string
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from standardwebhooks import Webhook

TIMEOUT = 10


def other_signer():
    """A signer with a secret the receiver does not have."""
    return Webhook("whsec_" + base64.b64encode(secrets.token_bytes(32)).decode())


def new_id():
    return f"msg_{uuid.uuid4().hex}"


def encode(event):
    return json.dumps(event).encode()


def with_unknown_field(event):
    """The same event with a field no contract has, at the top level and inside data."""
    extra = {"x_conformance_unknown": "ignore me"}
    changed = event | extra
    if isinstance(event.get("data"), dict):
        changed["data"] = event["data"] | extra
    return changed


def path_ids(event, path):
    """The IDs that the path carries: one list of field keys for each distinct value.

    Only fields named like an ID count: any other value could equal a fixed part of the route.
    Fields that hold the same value are changed together.
    """
    segments = path.split("?")[0].split("/")
    data = event.get("data")
    places = [(("data",), data)] if isinstance(data, dict) else []
    found = {}
    for prefix, fields in [*places, ((), event)]:
        for key, value in fields.items():
            if _names_an_id(key) and type(value) in (str, int) and str(value) in segments:
                found.setdefault(str(value), []).append((*prefix, key))
    return list(found.values())


def _names_an_id(key):
    return key in ("id", "ID") or key.endswith(("Id", "ID", "_id"))


def with_other_id(event, places):
    """A copy of the event where one ID no longer matches the path, or None if it cannot be changed."""
    changed = copy.deepcopy(event)
    for keys in places:
        fields = changed
        for key in keys[:-1]:
            fields = fields[key]
        other = _same_shape(fields[keys[-1]])
        if other is None:
            return None
        fields[keys[-1]] = other
    return changed


def _same_shape(value):
    """Another ID in the same format: the last digit or letter moves to the next of its kind.

    Letters a to f stay in that range (hex), and the rest skip i, l, o and u (ULID).
    """
    if isinstance(value, int):
        return value + 1
    for at in reversed(range(len(value))):
        for kind in (string.digits, "abcdef", "ghjkmnpqrstvwxyz", "ABCDEF", "GHJKMNPQRSTVWXYZ", "ilou", "ILOU"):
            if value[at] in kind:
                return value[:at] + kind[(kind.index(value[at]) + 1) % len(kind)] + value[at + 1 :]
    return None


class Receiver:
    def __init__(self, url, signer):
        self.url = url
        self._signer = signer
        self._client = httpx.Client(timeout=TIMEOUT, follow_redirects=False)

    def post(self, body, *, msg_id=None, at=None, signer=None):
        msg_id = msg_id or new_id()
        at = at or datetime.now(timezone.utc)
        headers = {
            "content-type": "application/json",
            "webhook-id": msg_id,
            "webhook-timestamp": str(int(at.timestamp())),
            "webhook-signature": (signer or self._signer).sign(msg_id, at, body.decode()),
        }
        try:
            return self._client.post(self.url, content=body, headers=headers)
        except httpx.HTTPError as error:
            shown = httpx.URL(self.url).copy_with(userinfo=b"")
            failure = f"could not reach {shown} ({type(error).__name__})"
        pytest.fail(failure, pytrace=False)

    def close(self):
        self._client.close()
