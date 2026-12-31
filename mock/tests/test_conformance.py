"""The conformance suite, run as a partner would run it, against the mock and against broken receivers."""

import base64
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request, Response

from mock.app import Settings, create_app

ROOT = Path(__file__).resolve().parents[2]
SECRET = "whsec_" + base64.b64encode(b"test-only-secret-not-valid-anywhere").decode()
OTHER_SECRET = "whsec_" + base64.b64encode(b"another-test-secret-also-not-valid").decode()


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def serve(app):
    """Runs the app on a free port and records the paths it is asked for."""
    received = []

    @app.middleware("http")
    async def record(request, call_next):
        received.append(request.url.path)
        return await call_next(request)

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}", received
    finally:
        server.should_exit = True
        thread.join(5)


def mock_app():
    return create_app(Settings(secret=SECRET))


def run_suite(url, *args, secret=SECRET, env=None, report=("-rA",)):
    environment = {k: v for k, v in os.environ.items() if k != "CONFORMANCE_SECRET"} | (env or {})
    command = [sys.executable, "-m", "pytest", "conformance", "-p", "no:cacheprovider", *report, "--base-url", url]
    if secret:
        command += ["--secret", secret]
    result = subprocess.run(command + list(args), cwd=ROOT, env=environment, capture_output=True, text=True, timeout=120)
    result.output = result.stdout + result.stderr
    return result


def outcomes(result):
    """{test name: PASSED or FAILED}"""
    found = re.findall(r"^(PASSED|FAILED) \S+::(\S+)", result.output, re.MULTILINE)
    return {name: outcome for outcome, name in found}


def test_the_mock_passes():
    with serve(mock_app()) as (url, _):
        result = run_suite(url)
    assert result.returncode == 0, result.output
    assert set(outcomes(result).values()) == {"PASSED"}


def test_secret_from_the_environment():
    with serve(mock_app()) as (url, _):
        result = run_suite(url, secret=None, env={"CONFORMANCE_SECRET": SECRET})
    assert result.returncode == 0, result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--secret", "nope"], "whsec_"),
        (["--event", "missing.json"], "--event must be a readable JSON file"),
        (["--event", "LIST"], "--event must hold a JSON object"),
        (["--base-url", "localhost:1"], "set --base-url to the receiver"),
    ],
)
def test_bad_options_stop_the_run(tmp_path, args, message):
    (tmp_path / "list.json").write_text("[1]")
    args = [str(tmp_path / "list.json") if value == "LIST" else value for value in args]
    with serve(mock_app()) as (url, received):
        result = run_suite(url, *args)
    assert result.returncode != 0 and message in result.output, result.output
    assert received == [] and "Traceback" not in result.output


def test_a_missing_secret_stops_the_run():
    result = run_suite("http://127.0.0.1:1", secret=None)
    assert result.returncode != 0 and "CONFORMANCE_SECRET" in result.output


def test_slashes_are_normalised():
    with serve(mock_app()) as (url, received):
        result = run_suite(url + "/", "--path", "v1/examples/ex_0001/status")
    assert result.returncode == 0, result.output
    assert set(received) == {"/v1/examples/ex_0001/status"}


def test_an_unreachable_receiver_is_named():
    url = f"http://127.0.0.1:{free_port()}"
    result = run_suite(url)
    assert result.returncode != 0 and f"could not reach {url}" in result.output, result.output
    assert "Traceback" not in result.output


RULES = {
    "test_valid_signature_is_accepted",
    "test_bad_signature_is_401",
    "test_timestamp_outside_the_window_is_401[old]",
    "test_timestamp_outside_the_window_is_401[future]",
    "test_repeat_returns_the_original_response",
    "test_reused_id_with_another_body_is_409",
    "test_unknown_field_is_ignored",
    "test_body_id_that_differs_from_the_path_is_400",
    "test_errors_are_problem_details[bad_signature]",
    "test_errors_are_problem_details[reused_id]",
    "test_errors_are_problem_details[id_mismatch]",
}


def test_every_rule_runs_against_the_mock():
    with serve(mock_app()) as (url, _):
        result = run_suite(url)
    assert outcomes(result) == dict.fromkeys(RULES, "PASSED"), result.output


def test_no_id_in_the_path_skips_the_rule():
    with serve(mock_app()) as (url, _):
        result = run_suite(url, "--path", "/v1/ping", "--event", "examples/ping.json")
    assert result.returncode == 0, result.output
    assert "no ID field of the event is a segment of --path" in result.output
    assert "test_body_id_that_differs_from_the_path_is_400" not in outcomes(result)


def accepts_anything():
    app = FastAPI()

    @app.post("/{rest:path}")
    def receive():
        return Response(status_code=202)

    return app


def errors_without_problem_details():
    app = mock_app()

    @app.middleware("http")
    async def plain_json(request, call_next):
        response = await call_next(request)
        if response.status_code >= 400:
            response.headers["content-type"] = "application/json"
        return response

    return app


FORMAT_RULES = {name for name in RULES if name.startswith("test_errors_are_problem_details")}


def failed(result):
    return {name for name, outcome in outcomes(result).items() if outcome == "FAILED"}


def test_a_receiver_that_accepts_anything_fails():
    with serve(accepts_anything()) as (url, _):
        result = run_suite(url)
    assert failed(result) == FORMAT_RULES | {
        "test_bad_signature_is_401",
        "test_timestamp_outside_the_window_is_401[old]",
        "test_timestamp_outside_the_window_is_401[future]",
        "test_reused_id_with_another_body_is_409",
        "test_body_id_that_differs_from_the_path_is_400",
    }, result.output


def test_errors_without_problem_details_fail():
    with serve(errors_without_problem_details()) as (url, _):
        result = run_suite(url)
    assert failed(result) == FORMAT_RULES, result.output


def test_a_wrong_secret_fails_without_printing_it():
    with serve(mock_app()) as (url, _):
        result = run_suite(url, "-vv", "--showlocals", secret=OTHER_SECRET)
    assert result.returncode != 0 and failed(result)
    for secret in (SECRET, OTHER_SECRET):
        assert secret.removeprefix("whsec_") not in result.output


ID_RULES = {"test_body_id_that_differs_from_the_path_is_400", "test_errors_are_problem_details[id_mismatch]"}
UUID = "3f2b8c1e-9a4d-4c7b-8e21-5d6f0a9b1c3e"


def receiver_with(check, repeat=None):
    """A correct mock, with one extra behaviour: check(event) may answer instead of it."""
    app = mock_app()
    seen = set()

    @app.middleware("http")
    async def extra(request, call_next):
        event = json.loads(await request.body())
        answer = check(event)
        if answer is not None:
            return answer
        response = await call_next(request)
        key = (request.headers["webhook-id"], await request.body())
        if repeat and response.status_code < 300:
            if key in seen:
                return repeat
            seen.add(key)
        return response

    return app


def event_file(tmp_path, event):
    file = tmp_path / "event.json"
    file.write_text(json.dumps(event))
    return str(file)


def only_checks_the_format():
    """Refuses a malformed ID with 400, and never compares it with the path."""
    app = FastAPI()

    @app.post("/{rest:path}")
    async def receive(request: Request):
        value = (await request.json())["exampleId"]
        ok = re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value)
        return Response(status_code=202 if ok else 400)

    return app


def compares_only(field, *, strict_format=None):
    """Answers 400 when the field differs from the last path segment, 422 when it is malformed."""
    app = FastAPI()

    @app.post("/{rest:path}")
    async def receive(request: Request):
        value = (await request.json())[field]
        if strict_format and not re.fullmatch(strict_format, str(value)):
            return Response(status_code=422)
        segments = request.url.path.split("/")
        return Response(status_code=202 if str(value) in segments else 400)

    return app


def test_checking_only_the_format_of_an_id_does_not_pass(tmp_path):
    with serve(only_checks_the_format()) as (url, _):
        result = run_suite(url, "--path", f"/v1/examples/{UUID}/status", "--event", event_file(tmp_path, {"exampleId": UUID}))
    assert "test_body_id_that_differs_from_the_path_is_400" in failed(result), result.output


@pytest.mark.parametrize(
    ("value", "shape"),
    [(UUID, r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"), ("01ARZ3NDEKTSV4RRFFQ69G5FAV", r"[0-9A-HJKMNP-TV-Z]{26}"), ("ex_0001", r"ex_\d{4}"), (42, r"\d{2}")],
)
def test_the_other_id_keeps_its_format(tmp_path, value, shape):
    app = compares_only("exampleId", strict_format=shape)
    with serve(app) as (url, _):
        result = run_suite(url, "--path", f"/v1/examples/{value}", "--event", event_file(tmp_path, {"exampleId": value}))
    assert outcomes(result)["test_body_id_that_differs_from_the_path_is_400"] == "PASSED", result.output


def test_a_query_string_does_not_hide_the_id(tmp_path):
    with serve(compares_only("exampleId")) as (url, _):
        result = run_suite(url, "--path", "/v1/examples/ex_1?v=1", "--event", event_file(tmp_path, {"exampleId": "ex_1"}))
    assert outcomes(result).get("test_body_id_that_differs_from_the_path_is_400") == "PASSED", result.output


def test_every_id_in_the_path_is_checked(tmp_path):
    event = {"partnerId": "p_1", "exampleId": "ex_1"}
    with serve(compares_only("partnerId")) as (url, _):
        result = run_suite(url, "--path", "/v1/p/p_1/examples/ex_1", "--event", event_file(tmp_path, event))
    assert "test_body_id_that_differs_from_the_path_is_400" in failed(result), result.output


def test_fields_with_the_same_id_change_together(tmp_path):
    event = {"rootId": "ex_1", "exampleId": "ex_1"}
    with serve(compares_only("exampleId")) as (url, _):
        result = run_suite(url, "--path", "/v1/examples/ex_1", "--event", event_file(tmp_path, event))
    assert outcomes(result)["test_body_id_that_differs_from_the_path_is_400"] == "PASSED", result.output


def test_a_word_ending_in_id_is_not_an_id(tmp_path):
    event = {"paid": "full", "exampleId": "ex_1"}
    with serve(compares_only("exampleId")) as (url, _):
        result = run_suite(url, "--path", "/v1/examples/full/ex_1", "--event", event_file(tmp_path, event))
    assert outcomes(result)["test_body_id_that_differs_from_the_path_is_400"] == "PASSED", result.output


def test_the_skip_reason_shows_without_extra_options():
    with serve(mock_app()) as (url, _):
        result = run_suite(url, "--path", "/v1/ping", "--event", "examples/ping.json", report=())
    assert "no ID field of the event is a segment of --path" in result.output


def test_a_receiver_that_answers_a_repeat_differently_fails():
    app = receiver_with(lambda event: None, repeat=Response(status_code=409))
    with serve(app) as (url, _):
        result = run_suite(url)
    assert failed(result) == {"test_repeat_returns_the_original_response"}, result.output


def test_a_receiver_that_refuses_unknown_fields_fails():
    app = receiver_with(lambda event: Response(status_code=400) if "x_conformance_unknown" in event else None)
    with serve(app) as (url, _):
        result = run_suite(url)
    assert "test_unknown_field_is_ignored" in failed(result), result.output


@pytest.mark.parametrize("url", ["http://localhost:abc", "http://[bad", "https://?x", "http://exa mple"])
def test_an_invalid_base_url_stops_the_run(url):
    result = run_suite(url)
    assert result.returncode == 4 and "set --base-url" in result.output, result.output
    assert "Traceback" not in result.output


def test_credentials_in_the_url_are_not_printed():
    port = free_port()
    result = run_suite(f"http://someone:pass-in-url@127.0.0.1:{port}")
    assert f"could not reach http://127.0.0.1:{port}" in result.output, result.output
    assert "could not reach http://someone" not in result.output


def test_the_media_type_is_not_case_sensitive():
    app = mock_app()

    @app.middleware("http")
    async def shout(request, call_next):
        response = await call_next(request)
        if response.status_code >= 400:
            response.headers["content-type"] = "Application/Problem+JSON; charset=utf-8"
        return response

    with serve(app) as (url, _):
        result = run_suite(url)
    assert result.returncode == 0, result.output
