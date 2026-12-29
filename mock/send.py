"""Sign an event and post it.

python -m mock.send --url URL --secret SECRET --event FILE [--id WEBHOOK_ID]
"""

import argparse
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ulid import ULID

from mock.signing import webhook


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m mock.send", description="Sign an event and post it.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--secret", required=True)
    parser.add_argument("--event", required=True, type=Path, help="JSON file, sent as it is")
    parser.add_argument("--id", help="webhook-id to reuse, to test repeats")
    args = parser.parse_args(argv)

    try:
        signer = webhook(args.secret)
    except ValueError as error:
        parser.error(str(error))
    body = args.event.read_text()
    msg_id = args.id or str(ULID())
    now = datetime.now(timezone.utc)
    request = urllib.request.Request(
        args.url,
        data=body.encode(),
        headers={
            "content-type": "application/json",
            "webhook-id": msg_id,
            "webhook-timestamp": str(int(now.timestamp())),
            "webhook-signature": signer.sign(msg_id, now, body),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status, answer = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, answer = error.code, error.read()
    except urllib.error.URLError as error:
        print(f"Could not reach {args.url}: {error.reason}", file=sys.stderr)
        return 1
    print(f"{status} webhook-id={msg_id}")
    if answer:
        print(answer.decode(errors="replace"))
    return 0 if 200 <= status < 300 else 1


if __name__ == "__main__":
    sys.exit(main())
