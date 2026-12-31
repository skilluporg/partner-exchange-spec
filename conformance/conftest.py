"""Options of the conformance suite. See README.md."""

import base64
import binascii
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from standardwebhooks import Webhook

from client import Receiver

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = "/v1/examples/ex_0001/status"
DEFAULT_EVENT = ROOT / "examples" / "example.status_changed.json"
SETTINGS = pytest.StashKey()


def pytest_addoption(parser):
    group = parser.getgroup("conformance")
    group.addoption("--base-url", help="the receiver under test, for example https://example.test")
    group.addoption("--secret", help="a test signing secret (whsec_...); or set CONFORMANCE_SECRET")
    group.addoption("--path", default=DEFAULT_PATH, help="the event route to call")
    group.addoption("--event", type=Path, default=DEFAULT_EVENT, help="a JSON object the route accepts")


def _signer(secret):
    """Refuses secrets that only lenient base64 decoders accept. The message never repeats the value."""
    prefix, _, encoded = (secret or "").partition("whsec_")
    try:
        valid = not prefix and base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    except (binascii.Error, ValueError):
        valid = False
    if not valid:
        raise pytest.UsageError("set --secret or CONFORMANCE_SECRET to whsec_ followed by base64")
    return Webhook(secret)


def _is_url(url):
    if not url.startswith(("http://", "https://")) or any(character.isspace() for character in url):
        return False
    try:
        urlsplit(url)  # refuses unmatched brackets, which httpx lets through
        return bool(httpx.URL(url).host)
    except (ValueError, httpx.InvalidURL):
        return False


def pytest_configure(config):
    base_url = (config.getoption("--base-url") or "").rstrip("/")
    if not _is_url(base_url):
        raise pytest.UsageError("set --base-url to the receiver, starting with http:// or https://")
    signer = _signer(config.getoption("--secret") or os.environ.get("CONFORMANCE_SECRET"))
    try:
        event = json.loads(config.getoption("--event").read_text())
    except (OSError, ValueError):
        raise pytest.UsageError("--event must be a readable JSON file") from None
    if not isinstance(event, dict):
        raise pytest.UsageError("--event must hold a JSON object")
    path = "/" + config.getoption("--path").lstrip("/")
    config.stash[SETTINGS] = (base_url + path, path, signer, event)


@pytest.fixture(scope="session")
def receiver(pytestconfig):
    url, _, signer, _ = pytestconfig.stash[SETTINGS]
    client = Receiver(url, signer)
    yield client
    client.close()


@pytest.fixture(scope="session")
def path(pytestconfig):
    return pytestconfig.stash[SETTINGS][1]


@pytest.fixture
def event(pytestconfig):
    return dict(pytestconfig.stash[SETTINGS][3])
