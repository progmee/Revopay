# Revopay

![Revopay banner: the wordmark in a blue-to-purple gradient over a dark navy field, subtitled "Revolut Merchant API SDK", between a contactless payment card and the Python logo](assets/preview/banner.png)

A small Python wrapper around the Revolut Merchant API, covering orders and webhooks, with `requests` and `iso4217` as its only dependencies.

Everything hangs off one class. `Client` holds the credentials and the environment, and the resource types are nested inside it as `Client.Order` and `Client.Webhook`. You never construct those yourself: they come back from the factory methods carrying a back-reference to the client that made them, which is what lets `order.cancel()` and `webhook.delete()` reuse the parent's authentication without being handed it again.

Every HTTP call funnels through a single private method, `Client._request`. That is where the API version header, the timeout, the error translation and the empty-body handling live, so a new endpoint is a few lines that pick a path and a header set — and a test only has to patch one function to take the whole library offline.

> Unofficial project. Not affiliated with, endorsed by, or connected to Revolut Ltd, nor to RevoPay / Output Services Group.

## API Surface

| Call | HTTP request | Returns |
|---|---|---|
| `Client.create_order(amount, currency, redirect_url)` | `POST /api/orders` | `Client.Order` |
| `Client.retrieve_orders()` | `GET /api/1.0/orders` | `list[Client.Order]` |
| `Order.retrieve()` | `GET /api/orders/{id}` | `dict` |
| `Order.cancel()` | `POST /api/orders/{id}/cancel` | `bool` |
| `Client.create_webhook(url, events)` | `POST /api/1.0/webhooks` | `Client.Webhook` |
| `Client.retrieve_webhooks()` | `GET /api/1.0/webhooks` | `list[Client.Webhook]` |
| `Webhook.update(url)` | `PUT /api/1.0/webhooks/{id}` | `None` |
| `Webhook.delete()` | `DELETE /api/1.0/webhooks/{id}` | `None` |
| `is_valid_webhook(...)` | none, local HMAC | `bool` |

The two path families are not a leftover from a migration: orders live under `/api/orders` and webhooks under `/api/1.0/webhooks`, and both are current. `retrieve_orders` is the exception that uses the `1.0` family.

## Project Structure

```text
Revopay/
├── assets
│   └── preview
│       └── banner.png
├── revopay
│   ├── __init__.py
│   ├── client.py
│   ├── exceptions.py
│   └── utils.py
├── tests
│   ├── test_client.py
│   └── test_webhook_signature.py
├── conftest.py
├── MANIFEST.in
├── setup.cfg
└── setup.py
```

## Directory Overview

- **`revopay/client.py`**: The entire API surface. Module-level constants pin the two base URLs, the Merchant API date sent as `Revolut-Api-Version`, and the default timeout. `Client.__init__` builds three header sets and selects sandbox or production; `Client._request` performs every call; `Client.Order` and `Client.Webhook` wrap the objects the API returns, and `Client.Webhook.Events` enumerates the subscribable events.
- **`revopay/utils.py`**: Webhook signature verification, deliberately standalone — it takes a secret rather than a client, so a web process that receives webhooks needs no credentials and no `Client` instance. `compute_webhook_signature` builds the expected header value and `is_valid_webhook` decides whether an inbound request is genuine.
- **`revopay/exceptions.py`**: `RevolutAPIException`, raised for any response at status 400 or above, formatting the status and the API's own message into the exception text.
- **`tests/`**: The suite, split by subject — `test_client.py` for request construction, amount conversion and error handling, `test_webhook_signature.py` for the signing scheme and its replay window.
- **`conftest.py`**: Test fixtures, at the repository root so that `import revopay` resolves while running. `FakeResponse` imitates the handful of `requests.Response` attributes the client touches, and the `recorder` fixture swaps out `requests.request` to record calls and replay queued responses.
- **`assets/`**: Static resources, with README artwork under `preview/`.
- **`setup.cfg`**: Packaging and pytest settings, whose main job is to keep generated files out of the source tree — the wheel staging area, the distributions, the egg metadata and the pytest cache are all redirected into `builds/`.
- **`builds/`**: Everything a build or a test run produces, gitignored except for the empty marker that keeps the directory present. `setup.cfg` points `egg_base` at it, and setuptools requires that directory to exist before it writes there, so it cannot be created on demand.

### Amounts

Public methods take **major units** — `Decimal("10.50")` is ten euros fifty — and the API only ever sees integers as strings. The number of decimals comes from `iso4217.Currency.exponent`, so the same code is correct for currencies that have no minor unit and for those with three:

| Currency | Exponent | `10.5` becomes |
|---|---|---|
| `Currency.eur` | 2 | `"1050"` |
| `Currency.jpy` | 0 | `"11"` (rounded, yen has no subunit) |
| `Currency.kwd` | 3 | `"10500"` |

Conversion goes through `Decimal(str(amount))` and rounds half up. Passing a `float` is therefore safe, but `Decimal` or `str` is still preferable: `1.15` is not exactly representable in binary and lands just below itself, so the obvious `int(100 * amount)` returns 114 — one of 4586 such values among the first 100000 cent amounts.

### Header sets

`_request` has no default headers; every call names the set it needs.

| Set | Contents | Used by |
|---|---|---|
| `POST_HEADERS` | Authorization, Accept, API version, `Content-Type: application/json` | requests with a JSON body |
| `GET_HEADERS` | the same, without `Content-Type` | reads |
| `DELETE_HEADERS` | Authorization only | `Webhook.delete` |

A successful `DELETE` answers `204 No Content`. `_request` treats an empty body as `{}` rather than a decoding failure, which is what keeps that case from raising.

### Webhook signatures

Revolut does not sign the request body alone, and the details are the whole point of the exercise:

| Element | Value |
|---|---|
| Signed payload | `v1.{Revolut-Request-Timestamp}.{raw-body}` |
| Algorithm | HMAC-SHA256, keyed with the webhook's `signing_secret` |
| `Revolut-Signature` | `v1=` followed by the hex digest |
| `Revolut-Request-Timestamp` | UNIX timestamp in **milliseconds** |
| Accepted age | ±5 minutes, configurable through `tolerance_ms` |

Two consequences worth stating outright. The freshness check is not decoration: without it an intercepted payload stays valid forever and can simply be replayed. And the header may carry **several comma-separated signatures** while a secret is being rotated, so any match counts — rejecting all but the first would drop live traffic during a rotation.

In practice: **the raw body bytes must reach the verifier untouched**. Parsing the JSON and serializing it again changes the bytes, and the signature will never match no matter how correct the rest is.

Reference: [Revolut's documentation on verifying the payload signature](https://developer.revolut.com/docs/guides/merchant/monitor-and-observe/webhooks/verify-the-payload-signature).

## Usage

```python
from decimal import Decimal

from iso4217 import Currency
from revopay import Client

# sandbox=True targets sandbox-merchant.revolut.com instead of production
client = Client("sk_your_secret_key", sandbox=True)

# Amounts are major units; the currency decides how they are scaled
order = client.create_order(
    amount=Decimal("10.50"),
    currency=Currency.eur,
    redirect_url="https://example.com/thanks",
)

print(order.id)
print(order.retrieve())   # Current state, straight from the API

order.cancel()            # True only if the order was still pending
```

Every request carries a timeout, `(5, 30)` seconds for connect and read. Override it with a single value or a pair; `timeout=None` restores the unbounded behaviour of bare `requests`, where an unresponsive endpoint blocks the calling thread indefinitely.

```python
client = Client("sk_your_secret_key", timeout=10)
```

### Webhooks

```python
webhook = client.create_webhook(
    "https://example.com/webhook",
    [
        Client.Webhook.Events.ORDER_COMPLETED,
        Client.Webhook.Events.ORDER_AUTHORISED,
    ],
)

# Returned once, at creation; store it now or create another webhook later
print(webhook.signing_secret)

webhook.update("https://example.com/new-webhook")
webhook.delete()
```

The subscribable events are `ORDER_COMPLETED`, `ORDER_AUTHORISED` and `ORDER_CANCELED`.

### Receiving a webhook

```python
from flask import Flask, abort, request

from revopay import is_valid_webhook

app = Flask(__name__)

@app.post("/webhook")
def webhook():
    valid = is_valid_webhook(
        secret=SIGNING_SECRET,
        body=request.get_data(),                                # Raw bytes — not request.json
        timestamp=request.headers["Revolut-Request-Timestamp"],
        signature=request.headers["Revolut-Signature"],
    )

    if not valid:
        abort(401)

    event = request.get_json()
    ...
    return "", 200
```

### Errors

Any response at status 400 or above raises `RevolutAPIException`, carrying the status and the message the API returned:

```python
from revopay import RevolutAPIException

try:
    client.create_order(Decimal("10.50"), Currency.eur, "https://example.com/thanks")
except RevolutAPIException as error:
    print(error)   # Revolut API error 401. Unauthorized.
```

A body that is neither valid JSON nor empty raises a plain `Exception`, and a request that outlives its timeout raises `requests.Timeout`.

### Tests

```bash
# Install with the test dependency, then run the suite
pip install -e '.[dev]'
python -m pytest -q

# A single file, or a single test by name
python -m pytest tests/test_webhook_signature.py -q
python -m pytest -q -k rotation

# Keep bytecode caches out of the source tree as well
PYTHONPYCACHEPREFIX=builds/pycache python -m pytest -q
```

The suite runs offline: `requests.request` is patched out through the `recorder` fixture, so neither credentials nor network access are needed.

Signing is pinned against a digest computed by an independent implementation — `openssl dgst -sha256 -hmac` — rather than against this library's own output, so the test fails if the scheme itself is wrong and not merely if it changes. Revolut's published example truncates its payload, so the reference vector reuses that example's secret and timestamp with a complete body.

Every test was checked by reverting the code it covers and confirming the suite goes red. A test written after the fix it guards proves nothing until it has been seen to fail.

## Prerequisites

- Python 3.9 or newer.
- `requests` 2.27+ and `iso4217`, both installed automatically.
- `pytest`, for the test suite only.

```bash
# From a clone
pip install .

# Build the distributions; they land in builds/dist
python -m build --outdir builds/dist

# Nix / NixOS, without installing anything globally
nix-shell -p python3 python3Packages.pytest python3Packages.requests python3Packages.iso4217
```

The project and distribution are named `Revopay`; the import package is lowercase, so the code reads `from revopay import ...`.

## License

See [LICENSE](LICENSE).
