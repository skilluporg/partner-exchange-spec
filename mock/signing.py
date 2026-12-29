"""Signing secrets in the Standard Webhooks format."""

import base64
import binascii

from standardwebhooks import Webhook


def webhook(secret):
    """Build a signer, refusing secrets that only lenient base64 decoders accept."""
    prefix, _, encoded = secret.partition("whsec_")
    try:
        valid = not prefix and base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    except binascii.Error:
        valid = False
    if not valid:
        raise ValueError("the secret must be whsec_ followed by base64 (letters, digits, + and /)")
    return Webhook(secret)
