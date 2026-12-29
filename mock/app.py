"""A mock webhook receiver for local testing. State is kept in memory."""

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from fastapi import FastAPI, Request, Response
from standardwebhooks import WebhookVerificationError

from mock.signing import webhook

SPEC = Path(__file__).resolve().parents[1] / "openapi/events.openapi.yaml"
log = logging.getLogger("mock")


@dataclass
class Settings:
    secret: str
    fail_status: int | None = None
    fail_count: int = 0  # 0 means every time
    retry_after: int = 1
    log_bodies: bool = False
    spec: Path = SPEC

    def __post_init__(self):
        if self.fail_status not in (None, 429, 503):
            raise ValueError("MOCK_FAIL_STATUS must be 429 or 503")

    @classmethod
    def from_env(cls, env=os.environ):
        status = env.get("MOCK_FAIL_STATUS")
        return cls(
            secret=env.get("MOCK_SECRET", ""),
            fail_status=int(status) if status else None,
            fail_count=int(env.get("MOCK_FAIL_COUNT") or 0),
            retry_after=int(env.get("MOCK_RETRY_AFTER") or 1),
            log_bodies=env.get("MOCK_LOG_BODIES") == "1",
        )


def problem(status, code, title, retryable=False, headers=None):
    body = {"title": title, "status": status, "code": code, "retryable": retryable}
    return Response(json.dumps(body), status, headers, media_type="application/problem+json")


def id_routes(spec):
    """Path patterns of the contract that carry IDs."""
    routes = []
    for path in spec["paths"]:
        if "{" in path:
            routes.append(re.compile(re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$"))
    return routes


def mismatched_id(routes, path, body):
    for route in routes:
        match = route.match(path)
        if match:
            data = body["data"] if isinstance(body.get("data"), dict) else body
            return next((name for name, value in match.groupdict().items() if data.get(name) != value), None)
    return None


def create_app(settings=None):
    settings = settings or Settings.from_env()
    signer = webhook(settings.secret)
    spec = yaml.safe_load(settings.spec.read_text())
    routes = id_routes(spec)
    seen = {}  # webhook-id -> (body hash, response)
    failures = 0

    logging.basicConfig(format="%(asctime)s %(name)s %(message)s")
    log.setLevel(logging.INFO)
    app = FastAPI(title="Partner Exchange mock receiver")

    @app.middleware("http")
    async def log_request(request, call_next):
        response = await call_next(request)
        log.info(
            "%s %s webhook-id=%s status=%s",
            request.method,
            request.url.path,
            request.headers.get("webhook-id", "-"),
            response.status_code,
        )
        return response

    @app.get("/ping")
    def ping():
        """Mock only: not part of the contract."""
        return {"status": "ok"}

    @app.get("/v1/capabilities")
    def capabilities():
        events = [
            operation["operationId"].replace("_", ".", 1)
            for path in spec["paths"].values()
            for operation in path.values()
        ]
        return {"schemaVersion": spec["info"]["version"], "supportedEvents": events}

    def process(path, raw):
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return problem(400, "INVALID_BODY", "The body must be a JSON object")
        name = mismatched_id(routes, path, body)
        if name:
            return problem(400, "ID_MISMATCH", f"{name} in the body does not match the path")
        return Response(status_code=202)

    @app.post("/v1/{rest:path}")
    async def receive(request: Request):
        nonlocal failures
        raw = await request.body()
        try:
            signer.verify(raw, dict(request.headers), json_parse=False)
        except WebhookVerificationError as error:
            return problem(401, "INVALID_SIGNATURE", str(error))
        if settings.log_bodies:
            log.info("body=%s", raw.decode(errors="replace"))

        if settings.fail_status and (not settings.fail_count or failures < settings.fail_count):
            failures += 1
            headers = {"Retry-After": str(settings.retry_after)}
            return problem(settings.fail_status, "UNAVAILABLE", "Simulated failure", True, headers)

        msg_id = request.headers["webhook-id"]
        digest = hashlib.sha256(raw).hexdigest()
        if msg_id in seen:
            if seen[msg_id][0] != digest:
                return problem(409, "DUPLICATE_ID_DIFFERENT_BODY", "This webhook-id had another body")
            return seen[msg_id][1]
        response = process(request.url.path, raw)
        seen[msg_id] = (digest, response)
        return response

    return app
