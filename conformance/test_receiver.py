"""The rules a webhook receiver must follow. One test per rule."""

from datetime import datetime, timedelta, timezone

import pytest

from client import encode, new_id, other_signer, path_ids, with_other_id, with_unknown_field

WINDOW_BREACH = timedelta(minutes=10)


def bad_signature(receiver, event, path):
    return [receiver.post(encode(event), signer=other_signer())]


def reused_id(receiver, event, path):
    msg_id = new_id()
    receiver.post(encode(event), msg_id=msg_id)
    return [receiver.post(encode(with_unknown_field(event)), msg_id=msg_id)]


def id_mismatch(receiver, event, path):
    """One request for each ID in the path, with that ID changed in the body."""
    changed = [with_other_id(event, places) for places in path_ids(event, path)]
    if not changed or None in changed:
        pytest.skip("no ID field of the event is a segment of --path")
    return [receiver.post(encode(other)) for other in changed]


def is_problem_json(response):
    return response.headers.get("content-type", "").split(";")[0].strip().lower() == "application/problem+json"


def test_valid_signature_is_accepted(receiver, event):
    response = receiver.post(encode(event))
    assert response.is_success, f"expected 2xx, got {response.status_code}"


def test_bad_signature_is_401(receiver, event, path):
    assert [r.status_code for r in bad_signature(receiver, event, path)] == [401]


@pytest.mark.parametrize("shift", [-WINDOW_BREACH, WINDOW_BREACH], ids=["old", "future"])
def test_timestamp_outside_the_window_is_401(receiver, event, shift):
    response = receiver.post(encode(event), at=datetime.now(timezone.utc) + shift)
    assert response.status_code == 401


def test_repeat_returns_the_original_response(receiver, event):
    msg_id, body = new_id(), encode(event)
    first = receiver.post(body, msg_id=msg_id)
    second = receiver.post(body, msg_id=msg_id)
    assert (second.status_code, second.content) == (first.status_code, first.content)


def test_reused_id_with_another_body_is_409(receiver, event, path):
    assert [r.status_code for r in reused_id(receiver, event, path)] == [409]


def test_unknown_field_is_ignored(receiver, event):
    response = receiver.post(encode(with_unknown_field(event)))
    assert response.is_success, f"expected 2xx, got {response.status_code}"


def test_body_id_that_differs_from_the_path_is_400(receiver, event, path):
    statuses = [r.status_code for r in id_mismatch(receiver, event, path)]
    assert statuses == [400] * len(statuses)


@pytest.mark.parametrize("case", [bad_signature, reused_id, id_mismatch])
def test_errors_are_problem_details(receiver, event, path, case):
    for response in case(receiver, event, path):
        assert is_problem_json(response), "the error is not application/problem+json"
        body = response.json()
        assert isinstance(body.get("code"), str) and isinstance(body.get("retryable"), bool)
