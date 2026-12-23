import pytest

from revopay import utils
from revopay.utils import compute_webhook_signature, is_valid_webhook

# Secret and timestamp from Revolut's documented example.
SECRET : str = 'wsk_r59a4HfWVAKycbCaNO1RvgCJec02gRd8'
TIMESTAMP : str = '1683650202360'
BODY : bytes = b'{"event":"ORDER_COMPLETED","order_id":"645a7696-22f3-aa47-9c74-cbae0449cc46"}'

# Computed independently of this library, with:
#   printf '%s' 'v1.1683650202360.{"event":...}' | openssl dgst -sha256 -hmac 'wsk_r59a...'
EXPECTED : str = 'v1=ecf89c878a380341a0cb3df3c4d7894e3403ba591e5527847f4a6ca56f5e4b32'

NOW_MS : int = int(TIMESTAMP) # Pretend "now" is the moment the example was signed


@pytest.fixture
def frozen_clock(monkeypatch):
    """Pins time.time() to the instant the reference payload was signed."""

    monkeypatch.setattr(utils.time, 'time', lambda: NOW_MS / 1000)


def test_signature_matches_an_independent_implementation():
    # Pins the whole scheme: the v1.{timestamp}.{body} layout, SHA256, and the hex encoding
    assert compute_webhook_signature(SECRET, BODY, TIMESTAMP) == EXPECTED


def test_accepts_a_genuine_signature(frozen_clock):
    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, EXPECTED) is True


def test_signs_the_timestamp_not_only_the_body():
    # A signature bound to another timestamp must not validate against this one
    other = compute_webhook_signature(SECRET, BODY, '1683650202361')

    assert other != EXPECTED


def test_rejects_a_tampered_body(frozen_clock):
    tampered = BODY.replace(b'ORDER_COMPLETED', b'ORDER_CANCELED')

    assert is_valid_webhook(SECRET, tampered, TIMESTAMP, EXPECTED) is False


def test_rejects_a_wrong_secret(frozen_clock):
    assert is_valid_webhook('wsk_not_the_secret', BODY, TIMESTAMP, EXPECTED) is False


def test_rejects_a_signature_without_the_version_prefix(frozen_clock):
    bare_digest = EXPECTED.removeprefix('v1=')

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, bare_digest) is False


def test_accepts_a_str_body(frozen_clock):
    assert is_valid_webhook(SECRET, BODY.decode(), TIMESTAMP, EXPECTED) is True


@pytest.mark.parametrize('signature', [None, '', ','])
def test_rejects_a_missing_signature(frozen_clock, signature):
    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, signature) is False


def test_rejects_a_non_ascii_signature_without_raising(frozen_clock):
    # compare_digest raises TypeError on non-ASCII str, and this header is attacker-controlled
    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, 'v1=пример') is False


def test_accepts_any_of_the_signatures_sent_during_secret_rotation(frozen_clock):
    rotated = f'v1=0000000000000000000000000000000000000000000000000000000000000000, {EXPECTED}'

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, rotated) is True


def test_rejects_a_stale_timestamp(monkeypatch):
    six_minutes_later = (NOW_MS + 6 * 60 * 1000) / 1000
    monkeypatch.setattr(utils.time, 'time', lambda: six_minutes_later)

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, EXPECTED) is False


def test_rejects_a_timestamp_from_the_future(monkeypatch):
    six_minutes_earlier = (NOW_MS - 6 * 60 * 1000) / 1000
    monkeypatch.setattr(utils.time, 'time', lambda: six_minutes_earlier)

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, EXPECTED) is False


def test_accepts_a_timestamp_inside_the_tolerance(monkeypatch):
    four_minutes_later = (NOW_MS + 4 * 60 * 1000) / 1000
    monkeypatch.setattr(utils.time, 'time', lambda: four_minutes_later)

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, EXPECTED) is True


def test_tolerance_none_skips_the_freshness_check(monkeypatch):
    a_year_later = (NOW_MS + 365 * 24 * 60 * 60 * 1000) / 1000
    monkeypatch.setattr(utils.time, 'time', lambda: a_year_later)

    assert is_valid_webhook(SECRET, BODY, TIMESTAMP, EXPECTED, tolerance_ms=None) is True


@pytest.mark.parametrize('timestamp', [None, '', 'not-a-timestamp'])
def test_rejects_a_malformed_timestamp(frozen_clock, timestamp):
    assert is_valid_webhook(SECRET, BODY, timestamp, EXPECTED) is False


def test_treats_the_timestamp_as_milliseconds(monkeypatch):
    # Read as seconds, this timestamp would sit ~51000 years in the future and be rejected
    monkeypatch.setattr(utils.time, 'time', lambda: NOW_MS / 1000)

    assert is_valid_webhook(SECRET, BODY, int(TIMESTAMP), EXPECTED) is True
