import hmac, hashlib, time

from typing import Union

SIGNATURE_VERSION : str = "v1" # Version of Revolut's signature-generating algorithm.
DEFAULT_TOLERANCE_MS : int = 5 * 60 * 1000 # Revolut recommends rejecting timestamps older than 5 minutes.

def compute_webhook_signature(secret : str, body : bytes, timestamp : Union[str, int]) -> str:
    """
    Computes the expected signature for an incoming webhook request.

    Revolut signs the concatenation of the signature version, the request
    timestamp and the raw payload, separated by periods:
    `v1.{Revolut-Request-Timestamp}.{raw-payload}`.

    Args:
        secret (str): The webhook signing secret (`Webhook.signing_secret`).
        body (bytes|str): The raw HTTP request body, exactly as received.
        timestamp (str|int): Value of the `Revolut-Request-Timestamp` header.

    Returns:
        str: The expected `Revolut-Signature` value, e.g. `v1=0a1b2c...`.
    """

    if isinstance(body, str):
        body = body.encode() # Accept an already-decoded body, but sign its bytes

    # Keep the body as raw bytes: the HMAC is computed over the exact bytes Revolut sent
    payload_to_sign : bytes = f'{SIGNATURE_VERSION}.{timestamp}.'.encode() + body

    hmac_hash = hmac.new(secret.encode(), payload_to_sign, hashlib.sha256) # Compute hmac hash

    return f'{SIGNATURE_VERSION}={hmac_hash.hexdigest()}'

def is_valid_webhook(
    secret : str,
    body : bytes,
    timestamp : Union[str, int],
    signature : str,
    tolerance_ms : int = DEFAULT_TOLERANCE_MS
) -> bool:
    """
    Validates the signature of an incoming webhook request using HMAC.

    This function ensures that the webhook request is genuinely sent by
    Revolut and has not been tampered with. It recomputes the signature
    from the raw request body and compares it to the signature provided
    in the request headers.

    The raw body must be passed untouched: any JSON round-trip (parsing and
    re-serializing) changes the bytes and invalidates the signature.

    Args:
        secret (str): The webhook signing secret (`Webhook.signing_secret`).
        body (bytes): The raw HTTP request body as bytes.
        timestamp (str|int): Value of the `Revolut-Request-Timestamp` header,
            a UNIX timestamp in milliseconds.
        signature (str): Value of the `Revolut-Signature` header. May contain
            several comma-separated signatures while a secret is being rotated.
        tolerance_ms (int, optional): Maximum accepted age of the request, in
            milliseconds. Defaults to 5 minutes, as recommended by Revolut.
            Pass None to skip the timestamp check.

    Returns:
        bool: True if the signature is valid and the request is not stale.
    """

    if not signature:
        return False # Missing signature header

    # Reject stale requests, otherwise an intercepted payload can be replayed later
    if tolerance_ms is not None:
        try:
            sent_at : int = int(timestamp)

        except (TypeError, ValueError):
            return False # Missing or malformed timestamp header

        if abs(int(time.time() * 1000) - sent_at) > tolerance_ms:
            return False

    expected : str = compute_webhook_signature(secret, body, timestamp)

    # Compare in constant time, so a timing side channel cannot leak the expected signature.
    # Both sides are encoded first: compare_digest rejects str inputs that are not pure ASCII,
    # and the header is attacker-controlled.
    return any(
        hmac.compare_digest(expected.encode(), candidate.strip().encode())
        for candidate in signature.split(',')
    )
