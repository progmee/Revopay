# Revopay

A lightweight Python library to interact with the **Revolut Merchant API**.

> Unofficial project. Not affiliated with, endorsed by, or connected to Revolut Ltd, nor to RevoPay / Output Services Group.

## Features

* **Merchant API Integration:** Clean Python wrapper for interacting with Revolut's merchant services.
* **Order Management:** Create, retrieve and cancel orders, with amounts converted to minor units through `iso4217.Currency`.
* **Webhook Validation:** Includes built-in functions like `is_valid_webhook` to securely verify incoming requests.
* **Lightweight Design:** Minimal dependencies and a straightforward setup for seamless integration.

## Project Structure

* `revopay/` — Core library package and modules.
* `setup.py` — Installation and distribution configuration script.
* `LICENSE` — MIT license terms.

## Installation

You can install the package locally using `setup.py`:

```bash
pip install .
```

Requires Python 3.9 or newer.

The project and distribution are named `Revopay`; the import package is lowercase, so the code reads `from revopay import ...`.

## Usage

### Client

Create a client with your Merchant API secret key. Pass `sandbox=True` to target the sandbox environment.

```python
from revopay import Client

client = Client("sk_your_secret_key", sandbox=True)
```

Every request carries a timeout, `(5, 30)` seconds for connect and read by default. Override it with `timeout=`, as a single value or a `(connect, read)` pair; `timeout=None` waits indefinitely and lets an unresponsive endpoint block the calling thread.

```python
client = Client("sk_your_secret_key", timeout=10)
```

### Orders

Amounts are given in **major units** (e.g. `10.50` EUR) and converted to minor units automatically, using the exponent of the currency. Pass amounts as `Decimal` or `str` rather than `float` to keep them exact.

```python
from decimal import Decimal
from iso4217 import Currency

order = client.create_order(
    amount=Decimal("10.50"),
    currency=Currency.eur,
    redirect_url="https://example.com/thanks",
)

print(order.id)
print(order.retrieve())   # latest order data from the API

order.cancel()            # True if the order was pending and is now canceled

orders = client.retrieve_orders()
```

### Webhooks

```python
from revopay import Client

webhook = client.create_webhook(
    "https://example.com/webhook",
    [
        Client.Webhook.Events.ORDER_COMPLETED,
        Client.Webhook.Events.ORDER_AUTHORISED,
    ],
)

print(webhook.signing_secret)   # returned only on creation — store it now

webhook.update("https://example.com/new-webhook")
webhook.delete()

for existing in client.retrieve_webhooks():
    print(existing.id, existing.url, existing.events)
```

Available events: `ORDER_COMPLETED`, `ORDER_AUTHORISED`, `ORDER_CANCELED`.

### Verifying webhook payloads

Always verify incoming webhooks before acting on them. `is_valid_webhook` recomputes the HMAC-SHA256 signature over the **raw** request body and rejects requests older than 5 minutes by default.

```python
from flask import Flask, request, abort
from revopay import is_valid_webhook

app = Flask(__name__)

@app.post("/webhook")
def webhook():
    valid = is_valid_webhook(
        secret=SIGNING_SECRET,
        body=request.get_data(),                                # raw bytes, not request.json
        timestamp=request.headers["Revolut-Request-Timestamp"],
        signature=request.headers["Revolut-Signature"],
    )

    if not valid:
        abort(401)

    event = request.get_json()
    ...
    return "", 200
```

The body must be passed exactly as received: parsing the JSON and re-serializing it changes the bytes and invalidates the signature.

### Error handling

Any response with a status of 400 or above raises `RevolutAPIException`:

```python
from revopay import RevolutAPIException

try:
    client.create_order(amount=Decimal("10.50"), currency=Currency.eur, redirect_url=url)
except RevolutAPIException as error:
    print(error)   # Revolut API error 401. Unauthorized.
```

## Development

```bash
pip install -e '.[dev]'
python -m pytest -q
```

The suite runs offline: `requests.request` is patched out, so no credentials or network access are needed. Webhook signing is pinned against a digest computed independently with `openssl dgst -sha256 -hmac`, rather than against this library's own output.

## License

MIT. See [LICENSE](LICENSE).
