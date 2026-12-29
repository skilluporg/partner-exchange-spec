import base64
import json
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from standardwebhooks import Webhook

from mock import send
from mock.app import Settings, create_app

ROOT = Path(__file__).resolve().parents[2]
SECRET = "whsec_" + base64.b64encode(b"test-only-secret-not-valid-anywhere").decode()
OTHER_SECRET = "whsec_" + base64.b64encode(b"another-test-secret-also-not-valid").decode()
STATUS = "/v1/examples/ex_0001/status"
BODY = {"exampleId": "ex_0001", "status": "OPEN"}


def client(**settings):
    return TestClient(create_app(Settings(secret=SECRET, **settings)))


def signed(body, msg_id="msg_1", secret=SECRET, age=timedelta(0)):
    data = body if isinstance(body, str) else json.dumps(body)
    at = datetime.now(timezone.utc) - age
    headers = {
        "content-type": "application/json",
        "webhook-id": msg_id,
        "webhook-timestamp": str(int(at.timestamp())),
        "webhook-signature": Webhook(secret).sign(msg_id, at, data),
    }
    return {"content": data, "headers": headers}


def assert_problem(response, status, code, retryable=False):
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == code
    assert response.json()["retryable"] is retryable


def test_valid_event_is_accepted():
    assert client().post(STATUS, **signed(BODY)).status_code == 202


def test_bad_signature_is_401():
    response = client().post(STATUS, **signed(BODY, secret=OTHER_SECRET))
    assert_problem(response, 401, "INVALID_SIGNATURE")


def test_missing_signature_headers_are_401():
    assert_problem(client().post(STATUS, json=BODY), 401, "INVALID_SIGNATURE")


@pytest.mark.parametrize("age", [timedelta(minutes=6), timedelta(minutes=-6)])
def test_timestamp_outside_the_window_is_401(age):
    assert_problem(client().post(STATUS, **signed(BODY, age=age)), 401, "INVALID_SIGNATURE")


def test_repeated_id_with_the_same_body_returns_the_original_response():
    mock = client()
    first = mock.post(STATUS, **signed(BODY))
    second = mock.post(STATUS, **signed(BODY))
    assert (second.status_code, second.content) == (first.status_code, first.content)


def test_repeated_id_with_a_different_body_is_409():
    mock = client()
    mock.post(STATUS, **signed(BODY))
    response = mock.post(STATUS, **signed({**BODY, "status": "CLOSED"}))
    assert_problem(response, 409, "DUPLICATE_ID_DIFFERENT_BODY")


def test_unknown_field_is_ignored():
    assert client().post(STATUS, **signed({**BODY, "added": 1})).status_code == 202


@pytest.mark.parametrize(
    "body",
    [{**BODY, "exampleId": "ex_9999"}, {"status": "OPEN"}, {"data": {"exampleId": "ex_9999"}}],
    ids=["different", "missing", "different-in-data"],
)
def test_body_id_that_does_not_match_the_path_is_400(body):
    assert_problem(client().post(STATUS, **signed(body)), 400, "ID_MISMATCH")


def test_body_id_inside_data_matches():
    body = {"type": "example", "data": {"exampleId": "ex_0001"}}
    assert client().post(STATUS, **signed(body)).status_code == 202


@pytest.mark.parametrize("body", ["not json", "[1, 2]"])
def test_body_that_is_not_an_object_is_400(body):
    assert_problem(client().post(STATUS, **signed(body)), 400, "INVALID_BODY")


def test_route_missing_from_the_spec_is_accepted():
    assert client().post("/v1/anything/else", **signed({})).status_code == 202


@pytest.mark.parametrize("status", [429, 503])
def test_failure_mode_fails_n_times_then_accepts_the_same_event(status):
    mock = client(fail_status=status, fail_count=2, retry_after=7)
    for _ in range(2):
        response = mock.post(STATUS, **signed(BODY))
        assert_problem(response, status, "UNAVAILABLE", retryable=True)
        assert response.headers["retry-after"] == "7"
    assert mock.post(STATUS, **signed(BODY)).status_code == 202


def test_failure_count_zero_fails_every_time():
    mock = client(fail_status=503, fail_count=0)
    assert [mock.post(STATUS, **signed(BODY)).status_code for _ in range(3)] == [503] * 3


def test_failure_mode_still_checks_the_signature_first():
    mock = client(fail_status=503, fail_count=0)
    assert mock.post(STATUS, **signed(BODY, secret=OTHER_SECRET)).status_code == 401


def test_ping_without_signature():
    response = client().get("/ping")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_signed_ping():
    example = (ROOT / "examples/ping.json").read_text()
    assert client().post("/v1/ping", **signed(example)).status_code == 202


def test_capabilities():
    body = client().get("/v1/capabilities").json()
    assert body["schemaVersion"] == "0.0.0-placeholder"
    assert body["supportedEvents"] == ["example.status_changed"]


@pytest.mark.parametrize("secret", ["", "whsec_not_base64!", "whsec_test_abcd"])
def test_secret_that_other_libraries_would_reject_is_refused(secret):
    with pytest.raises(ValueError):
        create_app(Settings(secret=secret))


def test_the_documented_example_secret_is_accepted():
    create_app(Settings(secret="whsec_testOnlyNotValidAnywhere00000000"))
    assert "whsec_testOnlyNotValidAnywhere00000000" in (ROOT / "docker-compose.yml").read_text()


def test_settings_come_from_the_environment():
    settings = Settings.from_env(
        {"MOCK_SECRET": SECRET, "MOCK_FAIL_STATUS": "503", "MOCK_FAIL_COUNT": "2", "MOCK_RETRY_AFTER": "9"}
    )
    assert (settings.fail_status, settings.fail_count, settings.retry_after) == (503, 2, 9)


def test_only_429_and_503_can_be_simulated():
    with pytest.raises(ValueError):
        Settings.from_env({"MOCK_SECRET": SECRET, "MOCK_FAIL_STATUS": "500"})


def test_log_has_no_body_unless_asked(caplog):
    caplog.set_level("INFO")
    client().post(STATUS, **signed({**BODY, "note": "private-text"}))
    assert "msg_1" in caplog.text and "202" in caplog.text and "private-text" not in caplog.text
    client(log_bodies=True).post(STATUS, **signed({**BODY, "note": "private-text"}))
    assert "private-text" in caplog.text


@pytest.fixture
def server():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    running = uvicorn.Server(
        uvicorn.Config(create_app(Settings(secret=SECRET)), port=port, log_level="error")
    )
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join()


def test_sender_against_a_running_receiver(server, capsys):
    example = str(ROOT / "examples/example.status_changed.json")
    args = ["--url", server + STATUS, "--secret", SECRET, "--event", example, "--id", "msg_cli"]
    assert send.main(args) == 0
    assert "202" in capsys.readouterr().out
    assert send.main(args) == 0  # a repeat of the same event


def test_sender_exits_non_zero_on_an_error(server, capsys):
    args = ["--url", server + STATUS, "--secret", OTHER_SECRET, "--event", str(ROOT / "examples/ping.json")]
    assert send.main(args) == 1
    assert "401" in capsys.readouterr().out
