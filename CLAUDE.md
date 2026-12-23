# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`revopay` is a small, dependency-light Python wrapper around the **Revolut Merchant API** (orders + webhooks). Published to PyPI as `revopay`; the whole implementation is ~350 lines across four files in `revopay/`.

## Commands

There is no test suite, no linter config, and no CI in this repo.

```bash
pip install -e .           # editable install, pulls requests + iso4217
python -m build            # or: python setup.py sdist bdist_wheel
```

Note: `python`/`pip` are not on PATH in this environment — verify the interpreter exists before claiming a command was run.

If you add tests, use `pytest` and mock `requests.request` (every API call funnels through `Client._request`, so one patch point covers the whole surface).

## Architecture

Everything lives on one class, `revopay/client.py::Client`, with the resource types as **nested classes** (`Client.Order`, `Client.Webhook`, `Client.Webhook.Events`). This nesting is deliberate — resources are never constructed by users directly; they come back from `Client` factory methods and hold a back-reference to the client that made them, so `order.cancel()` / `webhook.delete()` reuse the parent's auth headers.

Key points when extending:

- **All HTTP goes through `Client._request(method, path, headers, json)`.** It raises `RevolutAPIException` on status >= 400 and a bare `Exception` on undecodable JSON. An empty response body is tolerated and returns `{}` — `DELETE /api/1.0/webhooks/{id}` answers `204 No Content`. Never call `requests` directly from a new method.
- **Three header sets are built in `__init__`**: `POST_HEADERS` (full, with `Content-Type`), `GET_HEADERS` (copy without `Content-Type`), `DELETE_HEADERS` (auth only). Pass the matching one explicitly — `_request` has no default.
- **Two API path families coexist**: orders use `/api/orders`, webhooks and `retrieve_orders` use `/api/1.0/...`. Both are current Revolut paths — don't "normalize" them.
- **Amounts are converted to minor units** by `Client._to_minor_units` using `iso4217.Currency.exponent`. Public methods take major units (`Decimal`/`int`) plus an `iso4217.Currency`; the API only ever sees integers-as-strings. The conversion goes through `Decimal(str(amount))` and rounds `ROUND_HALF_UP` — do not reintroduce float arithmetic or `int()` truncation here, both silently lose a minor unit (`int(100 * 10.10) == 1009`).
- **`REVOLUT_API_VERSION`** (`client.py`) is sent as the `Revolut-Api-Version` header on every request and is the single place to bump the pinned API date.
- Sandbox vs production is a single `sandbox: bool` on the `Client` constructor, selecting between the two module-level URL constants.

## Webhook signature verification

`revopay/utils.py` is standalone (no client instance needed) and implements Revolut's documented scheme. Do not "simplify" any of this — each piece is load-bearing:

- The signed payload is `v1.{Revolut-Request-Timestamp}.{raw-body}`, not the body alone.
- `Revolut-Request-Timestamp` is a UNIX timestamp in **milliseconds**; `is_valid_webhook` rejects anything outside ±5 minutes to block replay of an intercepted payload (`tolerance_ms=None` disables the check).
- The expected `Revolut-Signature` is `v1=` + HMAC-SHA256 hex digest, keyed with `Webhook.signing_secret`.
- The header may carry several comma-separated signatures while a secret is being rotated — any match is accepted.
- Comparison uses `hmac.compare_digest` on **encoded bytes**; it raises `TypeError` on non-ASCII `str` input, and the header is attacker-controlled.
- Callers must pass the raw body bytes. A JSON parse/re-serialize round trip changes the bytes and invalidates the signature; the README example notes this for Flask (`request.get_data()`, not `request.json`).

Ref: https://developer.revolut.com/docs/guides/merchant/monitor-and-observe/webhooks/verify-the-payload-signature
